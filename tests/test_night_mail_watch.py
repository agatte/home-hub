"""End-to-end watch time is virtual. Nothing here opens a USB device or the network."""

from contextlib import contextmanager
import io
import struct
import threading
import time
import wave
import zlib

import pytest

from backend.services.night_mail import library, packets, quality, receiver, watch
from backend.services.night_mail.book import Book


class Clock:
    def __init__(self):
        self.began = int(time.time()) - 86400
        self.elapsed = 0.0

    def monotonic(self):
        return self.elapsed

    def time(self):
        return self.began + self.elapsed


class Tuner:
    def __init__(self):
        self.clock = Clock()
        self.operations = []
        self.held = False
        self.ended = False
        self.alert = threading.Event()
        self.pause = False
        self.problem = None
        self.quiet = False
        self.available = dict.fromkeys(receiver.FREQUENCIES, True)

    def health(self):
        return dict(usb="detected", driver="accessible", available=self.available)

    @contextmanager
    def keep_awake(self, event):
        assert not self.held
        self.held = True
        try:
            yield self
        finally:
            self.held = False
            self.ended = True

    def poll(self):
        return None

    def capture(self, mode, frequency, seconds, stop, update, *, held):
        assert self.held and held is self
        receiver._command(mode, frequency, seconds)
        self.operations.append((mode, frequency, self.clock.elapsed))
        self.alert.set()
        if self.pause:
            stop.wait(2)
            receiver._check_stop(stop)
        self.clock.elapsed += 1
        if self.problem and self.problem.code == "timeout" and mode == "fm":
            raise self.problem
        if self.problem and self.problem.code != "timeout" and len(self.operations) > 2:
            raise self.problem
        update({"elapsed": 0})
        self.clock.elapsed += seconds
        receiver._check_stop(stop)
        if mode in ("weather", "picture"):
            stream = io.BytesIO()
            with wave.open(stream, "wb") as f:
                f.setparams((1, 2, 24000, seconds * 24000, "NONE", ""))
                f.writeframes(bytes(seconds * 48000))
            return dict(
                mode=mode,
                frequency=frequency,
                seconds=seconds,
                count=0,
                altitudes=[],
                bins=[0] * seconds,
                wav=stream.getvalue(),
            )
        n = 0 if self.quiet else 10
        record = dict(
            mode=mode,
            frequency=frequency,
            seconds=seconds,
            count=n,
            altitudes=[0] * 6 if mode == "air" else [],
            bins=[n] + [0] * (seconds - 1),
        )
        if mode == "fm":
            record.update(pi="ABCD" if n else "", ps="SAMPLE" if n else "")
        return record


def request(**more):
    return dict(dict(minutes=5, site=4159000, whip="scope", water=False), **more)


def fixture(monkeypatch):
    tuner = Tuner()
    book = Book(None, tuner)
    book.station.clock = tuner.clock
    monkeypatch.setattr(
        watch._Deadline,
        "wait",
        lambda s, seconds: setattr(s.clock, "elapsed", s.clock.elapsed + seconds) or s.is_set(),
    )
    return book, tuner


def complete(book):
    book.station.thread.join(5)
    assert not book.station.thread.is_alive()
    return book.dispatch("report", {})


def test_unattended_watch_keeps_best_reports_and_requires_each_review(monkeypatch):
    book, tuner = fixture(monkeypatch)
    monkeypatch.setattr(quality, "weather_score", lambda wav: 60)
    initial = book.dispatch("watch", request(water=True))
    assert initial["status"] == "listening"
    # No polling while away.
    result = complete(book)
    assert result["status"] == "review"
    assert result["watch"]["reviews"] == 2
    assert result["watch"]["outcome"] == "complete"
    assert tuner.ended and not tuner.held and 268 <= tuner.clock.elapsed <= 300
    assert {m for m, _, _ in tuner.operations} == {"air", "sea", "weather", "fm"}
    signals = book.dispatch("signals", {})["signals"]
    assert {r["mode"] for r in signals} == {"air", "sea", "fm"}
    for record in signals:
        assert record["site"] == 4159000
        assert packets.parse(packets.wire(record, None))[0]["start"] == record["start"]
    with pytest.raises(library.Conflict):
        book.dispatch("watch", request())
    with pytest.raises(library.Conflict):
        book.dispatch(
            "listen",
            dict(
                mode="air", frequency=1090000000, seconds=30, replaceGeneration=result["generation"]
            ),
        )
    first = {"generation": result["generation"]}
    wav = book.dispatch("review", first)
    with pytest.raises(library.Invalid):
        book.dispatch("keep", first)
    other = book.dispatch("keep", dict(**first, weather=True))
    assert other["watch"]["reviews"] == 1 and other["generation"] != result["generation"]
    with pytest.raises(library.Invalid):
        book.dispatch("skip", first)
    with pytest.raises(library.Invalid):
        book.dispatch("keep", dict(**first, weather=True))
    saved = book.dispatch("signals", {})["signals"]
    clip = next(r for r in saved if r["mode"] == "weather")
    assert book.dispatch("media", {"id": clip["id"]}) == wav
    final = book.dispatch("skip", {"generation": other["generation"]})
    assert final["status"] == "finished" and final["watch"]["reviews"] == 0
    assert set(final["watch"]["saved"]) == {r["id"] for r in signals} | {clip["id"]}
    assert book.shelf.load()["rev"] == 0
    book.close()


