#!/usr/bin/env python3
"""Procedural UI sound effects: numpy only, no samples, no models, no licence.

    ms sfx <preset> --out f.wav [--seed N] [--dur S]

Presets (default length): tick 0.06 s, pop 0.16 s, whoosh 0.8 s, ping 0.6 s,
stamp 0.45 s, riser 4 s, sting 1.8 s. `dur` sets the total length of any
preset: envelopes and sweeps stretch with it, pitches stay where they are.

The cues are meant for a dark, premium product film, so they are soft-edged
and low-fatigue: attacks are a fraction of a millisecond to a few milliseconds
(never a step), highs are rolled off, partials are few, and every render is
DC-free, fades in over 2 ms and out over 15 ms (first and last sample are 0),
and is peak-normalised to 0.88 (-1.1 dBFS). Level the cue in the mix, not here.

Seeds only touch what is random: the noise in tick, whoosh, stamp and riser,
and which note of a major pentatonic scale a pop plays (so a run of pops on a
growing graph does not repeat one pitch). Same preset + seed + dur + sr gives
the same samples every time. Use sr >= 22050: tones reach about 3.5 kHz.
"""
import argparse
import wave
from pathlib import Path

import numpy as np

SR = 48000
PEAK = 0.88  # output peak; the contract is <= 0.89 (about -1 dBFS)
PRESETS = ["tick", "pop", "whoosh", "ping", "stamp", "riser", "sting"]
DEFAULT_DUR = {
    "tick": 0.06, "pop": 0.16, "whoosh": 0.8, "ping": 0.6,
    "stamp": 0.45, "riser": 4.0, "sting": 1.8,
}
MAX_DUR = 60.0

# ---------------------------------------------------------------- building blocks


def _perc(t, tau, attack=0.002):
    """Soft percussive envelope: smooth rise (never a step), then exponential decay."""
    t = np.maximum(t, 0.0)
    return (1.0 - np.exp(-t / attack)) * np.exp(-t / tau)


def _sine(t, f, phase=0.0):
    return np.sin(2.0 * np.pi * f * t + phase)


def _unit(x):
    """Scale to unit standard deviation so layers can be balanced by their gains."""
    return x / (np.std(x) + 1e-12)


def _lowpass(x, fc, sr):
    """One-pole low-pass, 6 dB/octave: the gentle roll-off used on every noise layer."""
    a = 1.0 - np.exp(-2.0 * np.pi * fc / sr)
    acc, out = 0.0, []
    for v in x.tolist():
        acc += a * (v - acc)
        out.append(acc)
    return np.array(out)


def _sweep_bandpass(x, fc, q, sr):
    """State-variable band-pass (TPT form, stable while it moves) with a centre
    frequency per sample. Unity gain at the centre; low q gives a wide, soft band."""
    k = 1.0 / q
    ic1 = ic2 = 0.0
    out = []
    for v0, g in zip(x.tolist(), np.tan(np.pi * np.minimum(fc, 0.45 * sr) / sr).tolist()):
        a1 = 1.0 / (1.0 + g * (g + k))
        v3 = v0 - ic2
        v1 = a1 * ic1 + g * a1 * v3
        v2 = ic2 + g * a1 * ic1 + g * g * a1 * v3
        ic1 = 2.0 * v1 - ic1
        ic2 = 2.0 * v2 - ic2
        out.append(k * v1)
    return np.array(out)


def _bell(t, f, tau, onset=0.0, gain=1.0):
    """A struck-bell note: the fundamental, an octave partial and a faint
    inharmonic partial (2.76x) that dies quickest. Starts at `onset` seconds."""
    tt = t - onset
    return gain * (
        _perc(tt, tau, 0.0015) * _sine(t, f)
        + 0.2 * _perc(tt, tau * 0.5, 0.0015) * _sine(t, 2.0 * f)
        + 0.08 * _perc(tt, tau * 0.25, 0.0015) * _sine(t, 2.76 * f)
    )


# ---------------------------------------------------------------- presets
# Each builder gets t (seconds, one per sample), s (this render's length over
# the preset's default length, to scale decay times), an rng and the sample rate.


