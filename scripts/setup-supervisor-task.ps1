# Create or update the Task Scheduler task for the unified PC Agent Supervisor.
# Replaces obsolete individual-agent tasks with one supervisor process that owns
# all six Windows agents. Installs the windowless launcher pair under
# %LOCALAPPDATA%\home-hub so the scheduled task does not depend on stale
# machine-specific Python paths.
#
# Must run as admin (elevated PowerShell).
#
# Usage: powershell -ExecutionPolicy Bypass -File scripts\setup-supervisor-task.ps1

$ErrorActionPreference = "Stop"
$TaskName = "Home Hub Agent Supervisor"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$PythonW = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$RuntimeDir = Join-Path $env:LOCALAPPDATA "home-hub"
$RuntimePowerShell = Join-Path $RuntimeDir "start-supervisor.ps1"
$RuntimeVbs = Join-Path $RuntimeDir "start-supervisor-hidden.vbs"

if (-not (Test-Path -LiteralPath $PythonW) -or -not (Test-Path -LiteralPath $Python)) {
    throw "Home Hub .venv Python executables were not found under $ProjectRoot\.venv\Scripts"
}

# Fail before touching tasks/processes when the Windows-only dependency layer
# has not been installed. A healthy Python supervisor can otherwise start while
# browser Watching silently fails because WinRT GSMTC imports are unavailable.
& $Python -c "from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager; from PyQt6 import QtWidgets"
if ($LASTEXITCODE -ne 0) {
    throw "Desktop dependencies are incomplete. Run: .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-desktop.txt"
}

# Action chain at fire time:
#   wscript.exe (windowless from process creation)
#     -> %LOCALAPPDATA%\home-hub\start-supervisor-hidden.vbs
#       -> %LOCALAPPDATA%\home-hub\start-supervisor.ps1
#         -> <repo>\.venv\Scripts\pythonw.exe
#         -> backend.services.pc_agent.supervisor
#
# The Python 3.13 venv launcher may appear as a launcher + interpreter process
# pair. That is expected; the Windows mutex and backend supervisor identity are
# the singleton/runtime-health authority.
$Executable = "$env:WINDIR\System32\wscript.exe"
$Arguments = "`"$RuntimeVbs`""

# A familiar task name is insufficient. Only accept the installed launcher
# for this checkout or a direct invocation of the matching retired module.
$LegacyModules = @{
    "Home Hub PC Activity Detector" = "activity_detector"
    "Home Hub Ambient Monitor" = "ambient_monitor"
    "Home Hub Screen Sync Agent" = "screen_sync_agent"
}
$ManagedNames = @($LegacyModules.Keys) + $TaskName

function Test-HomeHubTaskTarget($Task, $TaskSid, $ExpectedSid) {
    if ($Task.TaskPath -ne "\" -or $TaskSid -ne $ExpectedSid -or
        $Task.State -notin @("Running", "Ready", "Disabled") -or
        @($Task.Actions).Count -ne 1) {
        return $false
    }
    $target = @($Task.Actions)[0]
    if ($target.WorkingDirectory -ne $ProjectRoot) { return $false }
    if ($Task.TaskName -eq $TaskName) {
        return ($target.Execute -eq $Executable -and $target.Arguments -eq $Arguments)
    }
    $module = $LegacyModules[$Task.TaskName]
    return ($module -and $target.Execute -eq $PythonW -and
        $target.Arguments -ceq "-m backend.services.pc_agent.$module")
}

$owner = [Security.Principal.WindowsIdentity]::GetCurrent()
$existing = @(Get-ScheduledTask -TaskPath "\" -ErrorAction Stop | Where-Object {
    $_.TaskName -in $ManagedNames
})
$replaceSupervisor = $false
$keepDisabled = $false
foreach ($task in $existing) {
    $taskSid = $task.Principal.UserId
    if (-not $taskSid) { throw "Cannot identify the account for '$($task.TaskName)'." }
    if ($taskSid -notmatch '^S-1-') {
        $account = [Security.Principal.NTAccount]::new($taskSid)
        $taskSid = $account.Translate([Security.Principal.SecurityIdentifier]).Value
    }
    if (-not (Test-HomeHubTaskTarget $task $taskSid $owner.User.Value)) {
        throw "Unrecognized account, state or launcher for '$($task.TaskName)'. Setup stopped."
    }
    if ($task.TaskName -eq $TaskName) {
        $replaceSupervisor = $true
        $keepDisabled = $task.State -eq "Disabled" -or $task.Settings.Enabled -eq $false
    }
}

# ── Create the new supervisor task ─────────────────────────────────────
$action = New-ScheduledTaskAction `
    -Execute $Executable `
    -Argument $Arguments `
    -WorkingDirectory $ProjectRoot