@pytest.mark.parametrize("announced", [True, False])
def test_watch_reserves_only_announced_picture_slot(monkeypatch, announced):
    book, tuner = fixture(monkeypatch)
    guide = book.dispatch("outlook", {"site": 4159000})
    at = tuner.clock.began * 1000 + 60000
    guide["passes"] = [dict(announced=announced, start=at, end=at + 210000, frequency=437550000)]
    monkeypatch.setattr(quality, "picture_score", lambda wav: 42)
    book.station.watch(guide, request(whip="long"))
    report = complete(book)
    assert tuner.ended
    if announced:
        assert ("picture", 437550000, 60) in tuner.operations
        assert report["mode"] == "picture" and report["watch"]["reviews"] == 1
        assert report["start"] == at + 1000
        with pytest.raises(library.Invalid):
            book.dispatch("keep", {"generation": report["generation"], "weather": True})
    else:
        assert not any(m == "picture" for m, _, _ in tuner.operations)
    book.close()


def test_stop_arrives_before_start_or_response():
    tuner = Tuner()
    tuner.pause = True
    book = Book(None, tuner)
    early = dict(requestId="a" * 32)
    late = dict(requestId="b" * 32)
    book.dispatch("stop", early)
    with pytest.raises(library.Conflict):
        book.dispatch("watch", request(**early))
    assert not tuner.operations
    book.dispatch("watch", request(**late))
    assert tuner.alert.wait(1)
    book.dispatch("stop", early)
    assert not book.station.event.is_set()
    book.dispatch("stop", late)
    assert complete(book)["watch"]["outcome"] == "stopped"
    with pytest.raises(library.Conflict):
        book.dispatch("watch", request(**late))
    book.close()


def test_stop_while_phone_away_and_shutdown():
    tuner = Tuner()
    tuner.pause = True
    book = Book(None, tuner)
    started = book.dispatch("watch", request())
    assert tuner.alert.wait(1)
    with pytest.raises(library.Conflict):
        book.dispatch("watch", request())
    with pytest.raises(library.Conflict):
        book.dispatch("listen", dict(mode="air", frequency=1090000000, seconds=30))
    book.dispatch("stop", {"generation": started["generation"] - 1})
    assert not book.station.event.is_set()
    book.dispatch("stop", {"generation": started["generation"]})
    assert complete(book)["watch"]["outcome"] == "stopped"
    assert tuner.ended and book.shelf.letters() == []
    tuner.alert.clear()
    book.dispatch("watch", request())
    assert tuner.alert.wait(1)
    book.close()
    assert not tuner.held and not book.station.thread.is_alive()
    with pytest.raises(library.Conflict):
        book.dispatch("watch", request())


def test_error_after_completed_reports_keeps_them(monkeypatch):
    book, tuner = fixture(monkeypatch)
    tuner.problem = receiver.ReceiverError("disconnected", "Disconnected.")
    book.dispatch("watch", request(whip="short"))
    report = complete(book)["watch"]
    assert tuner.ended and report["outcome"] == "error" and report["message"] == "Disconnected."
    assert len(report["saved"]) == 2
    book.close()