def _tick(t, s, rng, sr):
    # Dry UI tick: a 2.1 kHz damped tone, an octave-down "thock" under it and a
    # tiny noise grain, all through a 5.5 kHz roll-off so nothing is sharp.
    grain = _unit(_lowpass(rng.standard_normal(len(t)), 4000.0, sr))
    x = (
        _perc(t, 0.006 * s, 0.0004) * _sine(t, 2100.0)
        + 0.5 * _perc(t, 0.010 * s, 0.0006) * _sine(t, 1050.0)
        + 0.3 * _perc(t, 0.0015 * s, 0.0003) * grain
    )
    return _lowpass(x, 5500.0, sr)


def _pop(t, s, rng, sr):
    # Node pop: a round sine blip on a pentatonic note (A major pentatonic from
    # A4, chosen by the seed) with a quiet octave above and a soft sub below.
    # The pitch settles by 2 % over 12 ms, a water-drop bloom, not a sweep.
    f = 440.0 * 2.0 ** (int(rng.choice([0, 2, 4, 7, 9, 12, 14])) / 12.0)
    tau_bend = 0.012
    phase = 2.0 * np.pi * f * (t + 0.02 * tau_bend * (1.0 - np.exp(-t / tau_bend)))
    return (
        _perc(t, 0.04 * s, 0.003) * np.sin(phase)
        + 0.25 * _perc(t, 0.02 * s, 0.003) * np.sin(2.0 * phase)
        + 0.35 * _perc(t, 0.03 * s, 0.004) * _sine(t, f / 2.0)
    )


def _whoosh(t, s, rng, sr):
    # Noise through a wide (Q 0.9) band-pass that glides up from 300 Hz to
    # 2.4 kHz about 37 % in and settles back, under a matching swell: a pass-by,
    # not a laser. Some 500 Hz low-passed noise adds body, and two 4.5 kHz
    # one-pole stages (12 dB/octave) keep the top end dark.
    n = len(t)
    noise = rng.standard_normal(n)
    w = np.sin(np.pi * (np.arange(n) / n) ** 0.7)  # 0 -> 1 -> 0
    band = _unit(_sweep_bandpass(noise, 300.0 * 8.0 ** w, 0.9, sr))
    body = _unit(_lowpass(noise, 500.0, sr))
    return _lowpass(_lowpass(w ** 2 * (band + 0.4 * body), 4500.0, sr), 4500.0, sr)


def _ping(t, s, rng, sr):
    # Approval alert: one soft bell note at D6 (1174.7 Hz) doubled with a voice
    # 0.3 % sharp, so it shimmers at about 3.5 Hz instead of sounding like a beep.
    f = 1174.66
    return _bell(t, f, 0.16 * s) + 0.5 * _bell(t, f * 1.003, 0.16 * s)


def _stamp(t, s, rng, sr):
    # Verified stamp: a low thump (140 Hz settling to 65 Hz in 30 ms, then
    # ringing out), a 190 Hz mid body and a 450 Hz low-passed noise thud for the
    # warm low-mids (these carry it on laptop speakers), and a soft 3 kHz-rolled
    # click on top for the contact.
    tau_drop, f_hi, f_lo = 0.030 * s, 140.0, 65.0
    thump_phase = 2.0 * np.pi * (f_lo * t + (f_hi - f_lo) * tau_drop * (1.0 - np.exp(-t / tau_drop)))
    thud = _unit(_lowpass(_lowpass(rng.standard_normal(len(t)), 450.0, sr), 450.0, sr))
    click = _unit(_lowpass(rng.standard_normal(len(t)), 3000.0, sr))
    return (
        _perc(t, 0.14 * s, 0.003) * np.sin(thump_phase)
        + 0.7 * _perc(t, 0.08 * s, 0.003) * _sine(t, 190.0)
        + 0.6 * _perc(t, 0.06 * s, 0.002) * thud
        + 0.3 * _perc(t, 0.003 * s, 0.0004) * click
    )


