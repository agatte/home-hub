"""The same saved scene must survive either supported SQLite layout."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.api.routes import scenes
from backend.api.schemas.lights import CustomSceneCreate
from backend.models import Scene


@pytest.fixture(params=["new", "appended"])
async def scene_store(request, monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            if request.param == "new":
                await connection.run_sync(Scene.__table__.create)
            else:
                # Before category and effect were added, created_at came fourth.
                await connection.exec_driver_sql(
                    "CREATE TABLE scenes (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL,"
                    " light_states JSON NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)"
                )
                await connection.exec_driver_sql("ALTER TABLE scenes ADD COLUMN category TEXT DEFAULT 'custom'")
                await connection.exec_driver_sql("ALTER TABLE scenes ADD COLUMN effect TEXT")
        sessions = async_sessionmaker(engine)
        monkeypatch.setattr(scenes, "async_session", sessions)
        yield sessions
    finally:
        await engine.dispose()


async def test_scene_create_and_edit_preserve_metadata_on_both_lists(scene_store):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    body = CustomSceneCreate(name="Reading", light_states={"3": {"on": True, "bri": 150}})
    result = await scenes.create_custom_scene(body, request)
    scene_id = result["id"]
    assert result == {"status": "ok", "id": scene_id, "name": body.name}
    async with scene_store() as session:
        created_at = await session.scalar(select(Scene.created_at).where(Scene.id == scene_id))
        assert created_at is not None

    revised = CustomSceneCreate(
        name="Evening", category="calm", effect="candle",
        light_states={"4": {"on": True, "bri": 179, "ct": 405}},
    )
    for saved in (body, revised):
        if saved is revised:
            await scenes.update_custom_scene(scene_id, revised, request)
        shared = dict(name=saved.name, category=saved.category, effect=saved.effect, source="custom")
        custom = await scenes.list_custom_scenes(request)
        assert custom["scenes"] == [dict(shared, id=scene_id, light_states=saved.light_states)]
        catalog = await scenes.list_scenes(request)
        assert [item for item in catalog["scenes"] if item["source"] == "custom"] == [
            dict(shared, id=f"custom_{scene_id}", display_name=saved.name, lights=saved.light_states),
        ]
