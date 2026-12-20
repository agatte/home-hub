"""
Philips Hue bridge service — verified local HTTPS with phue2-compatible replies.
"""
import asyncio
from concurrent.futures import Future
from dataclasses import dataclass
from threading import Event, Lock
from hashlib import sha256
import logging
import time
from typing import Any, Optional

from backend.services.circuit_breaker import CircuitBreaker, CircuitBreakerOpen, CircuitBreakerSkipped
from backend.services.lighting_transition_boundary import (
    lighting_write_validator, settle_lighting_io,
)

logger = logging.getLogger("home_hub.hue")

_WRITE_REVOKED = object()

# Extra buffer (seconds) added to a transition's own duration before the
# polling loop is allowed to broadcast again. Absorbs bridge processing lag.
INFLIGHT_BUFFER_SECONDS = 0.5

# Fallback assumed transition when the caller doesn't supply one. Matches
# phue2's default (4 deciseconds = 0.4s).
DEFAULT_TRANSITION_SECONDS = 0.4


@dataclass(frozen=True)
class HuePowerObservation:
    bridge: object
    generation: int | None
    read_completed_ns: int
    off_ack_generations: tuple[tuple[str, int], ...]


@dataclass
class _TrackedOffWrite:
    bridge: object
    generation: int
    acknowledged: bool = False


def _single_light_acknowledged(result: Any, light_id: int, command: dict) -> bool:
    """Validate phue2's single-light nested v1 reply, not physical completion.

    Reject partial/error/contradictory replies without retry: some properties may
    already have applied. Require exact values until real firmware-supported
    normalization rules are verified; physical completion remains unproven.
    """
    if not isinstance(result, list) or len(result) != 1:
        return False
    replies = result[0]
    if not isinstance(replies, list) or not replies:
        return False
    expected = {f"/lights/{light_id}/state/{key}": key for key in command}
    seen = set()
    ranges = {"bri": (0, 254), "hue": (0, 65535), "sat": (0, 254),
              "ct": (153, 500), "transitiontime": (0, 65535)}
    for reply in replies:
        if not isinstance(reply, dict) or set(reply) != {"success"}:
            return False
        success = reply["success"]
        if not isinstance(success, dict) or len(success) != 1:
            return False
        address, value = next(iter(success.items()))
        if address not in expected or address in seen:
            return False
        key = expected[address]
        if key == "on":
            if type(value) is not bool or value is not command[key]:
                return False
        else:
            low, high = ranges[key]
            if (type(value) is not int or not low <= value <= high
                    or value != command[key]):
                return False
        seen.add(address)
    return seen == set(expected)


def fixture_tag(light: dict) -> str | None:
    """Stable, private match for a Zigbee endpoint in the power-only view."""
    value = light.get("uniqueid")
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        return None
    return sha256(value.encode()).hexdigest()


