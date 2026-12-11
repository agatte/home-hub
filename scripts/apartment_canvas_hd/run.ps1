param([Parameter(Mandatory)][ValidateSet('sample-check','full','browser')][string]$Stage)
$ErrorActionPreference='Stop'
$d=$PSScriptRoot
$a=Split-Path -Parent $d
# #217 artifacts are host D: via this one approved Sandbox mapping. Never fall back.
if ($env:USERNAME -ne 'WDAGUtilityAccount') { throw 'Run only in the protected Sandbox.' }
if ($a -ne 'C:\Work\ApartmentCanvasData' -or
    !(Test-Path -LiteralPath 'C:\Work\ApartmentCanvasData' -PathType Container)) {
    throw 'Apartment Canvas D: mapping required at C:\Work\ApartmentCanvasData; no legacy-root fallback.'
}
$src="$a\cinematic-material-reference-calibration\cinematic-material-reference-calibration.blend"
$p='C:\Work\home-hub-project\main\.venv\Scripts\python.exe'
$b='C:\Work\home-hub-project\tools\blender\5.2.5\blender.exe'
$n='C:\Work\PC-Performance-Audit\.rdc-sandbox-state\node\node.exe'
$git='C:\Tools\Git\cmd\git.exe'
$work='C:\Work\home-hub-project\worktrees\217-hero-lounge-motion-20261208'
if ((Get-Location).Path -ne $work) { throw "Run from $work" }
$head = & $git -c safe.directory=$work -C $work rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $head -ne '9a38278eda7ded98ff3030a32402bbd912649ddb') { throw 'Unexpected checkout or Git failure' }
$dirty = & $git -c safe.directory=$work -C $work --no-optional-locks status --porcelain=v1 --untracked-files=all
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Dirty checkout or Git failure' }
function Status([string]$Message) {
    $line="$([DateTime]::UtcNow.ToString('o')) $Message"
    for ($attempt=1; $attempt -le 5; $attempt++) {
        try {
            Add-Content -LiteralPath "$d\stages.log" -Value $line -ErrorAction Stop
            return
        } catch [IO.IOException] {
            if ($attempt -eq 5) { throw }
            Start-Sleep -Milliseconds 150
        }
    }
}
function Run($program, [string[]]$arguments, $label) {
    Status "$label started"
    $log = Join-Path $d "$label.log"
    if (Test-Path -LiteralPath $log) {
        $stamp=[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
        $log = Join-Path $d "$label-$stamp.log"
    }
    $savedPreference=$ErrorActionPreference
    try {
        $ErrorActionPreference='Continue'
        & $program @arguments > $log 2>&1
        $code=$LASTEXITCODE
    } finally {
        $ErrorActionPreference=$savedPreference
    }
    Status "$label exited $code"
    if ($code -ne 0) {
        Get-Content -LiteralPath $log -Tail 20
        throw "$program exited $code in $label"
    }
}
function LocalPython($script, [string[]]$arguments, $label) {
    Run $p (@('-B',"$d\$script") + $arguments) $label
}
function Blender($script,$scene,[string[]]$arguments,$label) {
    Run $b (@('-b','--disable-autoexec',$scene,'--python-exit-code','5',
             '--python',"$d\$script",'--') + $arguments) $label
}
function Encode($name,$count,$file) {
    if (!(Test-Path -LiteralPath $file)) {
        Blender 'encode.py' '--factory-startup' @($name,'1280','960',$count) "encode-$name"
    }
}
if ($Stage -ne 'browser' -and (Get-Process blender -ErrorAction SilentlyContinue)) {
    throw 'An existing Blender process is running. Verify its identity and wait before resuming.'
}
switch ($Stage) {
    'sample-check' {
        if (!(Test-Path "$d\render-s04\scene-sync.json")) {
            Blender 'diagnostics.py' '--factory-startup' @('4') 'sample-diagnostics'
        }
        LocalPython 'media.py' @('prepare-sample') 'sample-link-inputs'
        Encode 'opening-s04' '1' "$d\opening-s04.mp4"
        Encode 'reveal-start-s04' '3' "$d\reveal-start-s04.mp4"
        Encode 'reveal-mid-s04' '1' "$d\reveal-mid-s04.mp4"
        Encode 'reveal-end-s04' '3' "$d\reveal-end-s04.mp4"
        Encode 'late-lounge-s04' '4' "$d\late-lounge-s04.mp4"
        if (!(Test-Path "$d\video-sample.json")) {
            LocalPython 'media.py' @('verify-sample') 'sample-decode'
        }
        if (!(Test-Path "$d\gate-s04.json")) {
            LocalPython 'temporal.py' @('4') 'sample-temporal'
        }
        if (!(Get-Content "$d\gate-s04.json" -Raw | ConvertFrom-Json).passed) {
            throw 'Sample temporal gate failed'
        }
        Status 'sample numeric gates passed'
    }
    'full' {
        if (!(Test-Path "$d\sample-visual-reviewed.txt")) { throw 'Sample contact sheet review missing' }
        if (!(Test-Path "$d\video-sample.json")) { throw 'Sample decode evidence missing' }
        if (!(Test-Path "$d\video-full.json")) {
            Blender 'render.py' $src @('full','4') 'full-render'
            LocalPython 'media.py' @('prepare-full') 'full-link-inputs'
            Encode 'calibrated' '96' "$d\media\calibrated.mp4"
            LocalPython 'media.py' @('verify-full') 'full-decode'
        }
        LocalPython 'prepare_media.py' @('--prepare') 'full-posters'
    }
    'browser' {
        Run $n @('--check',"$d\canvas.js") 'canvas-syntax'
        Run $n @("$d\browser_test.mjs") 'browser-pipe'
        LocalPython 'measure_pixels.py' @() 'browser-pixels'
        if (!(Test-Path "$d\inputs-after.json")) {
            LocalPython 'verify-inputs.py' @('after') 'inputs-after'
        }
    }
}