# Trigger 1: on logon with 30s delay (let network settle).
$loginTrigger = New-ScheduledTaskTrigger -AtLogOn -User $owner.Name
$loginTrigger.Delay = "PT30S"

# Trigger 2: 5-minute watchdog. Combined with MultipleInstances=IgnoreNew
# below, this is a safe self-heal - Task Scheduler tries to launch every
# 5 min; if the supervisor is already running it skips, if it died (or
# was killed externally) it starts a fresh one.
#
# Why this is needed in addition to RestartCount=999 on failure: the
# failure-restart only fires when Task Scheduler observed the task's
# launcher exit with non-zero. External kills (e.g. a bash background
# wrapper getting reaped with its Claude session - observed 2026-05-15
# -> 17h apartment stuck in idle) leave Task Scheduler unaware that
# anything should be running. The polling trigger catches that class.
$watchdogTrigger = New-ScheduledTaskTrigger `
    -Once `
    -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5)

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew `
    -Hidden

$principal = New-ScheduledTaskPrincipal `
    -UserId $owner.Name `
    -LogonType Interactive `
    -RunLevel Limited

if ($keepDisabled) { $settings.Enabled = $false }

# Install the two checked-in launchers into the stable machine-local runtime
# directory. start-supervisor.ps1 detects the repository from the Scheduled
# Task's WorkingDirectory when running from LocalAppData.
New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null
Copy-Item (Join-Path $PSScriptRoot "start-supervisor.ps1") $RuntimePowerShell -Force
Copy-Item (Join-Path $PSScriptRoot "start-supervisor-hidden.vbs") $RuntimeVbs -Force

foreach ($task in $existing) {
    if ($task.State -eq "Running") {
        Stop-ScheduledTask -InputObject $task -ErrorAction Stop
    }
}

if ($existing.Count) { Start-Sleep -Seconds 1 }

# This guard sees matching pythonw command lines only. It cannot establish
# that no other process owns an agent. The supervisor still uses its mutex.
# Reuse the recovery script's read-only inspection, never its restart path.
& {
    . (Join-Path $PSScriptRoot "restart-agents.ps1") -FunctionsOnly
    if (@(Get-HomeHubProcesses).Count) {
        throw "Home Hub agent processes may still be running. Verify ownership before retrying setup."
    }
}

# Replace a recognized registration in place. Never remove it on failure.
Register-ScheduledTask `
    -TaskPath "\" -Force:$replaceSupervisor `
    -TaskName $TaskName `
    -Action $action `
    -Trigger @($loginTrigger, $watchdogTrigger) `
    -Settings $settings `
    -Principal $principal `
    -Description "Unified supervisor for six Home Hub Windows agents: activity, ambient audio, screen sync, sleep watcher, emotion capture, and monitor brightness. Reports to Latitude 192.168.86.210."

foreach ($task in $existing) {
    if ($task.TaskName -ne $TaskName) {
        Unregister-ScheduledTask -InputObject $task -Confirm:$false -ErrorAction Stop
    }
}

Write-Host ""
Write-Host "Task '$TaskName' registered successfully." -ForegroundColor Green
Write-Host ""
Write-Host "Key settings:" -ForegroundColor Cyan
Write-Host "  - Trigger 1: At logon (30s delay)"
Write-Host "  - Trigger 2: Watchdog - every 5 min, indefinitely"
Write-Host "  - Manages: activity_detector, ambient_monitor, screen_sync, sleep_watcher, emotion_capture, monitor_brightness"
Write-Host "  - Classifier: YAMNet (active mode)"
Write-Host "  - Runtime launcher: $RuntimeVbs"
Write-Host "  - Python: $PythonW"
Write-Host "  - StopIfGoingOnBatteries: False"
Write-Host "  - Restart on failure: 999 times, 1 min apart"
Write-Host "  - Multiple instances: Ignore new (mutex also prevents duplicates)"
Write-Host ""
if ($keepDisabled) {
    Write-Host "The existing supervisor task remains disabled." -ForegroundColor Yellow
} else {
    Write-Host "To start now: Start-ScheduledTask -TaskName '$TaskName'" -ForegroundColor Yellow
}
Write-Host "Logs: $ProjectRoot\logs\supervisor.log" -ForegroundColor Yellow
