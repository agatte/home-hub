"""
Rule engine endpoints — view, manage, and interact with learned rules.
"""
import logging
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel

from backend.api.auth import require_api_key, require_direct_owner, require_owner_or_explicit_key
from backend.services.ml.lighting_learner import LightingPreferenceCommitError
from backend.services.rule_engine_service import brightness_suggestion_targets
from backend.services.ws_manual_light_guard import dispatch_manual_light

logger = logging.getLogger("home_hub.rules")

router = APIRouter(prefix="/api/rules", tags=["rules"])

# Valid `status` query values for GET /suggestions. Matches the
# RuleSuggestion.status vocabulary in models.py.
_VALID_SUGGESTION_STATUSES = {
    "pending", "accepted", "dismissed", "expired", "superseded",
}


def _get_service(request: Request):
    """Get RuleEngineService from app state."""
    return request.app.state.rule_engine


class RuleUpdate(BaseModel):
    enabled: bool


async def _apply_brightness_targets_now(
    request: Request,
    targets: dict[str, int],
    context_valid,
) -> dict:
    """Reuse the manual writer, including its final lease and owner fences."""
    hue = getattr(request.app.state, "hue", None)
    automation = getattr(request.app.state, "automation", None)
    event_logger = getattr(request.app.state, "event_logger", None)
    applied: list[dict] = []
    blocked: list[str] = []
    unavailable: list[str] = []
    uncertain: list[str] = []
    for light_id, bri in targets.items():
        state = {"bri": bri}
        try:
            result = await dispatch_manual_light(
                automation, hue, light_id, state, context_valid=context_valid,
            )
        except Exception:
            # An unexpected failure must not invite retry of a possibly sent write.
            logger.exception("Brightness suggestion dispatch outcome unknown")
            uncertain.append(light_id)
            continue
        if result.status != "acknowledged":
            if result.status == "denied":
                blocked.append(light_id)
            elif result.status == "unavailable":
                unavailable.append(light_id)
            else:
                uncertain.append(light_id)
            continue
        applied.append({"light_id": light_id, "bri": bri})
        if event_logger:
            before = result.before or {}
            try:
                await event_logger.log_light_adjustment(
                    light_id=light_id,
                    light_name=before.get("name"),
                    bri_before=before.get("bri"),
                    bri_after=bri,
                    mode_at_time=automation.current_mode if automation else None,
                    trigger="brightness_suggestion_accept",
                )
            except Exception:
                logger.warning("Brightness suggestion event log unavailable")
    return {"applied_now": applied, "blocked": blocked,
            "unavailable": unavailable, "uncertain": uncertain}


@router.get("/")
async def list_rules(request: Request) -> dict:
    """List all learned rules."""
    service = _get_service(request)
    rules = await service.get_rules()
    return {"rules": rules, "total": len(rules)}


@router.get("/status")
async def get_status(request: Request) -> dict:
    """Current rule engine status and active suggestion."""
    service = _get_service(request)
    rules = await service.get_rules()
    enabled = sum(1 for r in rules if r["enabled"])
    return {
        "total_rules": len(rules),
        "enabled_rules": enabled,
        "last_suggestion": await service.get_latest_pending(),
    }


@router.get("/suggestions")
async def list_suggestions(
    request: Request,
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    """Recent rule-suggestion fires, newest first. Backs Settings history view."""
    if status is not None and status not in _VALID_SUGGESTION_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {sorted(_VALID_SUGGESTION_STATUSES)}",
        )
    service = _get_service(request)
    suggestions = await service.get_suggestion_history(status=status, limit=limit)
    return {"suggestions": suggestions, "total": len(suggestions)}


@router.post("/regenerate", dependencies=[Depends(require_api_key)])
async def regenerate_rules(request: Request) -> dict:
    """Force rule regeneration from event data."""
    service = _get_service(request)
    stats = await service.regenerate_rules()
    return {"status": "ok", **stats}


@router.patch("/{rule_id}", dependencies=[Depends(require_api_key)])
async def update_rule(rule_id: int, body: RuleUpdate, request: Request) -> dict:
    """Enable or disable a learned rule."""
    service = _get_service(request)
    result = await service.update_rule(rule_id, body.enabled)
    if not result:
        raise HTTPException(status_code=404, detail="Rule not found")
    return result