def test_optional_timeout_does_not_cost_picture_window(monkeypatch):
    book, tuner = fixture(monkeypatch)
    tuner.problem = receiver.ReceiverError("timeout", "No data")
    guide = book.dispatch("outlook", {"site": 4159000})
    at = tuner.clock.began * 1000 + 70000
    guide["passes"] = [dict(announced=True, start=at, end=at + 210000, frequency=437550000)]
    book.station.watch(guide, request(whip="long"))
    report = complete(book)["watch"]
    assert ("picture", 437550000, 70) in tuner.operations
    assert report["unavailable"] == ["fm"] and report["outcome"] == "complete"
    book.close()


def test_overnight_quiet_and_missing_optional_decoder(monkeypatch):
    book, tuner = fixture(monkeypatch)
    tuner.quiet = True
    tuner.available["sea"] = False
    with pytest.raises(library.Invalid):
        book.dispatch("watch", request(water=True))
    book.dispatch("watch", request(minutes=480, whip="short"))
    result = complete(book)
    assert tuner.ended and 28760 <= tuner.clock.elapsed <= 28800
    assert result["watch"]["outcome"] == "complete"
    assert result["watch"]["reviews"] == 0 and not book.shelf.letters()
    assert {m for m, _, _ in tuner.operations} == {"air", "fm"}
    book.close()


@pytest.mark.parametrize(
    "bad",
    [
        dict(minutes=0),
        dict(minutes=10000),
        dict(minutes=4),
        dict(minutes=481),
        dict(minutes=True),
        dict(site=-1),
        dict(site=True),
        dict(whip="tape"),
        dict(frequency=1),
        dict(water=1),
        dict(water=True, whip="long"),
    ],
)
def test_invalid_requests_never_open_usb(bad):
    tuner = Tuner()
    book = Book(None, tuner)
    with pytest.raises(library.Invalid):
        book.dispatch("watch", request(**bad))
    assert not tuner.operations
    book.close()


def _chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def _canvas(channels, sig, late=False):
    color = 6 if channels == 4 else 2
    header = struct.pack(">IIBBBBB", 320, 240, 8, color, 0, 0, 0)
    pixels = zlib.compress((b"\0" + b"\x80" * (320 * channels)) * 240)
    payload = _chunk(b"IDAT", pixels)
    head = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
    return head + (payload + sig if late else sig + payload) + _chunk(b"IEND", b"")


@pytest.mark.parametrize("channels", [3, 4])
def test_watch_keeps_canvas_pixels_and_strips_significant_bits(monkeypatch, channels):
    book, tuner = fixture(monkeypatch)
    guide = book.dispatch("outlook", {"site": 4159000})
    at = tuner.clock.began * 1000 + 60000
    guide["passes"] = [dict(announced=True, start=at, end=at + 210000, frequency=437550000)]
    monkeypatch.setattr(quality, "picture_score", lambda wav: 85)
    book.station.watch(guide, request(whip="long"))
    report = complete(book)
    assert report["mode"] == "picture" and report["status"] == "review"
    assert not any(s["mode"] == "picture" for s in book.dispatch("signals", {})["signals"])
    gen = report["generation"]
    sig = _chunk(b"sBIT", bytes([8] * channels))
    # A rejected frame must leave this exact review available.
    with pytest.raises(library.Invalid):
        book.dispatch(
            "keep", dict(generation=gen, picture=packets.b64(_canvas(channels, sig + sig)))
        )
    page = _canvas(channels, sig + _chunk(b"sRGB", b"\0"))
    book.dispatch("keep", dict(generation=gen, picture=packets.b64(page)))
    rec = next(s for s in book.dispatch("signals", {})["signals"] if s["mode"] == "picture")
    saved = book.dispatch("media", {"id": rec["id"]})
    assert saved == _canvas(channels, b"")
    assert packets.parse(packets.wire(rec, saved))[1] == saved
    book.close()


@pytest.mark.parametrize("depths", [b"", b"\x08" * 3, b"\x00" * 4, b"\x09" * 4])
def test_canvas_significant_bits_requires_one_valid_depth_per_channel(depths):
    with pytest.raises(library.Invalid):
        packets.png_check(_canvas(4, _chunk(b"sBIT", depths)))


def test_canvas_rejects_late_or_damaged_significant_bits_and_unknown_chunks():
    sig = _chunk(b"sBIT", b"\x08" * 4)
    for data in (
        _canvas(4, sig, late=True),
        _canvas(4, sig[:-1] + bytes([sig[-1] ^ 1])),
        _canvas(4, _chunk(b"abcd", b"")),
    ):
        with pytest.raises(library.Invalid):
            packets.png_check(data)
