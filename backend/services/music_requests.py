from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING, Any, Optional

from backend.services.lastfm_recent_seeds import RecentListeningSeedAdapter
from backend.services.music_discovery import MusicDiscoveryResult, MusicDiscoveryService
from backend.services.music_semantics import CONCEPT_ALIASES, DeterministicSemanticIntentResolver
from backend.services.music_taste import MusicTasteProvider
from backend.services.music_trust import MusicApprovalService, MusicTrustDecision, MusicTrustPolicy
from backend.services.playlist_catalog import MusicCatalog, VerifiedMusicCandidate

if TYPE_CHECKING:
    from backend.services.music_curator import MusicIntent

REQUEST_KINDS = ("familiar", "discovery", "mood", "recommendation")
REQUEST_MODES = ("general", "gameday", "social", "gaming", "working", "relax")
_MODE_ALIASES = {"pregameday": "gameday"}

# Narrow title hints for the listening buttons only. A song title containing
# "rain" or an explicit soundscape search is not a reason to hide a favorite.
_SOUNDSCAPE = re.compile(
    r"(?:(?:(?:infinite|steady|heavy|gentle|relaxing) )?(?:rain(?:fall)?|thunderstorms?)(?: sounds?)?"
    r"|(?:forest|nature|ocean|sleep) sounds?|(?:white|pink|brown) noise)"
    r"(?: for (?:deep )?(?:focus|sleep|study|relaxation))?", re.I,
)

_BUTTON_HINTS = {
    "party": CONCEPT_ALIASES["party"] + CONCEPT_ALIASES["dance"],
    "upbeat": CONCEPT_ALIASES["upbeat"] + CONCEPT_ALIASES["energetic"],
    "focus": CONCEPT_ALIASES["focus"] + ("lo fi", "lofi", "working"),
    "relaxing": CONCEPT_ALIASES["calm"] + CONCEPT_ALIASES["chill"],
}


def _button_match(button: str, title: str) -> int:
    words = " " + " ".join(re.findall(r"[a-z0-9]+", title.casefold())) + " "
    if f" {button} " in words:
        return 2
    if any(f" {alias} " in words for alias in _BUTTON_HINTS.get(button, ())):
        return 1
    # Keep conflicting favorites available, behind neutral fallbacks.
    if button in {"party", "upbeat"}:
        opposing = ("sleep", "calm", "relaxing", "meditation")
    else:
        opposing = ("party", "upbeat", "workout", "high energy")
    return -1 if any(f" {word} " in words for word in opposing) else 0


_FAMILIAR_PHRASES = (
    "something familiar", "play familiar", "familiar music", "music i know",
    "something i know", "my favorites", "one of my favorites",
)
_DISCOVERY_PHRASES = (
    "play new music", "new music", "something new", "discover music",
    "discover something", "new artist", "new artists",
)
_RECOMMEND_PHRASES = (
    "what do you recommend", "recommend music", "recommend something",
    "what should i listen to", "give me a recommendation",
)


@dataclass(frozen=True)
class MusicRequest:
    request_text: str = ""
    kind: Optional[str] = None
    mode: Optional[str] = None
    semantic_request: Optional[str] = None
    source: str = "dashboard:music_request"
    listening: bool = False


@dataclass(frozen=True)
class ResolvedMusicRequest:
    request_text: str
    kind: str
    mode: str
    policy: str
    familiarity_target: float
    novelty_target: float
    semantic_request: Optional[str]
    semantic_key: Optional[str]
    semantic_concepts: tuple[str, ...]
    source: str
    rationale: str
    provenance: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["semantic_concepts"] = list(self.semantic_concepts)
        data["provenance"] = list(self.provenance)
        return data


@dataclass(frozen=True)
class FamiliarMusicSuggestion:
    candidate: VerifiedMusicCandidate
    score: float
    taste_classification: str
    taste_preference: float
    reasons: tuple[str, ...]
    trust: MusicTrustDecision | None = None
    _score_without_replay: float | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        score = self.score if self._score_without_replay is None else self._score_without_replay
        return {
            "candidate": self.candidate.to_dict(),
            "score": round(score, 4),
            "taste_classification": self.taste_classification,
            "taste_preference": round(self.taste_preference, 4),
            "reasons": list(self.reasons),
            "trust": self.trust.to_dict() if self.trust is not None else None,
        }


