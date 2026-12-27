"""Static safety checks for Windows source files. No host scripts run."""

import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_post_merge_is_advisory_only():
    hook = (ROOT / ".githooks/post-merge").read_text(encoding="utf-8")
    for command in ("powershell", "pwsh", "pythonw", "Start-Process", "Stop-Process"):
        assert command.lower() not in hook.lower()


def test_setup_validates_before_install_and_preserves_registration_on_failure():
    setup = (ROOT / "scripts/setup-supervisor-task.ps1").read_text(encoding="utf-8-sig")
    for command in ("Stop-Process", "Stop-ExactIdentity", "Invoke-CimMethod", "taskkill"):
        assert command.lower() not in setup.lower()
    assert 'Get-ScheduledTask -TaskPath "\\"' in setup
    assert "$_.TaskName -in $ManagedNames" in setup
    assert "Stop-ScheduledTask -InputObject $task" in setup
    inspect = setup.index('"restart-agents.ps1") -FunctionsOnly')
    residual = setup.index("if (@(Get-HomeHubProcesses).Count)")
    hold = setup.index("throw ", residual)
    fail_fast = setup.index('$ErrorActionPreference = "Stop"')
    validate = setup.index("if (-not (Test-HomeHubTaskTarget $task $taskSid $owner.User.Value))")
    copy = setup.index("Copy-Item ")
    stop = setup.index("Stop-ScheduledTask ")
    register = setup.index("Register-ScheduledTask ")
    retire = setup.index("Unregister-ScheduledTask ")
    assert fail_fast < validate < copy < stop < inspect < residual < hold < register < retire
    assert "-Force:$replaceSupervisor" in setup[register:retire]
    assert 'if ($task.TaskName -ne $TaskName)' in setup[register:retire]
    assert '$keepDisabled = $task.State -eq "Disabled" -or $task.Settings.Enabled -eq $false' in setup
    assert 'if ($keepDisabled) { $settings.Enabled = $false }' in setup[:register]


def test_task_identity_predicate_with_fake_registrations():
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        pytest.skip("PowerShell unavailable")
    setup = (ROOT / "scripts/setup-supervisor-task.ps1").read_text(encoding="utf-8-sig")
    # Exercise just the pure predicate, without loading the installer or task provider.
    predicate = setup.split("function Test-HomeHubTaskTarget", 1)[1].split("\n}", 1)[0]
    program = "function Test-HomeHubTaskTarget" + predicate + "\n}\n" + r"""
$ErrorActionPreference = "Stop"
$TaskName = "Supervisor"
$ProjectRoot = "repo"
$Executable = "wscript"
$Arguments = '"hidden.vbs"'
$PythonW = "repo/pythonw"
$LegacyModules = @{ "Activity" = "activity_detector" }
$action = @{ Execute = $Executable; Arguments = $Arguments; WorkingDirectory = $ProjectRoot }
$task = @{ TaskPath = "\"; TaskName = $TaskName; State = "Disabled"; Actions = @($action) }
if (-not (Test-HomeHubTaskTarget $task 'owner' 'owner')) { throw 'valid disabled task' }
$task.State = "Running"
if (Test-HomeHubTaskTarget $task 'other' 'owner') { throw 'wrong account' }
$action.WorkingDirectory = 'elsewhere'
if (Test-HomeHubTaskTarget $task 'owner' 'owner') { throw 'wrong checkout' }
$action.WorkingDirectory = $ProjectRoot
$task.Actions = @($action, $action)
if (Test-HomeHubTaskTarget $task 'owner' 'owner') { throw 'extra action' }
$task.Actions = @($action)
$action.Arguments = '"other.vbs"'
if (Test-HomeHubTaskTarget $task 'owner' 'owner') { throw 'wrong launcher' }
$task.TaskName = 'Activity'
$action.Execute = $PythonW
$action.Arguments = '-m backend.services.pc_agent.activity_detector'
if (-not (Test-HomeHubTaskTarget $task 'owner' 'owner')) { throw 'valid retired task' }
$action.Arguments += '_copy'
if (Test-HomeHubTaskTarget $task 'owner' 'owner') { throw 'module substring' }
"""
    result = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", program],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr
