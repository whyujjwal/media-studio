---
name: media-studio
description: "Use when a task involves making or editing video, music, voice-over, sound effects, captions or transcripts, or any local generative-media work (text-to-speech, speech-to-text, music generation, UI sound effects, local image or video models) on this Mac. Describes the central, disk-budgeted media-studio toolkit at ~/Developer/media-studio: its `ms` command, the installed tools, the licence and disk-budget rules every install must follow, and how to add a new tool."
---

# media-studio

One central toolkit for local video and audio generation, so models are installed once, in one place, within a fixed disk budget (the Mac is nearly full). It is its own git repo on `main`. Read `~/Developer/media-studio/MANIFEST.md` first: it lists what is installed, sizes, licences and invoke strings, and says what is not installed.

## When to use

Any request that needs a voice-over, narration, a sound effect, background music, a transcript or captions, or a video project built on those. Use these tools instead of media-use's local install recipes (for example `~/.venvs/mflux`), which put models outside the toolkit. Do not install generative-media tools anywhere else.

## Entry point

Always call it by absolute path. Never add `ms` to PATH or touch `~/.zshrc` and the like.

`~/Developer/media-studio/bin/ms <command>`   (written `ms` below)

| Command | What it does |
|---|---|
| `ms doctor` | Checks node (>= 22), uv, ffmpeg, free disk (>= 10 GB), toolkit size (<= 22 GB), manifest and licence evidence. Exit 0 means all ok. |
| `ms size` | GB used by `envs/`, `models/`, `cache/` (budget counts these three). |
| `ms list [--md]` | The tools in `manifest.json`; `--md` prints the markdown table used in `MANIFEST.md`. |
| `ms run <cmd...>` | Runs any command with HF_HOME, TORCH_HOME, UV_CACHE_DIR, UV_PYTHON_INSTALL_DIR, PLAYWRIGHT_BROWSERS_PATH and the npm cache pointed inside the toolkit. Use it for every download or venv. |
| `ms sfx <preset> --out f.wav [--seed N] [--dur S]` | Procedural UI sound effect (numpy only), 48 kHz 16-bit mono. Presets: `tick`, `pop`, `whoosh`, `ping`, `stamp`, `riser`, `sting`. Same preset, seed and dur give identical samples; level it in the mix. |
| `ms tts "<text>" --out f.wav [--voice am_michael] [--speed 1.0]` | Kokoro voice-over. 41 usable voices (English, Spanish, French, Hindi, Italian, Brazilian Portuguese); an unknown `--voice` lists them. |
| `ms transcribe f.wav` | Prints the transcript of any audio or video file ffmpeg can decode. English only. |
| `ms music gen --prompt "<text>" --dur <s> --out f.wav [--seed N] [--bpm N]` | ACE-Step 1.5 instrumental clip, 10 to 120 s, stereo 48 kHz 16-bit WAV. Prints the seed used; same seed and prompt are bit-identical. |
| `ms sfxkit find "<on-screen moment>" [--json]` / `show <id>` / `path` | Search Wyzowl SFX Kit (320 designed CC0 sounds, 28 categories) by what happens on screen. Each sound has a sync point: start it at moment − `sync.at`. Read `models/sfx-kit/GUIDE.md` for the moment-to-sound table. First choice for finished pieces. |
| `ms lipsync --video base.mp4 --audio line.wav --out out.mp4` | MuseTalk 1.5: re-voices an existing talking-head clip with new speech (Apple GPU). Base clips: a paid HeyGen custom avatar or a filmed person with consent; never a real person without consent. First run of a base clip ~4 min of face tracking (cached after); ~3.5 fps generation; 15 GB memory peak. |
| `ms earshot make "<sound in words>" -o f.wav` (any `earshot` command) | earshot: renders a new take of a sound from 922 designs (UI, foley, ambience, game, film), CPU, no model. Use when SFX Kit has nothing that fits. Listening commands (describe/match/critique) are not installed. |

`ms <command> --help` shows every option. Installed: `sfx-synth`, `sfx-kit` (CC0), `earshot` (MIT), `musetalk` (MIT, lip-sync), `kokoro-tts` (Apache-2.0), `parakeet-asr` (CC-BY-4.0), `ace-step` (MIT code and weights, 7.7 GB of weights). Not installed: FLUX/mflux (image) and LTX (video), on request only.

## Rules