def _riser(t, s, rng, sr):
    # Build into the outro: noise through a Q 1.4 band-pass climbing 200 Hz to
    # 3.6 kHz (exponentially, so it rises evenly to the ear) under a p^2 swell,
    # plus a two-octave sine rise 110 -> 440 Hz (a detuned twin gives slow
    # beating, a quiet octave adds air). It ends at full level: cut on the beat.
    n = len(t)
    p = np.arange(n) / n
    noise = _unit(_lowpass(_sweep_bandpass(rng.standard_normal(n), 200.0 * 18.0 ** p, 1.4, sr), 5000.0, sr))
    dur = n / sr
    phase = 2.0 * np.pi * 110.0 * dur * (4.0 ** p - 1.0) / np.log(4.0)
    tone = np.sin(phase) + 0.7 * np.sin(1.004 * phase) + 0.25 * np.sin(2.0 * phase)
    return 0.45 * p ** 2 * noise + 0.4 * p ** 1.5 * tone


def _sting(t, s, rng, sr):
    # Logo sting: an open D chord (D4 A4 D5 E5 A5, no third, so it sits with any
    # key the music lands in) strummed upward 30 ms apart, each a soft bell
    # note, over a D3 sine for weight. Higher notes ring shorter.
    notes = [  # Hz, onset s, decay s, gain
        (293.66, 0.00, 0.90, 0.80), (440.00, 0.03, 0.85, 0.80), (587.33, 0.06, 0.80, 0.70),
        (659.26, 0.09, 0.70, 0.65), (880.00, 0.12, 0.60, 0.60),
    ]
    x = 0.5 * _perc(t, 0.8 * s, 0.006) * _sine(t, 146.83)
    for f, onset, tau, gain in notes:
        x = x + _bell(t, f, tau * s, onset * s, gain)
    return x


_BUILDERS = {
    "tick": _tick, "pop": _pop, "whoosh": _whoosh, "ping": _ping,
    "stamp": _stamp, "riser": _riser, "sting": _sting,
}

# ---------------------------------------------------------------- public API


def synth(preset: str, seed: int = 0, dur: float | None = None, sr: int = SR) -> np.ndarray:
    """Render one cue as mono float32 with a peak of 0.88 (limit 0.89).

    Raises ValueError for an unknown preset or a dur outside 32 samples..60 s.
    """
    if preset not in PRESETS:
        raise ValueError(f"unknown preset {preset!r} (choose from: {', '.join(PRESETS)})")
    dur = DEFAULT_DUR[preset] if dur is None else dur
    if not (32 / sr <= dur <= MAX_DUR):
        raise ValueError(f"dur must be between 32 samples and {MAX_DUR:g} s (got {dur})")

    n = int(round(dur * sr))
    t = np.arange(n) / sr
    x = _BUILDERS[preset](t, dur / DEFAULT_DUR[preset], np.random.default_rng(seed), sr)

    x = x - np.mean(x)  # no DC offset
    fade_in, fade_out = min(int(0.002 * sr), n // 4), min(int(0.015 * sr), n // 4)
    x[:fade_in] *= 0.5 * (1.0 - np.cos(np.pi * np.arange(fade_in) / fade_in))  # 0 at sample 0
    x[n - fade_out:] *= 0.5 * (1.0 + np.cos(np.pi * np.arange(fade_out) / (fade_out - 1)))  # 0 at the last
    return (x * (PEAK / np.max(np.abs(x)))).astype(np.float32)


def write_wav(path: str, data: np.ndarray, sr: int = SR) -> None:
    """Write mono float data in [-1, 1] as 16-bit PCM (anything outside is clipped)."""
    data = np.asarray(data, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError("write_wav takes mono data (a 1-D array)")
    pcm = np.round(np.clip(data, -1.0, 1.0) * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ms sfx", description="Render a UI sound effect to a 48 kHz 16-bit mono WAV.")
    ap.add_argument("preset", choices=PRESETS)
    ap.add_argument("--out", required=True, help="output .wav path (missing folders are created)")
    ap.add_argument("--seed", type=int, default=0, help="noise / pop-pitch seed (default 0)")
    ap.add_argument("--dur", type=float, default=None, help="length in seconds (default: per preset, riser 4)")
    args = ap.parse_args(argv)
    try:
        x = synth(args.preset, seed=args.seed, dur=args.dur)
    except ValueError as e:
        ap.error(str(e))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_wav(out, x)
    print(f"wrote {out} ({len(x) / SR:.3f} s, {args.preset})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
