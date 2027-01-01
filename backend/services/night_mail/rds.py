"""Find stable public FM Program Service labels, never record a programme.

One decoder lives for one tune. Input is rtl_fm's unfiltered, little-endian
16-bit multiplex. The wide-FM audio preset filters out the subcarrier.
Use only group 0 for the eight-character label. No RadioText or error
repair. A repeated label is supplied by the broadcaster and may change.
"""

from functools import lru_cache
import re

# 47 CFR 73.201 US broadcast FM channel centres.
FREQUENCIES = tuple(range(88_100_000, 108_000_000, 200_000))
RATE = 228_000
_STEP = 12  # 19 kHz complex baseband, 16 samples per 1187.5-bit/s symbol.
_WINDOW = RATE  # Half a second of 16-bit samples, measured in bytes.


def valid_label(pi, ps):
    """Require a normalized PI and a small, printable subset of the RDS alphabet."""
    return (
        type(pi) is str
        and re.fullmatch(r"[0-9A-F]{4}", pi) is not None
        and pi not in ("0000", "FFFF")
        and type(ps) is str
        and re.fullmatch(r"[A-Za-z0-9 .-]{1,8}", ps) is not None
        and ps == ps.strip()
        and any(c.isalnum() for c in ps)
    )


@lru_cache(maxsize=1)
def _filters():
    import numpy as np

    # Translate 57 kHz to zero before decimation. Suppress the much stronger
    # stereo sidebands, ending at 53 kHz, and the programme below them.
    t = np.arange(-240, 241)
    fir = np.hamming(t.size) * np.sinc(2 * 2700 * t / RATE)
    mixer = fir * np.exp(-0.5j * np.pi * t)
    symbol = np.repeat([1.0, -1.0], 8)
    return mixer.astype(np.complex64), symbol.astype(np.float32), 1 << np.arange(25, -1, -1)


def _offset(block):
    # IEC 62106-1, shortened cyclic code. Reject even a single bad bit.
    while block.bit_length() > 10:
        block ^= 0x5B9 << (block.bit_length() - 11)
    return block


def _groups(samples):
    """Yield (last sample, PI, B, D) for complete four-block groups."""
    import numpy as np

    _, symbol, weights = _filters()
    matched = np.correlate(samples, symbol)
    phases = matched[: len(matched) // 16 * 16].reshape(-1, 16)
    # Reacquire the best clock phase twice a second to track sample clock error.
    phase = int(np.abs(phases).sum(axis=0).argmax())
    points = phases[:, phase]
    # A phase reversal between adjacent biphase symbols encodes a one.
    bits = (points[1:] * points[:-1].conj()).real < 0
    blocks = np.correlate(bits, weights)
    for i in range(len(blocks) - 78):
        a = int(blocks[i])
        if _offset(a) != 0x0FC:
            continue
        b, c, d = (int(blocks[i + n]) for n in (26, 52, 78))
        repeat_pi = b & (1 << 21)
        if (
            _offset(b) == 0x198
            and _offset(c) == (0x350 if repeat_pi else 0x168)
            and (not repeat_pi or c >> 10 == a >> 10)
            and _offset(d) == 0x1B4
        ):
            yield (i + 105) * 16 + phase - 1, a >> 10, b >> 10, d >> 10


class Listen:
    """Streaming receiver session. Retain only working filter state and label evidence."""

    mode = "fm"
    pcm = None

    def __init__(self, frequency, seconds):
        import numpy as np

        if type(frequency) is not int or frequency not in FREQUENCIES:
            raise ValueError("Choose a US broadcast FM channel.")
        if type(seconds) is not int or not 1 <= seconds <= 15:
            raise ValueError("Choose a short FM listen.")
        self.frequency = frequency
        self.seconds = seconds
        self.bins = [0] * seconds
        self.count = 0
        self._pi = ""
        self._pieces = [None] * 4
        self._copies = [0] * 4
        self._ambiguous = False
        self._last = -104 * 16
        self._used = 0
        self._tail = b""
        self._delay = np.zeros(_filters()[0].size - 1, dtype=np.float32)
        self._symbols = np.empty(0, dtype=np.complex64)

    def _collect(self, start):
        for sample, pi, header, pair in _groups(self._symbols):
            end = start + sample
            # Overlap by a full group across windows. Count each only once.
            if end - self._last < 103 * 16:
                continue
            self._last = end
            code = f"{pi:04X}"
            if self._pi and self._pi != code:
                self._ambiguous = True
            self._pi = code
            if header >> 12:
                continue
            self.bins[end // (RATE // _STEP)] += 1
            self.count += 1
            slot = header & 3
            if self._pieces[slot] not in (None, pair):
                self._ambiguous = True
            self._pieces[slot] = pair
            self._copies[slot] += 1

    def feed(self, data, elapsed):
        import numpy as np

        # Never accumulate the multiplex. Keep at most a 2.1 ms FIR delay,
        # a partial sample group and half a second plus overlap at baseband.
        total = self.seconds * RATE * 2
        data = memoryview(data)[: total - self._used]
        while len(data):
            length = min(16384, len(data), _WINDOW - self._used % _WINDOW)
            chunk = self._tail + data[:length].tobytes()
            self._used += length
            data = data[length:]
            n = len(chunk) // (2 * _STEP) * _STEP
            self._tail = chunk[n * 2 :]
            if not n:
                continue
            samples = np.concatenate((self._delay, np.frombuffer(chunk, "<i2", count=n)))
            self._delay = samples[-self._delay.size :].copy()
            taps = _filters()[0]
            windows = np.lib.stride_tricks.sliding_window_view(samples, taps.size)[::_STEP]
            filtered = np.einsum("ij,j->i", windows, taps)
            self._symbols = np.concatenate((self._symbols, filtered))
            if self._used % _WINDOW == 0:
                self._collect(self._used // (2 * _STEP) - self._symbols.size)
                self._symbols = self._symbols[-110 * 16 :].copy()
        if self._used == total:
            self._delay = self._symbols = None
            return True
        return False

    def status(self, elapsed):
        seconds = self._used / (2 * RATE)
        return {
            "mode": self.mode,
            "frequency": self.frequency,
            "seconds": self.seconds,
            "elapsed": round(seconds, 3),
            "count": self.count,
            "bins": self.bins[: int(seconds) + 1],
            "altitudes": [],
            "sample_rate": 0,
        }

    def result(self):
        if self._used != self.seconds * RATE * 2:
            raise ValueError("The FM listen is incomplete.")
        result = dict(self.status(self.seconds), pi="", ps="")
        if not self._ambiguous and min(self._copies) >= 2:
            raw = b"".join(piece.to_bytes(2, "big") for piece in self._pieces)
            label = raw.decode("ascii", errors="replace").strip(" ")
            if valid_label(self._pi, label):
                result.update(pi=self._pi, ps=label)
        return result