class HueService:
    """
    Controls Philips Hue lights via the bridge's local API.

    Uses the local HTTPS v1 adapter. Polls light state periodically
    and pushes changes to WebSocket clients.
    """

    def __init__(self, bridge_ip: str, username: str, *, bridge_id: str = "") -> None:
        self._bridge_ip = bridge_ip
        self._username = username
        self._expected_id = bridge_id
        self._verified_id = None
        self._bridge = None
        self._connected = False
        self._ack_observer = None  # Explicit injection only; never enabled at startup.
        self._power_lock = Lock()
        self._power_generation = 0
        self._power_writes = 0
        self._tracked_off_writes: dict[int, _TrackedOffWrite] = {}
        self.known_light_ids: set[str] = set()
        self._legacy_ids: frozenset[str] | None = None
        self._power_fixture: tuple[str, str, str] | None = None
        self._last_states: dict[str, dict] = {}
        # light_id -> monotonic deadline. While now() < deadline, the polling
        # loop skips that light so mid-transition bridge reads don't bounce
        # the UI back to stale values.
        self._inflight_until: dict[str, float] = {}
        # Manual ACKs request one early, post-transition read via the existing
        # poller; never start a competing poll task or publish predicted state.
        self._manual_readbacks: dict[str, float] = {}
        self._manual_readback_wake = asyncio.Event()
        # Successful-write physical completion deadlines, without the UI
        # polling buffer. Effect release waits on these exact commanded
        # transition durations; API acknowledgement alone is not completion.
        self._transition_settle_until: dict[str, float] = {}
        self._transition_boundary = None
        self._heartbeat = None  # HeartbeatRegistry, set via set_heartbeat_registry
        # When the v2 EventStream is delivering push updates, the polling
        # loop slows to 5s (still covers color/ct + bridge reachability).
        # When the stream disconnects, this flips back to False and the
        # loop returns to 0.5s cadence within the current cycle.
        self._v2_stream_active = False
        # Bridge calls go through this breaker so a slow / unresponsive
        # bridge can't wedge the polling loop or REST handlers indefinitely.
        # 3 consecutive failures opens it; 30s cooldown before half-open
        # probe; 5s per-call timeout (Hue typically responds <100ms locally).
        self._breaker = CircuitBreaker(
            name="hue", failure_threshold=3, cooldown_seconds=30.0, call_timeout=5.0
        )

    def limit_inventory(self, light_ids) -> None:
        """Restrict all legacy reads, broadcasts, groups and writes to assigned roles."""
        self._legacy_ids = frozenset(light_ids)
        self.known_light_ids.intersection_update(self._legacy_ids)

    def set_power_fixture(self, fixture: tuple[str, str, str] | None) -> None:
        """Adoption alters the evidence set. An old read cannot cross this change."""
        with self._power_lock:
            for link in (self._power_fixture, fixture):
                if link:
                    self._tracked_off_writes.pop(int(link[0]), None)
            self._power_fixture = fixture
            self._power_generation += 1

    async def discovery_inventory(self) -> dict:
        """Private, unfiltered V1 metadata for the authenticated discovery join only."""
        bridge = self._bridge
        if bridge is None or not self.connected or not self.secure:
            raise RuntimeError("Hue discovery unavailable")
        result = await self._safe_call(bridge.get_api)
        if self._bridge is not bridge or not self.connected:
            raise RuntimeError("Hue connection changed")
        return result["lights"]

    def set_ack_observer(self, observer) -> None:
        """Inject a bounded synchronous observer, or None to detach.

        No production wiring is authorized by this seam. Observers must not
        mutate inputs, perform IO, or change write authority.
        """
        self._ack_observer = observer

    def set_heartbeat_registry(self, registry) -> None:
        """Inject the heartbeat registry (called from lifespan)."""
        self._heartbeat = registry

    def set_transition_boundary(self, boundary) -> None:
        """Attach the shared effect-transition serializer."""
        self._transition_boundary = boundary

    def set_v2_stream_active(self, active: bool) -> None:
        """
        Toggle the v2-stream-active flag.

        Called by `HueV2Service.event_stream_loop`: True immediately on a
        successful SSE handshake, False when it disconnects or goes into
        reconnect backoff. The polling loop reads this on every cycle to
        choose its sleep interval.

        Also updates the heartbeat's expected cadence so the v1 task
        isn't perpetually flagged stale while the loop is deliberately
        sleeping 5s between iterations.
        """
        self._v2_stream_active = active
        if self._heartbeat is not None:
            self._heartbeat.update_interval("hue", 5.0 if active else 0.5)

    @property
    def breaker(self) -> CircuitBreaker:
        """Expose the breaker so /health can snapshot its state."""
        return self._breaker

    @property
    def breaker_open(self) -> bool:
        """True when the breaker is fast-failing — distinct from ``connected``.

        ``connected`` reflects whether initial discovery/auth completed;
        ``breaker_open`` reflects whether subsequent bridge calls are
        currently being short-circuited because the bridge stopped
        responding mid-session. Route handlers should check both so a
        breaker-open state surfaces as HTTP 503 rather than 500.

        Half-open returns False — the next call probes and may succeed,
        so 503ing would deny clients the natural recovery path.
        """
        return self._breaker.state == CircuitBreaker.OPEN

    async def _safe_call(self, fn, *args, settle_mutation=False, **kwargs):
        """Run a sync bridge call in a thread under the circuit breaker."""
        if settle_mutation:
            async def dispatch():
                # Executor readiness precedes loop-side ownership validation.
                # Pruning ScreenSync/external getters never run on the worker.
                ready = Future()
                release = Event()
                checked = Future()
                commit_release = Event()
                allowed = False
                snapshot = None
                receipt = None
                boundary = self._transition_boundary
                validator = lighting_write_validator.get()
                accept = getattr(validator, "accept_command", None)

                def guarded_call():
                    try:
                        ready.set_result(None)
                        release.wait()
                        if not allowed or (
                            boundary is not None
                            and not boundary.dispatch_snapshot_valid(snapshot)
                        ):
                            raise CircuitBreakerSkipped()
                        if accept is not None:
                            checked.set_result(None)
                            commit_release.wait()
                            if not allowed or receipt is None:
                                raise CircuitBreakerSkipped()
                    except BaseException as error:
                        if not checked.done():
                            checked.set_exception(error)
                        raise
                    return fn(*args, **kwargs)

                worker = asyncio.create_task(asyncio.to_thread(guarded_call))
                def worker_finished(task):
                    # Executor startup failures must not strand the rendezvous.
                    if not ready.done():
                        if task.cancelled():
                            ready.set_exception(asyncio.CancelledError())
                        else:
                            ready.set_exception(task.exception() or RuntimeError("Hue worker did not enter"))

                worker.add_done_callback(worker_finished)
                try:
                    await asyncio.wrap_future(ready)
                    if boundary is None:
                        allowed = validator is None or bool(validator())
                    else:
                        allowed, snapshot = boundary.validate_dispatch(validator)
                    release.set()
                    if accept is None:
                        return await worker
                    await asyncio.wrap_future(checked)
                    # Re-evaluate complex policy on-loop after worker preflight.
                    # Opt-in Desk writes then atomically commit raw evidence and
                    # lease under the shared source gate. Workers consume the
                    # immutable receipt and cannot retroactively retract it.
                    if boundary is None:
                        allowed = validator is None or bool(validator())
                    else:
                        allowed, snapshot = boundary.validate_dispatch(validator)
                    if allowed and accept is not None:
                        receipt = accept()
                        allowed = receipt is not None
                except BaseException:
                    allowed = False
                    raise
                finally:
                    release.set()
                    commit_release.set()
                    if not allowed:
                        await asyncio.gather(worker, return_exceptions=True)
                return await worker

            async def settled_call():
                # Timeout/cancellation cannot abandon the rendezvous or worker.
                return await settle_lighting_io(dispatch())

            # Caller cancellation can arrive while wait_for is itself waiting
            # for settled_call's timeout cleanup. Keep that outer breaker task
            # fenced too so the serialized Hue boundary cannot unwind early.
            try:
                return await settle_lighting_io(self._breaker.call(settled_call))
            except CircuitBreakerSkipped:
                return _WRITE_REVOKED
        return await self._breaker.call(asyncio.to_thread, fn, *args, **kwargs)

    @property
    def connected(self) -> bool:
        """Whether the bridge connection is active."""
        return self._connected

    @property
    def bridge_id(self) -> str | None:
        """Private, verified bridge identity for internal inventory matching."""
        return self._verified_id if self._connected else None

    @property
    def secure(self) -> bool:
        return self.bridge_id is not None

    async def close(self) -> None:
        """Release the synchronous TLS pool after the lighting workers stop."""
        bridge, self._bridge = self._bridge, None
        self._connected = False
        self._verified_id = None
        if bridge is not None:
            await asyncio.to_thread(bridge.close)

    async def connect(self) -> None:
        """Confirm the signed identity and existing key without registering an app."""
        from backend.services.hue_transport import HueBridge

        await self.close()
        try:
            self._bridge = await asyncio.to_thread(
                HueBridge.connect, self._bridge_ip, self._username, self._expected_id
            )
            self._verified_id = self._bridge.endpoint.bridge_id
            self._connected = True
            logger.info("Connected to Hue bridge over verified HTTPS")
        except Exception:
            logger.error("Hue HTTPS connection failed. Check bridge trust and configuration.")

    async def get_all_lights(self, *, require_explicit_power: bool = False) -> list[dict]:
        """
        Get the state of all lights.

        Returns:
            List of light state dicts with id, name, on, bri, hue, sat.
        """
        lights, _ = await self._get_light_inventory(require_explicit_power=require_explicit_power)
        return lights

    async def observe_power(self) -> tuple[list[dict], HuePowerObservation | None]:
        """Read explicit power with provenance from the native v1 bridge call."""
        return await self._get_light_inventory(
            require_explicit_power=True, observe_power=True, include_fixture=True,
        )

    async def get_power_lights(self) -> list[dict]:
        """Keep the adopted lamp in whole-home power checks only."""
        if self._power_fixture is None:
            return await self.get_all_lights()
        lights, observation = await self.observe_power()
        if observation is None or not self.power_observation_current(observation):
            return []
        return lights

    def _read_power(self, bridge):
        with self._power_lock:
            generation = self._power_generation if not self._power_writes else None
            off_acks = tuple(
                (str(lid), write.generation) for lid, write in self._tracked_off_writes.items()
                if write.bridge is bridge and write.acknowledged
            )
        api_data = bridge.get_api()
        with self._power_lock:
            completed_ns = time.monotonic_ns()
            if generation != self._power_generation:
                generation = None
        return api_data, HuePowerObservation(bridge, generation, completed_ns, off_acks)

    def power_observation_current(self, observation: HuePowerObservation) -> bool:
        # A power command entering during the read or before delivery changes
        # the generation even when the native call ultimately fails.
        with self._power_lock:
            return (
                observation.bridge is self._bridge
                and not self._power_writes
                and observation.generation == self._power_generation
            )

    def begin_power_write(self, bridge, light_id, command, *, track_off_ack):
        """Order both legacy and native v2 commands against in-flight power reads."""
        with self._power_lock:
            self._power_generation += 1
            self._power_writes += 1
            previous_off = self._tracked_off_writes.pop(light_id, None)
            tracked_off = None
            if command["on"] is False:
                if track_off_ack:
                    tracked_off = _TrackedOffWrite(bridge, self._power_generation)
                elif previous_off is not None and previous_off.bridge is bridge and previous_off.acknowledged:
                    # An exact repeat can preserve the original cause of
                    # darkness, but supplies no new lit-to-dark evidence.
                    tracked_off = _TrackedOffWrite(bridge, previous_off.generation)
                if tracked_off is not None:
                    self._tracked_off_writes[light_id] = tracked_off
        return tracked_off

    def finish_power_write(self, tracked_off, acknowledged: bool) -> None:
        with self._power_lock:
            # Publish the receipt before a native read can see this write as finished.
            if tracked_off is not None:
                tracked_off.acknowledged = acknowledged
            self._power_writes -= 1

    def _write_power(self, bridge, light_id, command, *, track_off_ack):
        tracked_off = self.begin_power_write(
            bridge, light_id, command, track_off_ack=track_off_ack,
        )
        acknowledged = False
        try:
            result = bridge.set_light(light_id, command)
            if tracked_off is not None:
                acknowledged = _single_light_acknowledged(result, light_id, command)
            return result
        finally:
            self.finish_power_write(tracked_off, acknowledged)

    async def _get_light_inventory(
        self, *, require_explicit_power: bool, observe_power: bool = False,
        include_fixture: bool = False,
    ) -> tuple[list[dict], HuePowerObservation | None]:
        bridge = self._bridge
        if not self._connected or not bridge:
            return [], None

        observation = None
        extra = self._power_fixture if include_fixture else None
        try:
            if observe_power:
                api_data, observation = await self._safe_call(self._read_power, bridge)
                if bridge is not self._bridge:
                    return [], None
            else:
                api_data = await self._safe_call(bridge.get_api)
            lights = []

            inventory = api_data.get("lights", {})
            if extra is not None:
                # Discovery can restore the assignment before the first poll
                # has populated known_light_ids. Require every established
                # role for a whole-home power observation in that window.
                if self._legacy_ids is not None and not self._legacy_ids <= inventory.keys():
                    return [], observation
                number, tag, bridge_id = extra
                row = inventory.get(number, {})
                if (self.bridge_id != bridge_id or fixture_tag(row) != tag
                        or row.get("state", {}).get("reachable") is not True
                        or sum(fixture_tag(r) == tag for r in inventory.values()) != 1):
                    return [], observation
            for light_id, light_data in inventory.items():
                if (self._legacy_ids is not None and light_id not in self._legacy_ids
                        and (extra is None or light_id != extra[0])):
                    continue
                state = light_data.get("state", {})
                if require_explicit_power and (
                    type(light_id) is not str or not light_id.isdecimal()
                    or type(state.get("on")) is not bool
                ):
                    return [], observation
                lights.append({
                    "light_id": light_id,
                    "name": light_data.get("name", f"Light {light_id}"),
                    "on": state.get("on", False),
                    "bri": state.get("bri", 0),
                    "hue": state.get("hue", 0),
                    "sat": state.get("sat", 0),
                    "ct": state.get("ct"),
                    "colormode": state.get("colormode"),
                    "reachable": state.get("reachable", False),
                })

            observed_ids = {light["light_id"] for light in lights}
            if require_explicit_power and not self.known_light_ids <= observed_ids:
                return [], observation
            self.known_light_ids.update(
                observed_ids if self._legacy_ids is None else observed_ids & self._legacy_ids
            )
            return lights, observation
        except CircuitBreakerOpen:
            # Breaker is fast-failing while the bridge is unreachable. It
            # self-narrates open/close transitions at WARNING; downstream
            # poll-loop callers don't add information by re-logging here,
            # and at 0.5s cadence the ERROR-level repeat floods Sentry.
            return [], observation
        except Exception:
            logger.error("Hue light inventory request failed")
            return [], observation

    async def get_light(self, light_id: str) -> Optional[dict]:
        """Get the state of a single light."""
        lights = await self.get_all_lights()
        for light in lights:
            if light["light_id"] == light_id:
                return light
        return None

    async def set_light(
        self, light_id: str, state: dict[str, Any], *, ct_only: bool = False, track_off_ack: bool = False,
    ) -> bool:
        """
        Set the state of a single light.

        Args:
            light_id: The Hue bridge light ID.
            state: Dict with any of: on, bri, hue, sat, transitiontime.
            track_off_ack: Capture an owner Off receipt after a preflight lit reading.

        Returns:
            True only for a complete bridge acknowledgement, not observed state.
            False may include partial physical application; callers must not retry
            on the assumption that nothing happened.
        """
        if (
            self._transition_boundary is not None
            and not self._transition_boundary.held_by_current_task
        ):
            async with self._transition_boundary.serialized():
                return await self.set_light(light_id, state, ct_only=ct_only, track_off_ack=track_off_ack)

        if (not self._connected or not self._bridge
                or (self._legacy_ids is not None and light_id not in self._legacy_ids)):
            return False

        try:
            # Preserve the v1 adapter's integer ID contract.
            lid = int(light_id)

            # Legacy callers retain the bridge's ordered desaturation shim.
            # sat=0 must precede CT on that path to avoid residual tint.
            # An explicit individual fixture CT command sends only CT color.
            wants_ct = "ct" in state
            command: dict[str, Any] = {}
            if "on" in state:
                command["on"] = bool(state["on"])
            if "bri" in state:
                command["bri"] = max(1, min(254, int(state["bri"])))
            if wants_ct:
                if not ct_only:
                    command["sat"] = 0
                command["ct"] = max(153, min(500, int(state["ct"])))
            else:
                if "hue" in state:
                    command["hue"] = max(0, min(65535, int(state["hue"])))
                if "sat" in state:
                    command["sat"] = max(0, min(254, int(state["sat"])))
            if "transitiontime" in state:
                command["transitiontime"] = int(state["transitiontime"])

            if not command:
                return False

            bridge = self._bridge
            if "on" in command:
                result = await self._safe_call(
                    self._write_power, bridge, lid, command, track_off_ack=track_off_ack, settle_mutation=True,
                )
            else:
                result = await self._safe_call(bridge.set_light, lid, command, settle_mutation=True)
            if result is _WRITE_REVOKED:
                return False
            observer = getattr(self, "_ack_observer", None)
            if result is not None and observer is not None:
                try:
                    observer.observe_v1(result, command, light_id)
                except Exception:
                    pass  # Observation cannot change ACK or ownership semantics.
            if not _single_light_acknowledged(result, lid, command):
                logger.warning("Hue light reply not accepted; remote outcome may be partial")
                return False
            logger.debug("Hue light command acknowledged; physical completion unverified")

            # Mark light in-flight so the polling loop doesn't broadcast
            # mid-transition bridge reads (which would bounce the UI back).
            # Only armed on successful bridge ack — exceptions short-circuit
            # to the except path below, leaving polling free to surface
            # external changes immediately.
            if "transitiontime" in command:
                transition_seconds = command["transitiontime"] / 10.0
            else:
                transition_seconds = DEFAULT_TRANSITION_SECONDS
            self._inflight_until[light_id] = (
                time.monotonic() + transition_seconds + INFLIGHT_BUFFER_SECONDS
            )
            self._transition_settle_until[light_id] = (
                time.monotonic() + transition_seconds
            )
            return True
        except CircuitBreakerOpen:
            return False
        except Exception:
            logger.error("Hue light write failed; remote outcome unknown")
            return False

    async def set_all_lights(self, state: dict[str, Any]) -> bool:
        """Set the same state on all lights (used for scenes)."""
        lights = await self.get_all_lights()
        if not lights:
            return False
        if self._transition_boundary is not None and self._transition_boundary.held_by_current_task:
            results = await self._transition_boundary.write_many([
                lambda lid=light["light_id"]: self.set_light(lid, state) for light in lights
            ])
        else:
            results = await asyncio.gather(
                *(self.set_light(light["light_id"], state) for light in lights)
            )
        return all(results)

    async def wait_for_transition_settle(self, light_ids) -> None:
        """Wait until acknowledged writes have physically finished fading.

        Deadlines are recorded only after literal successful bridge writes.
        Waiting once for the latest affected deadline provides a compact
        barrier without per-light bridge polling or unrelated fixed sleeps.
        """
        ids = [str(light_id) for light_id in light_ids]
        now = time.monotonic()
        deadlines = [
            self._transition_settle_until.get(light_id, now)
            for light_id in ids
        ]
        remaining = max(deadlines, default=now) - now
        if remaining > 0:
            await asyncio.sleep(remaining)
        settled_at = time.monotonic()
        for light_id in ids:
            if self._transition_settle_until.get(light_id, 0.0) <= settled_at:
                self._transition_settle_until.pop(light_id, None)

    async def flash_lights(
        self,
        hue: int,
        sat: int,
        bri: int,
        duration: float,
        flash_count: int = 5,
    ) -> bool:
        """
        Flash all lights with a specific color for celebrations.

        Args:
            hue: Hue value (0-65535).
            sat: Saturation (0-254).
            bri: Brightness (0-254).
            duration: Total flash duration in seconds.
            flash_count: Number of on/off cycles.
        """
        if not self._connected:
            return False

        try:
            interval = duration / (flash_count * 2)

            for _ in range(flash_count):
                await self.set_all_lights({
                    "on": True, "bri": bri, "hue": hue, "sat": sat,
                    "transitiontime": 0,
                })
                await asyncio.sleep(interval)
                await self.set_all_lights({
                    "on": True, "bri": 1,
                    "transitiontime": 0,
                })
                await asyncio.sleep(interval)

            # Restore to a neutral state
            await self.set_all_lights({
                "on": True, "bri": 150, "hue": 8000, "sat": 140,
                "transitiontime": 10,
            })
            return True
        except Exception:
            logger.error("Hue flash request failed; remote outcome unknown")
            return False

    def request_manual_readback(self, light_id: str) -> None:
        """Wake the shared read-only poller after a guarded manual ACK."""
        self._manual_readbacks[str(light_id)] = time.monotonic()
        self._manual_readback_wake.set()

    async def _wait_for_next_poll(self) -> None:
        """Keep ordinary cadence, but service coalesced manual reads sooner."""
        normal_due = time.monotonic() + (5.0 if self._v2_stream_active else 0.5)
        while True:
            self._manual_readback_wake.clear()
            now = time.monotonic()
            due = min([normal_due] + [
                max(requested, self._inflight_until.get(lid, 0.0))
                for lid, requested in self._manual_readbacks.items()
            ])
            if due <= now:
                return
            try:
                await asyncio.wait_for(self._manual_readback_wake.wait(), timeout=due - now)
            except asyncio.TimeoutError:
                return

    async def poll_state_loop(self, ws_manager) -> None:
        """
        Continuously poll light state and broadcast changes via WebSocket.

        Runs as a background task. Detects external changes (dimmer switch,
        Hue app) and pushes updates to all connected clients.
        """
        logger.info("Starting Hue state polling")

        while True:
            try:
                if self._heartbeat is not None:
                    self._heartbeat.tick("hue")
                # A read that began before a manual write/settle cannot
                # satisfy that write's readback, even if it returns late.
                read_started = time.monotonic()
                readbacks = self._manual_readbacks.copy()
                deadlines = self._inflight_until.copy()
                cached_at_start = self._last_states.copy()
                lights = await self.get_all_lights()
                now = time.monotonic()

                for light in lights:
                    lid = light["light_id"]
                    if lid in self._manual_readbacks:
                        requested = readbacks.get(lid)
                        deadline_at_start = deadlines.get(lid, 0.0)
                        if (
                            requested is None or requested != self._manual_readbacks[lid]
                            or deadline_at_start != self._inflight_until.get(lid, 0.0)
                            or read_started < max(requested, deadline_at_start)
                            or self._last_states.get(lid) is not cached_at_start.get(lid)
                        ):
                            continue

                    # Skip lights that were just written: their bridge state
                    # is mid-transition and would bounce the UI to a stale value.
                    # Max-age clamp: if a deadline is somehow >3s in the future
                    # (bridge accepted a write but the bulb never transitioned —
                    # e.g., unreachable bulb), force-clear it. Otherwise external
                    # changes on that light would be invisible until the stale
                    # deadline naturally expired.
                    deadline = self._inflight_until.get(lid, 0.0)
                    if now < deadline:
                        if deadline - now > 3.0:
                            self._inflight_until.pop(lid, None)
                        else:
                            continue

                    prev = self._last_states.get(lid)

                    if prev != light:
                        self._last_states[lid] = light
                        await ws_manager.broadcast("light_update", light)

                # Consume only the matured requests covered by this read
                # attempt. Missing/unreachable fixtures and newer SSE reports
                # fall back to the normal poll rather than retrying in a loop.
                for lid, requested in readbacks.items():
                    if (
                        self._manual_readbacks.get(lid) == requested
                        and deadlines.get(lid, 0.0) == self._inflight_until.get(lid, 0.0)
                        and read_started >= max(requested, deadlines.get(lid, 0.0))
                    ):
                        self._manual_readbacks.pop(lid, None)

                # Cadence depends on whether the v2 EventStream is healthy.
                # Stream covers on/brightness push; we still need v1 polling
                # for color/ct + bridge reachability, but at a much lower rate.
                #
                # INTENTIONAL: 5s color-lag tradeoff. The v2 stream delivers
                # color as CIE xy and we don't have a gamut-aware converter
                # to v1's hue/sat (0-65535 / 0-254), so color/ct changes
                # ride on this polling path. Don't "fix" this back to 0.5s
                # unconditionally — it negates the v2 push benefit. If the
                # color lag becomes user-visible, the right move is to add
                # the xy→hue/sat conversion, not to drop this branch.
                await self._wait_for_next_poll()
            except asyncio.CancelledError:
                logger.info("Hue polling stopped")
                break
            except Exception:
                logger.error("Hue polling failed")
                await asyncio.sleep(5)