1. Read `MANIFEST.md` before anything else; `manifest.json` is the source of truth behind it.
2. Every download and every venv goes through `ms run`. Each venv uses a uv-managed Python under `cache/python` (`UV_PYTHON_PREFERENCE=only-managed`); never conda, Homebrew or system Python.
3. Never install outside the toolkit: no global pip/npm installs, no `~/.venvs`, no shell-rc or PATH edits, nothing a tool writes elsewhere on disk.
4. Every installed tool needs saved licence evidence at `docs/licenses/<id>.txt` (or `"license_source": "own"` for the toolkit's own code). Non-commercial (CC-BY-NC, NC) or gated weights are disqualified (MusicGen and MAGNeT are CC-BY-NC, Stable Audio Open is gated); `ms doctor` fails on a non-commercial licence or missing evidence.
5. Respect the disk budget: 22 GB toolkit total (raised from 15 GB on 2026-11-26), keep >= 10 GB free, `ms doctor` must pass before and after any install. Check `ms size` and `df -h ~` first; say what a download costs before it happens; prefer quantized or small variants; stop and report rather than exceed the budget.

## Warnings from the installed tools

- **Music is heavy.** ACE-Step generation peaks at about 45 GB of memory for a 20 s clip and about 66 GB from 57 s up (unified memory on a 64 GB Mac). Run it alone on an idle machine, never next to a render or other agents. Start-up is disk-bound: on a loaded machine a 20 s clip took 1298 s and 4582 s instead of about 51 s.
- **No build/release arc.** The model ignores requested arcs (it starts quiet, rises, plateaus) and ends clips early; `gen.py` compensates and cuts at `--dur` with a 0.25 s fade. Shape the arc with gain automation and a longer fade-out in the mix, and pick a seed by its envelope. A "NNN bpm" in the prompt, or `--bpm`, fixes the tempo.
- **Disclose AI music.** ACE-Step's authors ask users to disclose AI involvement; a credits line such as "music generated with ACE-Step 1.5 (MIT)" is your call.
- **Parakeet is the 110M model.** Less accurate than the larger 0.6B variants (2.30 GB; switching needs a new download and edits to `tools/speech/transcribe.py`). CC-BY-4.0: credit NVIDIA parakeet-tdt_ctc-110m, converted to MLX by mlx-community, if a published piece names its tools.
- **No telemetry.** `ms` exports `ORT_DISABLE_TELEMETRY=1` for onnxruntime (Kokoro). Do not run the speech Python (`envs/speech/bin/python`) directly: it can recreate a telemetry folder under `~/Library/Application Support/Microsoft`, outside the toolkit.

## Adding a tool

1. **Licence evidence first.** Save `docs/licenses/<id>.txt` before installing: source URL, licence for code and weights, a verdict, pinned revisions and verbatim excerpts (see the existing files). Non-commercial or gated: stop.
2. **Size gate.** Measure the download against `ms size` and the remaining budget; pin revisions and record sha256 for model files.
3. **Install through `ms run`:** `ms run uv python install <ver>`, `ms run uv venv --python <ver> envs/<name>`, `ms run uv pip install --python envs/<name>/bin/python ...`, models via `ms run envs/<name>/bin/hf download <repo> --revision <sha> ...`.
4. **Manifest entry** in `manifest.json` with the schema fields: `id`, `kind` (speech|music|sfx|image|video|capture), `status` (installed|available), `env`, `license`, `license_source`, `size_gb`, `invoke`, `install` (the exact commands), `verified` (date), `notes`.
5. **Script and test.** Code in `tools/<name>/`, a test script `tests/test_<name>.sh` (wiring, manifest and evidence checks always run; heavy end-to-end checks skip when the env is absent). Run the existing tests too, from the toolkit root: `bash tests/test_ms.sh`, `tests/test_speech.sh`, `tests/test_music.sh`.
6. **Wire it into `bin/ms`** (a branch in the case statement plus usage text, with a clear "not installed" message), then run `ms doctor`, regenerate `MANIFEST.md` (header and "Not installed" section are hand-written; the table is `bin/ms list --md`) and commit on `main`.

## Video projects

Videos live in `videos/<project>/` under the toolkit root as HyperFrames projects (the folder appears with the first project). HyperFrames is a pre-existing install outside the toolkit: run `npx hyperframes ...` plainly, not through `ms run`. Loop: `npx hyperframes lint`, `check --json`, `snapshot`, `preview`, then `npx hyperframes render --quality looks -o out.mp4` (`draft` while iterating, `delivery` for the final). Generate assets with `ms` (voice, sfx, music), place them in the project, and mix with `/hyperframes-audio`. For composition details use `/hyperframes`, `/hyperframes-cli`, `/hyperframes-creative`.
