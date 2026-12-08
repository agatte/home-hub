"""Exercise the checked-in launcher with no real settings, app, or listeners."""

import importlib.abc
import importlib.machinery
import os
import runpy
import select
import socket
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import uvicorn
from uvicorn._subprocess import get_subprocess

import backend
from backend import worker_admission

ROOT = Path(__file__).resolve().parents[1]
FLAG = "--worker-admission-candidate"


def forbid_network(*args, **kwargs):
    pytest.fail("A real network endpoint was attempted")


class ReloadWorkerDouble:
    """Spawnable serving boundary, with Uvicorn's real child entry and Config.load."""

    def __init__(self, config):
        self.config = config
        self.started = False
        self.root = None

    def run(self, sockets=None):
        assert sockets == ["fixture socket"]
        events = []
        descriptors = []
        acquire_writer = worker_admission._acquire_writer
        validate = worker_admission._require_ordinary_home

        def acquire():
            if sys.platform == "linux":
                fd = acquire_writer()
            else:
                fd = os.open(self.root / "synthetic.lock", os.O_CREAT | os.O_RDWR, 0o600)
            descriptors.append(fd)
            events.append("acquire")
            return fd

        def require_home():
            os.fstat(descriptors[0])
            events.append("validate")
            validate()

        def import_app(name):
            assert name == "backend.main"
            os.fstat(descriptors[0])
            events.append("import")

            async def app(scope, receive, send):
                raise AssertionError("No traffic expected")

            return SimpleNamespace(app=app)

        with pytest.MonkeyPatch.context() as patch:
            for module in ("backend.config", "backend.main", "backend.bootstrap", "backend.database"):
                patch.setitem(sys.modules, module, None)
            for operation in ("bind", "listen", "connect", "connect_ex"):
                patch.setattr(socket.socket, operation, forbid_network)
            patch.setattr(Path, "home", lambda: self.root)
            patch.setattr(worker_admission, "DATA_DIR", self.root)
            patch.setattr(worker_admission, "_acquire_writer", acquire)
            patch.setattr(worker_admission, "_require_ordinary_home", require_home)
            patch.setattr(worker_admission, "import_module", import_app)
            try:
                self.config.load()
                assert not os.get_inheritable(descriptors[0])
                os.fstat(descriptors[0])
                events.append("bootstrap")
            except SystemExit as exc:
                events.append(str(exc))
                with pytest.raises(OSError):
                    os.fstat(descriptors[0])
            finally:
                (self.root / f"worker-{os.getpid()}.txt").write_text(
                    "\n".join(events), encoding="ascii",
                )


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    assert Path(worker_admission.__file__).resolve() == ROOT / "backend/worker_admission.py"
    monkeypatch.delitem(sys.modules, "backend.main", raising=False)
    monkeypatch.setattr(backend, "main", None, raising=False)
    for name in ("bootstrap", "database"):
        monkeypatch.setitem(sys.modules, f"backend.{name}", None)
        monkeypatch.setattr(backend, name, None, raising=False)
    events = []
    descriptors = []
    settings = SimpleNamespace(
        APP_ENV="production", LOG_LEVEL="INFO", HOME_HUB_SERVER_TLS_CERTFILE=None,
        HOME_HUB_SERVER_TLS_KEYFILE=None, HOME_HUB_SERVER_TLS_HOST="127.0.0.1",
        HOME_HUB_SERVER_TLS_PORT=8443,
    )
    config_double = SimpleNamespace(settings=settings)
    monkeypatch.setitem(sys.modules, "backend.config", config_double)
    monkeypatch.setattr(backend, "config", config_double, raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
    lock = tmp_path / "synthetic.lock"

    for operation in ("bind", "listen", "connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, operation, forbid_network)

    def acquire():
        fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        descriptors.append(fd)
        events.append("acquire")
        return fd

    def assert_open():
        if descriptors:
            os.fstat(descriptors[-1])
            assert not os.get_inheritable(descriptors[-1])

    validate = worker_admission._require_ordinary_home

    def validate_after_lock():
        assert events[-1] == "acquire"
        assert_open()
        events.append("validate")
        validate()

    class AppDouble(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "backend.main":
                return importlib.machinery.ModuleSpec(fullname, self)
            return None

        def create_module(self, spec):
            return None

        def exec_module(self, module):
            assert_open()
            events.append("import")

            async def app(scope, receive, send):
                pytest.fail("The synthetic app should not receive network traffic")

            module.app = app

    monkeypatch.setattr(sys, "meta_path", [AppDouble(), *sys.meta_path])
    monkeypatch.setattr(worker_admission, "_acquire_writer", acquire)
    monkeypatch.setattr(worker_admission, "_require_ordinary_home", validate_after_lock)

    def serve(server, sockets=None):
        events.append("worker")
        server.config.load()  # The real Uvicorn app resolution/factory call.
        assert_open()
        events.append("bootstrap")
        server.started = True
        if type(server) is not uvicorn.Server:
            server.servers = []
            server.lifespan = SimpleNamespace(state={})
            # Complete startup inline with the transport doubles, without an event loop.
            with pytest.raises(StopIteration):
                server.startup().send(None)

    monkeypatch.setattr(uvicorn.Server, "run", serve)
    try:
        yield SimpleNamespace(events=events, descriptors=descriptors, settings=settings,
                              root=tmp_path, assert_open=assert_open)
    finally:
        sys.modules.pop("backend.main", None)
        for fd in set(descriptors):
            try:
                os.close(fd)
            except OSError:
                pass


def launch(monkeypatch, *args, tls_context=None):
    monkeypatch.setattr(sys, "argv", ["run.py", *args])
    if tls_context is None:
        runpy.run_path(str(ROOT / "run.py"), run_name="__main__")
    else:
        namespace = runpy.run_path(str(ROOT / "run.py"))
        main = namespace["main"]
        monkeypatch.setitem(main.__globals__, "_tls_context", lambda: tls_context)
        main(worker_admission=FLAG in args)


@pytest.mark.parametrize("args", [(), (FLAG,)])
def test_manual_and_systemd_http(launcher, monkeypatch, args):
    unit = (ROOT / "deployment/home-hub.service").read_text(encoding="utf-8")
    assert "ExecStart=%h/home-hub/venv/bin/python run.py\n" in unit
    launch(monkeypatch, *args)
    admission = ["acquire", "validate"] if args else []
    assert launcher.events == ["worker", *admission, "import", "bootstrap"]
    launcher.assert_open()  # Also after the serving call returns.


def test_reload_dispatch_and_fresh_validation_in_spawned_workers(launcher, monkeypatch):
    launcher.settings.APP_ENV = "development"
    uvicorn_main = sys.modules["uvicorn.main"]
    marker = launcher.root / ".local/state/home-hub/travel-mode"
    marker.parent.mkdir(parents=True)
    workers = []

    def bind(config):
        assert config.should_reload and config.factory and config.workers == 1
        assert launcher.events == []
        launcher.events.append("parent")
        return "fixture socket"

    class ReloadDouble:
        def __init__(self, config, target, sockets):
            self.config = config
            self.target = target
            self.sockets = sockets
            self.target.__self__.root = launcher.root

        def spawn_and_wait(self):
            child = get_subprocess(self.config, self.target, self.sockets)
            child.start()
            try:
                child.join(timeout=15)
                assert child.exitcode == 0
                assert child.pid != os.getpid()
                workers.append(child.pid)
                trace = launcher.root / f"worker-{child.pid}.txt"
                return trace.read_text(encoding="ascii").splitlines()
            finally:
                if child.is_alive():
                    child.kill()
                    child.join(timeout=5)
                child.close()

        def run(self):
            assert self.spawn_and_wait() == ["acquire", "validate", "import", "bootstrap"]
            marker.touch()
            assert self.spawn_and_wait() == [
                "acquire", "validate", "Worker admission candidate refuses travel-mode",
            ]

    monkeypatch.setattr(uvicorn.Config, "bind_socket", bind)
    monkeypatch.setattr(uvicorn_main, "ChangeReload", ReloadDouble)
    monkeypatch.setattr(uvicorn_main, "Server", ReloadWorkerDouble)
    launch(monkeypatch, FLAG)
    assert launcher.events == ["parent"]
    assert launcher.descriptors == []
    assert len(set(workers)) == 2


def test_dual_transport_has_one_admission_and_one_loaded_app(launcher, monkeypatch):
    tls_context = object()

    async def http_startup(server, sockets=None):
        assert sockets is None
        assert not server.config.proxy_headers and server.config.workers == 1
        launcher.assert_open()
        launcher.events.append("http")

    async def create_tls(protocol, *, host, port, ssl, backlog):
        launcher.assert_open()
        assert (host, port, ssl) == ("127.0.0.1", 8443, tls_context)
        tls_config = protocol().config
        assert tls_config.is_ssl
        assert tls_config.loaded_app is server_ref[0].config.loaded_app
        launcher.events.append("tls")
        return object()

    server_ref = []
    serve = uvicorn.Server.run

    def run(server):
        server_ref.append(server)
        # Use a protocol double to prevent loop creation by the real HTTP protocol.
        server.config.http = SimpleNamespace
        serve(server)

    monkeypatch.setattr(uvicorn.Server, "startup", http_startup)
    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr("asyncio.get_running_loop", lambda: SimpleNamespace(create_server=create_tls))
    launch(monkeypatch, FLAG, tls_context=tls_context)
    assert launcher.events == ["worker", "acquire", "validate", "import", "bootstrap", "http", "tls"]
    launcher.assert_open()


@pytest.mark.parametrize("reason", ["travel-mode", "returning-home", "host state unavailable"])
def test_unsafe_host_state_refuses_before_import(launcher, monkeypatch, reason):
    state_dir = launcher.root / ".local/state/home-hub"
    state_dir.parent.mkdir(parents=True)
    if reason == "host state unavailable":
        state_dir.touch()
    else:
        state_dir.mkdir()
        (state_dir / reason).touch()
    with pytest.raises(SystemExit, match=reason):
        launch(monkeypatch, FLAG)
    assert launcher.events == ["worker", "acquire", "validate"]
    with pytest.raises(OSError):
        os.fstat(launcher.descriptors[0])


@pytest.mark.parametrize("error, reason", [(BlockingIOError, "busy"), (OSError, "unavailable")])
def test_lock_failure_refuses_before_state_read(launcher, monkeypatch, error, reason):
    def fail():
        raise error("fixture")

    monkeypatch.setattr(worker_admission, "_acquire_writer", fail)
    with pytest.raises(SystemExit, match=reason):
        launch(monkeypatch, FLAG)
    assert launcher.events == ["worker"]


def test_import_failure_keeps_admitted_descriptor(launcher, monkeypatch):
    def fail(name):
        assert name == "backend.main"
        launcher.assert_open()
        raise RuntimeError("synthetic import failure")

    monkeypatch.setattr(worker_admission, "import_module", fail)
    with pytest.raises(RuntimeError, match="synthetic import failure"):
        launch(monkeypatch, FLAG)
    assert launcher.events == ["worker", "acquire", "validate"]
    launcher.assert_open()


@pytest.mark.skipif(sys.platform != "linux", reason="candidate uses Linux flock")
def test_native_process_excludes_contender_through_failure_and_releases_at_death(
    monkeypatch, tmp_path,
):
    monkeypatch.setattr(worker_admission, "DATA_DIR", tmp_path)
    child_code = """
import sys
from pathlib import Path
for module in ('backend.config', 'backend.main', 'backend.bootstrap', 'backend.database'):
    sys.modules[module] = None
from backend import worker_admission

worker_admission.DATA_DIR = Path(sys.argv[1])
Path.home = lambda: worker_admission.DATA_DIR
def fail_import(name):
    assert name == 'backend.main'
    raise RuntimeError('synthetic import failure')
worker_admission.import_module = fail_import
try:
    worker_admission.create_app()
except RuntimeError as exc:
    assert str(exc) == 'synthetic import failure'
    print('held', flush=True)
    sys.stdin.read(1)
"""
    with subprocess.Popen(
        [sys.executable, "-B", "-c", child_code, str(tmp_path)], cwd=ROOT,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as child:
        try:
            assert select.select([child.stdout], [], [], 10)[0], "child admission timed out"
            assert child.stdout.readline().strip() == b"held"
            inode = (tmp_path / "home_hub.db.writer.lock").stat().st_ino
            with pytest.raises(BlockingIOError):
                worker_admission._acquire_writer()
        finally:
            child.kill()
            child.wait(timeout=10)

    fd = worker_admission._acquire_writer()
    try:
        assert os.fstat(fd).st_ino == inode
        assert not os.get_inheritable(fd)
    finally:
        os.close(fd)
