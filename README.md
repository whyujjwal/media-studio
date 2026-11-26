# media-studio

One local toolkit for the audio and video models a content pipeline needs, installed once, in one folder, under a fixed disk budget, with licence evidence for every tool. It is the sound, voice, music and lip-sync layer of [content-engine](https://github.com/whyujjwal/content-engine), and works on its own through one command, `ms`.

| id | does | licence | size | command |
| --- | --- | --- | --- | --- |
| sfx-kit | 320 designed sound effects with sync points ([wyzowl/sfx-kit](https://github.com/wyzowl/sfx-kit)) | CC0 | 0.07 GB | `ms sfxkit find "logo reveal"` |
| earshot | sound effects rendered from words ([Leonxlnx/earshot](https://github.com/Leonxlnx/earshot)) | MIT | 0.3 GB | `ms earshot make "soft success chime" -o f.wav` |
| sfx-synth | procedural UI blips (own code) | MIT | 0.03 GB | `ms sfx pop --out f.wav` |
| sound-index | one search over all 1249 sounds above, measured and classified by on-screen moment | CC0 + earshot output | 0.2 GB | `ms sounds find "number lands" --dur 0.4` |
| kokoro-tts | voiceover, 41 voices incl. Hindi | Apache-2.0 | 1 GB | `ms tts "Hello" --out f.wav --voice af_heart` |
| voxcpm2 | voice cloning and voice design, 30 languages, 48 kHz ([openbmb/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2), 8-bit MLX) | Apache-2.0 | 3.5 GB | `ms clone "Hello" --ref voice.wav --out f.wav` |
| lemo-opuscar | 100 film styles made in code, with their renderer ([lemomo-ai/lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar)) | MIT code; style docs CC BY-NC with a permission for your own and client films | 0.4 GB | `ms opuscar styles risograph` |
| parakeet-asr | transcription (English) | CC-BY-4.0 | 0.4 GB | `ms transcribe f.wav` |
| ace-step | instrumental music, 10–120 s | MIT | 8.6 GB | `ms music gen --prompt "..." --dur 20 --out f.wav` |
| musetalk | lip-sync: re-voice a talking-head clip with new speech | MIT (see cautions) | 5 GB | `ms lipsync --video base.mp4 --audio line.wav --out out.mp4` |

Each tool's exact install steps, pinned versions, measured speed and memory are in `manifest.json`; `MANIFEST.md` is the readable summary; `docs/licenses/<id>.txt` holds the licence evidence and any cautions (read musetalk's before commercial use).

## Requirements

macOS on Apple silicon (tested on an M1 Max with 64 GB), Node 22+, [uv](https://docs.astral.sh/uv/), ffmpeg, git, Xcode command line tools (MuseTalk builds mmcv from source). ACE-Step needs 45–66 GB of unified memory; MuseTalk about 15 GB.

## Install

```bash
git clone https://github.com/whyujjwal/media-studio ~/Developer/media-studio
cd ~/Developer/media-studio
bin/ms doctor                 # checks node, uv, ffmpeg, disk and budget
bin/ms install sfx-kit        # then any of: earshot sound-index (after sfx-kit + earshot) kokoro-tts voxcpm2 lemo-opuscar parakeet-asr sfx-synth ace-step musetalk
```

`ms install <id>` runs that tool's pinned install steps from `manifest.json` and then `ms doctor`. Everything (Python interpreters, virtualenvs, model weights, caches) stays inside this folder: `ms run` points uv, Hugging Face, torch and npm caches here, and nothing touches PATH or your shell config. Call `ms` by its path, or alias it yourself.

## Rules the toolkit keeps

1. **Licence first.** A tool gets `docs/licenses/<id>.txt` (source, licence of code and weights, pinned revisions, verbatim excerpts, verdict) before it is installed. Non-commercial or gated weights are not installed; `ms doctor` fails on them.
2. **Disk budget.** `envs/`, `models/` and `cache/` may use at most 30 GB (`MS_BUDGET_GB`), and the disk keeps at least 10 GB free (`MS_MIN_FREE_GB`). `ms doctor` enforces both.
3. **Pinned and verified.** Code at fixed commits, weights at fixed revisions with sha256 where it matters; checkpoints load weights-only.
4. **Tested.** `bash tests/test_ms.sh`, `tests/test_sfx_libs.sh`, `tests/test_lipsync.sh` (fast); `MS_TEST_HEAVY=1` adds end-to-end runs.

Adding a tool: the steps are in `skill/SKILL.md` ("Adding a tool").

## Use it from Claude Code

Copy the skill so every session knows the toolkit and its rules:

```bash
mkdir -p ~/.claude/skills/media-studio && cp skill/SKILL.md ~/.claude/skills/media-studio/SKILL.md
```

## Responsible use

Voice and lip-sync tools are for your own voice and face, people who have consented, or avatars you hold the rights to. Label AI-generated people and AI music where you publish.

## Licence

The toolkit's own code is [Apache-2.0](LICENSE). Each installed tool and model keeps its own licence (see `docs/licenses/`).