@router.delete("/{rule_id}", dependencies=[Depends(require_api_key)])
async def delete_rule(rule_id: int, request: Request) -> dict:
    """Delete a learned rule."""
    service = _get_service(request)
    deleted = await service.delete_rule(rule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Rule not found")
    return {"status": "ok"}


@router.post("/suggestion/accept", dependencies=[Depends(require_api_key)])
async def accept_suggestion(request: Request) -> dict:
    """Accept the latest pending mode suggestion and apply it.

    Returns 410 Gone when the pending row was auto-expired or
    superseded between WS broadcast and the click — UI handles
    silently (optimistic dismiss).
    """
    service = _get_service(request)
    remote = getattr(request.client, "host", None) or "unknown"
    suggestion = await service.accept_suggestion(remote=remote)
    if not suggestion:
        raise HTTPException(
            status_code=410, detail="suggestion no longer pending",
        )

    automation = request.app.state.automation
    # IMPORTANT: do NOT append suggestion_id to the source string. The exact
    # value `rule_suggestion_accept:<remote>` is what bypasses the
    # USER_CLEAR_AUTO_PUSH_COOLDOWN gate (automation_engine.py:97) and what
    # analytics LIKE-match against. The suggestion_id lives on the
    # rule_suggestions row's resolved_source column.
    await automation.set_manual_override(
        suggestion["predicted_mode"], source=f"rule_suggestion_accept:{remote}",
    )
    return {"status": "ok", "applied_mode": suggestion["predicted_mode"]}


@router.post("/suggestion/dismiss", dependencies=[Depends(require_api_key)])
async def dismiss_suggestion(request: Request) -> dict:
    """Dismiss the latest pending mode suggestion. Idempotent (200 on no-op)."""
    service = _get_service(request)
    remote = getattr(request.client, "host", None) or "unknown"
    await service.dismiss_suggestion(remote=remote)
    return {"status": "ok"}


# ---------------------------------------------------------------------------

@router.post("/suggestion/accept/{sid}", dependencies=[Depends(require_api_key)])
async def accept_suggestion_by_id(sid: int, request: Request) -> dict:
    """Accept a specific pending mode suggestion and apply it."""
    service = _get_service(request)
    remote = getattr(request.client, "host", None) or "unknown"
    suggestion = await service.accept_suggestion_by_id(sid, remote=remote)
    if not suggestion:
        raise HTTPException(
            status_code=410, detail="suggestion no longer pending",
        )

    automation = request.app.state.automation
    await automation.set_manual_override(
        suggestion["predicted_mode"], source=f"rule_suggestion_accept:{remote}",
    )
    return {"status": "ok", "applied_mode": suggestion["predicted_mode"]}


@router.post("/suggestion/dismiss/{sid}", dependencies=[Depends(require_api_key)])
async def dismiss_suggestion_by_id(sid: int, request: Request) -> dict:
    """Dismiss a specific pending mode suggestion. Idempotent for callers."""
    service = _get_service(request)
    remote = getattr(request.client, "host", None) or "unknown"
    await service.dismiss_suggestion_by_id(sid, remote=remote)
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Brightness suggestions use exact IDs, including notification reviews.
# ---------------------------------------------------------------------------

BrightnessSuggestionId = Annotated[int, Path(ge=1, le=2**53 - 1)]


@router.post("/brightness-suggestion/review/{sid}", dependencies=[Depends(require_direct_owner)])
async def review_brightness_suggestion(sid: BrightnessSuggestionId, request: Request, response: Response) -> dict:
    """Read only. Use the browser's POST Origin for direct owner authorization."""
    response.headers["Cache-Control"] = "no-store"
    return await _get_service(request).get_brightness_review(sid)


def _save_brightness_targets(learner, payload: dict, targets: dict, reset_revision: int) -> dict:
    outcome = "saved"
    confirms = learner.confirms_suggestion_brightness
    try:
        learner.commit_suggestion_brightness(
            targets=targets, mode=payload["mode"],
            time_period=payload["period"], weather_class=payload["weather_class"],
            zone_at_time=payload.get("zone_at_time"), expected_reset_revision=reset_revision,
        )
    except LightingPreferenceCommitError as exc:
        outcome = {"committed": "saved", "not_committed": "not_saved"}.get(exc.outcome, "uncertain")
        logger.exception("Brightness preference batch: %s (storage reported a failure)", outcome)
    except Exception:
        outcome = "uncertain"
        logger.exception("Brightness preference batch commit uncertain")

    return {
        "preference_saved": list(targets) if outcome == "saved" else [],
        "preference_confirmed": list(targets) if outcome == "saved" and confirms else [],
        "preference_uncertain": list(targets) if outcome == "uncertain" else [],
        "preference_not_saved": list(targets) if outcome == "not_saved" else [],
        "preference_not_attempted": [],
    }


@router.post(
    "/brightness-suggestion/accept/{sid}",
    dependencies=[Depends(require_owner_or_explicit_key)],
)
async def accept_brightness_suggestion(sid: BrightnessSuggestionId, request: Request) -> dict:
    """Save the offered brightness for its exact context, then request adjustment."""
    service = _get_service(request)
    learner = getattr(request.app.state, "lighting_learner", None)
    if learner is None:
        raise HTTPException(status_code=503, detail="Lighting learner unavailable")
    if learner.reset_in_progress:
        raise HTTPException(status_code=409, detail="Lighting preferences are being reset")
    remote = getattr(request.client, "host", None) or "unknown"
    reset_revision = learner.reset_revision
    async with service.brightness_acceptance_lock:
        if learner.reset_in_progress or learner.reset_revision != reset_revision:
            raise HTTPException(status_code=409, detail="Lighting reset superseded acceptance")
        resolved = await service.accept_brightness_suggestion(suggestion_id=sid, remote=remote)
        if not resolved:
            raise HTTPException(status_code=410, detail="suggestion no longer pending")
        payload = resolved.get("payload", {})
        state = resolved["review_state"]
        if resolved["status"] == "accepted":
            # No broadcast or other await between this final check and save.
            state = service.brightness_claim_state(resolved)
            if state == "pending":
                targets = brightness_suggestion_targets(payload)
                persistence = _save_brightness_targets(learner, payload, targets, reset_revision)

    if state != "pending":
        if resolved["status"] == "accepted":
            await service.expire_brightness_claim(sid, {
                "expired": "auto_expire", "context_changed": "context_mismatch_after_claim",
                "invalid": "invalid_brightness_offer",
            }[state])
        await service.broadcast_brightness_dismissed(sid)
        raise HTTPException(status_code=410, detail=state)

    await service.broadcast_brightness_dismissed(sid)
    for older_id in resolved["superseded"]:
        await service.broadcast_brightness_dismissed(older_id)

    if not persistence["preference_saved"]:
        return {
            "status": "partial_failure", "applied": payload, "applied_now": [],
            "blocked": [], "unavailable": [], "uncertain": [],
            "not_attempted": list(targets),
            "superseded": not service.brightness_claim_is_current(sid, targets),
            **persistence,
        }

    result = await _apply_brightness_targets_now(
        request, targets, lambda: not learner.reset_in_progress
        and learner.reset_revision == reset_revision
        and service.brightness_claim_is_current(sid, targets)
        and service.brightness_claim_state(resolved) == "pending",
    )
    partial = any(result[key] for key in ("blocked", "unavailable", "uncertain"))
    return {
        "status": "partial_failure" if partial else "ok",
        "applied": payload, **result, "not_attempted": [],
        "superseded": not service.brightness_claim_is_current(sid, targets),
        **persistence,
    }


@router.post(
    "/brightness-suggestion/dismiss/{sid}",
    dependencies=[Depends(require_owner_or_explicit_key)],
)
async def dismiss_brightness_suggestion(sid: BrightnessSuggestionId, request: Request) -> dict:
    """Dismiss a brightness suggestion by id. Idempotent (200 on no-op)."""
    service = _get_service(request)
    remote = getattr(request.client, "host", None) or "unknown"
    await service.dismiss_brightness_suggestion(
        suggestion_id=sid, remote=remote,
    )
    return {"status": "ok"}
