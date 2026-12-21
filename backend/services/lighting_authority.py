"""Process-local final-write leases for Hue lighting only.

Leases are freshness evidence, never permission by themselves. Normal leases
observe both newer semantic intent and acknowledged physical writes. Intent-only
leases are setup checkpoints: they ignore acknowledgement churn from the setup
itself, but any newer semantic/lifecycle/owner intent still revokes them.
"""
from __future__ import annotations

from contextlib import nullcontext
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass
from typing import Iterable
from time import monotonic as _native_monotonic, monotonic_ns


@dataclass(frozen=True)
class LightingAcceptanceReceipt:
    """One committed outbound command; not a transport acknowledgement."""
    command: object
    lease: LightingLease


class DeskAcceptanceGuard:
    """Raw, callback-free V1 commit, separate from loop policy evaluation.

    Source publications revoke the snapshot. Only a gradient frame copy may
    pin one strictly newer Desk confirmation. Deadlines never renew.
    """

    def __init__(self, engine, presence, monotonic_deadline, *,
                 conflict_not_after=None, source_readings=None):
        self.lux = None
        self.comfort_lease = None
        self.engine = engine.__dict__
        self.presence = presence.__dict__
        self.gate = self.presence.get("_physical_source_gate")
        self.source_context = getattr(presence, "physical_source_acceptance_gate", None)
        self.deadline = monotonic_deadline
        self.conflict_not_after = conflict_not_after
        self.snapshot = None
        if self.gate is not None:
            with self.gate:
                # Bind the precomputed time bound to the exact sources used
                # outside the gate. A publication during capture fails closed.
                readings = self.presence.get("_readings", {})
                if source_readings is None or all(
                    readings.get(key) is value for key, value in source_readings
                ):
                    self.snapshot = self._snapshot()

    def _snapshot(self):
        return (
            tuple(sorted((key, id(value)) for key, value in
                         self.presence.get("_readings", {}).items())),
            tuple(sorted(self.presence.get("_physical_source_generations", {}).items())),
            self.engine.get("_desk_owner_generation", 0),
            self.engine.get("_mode_transition_revision", 0),
            tuple((key, id(self.engine.get(key))) for key in (
                "_desk_activity_owner", "_current_mode", "_manual_override",
                "_override_mode", "_mode_source_key", "_enabled", "_away_hold",
                "_host_return_hold", "_external_off_detected")),
        )

    def pin_frame_refresh(self, origin, desktop):
        """Re-pin a bounded gradient frame copy to one reviewed Desktop successor.

        Always compare with the immutable original, including all other sources
        and owner generations. A second observation could hide an interruption.
        """
        if (self is origin or origin is None or origin.snapshot is None
                or self.gate is None or self.gate is not origin.gate
                or self.presence is not origin.presence or self.engine is not origin.engine):
            return False
        readings, generations, *owner = origin.snapshot
        expected = (
            tuple((k, id(desktop) if k == "desktop" else v) for k, v in readings),
            tuple((k, v + 1 if k == "desktop" else v) for k, v in generations),
            *owner,
        )
        with self.gate:
            if (self.presence["_readings"].get("desktop") is not desktop
                    or self._snapshot() != expected):
                return False
            # The copy keeps its stricter original deadlines. Dispatch and ACK
            # still require this exact snapshot under the normal source gate.
            self.snapshot = expected
            return True

    def with_lux(self, channel, snapshot):
        """Derive an L2-only receipt without changing the whole-mode guard."""
        derived = copy(self)
        derived.lux = (channel, snapshot)
        boundary = self.engine.get("_transition_boundary")
        if boundary is not None:
            authority = boundary.authority
            derived.comfort_lease = (authority, authority.issue(
                "desk_comfort", ["2"], intent_only=True,
            ))
        return derived

    def current(self):
        if self.gate is None or self.snapshot is None:
            return False
        with self.gate:
            with self.lux[0]._lock if self.lux else nullcontext():
                return self._current_locked()

    def _current_locked(self):
        accepted_at = _native_monotonic()
        return (
            accepted_at <= self.deadline
            and (self.conflict_not_after is None or accepted_at < self.conflict_not_after)
            and self.snapshot == self._snapshot()
            and (self.comfort_lease is None or self.comfort_lease[0]._valid_raw(self.comfort_lease[1]))
            and (self.lux is None or (self.comfort_lease is not None
                                    and self.engine.get("_bedroom_lux") is self.lux[0]
                                    and self.lux[0]._matches_locked(self.lux[1])))
        )

    def commit(self, authority, lease, light_id, state, protect):
        # All policy/getters ran on-loop before this short synchronous scope.
        # Native monotonic sampling also accounts for time spent waiting on it.
        if self.gate is None or self.snapshot is None:
            return None
        with self.gate:
            # Fixed order: PresenceFusion source gate, then LuxChannel lock.
            # Both release before the worker enters bridge IO.
            with self.lux[0]._lock if self.lux else nullcontext():
                if (
                    not self._current_locked()
                    or not authority._valid_raw(lease)
                    or (protect and (light_id in state.manual_light_overrides
                                     or light_id in state.transit_light_overrides))
                ):
                    return None
                return LightingAcceptanceReceipt(object(), lease)



