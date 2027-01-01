"""Synthetic FM multiplex only. No audio, hardware, station lists or network."""

import numpy as np
import pytest

from backend.services.night_mail import rds


def _block(word, offset):
    # Independent serial transmitter checkword generator, high bit first.
    check = 0
    for i in reversed(range(16)):
        feedback = ((word >> i) ^ (check >> 9)) & 1
        check = ((check << 1) & 1023) ^ (0x1B9 if feedback else 0)
    return f"{word:016b}{check ^ offset:010b}"


def _group(i, label=b"TEST-FM ", pi=0xA3B2, version_b=False, other=False, bad_pi=False):
    header = 0x440 | (0x800 if version_b else 0) | (0x2000 if other else 0) | i
    segment = int.from_bytes(label[2 * i : 2 * i + 2], "big")
    return (
        _block(pi, 252)
        + _block(header, 408)
        + (_block(pi ^ int(bad_pi), 848) if version_b else _block(0xCDCD, 360))
        + _block(segment, 436)
    )


def _multiplex(groups, seconds=1, ppm=0, noise=0, phase=0.0, level=285):
    # Biphase impulses, 100% roll-off cosine filter, suppressed carrier,
    # stronger mono, pilot and stereo tones. 19 kHz pilot and data share a clock.
    bits = "010111001100" + "".join(groups)
    data = np.array(list(bits), dtype=np.int8)
    values = 1 - 2 * (np.cumsum(data) % 2)
    chips = np.zeros(len(data) * 16)
    chips[::16], chips[8::16] = values, -values
    f = np.fft.rfftfreq(len(chips), 1 / 19_000)
    shape = np.cos(np.minimum(f / 2375, 1) * np.pi / 2)
    wave = np.fft.irfft(np.fft.rfft(chips) * shape)
    t = np.arange(228_000 * seconds) * ((1 + ppm / 1e6) / 228_000)
    shaped = np.interp(t * 19_000, np.arange(wave.size), wave, right=0) / np.max(np.abs(wave))
    x = 4800 * np.sin(2 * np.pi * 1350 * t) + 1000 * np.sin(2 * np.pi * 19_000 * t)
    x += 2400 * np.cos(2 * np.pi * 38_000 * t) * np.sin(2 * np.pi * 14_700 * t)
    x += level * shaped * np.cos(2 * np.pi * 57_000 * t + phase)
    x += np.random.default_rng(845).normal(0, noise, len(t))
    return np.clip(x, -32768, 32767).astype("<i2").tobytes()