@dataclass(frozen=True)
class MusicRequestResult:
    status: str
    resolved_request: ResolvedMusicRequest
    familiar_suggestions: tuple[FamiliarMusicSuggestion, ...]
    discovery: Optional[MusicDiscoveryResult]
    note: Optional[str] = None
    shadow: bool = True
    actuation_allowed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "shadow": self.shadow,
            "actuation_allowed": self.actuation_allowed,
            "resolved_request": self.resolved_request.to_dict(),
            "familiar_suggestions": [item.to_dict() for item in self.familiar_suggestions],
            "discovery": self.discovery.to_dict() if self.discovery is not None else None,
            "note": self.note,
        }


class MusicRequestResolver:
    """Resolve manual music language into one stable, provider-neutral contract."""

    def __init__(self, semantic_resolver: Optional[DeterministicSemanticIntentResolver] = None) -> None:
        self._semantic_resolver = semantic_resolver or DeterministicSemanticIntentResolver()

    def resolve(self, request: MusicRequest, *, current_mode: Optional[str] = None) -> ResolvedMusicRequest:
        text = str(request.request_text or "").strip()
        normalized = self._normalize(text)
        mode = self._mode(request.mode or current_mode)
        explicit_kind = str(request.kind or "").strip().casefold() or None
        if explicit_kind is not None and explicit_kind not in REQUEST_KINDS:
            raise ValueError(f"unsupported music request kind: {explicit_kind}")

        familiar = self._contains(normalized, _FAMILIAR_PHRASES)
        discovery = self._contains(normalized, _DISCOVERY_PHRASES) or (
            request.listening and normalized in {"new", "discover"}
        )
        if familiar and discovery:
            raise ValueError("music request cannot ask for both familiar and new music")
        if explicit_kind == "familiar" and discovery:
            raise ValueError("structured familiar request conflicts with new-music language")
        if explicit_kind == "discovery" and familiar:
            raise ValueError("structured discovery request conflicts with familiar-music language")
        kind = explicit_kind or self._infer_kind(normalized, familiar=familiar, discovery=discovery)
        semantic_request = self._semantic_request(request, normalized, kind)
        semantic = None
        if semantic_request:
            semantic = self._semantic_resolver.resolve(mode=mode, request=semantic_request)

        if kind == "familiar":
            policy, familiarity, novelty = "gentle", 1.0, 0.0
            rationale = "Strict familiarity request; only proven/familiar identities may satisfy it."
        elif kind == "discovery":
            policy, familiarity, novelty = "explore", 0.2, 0.8
            rationale = "Explicit discovery request; raise novelty while retaining taste adjacency."
        else:
            policy, familiarity, novelty = "gentle", 0.8, 0.2
            rationale = "Ordinary request; keep the result familiarity-heavy with bounded exploration."

        provenance = ["music_request_resolver", f"source:{request.source}"]
        provenance.append("explicit_kind" if explicit_kind else "deterministic_phrase")
        provenance.append(f"mode:{mode}")
        if semantic is not None:
            provenance.extend(semantic.provenance)
        return ResolvedMusicRequest(
            request_text=text,
            kind=kind,
            mode=mode,
            policy=policy,
            familiarity_target=familiarity,
            novelty_target=novelty,
            semantic_request=semantic_request,
            semantic_key=semantic.key if semantic is not None else None,
            semantic_concepts=tuple(name for name, _ in semantic.concepts) if semantic else (),
            source=request.source,
            rationale=rationale,
            provenance=tuple(dict.fromkeys(provenance)),
        )

    @staticmethod
    def _normalize(text: str) -> str:
        text = text.casefold().replace("’", "'").replace("â€™", "'")
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @staticmethod
    def _contains(text: str, phrases: tuple[str, ...]) -> bool:
        return any(phrase in text for phrase in phrases)

    @staticmethod
    def _mode(value: Optional[str]) -> str:
        mode = str(value or "general").strip().casefold() or "general"
        mode = _MODE_ALIASES.get(mode, mode)
        return mode if mode in REQUEST_MODES else "general"

    @staticmethod
    def _infer_kind(text: str, *, familiar: bool, discovery: bool) -> str:
        if familiar:
            return "familiar"
        if discovery:
            return "discovery"
        if any(phrase in text for phrase in _RECOMMEND_PHRASES) or not text:
            return "recommendation"
        return "mood"

    def _semantic_request(self, request: MusicRequest, text: str, kind: str) -> Optional[str]:
        explicit = str(request.semantic_request or "").strip()
        if explicit:
            return explicit
        if kind in {"mood"}:
            return request.request_text.strip() or None
        if kind not in {"familiar", "discovery"} or not text:
            return None

        if request.listening and kind == "discovery" and text in {"new", "discover"}:
            return None
        residual = text
        phrases = _FAMILIAR_PHRASES if kind == "familiar" else _DISCOVERY_PHRASES
        for phrase in sorted(phrases, key=len, reverse=True):
            residual = residual.replace(phrase, " ")
        tokens = re.findall(r"[a-z0-9]+", residual)
        ignored = {
            "a", "and", "for", "give", "home", "hub", "i", "me", "music",
            "my", "play", "please", "some", "something", "the", "to", "want",
        }
        meaningful = [token for token in tokens if token not in ignored]
        return " ".join(meaningful) or None


