from types import SimpleNamespace

import pytest

from backend.services.music_requests import (
    MusicRequest,
    MusicRequestResolver,
    MusicRequestService,
)
from backend.services.music_taste import CandidateTasteMatch
from backend.services.playlist_catalog import VerifiedMusicCandidate


def _match(classification, preference=0.0):
    return CandidateTasteMatch(
        classification=classification,
        familiarity=1.0 if classification in {"familiar", "proven"} else 0.0,
        preference=preference,
        artist_depth=0,
        positive_weight=2.0 if classification == "proven" else 0.0,
        negative_weight=2.0 if classification == "rejected" else 0.0,
        sources=("test",),
    )


def _favorite(title):
    return VerifiedMusicCandidate(
        provider="sonos_favorite", provider_id=title.lower(), media_type="favorite",
        title=title, uri=f"x-rincon-cpcontainer:{title}", source="favorite",
        catalog_verified=True, playback_capability="supported",
        playback_adapter="sonos_favorite_title", playback_reference=title,
        metadata={},
    )


class FakeSnapshot:
    def __init__(self, matches):
        self.matches = matches

    def classify_candidate(self, candidate, *, mode=None):
        del mode
        return self.matches.get(candidate.title, _match("exploratory"))


class FakeTaste:
    def __init__(self, snapshot):
        self.current = snapshot
        self.calls = 0

    async def snapshot(self):
        self.calls += 1
        if isinstance(self.current, Exception):
            raise self.current
        return self.current


class FakeCatalog:
    available = True

    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = []

    async def search(self, intent, *, limit=12):
        self.calls.append((intent, limit))
        return self.candidates[:limit]


class FakeDiscovery:
    enabled = True

    def __init__(self):
        self.calls = []
        self.result = SimpleNamespace(
            status="shadow_ready",
            clusters=(object(),),
            to_dict=lambda: {"status": "shadow_ready", "clusters": [{"artist_name": "New Artist"}]},
        )

    async def preview(
        self, mode, *, policy="gentle", count=6, tracks_per_artist=3,
        intent=None, explicit_user_intent=False,
    ):
        self.calls.append({
            "mode": mode,
            "policy": policy,
            "count": count,
            "tracks_per_artist": tracks_per_artist,
            "intent": intent,
            "explicit_user_intent": explicit_user_intent,
        })
        return self.result


def _service(*, matches=None, candidates=None, current_mode="working"):
    taste = FakeTaste(FakeSnapshot(matches or {}))
    catalog = FakeCatalog(candidates or [])
    discovery = FakeDiscovery()
    app_state = SimpleNamespace(automation=SimpleNamespace(current_mode=current_mode))
    return MusicRequestService(
        app_state=app_state,
        catalog=catalog,
        taste_provider=taste,
        discovery=discovery,
    ), taste, catalog, discovery


def test_resolver_understands_strict_familiar_request():
    resolved = MusicRequestResolver().resolve(
        MusicRequest(request_text="Play something familiar", source="test"),
        current_mode="gaming",
    )
    assert resolved.kind == "familiar"
    assert resolved.mode == "gaming"
    assert resolved.policy == "gentle"
    assert resolved.familiarity_target == 1.0
    assert resolved.novelty_target == 0.0
    assert resolved.semantic_request is None


def test_resolver_understands_explicit_new_music_request():
    resolved = MusicRequestResolver().resolve(
        MusicRequest(request_text="Play new music"),
        current_mode="social",
    )
    assert resolved.kind == "discovery"
    assert resolved.policy == "explore"
    assert resolved.novelty_target == 0.8
    assert resolved.semantic_request is None


def test_resolver_maps_natural_mood_phrase_to_existing_semantic_preset():
    resolved = MusicRequestResolver().resolve(
        MusicRequest(request_text="I'm feeling energetic"),
        current_mode="working",
    )
    assert resolved.kind == "mood"
    assert resolved.semantic_key == "energetic"
    assert "energetic" in resolved.semantic_concepts
    assert resolved.familiarity_target == 0.8
    assert resolved.novelty_target == 0.2


def test_resolver_rejects_conflicting_familiar_and_new_directives():
    with pytest.raises(ValueError, match="both familiar and new music"):
        MusicRequestResolver().resolve(
            MusicRequest(request_text="Play something familiar and new music"),
            current_mode="working",
        )


def test_resolver_supports_structured_kind_and_pregameday_alias():
    resolved = MusicRequestResolver().resolve(
        MusicRequest(kind="discovery", mode="pregameday", semantic_request="energetic"),
    )
    assert resolved.kind == "discovery"
    assert resolved.mode == "gameday"
    assert resolved.semantic_key == "energetic"


