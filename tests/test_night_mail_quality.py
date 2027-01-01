"""Synthetic radio input only. No sound device, network or captured recordings."""

import io
import wave

import numpy as np
import pytest

from backend.services.night_mail.quality import picture_score, weather_score

RATE = 24000


def _wav(signal, rate=RATE):
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        f.writeframes(np.clip(signal, -32768, 32767).astype("<i2").tobytes())
    return out.getvalue()


@pytest.mark.parametrize("score", [weather_score, picture_score])
def test_unusable_pcm(score):
    assert score(b"") == score(None) == score(b"RIFF" * 17) == 0
    signal = np.ones(38 * RATE)
    assert score(_wav(signal, rate=48000)) == 0
    assert score(_wav(signal)[:-2]) == 0


def test_weather_favors_varying_voice_band_over_noise_and_alert_tones():
    t = np.arange(4 * RATE) / RATE
    rng = np.random.default_rng(123)
    noise = rng.standard_normal(len(t))
    envelope = 0.58 + 0.31 * np.sin(2 * np.pi * 3.2 * t) + 0.11 * np.sin(2 * np.pi * 8.1 * t)

    def tone(hz):
        return np.sin(2 * np.pi * np.cumsum(np.full_like(t, hz)) / RATE)

    for signal in (
        t * 0,
        noise * 5000,
        np.convolve(noise, np.ones(5) / 5, mode="same") * envelope * 5000,
        tone(1050) * 12000,
        (tone(853) + tone(960)) * envelope * 7000,
        tone(840 + 270 * np.sin(7 * t)) * envelope * 8000,
    ):
        assert weather_score(_wav(signal)) == 0

    # Moving harmonics with pauses, deliberately not a recording or speech.
    changing = (
        4200
        * envelope
        * sum(
            level * tone(hz + hz * 0.13 * np.sin(2 * np.pi * rate * t))
            for level, hz, rate in [
                (1, 210, 2),
                (1.2, 430, 1.6),
                (0.8, 790, 3.5),
                (0.7, 1350, 1.9),
                (0.52, 2350, 2.5),
            ]
        )
    )
    clear = weather_score(_wav(changing))
    noisy = weather_score(_wav(changing + 2400 * noise))
    assert type(clear) is int and 0 < noisy < clear <= 100
    assert weather_score(_wav(changing / 2000)) == 0


def _frame():
    # Robot 36 timing matches post/radio.js. Gray scan, alternating separators.
    leader = [(300, 1900), (10, 1200), (300, 1900), (30, 1200)]
    vis = [(30, 1100 if bit else 1300) for bit in (0, 0, 0, 1, 0, 0, 0, 1)]
    parts = leader + vis + [(30, 1200)]
    for row in range(240):
        parts.extend(
            [
                (9, 1200),
                (3, 1500),
                (88, 1900),
                (4.5, 2300 if row % 2 else 1500),
                (1.5, 1900),
                (44, 1900),
            ]
        )
    frequencies = np.concatenate([np.full(round(ms * 24), hz) for ms, hz in parts])
    return 11000 * np.sin(np.cumsum(frequencies * (2 * np.pi / RATE)))


def test_picture_search_finds_late_noisy_frame_with_clock_drift():
    frame = _frame()
    clean = picture_score(_wav(frame))
    shifted = np.interp(np.arange(len(frame)) * 1.00009, np.arange(len(frame)), frame)
    signal = np.r_[np.zeros(150 * RATE + 115), shifted, np.zeros(RATE)]
    noise = np.random.default_rng(7).normal(0, 1, len(signal))
    noisy = picture_score(_wav(signal + noise * 2300))
    clearer = picture_score(_wav(signal + noise * 300))
    assert type(clean) is int and 0 < noisy < clearer < clean <= 100


def test_picture_rejects_partial_wrong_vis_or_missing_scans():
    frame = _frame()
    assert picture_score(_wav(frame[:-RATE])) == 0
    assert picture_score(_wav(np.random.default_rng(9).normal(0, 8000, len(frame)))) == 0
    bad_parity = frame.copy()
    bad_parity[850 * 24 : 880 * 24] = 11000 * np.sin(2 * np.pi * 1300 * np.arange(30 * 24) / RATE)
    assert picture_score(_wav(bad_parity)) == 0
    for missing in (slice(0, 9 * 24), slice(12 * 24, None)):
        broken = frame.copy()
        broken[910 * 24 :].reshape(240, -1)[:, missing] = 0
        assert picture_score(_wav(broken)) == 0