@dataclass(frozen=True)
class LightingLease:
    instance: object
    producer: str
    global_generation: int
    light_generations: tuple[tuple[str, int], ...]
    whole_generation: int | None = None
    intent_only: bool = False
    gaming_generation: int | None = None


@dataclass(frozen=True)
class ManualQueueCheckpoint:
    """Single-fixture setup evidence, never a Hue write lease."""
    instance: object
    global_generation: int
    light_id: str
    light_generation: int
    power: bool | None = None
    off_generation: int = 0
    admitted_ns: int = 0
    expiry_generation: int | None = 0
    direct_generation: int | None = None


class LightingAuthority:
    """Monotonic process-local global + per-light Hue authority generations."""

    def __init__(self, boundary) -> None:
        self._source_gate = None
        self._boundary = boundary
        self._instance = object()
        self._global = 0
        self._whole = 0
        self._lights: dict[str, int] = {}
        self._intent_global = 0
        self._intent_whole = 0
        self._intent_lights: dict[str, int] = {}
        self._closed = False
        # Separate setup epoch: an owner's queued adjustment may survive
        # routine continuation of the same ordinary sync owner, not a new
        # semantic owner. Existing raw and intent-only leases are unchanged.
        self._manual_queue_global = 0
        self._manual_queue_lights: dict[str, int] = {}
        self._direct_power: dict[str, int] = {}
        self._override_expiries: dict[str, int] = {}
        self._manual_off_generations: dict[str, int] = {}
        self._manual_dark_cutoff_ns = 0
        # Same-Activity Gaming plans supersede only their own command leases.
        # Do not revoke manual, transit, ScreenSync or other producers here.
        self._gaming_generation = 0
        self._gaming_scope = ContextVar('homehub_gaming_apply_scope', default=None)

    def bind_source_gate(self, gate) -> None:
        """Bind this authority only; called before engine publication begins.

        The gate is the instance-owned PresenceFusion reentrant context manager.
        No async boundary acquisition or external callbacks belong in its scope.
        Rebinding to another source would split acceptance authority and is refused.
        """
        if not callable(gate):
            return
        if self._source_gate is not None and self._source_gate != gate:
            raise RuntimeError("Lighting authority already bound to another source gate")
        self._source_gate = gate

    def publication_gate(self):
        return self._source_gate() if self._source_gate is not None else nullcontext()

    def begin_gaming_apply(self):
        """Capture one Gaming intent; nested calls cannot renew an old scope."""
        generation = self._gaming_scope.get()
        if generation is None:
            with self.publication_gate():
                self._gaming_generation += 1
                generation = self._gaming_generation
        return self._gaming_scope.set(generation)

    def end_gaming_apply(self, token) -> None:
        self._gaming_scope.reset(token)

    def gaming_scope_current(self) -> bool:
        generation = self._gaming_scope.get()
        with self.publication_gate():
            return generation is None or generation == self._gaming_generation

    def invalidate(
        self,
        light_ids: Iterable[str] | None = None,
        *,
        intent: bool = True,
        acknowledged_owner_manual: bool = False,
    ) -> None:
        """Publish newer intent or an acknowledged physical mutation.

        Every invalidation advances the ordinary generations. Only semantic
        intent advances the intent-only generations. Targeted invalidations
        keep disjoint per-light leases valid while always revoking whole-scene
        leases through the whole-apartment generation.
        """
        normalized = None if light_ids is None else set(map(str, light_ids))
        intent = bool(intent)
        with self.publication_gate():
            self._invalidate_normalized(
                normalized, intent=intent, acknowledged_owner_manual=acknowledged_owner_manual,
            )

    def _record_override_expiry(self, light_id: str) -> None:
        """Revoke leases on a due hold without superseding a waiting user.

        Only a timer expiry qualifies. Renewal, release and replacement are
        separate intent publications, even when they restore the same state.
        An unpromoted manual request still needs every final owner check.
        """
        light_id = str(light_id)
        with self.publication_gate():
            self._invalidate_normalized({light_id}, intent=True, revoke_manual_queue=False)
            self._override_expiries[light_id] = self._override_expiries.get(light_id, 0) + 1

    def record_screen_sync_continuation(self, light_id: str) -> None:
        """Publish an already-qualified same-source ordinary frame/hold refresh.

        Raw and intent-only consumers still observe the full invalidation.
        Only pending explicit manual setup evidence ignores this publication.
        ScreenSync must distinguish freshness, acquisition, release and kind.
        """
        with self.publication_gate():
            self._invalidate_normalized({str(light_id)}, intent=True,
                                        revoke_manual_queue=False)

    def record_navigation_receipt(self, light_id: str) -> None:
        """An automatic path ACK revokes ordinary queues but yields to direct power."""
        with self.publication_gate():
            self._invalidate_normalized({light_id}, intent=True, navigation_receipt=True)

    def capture_manual_queue(
        self, light_id: str, *, power: bool | None = None, allow_expiry: bool = False,
        direct_power: bool = False, direct_edit: bool = False,
    ) -> ManualQueueCheckpoint:
        """Capture queue evidence and publish an explicit soft-latch Off, if supplied."""
        light_id = str(light_id)
        with self.publication_gate():
            direct_generation = None
            # Order explicit buttons at admission, before any inventory read.
            # An older path or owner ACK cannot cancel the later button.
            if direct_power or direct_edit:
                self._direct_power[light_id] = self._direct_power.get(light_id, 0) + 1
            if direct_power:
                direct_generation = self._direct_power[light_id]
            off_generation = self._manual_off_generations.get(light_id, 0)
            if power is False:
                off_generation += 1
                self._manual_off_generations[light_id] = off_generation
            return ManualQueueCheckpoint(
                self._instance, self._manual_queue_global, light_id,
                self._manual_queue_lights.get(light_id, 0), power, off_generation,
                monotonic_ns() if power is True else 0,
                None if allow_expiry else self._override_expiries.get(light_id, 0), direct_generation,
            )

    def _record_manual_dark_edge(self, read_completed_ns: int) -> None:
        """Fence pending On at a qualified native read, under the publication gate."""
        self._manual_dark_cutoff_ns = max(self._manual_dark_cutoff_ns, read_completed_ns)

    def _manual_power_current(self, checkpoint: ManualQueueCheckpoint) -> bool:
        """Check ordered On/Off under the publication gate."""
        return (
            checkpoint.off_generation == self._manual_off_generations.get(checkpoint.light_id, 0)
            and (checkpoint.power is False or checkpoint.admitted_ns > self._manual_dark_cutoff_ns)
        )

    def promote_manual_queue(self, checkpoint: ManualQueueCheckpoint) -> LightingLease | None:
        """After entering the serial boundary, exchange current setup for a raw lease.

        No permission or lease renewal follows a competing semantic publication.
        The resulting lease is ordinary, immutable and subject to every existing
        worker and policy guard. This is not itself a write authorization.
        """
        if not self._boundary.held_by_current_task:
            raise RuntimeError("Manual queue promotion requires the final boundary")
        with self.publication_gate():
            if (
                self._closed or not isinstance(checkpoint, ManualQueueCheckpoint)
                or checkpoint.instance is not self._instance
                or checkpoint.global_generation != self._manual_queue_global
            ):
                return None
            # Only a verified power press or eligible individual adjustment
            # can span a pure expiry. A newer power press wins on its target.
            if (
                checkpoint.expiry_generation is not None
                and checkpoint.expiry_generation != self._override_expiries.get(checkpoint.light_id, 0)
            ):
                return None
            if checkpoint.power is not None:
                if not self._manual_power_current(checkpoint):
                    return None
            elif checkpoint.direct_generation is not None:
                if checkpoint.direct_generation != self._direct_power.get(checkpoint.light_id, 0):
                    return None
            elif checkpoint.light_generation != self._manual_queue_lights.get(checkpoint.light_id, 0):
                return None
            return LightingLease(
                self._instance, "websocket_manual", self._global,
                ((checkpoint.light_id, self._lights.get(checkpoint.light_id, 0)),),
            )

    def _invalidate_normalized(
        self, normalized, *, intent, revoke_manual_queue=True, acknowledged_owner_manual=False,
        navigation_receipt=False,
    ):
        """Primitive generation mutation; caller holds publication gate."""
        if normalized is None:
            self._global += 1
            if intent:
                self._intent_global += 1
        else:
            if not normalized:
                return
            for light_id in normalized:
                self._lights[light_id] = self._lights.get(light_id, 0) + 1
                if intent:
                    self._intent_lights[light_id] = (
                        self._intent_lights.get(light_id, 0) + 1
                    )
        self._whole += 1
        if intent:
            self._intent_whole += 1
            if revoke_manual_queue:
                if normalized is None:
                    self._manual_queue_global += 1
                else:
                    for light_id in normalized:
                        self._manual_queue_lights[light_id] = (
                            self._manual_queue_lights.get(light_id, 0) + 1
                        )
                        if not navigation_receipt and not acknowledged_owner_manual:
                            self._direct_power[light_id] = self._direct_power.get(light_id, 0) + 1
                        # Keep newer ordered power intent current across the
                        # accepted owner's own ACK bookkeeping.
                        if not acknowledged_owner_manual:
                            self._manual_off_generations[light_id] = (
                                self._manual_off_generations.get(light_id, 0) + 1
                            )

    def issue(
        self,
        producer: str,
        light_ids: Iterable[str] | None,
        *,
        intent_only: bool = False,
        gaming_apply: bool = False,
    ) -> LightingLease:
        """Capture current authority. None means whole-apartment scope."""
        ids = None if light_ids is None else sorted(set(map(str, light_ids)))
        producer = str(producer)
        intent_only = bool(intent_only)
        with self.publication_gate():
            if intent_only:
                global_generation = self._intent_global
                light_source = self._intent_lights
                whole_generation = self._intent_whole if ids is None else None
            else:
                global_generation = self._global
                light_source = self._lights
                whole_generation = self._whole if ids is None else None
            return LightingLease(
                instance=self._instance,
                producer=producer,
                global_generation=global_generation,
                light_generations=tuple(
                    (light_id, light_source.get(light_id, 0))
                    for light_id in (ids or ())
                ),
                whole_generation=whole_generation,
                intent_only=intent_only,
                gaming_generation=self._gaming_scope.get() if gaming_apply else None,
            )

    def valid(self, lease: LightingLease | None) -> bool:
        """Validate only while the caller owns the final transition boundary."""
        if not (
            self._boundary.held_by_current_task
            or self._boundary.delegated_worker_validator_active
        ):
            raise RuntimeError(
                "Lighting lease validation requires the final boundary"
            )
        with self.publication_gate():
            return self._valid_raw(lease)

    def _valid_raw(self, lease):
        """Primitive lease check; caller holds publication/source gate."""
        if self._closed or not isinstance(lease, LightingLease) or lease.instance is not self._instance:
            return False
        if lease.intent_only:
            global_generation = self._intent_global
            light_source = self._intent_lights
            whole_generation = self._intent_whole
        else:
            global_generation = self._global
            light_source = self._lights
            whole_generation = self._whole
        return bool(
            lease.global_generation == global_generation
            and (lease.gaming_generation is None
                 or lease.gaming_generation == self._gaming_generation)
            and (
                lease.whole_generation is None
                or lease.whole_generation == whole_generation
            )
            and all(
                light_source.get(light_id, 0) == generation
                for light_id, generation in lease.light_generations
            )
        )

    def close(self) -> None:
        with self.publication_gate():
            self._closed = True
            self._invalidate_normalized(None, intent=True)


