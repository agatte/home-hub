"""Rank local recordings for human review without identifying a speaker or transmitter."""

import struct

import numpy as np

from .receiver import LIMITS, RATE

_BIN = RATE // 100  # samples per 10 ms
_FRAME = 91 + 240 * 15  # 910 ms header plus 240 lines at 150 ms
_TONES = (1900, 1100, 1200, 1300)
_VIS = (1200, 1300, 1300, 1300, 1100, 1300, 1300, 1300, 1100, 1200)


def _samples(wav, mode):
    """Only the receiver's bounded 24 kHz mono PCM16, no metadata or resampling."""
    if not isinstance(wav, bytes) or not 44 < len(wav) <= 44 + 2 * RATE * LIMITS[mode]:
        return None
    if len(wav) % 2 or struct.unpack_from("<4sI8sIHHIIHH4sI", wav) != (
        b"RIFF",
        len(wav) - 8,
        b"WAVEfmt ",
        16,
        1,
        1,
        RATE,
        2 * RATE,
        2,
        16,
        b"data",
        len(wav) - 44,
    ):
        return None
    return np.frombuffer(wav, "<i2", offset=44)


def weather_score(wav: bytes) -> int:
    """Zero rejects weak evidence. Higher ranks favor clear, varying voice-band audio."""
    x = _samples(wav, "weather")
    if x is None or len(x) < RATE:
        return 0
    # Twenty millisecond windows give 50 Hz bins. Sample at most 500 frames.
    width = RATE // 50
    frames = x[: len(x) // width * width].reshape(-1, width)
    frames = frames[:: (len(frames) + 499) // 500].astype(np.float32)
    frames -= frames.mean(axis=1, keepdims=True)
    power = np.mean(frames**2, axis=1)
    low, high = np.percentile(power, [15, 85])
    if high < 24**2 or low > 0.6 * high:
        return 0  # Quiet or almost constant, including most open-channel noise.
    loud = frames[power > high * 0.25]
    spectrum = np.abs(np.fft.rfft(loud * np.hanning(width))) ** 2
    band = spectrum[:, 4:71]  # 200–3500 Hz
    fraction = band.sum(axis=1) / np.maximum(spectrum.sum(axis=1), 1)
    # A sinusoid can be well inside the band and even vary in amplitude.
    # Reject narrow whistles and alternating alert tones before ranking clips.
    local = band[:, :-2] + band[:, 1:-1] + band[:, 2:]
    focus = local.max(axis=1) / np.maximum(band.sum(axis=1), 1)
    baseline, typical, peak = np.percentile(focus, [10, 50, 75])
    if (peak < 0.24 and baseline < 0.17) or typical > 0.9:
        return 0  # Diffuse hiss or an isolated, possibly sweeping tone.
    peaks = band.argmax(axis=1)
    dominant = np.bincount(peaks, minlength=band.shape[1])
    if typical > 0.59 and np.sort(dominant)[-3:].sum() > 0.9 * len(loud):
        return 0
    clarity = float(np.median(fraction))
    if clarity < 0.52:
        return 0
    return int(round(100 * clarity * (1 - low / high)))


def _tones(bins):
    """Fraction of power at four Robot 36 control frequencies in each 10 ms bin."""
    phase = np.outer(_TONES, np.arange(_BIN) * (2 * np.pi / RATE))
    taps = np.stack([np.sin(phase), np.cos(phase)]).astype(np.float32)
    result = np.empty((len(_TONES), len(bins)), dtype=np.float32)
    for start in range(0, len(bins), 1000):
        # Limit workspace even over a 4-minute capture. Float before squaring.
        block = bins[start : start + 1000].astype(np.float32)
        energy = np.einsum("ij,ij->i", block, block)
        dft = np.einsum("ijk,nk->ijn", taps, block)
        strength = np.sum(dft**2, axis=0) * (2 / _BIN)
        result[:, start : start + len(block)] = strength / np.maximum(energy, 1)
    return result


def picture_score(wav: bytes) -> int:
    """Screen for the two leaders, VIS 8 and sync pulses of a complete Robot 36.

    A nonzero score only queues a possible picture. The browser still checks
    timing and decodes every line before the owner can choose to keep it.
    """
    x = _samples(wav, "picture")
    # The browser supports up to 105 ppm of sample clock drift (under 4 ms).
    if x is None or len(x) < _FRAME * _BIN - RATE // 250:
        return 0
    windows = x[: len(x) // _BIN * _BIN].reshape(-1, _BIN)
    energy = _tones(windows)
    leader, _, sync, _ = energy
    # Allow one bin for alignment at the end. Average the centers of both
    # 300 ms leaders and require a 1200 Hz break between them.
    starts = np.arange(len(leader) - _FRAME + 2)
    total = np.insert(leader.cumsum(dtype=np.float64), 0, 0)
    first = (total[starts + 29] - total[starts + 1]) / 28
    second = (total[starts + 60] - total[starts + 32]) / 28
    gap = np.maximum.reduce([sync[starts + i] for i in (29, 30, 31)])
    starts = starts[(first > 0.2) & (second > 0.2) & (gap > 0.1)]
    # Middle 10 ms of each 30 ms VIS symbol. Start, LSB first, parity, stop.
    expected = [_TONES.index(hz) for hz in _VIS]
    best = 0
    for start in starts:
        vis = energy[:, start + 62 : start + 92 : 3]
        if not np.array_equal(vis.argmax(axis=0), expected) or vis.max(axis=0).min() < 0.16:
            continue
        # A 9 ms sync may straddle two bins. Look either side of each
        # predicted pulse and require an actual drop during the image.
        rows = start + 91 + np.arange(240) * 15
        pulses = np.maximum.reduce([sync[rows - 1], sync[rows], sync[rows + 1]])
        hits = pulses > sync[rows + 6] + 0.10
        if hits.mean() < 0.90 or not hits[:3].any() or not hits[-3:].any():
            continue
        # Sample the luma and chroma scans as well. A header with a train
        # of isolated sync pulses and no picture should never be queued.
        scans = windows[np.concatenate([rows + 5, rows + 12])]
        spectrum = np.abs(np.fft.rfft(scans * np.hanning(_BIN))) ** 2
        band = spectrum[:, 14:25].sum(axis=1) / np.maximum(spectrum.sum(axis=1), 1)
        if (band > 0.25).mean() < 0.9:
            continue
        # Rank by residual amplitude, so cleaner candidates win even when
        # their control tones alone would score nearly identical power.
        header = (first[start] + second[start] + vis.max(axis=0).mean()) / 3
        strength = hits.mean() * (header + band.mean()) / 2
        best = max(best, round(100 * (1 - np.sqrt(max(0, 1 - strength)))))
    return int(best)