def _run(data, size=15363):
    decoder = rds.Listen(93_500_000, len(data) // (2 * rds.RATE))
    for i in range(0, len(data), size):
        assert decoder.feed(data[i : i + size], 0) is (i + size >= len(data))
        view = decoder.status(0)
        assert sum(view["bins"]) == view["count"]
        assert "pi" not in view and "ps" not in view and "wav" not in view
    return decoder.result()


@pytest.mark.parametrize("ppm,phase", [(-100, 1.57), (63, 3.01), (100, -0.1)])
def test_recovers_repeated_service_on_shifted_noisy_stereo(ppm, phase):
    # Interleave unrelated groups. Each complete type 0 is counted once,
    # even when the same group spans a filter window boundary.
    groups = [_group(i % 4, version_b=i % 3 == 1, other=i % 5 == 4) for i in range(22)]
    row = _run(_multiplex(groups, seconds=2, ppm=ppm, phase=phase, noise=110))
    assert row == dict(
        mode="fm",
        seconds=2,
        elapsed=2,
        frequency=93_500_000,
        pi="A3B2",
        ps="TEST-FM",
        bins=[9, 9],
        count=18,
        sample_rate=0,
        altitudes=[],
    )


@pytest.mark.parametrize(
    "groups",
    [
        [_group(i) for i in range(4)],  # once is not enough
        [_group(i % 3) for i in range(10)],  # plenty of groups, missing one pair
        [_group(i % 4, other=True) for i in range(10)],  # radio text
        [_group(i % 4, version_b=True, bad_pi=True) for i in range(10)],
        [_group(i % 4) for i in range(8)] + [_group(0, pi=0x1122)],
        [_group(i % 4) for i in range(8)] + [_group(2, label=b"TEST 9.5")],
        [_group(i % 4, label=b"\xffEST-FM ") for i in range(8)],
    ],
)
def test_abstain_on_missing_or_conflicting_labels(groups):
    row = _run(_multiplex(groups))
    assert row["pi"] == row["ps"] == ""


@pytest.mark.parametrize("bad_bit", [0, 38, 72, 103])
def test_any_corrupt_block_invalidates_the_whole_group(bad_bit):
    groups = []
    for i in range(10):
        group = list(_group(i % 4))
        group[bad_bit] = str(1 - int(group[bad_bit]))
        groups.append("".join(group))
    row = _run(_multiplex(groups))
    assert row["count"] == 0 and row["pi"] == row["ps"] == ""


def test_no_rds_no_identity_and_validated_channel_grid():
    assert rds.FREQUENCIES == tuple(range(88_100_000, 108_000_000, 200_000))
    for args in [(88_000_000, 1), (108_100_000, 2), (90_100_000, True), (90_100_000, 16)]:
        with pytest.raises(ValueError):
            rds.Listen(*args)
    for data in (bytes(rds.RATE * 2), _multiplex([], noise=3300, level=0)):
        row = _run(data)
        assert row["count"] == 0 and row["pi"] == row["ps"] == ""


def test_result_requires_finished_tune_and_rejects_untrusted_values():
    tune = rds.Listen(88_100_000, 1)
    assert tune.feed(b"x", 0) is False
    with pytest.raises(ValueError):
        tune.result()
    assert tune.feed(bytes(2 * rds.RATE + 600), 0) is True
    assert tune.result()["elapsed"] == 1 and tune.pcm is None
    assert rds.valid_label("123A", "99.5 FM")
    for bad in ("A BC", "FFFF", "0000", "123a", None):
        assert not rds.valid_label(bad, "TEST")
    for bad in ("<script>", "TOO MUCH!", "T\n", "  X", ".", "", None):
        assert not rds.valid_label("CAFE", bad)


def test_only_validated_labels_reach_the_shared_book(monkeypatch):
    import io
    import threading
    from unittest.mock import Mock

    from backend.services.night_mail import library, packets, receiver

    # Keep the real reader and observation builder. Replace the USB device,
    # sleep lock, system utilities and storage with in-memory equivalents.
    monkeypatch.setattr(receiver, "_linux_tuner", lambda: ("detected", "accessible", None))
    monkeypatch.setattr(receiver, "_linux_bin", lambda mode: "/mock/rtl_fm")
    monkeypatch.setattr(
        receiver,
        "health",
        lambda: {"available": {"fm": True}, "usb": "detected", "driver": "accessible"},
    )
    monkeypatch.setattr(receiver.os, "set_blocking", Mock())
    process = Mock(**{"poll.return_value": None})
    process.stdout = Mock()
    process.stderr.read.return_value = None
    start = Mock(return_value=process)
    monkeypatch.setattr(receiver, "_launch", start)
    monkeypatch.setattr(receiver, "_finish", Mock())
    guard = Mock(**{"poll.return_value": None})

    def listen(n):
        data = _multiplex([_group(i % 4) for i in range(n)])
        process.stdout.read.side_effect = io.BytesIO(data).read
        return receiver.capture("fm", 99_500_000, 1, threading.Event(), held=guard)

    sample = listen(9)
    start.assert_called_once_with(
        ["/mock/rtl_fm", "-d", "0", "-M", "fm", "-f", "99500000", "-s", "228000", "-"]
    )
    record = packets.observation(sample, 0, 1_700_000_000_000)
    shelf = library.Shelf(None)
    try:
        row = packets.store(shelf, record, None)
        assert row["pi"] == "A3B2" and row["ps"] == "TEST-FM"
        assert shelf.letters() == [row]
        with pytest.raises(library.Invalid):
            shelf.media(row["id"])
        assert packets.parse(packets.wire(row, None)) == (record, None)
        for bad in (dict(ps="<iframe>"), dict(count=7, bins=[7]), dict(wav="audio")):
            with pytest.raises(library.Invalid):
                packets.validate({**record, **bad}, None)
        with pytest.raises(library.Invalid):
            packets.validate(record, b"no media")
        incomplete = listen(7)
        assert incomplete["count"] == 7
        assert packets.observation(incomplete, 0, 1_700_000_100_000) is None
        assert shelf.letters() == [row]
    finally:
        shelf.close()
