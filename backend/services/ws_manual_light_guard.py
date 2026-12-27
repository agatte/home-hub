"""Fail-closed manual WebSocket light dispatch under the existing Hue boundary.

This is the backend writer used by the legacy Svelte LightCard route, not a
new Quiet Atlas actuator. An acknowledgement is a Hue transport ACK, never
physical confirmation. No production activation is authorized by this module.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable

from backend.services.light_state_calculator import ALL_LIGHT_IDS
from backend.services.lighting_authority import LightingLease, ManualQueueCheckpoint
from backend.services.lighting_transition_boundary import settle_lighting_io

from backend.utils.sentry_privacy import MANUAL_LIGHT_LOGGER

logger = logging.getLogger(MANUAL_LIGHT_LOGGER)


_COMMAND_FIELDS = frozenset({"on", "bri", "hue", "sat", "ct"})
_ALLOWED_FIELDS = _COMMAND_FIELDS | {"transitiontime"}
_AWAKE_HOUSE_STATES = frozenset({"home", "winding_down"})


@dataclass(frozen=True)
class ManualLightDispatch:
    status: str  # denied / unavailable / uncertain / acknowledged
    before: dict[str, Any] | None = None


def _valid_request(light_id: str, state: dict[str, Any]) -> bool:
    """The WS Pydantic schema validates ranges/types before calling here."""
    if not (
        type(light_id) is str
        and light_id in ALL_LIGHT_IDS
        and type(state) is dict
        and bool(_COMMAND_FIELDS & state.keys())
        and set(state) <= _ALLOWED_FIELDS
        and not ("ct" in state and ("hue" in state or "sat" in state))
    ):
        return False
    bounds = {"bri": (1, 254), "hue": (0, 65535), "sat": (0, 254),
              "ct": (153, 500), "transitiontime": (0, 600)}
    for key, value in state.items():
        if key == "on":
            if type(value) is not bool:
                return False
        elif type(value) is not int or not bounds[key][0] <= value <= bounds[key][1]:
            return False
    return True


async def dispatch_manual_light(
    engine, hue, light_id: str, state: dict[str, Any], *,
    context_valid: Callable[[], bool] | None = None,
    owner_takeover: bool = False,
    allow_owner_manual_external_off: bool = False,
    entry_lease: LightingLease | None = None,
    direct_power: bool = False,
    power_queue: ManualQueueCheckpoint | None = None,
    expected_brightness: int | None = None,
) -> ManualLightDispatch:
    """Issue a scoped authority lease before queuing, then revalidate at Hue dispatch.

    No trust or takeover authority comes from the WebSocket client, REST
    readings, or the lease itself. Stronger owners always win. Existing manual
    ownership may be adjusted again. A verified owner power press can
    replace navigation and ordinary ScreenSync on each addressed fixture.
    Their explicit soft external-off policy also requires a live owner context.

    A shielded transaction keeps the boundary held through the bridge ACK and
    persistence even if the browser disconnects. Rejected/preflight requests
    never stamp ownership. Ambiguous Hue results are never retried.
    """
    # Only the engine's exact, adopted transport object may use the native
    # command schema. Discovery, a submitted ID or a client flag cannot opt in.
    bedroom = hue is not None and hue is getattr(getattr(engine, "_bedroom_gradient", None), "fixture", None)
    if entry_lease is not None:
        # Only adopted group Off may arrive with an earlier raw lease. A
        # stale one must fail at the usual gates, never be issued anew.
        if (
            not bedroom or owner_takeover or type(entry_lease) is not LightingLease
            or entry_lease.producer != "websocket_manual" or entry_lease.intent_only is not False
            or entry_lease.whole_generation is not None or entry_lease.gaming_generation is not None
        ):
            return ManualLightDispatch("denied")
        scope = entry_lease.light_generations
        if not (
            type(scope) is tuple and len(scope) == 1 and type(scope[0]) is tuple
            and len(scope[0]) == 2 and scope[0][0] == light_id
        ):
            return ManualLightDispatch("denied")
    if bedroom:
        if (
            not callable(context_valid) or owner_takeover != allow_owner_manual_external_off
            or not hue.valid_request(light_id, state, individual=owner_takeover)
        ):
            return ManualLightDispatch("denied")
    elif not _valid_request(light_id, state):
        logger.info("Manual light guard denied: reason=invalid_request")
        return ManualLightDispatch("denied")
    if engine is None or hue is None:
        logger.info("Manual light unavailable: fixture=%s reason=service_missing", light_id)
        return ManualLightDispatch("unavailable")
    boundary = getattr(engine, "lighting_transition_boundary", None)
    if (
        boundary is None
        or getattr(hue, "_transition_boundary", None) is not boundary
        or not getattr(hue, "connected", False)
    ):
        logger.info("Manual light unavailable: fixture=%s reason=adapter_not_ready", light_id)
        return ManualLightDispatch("unavailable")

    # Ordinary callers retain their original raw lease. An explicit owner may
    # wait across same-owner ScreenSync frame continuation, but only with a
    # dedicated, non-write checkpoint that competing intent still revokes.
    authority = boundary.authority
    external_off_target = (
        light_id if allow_owner_manual_external_off and owner_takeover and context_valid is not None else None
    )
    # Only the verified power routes may replace live navigation holds.
    # Other individual adjustments retain their existing expiry policy.
    fields = state.keys() - {"transitiontime"}
    explicit_power = (
        direct_power and owner_takeover and context_valid is not None and not bedroom
        and fields == {"on"} and light_id in ALL_LIGHT_IDS
    )
    if power_queue is not None and (
        not explicit_power or power_queue.light_id != light_id or power_queue.power is not None
    ):
        return ManualLightDispatch("denied")
    allow_expiry = explicit_power or (external_off_target is not None and (
        (fields == {"on"} and state["on"] is False)
        or fields == {"bri"}
        or (fields == {"on", "bri"} and state["on"] is True)
    ))
    ordered_owner = external_off_target is not None and engine._external_off_detected
    ordered_power = state.get("on") if ordered_owner else None
    if ordered_power is not None:
        try:
            if context_valid() is not True:
                logger.info("Manual light guard denied: fixture=%s reason=context_invalid", light_id)
                return ManualLightDispatch("denied")
        except Exception:
            logger.info("Manual light guard denied: fixture=%s reason=context_error", light_id)
            return ManualLightDispatch("denied")
    queue = None
    if owner_takeover:
        power_options = {"power": ordered_power} if ordered_power is not None else {}
        if explicit_power:
            power_options["direct_power"] = True
        elif external_off_target is not None and not bedroom:
            power_options["direct_edit"] = True
        if allow_expiry:
            power_options["allow_expiry"] = True
        queue = power_queue or authority.capture_manual_queue(light_id, **power_options)
    lease = entry_lease
    if lease is None and not owner_takeover:
        lease = authority.issue("websocket_manual", [light_id])
    accepted = False

    def permitted(candidate_lease) -> bool:
        try:
            if not hue.connected:
                logger.info("Manual light guard denied: fixture=%s reason=bridge_disconnected", light_id)
                return False
            if engine.house_state not in _AWAKE_HOUSE_STATES:
                logger.info("Manual light guard denied: fixture=%s reason=house_state_%s", light_id, engine.house_state)
                return False
            # Recheck caller context at every boundary, including the ACK lease.
            if context_valid is not None and context_valid() is not True:
                logger.info("Manual light guard denied: fixture=%s reason=context_invalid", light_id)
                return False
            return bool(engine.validate_lighting_lease(
                candidate_lease, allow_manual=True,
                manual_screen_sync_takeover=owner_takeover,
                owner_manual_external_off_target=external_off_target,
                allow_expired_transit=allow_expiry,
                **({"owner_power_target": light_id} if explicit_power else {}),
            ))
        except Exception:
            # Missing/uncertain owner or lifecycle evidence must fail closed.
            logger.info("Manual light guard denied: fixture=%s reason=validator_error", light_id)
            return False

    def allowed() -> bool:
        if ordered_power is True and not accepted:
            if not engine.manual_relight_power_known():
                logger.info("Manual light guard denied: fixture=%s reason=power_unknown", light_id)
                return False
            with authority.publication_gate():
                power_current = authority._manual_power_current(queue)
            if not power_current:
                logger.info("Manual light guard denied: fixture=%s reason=power_superseded", light_id)
                return False
        return permitted(lease)

    # For the HueService loop/worker rendezvous, bind the original immutable
    # lease to the final raw-generation snapshot as well as the policy check.
    allowed.dispatch_lease = lease

    def accept_command():
        nonlocal accepted
        if accepted or (bedroom and not allowed()):
            return None
        # This callback runs on the event loop after the worker's preflight.
        # Session revocation also runs on that loop, so this synchronous check
        # is the acceptance point; a committed bridge call may finish later.
        # Do not call owner getters under the publication gate.
        if context_valid is not None and context_valid() is not True:
            return None
        if ordered_power is True and not engine.manual_relight_power_known():
            return None
        with authority.publication_gate():
            if not authority._valid_raw(lease) or (
                ordered_power is True and not authority._manual_power_current(queue)
            ):
                return None
            accepted = True
            return object()

    if context_valid is not None:
        allowed.accept_command = accept_command

    def forget_uncertain(attempted, retire) -> None:
        # An unacknowledged bridge command may still have changed the bulb.
        # Drop stale dedup state, without taking ownership from ScreenSync.
        if bedroom:
            if attempted and accepted:
                hue.last_command = None
            return
        may_have_applied = attempted
        if attempted and context_valid is not None and not accepted:
            from backend.services.hue_service import HueService
            # Only the native worker guarantees acceptance precedes mutation.
            if (
                type(hue) is HueService
                and getattr(hue.set_light, "__func__", None) is HueService.set_light
                and getattr(hue._safe_call, "__func__", None) is HueService._safe_call
            ):
                may_have_applied = False
        try:
            if not may_have_applied and external_off_target is not None:
                return
            if may_have_applied and retire is not None and not retire():
                return
            engine.forget_ambiguous_light_write(
                [light_id], preserve_screen_sync=True,
            )
        except Exception:
            # The physical result is already uncertain. A broken cache
            # reconciler must not surface a generic retryable exception.
            logger.warning("Unable to invalidate uncertain light cache")

    async def transaction() -> ManualLightDispatch:
        nonlocal lease
        async with boundary.serialized():
            if queue is not None:
                # Publish lazy ScreenSync expiry before promoting the trusted
                # owner checkpoint to a raw lease. Only a continuous hold
                # preserves the checkpoint. This consults no physical device.
                if allow_expiry:
                    fresh = getattr(getattr(engine, "_screen_sync", None), "fresh_owned_light_ids", None)
                    if callable(fresh):
                        try:
                            fresh()
                        except Exception:
                            logger.info("Manual light guard denied: fixture=%s reason=validator_error", light_id)
                            return ManualLightDispatch("denied")
                lease = authority.promote_manual_queue(queue)
                if lease is None:
                    logger.info("Manual light guard denied: fixture=%s reason=queued_intent_superseded", light_id)
                    return ManualLightDispatch("denied")
                allowed.dispatch_lease = lease
            if bedroom and not await hue.ready(lease, context_valid):
                return ManualLightDispatch("denied")
            if not permitted(lease):
                return ManualLightDispatch("denied")
            try:
                before = await hue.get_light(light_id)
            except Exception:
                logger.info("Manual light unavailable: fixture=%s reason=read_error", light_id)
                return ManualLightDispatch("unavailable")
            if (
                type(before) is not dict
                or before.get("light_id") != light_id
                or before.get("reachable") is not True
            ):
                logger.info("Manual light unavailable: fixture=%s reason=fixture_not_ready", light_id)
                return ManualLightDispatch("unavailable")
            preflight_on = before.get("on") is True
            # A change since the inventory read can reverse a relative step.
            if expected_brightness is not None and (
                not preflight_on or type(before.get("bri")) is not int
                or before["bri"] != expected_brightness
            ):
                return ManualLightDispatch("denied")
            if ordered_power is True and not await engine.recheck_manual_relight_power():
                logger.info("Manual light guard denied: fixture=%s reason=power_recheck_failed", light_id)
                return ManualLightDispatch("denied")
            if not allowed():
                return ManualLightDispatch("denied")
            attempted = False
            capture = getattr(getattr(engine, "_overrides", None), "guard_manual_receipt", None)
            retire = (
                capture(light_id, state, individual_fixture=external_off_target is not None, preflight_on=preflight_on)
                if callable(capture) and not bedroom else None
            )

            def write():
                nonlocal attempted
                attempted = True
                return hue.set_light(light_id, state, **hue_options)

            def uncertain(reason: str) -> ManualLightDispatch:
                # Entering the adapter precedes the native worker's final
                # acceptance. Neither step establishes physical lamp state.
                logger.info(
                    "Manual light receipt uncertain: fixture=%s adapter_attempted=%s "
                    "worker_accepted=%s reason=%s",
                    light_id, attempted, accepted if context_valid is not None else "unknown", reason,
                )
                return ManualLightDispatch("uncertain")

            try:
                hue_options = {"ct_only": True} if not bedroom and external_off_target and "ct" in state else {}
                if ordered_power is False and before.get("on") is True:
                    hue_options["track_off_ack"] = True
                ack = await boundary.run_write(
                    write,
                    validator=allowed,
                    light_ids=[light_id],
                )
            except Exception:
                # Even exceptions might follow a partial Hue bridge mutation.
                forget_uncertain(attempted, retire)
                return uncertain("adapter_error")
            if ack is not True or (bedroom and not accepted):
                forget_uncertain(attempted, retire)
                if not attempted or (context_valid is not None and not accepted):
                    return uncertain("dispatch_not_accepted")
                return uncertain("ack_missing")
            # A stronger owner can arrive during the physical bridge call.
            # Never stamp manual over an owner that superseded this request.
            if not allowed():
                forget_uncertain(attempted, retire)
                return uncertain("authority_lost_after_ack")
            # A valid Hue ACK is not physical completion. Publishing our manual
            # stamp invalidates the original lease; issue a fresh evidence
            # checkpoint only AFTER the stamp to detect later owner takeover.
            try:
                ack_options = {"acknowledged_owner_manual": True} if accepted and (ordered_owner or explicit_power or (external_off_target is not None and not bedroom)) else {}
                stamp_options = {**ack_options, "take_over_path": True} if explicit_power else ack_options
                if bedroom:
                    hue.mark_manual(**ack_options)
                elif external_off_target is not None:
                    engine.mark_light_manual(
                        light_id, state, individual_fixture=True, preflight_on=preflight_on, **stamp_options,
                    )
                elif owner_takeover and context_valid is not None:
                    # A linked owner's explicit fields can inform a later
                    # individual edit, without gaining individual authority.
                    engine.mark_light_manual(light_id, state, linked_owner_request=True, **stamp_options)
                else:
                    engine.mark_light_manual(light_id, state, **ack_options)
                # Save acknowledged intent before the leased-write record
                # invalidates automation's deduplication cache.
                if not bedroom:
                    engine.record_leased_light_write(
                        light_id, state, supersede_screen_sync=owner_takeover, **ack_options,
                    )
                stamped_lease = authority.issue(
                    "websocket_manual_ack", [light_id],
                )
                await engine.persist_manual_light_ownership(raise_on_error=True)
            except Exception:
                # Hue acknowledged the write, but durability is uncertain.
                return uncertain("ownership_not_saved_after_ack")
            if not permitted(stamped_lease):
                return uncertain("ownership_superseded_after_ack")
            # Prompt the existing poller to read actual state after the
            # transition. A display refresh is not part of command authority.
            request_readback = getattr(hue, "request_manual_readback", None)
            if callable(request_readback):
                try:
                    request_readback(light_id)
                except Exception:
                    logger.warning("Unable to schedule manual light readback")
            return ManualLightDispatch("acknowledged", before=before)

    # settle_lighting_io shields and drains the entire transaction on browser
    # cancellation. Do not release the lock while an acknowledged physical
    # write is still awaiting ownership persistence.
    return await settle_lighting_io(transaction())
