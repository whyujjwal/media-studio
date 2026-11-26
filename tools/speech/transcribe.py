#!/usr/bin/env python3
"""Local speech to text: NVIDIA Parakeet (CC-BY-4.0) on Apple silicon through MLX.

    ms transcribe f.wav

Prints the transcript on stdout and nothing else there (warnings go to stderr).
Any audio or video file ffmpeg can decode works. The model is
mlx-community/parakeet-tdt_ctc-110m, read from the toolkit's own Hugging Face
cache (models/hf) and never fetched at use time. English only.

Exit status: 0 done, 1 the model or the audio is unusable, 2 bad arguments.
"""
import os

# Offline for good: the model is installed once by the manifest's install steps.
# This has to be set before huggingface_hub is imported.
os.environ["HF_HUB_OFFLINE"] = "1"

import argparse
import re
import sys
from pathlib import Path

MODEL_ID = "mlx-community/parakeet-tdt_ctc-110m"
# The exact snapshot whose files are listed (with sha256) in docs/licenses/parakeet-asr.txt.
REVISION = "d62547387c356a1ab6bb3d85d98b2103f655282e"
CHUNK_SECONDS = 120.0  # long files are decoded in chunks of this length...
OVERLAP_SECONDS = 15.0  # ...which overlap, so words on a seam are not lost
CONTROL_TOKEN = re.compile(r"<unk>|<pad>|<\|[^|>]*\|>")  # vocabulary markers that are not text


def fail(message, code=1):
    print(f"ms transcribe: {message}", file=sys.stderr)
    raise SystemExit(code)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ms transcribe", description="Transcribe an audio or video file with a local Parakeet model.")
    ap.add_argument("audio", help="the file to transcribe (wav, mp3, m4a, mp4, ... anything ffmpeg decodes)")
    ap.add_argument("--json", action="store_true", help="print JSON: text plus every word with start/end seconds (for captions)")
    args = ap.parse_args(argv)

    audio = Path(args.audio)
    if not audio.is_file():
        ap.error(f"not a file: {audio}" if audio.exists() else f"no such file: {audio}")

    # Heavy imports only now, so the check above fails fast.
    try:
        from huggingface_hub import hf_hub_download
        from parakeet_mlx import from_pretrained
    except Exception as e:
        fail(f"cannot load the speech environment (envs/speech, manifest id parakeet-asr): {e}")
    try:
        # (snapshot_download refuses a snapshot that lacks the tokenizer files this tool never reads)
        config = hf_hub_download(MODEL_ID, "config.json", revision=REVISION, local_files_only=True)
        hf_hub_download(MODEL_ID, "model.safetensors", revision=REVISION, local_files_only=True)
        snapshot = str(Path(config).parent)
    except Exception:
        fail(f"the Parakeet model {MODEL_ID}@{REVISION[:8]} is not in {os.environ.get('HF_HOME', 'the Hugging Face cache')}; "
             "see the install steps for id parakeet-asr in manifest.json")
    try:
        model = from_pretrained(snapshot)
    except Exception as e:
        fail(f"cannot load the Parakeet model from {snapshot}: {e}")

    try:
        result = model.transcribe(audio, chunk_duration=CHUNK_SECONDS, overlap_duration=OVERLAP_SECONDS)
    except Exception as e:
        # load_audio wraps an ffmpeg failure in a RuntimeError whose text is ffmpeg's whole stderr.
        reason = str(e).strip().splitlines()[-1] if str(e).strip() else type(e).__name__
        fail(f"cannot transcribe {audio}: {reason}")

    text = " ".join(CONTROL_TOKEN.sub("", result.text).split())
    if not text:
        print(f"ms transcribe: no speech found in {audio}", file=sys.stderr)
    if args.json:
        import json
        words = []
        for sentence in result.sentences:
            for tok in sentence.tokens:
                piece = CONTROL_TOKEN.sub("", tok.text)
                if not piece.strip():
                    continue
                # A token that starts with a space begins a new word; others continue it.
                if piece.startswith(" ") or not words:
                    words.append({"text": piece.strip(), "start": round(float(tok.start), 3), "end": round(float(tok.end), 3)})
                else:
                    words[-1]["text"] += piece
                    words[-1]["end"] = round(float(tok.end), 3)
        print(json.dumps({"text": text, "words": words}, ensure_ascii=False))
        return 0
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
