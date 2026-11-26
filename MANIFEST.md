# media-studio manifest

The central toolkit for local video and audio generation on a Mac, cloned to `~/Developer/media-studio` by convention (its own git repo). Tools are installed once, here, so no project reinstalls models.

**Calling it.** Use the absolute path to `bin/ms` (e.g. `~/Developer/media-studio/bin/ms`); it is not put on PATH. Commands: `ms install <id>`, `ms doctor`, `ms size`, `ms list [--md]`, `ms run <cmd...>`, `ms sfx`, `ms sfxkit`, `ms sounds`, `ms earshot`, `ms lipsync`, `ms clone`, `ms opuscar`, `ms tts`, `ms transcribe`, `ms music gen`. Each tool's exact call is in the `invoke` column below; `ms <command> --help` lists its options.

**Budget.** The toolkit (`envs/`, `models/`, `cache/`) may use at most 30 GB (raised from 15 to 22 GB by the owner on 2026-11-26 for MuseTalk, then to 30 GB the same day for voice cloning and Lemo-Opuscar) and the disk must keep at least 10 GB free; `ms doctor` enforces both. At the time of writing (2026-11-26) the toolkit uses 23.6 GB (`ms size` gives the current figure). Every installed tool must have licence evidence under `docs/licenses/`; non-commercial or gated weights are not installed, unless the owner approves a recorded exception (`license_exception` in manifest.json plus an `OWNER EXCEPTION:` line in the evidence).

**Installed tools** (generated: `bin/ms list --md`; the table is exactly that output, so regenerate it rather than edit it; `manifest.json` also holds each tool's install steps and notes):

| id | kind | status | size_gb | license | verified | invoke |
|---|---|---|---|---|---|---|
| sfx-synth | sfx | installed | 0.03 | own-code (MIT) | 2026-11-17 | `ms sfx <preset> --out f.wav [--seed N] [--dur S]` |
| kokoro-tts | speech | installed | 0.97 | Apache-2.0 | 2026-11-17 | `ms tts "<text>" --out f.wav [--voice am_michael]` |
| parakeet-asr | speech | installed | 0.43 | CC-BY-4.0 | 2026-11-17 | `ms transcribe f.wav` |
| ace-step | music | installed | 8.63 | MIT | 2026-11-17 | `ms music gen --prompt "<text>" --dur <s> --out f.wav [--seed N] [--bpm N]` |
| sfx-kit | sfx | installed | 0.07 | CC0-1.0 | 2026-11-26 | `ms sfxkit find "<on-screen moment>" [--n 8] [--json] \| ms sfxkit show <id> \| ms sfxkit path` |
| earshot | sfx | installed | 0.3 | MIT | 2026-11-26 | `ms earshot make "<sound in words>" -o f.wav \| ms earshot sounds \| ms earshot <command> --help` |
| musetalk | video | installed | 5 | MIT | 2026-11-26 | `ms lipsync --video base.mp4 --audio line.wav --out out.mp4 [--fp16] [--batch 8]` |
| sound-index | sfx | installed | 0.2 | CC0-1.0 (SFX Kit) + earshot output (free for any use) | 2026-11-26 | `ms sounds find "<on-screen moment>" [--moment M] [--intensity soft\|medium\|hard] [--mood M] [--dur S] [--json] \| ms sounds show <id> \| ms sounds moments \| ms sounds path` |
| lemo-opuscar | video | installed | 0.4 | MIT (code); CC-BY-NC-4.0 docs and style prompts, with a permission to make own and client films; films made are ours | 2026-11-26 | `ms opuscar styles [words] \| ms opuscar show <slug> \| ms opuscar run core/render/video.mjs <page-dir> [--fps 24] [--out f.mp4] \| ms opuscar path` |
| voxcpm2 | speech | installed | 3.5 | Apache-2.0 (weights); MIT (mlx-audio) | 2026-11-26 | `ms clone "<text>" --out f.wav [--ref voice.wav [--ref-text T] \| --design "<voice>"] [--seed N] [--steps N]` |

## Not installed (known candidates)

Available on request only; nothing below is installed or has licence evidence saved, so neither is cleared by the licence gate yet.

- **FLUX via mflux** (kind `image`, local FLUX on MLX). Disk size unknown: the media-use skill notes (`~/.claude/skills/media-use/references/operations.md`) give RAM needs, not download sizes (about 8 GB available RAM for FLUX.1 schnell int4, about 32 GB for FLUX.2 Klein 4B int4). They also say the official FLUX repos are gated and that the tool points at community 4-bit re-uploads, so the licence must be checked before any install.
- **LTX** (kind `video`, LTX 2.3 on MLX via `dgrauet/ltx-2-mlx`). Disk size unknown: the notes only report a verified run on a 24 GB Mac (512x320, 33 frames, with audio). Licence not checked.

The install commands in the media-use notes (`~/.claude/skills/media-use/references/setup-providers.md`) create `~/.venvs/mflux` and clone `ltx-2-mlx` into the working directory, outside this toolkit, so they are not copied here and must not be run as written. To add either, follow "Adding a tool" in the media-studio skill (licence evidence, size gate, `ms run` install inside the toolkit, a manifest entry, a test, `ms` wiring). Measure the size first: the toolkit has only a few GB of budget headroom left.