@pytest.mark.asyncio
async def test_familiar_request_returns_only_proven_or_familiar_candidates():
    candidates = [_favorite("Known One"), _favorite("Unknown One"), _favorite("Rejected One")]
    service, taste, catalog, discovery = _service(
        candidates=candidates,
        matches={
            "Known One": _match("proven", 0.8),
            "Unknown One": _match("exploratory", 0.5),
            "Rejected One": _match("rejected", -0.8),
        },
    )
    result = await service.preview(MusicRequest(request_text="play something familiar"), count=6)
    assert result.status == "shadow_ready"
    assert [item.candidate.title for item in result.familiar_suggestions] == ["Known One"]
    assert result.discovery is None
    assert taste.calls == 1
    assert len(catalog.calls) == 1
    assert discovery.calls == []


@pytest.mark.asyncio
async def test_new_music_request_uses_only_bounded_discovery_lane():
    service, taste, catalog, discovery = _service(candidates=[_favorite("Known")])
    result = await service.preview(MusicRequest(request_text="play new music"), count=6)
    assert result.status == "shadow_ready"
    assert result.familiar_suggestions == ()
    assert taste.calls == 0
    assert catalog.calls == []
    assert discovery.calls == [{
        "mode": "working", "policy": "explore", "count": 6,
        "tracks_per_artist": 3, "intent": None,
        "explicit_user_intent": False,
    }]


@pytest.mark.asyncio
async def test_mood_request_targets_five_familiar_to_one_discovery_at_six_results():
    candidates = [_favorite(f"Known {index}") for index in range(1, 7)]
    matches = {candidate.title: _match("familiar", 0.4) for candidate in candidates}
    service, _, _, discovery = _service(candidates=candidates, matches=matches)
    result = await service.preview(MusicRequest(request_text="I'm feeling energetic"), count=6)
    assert len(result.familiar_suggestions) == 5
    assert discovery.calls == [{
        "mode": "working", "policy": "gentle", "count": 1,
        "tracks_per_artist": 3, "intent": "I'm feeling energetic",
        "explicit_user_intent": True,
    }]
    payload = result.to_dict()
    assert payload["resolved_request"]["semantic_key"] == "energetic"
    assert payload["actuation_allowed"] is False


@pytest.mark.asyncio
async def test_request_rereads_taste_so_feedback_can_change_familiar_ordering():
    first, second = _favorite("First"), _favorite("Second")
    service, taste, _, _ = _service(
        candidates=[first, second],
        matches={"First": _match("familiar", 0.8), "Second": _match("familiar", 0.1)},
    )
    before = await service.preview(MusicRequest(request_text="something familiar"), count=2)
    assert before.familiar_suggestions[0].candidate.title == "First"

    taste.current = FakeSnapshot({
        "First": _match("familiar", -0.2),
        "Second": _match("proven", 0.9),
    })
    after = await service.preview(MusicRequest(request_text="something familiar"), count=2)
    assert after.familiar_suggestions[0].candidate.title == "Second"
    assert taste.calls == 2


@pytest.mark.asyncio
async def test_familiar_request_abstains_when_taste_snapshot_is_unavailable():
    service, taste, _, discovery = _service(candidates=[_favorite("Known")])
    taste.current = RuntimeError("db unavailable")
    result = await service.preview(MusicRequest(request_text="play familiar music"), count=3)
    assert result.status == "no_candidates"
    assert result.familiar_suggestions == ()
    assert "taste snapshot unavailable" in (result.note or "")
    assert discovery.calls == []


def test_familiar_request_can_carry_a_mood_without_losing_strict_familiarity():
    resolved = MusicRequestResolver().resolve(
        MusicRequest(request_text="play something familiar and energetic"),
        current_mode="gaming",
    )
    assert resolved.kind == "familiar"
    assert resolved.semantic_key == "energetic"
    assert resolved.familiarity_target == 1.0
    assert resolved.novelty_target == 0.0


def test_resolver_rejects_structured_kind_that_conflicts_with_request_language():
    resolver = MusicRequestResolver()
    with pytest.raises(ValueError, match="conflicts"):
        resolver.resolve(MusicRequest(request_text="play new music", kind="familiar"))
    with pytest.raises(ValueError, match="conflicts"):
        resolver.resolve(MusicRequest(request_text="play something familiar", kind="discovery"))

