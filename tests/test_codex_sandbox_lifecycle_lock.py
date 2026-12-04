"""Offline launcher extraction and real Windows sharing tests; never run Codex."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).parents[1] / "scripts" / "CodexSandboxTask.ps1"
SPEC = importlib.util.spec_from_file_location(
    "retirement", SCRIPT.with_name("safe_retire_worktree.py"))
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)
TARGET = r"C:\Work\home-hub-project\worktrees\fixture-504"


@unittest.skipUnless(os.name == "nt", "Windows FileShare contract")
class LifecycleTests(unittest.TestCase):
    def powershell(self, code):
        return subprocess.run(["powershell.exe", "-NoProfile", "-Command", code],
                              capture_output=True, text=True, timeout=30,
                              env={k: v for k, v in os.environ.items()
                                   if not k.upper().startswith("GIT_")})

    def extraction(self):
        path = str(SCRIPT).replace("'", "''")
        return f"""
$ErrorActionPreference='Stop'
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile('{path}',[ref]$tokens,[ref]$errors)
if($errors.Count){{ throw 'Parse failed' }}
$names=@('Enter-HomeHubGitIngress','Restore-HomeHubGitIngress','Get-HomeHubToolGuide','Get-LifecycleRoot','Assert-LifecyclePath','Open-LifecycleLease','Assert-LifecycleWorktree','Resolve-Work','Open-WorkerLease','Read-QueuedState','Load-Json','Save-Json','UtcNow','Assert-Effort','Get-TaskEffort')
$ast.FindAll({{param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -in $names}},$true) | ForEach-Object {{ Invoke-Expression $_.Extent.Text }}
"""

    def test_git_ingress_exact_shape_and_atomic_refusal(self):
        result = self.powershell(self.extraction() + r"""
