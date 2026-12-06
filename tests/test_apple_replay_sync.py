"""Offline Replay adapter, persistence, and canonical taste contracts."""

import asyncio
import errno
import json
import logging
import os
import stat
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.models import AppSetting, Base, MusicApprovalEvent, MusicFeedbackEvent, SonosPlaybackEvent
from backend.services import apple_replay_page as page
from backend.services.apple_replay_sync import (
    FRESHNESS,
    MAX_HISTORY,
    REFRESH_INTERVAL,
    RETRY_INTERVAL,
    SETTING_KEY,
    AppleReplaySync,
)
from backend.services.music_taste import (
    APPLE_REPLAY_RANK_SOURCE,
    MusicTasteService,
    build_music_taste_snapshot,
)
from backend.services.music_trust import MusicTrustPolicy
from backend.services.playlist_catalog import VerifiedMusicCandidate

URL = "https://music.apple.com/us/playlist/replay-2026/pl.rp-SyntheticOnly"
NEW_YEAR_URL = "https://music.apple.com/us/playlist/replay-2027/pl.rp-SyntheticNext"
LINK = page.parse_replay_link(URL)


def _document(link=LINK, order=range(100)):
    """Minimized Apple page structure with entirely invented song metadata."""
    descriptor = {
        "kind": "playlist", "identifiers": {"storeAdamID": link.playlist_id}, "url": link.url,
    }
    tracks = []
    for n in order:
        song_id = str(800_000_000 + n)
        tracks.append({
            "id": f"opaque-row-{n}",
            "title": f"Synthetic Song {n}",
            "artistName": "Synthetic Artist",
            "contentDescriptor": {
                "kind": "song", "identifiers": {"storeAdamID": song_id},
                "url": f"https://music.apple.com/us/album/synthetic-record/910000001?i={song_id}",
            },
        })
    return {
        "data": [{
            "intent": {"contentDescriptor": {k: v for k, v in descriptor.items() if k != "url"}},
            "data": {
                "canonicalURL": link.url,
                "sections": [
                    {"itemKind": "containerDetailHeaderLockup", "items": [{
                        "contentDescriptor": descriptor.copy(), "trackCount": 100,
                    }]},
                    {"itemKind": "trackLockup", "containerContentDescriptor": descriptor.copy(),
                     "items": tracks},
                    {"itemKind": "spacer", "items": [{"id": "unrelated"}]},
                ],
            },
        }],
    }


def _html(document):
    return (
        '<html><script type="application/json" id="serialized-server-data">'
        + json.dumps(document) + "</script></html>"
    ).encode("utf-8")


@pytest.mark.parametrize("value", [
    None, "", URL.replace("https:", "http:"), URL.replace("https:", "HTTPS:"),
    URL.replace("music.apple.com", "music.apple.com.evil.test"),
    URL.replace("music.apple.com", "evil.test@music.apple.com"),
    URL.replace("music.apple.com", "music.apple.com:443"),
    URL.replace("music.apple.com", "music.apple.com."),
    URL.replace("music.apple.com/", "music.apple.com\\"),
    URL.replace("/us/", "/%75s/"), URL.replace("/us/", "/us/../us/"),
    URL.replace("replay-2026", "replay-2018"), URL.replace("replay-2026", "replay"),
    URL.replace("pl.rp-", "pl.u-"), URL.replace("/us/", "/"),
    URL + "/", URL + "?", URL + "?i=123", URL + "#", URL + "#example",
    " " + URL, URL + "\r\n", URL + "A" * 256,
])
def test_only_canonical_annual_replay_links_are_admitted(value):
    with pytest.raises(page.ReplayPageError, match="invalid annual Replay link") as failure:
        page.parse_replay_link(value)
    assert "SyntheticOnly" not in str(failure.value)


def test_page_extracts_exact_ids_in_source_order():
    link = page.parse_replay_link(URL)
    assert link.year == 2026
    assert URL not in repr(link) and link.playlist_id not in repr(link)
    tracks = page.parse_replay_page(_html(_document(order=reversed(range(100)))), link)
    assert len(tracks) == 100
    assert tracks[0] == page.ReplayTrack("800000099", "Synthetic Song 99", "Synthetic Artist")
    assert tracks[-1].track_id == "800000000"


