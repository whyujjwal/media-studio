"""ms clone: speech in a cloned or designed voice, with VoxCPM2 (8-bit MLX, Apache-2.0) via mlx-audio.

    ms clone "<text>" --out f.wav --ref voice.wav [--ref-text "what the reference says"]   clone a voice
    ms clone "<text>" --out f.wav --design "a calm, warm baritone, mid-30s"                 design a voice
    ms clone "<text>" --out f.wav                                                            the model's own voice
    options: --seed N (default 0; same seed and inputs give the same take), --steps N (10; lower is faster),
             --cfg F (2.0), --gap S (pause between sentences, 0.18)

Clone only a voice whose owner agreed (docs/licenses/voxcpm2.txt). Output: 48 kHz 16-bit mono WAV at about
-19 LUFS (like ms tts). Speed: a designed or plain voice runs about real time; cloning about 6x slower.
Long text is spoken sentence by sentence in the same voice, so it never runs past the model's limit.
"""
import argparse
import os
import re
import sys
import time

REPO = "mlx-community/VoxCPM2-8bit"
REVISION = "d52725898a0675703f7f9ddc5a4d1a3cdbb99032"


def chunks(text, limit=220):
    """Sentences, joined up to `limit` characters, so each piece is one natural breath group."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?。！？])\s+", text.strip()) if p.strip()]
    out, cur = [], ""
    for p in parts:
        if cur and len(cur) + 1 + len(p) > limit:
            out.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}".strip()
    if cur:
        out.append(cur)
    return out or [text]


def main():
    ap = argparse.ArgumentParser(prog="ms clone", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text")
    ap.add_argument("--out", required=True)
    ap.add_argument("--ref", help="reference recording of the voice to clone (5-20 s of clean speech is best)")
    ap.add_argument("--ref-text", help="transcript of the reference (optional; improves the match)")
    ap.add_argument("--design", help="describe a voice instead of cloning one")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--steps", type=int, default=10)
    ap.add_argument("--cfg", type=float, default=2.0)
    ap.add_argument("--gap", type=float, default=0.18)
    a = ap.parse_args()
    if a.ref and a.design:
        ap.error("use --ref or --design, not both")
    if a.ref and not os.path.isfile(a.ref):
        ap.error(f"reference not found: {a.ref}")

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    import numpy as np
    import mlx.core as mx
    import soundfile as sf
    from mlx_audio.tts.utils import load

    # The pinned snapshot folder (the sample WAVs are left out on purpose, so no hub lookup).
    hub = os.path.join(os.environ.get("HF_HOME", ""), "hub", "models--" + REPO.replace("/", "--"), "snapshots", REVISION)
    if not os.path.isfile(os.path.join(hub, "model.safetensors")):
        sys.exit("ms clone: the VoxCPM2 weights are not downloaded; run: ms install voxcpm2")
    path = hub
    t0 = time.perf_counter()
    model = load(path)
    sr = getattr(model, "sample_rate", 48000)
    pieces = []
    for i, piece in enumerate(chunks(a.text)):
        mx.random.seed(a.seed + i)
        kw = dict(inference_timesteps=a.steps, cfg_value=a.cfg)
        if a.ref:
            kw["ref_audio"] = a.ref
            if a.ref_text:
                kw["ref_text"] = a.ref_text
        if a.design:
            kw["instruct"] = a.design
        audio = [np.array(r.audio, dtype=np.float32).reshape(-1) for r in model.generate(piece, **kw)]
        pieces.append(np.concatenate(audio) if audio else np.zeros(0, np.float32))
        pieces.append(np.zeros(int(sr * a.gap), np.float32))
    wav = np.concatenate(pieces[:-1]) if pieces else np.zeros(0, np.float32)
    peak = float(np.abs(wav).max()) if wav.size else 0.0
    if peak > 0.98:
        wav = wav * (0.98 / peak)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    # Speech at about -19 LUFS (as Kokoro writes it), so mixes and the sound designer treat both alike.
    raw = a.out + ".raw.wav"
    sf.write(raw, wav, sr, subtype="FLOAT")
    import subprocess
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", raw, "-af", "loudnorm=I=-19:TP=-2:LRA=11", "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", a.out])
    os.remove(raw)
    if r.returncode != 0:
        sys.exit("ms clone: ffmpeg could not level the take")
    wav, _ = sf.read(a.out)
    took = time.perf_counter() - t0
    print(f"wrote {a.out} ({len(wav) / sr:.2f} s at {sr} Hz) in {took:.1f} s; seed {a.seed}")


if __name__ == "__main__":
    main()