class MusicRequestService:
    """Suggestion-only manual request surface over familiar and discovery evidence."""

    def __init__(
        self,
        *,
        app_state: Any,
        catalog: MusicCatalog,
        taste_provider: MusicTasteProvider,
        discovery: MusicDiscoveryService,
        resolver: Optional[MusicRequestResolver] = None,
        approval_service: MusicApprovalService | None = None,
        trust_policy: MusicTrustPolicy | None = None,
    ) -> None:
        self._app_state = app_state
        self._catalog = catalog
        self._taste_provider = taste_provider
        self._discovery = discovery
        self._resolver = resolver or MusicRequestResolver()
        self._approval_service = approval_service
        self._trust_policy = trust_policy or MusicTrustPolicy()

    def status(self) -> dict[str, Any]:
        return {
            "shadow": True,
            "actuation_allowed": False,
            "supported_kinds": list(REQUEST_KINDS),
            "supported_modes": list(REQUEST_MODES),
            "familiar_catalog_available": bool(getattr(self._catalog, "available", True)),
            "discovery_enabled": self._discovery.enabled,
            "provider_catalog": self._provider_catalog_status(),
        }

    async def preview(
        self,
        request: MusicRequest,
        *,
        count: int = 6,
        tracks_per_artist: int = 3,
        recent_listening: RecentListeningSeedAdapter | None = None,
    ) -> MusicRequestResult:
        if count < 1 or count > 10:
            raise ValueError("count must be between 1 and 10")
        if tracks_per_artist < 1 or tracks_per_artist > 5:
            raise ValueError("tracks_per_artist must be between 1 and 5")
        current_mode = self._current_mode()
        resolved = self._resolver.resolve(request, current_mode=current_mode)
        familiar_limit, discovery_limit = self._allocation(resolved.kind, count)
        if request.listening and resolved.kind in {"mood", "recommendation"}:
            # Balance the two evidence lanes for the listening-first surface only.
            discovery_limit = count // 2 if count > 1 else 1
            familiar_limit = count - discovery_limit
            resolved = replace(
                resolved, familiarity_target=0.5, novelty_target=0.5,
                rationale="Balanced familiar and discovery choices; availability may vary.",
                provenance=(*resolved.provenance, "listening:balanced"),
            )

        familiar: tuple[FamiliarMusicSuggestion, ...] = ()
        familiar_note: Optional[str] = None
        if familiar_limit:
            familiar, familiar_note = await self._familiar_suggestions(
                resolved, limit=familiar_limit, listening=request.listening,
            )

        discovery_result: Optional[MusicDiscoveryResult] = None
        if discovery_limit:
            discovery_options: dict[str, Any] = {}
            if request.listening and recent_listening is not None:
                discovery_options.update(
                    recent_listening=recent_listening, approval_service=self._approval_service,
                )
            discovery_result = await self._discovery.preview(
                resolved.mode,
                policy=resolved.policy,
                count=discovery_limit,
                tracks_per_artist=tracks_per_artist,
                intent=resolved.semantic_request,
                explicit_user_intent=bool(resolved.semantic_request),
                **discovery_options,
            )

        has_discovery = bool(discovery_result and discovery_result.clusters)
        if familiar or has_discovery:
            status = "shadow_ready"
        elif discovery_result is not None and discovery_result.status == "source_unavailable":
            status = "source_unavailable"
        else:
            status = "no_candidates"
        return MusicRequestResult(
            status=status,
            resolved_request=resolved,
            familiar_suggestions=familiar,
            discovery=discovery_result,
            note=familiar_note,
        )

    async def record_trust_event(
        self,
        *,
        client_event_id: str,
        action: str,
        provider: str,
        provider_id: str,
        source: str,
    ) -> dict[str, Any]:
        if self._approval_service is None:
            raise ValueError("music approval service is unavailable")
        action = action.strip().casefold()
        provider = provider.strip()
        provider_id = provider_id.strip()
        if not provider or not provider_id:
            raise ValueError("provider and provider_id are required")

        from backend.services.music_curator import MusicIntent

        identity_intent = MusicIntent(
            energy=0.5, familiarity=1.0, novelty=0.0, nostalgia=0.5,
            singalong=0.5, aggressiveness=0.3, background_focus=0.5,
            genres=(), themes=(), search_concepts=(),
            rationale="resolve exact candidate for trust event", source="music_trust",
        )
        candidate = None
        exact_lookup = getattr(self._catalog, "get_by_identity", None)
        if exact_lookup is not None:
            candidate = await exact_lookup(provider, provider_id)
        else:
            # Compatibility fallback for older/simple catalog implementations.
            candidates = await self._catalog.search(identity_intent, limit=100)
            candidate = next((
                item for item in candidates
                if item.provider == provider and item.provider_id == provider_id
            ), None)
        if candidate is None:
            if action != "revoke":
                raise ValueError("candidate is not currently available from the trusted catalog")
            prior = await self._approval_service.latest_record(
                provider=provider, provider_id=provider_id,
            )
            if prior is None:
                raise ValueError("candidate has no prior approval to revoke")
            candidate = VerifiedMusicCandidate(
                provider=prior["provider"],
                provider_id=prior["provider_id"],
                media_type=prior["media_type"],
                title=prior["title"],
                uri="",
                source="approval_ledger",
                verified=False,
                catalog_verified=False,
                playback_capability="unknown",
                playback_adapter=prior.get("playback_adapter"),
                playback_reference=prior.get("playback_reference"),
            )

        match = None
        if action != "revoke":
            snapshot = await self._taste_provider.snapshot()
            taste_mode = self._current_mode()
            match = snapshot.classify_candidate(
                candidate, mode=None if taste_mode in (None, "general") else taste_mode,
            )
        approval, duplicate = await self._approval_service.record(
            client_event_id=client_event_id,
            action=action,
            candidate=candidate,
            source=source,
        )
        latest_actions = await self._approval_service.latest_actions([candidate])
        current_action = latest_actions.get((candidate.provider, candidate.provider_id))
        decision = self._trust_policy.decide(
            candidate, match, approval_action=current_action,
        )
        return {
            "status": "ok",
            "shadow": True,
            "actuation_allowed": False,
            "duplicate": duplicate,
            "approval": approval,
            "current_approval_action": current_action,
            "candidate": candidate.to_dict(),
            "trust": decision.to_dict(),
        }

    def _provider_catalog_status(self) -> dict[str, Any] | None:
        catalog = getattr(self._app_state, "music_apple_catalog", None)
        if catalog is None:
            return None
        status = getattr(catalog, "status", None)
        if callable(status):
            return status()
        return {
            "provider": getattr(catalog, "provider_name", "unknown"),
            "service": getattr(catalog, "service_name", None),
            "sonos_available": bool(getattr(catalog, "available", False)),
            "actuation_allowed": False,
        }

    def _current_mode(self) -> Optional[str]:
        automation = getattr(self._app_state, "automation", None)
        return getattr(automation, "current_mode", None) if automation is not None else None

    @staticmethod
    def _allocation(kind: str, count: int) -> tuple[int, int]:
        if kind == "familiar":
            return count, 0
        if kind == "discovery":
            return 0, count
        discovery = max(1, count // 5) if count >= 4 else 0
        return count - discovery, discovery

    async def _familiar_suggestions(
        self,
        resolved: ResolvedMusicRequest,
        *,
        limit: int,
        listening: bool,
    ) -> tuple[tuple[FamiliarMusicSuggestion, ...], Optional[str]]:
        try:
            snapshot = await self._taste_provider.snapshot()
        except Exception as exc:
            return (), f"taste snapshot unavailable: {type(exc).__name__}"

        intent = self._catalog_intent(resolved)
        candidates = await self._catalog.search(intent, limit=max(30, limit * 6))
        approval_actions = (
            await self._approval_service.latest_actions(candidates)
            if self._approval_service is not None else {}
        )
        ranked: list[FamiliarMusicSuggestion] = []
        taste_mode = None if resolved.mode == "general" else resolved.mode
        button = resolved.request_text.casefold() if listening else ""
        music_button = button in _BUTTON_HINTS or button == "something familiar"
        for candidate in candidates:
            if listening and approval_actions.get((candidate.provider, candidate.provider_id)) == "revoke":
                continue
            if music_button and _SOUNDSCAPE.fullmatch(candidate.title.strip()):
                continue
            if (
                not candidate.verified
                or not candidate.catalog_verified
                or not candidate.playback_capable
                or not candidate.title.strip()
                or not candidate.uri.strip()
            ):
                continue
            match = snapshot.classify_candidate(candidate, mode=taste_mode)
            if match.classification not in {"familiar", "proven"}:
                continue
            class_score = 1.0 if match.classification == "proven" else 0.8
            catalog_score = max(
                0.0,
                min(1.0, float(candidate.metadata.get("catalog_match_score") or 0.0)),
            )
            def score_for(preference: float) -> float:
                bounded = max(-1.0, min(1.0, float(preference)))
                preference_score = (bounded + 1.0) / 2.0
                return min(1.0, 0.72 * class_score + 0.18 * preference_score + 0.10 * catalog_score)

            baseline_preference = match.baseline_preference
            reasons = [
                "catalog-verified, Sonos-playback-capable favorite",
                f"taste {match.classification} ({baseline_preference:+.2f})",
            ]
            matched = candidate.metadata.get("matched_concepts") or []
            if matched:
                reasons.append("matched request: " + ", ".join(str(x) for x in matched[:4]))
            trust = self._trust_policy.decide(
                candidate, match,
                approval_action=approval_actions.get((candidate.provider, candidate.provider_id)),
            )
            ranked.append(FamiliarMusicSuggestion(
                candidate=candidate,
                score=score_for(match.preference),
                taste_classification=match.classification,
                taste_preference=baseline_preference,
                reasons=tuple(reasons),
                trust=trust,
                _score_without_replay=score_for(baseline_preference),
            ))
        ranked.sort(key=lambda item: (-item.score, item.candidate.title.casefold()))
        if button in _BUTTON_HINTS and resolved.kind == "mood":
            # Keep taste order within each tier. Never promote a novel favorite
            # to familiar just because its name matches the requested mood.
            ranked.sort(key=lambda item: _button_match(button, item.candidate.title), reverse=True)
        note = None if ranked else "no favorite currently has enough evidence to call it familiar"
        if listening and not ranked:
            note = "no eligible familiar favorite for this request"
        return tuple(ranked[:limit]), note

    def _catalog_intent(self, resolved: ResolvedMusicRequest) -> MusicIntent:
        from backend.services.music_curator import MusicIntent

        concepts = resolved.semantic_concepts
        return MusicIntent(
            energy=0.5,
            familiarity=resolved.familiarity_target,
            novelty=resolved.novelty_target,
            nostalgia=0.5,
            singalong=0.5,
            aggressiveness=0.3,
            background_focus=0.5,
            genres=(),
            themes=concepts,
            search_concepts=concepts,
            rationale=resolved.rationale,
            source="music_request_resolver",
        )
