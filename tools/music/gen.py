#!/usr/bin/env python3
"""Local text-to-music: ACE-Step 1.5 (MIT code, MIT weights) on Apple silicon through MLX.

    ms music gen --prompt "dark minimal electronic, 104 bpm, no vocals" --dur 20 --out f.wav [--seed N] [--bpm N]

Writes a stereo 48 kHz 16-bit WAV of exactly --dur seconds, peak-normalised to
-1 dBFS, and prints one line on stdout: the file, its length and the seed.
Every output is instrumental: the lyrics are forced to "[Instrumental]".

The model ends each clip a little early (0.8 to 7.7 s in a sweep of 16 seeds)
and then goes near-silent, so this asks for 10 s more than --dur, cuts at --dur
and fades the last 0.25 s. If a clip still ends before --dur, or has a quiet
gap of 0.5 s or more, the next seed is tried (up to 3 in all) and the seed
that was used is printed. The cut lands wherever the music happens to be: for
a real ending apply a longer fade-out in the mix. Tempo: the language model otherwise picks
its own (it answered 80 to a prompt that said 104 bpm), so a number followed by
"bpm" in the prompt, or --bpm, is passed on as a fixed tempo. The same seed
and prompt are meant to give the same music, but the language model's sampling
is not guaranteed bit-exact across runs, so keep the file you like instead of
relying on regenerating it.

Peak memory 45-67 GB: run alone on an idle machine, never next to a render or
another model.

The models are read from the toolkit's own Hugging Face cache (models/hf) at the
exact revisions listed in docs/licenses/ace-step.txt, and nothing is fetched at
use time: HF_HUB_OFFLINE is set before any import and every file is looked up
with local_files_only. Upstream's loader wants a plain checkpoints directory and
rewrites a few model .py files inside it, so each run assembles a throwaway
one (symlinks for the big weight files, copies for the small ones) under
cache/ in the toolkit and deletes it afterwards. The pinned cache is never
written to.

Exit status: 0 done, 1 the models, the environment or the generation failed,
2 bad arguments.
"""
import os

# Offline for good: the models are installed once by the manifest's install steps.
# These have to be set before huggingface_hub / transformers are imported.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = "false"

import argparse
import fcntl
import gc
import random
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the toolkit: tools/music/gen.py -> media-studio/
MIN_DUR, MAX_DUR = 10.0, 120.0  # seconds; the model takes 10-600, this tool is checked up to 120
TAIL_PAD = 10.0  # seconds generated beyond --dur and cut off: the model ends a clip 0.8-7.7 s early, then goes quiet
ATTEMPTS = 3  # seeds tried (--seed, +1, +2) when a clip ends before --dur or has a silent gap
FADE_OUT = 0.25  # seconds; the cut at --dur lands mid-music, so it gets a short fade rather than a click
SILENCE_DB = -50.0  # a 50 ms frame below this counts as quiet (music sits near -15 dBFS, the dead tail at -65)
MAX_GAP = 0.5  # seconds of quiet in a row that make a clip unusable
PEAK = 0.8913  # -1 dBFS
BPM_IN_PROMPT = re.compile(r"\b(\d{2,3})\s*bpm\b", re.IGNORECASE)
LINK_ABOVE = 1_000_000  # files at least this big are symlinked into the run's checkpoint dir, smaller ones copied
LOCK_FD = None  # cache/music.lock, held for the whole run: only one ms music gen at a time

# Each repo is pinned to one revision; the files are the ones listed (with sha256) in
# docs/licenses/ace-step.txt and nothing else. Subfolder names are what upstream expects.
QWEN_FILES = ["added_tokens.json", "chat_template.jinja", "config.json", "merges.txt", "model.safetensors",
              "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.json"]