@pytest.mark.parametrize("change", [
    "multiple_pages", "wrong_intent_kind", "wrong_canonical_year", "wrong_header_count",
    "wrong_header_identity", "wrong_container_identity", "no_tracks", "multiple_tracklists",
    "wrong_intent_identity", "wrong_intent_url", "null_intent_url", "missing_header_url",
    "partial", "oversized", "duplicate_song", "different_id", "foreign_song_url",
    "ambiguous_song_query", "wrong_song_kind", "empty_title", "control_artist", "missing_artist",
])
def test_page_rejects_ambiguous_identity_or_incomplete_schema(change):
    document = _document()
    entry = document["data"][0]
    body = entry["data"]
    header, tracklist, _ = body["sections"]
    items = tracklist["items"]
    song = items[0]
    cd = song["contentDescriptor"]
    alterations = {
        "multiple_pages": lambda: document["data"].append(entry),
        "wrong_intent_kind": lambda: entry["intent"]["contentDescriptor"].update(kind="album"),
        "wrong_intent_identity": lambda: entry["intent"]["contentDescriptor"].update(identifiers={}),
        "wrong_intent_url": lambda: entry["intent"]["contentDescriptor"].update(url=NEW_YEAR_URL),
        "null_intent_url": lambda: entry["intent"]["contentDescriptor"].update(url=None),
        "missing_header_url": lambda: header["items"][0]["contentDescriptor"].pop("url"),
        "wrong_canonical_year": lambda: body.update(canonicalURL=URL.replace("2026", "2027")),
        "wrong_header_count": lambda: header["items"][0].update(trackCount=99),
        "wrong_header_identity": lambda: header["items"][0]["contentDescriptor"].update(url=NEW_YEAR_URL),
        "wrong_container_identity": lambda: tracklist["containerContentDescriptor"].update(identifiers={}),
        "no_tracks": lambda: body["sections"].remove(tracklist),
        "multiple_tracklists": lambda: body["sections"].append(tracklist),
        "partial": lambda: items.pop(),
        "oversized": lambda: items.append(song),
        "duplicate_song": lambda: items.__setitem__(1, song),
        "different_id": lambda: cd["identifiers"].update(storeAdamID="800000099"),
        "foreign_song_url": lambda: cd.update(url=cd["url"].replace("music.apple.com", "example.test")),
        "ambiguous_song_query": lambda: cd.update(url=cd["url"] + "&i=800000000"),
        "wrong_song_kind": lambda: cd.update(kind="musicVideo"),
        "empty_title": lambda: song.update(title=" "),
        "control_artist": lambda: song.update(artistName="\nSynthetic Artist"),
        "missing_artist": lambda: song.pop("artistName"),
    }
    alterations[change]()
    with pytest.raises(page.ReplayPageError) as failure:
        page.parse_replay_page(_html(document), LINK)
    assert "Synthetic" not in str(failure.value)


def test_script_json_and_parse_budgets_fail_closed(monkeypatch):
    valid = _html(_document())
    for bad in (
        b"<html></html>", valid + valid, valid.replace(b"</script>", b""),
        valid.replace(b'id="serialized-server-data"', b'id="serialized-server-data" id="other"'),
        valid.replace(b'"trackCount": 100', b'"trackCount": 99, "trackCount": 100'),
        b"\xff" + valid, valid.replace(b'"trackCount": 100', b'"trackCount": NaN'),
        b'<script type="application/json" id="serialized-server-data">'
        + b"[" * 2000 + b"]" * 2000 + b"</script>",
    ):
        with pytest.raises(page.ReplayPageError):
            page.parse_replay_page(bad, LINK)

    monkeypatch.setattr(page, "MAX_JSON_CHARS", 100)
    with pytest.raises(page.ReplayPageError, match="script payload"):
        page.parse_replay_page(valid, LINK)
    monkeypatch.setattr(page, "MAX_HTML_BYTES", 10)
    with pytest.raises(page.ReplayPageError, match="too large"):
        page.parse_replay_page(valid, LINK)


class _Stream(httpx.AsyncByteStream):
    def __init__(self, *chunks):
        self.chunks = chunks
        self.closed = False
        self.read = False

    async def __aiter__(self):
        self.read = True
        for chunk in self.chunks:
            yield chunk

    async def aclose(self):
        self.closed = True


async def test_direct_http_is_bounded_and_has_no_auth_redirect_or_url_log(caplog):
    data = _html(_document())
    stream = _Stream(data[:300], data[300:])

    def handler(request):
        assert str(request.url) == URL
        assert request.method == "GET"
        assert request.headers["accept-encoding"] == "identity"
        assert not {"cookie", "authorization", "referer"} & set(request.headers)
        assert request.extensions["timeout"]["read"] == 5
        return httpx.Response(200, headers={
            "Content-Type": "text/html; charset=utf-8", "Content-Length": str(len(data)),
        }, stream=stream)

    with caplog.at_level(logging.DEBUG):
        body = await page.fetch_replay_page(LINK, transport=httpx.MockTransport(handler))
    assert body == data and stream.closed
    assert URL not in caplog.text and "HTTP Request:" not in caplog.text