def engine_publication_gate(instance):
    """Resolve/bind outside the gate, including constructor-bypassing fixtures."""
    state = instance.__dict__
    presence = state.get("_presence_fusion")
    gate = getattr(presence, "physical_source_acceptance_gate", None)
    if not callable(gate):
        return nullcontext()
    boundary = state.get("_transition_boundary")
    if boundary is not None:
        boundary.authority.bind_source_gate(gate)
    return gate()


class LightingSemanticField:
    """Descriptor that publishes engine semantic/lifecycle changes immediately."""

    def __init__(
        self, *, mode_transition: bool = False, underlying_mode: bool = False,
        reset_on_change: str | None = None,
    ) -> None:
        # Mode fan-out needs its own epoch: scene/effect bookkeeping performed
        # by an apply legitimately invalidates Hue leases, but is not a new
        # Activity owner. Do not use those write generations as callback tokens.
        self._mode_transition = mode_transition
        self._underlying_mode = underlying_mode
        self._reset_on_change = reset_on_change

    def __set_name__(self, owner, name) -> None:
        self._name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        return instance.__dict__.get(self._name)

    def __set__(self, instance, value) -> None:
        # Equality can invoke user-defined code. Compare outside the gate, then
        # verify snapshot identity under it before publishing; retry on a race.
        state = instance.__dict__
        while True:
            previous = state.get(self._name)
            changed = bool(previous != value)
            manual_override = state.get("_manual_override")
            overridden = bool(manual_override) if self._underlying_mode else False
            gate = engine_publication_gate(instance)
            with gate:
                if (
                    state.get(self._name) is not previous
                    or (self._underlying_mode and state.get("_manual_override") is not manual_override)
                ):
                    continue
                state[self._name] = value
                if changed and self._reset_on_change is not None:
                    state[self._reset_on_change] = None
                if (
                    changed and self._mode_transition
                    and not overridden
                ):
                    state["_mode_transition_revision"] = (
                        state.get("_mode_transition_revision", 0) + 1
                    )
                boundary = state.get("_transition_boundary")
                if boundary is not None and changed:
                    boundary.authority.invalidate()
                return

    @staticmethod
    def advance_owner_revision(instance) -> None:
        """Publish same-mode/explicit owner ABA and revoke leases together."""
        gate = engine_publication_gate(instance)
        with gate:
            state = instance.__dict__
            state["_mode_transition_revision"] = state.get("_mode_transition_revision", 0) + 1
            boundary = state.get("_transition_boundary")
            if boundary is not None:
                boundary.authority.invalidate()
