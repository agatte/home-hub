"""Central evidence-backed Sonos ownership leases (#274)."""
from __future__ import annotations

import asyncio
import logging
import uuid
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Iterable

logger = logging.getLogger("home_hub.audio_ownership")

AUDIO_OWNERSHIP_SETTING_KEY = "audio_ownership_leases"
AUDIO_OWNERSHIP_VERSION = 1

QUEUE_SOURCE = "queue_source"
TRANSPORT = "transport"
VOLUME = "volume"
INTERRUPTION = "interruption"
AUDIO_DIMENSIONS = frozenset({QUEUE_SOURCE, TRANSPORT, VOLUME, INTERRUPTION})

MANUAL_TRANSPORT_DIMENSIONS = frozenset({QUEUE_SOURCE, TRANSPORT, INTERRUPTION})
MANUAL_QUEUE_DIMENSIONS = MANUAL_TRANSPORT_DIMENSIONS
MANUAL_VOLUME_DIMENSIONS = frozenset({VOLUME, INTERRUPTION})

LEASE_TYPE_EXCLUSIVE = "exclusive"
LEASE_TYPE_INTERRUPTION = "interruption"

SettingLoader = Callable[[str], Awaitable[dict]]
SettingSaver = Callable[[str, dict], Awaitable[None]]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dimensions(values: Iterable[str]) -> frozenset[str]:
    dims = frozenset(str(value) for value in values)
    unknown = dims - AUDIO_DIMENSIONS
    if not dims or unknown:
        raise ValueError(f"invalid audio ownership dimensions: {sorted(unknown or dims)}")
    return dims


@dataclass(frozen=True)
class ListeningAppendToken:
    """Process-local fence for append-only listening, never transport custody."""

    generation: int
    manual_revision: int
    authority_id: str


