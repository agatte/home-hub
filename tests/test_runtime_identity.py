"""Execute source contracts without importing config, secrets, or hardware services."""

import ast
import asyncio
import logging
import re
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
SHA = "abcdef0123456789" * 2 + "abcdef01"


def source_functions(path, names, namespace):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    nodes = [node for node in tree.body
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(ROOT / path), "exec"), namespace)
    return namespace


def bootstrap():
    return source_functions("backend/bootstrap.py", ["_capture_build_identity", "lifespan"], {
        "re": re, "subprocess": SimpleNamespace(run=Mock(), SubprocessError=subprocess.SubprocessError),
        "uuid": uuid, "PROJECT_ROOT": ROOT, "FastAPI": FastAPI,
        "asynccontextmanager": asynccontextmanager, "app_logger": logging.getLogger(__name__),
        "init_db": AsyncMock(side_effect=RuntimeError("fixture startup stop")),
    })


def test_capture_full_and_git_compatible_short_from_same_commit():
    ns = bootstrap()
    run = ns["subprocess"].run
    run.side_effect = [SimpleNamespace(stdout=SHA + "\n"), SimpleNamespace(stdout=SHA[:9] + "\n")]
    assert ns["_capture_build_identity"]() == (SHA[:9], SHA)
    assert [c.args[0] for c in run.call_args_list] == [
        ["git", "rev-parse", "HEAD^{commit}"], ["git", "rev-parse", "--short", SHA]]
    for call in run.call_args_list:
        assert call.kwargs == dict(cwd=ROOT, capture_output=True, text=True, timeout=2, check=True)


@pytest.mark.parametrize("bad", ["", "unknown", SHA.upper(), SHA[:8], SHA + "\nextra", "g" * 40])
def test_invalid_git_never_invents_full_sha(bad):
    ns = bootstrap()
    ns["subprocess"].run.return_value = SimpleNamespace(stdout=bad)
    short, full = ns["_capture_build_identity"]()
    assert full is None
    assert re.fullmatch("[0-9a-f]{8}", short)
    assert ns["subprocess"].run.call_count == 1


@pytest.mark.parametrize("failure", [FileNotFoundError(), OSError(),
                                    subprocess.TimeoutExpired("git", 2),
                                    subprocess.CalledProcessError(1, "git")])
def test_git_missing_failure_timeout(failure):
    ns = bootstrap()
    ns["subprocess"].run.side_effect = failure
    short, full = ns["_capture_build_identity"]()
    assert full is None and re.fullmatch("[0-9a-f]{8}", short)


@pytest.mark.parametrize("short", ["bad", "f" * 8, "", SHA.upper()])
def test_invalid_abbreviation_retains_known_full_sha(short):
    ns = bootstrap()
    ns["subprocess"].run.side_effect = [SimpleNamespace(stdout=SHA), SimpleNamespace(stdout=short)]
    result, full = ns["_capture_build_identity"]()
    assert full == SHA and re.fullmatch("[0-9a-f]{8}", result)


def test_startup_assignment_is_stable_after_checkout_change(monkeypatch):
    ns = bootstrap()
    run = ns["subprocess"].run
    run.side_effect = [SimpleNamespace(stdout=SHA), SimpleNamespace(stdout=SHA[:7])]
    app = FastAPI()

    async def start():
        with pytest.raises(RuntimeError, match="fixture startup stop"):
            async with ns["lifespan"](app):
                pytest.fail("fixture must stop before service construction")

    asyncio.run(start())
    assert app.state.build_sha == SHA and app.state.build_id == SHA[:7]
    run.side_effect = AssertionError("health must not reobserve changed checkout")
    client = health_client(monkeypatch, app)
    assert client.get("/health").json()["build_sha"] == SHA
    assert client.get("/health").json()["build_id"] == SHA[:7]
    assert run.call_count == 2


def health_client(monkeypatch, app=None):
    app = app or FastAPI()
    # Fixed offline dependencies for the two imports inside the real health handler.
    for name, attribute in (("routines", "load_setting"), ("automation", "get_agent_health")):
        module = ModuleType("backend.api.routes." + name)
        setattr(module, attribute, AsyncMock(return_value={}))
        monkeypatch.setitem(sys.modules, module.__name__, module)
    router = __import__("fastapi", fromlist=["APIRouter"]).APIRouter()
    source_functions("backend/api/routes/health.py", ["health_check", "ping"], {
        "router": router, "Request": Request, "datetime": datetime, "timezone": timezone,
        "_ML_PREDICTORS": (), "run_in_threadpool": AsyncMock(side_effect=lambda fn: fn()),
        "backup_replica_status": lambda: {"status": "not_configured"},
    })
    app.include_router(router)
    return TestClient(app)


@pytest.mark.parametrize("sha", [None, SHA])
def test_internal_health_projection_and_public_ping(monkeypatch, sha):
    app = FastAPI()
    if sha is not None:
        app.state.build_sha = sha
    client = health_client(monkeypatch, app)
    response = client.get("/health")
    assert response.status_code == 200 and response.json()["build_sha"] == sha
    assert client.get("/api/ping").json() == {"ok": True}
    app.state.heartbeats = SimpleNamespace(snapshot=lambda: [{"name": "fixture", "stale": True}])
    response = client.get("/health")
    assert response.status_code == 200 and response.json()["status"] == "degraded"
    assert client.get("/api/ping").json() == {"ok": True}

@pytest.mark.parametrize("stage", ["full", "short"])
def test_git_decode_error_uses_safe_fallback(stage):
    ns = bootstrap()
    run = ns["subprocess"].run
    failure = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid byte")
    run.side_effect = (
        [failure] if stage == "full"
        else [SimpleNamespace(stdout=SHA + "\n"), failure]
    )
    short, full = ns["_capture_build_identity"]()
    assert full == (None if stage == "full" else SHA)
    assert re.fullmatch("[0-9a-f]{8}", short)
    assert run.call_count == (1 if stage == "full" else 2)
