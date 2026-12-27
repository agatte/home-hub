"""Failed and overlapping mode edits must preserve confirmed settings."""

import asyncio
from types import SimpleNamespace

import pytest

from backend.api.routes import automation
from backend.api.schemas.automation import ModeBrightnessConfig, ModeVolumeCurvesConfig


@pytest.mark.asyncio
async def test_failed_brightness_save_does_not_change_the_next_edit(monkeypatch):
    initial = ModeBrightnessConfig(gaming=1.2).model_dump()
    stored = initial.copy()
    engine = SimpleNamespace(mode_brightness=initial.copy())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(automation=engine)))
    applied = []

    def apply(values):
        applied.append(values)
        engine.mode_brightness = values.copy()

    async def save(key, values):
        assert key == automation.BRIGHTNESS_CONFIG_KEY
        if values["gaming"] == 1.4:
            raise RuntimeError("commit failed")
        stored.update(values)

    engine.update_mode_brightness = apply
    monkeypatch.setattr(automation, "save_setting", save)
    with pytest.raises(RuntimeError, match="commit failed"):
        await automation.update_mode_brightness(ModeBrightnessConfig(gaming=1.4), request)
    assert not applied
    assert await automation.get_mode_brightness(request) == stored == initial

    next_edit = {**await automation.get_mode_brightness(request), "working": 1.15}
    result = await automation.update_mode_brightness(ModeBrightnessConfig(**next_edit), request)
    assert result == {"status": "ok"}
    assert applied == [stored]
    assert stored == engine.mode_brightness == {**initial, "working": 1.15}


@pytest.mark.asyncio
async def test_disconnect_after_commit_keeps_brightness_edits_and_reads_in_order(monkeypatch):
    monkeypatch.setattr(automation, "_brightness_lock", asyncio.Lock())
    committed, release = asyncio.Event(), asyncio.Event()
    stored, applied = [], []
    engine = SimpleNamespace(mode_brightness=ModeBrightnessConfig().model_dump())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(automation=engine)))

    def apply(values):
        applied.append(values)
        engine.mode_brightness = values.copy()

    async def save(key, values):
        stored.append(values)
        if len(stored) == 1:
            committed.set()
            await release.wait()

    engine.update_mode_brightness = apply
    monkeypatch.setattr(automation, "save_setting", save)
    first = ModeBrightnessConfig(gaming=1.4)
    second = ModeBrightnessConfig(gaming=1.4, working=1.15)
    writing = asyncio.create_task(automation.update_mode_brightness(first, request))
    await asyncio.wait_for(committed.wait(), 1)
    writing.cancel()
    reading = asyncio.create_task(automation.get_mode_brightness(request))
    following = asyncio.create_task(automation.update_mode_brightness(second, request))
    await asyncio.sleep(0)
    paused = not reading.done() and not following.done() and len(stored) == 1
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await writing
    seen, result = await asyncio.gather(reading, following)
    assert paused
    assert seen == first.model_dump()
    assert result == {"status": "ok"}
    assert applied == stored == [first.model_dump(), second.model_dump()]
    assert engine.mode_brightness == stored[-1]


@pytest.mark.asyncio
async def test_overlapping_volume_edits_preserve_both_curves(monkeypatch):
    monkeypatch.setattr(automation, "_volume_lock", asyncio.Lock())
    started, release = asyncio.Event(), asyncio.Event()
    stored = {}
    request = SimpleNamespace(headers={})

    async def load(key):
        return stored.copy()

    async def save(key, values):
        if "working" not in values:
            started.set()
            await release.wait()
        stored.clear()
        stored.update(values)

    monkeypatch.setattr(automation, "load_setting", load)
    monkeypatch.setattr(automation, "save_setting", save)
    gaming = dict(day=30, evening=20, night=10, fade_duration_s=2)
    working = {**gaming, "day": 15}
    a = asyncio.create_task(automation.update_mode_volume(ModeVolumeCurvesConfig(gaming=gaming), request))
    await asyncio.wait_for(started.wait(), 1)
    b = asyncio.create_task(automation.update_mode_volume(ModeVolumeCurvesConfig(working=working), request))
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(a, b)
    assert [r["status"] for r in results] == ["ok", "ok"]
    assert stored == {"gaming": gaming, "working": working}