@pytest.mark.asyncio
async def test_trust_event_reverifies_exact_identity_without_broad_catalog_search():
    candidate = _favorite("Exact Favorite")

    class ExactCatalog:
        available = True

        def __init__(self):
            self.lookup_calls = []

        async def get_by_identity(self, provider, provider_id):
            self.lookup_calls.append((provider, provider_id))
            if (provider, provider_id) == (candidate.provider, candidate.provider_id):
                return candidate
            return None

        async def search(self, intent, *, limit=12):
            raise AssertionError("trust identity must not use broad catalog search")

    class Approval:
        async def record(self, *, client_event_id, action, candidate, source):
            return ({
                "client_event_id": client_event_id,
                "action": action,
                "provider": candidate.provider,
                "provider_id": candidate.provider_id,
                "source": source,
            }, False)

        async def latest_actions(self, candidates):
            return {(item.provider, item.provider_id): "approve" for item in candidates}

        async def latest_record(self, *, provider, provider_id):
            return None

    catalog = ExactCatalog()
    taste = FakeTaste(FakeSnapshot({"Exact Favorite": _match("proven", 1.0)}))
    service = MusicRequestService(
        app_state=SimpleNamespace(automation=SimpleNamespace(current_mode="working")),
        catalog=catalog,
        taste_provider=taste,
        discovery=FakeDiscovery(),
        approval_service=Approval(),
    )

    result = await service.record_trust_event(
        client_event_id="approve-exact-1",
        action="approve",
        provider=candidate.provider,
        provider_id=candidate.provider_id,
        source="test",
    )

    assert catalog.lookup_calls == [(candidate.provider, candidate.provider_id)]
    assert result["candidate"]["provider_id"] == candidate.provider_id
    assert result["trust"]["playback_eligible"] is True


@pytest.mark.asyncio
async def test_listening_mood_balances_familiar_and_discovery_without_changing_legacy():
    candidates = [_favorite(f"Known {index}") for index in range(6)]
    matches = {candidate.title: _match("familiar", 0.4) for candidate in candidates}
    service, _, _, discovery = _service(candidates=candidates, matches=matches)
    result = await service.preview(MusicRequest(request_text="relaxing", listening=True), count=6)
    assert len(result.familiar_suggestions) == 3
    assert discovery.calls[-1]["count"] == 3
    assert result.resolved_request.familiarity_target == 0.5
    assert result.resolved_request.novelty_target == 0.5
    legacy = await service.preview(MusicRequest(request_text="relaxing"), count=6)
    assert len(legacy.familiar_suggestions) == 5
    assert discovery.calls[-1]["count"] == 1


def test_listening_new_adjective_means_explicit_discovery():
    result = MusicRequestResolver().resolve(MusicRequest(request_text="new", listening=True))
    assert result.kind == "discovery"
    assert result.semantic_request is None
    assert result.policy == "explore"


