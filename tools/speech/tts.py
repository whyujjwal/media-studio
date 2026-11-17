#!/usr/bin/env python3
"""Local text to speech: Kokoro-82M (Apache-2.0) through ONNX Runtime on the CPU.

    ms tts "<text>" --out f.wav [--voice am_michael] [--speed 1.0]

Writes a 24 kHz 16-bit mono WAV; missing folders in --out are created. Nothing
touches the network: the model and the voices live in models/kokoro/.

Voices are named <language><gender>_<name>: am_michael is an American male, af_
American female, bf_/bm_ British, ef_/em_ Spanish, ff_ French, hf_/hm_ Hindi,
if_/im_ Italian, pf_/pm_ Brazilian Portuguese. The language of the text follows
the voice. An unknown voice lists the ones that are installed. Japanese and
Chinese voices (jf_ jm_ zf_ zm_) need Kokoro's own phonemiser, which this
install does not include, so they are refused.

Exit status: 0 done, 1 the model or the output file is unusable, 2 bad arguments.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR = ROOT / "models" / "kokoro"
MODEL = MODEL_DIR / "kokoro-v1.0.onnx"
VOICES = MODEL_DIR / "voices-v1.0.bin"
DEFAULT_VOICE = "am_michael"
# First letter of a voice name -> the espeak-ng language its text is read in.
LANGS = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "p": "pt-br"}


def fail(message, code=1):
    print(f"ms tts: {message}", file=sys.stderr)
    raise SystemExit(code)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ms tts", description="Speak text with a local Kokoro voice into a WAV file.")
    ap.add_argument("text", help="what to say (quote it)")
    ap.add_argument("--out", required=True, help="output .wav path (missing folders are created)")
    ap.add_argument("--voice", default=DEFAULT_VOICE, help=f"voice name (default {DEFAULT_VOICE})")
    ap.add_argument("--speed", type=float, default=1.0, help="speaking rate, 0.5 to 2.0 (default 1.0)")
    args = ap.parse_args(argv)

    if not args.text.strip():
        ap.error("the text is empty")
    if not 0.5 <= args.speed <= 2.0:
        ap.error(f"--speed must be between 0.5 and 2.0 (got {args.speed})")

    for f in (MODEL, VOICES):
        if not f.is_file():
            fail(f"missing model file {f} (see the install steps for id kokoro-tts in manifest.json)")

    # Heavy imports only now, so the checks above fail fast.
    try:
        import numpy as np
        import soundfile as sf
        from kokoro_onnx import Kokoro

        with np.load(VOICES) as voices:
            installed = sorted(voices.files)
    except Exception as e:
        fail(f"cannot load the Kokoro model files from {MODEL_DIR}: {e}")

    usable = [v for v in installed if v[0] in LANGS]
    if args.voice not in installed:
        ap.error(f"unknown voice '{args.voice}'; available voices: {', '.join(usable)}")
    if args.voice not in usable:
        ap.error(f"voice '{args.voice}' is not supported here (Japanese and Chinese need Kokoro's own phonemiser)")
    lang = LANGS[args.voice[0]]

    try:
        kokoro = Kokoro(str(MODEL), str(VOICES))
        audio, rate = kokoro.create(args.text, voice=args.voice, speed=args.speed, lang=lang)
    except ValueError as e:  # nothing speakable in the text, text too odd for the model
        ap.error(str(e))
    except Exception as e:
        fail(f"speech synthesis failed: {e}")

    out = Path(args.out)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out), np.clip(audio, -1.0, 1.0), rate, subtype="PCM_16")
    except Exception as e:
        fail(f"cannot write {out}: {e}")
    print(f"wrote {out} ({len(audio) / rate:.2f} s, {args.voice})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
