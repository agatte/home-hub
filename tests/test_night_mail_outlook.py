"""Synthetic tracks exercise the planner without a receiver, the network or a book."""

import datetime as dt
import math
import struct
from contextlib import closing

import pytest

from backend.services.night_mail import announcements, book, outlook, skydata

HOUR = 3_600_000
NOW = int(dt.datetime(2027, 1, 1, 6, tzinfo=dt.timezone.utc).timestamp()) * 1000
SITE = 101010
EMPTY = {"updated": None, "through": None}


def track(start, end):
    # 96-minute equatorial orbit crossing a synthetic receiver at (0, 0).
    xyz = bytearray()
    for i in range((end - start) // skydata.MINUTE + 1):
        angle = i * math.tau / 96
        xyz.extend(
            struct.pack("<hhh", round(27200 * math.cos(angle)), round(27200 * math.sin(angle)), 0)
        )
    return bytes(xyz)


@pytest.fixture
def cache(tmp_path, monkeypatch):
    def offline():
        raise OSError

    monkeypatch.setattr(announcements, "_read", offline)
    monkeypatch.setattr(skydata, "read_block", track)
    monkeypatch.setattr(book, "geography", lambda: {"places": [[SITE, "Test", 0, 0]]})
    return tmp_path


def test_outlook_is_offline_and_independent_of_history(cache, monkeypatch):
    calls = []

    def fetch(a, z):
        calls.append((a, z))
        return track(a, z)

    monkeypatch.setattr(skydata, "read_block", fetch)
    assert outlook.status(cache, NOW) == EMPTY
    assert outlook.windows(cache, SITE, NOW) == []
    assert calls == []
    assert outlook.refresh(cache, NOW + 1234)
    assert not outlook.refresh(cache, NOW + HOUR)
    assert outlook.status(cache, NOW + HOUR) == {"updated": NOW + 1234, "through": NOW + 168 * HOUR}
    assert skydata.cached(cache) == b""
    assert outlook.status(cache, NOW) == EMPTY  # Clock has moved backwards.
    assert outlook.windows(cache, 9999999, NOW + HOUR) == []
    assert outlook.windows(cache, SITE, NOW + 144 * HOUR)
    assert outlook.status(cache, NOW + 168 * HOUR) == EMPTY
    assert outlook.windows(cache, SITE, NOW + 168 * HOUR) == []
    assert calls == [
        (
            dt.datetime(2027, 1, 1, 5, tzinfo=skydata.UTC),
            dt.datetime(2027, 1, 8, 6, tzinfo=skydata.UTC),
        )
    ]


def test_trip_preview_uses_remaining_cached_week_without_extending_the_watch(cache, monkeypatch):
    assert outlook.refresh(cache, NOW)

    def forbidden(*args):
        raise AssertionError("Preview must not fetch a location or trip date")

    monkeypatch.setattr(skydata, "read_block", forbidden)
    regular = outlook.windows(cache, SITE, NOW)
    extended = outlook.windows(cache, SITE, NOW, extended=True)
    assert regular == [p for p in extended if p["start"] < NOW + 36 * HOUR]
    assert NOW + 160 * HOUR < extended[-1]["peak"] <= NOW + 168 * HOUR
    assert all(NOW < p["start"] < p["end"] <= NOW + 168 * HOUR for p in extended)
    assert outlook.windows(cache, SITE, NOW) == regular


def test_announced_picture_window_requires_full_pass(cache):
    assert outlook.refresh(cache, NOW)
    passes = outlook.windows(cache, SITE, NOW)
    peak = NOW + 36 * 60_000
    assert passes[0] == dict(
        start=peak - 105_000,
        end=peak + 105_000,
        peak=peak,
        elevation=90,
        frequency=437_550_000,
        announced=True,
    )
    assert all(a["start"] < b["start"] for a, b in zip(passes, passes[1:]))
    assert passes[-1]["start"] < NOW + 36 * HOUR
    assert outlook.windows(cache, SITE, peak - 105_000)[0] == passes[0]
    assert outlook.windows(cache, SITE, peak - 104_999)[0] == passes[1]
    later = NOW + 9 * 24 * HOUR
    assert outlook.refresh(cache, later)
    unannounced = outlook.windows(cache, SITE, later)
    assert unannounced and all(not p["announced"] and p["frequency"] == 0 for p in unannounced)


@pytest.mark.parametrize("damage", [bytes(6), struct.pack("<hhh", -27200, 0, 0)])
def test_no_window_across_a_gap_or_bad_chord(cache, monkeypatch, damage):
    def damaged(a, z):
        xyz = bytearray(track(a, z))
        xyz[96 * 6 : 97 * 6] = damage
        return bytes(xyz)

    monkeypatch.setattr(skydata, "read_block", damaged)
    assert outlook.refresh(cache, NOW)
    assert outlook.windows(cache, SITE, NOW)[0]["peak"] == NOW + (192 - 60) * 60_000


def test_network_failure_keeps_coverage_without_retry_storm(cache, monkeypatch):
    assert outlook.refresh(cache, NOW)
    later = NOW + 6 * HOUR
    expected = outlook.windows(cache, SITE, later)
    calls = []

    def offline(a, z):
        calls.append(1)
        raise OSError

    monkeypatch.setattr(skydata, "read_block", offline)
    assert not outlook.refresh(cache, later)
    assert not outlook.refresh(cache, later + 60_000)
    assert outlook.windows(cache, SITE, later) == expected
    assert outlook.status(cache, later)["updated"] == NOW
    assert calls == [1]


def test_shorter_response_keeps_longer_offline_tail(cache, monkeypatch):
    assert outlook.refresh(cache, NOW)
    later = NOW + 6 * HOUR
    calls = []

    def short(a, z):
        hours = (z - a) // dt.timedelta(hours=1)
        calls.append(hours)
        if hours > 73:
            raise ValueError
        if hours > 38:
            return track(a, z)[:-6]
        return track(a, z)

    monkeypatch.setattr(skydata, "read_block", short)
    assert outlook.refresh(cache, later)
    assert calls == [169, 73, 38]
    assert outlook.status(cache, later) == {"updated": later, "through": later + 37 * HOUR}
    assert outlook.status(cache, later, extended=True)["through"] == NOW + 168 * HOUR
    assert outlook.status(cache, later + 40 * HOUR)["through"] == NOW + 168 * HOUR


def test_corrupt_cache_and_memory_only_book_quietly_skip(cache):
    assert not outlook.refresh(None, NOW)
    assert outlook.windows(None, SITE, NOW) == []
    assert outlook.status(None, NOW) == EMPTY
    assert outlook.refresh(cache, NOW)
    with closing(skydata.connection(cache)) as db, db:
        db.execute("update outlook set xyz=x'01' where hours=169")
    assert outlook.status(cache, NOW) == EMPTY
    assert outlook.windows(cache, SITE, NOW) == []
    assert outlook.refresh(cache, NOW + 10 * 60_000)
    assert outlook.windows(cache, SITE, NOW + 10 * 60_000)


def notice(
    *,
    heading='2027-01-28 Expedition 76 Series 90 "Example"',
    first="Begins Monday, February 1, 2027 06:00 UTC&nbsp; 01:00 am EST",
    last="Concludes Thursday, February 4, 2027 19:00 UTC",
    mode="Images will be transmitted at 437.550 MHz (+/- Doppler shift using Robot 36 SSTV mode",
    note="",
):
    return (
        "<html><body><a>Upcoming SSTV events</a>"
        "<h2><font>Upcoming SSTV events</font></h2>"
        f"<div><strong>{heading}</strong><br />{first}<br />{last}<br />{mode}<br />{note}"
        "<br />2026-11-05 Expedition 70 Series 10<br />ARCHIVE</div></body></html>"
    ).encode()


NEXT = int(dt.datetime(2027, 2, 1, 6, tzinfo=skydata.UTC).timestamp()) * 1000


def test_new_public_notice_survives_network_loss_but_expires(cache, monkeypatch):
    monkeypatch.setattr(announcements, "_read", notice)
    assert outlook.refresh(cache, NEXT)
    assert announcements.current(cache, NEXT) == (NEXT, NEXT + 85 * HOUR, 437_550_000)
    passes = outlook.windows(cache, SITE, NEXT)
    assert passes and all(row["announced"] for row in passes)

    def offline():
        raise TimeoutError

    monkeypatch.setattr(announcements, "_read", offline)
    assert outlook.refresh(cache, NEXT + 6 * HOUR)
    assert announcements.current(cache, NEXT + 84 * HOUR)
    assert announcements.current(cache, NEXT + 85 * HOUR) is None
    assert not outlook.windows(cache, SITE, NEXT + 85 * HOUR)[0]["announced"]


def test_pass_must_fit_entirely_inside_broadcast(cache, monkeypatch):
    def short():
        return notice(
            first="Begins Monday February 1, 2027 06:35 UTC",
            last="Ends Monday February 1, 2027 09:48 UTC",
            mode="Images will be transmitted on 145.800 MHz, decode with Robot 36 mode.",
        )

    monkeypatch.setattr(announcements, "_read", short)
    assert outlook.refresh(cache, NEXT)
    early, inside, late = outlook.windows(cache, SITE, NEXT)[:3]
    assert not early["announced"] and early["frequency"] == 0
    assert inside["announced"] and inside["frequency"] == 145_800_000
    assert not late["announced"] and late["frequency"] == 0


@pytest.mark.parametrize(
    "body",
    [
        notice(note="Transmission interrupted for an education contact"),
        notice(note="Updated times will follow"),
        notice(note="Starts Saturday at 19:00 UTC"),
        notice(heading="2027-01-28 Expedition 76 Series 90 Cancelled"),
        notice(heading="2027-01-28 From another satellite"),
        notice(first="Begins Monday, February 1 06:00 UTC"),
        notice(first="Begins Tuesday, February 1, 2027 06:00 UTC"),
        notice(last="Ends Thursday, February 4, 2027 14:00 EST"),
        notice(last="Ends Thursday, February 4, 2027 19:00 UTC 02:30 pm EST"),
        notice(last="Ends Monday, February 1, 2027 05:00 UTC"),
        notice(mode="Images will be transmitted at 437.825 MHz using Robot 36"),
        notice(mode="Images will be transmitted at 437.550 MHz using a different mode"),
        notice(mode="Images will be transmitted at 437.550 MHz using Robot 36 or 145.800 MHz"),
        notice()[:-10],
        notice() + bytes(128 * 1024),
    ],
    ids=(
        "break update conflict cancelled wrong-object no-year wrong-weekday local-time "
        "conflict-time reversed unsupported-hz wrong-mode alternate partial oversize"
    ).split(),
)
def test_uncertain_notice_does_not_supply_a_frequency(body):
    assert announcements._parse(body) is None


def test_uncertain_notice_suppresses_even_the_built_in_fallback(cache, monkeypatch):
    assert outlook.refresh(cache, NOW)
    assert outlook.windows(cache, SITE, NOW)[0]["announced"]
    monkeypatch.setattr(announcements, "_read", lambda: notice(note="Broadcast cancelled"))
    later = NOW + 6 * HOUR
    assert outlook.refresh(cache, later)
    assert announcements.current(cache, later) is None
    assert all(not p["announced"] for p in outlook.windows(cache, SITE, later))


def test_expired_notice_cannot_extend_beyond_a_week_offline(cache, monkeypatch):
    def long_event():
        return notice(last="Ends Thursday, February 11, 2027 19:00 UTC")

    monkeypatch.setattr(announcements, "_read", long_event)
    assert outlook.refresh(cache, NEXT)
    assert announcements.current(cache, NEXT + 6 * 24 * HOUR)
    assert announcements.current(cache, NEXT + 8 * 24 * HOUR) is None


def test_request_uses_one_fixed_source_and_rejects_redirect(monkeypatch):
    calls = []

    class Reader:
        def open(self, request, timeout):
            calls.append((request.full_url, request.data, timeout))
            raise announcements.HTTPError(announcements.SOURCE, 302, "", {}, None)

    def opener(handler):
        assert handler.redirect_request(None, None, None, None, None, "https://example.com") is None
        return Reader()

    monkeypatch.setattr(announcements, "build_opener", opener)
    assert announcements._read() == b""
    assert calls == [("https://www.ariss.org/upcoming-sstv-events.html", None, 6)]
