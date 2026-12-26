"""
Shared test fixtures for Home Hub backend tests.

Provides mock Hue/Sonos/WebSocket services and an in-memory SQLite engine
so tests never touch real hardware or the production database.
"""
from typing import Any, Optional

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from backend.models import Base


# ---------------------------------------------------------------------------
# In-memory database
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def empty_sqlite_schema():
    """Build the schema once per worker, before any test can insert rows."""
    template = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(template)
        with template.connect() as conn:
            return "\n".join(conn.connection.driver_connection.iterdump())
    finally:
        template.dispose()


@pytest.fixture
async def db_engine(empty_sqlite_schema):
    """Only the SQL text is shared. Every test owns a new database and connection."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.connect() as conn:
            raw = await conn.get_raw_connection()
            cursor = await raw.driver_connection.executescript(empty_sqlite_schema)
            await cursor.close()
        yield engine
    finally:
        await engine.dispose()


@pytest.fixture
async def db_session(db_engine):
    """Provide a transactional async session that rolls back after each test."""
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
        await session.rollback()


# ---------------------------------------------------------------------------
# Mock services
# ---------------------------------------------------------------------------

@pytest.fixture
def provider_delays(monkeypatch):
    """Yield instead of pacing synthetic Last.fm and iTunes responses."""
    import asyncio
    from types import SimpleNamespace

    from backend.services import recommendation_service

    delays = []

    async def sleep(delay, result=None):
        if delay in (0.2, 0.5):
            delays.append(delay)
            delay = 0
        return await asyncio.sleep(delay, result)

    # Scope the replacement to this service. Keep real deadlines, cancellation
    # and scheduling in the callers and the rest of the event loop.
    local_asyncio = SimpleNamespace(**vars(asyncio))
    local_asyncio.sleep = sleep
    monkeypatch.setattr(recommendation_service, "asyncio", local_asyncio)
    return delays


class MockHueService:
    """Minimal mock for HueService — no bridge calls."""

    def __init__(self) -> None:
        self.connected = True
        self._lights: dict[str, dict] = {
            "1": {"id": "1", "name": "Living Room", "on": True, "bri": 200, "hue": 8000, "sat": 140, "reachable": True},
            "2": {"id": "2", "name": "Bedroom", "on": True, "bri": 150, "hue": 8000, "sat": 140, "reachable": True},
            "3": {"id": "3", "name": "Kitchen Front", "on": True, "bri": 200, "hue": 8000, "sat": 140, "reachable": True},
            "4": {"id": "4", "name": "Kitchen Back", "on": False, "bri": 0, "hue": 0, "sat": 0, "reachable": True},
            "5": {"id": "5", "name": "Bedroom Accent", "on": True, "bri": 75, "hue": 45000, "sat": 180, "reachable": True},
            "6": {"id": "6", "name": "Plant Wash", "on": True, "bri": 185, "hue": 44000, "sat": 165, "reachable": True},
        }

    async def get_all_lights(self) -> list[dict]:
        return list(self._lights.values())

    async def get_light(self, light_id: str) -> Optional[dict]:
        return self._lights.get(str(light_id))

    async def set_light(self, light_id: str, state: dict) -> bool:
        lid = str(light_id)
        if lid in self._lights:
            self._lights[lid].update(state)
            return True
        return False

    async def set_all_lights(self, state: dict) -> bool:
        for lid in self._lights:
            self._lights[lid].update(state)
        return True


class MockHueV2Service:
    """Minimal mock for HueV2Service."""

    def __init__(self) -> None:
        self.connected = True
        self.mapped_light_ids = ["1", "2", "3", "4", "5", "6"]

    async def activate_scene(self, scene_id: str) -> bool:
        return True

    async def activate_effect(self, effect_name: str, light_ids: Optional[list] = None) -> bool:
        return True

    async def stop_effect(self, v1_light_id: str) -> bool:
        return True

    async def stop_effect_all(self) -> bool:
        return True

    async def set_effect_all(self, effect_name: str) -> bool:
        return True

    async def set_effect(self, effect_name: str, v1_light_id: str) -> bool:
        return True


@pytest.fixture
def fast_simulated_sonos_poll(monkeypatch):
    """The simulated speaker advances on each position read, regardless of elapsed time."""
    # Share a single patch across all concurrent verifications in this test.
    monkeypatch.setattr("backend.services.sonos_service.ASSISTED_START_POLL_SECONDS", 0.001)


class MockSonosService:
    """Minimal mock for SonosService."""

    def __init__(self) -> None:
        self.connected = True
        self._state = {
            "state": "PAUSED_PLAYBACK",
            "track": "",
            "artist": "",
            "album": "",
            "art_url": "",
            "volume": 20,
            "mute": False,
        }

    async def get_status(self) -> dict:
        return self._state.copy()

    async def play(self) -> bool:
        self._state["state"] = "PLAYING"
        return True

    async def pause(self) -> bool:
        self._state["state"] = "PAUSED_PLAYBACK"
        return True

    async def set_volume(self, volume: int) -> bool:
        self._state["volume"] = max(0, min(100, volume))
        return True

    async def get_favorites(self) -> list[dict]:
        return [{"title": "Lo-Fi Beats", "uri": "x-rincon:fake"}]

    async def play_favorite(self, title: str) -> bool:
        self._state["state"] = "PLAYING"
        self._state["track"] = title
        return True


class MockWebSocketManager:
    """Captures broadcast calls for assertion."""

    def __init__(self) -> None:
        self.broadcasts: list[tuple[str, Any]] = []

    async def broadcast(self, msg_type: str, data: Any) -> None:
        self.broadcasts.append((msg_type, data))

    @property
    def client_count(self) -> int:
        return 0


@pytest.fixture
def mock_hue():
    return MockHueService()


@pytest.fixture
def mock_hue_v2():
    return MockHueV2Service()


@pytest.fixture
def mock_sonos():
    return MockSonosService()


@pytest.fixture
def mock_ws():
    return MockWebSocketManager()


# ---------------------------------------------------------------------------
# ML test helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_model_manager(tmp_path):
    """A ModelManager rooted at a temp directory.

    Prevents ML tests from writing into real data/models/.
    """
    from backend.services.ml.model_manager import ModelManager
    return ModelManager(data_dir=tmp_path)


@pytest.fixture
async def ml_db(monkeypatch):
    """In-memory SQLite engine + patches every ML service's async_session.

    Use this fixture for any test that exercises code which calls
    async_session() directly. Yields the session_factory so the test can
    seed rows.

    Patched modules: feature_builder, lighting_learner, music_bandit,
    behavioral_predictor, ml_logger, event_logger. Tests that touch other
    modules can extend the patch list locally.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False,
    )

    for mod in (
        "backend.services.ml.feature_builder",
        "backend.services.ml.lighting_learner",
        "backend.services.ml.music_bandit",
        "backend.services.ml.behavioral_predictor",
        "backend.services.ml.ml_logger",
        "backend.services.event_logger",
    ):
        monkeypatch.setattr(f"{mod}.async_session", session_factory)

    yield session_factory
    await engine.dispose()


