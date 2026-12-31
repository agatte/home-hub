"""
Scheduled routine endpoints — morning routine and future automations.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Callable, Coroutine

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from backend.api.auth import require_owner_or_explicit_key
from backend.database import async_session
from backend.models import AppSetting

logger = logging.getLogger("home_hub.routines")

router = APIRouter(prefix="/api/routines", tags=["routines"])

MORNING_CONFIG_KEY = "morning_routine_config"


# ---------------------------------------------------------------------------
# Generic settings helpers (reusable for any AppSetting key)
# ---------------------------------------------------------------------------

async def load_setting(key: str) -> dict:
    """Load a setting from app_settings table, returns {} if not found."""
    async with async_session() as session:
        result = await session.execute(
            select(AppSetting).where(AppSetting.key == key)
        )
        setting = result.scalar_one_or_none()

    if setting:
        return setting.value
    return {}


async def save_setting(key: str, value: dict) -> None:
    """Upsert a setting in app_settings table."""
    async with async_session() as session:
        result = await session.execute(
            select(AppSetting).where(AppSetting.key == key)
        )
        setting = result.scalar_one_or_none()

        if setting:
            setting.value = value
            setting.updated_at = datetime.now(timezone.utc)
        else:
            session.add(AppSetting(key=key, value=value))

        await session.commit()


# Backward-compatible aliases
async def load_morning_config() -> dict:
    """Load persisted morning routine config from database."""
    return await load_setting(MORNING_CONFIG_KEY)


class RoutineConfig(BaseModel):
    """Update just the edited fields. A new time requires both components."""

    hour: int = Field(default=6, ge=0, le=23)
    minute: int = Field(default=40, ge=0, le=59)
    enabled: bool = Field(default=True)
    volume: int = Field(default=40, ge=0, le=100)

    @model_validator(mode="after")
    def check_time(self):
        fields = self.model_fields_set
        if not fields or ("hour" in fields) != ("minute" in fields):
            raise ValueError("Supply hour and minute together, a volume or an enabled state")
        return self


async def save_and_publish(save: Coroutine, publish: Callable[[], None]) -> None:
    """Finish a started save and publish under the caller's lock, even on disconnect."""
    pending = asyncio.create_task(save)
    cancelled = False
    while not pending.done():
        try:
            await asyncio.shield(pending)
        except asyncio.CancelledError:
            cancelled = True
    pending.result()
    publish()
    if cancelled:
        raise asyncio.CancelledError


@router.get("")
async def list_routines(request: Request) -> dict:
    """List all scheduled routines with their status."""
    scheduler = getattr(request.app.state, "scheduler", None)
    if not scheduler:
        return {"routines": []}

    morning = getattr(request.app.state, "morning_routine", None)
    if not morning:
        return {"routines": scheduler.get_tasks()}

    # A timed-out save can still publish. Report the switch, time and volume
    # together after that save has either committed or failed.
    async with morning.schedule_lock:
        tasks = scheduler.get_tasks()
        for task in tasks:
            if task["name"] == "morning_routine":
                task["volume"] = morning._morning_volume
        return {"routines": tasks}


@router.post("/morning/test", dependencies=[Depends(require_owner_or_explicit_key)])
async def test_morning_routine(request: Request) -> dict:
    """Trigger the morning routine immediately for testing."""
    morning = getattr(request.app.state, "morning_routine", None)
    if not morning:
        raise HTTPException(
            status_code=503,
            detail="Morning routine service not initialized",
        )

    success = await morning.execute()
    return {
        "status": "ok" if success else "partial_failure",
        "message": "Morning routine executed" if success else "Routine had errors",
    }


async def _save_morning(request: Request, config: RoutineConfig | None) -> dict:
    """Serialize toggles and settings edits, publishing only committed changes."""
    scheduler = getattr(request.app.state, "scheduler", None)
    morning = getattr(request.app.state, "morning_routine", None)
    if not scheduler or not morning:
        raise HTTPException(status_code=503, detail="Scheduler or morning routine not initialized")

    async with morning.schedule_lock:
        wake = morning.wake_job
        values = {
            "hour": wake.hour, "minute": wake.minute,
            "enabled": wake.enabled, "volume": morning._morning_volume,
        }
        if config is None:
            values["enabled"] = not wake.enabled
        else:
            values.update(config.model_dump(exclude_unset=True))
        await save_and_publish(
            save_setting(MORNING_CONFIG_KEY, values),
            lambda: morning.configure_schedule(scheduler, **values),
        )
        return values


# A partial edit from a newer dashboard must fail closed against older
# servers whose PUT fills omitted fields with defaults.
@router.post("/morning/config", dependencies=[Depends(require_owner_or_explicit_key)])
@router.put("/morning/config", dependencies=[Depends(require_owner_or_explicit_key)])
async def update_morning_config(config: RoutineConfig, request: Request) -> dict:
    """Update morning routine schedule and settings."""
    saved = await _save_morning(request, config)
    jobs = request.app.state.scheduler.get_tasks()
    wake = next(task for task in jobs if task["name"] == "morning_routine")
    return {"status": "ok", "config": saved, "routine": wake}


@router.post("/morning/toggle", dependencies=[Depends(require_owner_or_explicit_key)])
async def toggle_morning_routine(request: Request) -> dict:
    """Keep the existing toggle for clients that do not send a desired value."""
    config = await _save_morning(request, None)
    return {"status": "ok", "enabled": config["enabled"]}