@pytest.mark.asyncio
@pytest.mark.parametrize("text,expected", [
    ("party", "Party Brass"), ("upbeat", "Upbeat Pop"), ("focus", "Study Piano"),
    ("something familiar", "Purple Rain"),
])
async def test_listening_music_buttons_rank_music_before_soundscapes_and_issue_matching_ticket(text, expected):
    from unittest.mock import AsyncMock
    from backend.services.music_listening_choices import build_listening_choices
    from backend.services.music_session_service import ListeningSessionService
    from backend.services.playlist_catalog import SonosFavoritesCatalog

    titles = ["Thunderstorms", "Infinite Rain", "Forest Sounds", "Purple Rain",
              "Party Brass", "Upbeat Pop", "Study Piano", "Party Unknown"]
    matches = {name: _match("proven", 1) for name in titles[:3]}
    matches["Purple Rain"] = _match("proven", 0.7)
    matches.update({name: _match("familiar", 0.2) for name in titles[4:7]})
    service, _, _, discovery = _service(matches=matches)
    service._catalog = SonosFavoritesCatalog(SimpleNamespace(
        connected=True, get_favorites=AsyncMock(return_value=[
            {"title": name, "uri": f"fixture:{i}"} for i, name in enumerate(titles)
        ])))
    discovery.result = SimpleNamespace(
        status="no_candidates", clusters=(), shadow=True, actuation_allowed=False,
        to_dict=lambda: {"status": "no_candidates", "clusters": []},
    )
    result = await service.preview(MusicRequest(request_text=text, listening=True))
    cards = build_listening_choices(result.to_dict())["choices"]
    assert cards[0]["title"] == expected
    assert not set(titles[:3] + ["Party Unknown"]).intersection(row["title"] for row in cards)
    ticket = ListeningSessionService(service._app_state, None).issue(result, owner_scope="owner")
    assert ticket["choice_ids"] == sorted(row["id"] for row in cards)
    assert ticket["actuation_allowed"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("alias", ["Calm", "Chill", "Soft", "Mellow"])
async def test_relaxing_prefers_matching_titles_over_unrelated_favorites(alias):
    titles = ["Live Dance", f"{alias} Piano", "Relaxing Guitar"]
    service, _, _, _ = _service(
        matches={name: _match("proven", score) for name, score in zip(titles, (1, 0.5, 0), strict=True)},
        candidates=[_favorite(name) for name in titles],
    )
    result = await service.preview(MusicRequest(request_text="relaxing", listening=True))
    assert [row.candidate.title for row in result.familiar_suggestions] == titles[::-1]


@pytest.mark.asyncio
async def test_revoked_favorite_cannot_consume_the_last_listening_slot():
    from unittest.mock import AsyncMock

    service, _, _, _ = _service(
        matches={"First": _match("proven", 1), "Second": _match("familiar", 0)},
        candidates=[_favorite("First"), _favorite("Second")],
    )
    service._approval_service = SimpleNamespace(latest_actions=AsyncMock(
        return_value={("sonos_favorite", "first"): "revoke"}))
    result = await service.preview(MusicRequest(request_text="something familiar", listening=True), count=1)
    assert [item.candidate.title for item in result.familiar_suggestions] == ["Second"]


@pytest.mark.asyncio
async def test_listening_discovery_cannot_substitute_a_known_favorite_or_issue_empty_ticket():
    from backend.services.music_session_service import ListeningSessionService

    service, _, catalog, discovery = _service(
        matches={"Known": _match("proven", 1)}, candidates=[_favorite("Known")])
    discovery.result = SimpleNamespace(status="source_unavailable", clusters=())
    result = await service.preview(MusicRequest(request_text="new", listening=True))
    assert result.status == "source_unavailable" and not result.familiar_suggestions
    assert not catalog.calls
    assert ListeningSessionService(service._app_state, None).issue(result, owner_scope="owner") == {
        "status": "unavailable", "reason": "preview_unavailable",
    }


@pytest.mark.asyncio
async def test_music_chip_abstains_when_only_soundscape_known_but_preserves_explicit_request():
    service, _, _, _ = _service(
        matches={"Rain Sounds": _match("proven", 1)}, candidates=[_favorite("Rain Sounds")])
    for text, listening, eligible in [
        ("party", True, False), ("something familiar", True, False),
        ("rain sounds", True, True), ("relaxing", True, False), ("party", False, True),
    ]:
        result = await service.preview(MusicRequest(request_text=text, listening=listening))
        assert bool(result.familiar_suggestions) is eligible


@pytest.mark.asyncio
@pytest.mark.parametrize("button,expected", [
    ("upbeat", "High Energy"), ("party", "EDM Mix"),
    ("focus", "Study Beats"), ("relaxing", "Chillout Piano"),
    ("something familiar", "Weekend Picks"),
])
async def test_button_prefers_distinct_musical_matches_and_preserves_explicit_sounds(button, expected):
    titles = ["Rain Sounds for Focus", "Thunderstorms for Sleep", "Weekend Picks",
              "High Energy", "EDM Mix", "Study Beats", "Chillout Piano"]
    service, _, _, _ = _service(
        candidates=[_favorite(title) for title in titles],
        matches={name: _match("proven", 1 - index / 10) for index, name in enumerate(titles)},
    )
    result = await service.preview(MusicRequest(request_text=button, listening=True))
    picks = [row.candidate.title for row in result.familiar_suggestions]
    assert picks[0] == expected
    assert set(picks).isdisjoint(titles[:2])
    explicit = await service.preview(MusicRequest(request_text=titles[0], listening=True))
    assert explicit.familiar_suggestions[0].candidate.title == titles[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("button,opposite", [
    ("party", "Sleep Music"), ("upbeat", "Calm Piano"),
    ("focus", "Party Anthems"), ("relaxing", "Upbeat Pop"),
])
async def test_button_prefers_neutral_fallback_over_opposite_mood(button, opposite):
    service, _, _, _ = _service(
        candidates=[_favorite(opposite), _favorite("Weekend Picks")],
        matches={opposite: _match("proven", 1), "Weekend Picks": _match("familiar", 0)},
    )
    result = await service.preview(MusicRequest(request_text=button, listening=True))
    assert [row.candidate.title for row in result.familiar_suggestions] == ["Weekend Picks", opposite]