@pytest.mark.parametrize(("status", "headers", "chunks", "was_read"), [
    (302, {"Location": "https://example.test/"}, (b"redirect",), False),
    (302, {"Location": NEW_YEAR_URL}, (b"redirect",), False),
    (206, {}, (b"fragment",), False),
    (404, {}, (b"missing",), False),
    (200, {"Content-Type": "application/json"}, (b"{}",), False),
    (200, {"Content-Encoding": "gzip"}, (b"compressed",), False),
    (200, {"Content-Length": "1000"}, (b"a",), False),
    (200, {"Content-Length": "2, 2"}, (b"ab",), False),
    (200, {"Content-Length": "3"}, (b"ab",), True),
    (200, {}, (b"1234567890", b"1"), True),
    (200, {}, (), True),
])
async def test_bad_http_responses_are_closed_without_redirecting(
    monkeypatch, status, headers, chunks, was_read,
):
    monkeypatch.setattr(page, "MAX_HTML_BYTES", 10)
    stream = _Stream(*chunks)
    handler = Mock(return_value=httpx.Response(
        status, headers={"Content-Type": "text/html", **headers}, stream=stream,
    ))
    with pytest.raises(page.ReplayPageError):
        await page.fetch_replay_page(LINK, transport=httpx.MockTransport(handler))
    assert handler.call_count == 1 and stream.closed and stream.read == was_read


async def test_total_read_timeout_and_transport_error_are_sanitized(monkeypatch):
    class SlowStream(_Stream):
        async def __aiter__(self):
            yield b"a"
            await asyncio.Event().wait()

    monkeypatch.setattr(page, "REQUEST_DEADLINE", 0.05)
    stream = SlowStream()
    slow = httpx.MockTransport(lambda _: httpx.Response(
        200, headers={"Content-Type": "text/html"}, stream=stream,
    ))
    with pytest.raises(page.ReplayPageError, match="Replay request failed"):
        await page.fetch_replay_page(LINK, transport=slow)
    assert stream.closed

    def broken(request):
        raise httpx.ConnectError(f"sensitive transport detail {URL}", request=request)

    with pytest.raises(page.ReplayPageError) as failure:
        await page.fetch_replay_page(LINK, transport=httpx.MockTransport(broken))
    assert str(failure.value) == "Replay request failed"


async def test_fetch_cannot_bypass_link_validation_with_a_constructed_object():
    handler = Mock(side_effect=AssertionError("invalid URL was dispatched"))
    incorrect = replace(LINK, url=URL.replace("music.apple.com", "example.test"))
    with pytest.raises(page.ReplayPageError):
        await page.fetch_replay_page(incorrect, transport=httpx.MockTransport(handler))
    handler.assert_not_called()