def _install_offline_lifespan_adapters(monkeypatch):
    """Opt-in external adapter doubles for real application lifespan tests.

    This fixture runs after collection: it does not isolate import-time config,
    logging, or database bindings. Run collection only in an isolated process.
    """
    import httpx

    from backend.services.gameday_service import SCHEDULE_URL
    from backend.services.hue_service import HueService
    from backend.services.hue_v2_service import HueV2Service
    from backend.services.sonos_service import SonosService

    async def disconnected(*args, **kwargs):
        return None

    async def offline_async_request(self, request):
        if request.method == "GET" and str(request.url.copy_with(query=None)) == SCHEDULE_URL:
            # Exercise the real schedule parser and provider-success bookkeeping.
            return httpx.Response(200, json={"events": []}, request=request)
        raise httpx.ConnectError("lifespan test is offline", request=request)

    def offline_sync_request(self, request):
        raise httpx.ConnectError("lifespan test is offline", request=request)

    monkeypatch.setattr(HueService, "connect", disconnected)
    monkeypatch.setattr(HueV2Service, "connect", disconnected)
    monkeypatch.setattr(SonosService, "discover", disconnected)
    # Mock only real HTTP transports. Starlette's in-process TestClient uses
    # its own transport and must still run /health through the ASGI app.
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", offline_async_request)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline_sync_request)


@pytest.fixture
def offline_lifespan_adapters(monkeypatch):
    """Function-scoped adapter isolation for explicitly selected tests."""
    _install_offline_lifespan_adapters(monkeypatch)


@pytest.fixture(scope="module")
def offline_module_lifespan_adapters():
    """Hold the same adapter doubles through a module client's shutdown."""
    with pytest.MonkeyPatch.context() as patcher:
        _install_offline_lifespan_adapters(patcher)
        yield


@pytest.fixture
def offline_connected_hue_reader(client):
    """Supply a separate, read-only synthetic bridge for successful GETs.

    Keep the bootstrapped Hue instance disconnected: no poll loop or
    automation writer is attached to this route-only reader.
    """
    from types import SimpleNamespace

    from backend.services.hue_service import HueService

    reader = HueService(bridge_ip="127.0.0.1", username="offline-test")
    reader._bridge = SimpleNamespace(get_api=lambda: {
        "lights": {
            "1": {
                "name": "Synthetic test light",
                "state": {"on": True, "bri": 120, "hue": 8000, "sat": 140, "reachable": True},
            },
        },
    })
    reader._connected = True
    state = client.app.state
    original = state.hue
    # Starlette State stores dynamic attributes outside its instance __dict__.
    # Restore the exact bootstrapped service explicitly after every request test.
    state.hue = reader
    try:
        yield
    finally:
        state.hue = original
        assert state.hue is original
