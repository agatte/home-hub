"""Static/recovery contracts for the Windows unified-supervisor setup."""
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCRIPTS = ROOT / "scripts"


def _text(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8-sig")


def test_supervisor_launcher_uses_repo_dot_venv_not_machine_python():
    text = _text("start-supervisor.ps1")
    assert '.venv\\Scripts\\pythonw.exe' in text
    assert "C:\\Python313" not in text
    assert "\\venv\\Lib\\site-packages" not in text


def test_setup_installs_stable_localappdata_launcher_and_all_six_agents():
    text = _text("setup-supervisor-task.ps1")
    assert 'Join-Path $env:LOCALAPPDATA "home-hub"' in text
    assert 'Copy-Item (Join-Path $PSScriptRoot "start-supervisor.ps1")' in text
    assert 'Copy-Item (Join-Path $PSScriptRoot "start-supervisor-hidden.vbs")' in text
    assert '.venv\\Scripts\\pythonw.exe' in text
    assert '.venv\\Scripts\\python.exe' in text
    assert "requirements-desktop.txt" in text
    assert "winrt.windows.media.control" in text
    assert "PyQt6" in text
    for agent in (
        "activity_detector",
        "ambient_monitor",
        "screen_sync",
        "sleep_watcher",
        "emotion_capture",
        "monitor_brightness",
    ):
        assert agent in text


def test_task_waits_hidden_and_receives_supervisor_exit_status():
    assert _text("start-supervisor.ps1").rstrip().endswith("exit $LASTEXITCODE")
    launcher = _text("start-supervisor-hidden.vbs").rstrip().splitlines()[-1]
    assert launcher.startswith('WScript.Quit objShell.Run("powershell.exe ')
    assert launcher.endswith('", 0, True)')


def test_obsolete_per_agent_scripts_fail_closed():
    for name in (
        "setup-ambient-task.ps1",
        "setup-detector-task.ps1",
        "restart-detector.ps1",
    ):
        text = _text(name)
        assert "RETIRED" in text
        assert "exit 1" in text
        assert "Register-ScheduledTask" not in text
        assert "Start-Process" not in text


def test_detached_recovery_prefers_installed_runtime_launcher(monkeypatch, tmp_path):
    from backend.services.pc_agent import supervisor_recovery

    runtime = tmp_path / "home-hub" / "start-supervisor-hidden.vbs"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("' test launcher", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    observed = {}

    def fake_popen(args, **kwargs):
        observed["args"] = args
        observed["kwargs"] = kwargs

    monkeypatch.setattr(supervisor_recovery.subprocess, "Popen", fake_popen)
    supervisor_recovery.WindowsRecoveryOperations().kick_canonical_launcher()

    assert Path(observed["args"][1]) == runtime
    assert Path(observed["kwargs"]["cwd"]) == ROOT
    assert observed["kwargs"]["creationflags"] == supervisor_recovery.CREATE_NO_WINDOW


def test_supervisor_initializes_without_numpy_and_registers_independent_agents():
    import subprocess
    import sys

    # Fresh interpreter prevents an already-imported NumPy from hiding regressions.
    script = """
import builtins
import sys
import types
now = 100.0
original = builtins.__import__
def blocked(name, *args, **kwargs):
    global now
    if name == "numpy" or name.startswith("numpy."):
        now += 13.0
        raise ImportError("synthetic missing numpy")
    return original(name, *args, **kwargs)
builtins.__import__ = blocked
# Safe independent agent fixtures; real ScreenSync import fails without NumPy.
for name, entry in [("activity_detector", "run_agent"),
                    ("ambient_monitor", "run_monitor"),
                    ("emotion_capture", "run_agent"),
                    ("sleep_watcher", "run_agent"),
                    ("monitor_brightness", "run_agent")]:
    module = types.ModuleType("backend.services.pc_agent." + name)
    setattr(module, entry, lambda **kwargs: None)
    sys.modules[module.__name__] = module
from backend.services.pc_agent import supervisor as sup
sup.current_process_identity = lambda: None
sup.time = types.SimpleNamespace(monotonic=lambda: now)
clock = sup.SuspendAwareRuntimeClock(lambda: now, lambda: now)
supervisor = sup.AgentSupervisor("http://unused.invalid", runtime_clock=clock)
assert supervisor._content_signal.snapshot(10, 110) is None
assert "screen_sync" not in supervisor._agents
assert {"activity_detector", "ambient_monitor", "emotion_capture"} <= supervisor._agents.keys()
"""
    result = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    startup_stages = [line.split("Supervisor startup ")[1] for line in result.stderr.splitlines()
                      if "Supervisor startup " in line]
    assert startup_stages[::2] == [
        "initialize begin",
        "register_activity_detector begin",
        "register_ambient_monitor begin",
        "register_screen_sync begin",
        "register_sleep_watcher begin",
        "register_emotion_capture begin",
        "register_monitor_brightness begin",
        "register_night_mail begin",
    ]
    assert startup_stages[7] == "register_screen_sync end elapsed=13.000s"


def test_scheduled_fallback_remains_single_instance():
    setup = _text("setup-supervisor-task.ps1")
    assert "-RepetitionInterval (New-TimeSpan -Minutes 5)" in setup
    assert "-MultipleInstances IgnoreNew" in setup


def test_native_mutex_blocks_duplicate_and_allows_later_retry(monkeypatch):
    import sys
    import uuid
    import pytest
    from backend.services.pc_agent import supervisor

    if sys.platform != "win32":
        pytest.skip("Windows mutex")
    monkeypatch.setattr(supervisor, "MUTEX_NAME", "HomeHubTest_" + uuid.uuid4().hex)
    monkeypatch.setattr(supervisor, "_mutex_handle", None)
    assert supervisor._acquire_mutex()
    owner = supervisor._mutex_handle
    try:
        assert supervisor._acquire_mutex()
        supervisor._mutex_handle = None  # Simulate a second launch with no cached handle.
        assert not supervisor._acquire_mutex()
    finally:
        supervisor._mutex_handle = owner
        supervisor._release_mutex()
    assert supervisor._acquire_mutex()
    supervisor._release_mutex()