@pytest.fixture
async def replay_db(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'replay.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _state(factory):
    async with factory() as session:
        return await session.scalar(select(AppSetting.value).where(AppSetting.key == SETTING_KEY))


async def test_weekly_refresh_restarts_errors_staleness_and_bounded_rank_history(replay_db, caplog):
    now = datetime.now(timezone.utc)
    fetch = AsyncMock(return_value=_html(_document()))
    service = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    with caplog.at_level(logging.INFO):
        await service.refresh_if_due()
        first = await _state(replay_db)
        assert first["good"]["rank_history"][0]["ordered_ids"][0] == "800000000"
        assert URL not in json.dumps(first) and LINK.playlist_id not in json.dumps(first)
        assert "<script" not in json.dumps(first)
        restarted = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
        now += REFRESH_INTERVAL - timedelta(seconds=1)
        await restarted.refresh_if_due()
        assert fetch.await_count == 1 and await _state(replay_db) == first

        now += timedelta(seconds=1)
        await restarted.refresh_if_due()
        unchanged = await _state(replay_db)
        assert fetch.await_count == 2
        assert unchanged["good"]["checked_at"] != first["good"]["checked_at"]
        assert unchanged["good"]["rank_history"] == first["good"]["rank_history"]

        now += REFRESH_INTERVAL
        fetch.return_value = _html(_document(order=range(99)))
        await restarted.refresh_if_due()
        assert (await _state(replay_db))["good"] == unchanged["good"]
        assert len(await restarted.fresh_tracks(now)) == 100
        now += RETRY_INTERVAL - timedelta(seconds=1)
        await service.refresh_if_due()
        assert fetch.await_count == 3
        now += timedelta(seconds=1)
        fetch.side_effect = OSError(f"rejected {URL} Synthetic Artist")
        await service.refresh_if_due()
        assert fetch.await_count == 4
        assert (await _state(replay_db))["good"] == unchanged["good"]
        assert not await service.fresh_tracks(now + FRESHNESS)
        assert not await service.fresh_tracks(now - FRESHNESS)

        fetch.side_effect = None
        for offset in range(1, MAX_HISTORY + 2):
            now += REFRESH_INTERVAL
            order = list(range(offset, 100)) + list(range(offset))
            fetch.return_value = _html(_document(order=order))
            await restarted.refresh_if_due()
        recovered = await _state(replay_db)
        assert len(recovered["good"]["rank_history"]) == MAX_HISTORY
        assert recovered["good"]["rank_history"][-1]["ordered_ids"][0] == "800000005"
        assert (await service.fresh_tracks(now))[0].track_id == "800000005"

    assert "ranks changed" in caplog.text and "ranks unchanged" in caplog.text
    assert "refresh failed" in caplog.text
    assert URL not in caplog.text and "Synthetic Artist" not in caplog.text


async def test_year_rollover_reads_only_the_new_grant_and_preserves_last_good_until_success(replay_db):
    now = datetime.now(timezone.utc)
    new_link = page.parse_replay_link(NEW_YEAR_URL)
    fetch = AsyncMock(return_value=_html(_document()))
    old = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    new = AppleReplaySync(new_link, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    await old.refresh_if_due()
    baseline = (await _state(replay_db))["good"]
    assert await old.fresh_tracks(now) and not await new.fresh_tracks(now)
    now += timedelta(minutes=1)
    await new.refresh_if_due()
    assert fetch.await_count == 2 and not await new.fresh_tracks(now)
    assert (await _state(replay_db))["good"] == baseline
    now += RETRY_INTERVAL
    fetch.return_value = _html(_document(new_link))
    await new.refresh_if_due()
    assert await new.fresh_tracks(now) and not await old.fresh_tracks(now)
    assert len((await _state(replay_db))["good"]["rank_history"]) == 1


async def test_publish_failure_preserves_snapshot_and_retries_after_restart(replay_db, monkeypatch, caplog):
    now = datetime.now(timezone.utc)
    fetch = AsyncMock(return_value=_html(_document()))
    service = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    await service.refresh_if_due()
    first = (await _state(replay_db))["good"]
    real_replace = service._replace

    async def fail_publish(previous, state):
        if state.good.checked_at == now:
            raise SQLAlchemyError(f"local bound parameters for {URL}")
        return await real_replace(previous, state)

    monkeypatch.setattr(service, "_replace", fail_publish)
    now += REFRESH_INTERVAL
    fetch.return_value = _html(_document(order=reversed(range(100))))
    await service.refresh_if_due()
    assert (await _state(replay_db))["good"] == first
    assert (await service.fresh_tracks(now))[0].track_id == "800000000"
    assert "local sync error" in caplog.text and URL not in caplog.text

    restarted = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    await restarted.refresh_if_due()
    assert fetch.await_count == 2
    now += RETRY_INTERVAL
    await restarted.refresh_if_due()
    assert (await restarted.fresh_tracks(now))[0].track_id == "800000099"


async def test_concurrent_claim_cancel_and_restart(replay_db, monkeypatch):
    now = datetime.now(timezone.utc)
    entered = asyncio.Event()
    closed = asyncio.Event()

    async def blocked(_):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    fetch = AsyncMock(side_effect=blocked)
    first = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    second = AppleReplaySync(LINK, session_factory=replay_db, fetch=fetch, clock=lambda: now)
    loaded = 0
    both_loaded = asyncio.Event()
    original_load = AppleReplaySync._load

    async def load_together(self):
        nonlocal loaded
        value = await original_load(self)
        loaded += 1
        if loaded == 2:
            both_loaded.set()
        await both_loaded.wait()
        return value

    monkeypatch.setattr(AppleReplaySync, "_load", load_together)
    workers = [asyncio.create_task(service.run()) for service in (first, second)]
    try:
        await asyncio.wait_for(entered.wait(), 3)
        assert fetch.await_count == 1
        assert (await _state(replay_db))["good"] is None
    finally:
        for worker in workers:
            worker.cancel()
        await asyncio.gather(*workers, return_exceptions=True)
    assert closed.is_set()
    await second.refresh_if_due()
    assert fetch.await_count == 1
    now += RETRY_INTERVAL
    fetch.side_effect = None
    fetch.return_value = _html(_document())
    await second.refresh_if_due()
    assert fetch.await_count == 2 and await second.fresh_tracks(now)


def _candidate(n=0):
    identity = str(800_000_000 + n)
    return VerifiedMusicCandidate(
        "itunes_search", identity, "track", f"Synthetic Song {n}", "synthetic:uri", "test",
        metadata={"artist_name": "Synthetic Artist", "apple_music_canonical": f"song:{identity}"},
        playback_capability="supported", playback_adapter="synthetic", playback_reference="synthetic",
    )


def _taste_with_replay(*, feedback=(), recommendations=(), enabled=True):
    return build_music_taste_snapshot(
        artists=[], recommendations=list(recommendations), playback_events=[],
        explicit_feedback=list(feedback),
        apple_replay_tracks=(
            page.ReplayTrack(_candidate().provider_id, _candidate().title, "Synthetic Artist"),
        ) if enabled else (),
    )


def _track_feedback(n, action):
    candidate = _candidate(n)
    return MusicFeedbackEvent(
        action=action, target_kind="track", artist_name="Synthetic Artist",
        target_track_name=candidate.title, provider=candidate.provider,
        provider_id=candidate.provider_id,
    )


def test_replay_veto_respects_feedback_target_and_negative_preference():
    candidate = _candidate()
    rejected_other = _track_feedback(1, "not_for_me")
    liked_other = _track_feedback(2, "fits_me")
    negative = _taste_with_replay(feedback=[rejected_other]).classify_candidate(candidate)
    assert negative.preference < 0 and negative.apple_replay_rank is None
    match = _taste_with_replay(feedback=[rejected_other, liked_other]).classify_candidate(candidate)
    assert match.apple_replay_rank == 1 and match.preference == 0.15
    assert match.baseline_preference == 0.0 and match.classification == "exploratory"
    assert not MusicTrustPolicy().decide(candidate, match).playback_eligible

    # A positive baseline does not clear a hard veto on its actual target.
    for rejection in (
        _track_feedback(0, "not_for_me"),
        MusicFeedbackEvent(
            action="not_for_me", target_kind="artist", artist_name="Synthetic Artist",
            provider="lastfm", provider_id="synthetic-artist",
        ),
    ):
        match = _taste_with_replay(
            feedback=[rejection, _track_feedback(0, "fits_me"), liked_other, liked_other],
        ).classify_candidate(candidate)
        assert match.preference >= 0
        assert match.apple_replay_rank is None


def test_replay_veto_keeps_legacy_dismissal_on_its_track():
    candidate = _candidate()
    same_artist = {"artist_name": "Synthetic Artist", "source_mode": "working"}
    dismissed = SimpleNamespace(**same_artist, track_name=_candidate(1).title, status="dismissed")
    liked = SimpleNamespace(**same_artist, track_name=_candidate(2).title, status="liked")
    taste = _taste_with_replay(recommendations=[dismissed, liked])
    assert taste.classify_candidate(candidate, mode="working").apple_replay_rank == 1

    dismissed.track_name = candidate.title
    liked_same = SimpleNamespace(**same_artist, track_name=candidate.title, status="liked")
    match = _taste_with_replay(
        recommendations=[dismissed, liked, liked_same],
    ).classify_candidate(candidate)
    assert match.preference > 0.0 and match.apple_replay_rank is None


async def test_discovery_reports_identical_scores_and_sources_with_replay():
    from fastapi import FastAPI

    from backend.api.routes.music import router
    from backend.services.music_discovery import MusicDiscoveryService
    from backend.services.music_requests import MusicRequest, MusicRequestService

    def cluster(artist, title, identity):
        return {
            "artist_name": artist, "seed_artist": "Synthetic Seed",
            "source_match": 0.5, "tracks": [
                {"track_name": title, "provider": "itunes_search", "provider_id": identity},
            ],
        }

    candidate = _candidate()
    names = ("Another Artist", "Synthetic Artist")
    source = SimpleNamespace(
        enabled=True,
        discover_artist_candidates=AsyncMock(return_value=[
            cluster(names[0], "Another Song", "900000001"),
            cluster(names[1], candidate.title, candidate.provider_id),
        ]),
    )
    taste = SimpleNamespace(snapshot=AsyncMock(return_value=_taste_with_replay(enabled=False)))
    discovery = MusicDiscoveryService(source=source, taste_provider=taste)
    requests = MusicRequestService(
        app_state=SimpleNamespace(), catalog=None, taste_provider=taste, discovery=discovery,
    )
    request = MusicRequest(kind="discovery", mode="working")
    baseline = await discovery.preview("working")
    baseline_request = await requests.preview(request)
    taste.snapshot.return_value = _taste_with_replay()
    ranked = await discovery.preview("working")
    assert [item.artist_name for item in baseline.clusters] == list(names)
    assert [item.artist_name for item in ranked.clusters] == list(reversed(names))
    assert ranked.clusters[0].score == pytest.approx(0.352)
    expected = baseline.to_dict()["clusters"][::-1]
    assert ranked.to_dict()["clusters"] == expected
    assert expected[0]["score"] == 0.34
    assert expected[0]["tracks"][0]["taste_preference"] == 0.0
    assert expected[0]["tracks"][0]["taste_sources"] == []

    result = await requests.preview(request)
    assert result.to_dict()["discovery"]["clusters"] == (
        baseline_request.to_dict()["discovery"]["clusters"][::-1]
    )

    app = FastAPI()
    app.include_router(router)
    app.state.music_discovery = discovery
    transport = httpx.ASGITransport(app=app, client=("192.168.1.43", 43100))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post("/api/music/discovery/preview", params={"mode": "working"})
    assert response.status_code == 200
    assert response.json()["clusters"] == expected


async def test_familiar_requests_and_curator_report_only_baseline_diagnostics():
    from backend.services.music_curator import MusicCurator, MusicCuratorContext, MusicIntent
    from backend.services.music_requests import MusicRequest, MusicRequestService

    candidate = _candidate()
    other = replace(_candidate(1), title="Another Song")
    catalog = SimpleNamespace(search=AsyncMock(return_value=[other, candidate]))
    recommendations = [
        SimpleNamespace(artist_name="Synthetic Artist", track_name=item.title, status="liked")
        for item in (candidate, other)
    ]
    taste = SimpleNamespace(snapshot=AsyncMock(return_value=_taste_with_replay(
        recommendations=recommendations, enabled=False,
    )))
    requests = MusicRequestService(
        app_state=SimpleNamespace(), catalog=catalog, taste_provider=taste, discovery=None,
    )
    request = MusicRequest(kind="familiar", mode="working")
    curator = MusicCurator(
        context_builder=SimpleNamespace(supported_modes=("working",)),
        intent_provider=SimpleNamespace(generate=AsyncMock(return_value=MusicIntent.fallback())),
        catalog=catalog, taste_provider=taste,
    )
    context = MusicCuratorContext("working", datetime.now(timezone.utc))
    request_baseline = await requests.preview(request)
    curator_baseline = await curator.curate(context)
    taste.snapshot.return_value = _taste_with_replay(recommendations=recommendations)
    request_ranked = await requests.preview(request)
    curator_ranked = await curator.curate(context)

    for baseline, ranked, key in (
        (request_baseline, request_ranked, "familiar_suggestions"),
        (curator_baseline, curator_ranked, "suggestions"),
    ):
        baseline_rows = baseline.to_dict()[key]
        ranked_rows = ranked.to_dict()[key]
        assert [row["candidate"]["title"] for row in baseline_rows] == [other.title, candidate.title]
        assert ranked_rows == baseline_rows[::-1]


async def test_canonical_rank_is_exact_bounded_and_never_playback_authority(replay_db):
    clock = datetime.now(timezone.utc) - timedelta(seconds=1)
    adapter = AppleReplaySync(
        LINK, session_factory=replay_db, fetch=AsyncMock(return_value=_html(_document())),
        clock=lambda: clock,
    )
    await adapter.refresh_if_due()
    service = MusicTasteService(session_factory=replay_db, apple_replay_reader=adapter.fresh_tracks)
    snapshot = await service.snapshot()
    candidate = _candidate()
    ranked = snapshot.classify_candidate(candidate, mode="working")
    assert ranked.apple_replay_rank == 1
    assert ranked.sources == (APPLE_REPLAY_RANK_SOURCE,)
    assert ranked.preference == 0.15
    assert snapshot.classify_candidate(_candidate(99)).preference == 0.0015
    assert ranked.familiarity == ranked.positive_weight == ranked.negative_weight == ranked.artist_depth == 0
    assert ranked.classification == "exploratory"
    assert ranked.to_dict() == _taste_with_replay(
        enabled=False,
    ).classify_candidate(candidate, mode="working").to_dict()
    # The actual discovery consumer must preserve exact provider identity.
    from backend.services.music_discovery import _qualified_track_taste

    raw_track = {"track_name": candidate.title, "provider": candidate.provider,
                 "provider_id": candidate.provider_id, "catalog_verified": True}
    discovery = _qualified_track_taste(raw_track, artist_name="Synthetic Artist",
                                       mode="working", snapshot=snapshot)
    assert discovery is not None
    assert discovery.apple_replay_rank == 1 and discovery.preference == 0.15
    assert discovery.classification == "exploratory"
    mismatch = _qualified_track_taste({**raw_track, "provider_id": "999"},
                                      artist_name="Synthetic Artist", mode="working", snapshot=snapshot)
    assert mismatch is not None and mismatch.apple_replay_rank is None
    assert not MusicTrustPolicy().decide(candidate, ranked).playback_eligible
    assert not MusicTrustPolicy().decide(candidate, ranked, approval_action="revoke").playback_eligible
    assert snapshot.tracks == snapshot.artists == snapshot.favorites == {}
    assert APPLE_REPLAY_RANK_SOURCE not in json.dumps(snapshot.summary())
    for mismatch in (
        replace(candidate, provider_id="999"), replace(candidate, provider="different_provider"),
        replace(candidate, media_type="artist"), replace(candidate, title="Different Track"),
        replace(candidate, metadata={"artist_name": "Different Artist"}),
        replace(candidate, metadata={"artist_name": "Synthetic Artist", "apple_music_canonical": "song:1"}),
    ):
        assert snapshot.classify_candidate(mismatch).apple_replay_rank is None
    async with replay_db() as session:
        assert await session.scalar(select(func.count()).select_from(SonosPlaybackEvent)) == 0
        assert await session.scalar(select(func.count()).select_from(MusicApprovalEvent)) == 0
        assert await session.scalar(select(func.count()).select_from(MusicFeedbackEvent)) == 0
        session.add(MusicFeedbackEvent(
            client_event_id="synthetic-rejection", action="not_for_me", target_kind="track",
            artist_name="Previous Title Credit", target_track_name="Previous Track Title",
            provider=candidate.provider, provider_id=candidate.provider_id, source="fixture",
        ))
        await session.commit()
    blocked = (await service.snapshot()).classify_candidate(candidate)
    assert blocked.apple_replay_rank is None and blocked.preference == 0


async def test_disabled_config_never_reads_url_or_replay_storage(replay_db, caplog):
    read_url = Mock(side_effect=AssertionError("private config read while disabled"))
    assert AppleReplaySync.from_config(False, read_url) is None
    read_url.assert_not_called()
    assert AppleReplaySync.from_config(True, lambda: URL + "?") is None
    assert URL not in caplog.text

    async with replay_db() as session:
        session.add(AppSetting(key=SETTING_KEY, value={"fixture": "left behind while disabled"}))
        await session.commit()
    replay_sql = Mock(side_effect=AssertionError("Replay evidence read while disabled"))
    from sqlalchemy import event

    async with replay_db() as session:
        def guard(_, __, statement, *args):
            if "app_settings" in statement:
                replay_sql()

        event.listen(session.bind.sync_engine, "before_cursor_execute", guard)
        try:
            taste = await MusicTasteService(session_factory=replay_db).snapshot()
        finally:
            event.remove(session.bind.sync_engine, "before_cursor_execute", guard)
    replay_sql.assert_not_called()
    assert taste.classify_candidate(_candidate()).apple_replay_rank is None


def test_private_grant_file_is_bounded_and_separate_from_settings(tmp_path, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    grant = tmp_path / "apple_replay_url"
    assert config.Settings.model_fields["APPLE_REPLAY_SYNC_ENABLED"].default is False
    assert "APPLE_REPLAY_URL" not in config.Settings.model_fields
    assert config.read_apple_replay_url() is None
    grant.write_bytes(URL.encode("ascii") + b"\r\n")
    if os.name == "posix":
        grant.chmod(0o600)
    assert config.read_apple_replay_url() == URL
    grant.write_bytes(b"x" * 256 + b"\r\n")
    assert config.read_apple_replay_url() == "x" * 256
    grant.write_bytes(b"x" * 257 + b"\r\n")
    assert config.read_apple_replay_url() is None
    grant.write_bytes(b"x" * 257)
    assert config.read_apple_replay_url() is None
    grant.write_bytes(b"x" * 1024)
    assert config.read_apple_replay_url() is None
    grant.write_bytes(b"\xff")
    assert config.read_apple_replay_url() is None


@pytest.mark.parametrize(
    ("mode", "owner", "expected"),
    [
        (stat.S_IFREG | 0o600, 10, URL),
        (stat.S_IFREG | 0o400, 10, URL),
        (stat.S_IFREG | 0o644, 10, None),
        (stat.S_IFREG | 0o700, 10, None),
        (stat.S_IFREG | 0o600, 20, None),
        (stat.S_IFIFO | 0o600, 10, None),
    ],
)
def test_posix_grant_checks_opened_descriptor(tmp_path, monkeypatch, mode, owner, expected):
    from backend import config

    grant = tmp_path / "apple_replay_url"
    grant.write_text(URL, encoding="ascii")
    nofollow, nonblock = 1 << 26, 1 << 27
    descriptors = []

    def open_grant(path, flags):
        assert os.fspath(grant) == path
        assert flags & (nofollow | nonblock) == nofollow | nonblock
        descriptor = os.open(path, flags & ~(nofollow | nonblock))
        descriptors.append(descriptor)
        return descriptor

    def fstat(descriptor):
        assert descriptor == descriptors[-1]
        return SimpleNamespace(st_mode=mode, st_uid=owner)

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "os", SimpleNamespace(
        name="posix", open=open_grant, fstat=fstat, geteuid=lambda: 10,
        O_NOFOLLOW=nofollow, O_NONBLOCK=nonblock,
    ))
    assert config.read_apple_replay_url() == expected
    with pytest.raises(OSError) as error:
        os.fstat(descriptors[0])
    assert error.value.errno == errno.EBADF


def test_posix_grant_fails_closed_if_nofollow_open_rejects_symlink(tmp_path, monkeypatch, caplog):
    from backend import config

    open_grant = Mock(side_effect=OSError(errno.ELOOP, URL))
    fstat = Mock(side_effect=AssertionError("no opened descriptor"))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "os", SimpleNamespace(
        name="posix", open=open_grant, fstat=fstat, O_NOFOLLOW=1 << 26, O_NONBLOCK=1 << 27,
    ))
    assert config.read_apple_replay_url() is None
    open_grant.assert_called_once()
    fstat.assert_not_called()
    assert URL not in caplog.text


@pytest.mark.skipif(os.name != "posix", reason="requires native POSIX file semantics")
def test_posix_grant_rejects_symlink_fifo_and_readable_mode(tmp_path, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    grant = tmp_path / "apple_replay_url"
    target = tmp_path / "fixture"
    target.write_text(URL, encoding="ascii")
    target.chmod(0o600)
    grant.symlink_to(target)
    assert config.read_apple_replay_url() is None
    grant.unlink()
    os.mkfifo(grant, 0o600)
    assert config.read_apple_replay_url() is None
    grant.unlink()
    target.rename(grant)
    grant.chmod(0o644)
    assert config.read_apple_replay_url() is None
    grant.chmod(0o400)
    assert config.read_apple_replay_url() == URL


@pytest.mark.usefixtures("offline_lifespan_adapters")
@pytest.mark.parametrize("enabled", [False, True])
async def test_backend_lifespan_wires_replay_without_blocking_startup(
    enabled, monkeypatch, replay_db, tmp_path,
):
    from fastapi import FastAPI

    from backend import config, database

    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "LOG_DIR", tmp_path)
    monkeypatch.setattr(database, "DATA_DIR", tmp_path)
    monkeypatch.setattr(database, "engine", replay_db.kw["bind"])
    monkeypatch.setitem(database.async_session.kw, "bind", replay_db.kw["bind"])
    from backend import bootstrap

    monkeypatch.setattr(bootstrap, "_capture_build_identity", lambda: ("test", None))
    monkeypatch.setattr(bootstrap.settings, "APPLE_REPLAY_SYNC_ENABLED", enabled)
    if enabled:
        grant = tmp_path / "apple_replay_url"
        grant.write_text(URL + "\n", encoding="ascii")
        if os.name == "posix":
            grant.chmod(0o600)
    read_url = Mock(wraps=config.read_apple_replay_url)
    monkeypatch.setattr(bootstrap, "read_apple_replay_url", read_url)

    network_entered = asyncio.Event()
    allow_page = asyncio.Event()
    offline_handler = httpx.AsyncHTTPTransport.handle_async_request

    async def handle_request(transport, request):
        if request.url.host != "music.apple.com":
            return await offline_handler(transport, request)
        assert str(request.url) == URL
        network_entered.set()
        await allow_page.wait()
        return httpx.Response(200, headers={"Content-Type": "text/html"},
                              stream=_Stream(_html(_document())))

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle_request)
    app = FastAPI()
    async with asyncio.timeout(25):
        async with bootstrap.lifespan(app):
            assert app.state.bootstrap_ready
            if not enabled:
                read_url.assert_not_called()
                assert not network_entered.is_set() and await _state(replay_db) is None
                snapshot = await app.state.music_taste.snapshot()
                assert snapshot.classify_candidate(_candidate()).apple_replay_rank is None
                return
            read_url.assert_called_once_with()
            await network_entered.wait()
            assert (await _state(replay_db))["good"] is None
            replay_task, = [task for task in asyncio.all_tasks() if task.get_name() == "apple_replay_sync"]
            allow_page.set()
            while (await _state(replay_db))["good"] is None:
                await asyncio.sleep(0.02)
            snapshot = await app.state.music_taste.snapshot()
            assert snapshot.classify_candidate(_candidate()).apple_replay_rank == 1
        assert replay_task.cancelled()