class AudioOwnershipService:
    """Durable lease registry for autonomous Sonos writers.

    Leases grant no device authority by themselves. Callers must still prove
    live Sonos evidence before every consequential write/release. The registry
    answers only the shared question: which HomeHub subsystem still owns which
    dimensions, and has a newer/manual intent invalidated that claim?
    """

    def __init__(self, *, setting_loader: SettingLoader, setting_saver: SettingSaver) -> None:
        self._load_setting = setting_loader
        self._save_setting = setting_saver
        self._lock = asyncio.Lock()
        self._manual_intent_revision = 0
        self._selected_manual_revision = 0
        self._listening_append_generation = 0
        self._listening_authority_id = uuid.uuid4().hex
        self._lifecycle_revision = 0
        self._lifecycle_away = False
        self._loaded = False
        self._generation = 0
        self._leases: dict[str, dict[str, Any]] = {}
        self._pending_retirements: dict[str, int | None] = {}
        self._last_invalidation: dict[str, Any] | None = None
        # Ephemeral per-dimension epochs for low-priority/opportunistic writers.
        # These deliberately do not persist: no opportunistic operation survives
        # process restart, while durable leases still do.
        self._opportunistic_epochs: dict[str, int] = {
            dimension: 0 for dimension in AUDIO_DIMENSIONS
        }

    def _touch_opportunistic_locked(
        self, dimensions: Iterable[str], *, preserve_listening_append: bool = False,
    ) -> None:
        # Synchronous on the owning event loop. Interruption ingress also calls
        # this before acquiring the lock so admitted writers can observe it.
        dimensions = frozenset(dimensions)
        for dimension in dimensions:
            self._opportunistic_epochs[dimension] += 1
        if not preserve_listening_append and dimensions & MANUAL_TRANSPORT_DIMENSIONS:
            self._listening_append_generation += 1

    def record_manual_intent(self, dimensions: Iterable[str]) -> int:
        """Record explicit Q/T ingress before any learning/status/lock await."""
        selected = _dimensions(dimensions)
        self._selected_manual_revision += 1
        if selected.intersection((QUEUE_SOURCE, TRANSPORT)):
            self._manual_intent_revision += 1
        return self._manual_intent_revision

    def capture_manual_intent(self) -> int:
        """Capture before any departure await; intent entry is event-loop local."""
        return self._manual_intent_revision

    def capture_selected_manual_intent(self) -> int:
        # A later manual volume/interruption command must also fence a selected
        # start. Keep the existing transport-only revision contract unchanged.
        return self._selected_manual_revision

    def selected_manual_epoch(self) -> dict[str, int]:
        # Before a slow lookup this is only a veto at admission. Capture a
        # fresh epoch within the admitted manual transaction for actual writes.
        return dict(self._opportunistic_epochs)

    async def set_lifecycle_away(self, away: bool) -> int:
        """Fence autonomous transport (including TTS restore), without a lease.

        Durable occupancy departures persist first; legacy audio callbacks do
        not establish occupancy. Q/V/I provenance survives; retiring T prevents
        Home from reviving pre-departure transport authority. Restart re-arms
        this fence rather than replaying a departure command.
        The lock waits for any already admitted Sonos worker to settle.
        """
        async with self._lock:
            self._lifecycle_revision += 1
            self._lifecycle_away = away
            if away:
                try:
                    await self._load_locked()
                    await self._invalidate_manual_locked(
                        frozenset((TRANSPORT,)), source="lifecycle", reason="away",
                    )
                except Exception:
                    # Durable departure is already committed. Keep the fence even
                    # when provenance storage fails; lights-off must continue.
                    # Startup re-arms this fence before any departure replay.
                    logger.exception("Away audio provenance retirement failed")
            else:
                self._touch_opportunistic_locked((TRANSPORT,))
            return self._lifecycle_revision

    def departure_is_current(self, manual_revision: int, lifecycle_revision: int) -> bool:
        """Also checked by the settled worker after its final device proof."""
        return (
            self._lifecycle_away
            and lifecycle_revision == self._lifecycle_revision
            and manual_revision == self._manual_intent_revision
        )

    async def run_departure_pause(
        self, manual_revision: int, lifecycle_revision: int,
        operation: Callable[[], Awaitable[Any]],
    ) -> tuple[bool, Any]:
        """Lifecycle outranks leases; newer manual intent or Home cancels it."""
        async with self._lock:
            if not self.departure_is_current(manual_revision, lifecycle_revision):
                return False, None
            return True, await operation()

    async def run_mode_pause(
        self, manual_revision: int, still_allowed: Callable[[], bool],
        operation: Callable[[], Awaitable[Any]],
    ) -> tuple[bool, Any]:
        """One-off semantic pause has no lease or physical lifecycle authority."""
        async with self._lock:
            if manual_revision != self._manual_intent_revision or not still_allowed():
                return False, None
            await self._load_locked()
            # A semantic pause must not turn a TTS interruption into evidence
            # of external transport takeover and thereby destroy its restore.
            if any(INTERRUPTION in lease.get("dimensions", ()) for lease in self._leases.values()):
                return False, None
            return True, await operation()

    async def load(self) -> None:
        async with self._lock:
            await self._load_locked()

    async def _load_locked(self) -> None:
        if self._loaded:
            return
        raw = await self._load_setting(AUDIO_OWNERSHIP_SETTING_KEY) or {}
        if self._pending_retirements:
            raw = deepcopy(raw)
            await self._reconcile_failed_claim_locked(raw)
            stored_generation = int(raw.get("generation") or 0)
            self._pending_retirements.clear()
            if stored_generation < self._generation:
                # Save failed before commit. Keep local intent fences intact.
                self._loaded = True
                return
            self._leases.clear()
            self._last_invalidation = None
        if raw.get("version") == AUDIO_OWNERSHIP_VERSION:
            try:
                self._generation = max(0, int(raw.get("generation") or 0))
            except (TypeError, ValueError):
                self._generation = 0
            leases = raw.get("leases")
            if isinstance(leases, dict):
                for lease_id, lease in leases.items():
                    if not isinstance(lease, dict):
                        continue
                    dims = frozenset(lease.get("dimensions") or ())
                    if not dims or not dims <= AUDIO_DIMENSIONS:
                        continue
                    item = deepcopy(lease)
                    item["lease_id"] = str(lease_id)
                    item["dimensions"] = sorted(dims)
                    item["lease_type"] = (
                        LEASE_TYPE_INTERRUPTION
                        if item.get("lease_type") == LEASE_TYPE_INTERRUPTION
                        else LEASE_TYPE_EXCLUSIVE
                    )
                    self._leases[str(lease_id)] = item
            last = raw.get("last_invalidation")
            if isinstance(last, dict):
                self._last_invalidation = deepcopy(last)
        elif raw:
            logger.warning("Ignoring malformed/unsupported persisted audio ownership state")
        self._loaded = True

    async def _persist_locked(self) -> None:
        await self._save_setting(
            AUDIO_OWNERSHIP_SETTING_KEY,
            {
                "version": AUDIO_OWNERSHIP_VERSION,
                "generation": self._generation,
                "leases": deepcopy(self._leases),
                "last_invalidation": deepcopy(self._last_invalidation),
            },
        )

    async def _reconcile_failed_claim_locked(self, raw: dict) -> None:
        # A save may raise after committing. Only retire the unreturned claim
        # and reservations preempted by this very command, never a newer owner.
        if raw and raw.get("version") != AUDIO_OWNERSHIP_VERSION:
            raise RuntimeError("Cannot reconcile unknown audio ownership version")
        leases = raw.get("leases", {})
        retired = [
            key for key, generation in self._pending_retirements.items()
            if key in leases and leases[key].get("generation") == generation
        ]
        if not retired:
            return
        for key in retired:
            del leases[key]
        previous = int(raw["generation"])
        if previous < self._generation:
            raw["last_invalidation"] = deepcopy(self._last_invalidation)
        raw["generation"] = max(previous, self._generation) + 1
        await self._save_setting(AUDIO_OWNERSHIP_SETTING_KEY, raw)

    async def _save_claim_locked(
        self, lease: dict[str, Any], preempted: dict[str, int | None] | None = None,
    ) -> None:
        lease_id = lease["lease_id"]
        self._leases[lease_id] = lease
        try:
            await self._persist_locked()
        except (Exception, asyncio.CancelledError):
            del self._leases[lease_id]
            self._pending_retirements = {**(preempted or {}), lease_id: lease["generation"]}
            self._loaded = False
            try:
                await self._load_locked()
            except Exception:
                # No authority can be issued until a subsequent reload succeeds.
                logger.exception("Audio claim reconciliation deferred")
            raise

    async def acquire(
        self,
        *,
        owner: str,
        purpose: str,
        dimensions: Iterable[str],
        evidence: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        requested = _dimensions(dimensions)
        owner = str(owner).strip()
        purpose = str(purpose).strip()
        if not owner or not purpose:
            raise ValueError("owner and purpose are required")

        async with self._lock:
            await self._load_locked()
            for lease in self._leases.values():
                if requested.intersection(lease.get("dimensions") or ()):
                    return None
            self._generation += 1
            self._touch_opportunistic_locked(requested)
            lease_id = uuid.uuid4().hex
            lease = {
                "lease_id": lease_id,
                "owner": owner,
                "purpose": purpose,
                "lease_type": LEASE_TYPE_EXCLUSIVE,
                "dimensions": sorted(requested),
                "generation": self._generation,
                "evidence": deepcopy(evidence or {}),
                "metadata": deepcopy(metadata or {}),
                "created_at": _utc_now_iso(),
            }
            await self._save_claim_locked(lease)
            logger.info(
                "audio ownership acquired owner=%s purpose=%s dims=%s gen=%s",
                owner, purpose, ",".join(sorted(requested)), self._generation,
            )
            return deepcopy(lease)

    async def acquire_interruption(
        self,
        *,
        owner: str,
        purpose: str,
        dimensions: Iterable[str],
        evidence: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        manual_source: str | None = None,
        manual_reason: str | None = None,
    ) -> dict[str, Any] | None:
        """Acquire a temporary overlay lease for a serialized interruption.

        Interruption leases may overlap ordinary autonomous leases. Existing
        owners keep their provenance, but run_if_valid blocks their writes for
        overlapping dimensions until the interruption retires. A second
        overlapping interruption is refused. Autonomous interruptions also
        refuse a conflicting reserved transaction; explicit manual
        interruptions atomically retire that unfinished reservation first.
        """
        requested = _dimensions(dimensions)
        if INTERRUPTION not in requested:
            raise ValueError("interruption lease must include interruption dimension")
        owner = str(owner).strip()
        purpose = str(purpose).strip()
        if not owner or not purpose:
            raise ValueError("owner and purpose are required")

        if manual_source is not None:
            self.record_manual_intent(requested)

        # Event-loop synchronous ingress fence, before waiting on a settled
        # writer. This is neither manual intent nor a durable/pending lease:
        # refusal/cancellation leaves only stale tokens invalidated.
        self._touch_opportunistic_locked(requested)

        async with self._lock:
            await self._load_locked()

            # Never displace an in-flight interruption. Check this before
            # retiring any reserved autonomous work so a second TTS request
            # cannot cause side effects merely by failing acquisition.
            for lease in self._leases.values():
                held = frozenset(lease.get("dimensions") or ())
                if (
                    lease.get("lease_type") == LEASE_TYPE_INTERRUPTION
                    and requested.intersection(held)
                ):
                    return None

            preempted: list[dict[str, Any]] = []
            retired: dict[str, int | None] = {}
            for lease_id, lease in list(self._leases.items()):
                held = frozenset(lease.get("dimensions") or ())
                overlap = requested.intersection(held)
                if not overlap:
                    continue
                phase = str((lease.get("evidence") or {}).get("phase") or "")
                if phase != "reserved":
                    continue
                if manual_source is None:
                    return None
                preempted.append({
                    "lease_id": lease_id,
                    "owner": lease.get("owner"),
                    "purpose": lease.get("purpose"),
                    "dimensions": sorted(overlap),
                })
                # A reservation is one unfinished transaction; partial
                # dimensional survival would leave an unusable zombie claim.
                retired[lease_id] = lease.get("generation")
                del self._leases[lease_id]

            if preempted:
                self._generation += 1
                self._last_invalidation = {
                    "generation": self._generation,
                    "source": str(manual_source or "manual")[:80],
                    "reason": str(
                        manual_reason or "manual_interruption_preempt_reserved"
                    )[:120],
                    "dimensions": sorted(requested),
                    "invalidated": deepcopy(preempted),
                    "created_at": _utc_now_iso(),
                }
                logger.info(
                    "manual interruption preempted reserved audio work "
                    "source=%s reason=%s leases=%s gen=%s",
                    manual_source,
                    manual_reason or "manual_interruption_preempt_reserved",
                    ",".join(item["lease_id"] for item in preempted),
                    self._generation,
                )

            # Remaining overlapping exclusive owners are established sessions
            # and intentionally survive underneath the interruption overlay.
            # Persist the exact identities so a restart/shutdown abandonment can
            # retire stale underlying authority without touching Sonos.
            overlaid_lease_ids = sorted(
                lease_id
                for lease_id, lease in self._leases.items()
                if lease.get("lease_type") != LEASE_TYPE_INTERRUPTION
                and requested.intersection(lease.get("dimensions") or ())
            )

            self._generation += 1
            self._touch_opportunistic_locked(requested)
            lease_id = uuid.uuid4().hex
            lease = {
                "lease_id": lease_id,
                "owner": owner,
                "purpose": purpose,
                "lease_type": LEASE_TYPE_INTERRUPTION,
                "dimensions": sorted(requested),
                "generation": self._generation,
                "evidence": deepcopy(evidence or {}),
                "metadata": deepcopy(metadata or {}),
                "overlaid_lease_ids": overlaid_lease_ids,
                "created_at": _utc_now_iso(),
            }
            await self._save_claim_locked(lease, retired)
            logger.info(
                "audio interruption acquired owner=%s purpose=%s dims=%s gen=%s",
                owner, purpose, ",".join(sorted(requested)), self._generation,
            )
            return deepcopy(lease)

    async def update_evidence(
        self, lease_id: str, evidence: dict[str, Any],
    ) -> bool:
        async with self._lock:
            await self._load_locked()
            lease = self._leases.get(str(lease_id))
            if lease is None:
                return False
            lease["evidence"] = deepcopy(evidence)
            lease["evidence_updated_at"] = _utc_now_iso()
            await self._persist_locked()
            return True

    async def find_lease(
        self, *, owner: str, purpose: str | None = None,
    ) -> dict[str, Any] | None:
        async with self._lock:
            await self._load_locked()
            matches = [
                lease for lease in self._leases.values()
                if lease.get("owner") == owner
                and (purpose is None or lease.get("purpose") == purpose)
            ]
            if not matches:
                return None
            lease = max(matches, key=lambda item: int(item.get("generation") or 0))
            return deepcopy(lease)

    async def is_valid(
        self, lease_id: str, dimensions: Iterable[str] | None = None,
    ) -> bool:
        async with self._lock:
            await self._load_locked()
            lease = self._leases.get(str(lease_id))
            if lease is None:
                return False
            if dimensions is None:
                return True
            requested = _dimensions(dimensions)
            return requested <= frozenset(lease.get("dimensions") or ())

    async def is_interrupted(
        self,
        lease_id: str,
        dimensions: Iterable[str],
    ) -> bool:
        """Whether a newer temporary interruption overlays this lease."""
        requested = _dimensions(dimensions)
        async with self._lock:
            await self._load_locked()
            current = self._leases.get(str(lease_id))
            if current is None:
                return False
            for other_id, lease in self._leases.items():
                if other_id == str(lease_id):
                    continue
                if lease.get("lease_type") != LEASE_TYPE_INTERRUPTION:
                    continue
                if requested.intersection(lease.get("dimensions") or ()):
                    return True
            return False

    async def invalidate_opportunistic(
        self, dimensions: Iterable[str],
    ) -> dict[str, int]:
        """Invalidate low-priority writers without disturbing durable leases."""
        requested = _dimensions(dimensions)
        async with self._lock:
            await self._load_locked()
            self._touch_opportunistic_locked(requested)
            return {
                dimension: self._opportunistic_epochs[dimension]
                for dimension in sorted(requested)
            }

    async def capture_opportunistic(
        self, dimensions: Iterable[str], *, claim: bool = False,
    ) -> dict[str, int] | None:
        """Capture only free dimensions; claim also fences older epoch tokens.

        Claims are process-local bounded transaction authority, not durable
        playback leases. Every phase must use run_if_opportunistic and fresh
        device/policy proof; no restart reconstruction or manual privilege.
        """
        requested = _dimensions(dimensions)
        async with self._lock:
            await self._load_locked()
            for lease in self._leases.values():
                if requested.intersection(lease.get("dimensions") or ()):
                    return None
            if claim:
                # A bounded request supersedes older lease-free continuations.
                # No durable lease: a restart can never replay this authority.
                self._touch_opportunistic_locked(requested)
            return {
                dimension: self._opportunistic_epochs[dimension]
                for dimension in sorted(requested)
            }

    def opportunistic_is_current(self, token: dict[str, int]) -> bool:
        """Synchronous fence for an already admitted operation's final write."""
        return all(
            self._opportunistic_epochs[dimension] == epoch
            for dimension, epoch in token.items()
        )

    async def capture_listening_append(
        self, start_epoch: dict[str, int], *, manual_revision: int,
    ) -> ListeningAppendToken | None:
        """Exchange a still-current explicit start for append-only authority.

        Call only after exact advancing playback was verified. Never renew
        an expired token, claim an existing queue, or reconstruct on restart.
        """
        async with self._lock:
            await self._load_locked()
            return self.capture_admitted_listening_append(start_epoch, manual_revision=manual_revision)

    def capture_admitted_listening_append(
        self, start_epoch: dict[str, int], *, manual_revision: int,
    ) -> ListeningAppendToken | None:
        # Only an already admitted transaction may exchange verified playback
        # for append-only authority while holding the shared writer lock.
        if (
            not self._lock.locked()
            or frozenset(start_epoch) != MANUAL_TRANSPORT_DIMENSIONS
            or not self.opportunistic_is_current(start_epoch)
            or manual_revision != self._manual_intent_revision
            or self._lifecycle_away
            or any(MANUAL_TRANSPORT_DIMENSIONS.intersection(lease.get("dimensions") or ())
                   for lease in self._leases.values())
        ):
            return None
        return ListeningAppendToken(
            self._listening_append_generation, manual_revision, self._listening_authority_id,
        )

    def listening_append_is_current(self, token: ListeningAppendToken) -> bool:
        return (
            isinstance(token, ListeningAppendToken)
            and token.authority_id == self._listening_authority_id
            and token.generation == self._listening_append_generation
            and token.manual_revision == self._manual_intent_revision
            and not self._lifecycle_away
        )

    async def run_listening_append(
        self, token: ListeningAppendToken, operation: Callable[[], Awaitable[Any]],
    ) -> tuple[bool, Any]:
        """Serialize append-only work with existing manual/lifecycle writers.

        No clearance, transport or restore authority is granted. The internal
        listening executor must verify the exact live queue and PLAYING source
        immediately before every append and stop on any uncertainty.
        """
        async with self._lock:
            await self._load_locked()
            if (
                not self.listening_append_is_current(token)
                or any(MANUAL_TRANSPORT_DIMENSIONS.intersection(lease.get("dimensions") or ())
                       for lease in self._leases.values())
            ):
                return False, None
            return True, await operation()

    async def run_if_opportunistic(
        self,
        token: dict[str, int],
        operation: Callable[[], Awaitable[Any]],
    ) -> tuple[bool, Any]:
        """Run a low-priority write only if its dimensions remain free/current.

        The check and write share the same authority lock as manual actions and
        durable lease acquisition. A stronger owner or a newer invalidation can
        therefore finish the current step but prevents every later stale step.
        """
        requested = _dimensions(token.keys())
        expected = {dimension: int(token[dimension]) for dimension in requested}
        async with self._lock:
            await self._load_locked()
            if self._lifecycle_away and TRANSPORT in requested:
                return False, None
            for lease in self._leases.values():
                if requested.intersection(lease.get("dimensions") or ()):
                    return False, None
            if any(
                self._opportunistic_epochs[dimension] != expected[dimension]
                for dimension in requested
            ):
                return False, None
            return True, await operation()

    async def run_if_valid(
        self,
        lease_id: str,
        dimensions: Iterable[str],
        operation: Callable[[], Awaitable[Any]],
    ) -> tuple[bool, Any]:
        """Serialize one autonomous write against manual invalidation.

        A temporary interruption lease overlays ordinary owners without
        destroying their provenance. While the overlay is active, writes from
        an overlapped ordinary lease are refused; the interruption owner itself
        remains eligible for the dimensions it still holds.
        """
        requested = _dimensions(dimensions)
        async with self._lock:
            await self._load_locked()
            if self._lifecycle_away and TRANSPORT in requested:
                return False, None
            lease = self._leases.get(str(lease_id))
            if lease is None:
                return False, None
            if not requested <= frozenset(lease.get("dimensions") or ()):
                return False, None
            if lease.get("lease_type") != LEASE_TYPE_INTERRUPTION:
                for other_id, other in self._leases.items():
                    if other_id == str(lease_id):
                        continue
                    if other.get("lease_type") != LEASE_TYPE_INTERRUPTION:
                        continue
                    if requested.intersection(other.get("dimensions") or ()):
                        return False, None
            return True, await operation()

    async def release(
        self,
        lease_id: str,
        *,
        dimensions: Iterable[str] | None = None,
        reason: str = "released",
    ) -> bool:
        async with self._lock:
            await self._load_locked()
            lease = self._leases.get(str(lease_id))
            if lease is None:
                return False
            held = frozenset(lease.get("dimensions") or ())
            selected = held if dimensions is None else _dimensions(dimensions)
            selected &= held
            if not selected:
                return False
            remaining = held - selected
            self._generation += 1
            self._touch_opportunistic_locked(selected)
            if remaining:
                lease["dimensions"] = sorted(remaining)
                lease["generation"] = self._generation
            else:
                del self._leases[str(lease_id)]
            await self._persist_locked()
            logger.info(
                "audio ownership released lease=%s dims=%s reason=%s gen=%s",
                lease_id, ",".join(sorted(selected)), reason, self._generation,
            )
            return True

    async def abandon_interruption(
        self,
        lease_id: str,
        *,
        reason: str = "interruption_abandoned",
    ) -> list[dict[str, Any]]:
        """Retire an interruption and the established owners it overlaid.

        Use this only when the interruption cannot prove a safe restore
        (restart/shutdown/fatal restore failure). No device mutation occurs.
        """
        async with self._lock:
            await self._load_locked()
            interruption = self._leases.get(str(lease_id))
            if (
                interruption is None
                or interruption.get("lease_type") != LEASE_TYPE_INTERRUPTION
            ):
                return []

            retired: list[dict[str, Any]] = []
            for overlaid_id in interruption.get("overlaid_lease_ids") or ():
                overlaid_id = str(overlaid_id)
                lease = self._leases.get(overlaid_id)
                if (
                    lease is None
                    or lease.get("lease_type") == LEASE_TYPE_INTERRUPTION
                ):
                    continue
                retired.append({
                    "lease_id": overlaid_id,
                    "owner": lease.get("owner"),
                    "purpose": lease.get("purpose"),
                    "dimensions": list(lease.get("dimensions") or ()),
                })
                del self._leases[overlaid_id]

            touched_dimensions = set(interruption.get("dimensions") or ())
            for item in retired:
                touched_dimensions.update(item.get("dimensions") or ())
            del self._leases[str(lease_id)]
            self._generation += 1
            self._touch_opportunistic_locked(touched_dimensions)
            await self._persist_locked()
            logger.info(
                "audio interruption abandoned lease=%s overlaid=%s reason=%s gen=%s",
                lease_id,
                ",".join(item["lease_id"] for item in retired) or "none",
                reason,
                self._generation,
            )
            return deepcopy(retired)

    async def _invalidate_manual_locked(
        self,
        selected: frozenset[str],
        *,
        source: str,
        reason: str,
        preserve_listening_append: bool = False,
    ) -> dict[str, Any]:
        invalidated: list[dict[str, Any]] = []
        for lease_id, lease in list(self._leases.items()):
            held = frozenset(lease.get("dimensions") or ())
            overlap = held & selected
            if not overlap:
                continue
            invalidated.append({
                "lease_id": lease_id,
                "owner": lease.get("owner"),
                "purpose": lease.get("purpose"),
                "dimensions": sorted(overlap),
            })
            remaining = held - overlap
            if remaining:
                lease["dimensions"] = sorted(remaining)
            else:
                del self._leases[lease_id]

        self._generation += 1
        # Retire existing cleanup/transport authority on every poll boundary.
        # Only the distinct append-only fence can survive that exact event,
        # and only when no conflicting durable lease actually existed.
        self._touch_opportunistic_locked(
            selected, preserve_listening_append=preserve_listening_append and not invalidated,
        )
        self._last_invalidation = {
            "generation": self._generation,
            "source": str(source or "manual")[:80],
            "reason": str(reason or "manual_action")[:120],
            "dimensions": sorted(selected),
            "invalidated": deepcopy(invalidated),
            "created_at": _utc_now_iso(),
        }
        await self._persist_locked()
        if invalidated:
            logger.info(
                "audio invalidation source=%s reason=%s dims=%s leases=%s gen=%s",
                source, reason, ",".join(sorted(selected)),
                ",".join(item["lease_id"] for item in invalidated),
                self._generation,
            )
        return deepcopy(self._last_invalidation)

    async def invalidate_manual(
        self,
        dimensions: Iterable[str],
        *,
        source: str,
        reason: str,
    ) -> dict[str, Any]:
        selected = _dimensions(dimensions)
        # Evidence surrender is not proof of an explicit user command.
        async with self._lock:
            await self._load_locked()
            return await self._invalidate_manual_locked(
                selected, source=source, reason=reason,
                preserve_listening_append=(
                    selected == MANUAL_TRANSPORT_DIMENSIONS
                    and source == "sonos_poll" and reason == "off_dashboard_track_boundary"
                ),
            )

    async def run_manual(
        self,
        dimensions: Iterable[str],
        *,
        source: str,
        reason: str,
        operation: Callable[[], Awaitable[Any]],
        intent_revision: int | None = None,
        superseded_result: Any = False,
        admission_guard: Callable[[], bool] | None = None,
        expected_epoch: dict[str, int] | None = None,
        protect_interruptions: bool = False,
    ) -> Any:
        """Serialize manual writes; explicit Q/T ingress may be superseded.

        Callers supplying a revision also supply their normal failure shape
        when it differs from False. V/I writes retain independent semantics.
        """
        selected = _dimensions(dimensions)
        if intent_revision is None:
            self.record_manual_intent(selected)
        async with self._lock:
            await self._load_locked()

            def superseded() -> bool:
                return (
                    intent_revision is not None
                    and bool(selected & {QUEUE_SOURCE, TRANSPORT})
                    and intent_revision != self._manual_intent_revision
                )

            if (superseded() or (admission_guard is not None and not admission_guard())
                    # Only check this before our own invalidation advances the epoch.
                    or (expected_epoch is not None and not self.opportunistic_is_current(expected_epoch))
                    or (protect_interruptions and self._lifecycle_away)
                    or (protect_interruptions and any(
                        lease.get("lease_type") == LEASE_TYPE_INTERRUPTION
                        and selected.intersection(lease.get("dimensions") or ())
                        for lease in self._leases.values()
                    ))):
                return superseded_result
            await self._invalidate_manual_locked(
                selected, source=source, reason=reason,
            )
            # Intent ingress does not need this lock; persistence may have
            # yielded to a newer command while we still held it.
            if superseded() or (admission_guard is not None and not admission_guard()):
                return superseded_result
            if expected_epoch is not None:
                # Only our invalidation may advance these dimensions. An
                # announcement can enter while persistence yields under the lock.
                own_epoch = {key: value + int(key in selected) for key, value in expected_epoch.items()}
                if not self.opportunistic_is_current(own_epoch):
                    return superseded_result
            return await operation()

    async def snapshot(self) -> dict[str, Any]:
        async with self._lock:
            await self._load_locked()
            return {
                "version": AUDIO_OWNERSHIP_VERSION,
                "generation": self._generation,
                "leases": sorted(
                    (deepcopy(lease) for lease in self._leases.values()),
                    key=lambda item: int(item.get("generation") or 0),
                ),
                "last_invalidation": deepcopy(self._last_invalidation),
            }