function Resolve-Work([string]$Raw){ return $Raw }
function Clear-FixtureGit {
 Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' } | ForEach-Object {
  [Environment]::SetEnvironmentVariable($_.Name,$null,'Process')
 }
}
$target='C:\Work\home-hub-project\worktrees\fixture-504'
if(@(Enter-HomeHubGitIngress $target).Count){ throw 'Empty input changed' }
foreach($value in @('*','C:/untrusted','$(throw "must not execute")',"secret`nvalue")){
 $env:GIT_CONFIG_COUNT='1'; $env:GIT_CONFIG_KEY_0='safe.directory'; $env:GIT_CONFIG_VALUE_0=$value
 $saved=@(Enter-HomeHubGitIngress $target)
 if(@(Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' }).Count){ throw 'Not clean' }
 Restore-HomeHubGitIngress $saved
 if($env:GIT_CONFIG_VALUE_0 -cne $value){ throw 'Caller restoration failed' }
 Clear-FixtureGit
}
$cases=@(
 @{GIT_CONFIG_COUNT='1'},
 @{GIT_CONFIG_COUNT='1';GIT_CONFIG_KEY_0='safe.directory'},
 @{GIT_CONFIG_COUNT='01';GIT_CONFIG_KEY_0='safe.directory';GIT_CONFIG_VALUE_0='*'},
 @{GIT_CONFIG_COUNT='2';GIT_CONFIG_KEY_0='safe.directory';GIT_CONFIG_VALUE_0='*';GIT_CONFIG_KEY_1='safe.directory';GIT_CONFIG_VALUE_1='*'},
 @{GIT_CONFIG_COUNT='1';GIT_CONFIG_KEY_0='core.hooksPath';GIT_CONFIG_VALUE_0='*'},
 @{GIT_CONFIG_COUNT='1';GIT_CONFIG_KEY_0='safe.directory';GIT_CONFIG_VALUE_0='*';GIT_CONFIG_NOSYSTEM='1'},
 @{GIT_DIR='redirect'}, @{GIT_WORK_TREE='redirect'}, @{GIT_CONFIG='redirect'},
 @{GIT_CONFIG_COUNT='1';GIT_CONFIG_KEY_0='safe.directory';GIT_CONFIG_VALUE_0='*';GIT_DIR='redirect'}
)
foreach($case in $cases){
 foreach($name in $case.Keys){ [Environment]::SetEnvironmentVariable($name,$case[$name],'Process') }
 $refused=$false
 try { Enter-HomeHubGitIngress $target }catch{
  if($_.Exception.Message -cne 'Inherited Git environment refused.'){ throw }
  $refused=$true
 }
 if(-not $refused){ throw 'Unexpected shape accepted' }
 $actual=@(Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' })
 if($actual.Count -ne $case.Count){ throw 'Partial mutation' }
 foreach($entry in $actual){ if($entry.Value -cne $case[$entry.Name]){ throw 'Value mutated' } }
 Clear-FixtureGit
}
$env:GIT_DIR='foreign-unchanged'
if(@(Enter-HomeHubGitIngress 'C:\Work\osrs-flip-assistant-project\main').Count){ throw 'Foreign ingress changed' }
if($env:GIT_DIR -cne 'foreign-unchanged'){ throw 'Foreign environment mutated' }
""")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_actual_ingress_order_restoration_and_worker_strictness(self):
        # Execute real Start/Resume blocks up to lifecycle admission; no registry
        # writes or child launch. Fail there to prove restoration on guard failure.
        result = self.powershell(self.extraction() + r"""
$source=[IO.File]::ReadAllText($ast.Extent.File)
$start=$source.Substring($source.IndexOf("if($"+'Action -eq ''Start''){'))
$start=$start.Substring(0,$start.IndexOf("if($"+'Action -eq ''Supersede''){'))
$resume=$source.Substring($source.IndexOf("if($"+'Action -eq ''Resume''){'))
$resume=$resume.Substring(0,$resume.IndexOf("if($"+'Action -ne ''Worker'')'))
function Resolve-Work([string]$Raw){ return $Raw }
function TaskFolder { return 'fixture' }
function Load-Json { return @{workdir=$WorkDir} }
function Open-LifecycleLease {
 if(@(Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' }).Count){ throw 'Ingress too late' }
 throw 'fixture admission failure'
}
$WorkDir='C:\Work\home-hub-project\worktrees\fixture-504'
foreach($name in @('Start','Resume')){
 $Action=$name
 $env:GIT_CONFIG_COUNT='1'; $env:GIT_CONFIG_KEY_0='safe.directory'; $env:GIT_CONFIG_VALUE_0='*'
 $block=if($name -eq 'Start'){ $start }else{ $resume }
 try { & ([scriptblock]::Create($block)); throw 'Missing failure' }catch{
  if($_.Exception.Message -ne 'fixture admission failure'){ throw }
 }
 if($env:GIT_CONFIG_COUNT -cne '1' -or $env:GIT_CONFIG_KEY_0 -cne 'safe.directory' -or $env:GIT_CONFIG_VALUE_0 -cne '*'){ throw 'Failure leaked environment' }
}
Write-Output 'ingress failure restoration passed'
""")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # Real native registration/path checks remain active for Worker admission.
        result = self.powershell(self.extraction() + f"""
$env:GIT_CONFIG_COUNT='1'; $env:GIT_CONFIG_KEY_0='safe.directory'; $env:GIT_CONFIG_VALUE_0='*'
$source=[IO.File]::ReadAllText($ast.Extent.File)
$worker=$source.Substring($source.IndexOf("if($"+'Action -ne ''Worker'')'))
function TaskFolder {{ return 'fixture' }}
function Load-Json {{ return @{{workdir='{SCRIPT.parents[1]}'}} }}
function Open-LifecycleLease {{ Assert-LifecycleWorktree '{SCRIPT.parents[1]}' '{SCRIPT.parents[1]}' }}
function Open-WorkerLease {{ throw 'Worker progressed past strict admission' }}
$Action='Worker'; $TaskId='a'*32
try {{ & ([scriptblock]::Create($worker)); throw 'Worker accepted ingress' }}catch{{
 if($_.Exception.Message -cne 'Refusing concurrent Codex worker: Inherited Git environment refused.'){{ throw }}
}}
Write-Output 'strict guard passed'
""")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = SCRIPT.read_text(encoding="utf-8")
        worker = text[text.index("if($Action -ne 'Worker')"):]
        self.assertNotIn('Enter-HomeHubGitIngress', worker)

    def test_start_dispatch_clean_child_and_restore(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            result = self.powershell(self.extraction() + f"$fixture='{folder}';\n" + r"""
$source=[IO.File]::ReadAllText($ast.Extent.File)
$start=$source.Substring($source.IndexOf("if($"+'Action -eq ''Start''){'))
$start=$start.Substring(0,$start.IndexOf("if($"+'Action -eq ''Supersede''){'))
$WorkDir='C:\Work\home-hub-project\worktrees\fixture-504'
$env:TEMP=$fixture
$PromptFile=Join-Path $fixture 'prompt.txt'
[IO.File]::WriteAllText($PromptFile,'offline fixture')
$Utf8=New-Object System.Text.UTF8Encoding($false)
$Mode='Read'; $Model=''; $TaskId='a'*32; $Action='Start'
function Resolve-Work([string]$Raw){ return $Raw }
function Open-LifecycleLease {
 if(@(Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' }).Count){ throw 'Dirty admission' }
 return $null
}
function TaskFolder { return (Join-Path $fixture 'task') }
function Git-Snapshot { return @{head='fixture';status=''} }
function Start-Worker {
 # Harmless real child checks process inheritance, never starts Codex.
 $probe='if(@(Get-ChildItem Env: | Where-Object { $_.Name -like ''GIT_*'' }).Count){ exit 9 }; exit 0'
 & powershell.exe -NoProfile -Command $probe
 if($LASTEXITCODE -ne 0){ throw 'Dirty child inherited settings' }
 if($script:failDispatch){ throw 'fixture dispatch failure' }
 return 123
}
foreach($fail in @($false,$true)){
 $script:failDispatch=$fail
 if($fail){ $TaskId='b'*32; function TaskFolder { return (Join-Path $fixture 'failed-task') } }
 $env:GIT_CONFIG_COUNT='1'; $env:GIT_CONFIG_KEY_0='safe.directory'; $env:GIT_CONFIG_VALUE_0='*'
 $caught=$false
 try { & ([scriptblock]::Create($start)) | Out-Null }catch{
  if($_.Exception.Message -ne 'fixture dispatch failure'){ throw }; $caught=$true
 }
 if($caught -ne $fail){ throw 'Dispatch not reached' }
 if($env:GIT_CONFIG_VALUE_0 -cne '*' -or $env:GIT_CONFIG_COUNT -cne '1' -or $env:GIT_CONFIG_KEY_0 -cne 'safe.directory'){ throw 'Dispatch restoration failed' }
}
Write-Output 'dispatch passed'
""")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_root_child_case_and_foreign_paths(self):
        result = self.powershell(self.extraction() + r"""
$root=Get-LifecycleRoot 'C:\Work\home-hub-project\worktrees\Fixture-504'
if($root -cne (Get-LifecycleRoot 'c:\WORK\home-hub-project\worktrees\fixture-504\backend')){ throw 'Child key mismatch' }
foreach($p in @('C:\Users\Anthony\repo','C:\Work\osrs-flip-assistant-project\x','C:\Work\home-hub-project\main')){
 if($null -ne (Get-LifecycleRoot $p)){ throw 'Foreign lifecycle key' }
}
foreach($p in @('C:\Work\home-hub-project\worktrees','C:\Work\home-hub-project\worktrees\bad.name')){
 $refused=$false; try { Get-LifecycleRoot $p }catch{ $refused=$true }; if(-not $refused){ throw 'Invalid path admitted' }
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_real_shared_exclusive_interoperability_and_revalidation(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            root = Path(folder)
            (root / "codex-run-locks").mkdir()
            setup = self.extraction() + f"$StateRoot='{folder}';\n" + 'function Resolve-Work([string]$Raw) { return $Raw };\n'
            # Stub only Git validation: lock functions and Win32 sharing are real.
            shared = setup + f"""
function Resolve-Work([string]$Raw) {{ return $Raw }}
function Assert-LifecycleWorktree {{ }}
$a=Open-LifecycleLease '{TARGET}'
$b=Open-LifecycleLease '{TARGET}\\backend'
[Console]::WriteLine('ready')
[Console]::Out.Flush()
[Console]::ReadLine() | Out-Null
$b.Dispose(); $a.Dispose()
"""
            process = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-Command", shared],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            try:
                self.assertEqual(process.stdout.readline().strip(), "ready")
                with patch.object(guard, "RUNS", root / "codex-runs"):
                    with self.assertRaises(guard.Refused), guard.lease(Path(TARGET)):
                        self.fail("Shared workers must exclude retirement")
                process.communicate("release\n", timeout=30)
                self.assertEqual(process.returncode, 0)
                with patch.object(guard, "RUNS", root / "codex-runs"):
                    with guard.lease(Path(TARGET)):
                        result = self.powershell(setup + f"""
$script:validated=$false
function Assert-LifecycleWorktree {{ $script:validated=$true; throw 'Should not reach Git' }}
try {{ $h=Open-LifecycleLease '{TARGET}'; exit 9 }}catch{{ if($script:validated){{ exit 8 }}; exit 0 }}
""")
                        self.assertEqual(result.returncode, 0, result.stderr)
                    # A queued worker after retirement must revalidate, fail, and
                    # release its handle without ever entering the runner.
                    result = self.powershell(setup + f"""
$script:validated=$false
function Assert-LifecycleWorktree {{ $script:validated=$true; throw 'Removed registration' }}
try {{ $h=Open-LifecycleLease '{TARGET}'; exit 9 }}catch{{ if(-not $script:validated){{ exit 8 }}; exit 0 }}
""")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    with guard.lease(Path(TARGET)):
                        pass
                result = self.powershell(setup + "\n$StateRoot+='missing'; Open-LifecycleLease '" + TARGET + "'")
                self.assertNotEqual(result.returncode, 0)
            finally:
                if process.poll() is None:
                    process.communicate("release\n", timeout=30)
                process.stdout.close()
                process.stderr.close()
                process.stdin.close()

    def test_actual_registered_root_and_child_validation(self):
        root = str(SCRIPT.parents[1])
        result = self.powershell(self.extraction() + f"""
$root=Get-LifecycleRoot '{root}\\backend'
Assert-LifecycleWorktree $root '{root}\\backend'
$refused=$false
try {{ Assert-LifecycleWorktree $root '{root}\\missing-lifecycle-fixture' }}catch{{ $refused=$true }}
if(-not $refused){{ throw 'Missing queued workdir admitted' }}
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_all_workspace_paths_reject_alias_spelling_before_io(self):
        result = self.powershell(self.extraction() + r"""
function Assert-LifecyclePath { throw 'Unexpected filesystem inspection' }
foreach($p in @('\\server\share','C:relative','C:\Work\HOME-H~1\main',
 'C:\Work\home-hub-project\main:stream','C:\Work\home-hub-project\main\..\main',
 'C:\Work\home-hub-project\main\child.','C:\Work\home-hub-project\main\\child',
 ('C:\Work\home-hub-project\'+[char]0x00e4), 'C:\Work\home-hub-project\NUL')){
 $refused=$false
 try { Open-LifecycleLease $p }catch{
  if($_.Exception.Message -eq 'Unexpected filesystem inspection'){ throw }
  $refused=$true
 }
 if(-not $refused){ throw 'Alias admitted' }
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_nonparticipating_roots_and_child_reparse_ancestry(self):
        # Inject an ancestor's reparse bit; no junction creation or traversal.
        result = self.powershell(self.extraction() + r"""
function Test-Path { return $true }
function Get-Item([string]$LiteralPath){
 if($LiteralPath.Contains('\alias\')){ throw 'Inspected child through alias' }
 $attributes=[IO.FileAttributes]::Directory
 if($LiteralPath.EndsWith('\alias')){ $attributes=$attributes -bor [IO.FileAttributes]::ReparsePoint }
 return [pscustomobject]@{FullName=$LiteralPath; Attributes=$attributes}
}
foreach($p in @('C:\Work\home-hub-project\main\alias\backend',
 'C:\Work\osrs-flip-assistant-project\alias\backend',
 'C:\Work\PC-Performance-Audit\alias\backend', ($env:TEMP+'\alias\backend'),
 'C:\Work\home-hub-project\worktrees\fixture-504\alias\backend')){
 $refused=$false; try { Open-LifecycleLease $p }catch{
  if($_.Exception.Message -ne 'Untrusted lifecycle path.'){ throw }
  $refused=$true
 }; if(-not $refused){ throw 'Child alias admitted' }
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reload_generation_and_real_task_exclusion(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            result = self.powershell(self.extraction() + f"$folder='{folder}';\n" + r"""
$Utf8=New-Object System.Text.UTF8Encoding($false)
$token='a'*32; $next='b'*32
$path=Join-Path $folder 'state.json'
Save-Json $path @{status='queued'; queue_token=$token}
# Cached queued state must not admit after a completed or superseded transition.
$cached=Load-Json $path
foreach($status in @('completed','superseded','queued')){
 Save-Json $path @{status=$status; queue_token=$next}
 $lease=Open-WorkerLease $folder
 try {
  $refused=$false; try { Read-QueuedState $folder $token }catch{ $refused=$true }
  if(-not $refused){ throw 'Stale worker admitted' }
  if($status -eq 'queued'){
   $fresh=Read-QueuedState $folder $next
   if($fresh.queue_token -cne $next){ throw 'Fresh generation lost' }
  }
  # Real Windows sharing excludes Resume/Supersede/Worker competitors.
  $refused=$false; try { $other=Open-WorkerLease $folder; $other.Dispose() }catch{ $refused=$true }
  if(-not $refused){ throw 'Concurrent transition admitted' }
 }finally{ $lease.Dispose() }
}
# Legacy queued records have no generation and require inspected recovery.
Save-Json $path @{status='queued'}
$refused=$false; try { Read-QueuedState $folder $token }catch{ $refused=$true }
if(-not $refused){ throw 'Legacy queue admitted' }
$lease=Open-WorkerLease $folder; $lease.Dispose()
""")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_resume_supersede_serialization_and_release_on_failure(self):
        # Execute the actual action blocks with fixture-only process/launch stubs.
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            result = self.powershell(self.extraction() + f"$fixture='{folder}';\n" + r"""
$Utf8=New-Object System.Text.UTF8Encoding($false)
$source=[IO.File]::ReadAllText($ast.Extent.File)
$supersede=$source.Substring($source.IndexOf("if($"+'Action -eq ''Supersede''){'))
$supersede=$supersede.Substring(0,$supersede.IndexOf("if($"+'Action -eq ''Resume''){'))
$resume=$source.Substring($source.IndexOf("if($"+'Action -eq ''Resume''){'))
$resume=$resume.Substring(0,$resume.IndexOf("if($"+'Action -ne ''Worker'')'))
$resume='param([string]$Effort="",[string]$Model="")'+[Environment]::NewLine+$resume
function TaskFolder { return $fixture }
function Task-View {
 $s=Load-Json (Join-Path $fixture 'state.json')
 return [pscustomobject]@{worker_alive=$false; status=$s.status}
}
function Assert-No-ActiveWriter { }
function Open-LifecycleLease {
 return [IO.File]::Open((Join-Path $fixture 'lifecycle.lock'),'OpenOrCreate','ReadWrite','None')
}
function Start-Worker {
 if(@(Get-ChildItem Env: | Where-Object { $_.Name -like 'GIT_*' }).Count){ throw 'Dirty child dispatch' }
 # Parent must have released task ownership before a child could acquire it.
 $probe=Open-WorkerLease $fixture; $probe.Dispose()
 return 123
}
$TaskId='c'*32; $VerifiedNoCodexProcess=$true; $Reason='fixture only'
Save-Json (Join-Path $fixture 'task.json') @{workdir=$fixture; ephemeral=$false}
function Reset-State {
 Save-Json (Join-Path $fixture 'state.json') @{
 status='failed'; thread_id='fixture-thread'; expected_thread_id=$null
 worker_pid=$null; worker_start_utc=$null; updated_utc=''; codex_exit_code=1; error=''
 }
}
foreach($actionName in @('Resume','Supersede')){
 Reset-State
 $Action=$actionName
 $block=if($Action -eq 'Resume'){ $resume }else{ $supersede }
 $held=Open-WorkerLease $fixture
 try {
  $refused=$false; try { & ([scriptblock]::Create($block)) }catch{ $refused=$true }
  if(-not $refused){ throw 'Transition ignored task ownership' }
  if((Load-Json (Join-Path $fixture 'state.json')).status -ne 'failed'){ throw 'State overwritten' }
 }finally{ $held.Dispose() }
 # Resume's lifecycle handle must have been released on task-lock failure.
 $probe=Open-LifecycleLease; $probe.Dispose()
}
Reset-State
$statePath=Join-Path $fixture 'state.json'
$before=[IO.File]::ReadAllText($statePath)
$Action='Resume'
$resumeBlock=[scriptblock]::Create($resume)
foreach($override in @(@{Effort='high'},@{Effort='auto'},@{Effort=("hi"+[char]0x00AD+"gh")},@{Effort=("hi"+[char]0+"gh")},@{Model='other-model'})){
 $refused=$false; try { & $resumeBlock @override }catch{
  if($_.Exception.Message -notmatch 'Invalid effort|override conflicts'){ throw }
  $refused=$true
 }
 if(-not $refused -or [IO.File]::ReadAllText($statePath) -cne $before){ throw 'Resume changed state for an override' }
}
# Target scope is stubbed only here; serialization still uses real file handles.
function Get-LifecycleRoot { return 'fixture' }
function Resolve-Work([string]$Raw){ return $Raw }
$env:GIT_CONFIG_COUNT='1'; $env:GIT_CONFIG_KEY_0='safe.directory'; $env:GIT_CONFIG_VALUE_0='*'
# Test exact matching non-default settings under strict mode.
$taskPath=Join-Path $fixture 'task.json'
Save-Json $taskPath @{workdir=$fixture;ephemeral=$false;model='gpt-6.2-sol';effort='high'}
$storedBefore=[IO.File]::ReadAllText($taskPath)
$Action='Resume'
foreach($override in @(@{Effort=("hi"+[char]0x00AD+"gh")},@{Effort=("hi"+[char]0+"gh")},@{Model=("gpt-6.2-so"+[char]0x00AD+"l")},@{Model=("gpt-6.2-so"+[char]0+"l")})){
 $refused=$false; try { & $resumeBlock @override }catch{
  if($_.Exception.Message -notmatch 'Invalid effort|override conflicts'){ throw }
  $refused=$true
 }
 if(-not $refused -or [IO.File]::ReadAllText($statePath) -cne $before){ throw 'Malformed override changed state' }
}
& { Set-StrictMode -Version Latest; & $resumeBlock -Effort high -Model gpt-6.2-sol | Out-Null }
if([IO.File]::ReadAllText($taskPath) -cne $storedBefore){ throw 'Resume rewrote task settings' }
if($env:GIT_CONFIG_VALUE_0 -cne '*'){ throw 'Success leaked environment' }
Remove-Item Env:GIT_CONFIG_COUNT,Env:GIT_CONFIG_KEY_0,Env:GIT_CONFIG_VALUE_0
$queued=Load-Json (Join-Path $fixture 'state.json')
if($queued.status -ne 'queued' -or $queued.queue_token -notmatch '^[0-9a-f]{32}$'){ throw 'Resume generation missing' }
# Supersede wins before the delayed child arrives.
$Action='Supersede'; & ([scriptblock]::Create($supersede)) | Out-Null
$probe=Open-WorkerLease $fixture
try {
 $refused=$false; try { Read-QueuedState $fixture $queued.queue_token }catch{ $refused=$true }
 if(-not $refused){ throw 'Superseded child admitted' }
}finally{ $probe.Dispose() }
$Action='Resume'; $refused=$false
try { & ([scriptblock]::Create($resume)) }catch{ $refused=$true }
if(-not $refused){ throw 'Superseded task resumed' }
$probe=Open-WorkerLease $fixture; $probe.Dispose()
$probe=Open-LifecycleLease; $probe.Dispose()
""")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_effort_start_and_worker_arguments(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            fixture = Path(folder)
            (fixture / "runner.cmd").write_text(
                f'@"{sys.executable}" -B "%~dp0capture.py" %*\n', encoding="ascii",
            )
            (fixture / "capture.py").write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "Path(__file__).with_name('argv.json').write_text(json.dumps(sys.argv[1:]))\n"
                'print(\'{"type":"thread.started","thread_id":"fixture-thread"}\')\n',
                encoding="ascii",
            )
            result = self.powershell(self.extraction() + f"$fixture='{folder}';\n" + r"""
Set-StrictMode -Version Latest
$Utf8=New-Object System.Text.UTF8Encoding($false)
$source=[IO.File]::ReadAllText($ast.Extent.File)
$start=$source.Substring($source.IndexOf("if($"+'Action -eq ''Start''){'))
$start=$start.Substring(0,$start.IndexOf("if($"+'Action -eq ''Supersede''){'))
$params='param([string]$Effort="",[string]$Model="")'+[Environment]::NewLine
$startBlock=[scriptblock]::Create($params+$start)
$worker=$source.Substring($source.IndexOf("if($"+'Action -ne ''Worker'')'))
$workerBlock=[scriptblock]::Create($params+$worker)
$StateRoot=$fixture
$env:TEMP=$fixture
$WorkDir=$fixture
$TaskId='a'*32
$PromptFile=Join-Path $fixture 'prompt.txt'
[IO.File]::WriteAllText($PromptFile,'fixture')
$Mode='Read'
function TaskFolder { return (Join-Path $fixture 'task') }
function Resolve-Work([string]$Raw){ return $Raw }
function Enter-HomeHubGitIngress { if($script:expectInvalid){ throw 'Admission reached for invalid effort' } }
function Open-LifecycleLease {
 return [IO.File]::Open((Join-Path $fixture 'lifecycle.lock'),'OpenOrCreate','ReadWrite','None')
}
function Git-Snapshot { return @{head='fixture'; status=''} }
function Start-Worker { return 123 }
$Action='Start'
$script:expectInvalid=$true
foreach($invalid in @('HIGH',' high','auto','high & echo unexpected',"high`n",("hi"+[char]0x00AD+"gh"),("hi"+[char]0+"gh"))){
 $refused=$false; try { & $startBlock -Effort $invalid }catch{
  if($_.Exception.Message -notmatch '^Invalid effort'){ throw }
  $refused=$true
 }
 if(-not $refused -or (Test-Path -LiteralPath (TaskFolder))){ throw 'Invalid effort admitted' }
}
$script:expectInvalid=$false
& $startBlock -Effort high -Model gpt-6.2-sol | Out-Null
$taskPath=Join-Path (TaskFolder) 'task.json'
$statePath=Join-Path (TaskFolder) 'state.json'
$task=Load-Json $taskPath
if($task.effort -cne 'high' -or $task.model -cne 'gpt-6.2-sol'){ throw 'Start lost requested settings' }
$state=Load-Json $statePath
$QueueToken=$state.queue_token
$before=[IO.File]::ReadAllText($statePath)
$Action='Worker'
$Runner={ throw 'Worker must refuse before launch' }
foreach($invalid in @($null,("hi"+[char]0x00AD+"gh"),("hi"+[char]0+"gh"))){
 $task.effort=$invalid
 Save-Json $taskPath $task
 $refused=$false; try { & $workerBlock }catch{
  if($_.Exception.Message -notmatch '^Invalid effort'){ throw }
  $refused=$true
 }
 if(-not $refused -or [IO.File]::ReadAllText($statePath) -cne $before){ throw 'Invalid record changed state' }
}
$task.PSObject.Properties.Remove('effort')
$task | Add-Member -NotePropertyName Effort -NotePropertyValue 'high'
Save-Json $taskPath $task
$refused=$false; try { & $workerBlock }catch{
 if($_.Exception.Message -notmatch '^Invalid effort'){ throw }
 $refused=$true
}
if(-not $refused -or [IO.File]::ReadAllText($statePath) -cne $before){ throw 'Noncanonical key changed state' }
$task.PSObject.Properties.Remove('Effort')
$task | Add-Member -NotePropertyName effort -NotePropertyValue 'high'
$task.effort='high'
Save-Json $taskPath $task
$Runner=Join-Path $fixture 'runner.cmd'
$argvPath=Join-Path $fixture 'argv.json'
& $workerBlock
$observedArgs=@(Load-Json $argvPath)
$expected=@('-m','gpt-6.2-sol','-c','model_reasoning_effort=high','--ephemeral','-')
if(($observedArgs[7..12] -join '|') -cne ($expected -join '|') -or $observedArgs.Count -ne 13){
 throw 'Fresh worker CLI arguments differ'
}
$state.attempts=1
$state.expected_thread_id='fixture-thread'
$task.ephemeral=$false
Save-Json $statePath $state
Save-Json $taskPath $task
& $workerBlock
$observedArgs=@(Load-Json $argvPath)
$expected=@('-m','gpt-6.2-sol','-c','model_reasoning_effort=high','resume','fixture-thread','-')
if(($observedArgs[7..13] -join '|') -cne ($expected -join '|') -or $observedArgs.Count -ne 14){
 throw 'Exact resume CLI arguments differ'
}
$state.attempts=2
Save-Json $statePath $state
$task.PSObject.Properties.Remove('effort')
Save-Json $taskPath $task
& $workerBlock
$observedArgs=@(Load-Json $argvPath)
$expected=@('-m','gpt-6.2-sol','resume','fixture-thread','-')
if(($observedArgs[7..11] -join '|') -cne ($expected -join '|') -or $observedArgs.Count -ne 12){
 throw 'Legacy resume CLI arguments differ'
}
if((Load-Json $statePath).status -cne 'completed'){ throw 'Fixture worker failed' }
""")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_worker_releases_all_handles_on_setup_and_postflight_errors(self):
        with tempfile.TemporaryDirectory(dir=SCRIPT.parents[1]) as folder:
            result = self.powershell(self.extraction() + f"$fixture='{folder}';\n" + r"""
$Utf8=New-Object System.Text.UTF8Encoding($false)
$source=[IO.File]::ReadAllText($ast.Extent.File)
$worker=$source.Substring($source.IndexOf("if($"+'Action -ne ''Worker'')'))
$StateRoot=$fixture
[IO.Directory]::CreateDirectory((Join-Path $fixture 'codex-run-locks')) | Out-Null
function TaskFolder { return $fixture }
function Open-LifecycleLease {
 return [IO.File]::Open((Join-Path $fixture 'lifecycle.lock'),'OpenOrCreate','ReadWrite','None')
}
function Git-Snapshot { return @{head='fixture'; status=''} }
# This fixture runner cannot launch Codex or any external process.
$Runner={ throw 'fixture runner exception' }
$Action='Worker'; $TaskId='a'*32; $QueueToken='b'*32
Save-Json (Join-Path $fixture 'task.json') @{
 workdir=$fixture; mode='Write'; model=''; ephemeral=$false
}
[IO.File]::WriteAllText((Join-Path $fixture 'combined-prompt.txt'),'fixture')
$realSave=${function:Save-Json}
foreach($failure in @('initial-save','attempt-directory','result-save')){
 $ErrorActionPreference='Stop'
 $script:injectedFailure=''
 & $realSave (Join-Path $fixture 'state.json') @{
 status='queued'; queue_token=$QueueToken; attempts=0; updated_utc=''
 worker_pid=$null; worker_start_utc=$null; error=$null; expected_thread_id=$null
 thread_id=$null; codex_exit_code=$null; last_event_utc=$null
 }
 $script:injectedFailure=$failure
 function Save-Json([string]$Path,$Value){
  if(($script:injectedFailure -eq 'initial-save' -and $Path.EndsWith('state.json') -and $Value.status -eq 'running') -or
     ($script:injectedFailure -eq 'result-save' -and $Path.EndsWith('result.json'))){ throw 'fixture save failure' }
  & $realSave $Path $Value
 }
 if($failure -eq 'attempt-directory'){
  [IO.Directory]::CreateDirectory((Join-Path $fixture 'attempt-001')) | Out-Null
 }
 $refused=$false; try { & ([scriptblock]::Create($worker)) }catch{ $refused=$true }
 if(-not $refused){ throw ('Injected failure not reached: '+$failure) }
 $ErrorActionPreference='Stop'
 $probe=Open-WorkerLease $fixture; $probe.Dispose()
 $probe=Open-LifecycleLease; $probe.Dispose()
 foreach($lock in [IO.Directory]::GetFiles((Join-Path $fixture 'codex-run-locks'))){
  $probe=[IO.File]::Open($lock,'Open','ReadWrite','None'); $probe.Dispose()
 }
 # Attempt-directory remains as evidence; result case uses a new attempt number.
 if($failure -eq 'attempt-directory'){
  $worker=$worker.Replace("'attempt-{0:D3}'", "'postflight-{0:D3}'")
 }
}
""")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_link_and_access_errors_fail_before_validation(self):
        # No ACL or reparse mutations: inject path inspection failures only.
        for reason in ("Untrusted lifecycle path", "Access denied"):
            result = self.powershell(self.extraction() + f"""
$StateRoot='fixture'
function Resolve-Work([string]$Raw) {{ Assert-LifecyclePath $Raw; return $Raw }}
$script:validated=$false
function Assert-LifecyclePath {{ throw '{reason}' }}
function Assert-LifecycleWorktree {{ $script:validated=$true }}
try {{ Open-LifecycleLease '{TARGET}'; exit 9 }}catch{{ if($script:validated){{ exit 8 }}; exit 0 }}
""")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_homehub_tool_guide_and_worker_local_path(self):
        result = self.powershell(self.extraction() + r"""
$env:Path='fixture-path'
$script:exists=$true
function Test-Path([string]$LiteralPath,[string]$PathType){
 if($LiteralPath -cne 'C:\Work\home-hub-project\main\.venv\Scripts\python.exe' -or $PathType -ne 'Leaf'){ throw 'Unexpected tool path' }
 return $script:exists
}
$guide=Get-HomeHubToolGuide 'C:\Work\home-hub-project\worktrees\fixture-504\backend'
if($env:Path -cne 'fixture-path'){ throw 'Start changed PATH' }
foreach($tool in @('C:\Work\home-hub-project\main\.venv\Scripts\python.exe',
 'C:\Work\PC-Performance-Audit\.rdc-sandbox-state\node\node.exe',
 'C:\Tools\Git\cmd\git.exe')){
 if(-not $guide.Contains($tool)){ throw 'Missing exact tool path' }
}
$workerGuide=Get-HomeHubToolGuide 'c:\WORK\home-hub-project\main' -Worker
if($guide -cne $workerGuide){ throw 'Tool guide mismatch' }
$expected='C:\Work\home-hub-project\main\.venv\Scripts;fixture-path'
if($env:Path -cne $expected){ throw 'Python worker prefix missing' }
Get-HomeHubToolGuide 'C:\Work\home-hub-project\main' -Worker | Out-Null
if($env:Path -cne $expected){ throw 'Duplicate PATH prefix' }
$env:Path='fixture-path'; $script:exists=$false
$missing=Get-HomeHubToolGuide 'C:\Work\home-hub-project\main' -Worker
if($env:Path -cne 'fixture-path' -or -not $missing.Contains('missing or blocked')){ throw 'Missing tool mishandled' }
foreach($foreign in @('C:\Work\home-hub-project-other\main','C:\Work\osrs-flip-assistant-project\main','C:\Work\PC-Performance-Audit')){
 if($null -ne (Get-HomeHubToolGuide $foreign -Worker)){ throw 'Foreign tool guide' }
 if($env:Path -cne 'fixture-path'){ throw 'Foreign PATH changed' }
}
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_worker_admission_precedes_running_and_write_lock(self):
        text = SCRIPT.read_text(encoding="utf-8")
        start = text[text.index("if($Action -eq 'Start'){"):text.index("if($Action -eq 'Supersede'){")]
        resume = text[text.index("if($Action -eq 'Resume'){"):text.index("if($Action -ne 'Worker')")]
        self.assertLess(start.index("Open-LifecycleLease"), start.index("Resolve-Work"))
        self.assertLess(start.index("Open-LifecycleLease"), start.index("Git-Snapshot"))
        for block in (start, resume):
            self.assertLess(block.index("Open-LifecycleLease"), block.index("$s.status='queued'" if block is resume else "status='queued'"))
            self.assertIn("if($lifecycleLease){ $lifecycleLease.Dispose() }", block)
        worker = text[text.index("if($Action -ne 'Worker')"):]
        self.assertLess(worker.index("Open-LifecycleLease"), worker.index("$workerLease=Open-WorkerLease"))
        self.assertLess(worker.index("$workerLease=Open-WorkerLease"), worker.index("Read-QueuedState"))
        self.assertNotIn("$s=Load-Json", worker)
        supersede = text[text.index("if($Action -eq 'Supersede'){"):text.index("if($Action -eq 'Resume'){")]
        for block in (resume, supersede):
            self.assertLess(block.index("Open-WorkerLease"), block.index("$s=Load-Json"))
            self.assertIn("$workerLease.Dispose()", block)
        self.assertIn("-QueueToken ", text)
        self.assertIn("}finally{\n    if($workdirLease)", worker)
        self.assertLess(worker.index("Open-LifecycleLease"), worker.index("$s.status='running'"))
        self.assertIn("finally{ if($lifecycleLease)", text)

class ToolGuideWiringTests(unittest.TestCase):
    def test_tool_guide_runs_after_admission_and_before_dispatch(self):
        text = SCRIPT.read_text(encoding="utf-8")
        start = text[text.index("if($Action -eq 'Start'){"):text.index("if($Action -eq 'Supersede'){")]
        worker = text[text.index("if($Action -ne 'Worker')"):]
        self.assertLess(start.index("Resolve-Work"), start.index("Get-HomeHubToolGuide $work"))
        self.assertLess(start.index("Get-HomeHubToolGuide $work"), start.index("$combined="))
        self.assertLess(worker.index("Read-QueuedState"), worker.index("Get-HomeHubToolGuide"))
        self.assertLess(worker.index("Get-HomeHubToolGuide"), worker.index("| & $Runner"))
        self.assertIn("$resumePrompt+=[Environment]::NewLine+$workerToolGuide", worker)
