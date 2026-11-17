"""Tests for the procedural sound-effect synth.

    envs/sfx/bin/pytest tools/sfx

Everything here is a measurable property (length, level, determinism, file
format, edge cleanliness, rough spectral shape); none of it can say how a cue
sounds, only that it is the right size, clean and in the intended register.
"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

import synth

SR = 48000
HERE = Path(__file__).resolve().parent

# Seconds, (min, max), for the default length of each preset. riser is
# checked separately: it follows `dur` (default 4 s).
LENGTH_RANGES = {
    "tick": (0.03, 0.15),
    "pop": (0.08, 0.3),
    "whoosh": (0.4, 1.2),
    "ping": (0.3, 1.0),
    "stamp": (0.2, 0.8),
    "sting": (0.8, 3.0),
}
ALL = ["tick", "pop", "whoosh", "ping", "stamp", "riser", "sting"]


def spectrum(x, sr=SR):
    """(freqs, power) of x, zero-padded for a finer frequency grid."""
    n = 1 << 17
    power = np.abs(np.fft.rfft(x.astype(np.float64), n=n)) ** 2
    return np.fft.rfftfreq(n, 1 / sr), power


def band_fraction(x, lo, hi):
    f, p = spectrum(x)
    return p[(f >= lo) & (f < hi)].sum() / p.sum()


def rms(x):
    return float(np.sqrt(np.mean(np.square(x.astype(np.float64)))))


@pytest.fixture(scope="module")
def sounds():
    """One default render of every preset, shared by the tests below."""
    return {p: synth.synth(p) for p in ALL}


def test_presets_are_the_documented_seven():
    assert synth.PRESETS == ALL


@pytest.mark.parametrize("preset", sorted(LENGTH_RANGES))
def test_default_length_is_in_range(sounds, preset):
    lo, hi = LENGTH_RANGES[preset]
    seconds = len(sounds[preset]) / SR
    assert lo <= seconds <= hi, f"{preset} is {seconds:.3f} s, wanted {lo}-{hi} s"


def test_riser_defaults_to_four_seconds(sounds):
    assert abs(len(sounds["riser"]) / SR - 4.0) <= 0.05


@pytest.mark.parametrize("dur", [2.0, 3.0, 6.0])
def test_riser_length_follows_dur(dur):
    assert abs(len(synth.synth("riser", dur=dur)) / SR - dur) <= 0.05


@pytest.mark.parametrize("preset", ALL)
def test_dur_sets_the_length_of_every_preset(preset):
    x = synth.synth(preset, dur=0.5)
    assert abs(len(x) - round(0.5 * SR)) <= 1
    assert rms(x) > 0.01


def test_sample_rate_scales_the_length():
    assert abs(len(synth.synth("ping", sr=24000)) - len(synth.synth("ping")) // 2) <= 1


@pytest.mark.parametrize("preset", ALL)
def test_output_is_mono_float32_and_finite(sounds, preset):
    x = sounds[preset]
    assert isinstance(x, np.ndarray)
    assert x.dtype == np.float32
    assert x.ndim == 1
    assert np.isfinite(x).all()


@pytest.mark.parametrize("preset", ALL)
def test_peak_is_at_most_minus_one_dbfs(sounds, preset):
    assert np.max(np.abs(sounds[preset])) <= 0.89


@pytest.mark.parametrize("preset", ALL)
def test_rms_is_audible(sounds, preset):
    assert rms(sounds[preset]) > 0.01


@pytest.mark.parametrize("preset", ALL)
def test_same_seed_gives_identical_arrays(preset):
    assert np.array_equal(synth.synth(preset, seed=7), synth.synth(preset, seed=7))


def test_different_seeds_differ_for_whoosh():
    assert not np.array_equal(synth.synth("whoosh", seed=1), synth.synth("whoosh", seed=2))


def test_pop_pitch_varies_with_seed():
    renders = {synth.synth("pop", seed=s).tobytes() for s in range(8)}
    assert len(renders) > 1


@pytest.mark.parametrize("preset", ALL)
def test_no_dc_offset(sounds, preset):
    assert abs(float(np.mean(sounds[preset]))) < 0.002


@pytest.mark.parametrize("preset", ALL)
def test_starts_and_ends_at_zero(sounds, preset):
    x = sounds[preset]
    assert abs(float(x[0])) < 1e-4
    assert abs(float(x[-1])) < 1e-4


@pytest.mark.parametrize("preset", ALL)
def test_edges_are_faded_not_cut(sounds, preset):
    # The first and last 0.1 ms must still be near silent, so the cue ramps in
    # and out instead of jumping (a jump is a click).
    x = sounds[preset]
    assert np.max(np.abs(x[:5])) < 0.01
    assert np.max(np.abs(x[-5:])) < 0.01


def test_unknown_preset_raises_value_error():
    with pytest.raises(ValueError, match="unknown preset"):
        synth.synth("kazoo")


@pytest.mark.parametrize("dur", [0, -1.0])
def test_non_positive_dur_raises_value_error(dur):
    with pytest.raises(ValueError):
        synth.synth("tick", dur=dur)


# -- the intended register of each cue (rough spectral shape) ---------------

def test_tick_rolls_off_the_highs(sounds):
    assert band_fraction(sounds["tick"], 8000, SR / 2) < 0.01


def test_stamp_is_warm(sounds):
    x = sounds["stamp"]
    assert band_fraction(x, 0, 1000) > 0.9
    assert band_fraction(x, 100, 500) > 0.3  # the low-mids that laptop speakers can play
    assert band_fraction(x, 4000, SR / 2) < 0.001


def test_pop_is_a_clear_pitch(sounds):
    f, p = spectrum(sounds["pop"])
    assert 300 <= f[np.argmax(p)] <= 1500


def test_ping_sits_above_a_kilohertz(sounds):
    f, p = spectrum(sounds["ping"])
    assert 1000 <= f[np.argmax(p)] <= 1500


def test_riser_gets_louder_towards_the_end(sounds):
    x = sounds["riser"]
    q = len(x) // 4
    assert rms(x[-q:]) > 3 * rms(x[:q])


def test_whoosh_is_noise_not_a_tone(sounds):
    f, p = spectrum(sounds["whoosh"])
    # no single frequency carries more than 2% of the energy
    assert p.max() / p.sum() < 0.02


def test_whoosh_and_riser_stay_dark(sounds):
    assert band_fraction(sounds["whoosh"], 6000, SR / 2) < 0.05
    assert band_fraction(sounds["riser"], 6000, SR / 2) < 0.05


# -- write_wav ---------------------------------------------------------------

def read_wav(path):
    with wave.open(str(path), "rb") as w:
        meta = (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes())
        raw = w.readframes(w.getnframes())
    return meta, np.frombuffer(raw, dtype="<i2")


def test_write_wav_is_16_bit_mono_pcm(tmp_path, sounds):
    path = tmp_path / "ping.wav"
    synth.write_wav(str(path), sounds["ping"])
    (channels, width, rate, frames), pcm = read_wav(path)
    assert (channels, width, rate) == (1, 2, SR)
    assert frames == len(sounds["ping"])
    assert np.max(np.abs(pcm.astype(np.float64) / 32767 - sounds["ping"])) <= 1 / 32767


def test_write_wav_honours_sample_rate(tmp_path):
    path = tmp_path / "t.wav"
    synth.write_wav(str(path), synth.synth("tick", sr=44100), sr=44100)
    assert read_wav(path)[0][2] == 44100


def test_write_wav_clips_instead_of_wrapping(tmp_path):
    path = tmp_path / "loud.wav"
    synth.write_wav(str(path), np.array([0.0, 2.0, -2.0, 0.0], dtype=np.float32))
    assert read_wav(path)[1].tolist() == [0, 32767, -32767, 0]


def test_write_wav_rejects_non_mono(tmp_path):
    with pytest.raises(ValueError):
        synth.write_wav(str(tmp_path / "s.wav"), np.zeros((10, 2), dtype=np.float32))


# -- command line ------------------------------------------------------------

def cli(*args):
    return subprocess.run(
        [sys.executable, str(HERE / "synth.py"), *args], capture_output=True, text=True
    )


def test_cli_writes_a_wav(tmp_path):
    out = tmp_path / "sub" / "tick.wav"
    r = cli("tick", "--out", str(out))
    assert r.returncode == 0, r.stderr
    (channels, width, rate, frames), _ = read_wav(out)
    assert (channels, width, rate) == (1, 2, SR)
    assert 0.03 <= frames / SR <= 0.15


def test_cli_passes_seed_and_dur(tmp_path):
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    assert cli("whoosh", "--out", str(a), "--seed", "3", "--dur", "0.6").returncode == 0
    assert cli("whoosh", "--out", str(b), "--seed", "4", "--dur", "0.6").returncode == 0
    (_, _, _, frames), pcm_a = read_wav(a)
    assert abs(frames - round(0.6 * SR)) <= 1
    assert not np.array_equal(pcm_a, read_wav(b)[1])


def test_cli_rejects_an_unknown_preset(tmp_path):
    r = cli("kazoo", "--out", str(tmp_path / "k.wav"))
    assert r.returncode == 2
    assert "kazoo" in r.stderr
    assert not (tmp_path / "k.wav").exists()


def test_cli_requires_out():
    assert cli("tick").returncode == 2
