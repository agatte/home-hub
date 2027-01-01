"""Natural-language vibe router for staged arrival lighting.

The v1 surface is intentionally narrow: free-form text comes from a trusted
iOS Shortcut/Alexa-style caller, maps to an existing mode plus optional curated
scene, and controls lights only. Music stays out of scope until the Sonos
failure modes are handled separately.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx
from sqlalchemy import func, select

from backend.api.routes.scenes import (
    SCENE_PRESETS,
    _activate_scene_safely,
    _curated_effect_target,
)
from backend.config import settings
from backend.services.personality.vibe_intents import MODES, SCENES, local_intent, read_response, request_body
from backend.database import async_session
from backend.models import VibeRequest

logger = logging.getLogger("home_hub.personality.vibe_router")

PENDING_ARRIVAL_VIBE_KEY = "pending_arrival_vibe"
VIBE_DAILY_COST_CAP_KEY = "vibe_daily_cost_cap_usd"
DEFAULT_DAILY_COST_CAP_USD = 0.50

RESERVATIONS_KEY = "vibe_openai_reservations"


class VibeRouterError(RuntimeError):
    """Expected user-facing vibe-router failure."""


@dataclass(slots=True)
class VibePlan:
    """Validated command plan produced from a transcript."""

    mode: str
    scene_id: Optional[str]
    acknowledgement: str
    confidence: float
    parser: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VibeRouter:
    """Parse, stage, and apply natural-language lighting vibe commands."""

    def __init__(
        self,
        *,
        app_state: Any,
        save_setting: Callable[..., Any],
        load_setting: Callable[..., Any],
        session_factory: Callable[..., Any] = async_session,
        openai_api_key: Optional[str] = None,
    ) -> None:
        self._app_state = app_state
        self._save_setting = save_setting
        self._load_setting = load_setting
        self._session_factory = session_factory
        self._openai_api_key = settings.OPENAI_API_KEY if openai_api_key is None else openai_api_key
        self._provider_lock = asyncio.Lock()
        self._cache: dict[str, tuple[float, VibePlan]] = {}
        self._arrival_lock = asyncio.Lock()

    async def handle_request(
        self,
        *,
        transcript: str,
        source: str,
        timing: str = "arrival_if_away",
    ) -> dict[str, Any]:
        """Parse then either stage or apply the vibe command."""
        cleaned = _clean_transcript(transcript)
        if not cleaned:
            raise VibeRouterError("Transcript cannot be empty")

        started = time.perf_counter()
        plan, cache_hit, cost_usd = await self.parse(cleaned)
        latency_ms = (time.perf_counter() - started) * 1000

        away_manager = getattr(self._app_state, "away_manager", None)
        is_away = bool(getattr(away_manager, "away", False))
        should_stage = timing == "arrival_if_away" and is_away

        applied = False
        staged = False
        if should_stage:
            await self.stage_for_arrival(plan, transcript=cleaned, source=source)
            staged = True
        else:
            applied = await self.apply_plan(plan, source=source)

        await self._log_request(
            transcript=cleaned,
            source=source,
            plan=plan,
            applied=applied,
            staged=staged,
            cache_hit=cache_hit,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
        )

        if not staged and not applied:
            raise VibeRouterError("Vibe was not applied. Check the current mode.")
        if staged:
            await self._notify(
                title="Arrival vibe staged",
                body=plan.acknowledgement,
                kind="vibe_staged",
            )
        return {
            "status": "ok",
            "plan": plan.to_dict(),
            "staged": staged,
            "applied": applied,
            "acknowledgement": plan.acknowledgement,
            "cache_hit": cache_hit,
        }

    async def parse(self, transcript: str) -> tuple[VibePlan, bool, float]:
        if len(transcript) > 500:
            raise VibeRouterError("Lighting request too long")
        normalized = _normalize(transcript)
        intent = local_intent(normalized)
        if intent == "hold":
            raise VibeRouterError("No lighting change. Please specify one lighting mode or scene.")
        if intent:
            return self._intent_plan(intent, "rules"), False, 0.0

        key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        async with self._provider_lock:
            cached = self._cache.get(key)
            if cached and time.time() - cached[0] < 24 * 60 * 60:
                return cached[1], True, 0.0
            plan, cost = await self._parse_with_openai(normalized)
            self._cache[key] = (time.time(), plan)
            return plan, False, cost

    def _intent_plan(self, intent: str, parser: str) -> VibePlan:
        if intent == "hold":
            raise VibeRouterError("Lighting request unclear. No changes made.")
        scene = intent if intent in SCENES else None
        return self._validate_plan({
            "mode": SCENES.get(intent, intent), "scene_id": scene,
            "acknowledgement": f"Lighting selected: {intent.replace('_', ' ')}.",
            "confidence": 1.0 if parser == "rules" else 0.8,
        }, parser=parser)

    async def stage_for_arrival(
        self, plan: VibePlan, *, transcript: str, source: str,
    ) -> None:
        payload = {
            "plan": plan.to_dict(),
            "transcript": transcript,
            "source": source,
            "staged_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        async with self._arrival_lock:
            await self._save_setting(PENDING_ARRIVAL_VIBE_KEY, payload)

    async def apply_pending_arrival(self, *, source: str) -> Optional[dict[str, Any]]:
        # One consumer at a time. Completion cannot erase a newer staged request.
        async with self._arrival_lock:
            pending = await self._load_setting(PENDING_ARRIVAL_VIBE_KEY)
            if not isinstance(pending, dict) or not pending:
                return None
            plan_data = pending.get("plan")
            if not isinstance(plan_data, dict):
                await self._save_setting(PENDING_ARRIVAL_VIBE_KEY, {})
                return None

            intent = local_intent(str(pending.get("transcript") or ""))
            plan = self._validate_plan(plan_data, parser="pending")
            if (intent == "hold" or (intent and intent != (plan.scene_id or plan.mode))
                    or (not intent and (plan.scene_id or plan.mode not in MODES))):
                raise VibeRouterError("Pending lighting request needs confirmation")
            applied = await self.apply_plan(plan, source=source)
            if applied:
                await self._save_setting(PENDING_ARRIVAL_VIBE_KEY, {})
        await self._log_request(
            transcript=str(pending.get("transcript") or ""),
            source=source,
            plan=plan,
            applied=applied,
            staged=False,
            cache_hit=False,
            cost_usd=0.0,
            latency_ms=None,
        )
        return {"status": "ok" if applied else "not_applied", "applied": applied, "plan": plan.to_dict()}

    async def apply_plan(self, plan: VibePlan, *, source: str) -> bool:
        """Apply mode first, then optional scene so the scene remains visible."""
        automation = getattr(self._app_state, "automation", None)
        if automation is None:
            raise VibeRouterError("Automation engine not initialized")

        hue = getattr(self._app_state, "hue", None)
        if plan.scene_id and (not hue or not getattr(hue, "connected", False)):
            raise VibeRouterError("Hue bridge not connected")
        apply_source = _user_apply_source(source)
        if await automation.set_manual_override(plan.mode, source=apply_source) is not True:
            return False
        if not plan.scene_id:
            return True
        owner = getattr(automation, "_mode_transition_revision", None)

        preset = SCENE_PRESETS[plan.scene_id]
        effect_manager = getattr(self._app_state, "effect_manager", None)
        ws_manager = getattr(self._app_state, "ws_manager", None)

        success = await _activate_scene_safely(
            automation,
            effect_manager,
            preset["lights"],
            _curated_effect_target(preset.get("effect")),
        )
        if not success:
            raise VibeRouterError(
                "Scene transition aborted: safe effect release not established"
            )

        if getattr(automation, "_mode_transition_revision", None) != owner:
            return False
        for light_id in preset["lights"]:
            automation.mark_light_manual(
                str(light_id), preset["lights"][light_id],
            )

        await automation.persist_manual_light_ownership()

        if ws_manager is not None:
            lights = await hue.get_all_lights()
            for light in lights:
                await ws_manager.broadcast("light_update", light)

        event_logger = getattr(self._app_state, "event_logger", None)
        if event_logger is not None:
            await event_logger.log_scene_activation(
                scene_id=plan.scene_id,
                scene_name=preset.get("display_name"),
                source=apply_source,
                mode_at_time=getattr(automation, "current_mode", None),
            )
        return True

    async def _reserve_request(self) -> None:
        # A single backend owns the router. Persist a conservative millidollar
        # per attempt before sending, including timeouts, refusals and failed applies.
        ledger = await self._load_setting(RESERVATIONS_KEY) or {}
        now = datetime.now(timezone.utc)
        day, month = now.date().isoformat(), now.strftime("%Y-%m")
        daily = ledger.get("daily", 0) if ledger.get("day") == day else 0
        monthly = ledger.get("monthly", 0) if ledger.get("month") == month else 0
        if any(type(n) is not int or n < 0 for n in (daily, monthly)):
            raise VibeRouterError("Invalid lighting request budget")
        cap = await self._daily_cap_usd()
        spent = max(daily / 1000, await self._daily_spend_usd())
        if spent + 0.001 > cap + 1e-12 or monthly >= 5000:
            raise VibeRouterError("Lighting request budget reached")
        await self._save_setting(RESERVATIONS_KEY, {
            "day": day, "daily": daily + 1, "month": month, "monthly": monthly + 1,
        })

    async def _parse_with_openai(self, transcript: str) -> tuple[VibePlan, float]:
        if not self._openai_api_key:
            raise VibeRouterError("No local match. OPENAI_API_KEY is not configured.")
        await self._reserve_request()
        try:
            async with asyncio.timeout(10), httpx.AsyncClient(timeout=8.0) as client:
                response = await client.post(
                    "https://api.openai.com/v1/responses",
                    headers={"Authorization": f"Bearer {self._openai_api_key}"},
                    json=request_body(transcript),
                )
            response.raise_for_status()
            intent, cost = read_response(response.json())
        except (httpx.HTTPError, TimeoutError, KeyError, TypeError, ValueError, AttributeError):
            raise VibeRouterError("Lighting interpretation unavailable. No changes made.") from None
        return self._intent_plan(intent, "openai"), cost

    def _validate_plan(self, data: dict[str, Any], *, parser: str) -> VibePlan:
        mode = str(data.get("mode") or "").strip()
        scene_id_raw = data.get("scene_id")
        scene_id = str(scene_id_raw).strip() if scene_id_raw else None
        acknowledgement = str(data.get("acknowledgement") or "Vibe command ready.").strip()
        try:
            confidence = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0

        if mode not in MODES and mode != "social":
            raise VibeRouterError(f"Invalid vibe mode: {mode!r}")
        if scene_id is not None and (scene_id not in SCENE_PRESETS or SCENES.get(scene_id) != mode):
            raise VibeRouterError(f"Invalid vibe scene_id: {scene_id!r}")
        return VibePlan(
            mode=mode,
            scene_id=scene_id,
            acknowledgement=acknowledgement[:200],
            confidence=max(0.0, min(1.0, confidence)),
            parser=parser,
        )

    async def _daily_cap_usd(self) -> float:
        stored = await self._load_setting(VIBE_DAILY_COST_CAP_KEY)
        if isinstance(stored, dict):
            value = stored.get("usd", DEFAULT_DAILY_COST_CAP_USD)
        else:
            value = stored if stored is not None else DEFAULT_DAILY_COST_CAP_USD
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return DEFAULT_DAILY_COST_CAP_USD

    async def _daily_spend_usd(self) -> float:
        today = datetime.now(timezone.utc).date()
        async with self._session_factory() as session:
            result = await session.execute(
                select(func.coalesce(func.sum(VibeRequest.cost_usd), 0.0))
                .where(func.date(VibeRequest.timestamp) == today.isoformat())
            )
            return float(result.scalar_one() or 0.0)

    async def _log_request(
        self,
        *,
        transcript: str,
        source: str,
        plan: VibePlan,
        applied: bool,
        staged: bool,
        cache_hit: bool,
        cost_usd: float,
        latency_ms: Optional[float],
    ) -> None:
        response = plan.to_dict()
        response["staged"] = staged
        async with self._session_factory() as session:
            session.add(VibeRequest(
                transcript=transcript[:500],
                response=response,
                applied=applied,
                cache_hit=cache_hit,
                cost_usd=cost_usd,
                latency_ms=latency_ms,
                source=source[:50],
            ))
            await session.commit()

    async def _notify(self, *, title: str, body: str, kind: str) -> None:
        notifier = getattr(self._app_state, "notifier", None)
        if notifier is None:
            return
        try:
            await notifier.emit_alert(title=title, body=body, kind=kind, force=False)
        except Exception:
            logger.warning("Vibe notification failed", exc_info=True)


def _clean_transcript(value: str) -> str:
    return " ".join(str(value or "").strip().split())


def _normalize(value: str) -> str:
    return _clean_transcript(value).lower()


def _user_apply_source(source: str) -> str:
    """Make user-origin commands pass AutomationEngine's DND/user gates."""
    cleaned = (source or "vibe").strip() or "vibe"
    if cleaned.startswith(("api:", "alexa:", "guest", "rule_suggestion_accept:")):
        return cleaned[:50]
    return f"api:{cleaned}"[:50]
