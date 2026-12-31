"""Explicit owner controls for Household. No guest, ambient or automation authority."""
import time

from backend.services.audio_ownership import AUDIO_DIMENSIONS, MANUAL_VOLUME_DIMENSIONS
from backend.services.music_manual_policy import manual_music_reason, manual_volume_policy
from backend.services.music_selected_manual_execution import execute_selected_manual
from backend.services.music_selected_plan import SelectedListeningPlan
from backend.services.music_session_service import MAX_START_VALIDATION_AGE
from backend.services.playlist_catalog import SonosFavoritesCatalog


def refused(reason="unavailable"):
    return {"status": "suppressed", "reason": reason}


async def run_manual_music(state, authorized, operation, *, lift=False, prepare=None):
    """Share manual intent fences. Never replay an uncertain write."""
    try:
        authority = state.audio_ownership
        sonos = state.sonos
        automation = state.automation
        assisted = state.music_assisted_playback
        lifecycle = assisted._lifecycle_state
        deadline = time.monotonic() + 45

        def hold_reason():
            if not (
                time.monotonic() < deadline and authorized()
                and state.audio_ownership is authority and state.sonos is sonos
                and state.automation is automation and state.music_assisted_playback is assisted
                and state.bootstrap_ready is True
                and (not lift or automation.current_mode == "social")
            ):
                return "room_unavailable"
            return manual_music_reason(state, lifecycle)

        hold = hold_reason()
        if hold is not None:
            return refused("room_unavailable" if lift else hold)
        dimensions = MANUAL_VOLUME_DIMENSIONS if lift else AUDIO_DIMENSIONS
        revision = authority.record_manual_intent(dimensions)
        selected = authority.capture_selected_manual_intent()

        def admitted():
            return hold_reason() is None and selected == authority.capture_selected_manual_intent()

        # Resolve the exact selection outside the audio lock, after claiming
        # intent. Another user action during a slow lookup must win.
        epoch_guard = {}
        validated_at = None
        if prepare is not None:
            before = authority.selected_manual_epoch()

            def during_lookup():
                return admitted() and authority.opportunistic_is_current(before)

            reason = await prepare(during_lookup)
            if not during_lookup():
                return refused("changed")
            if reason is not None:
                return refused(reason)
            validated_at = time.monotonic()
            epoch_guard = {"expected_epoch": before}

        def ready():
            return admitted() and (
                validated_at is None or 0 <= time.monotonic() - validated_at <= MAX_START_VALIDATION_AGE
            )

        async def run():
            epoch = authority.selected_manual_epoch()

            def current():
                return admitted() and authority.opportunistic_is_current(epoch)

            return await operation(sonos, current, lambda: manual_volume_policy(automation)["volume_ceiling"])

        source = "owner_search" if prepare else "owner_hosting"
        reason = "search_play" if prepare else "hosting_lift" if lift else "hosting_favorite"
        return await authority.run_manual(
            dimensions, source=source, reason=reason,
            operation=run, intent_revision=revision, superseded_result=refused("changed"),
            admission_guard=ready, protect_interruptions=True, **epoch_guard,
        )
    except Exception:
        return {"status": "indeterminate", "reason": "check_speaker"}


async def play_for_host(state, identity, title, authorized):
    async def play(sonos, current, ceiling):
        # Explicit owner favorite, never a recommendation or a new trust approval.
        item = await SonosFavoritesCatalog(sonos).get_by_identity("sonos_favorite", identity)
        if not item or item.title != title or not current():
            return refused("favorite_changed")
        plan = SelectedListeningPlan("sonos_favorite:" + identity, "favorite", "owner_selection", (item,))
        result, _ = await execute_selected_manual(sonos, plan, still_current=current, ceiling=ceiling)
        return {"status": result.status, "reason": result.reason}

    return await run_manual_music(state, authorized, play)


async def lift_for_host(state, session_id, volume, authorized):
    """One bounded step. No unmute, restart, delayed retry or change at Last Call."""
    async def lift(sonos, current, ceiling):
        menu = await state.bar_service.guest_menu()
        if (menu.get("active") is not True or menu.get("last_call") is not False
                or menu.get("session_id") != session_id or not current()):
            return refused("party_changed")
        evidence = await sonos.get_playback_ownership_evidence()
        cap = ceiling()
        if (not evidence or evidence.get("mute") is not False
                or evidence.get("transport_state") != "PLAYING" or evidence.get("volume") != volume
                or not cap or not 0 < volume < cap or not current()):
            return refused("changed")
        target = min(cap, volume + 2)
        applied = await sonos.set_volume_if_playback_unchanged(
            evidence, target, still_allowed=lambda: current() and ceiling() == cap,
        )
        return {"status": "adjusted", "volume": target} if applied else refused("changed")

    return await run_manual_music(state, authorized, lift, lift=True)