COMPONENTS = [
    # (repo, revision, folder in the repo, folder upstream expects, files)
    ("ACE-Step/Ace-Step1.5", "19671f406d603126926c1b7e2adc169acbcade22", "acestep-v15-turbo", "acestep-v15-turbo",
     ["config.json", "configuration_acestep_v15.py", "model.safetensors", "modeling_acestep_v15_turbo.py", "silence_latent.pt"]),
    ("ACE-Step/Ace-Step1.5", "19671f406d603126926c1b7e2adc169acbcade22", "vae", "vae",
     ["config.json", "diffusion_pytorch_model.safetensors"]),
    ("ACE-Step/Ace-Step1.5", "19671f406d603126926c1b7e2adc169acbcade22", "Qwen3-Embedding-0.6B", "Qwen3-Embedding-0.6B",
     QWEN_FILES),
    ("ACE-Step/acestep-5Hz-lm-0.6B", "148d8ea0225bdab342ee1ae3a354275ccd60ca80", "", "acestep-5Hz-lm-0.6B", QWEN_FILES),
]
DIT, LM = "acestep-v15-turbo", "acestep-5Hz-lm-0.6B"


def fail(message, code=1):
    print(f"ms music: {message}", file=sys.stderr)
    raise SystemExit(code)


def duration(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")
    if not MIN_DUR <= value <= MAX_DUR:
        raise argparse.ArgumentTypeError(f"must be between {MIN_DUR:g} and {MAX_DUR:g} seconds, got {text}")
    return value


def bpm(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}")
    if not 30 <= value <= 300:
        raise argparse.ArgumentTypeError(f"must be between 30 and 300, got {text}")
    return value


def music_end(audio, rate):
    """Sample index where the last 50 ms frame louder than SILENCE_DB ends (0 for pure silence)."""
    import numpy as np

    frame = rate // 20
    frames = len(audio) // frame
    rms = np.sqrt((audio[: frames * frame].reshape(frames, frame, -1) ** 2).mean(axis=(1, 2)))
    loud = np.nonzero(rms > 10 ** (SILENCE_DB / 20))[0]
    return int((loud[-1] + 1) * frame) if len(loud) else 0


def longest_gap(audio, rate):
    """Seconds of the longest run of 50 ms frames quieter than SILENCE_DB."""
    import numpy as np

    frame = rate // 20
    frames = len(audio) // frame
    rms = np.sqrt((audio[: frames * frame].reshape(frames, frame, -1) ** 2).mean(axis=(1, 2)))
    best = run = 0
    for quiet in (rms < 10 ** (SILENCE_DB / 20)).tolist():
        run = run + 1 if quiet else 0
        best = max(best, run)
    return best * frame / rate


def assemble_checkpoints(target: Path) -> None:
    """Fill target with the layout upstream expects, from the pinned local snapshots only."""
    from huggingface_hub import hf_hub_download

    for repo, revision, repo_dir, local_dir, files in COMPONENTS:
        dest = target / local_dir
        dest.mkdir(parents=True)
        for name in files:
            filename = f"{repo_dir}/{name}" if repo_dir else name
            try:
                cached = Path(hf_hub_download(repo, filename, revision=revision, local_files_only=True))
            except Exception:
                fail(f"the music model {repo}@{revision[:8]} ({filename}) is not in "
                     f"{os.environ.get('HF_HOME', 'the Hugging Face cache')}; "
                     "see the install steps for id ace-step in manifest.json")
            if cached.stat().st_size >= LINK_ABOVE:
                (dest / name).symlink_to(cached.resolve())
            else:
                shutil.copyfile(cached, dest / name)


def lock_alone(cache: Path) -> None:
    """Take cache/music.lock for the life of the process: one run at a time, whatever the caller does."""
    global LOCK_FD
    try:
        cache.mkdir(parents=True, exist_ok=True)
        LOCK_FD = os.open(cache / "music.lock", os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(LOCK_FD, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fail("another ms music gen is running; it needs up to 45-67 GB of memory, run it alone")
    except OSError as e:
        fail(f"cannot lock {cache / 'music.lock'}: {e.strerror or e}")
    # The fd stays open (and the lock held) until the process exits; never closed here.
    try:
        load = os.getloadavg()[0]
        cpus = os.cpu_count() or 1
        if load > cpus:
            print(f"ms music: warning: load average {load:.1f} is above the {cpus} CPUs; "
                  "the run will be slower and may be starved of memory", file=sys.stderr)
    except OSError:
        pass  # getloadavg is unavailable on some platforms; the lock is what matters


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ms music gen", description="Generate an instrumental music clip with a local ACE-Step 1.5 model. "
                                   "Peak memory 45-67 GB: run alone on an idle machine, never next to a render or another model.")
    ap.add_argument("--prompt", required=True, help="what the music should sound like (genre, mood, instruments, bpm, how it develops)")
    ap.add_argument("--dur", required=True, type=duration, help=f"length in seconds, {MIN_DUR:g} to {MAX_DUR:g}")
    ap.add_argument("--out", required=True, help="the WAV file to write (missing folders are created)")
    ap.add_argument("--seed", type=int, default=None, help="random seed (a random one is chosen and printed when omitted)")
    ap.add_argument("--bpm", type=bpm, default=None, help="fix the tempo, 30 to 300 (default: a number followed by 'bpm' in the prompt, else the model's choice)")
    ap.add_argument("--verbose", action="store_true", help="show the model's own progress log on stderr")
    args = ap.parse_args(argv)

    prompt = " ".join(args.prompt.split())
    if not prompt:
        ap.error("--prompt is empty")
    if len(prompt) > 500:
        ap.error(f"--prompt is {len(prompt)} characters; the model takes at most 500")
    if args.seed is not None and not 0 <= args.seed < 2**31:
        ap.error(f"--seed must be between 0 and {2**31 - 1}, got {args.seed}")
    seed = args.seed if args.seed is not None else random.randrange(2**31)
    # The language model picks its own tempo (it answered 80 to a prompt that said "104 bpm"), so a
    # tempo written in the prompt is passed on as a fixed one unless --bpm says otherwise.
    tempo = args.bpm
    if tempo is None:
        found = BPM_IN_PROMPT.search(prompt)
        if found and 30 <= int(found.group(1)) <= 300:
            tempo = int(found.group(1))

    out = Path(args.out)
    # One run at a time: the lock is taken before any model is touched and held until exit.
    cache = ROOT / "cache"
    lock_alone(cache)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.is_dir():
            fail(f"cannot write {out}: it is a directory")
        with tempfile.NamedTemporaryFile(dir=out.parent):  # fail now, not after minutes of generation
            pass
    except OSError as e:
        fail(f"cannot write {out}: {e.strerror or e}")

    if not args.verbose:
        os.environ["TQDM_DISABLE"] = "1"  # progress bars of the language model and the diffusion steps

    # Heavy imports only now, so the checks above fail fast.
    try:
        import mlx.core as mx
        import numpy as np
        import soundfile as sf
        import torch
        from loguru import logger
        from acestep.handler import AceStepHandler
        from acestep.inference import GenerationConfig, GenerationParams, generate_music
        from acestep.llm_inference import LLMHandler
    except Exception as e:
        fail(f"cannot load the music environment (envs/music, manifest id ace-step): {e}")
    if not args.verbose:
        # Upstream is chatty: INFO logs, progress bars and a warning about the model code files it
        # (expectedly) refreshes in the throwaway checkpoint folder. Failures still surface as errors.
        logger.remove()
        logger.add(sys.stderr, level="ERROR")

    # Throwaway working area inside the toolkit, removed whatever happens.
    try:
        cache.mkdir(exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="music-run-", dir=cache))
    except OSError as e:
        fail(f"cannot create a working folder under {cache}: {e.strerror or e}")
    result_stdout, sys.stdout = sys.stdout, sys.stderr  # upstream prints status lines; stdout stays ours
    try:
        checkpoints = work / "checkpoints"
        assemble_checkpoints(checkpoints)
        os.environ["ACESTEP_CHECKPOINTS_DIR"] = str(checkpoints)
        # Upstream drops a .cache/acestep/ folder in the current directory unless told where its
        # project root is; point it at the throwaway folder so nothing lands next to the caller.
        os.environ["ACESTEP_PROJECT_ROOT"] = str(work)
        # Upstream treats the 1.7B language model as part of its "main model" and downloads the
        # bundle when it is missing. This toolkit installs the 0.6B one, so make the presence
        # check match what is installed; with the files present no download path is taken.
        import acestep.model_downloader as downloader
        downloader.MAIN_MODEL_COMPONENTS[:] = [DIT, "vae", "Qwen3-Embedding-0.6B"]

        print("ms music: loading the models (peak memory 45-67 GB; run alone on an idle machine)", file=sys.stderr)
        started = time.time()
        dit = AceStepHandler()
        status, ok = dit.initialize_service(project_root=str(work), config_path=DIT, device="auto", offload_to_cpu=False)
        if not ok:
            fail(f"cannot load the DiT model: {status}")
        lm = LLMHandler()
        status, ok = lm.initialize(checkpoint_dir=str(checkpoints), lm_model_path=LM, backend="mlx", device="auto",
                                   offload_to_cpu=False, dtype=None)
        if not ok:
            fail(f"cannot load the language model: {status}")
        loaded = time.time()
        print(f"ms music: generating {args.dur:g}s of music", file=sys.stderr)

        def render(seed_value):
            """One generation; returns (stereo samples [n, 2], sample rate)."""
            params = GenerationParams(
                task_type="text2music", thinking=True, caption=prompt, lyrics="[Instrumental]", instrumental=True,
                bpm=tempo, duration=args.dur + TAIL_PAD, vocal_language="unknown", inference_steps=8,
                guidance_scale=1.0, seed=seed_value, enable_normalization=True, normalization_db=-1.0,
                use_cot_caption=False,  # the language model keeps the prompt as written instead of rewriting it
            )
            config = GenerationConfig(batch_size=1, use_random_seed=False, seeds=[seed_value], audio_format="wav")
            torch.manual_seed(seed_value)
            random.seed(seed_value)
            np.random.seed(seed_value)
            mx.random.seed(seed_value)
            result = generate_music(dit, lm, params=params, config=config, save_dir=str(work / f"out{seed_value}"))
            if not result.success or not result.audios:
                fail(f"generation failed: {result.error or result.status_message}")
            audio = result.audios[0]["tensor"].detach().cpu().float().numpy()  # [channels, samples]
            rate = int(result.audios[0]["sample_rate"])
            if audio.ndim == 1:
                audio = audio[None, :]
            if audio.shape[0] == 1:
                audio = np.repeat(audio, 2, axis=0)
            return np.nan_to_num(audio.T[:, :2]), rate

        want_seconds = args.dur
        problem = ""
        for attempt in range(ATTEMPTS):
            used = (seed + attempt) % 2**31
            audio, rate = render(used)
            want = int(round(want_seconds * rate))
            music = music_end(audio, rate)
            if music == 0:
                problem = "produced silence"
            elif music < want:
                problem = f"ended the music at {music / rate:.1f}s, before the requested {want_seconds:g}s"
            elif longest_gap(audio[:want], rate) >= MAX_GAP:
                problem = f"left a quiet gap of {longest_gap(audio[:want], rate):.1f}s"
            else:
                problem = ""
                break
            print(f"ms music: seed {used} {problem}" + ("; trying the next seed" if attempt + 1 < ATTEMPTS else ""),
                  file=sys.stderr)
            gc.collect()  # the models stay loaded; drop the previous attempt's buffers first
            mx.clear_cache()
        if problem:
            fail(f"no usable clip from {ATTEMPTS} seeds (the last {problem}); try a shorter --dur or another prompt")
        seed = used
        audio = audio[:want].copy()
        fade = int(FADE_OUT * rate)
        audio[-fade:] *= (0.5 + 0.5 * np.cos(np.linspace(0.0, np.pi, fade)))[:, None]
        audio *= PEAK / float(np.max(np.abs(audio)))
        try:
            sf.write(str(out), audio, rate, subtype="PCM_16")
        except Exception as e:
            fail(f"cannot write {out}: {e}")
        done = time.time()
        print(f"{out} {audio.shape[0] / rate:.1f}s seed={seed}", file=result_stdout)
        print(f"ms music: models loaded in {loaded - started:.0f}s, generated in {done - loaded:.0f}s", file=sys.stderr)
        return 0
    finally:
        sys.stdout = result_stdout
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
