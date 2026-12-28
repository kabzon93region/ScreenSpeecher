param(
    [string]$Python = '',
    [switch]$DebugConsole
)
$ErrorActionPreference = 'Stop'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$log = Join-Path $env:TEMP ("screenspeecher-build-{0}.log" -f $stamp)
$projectRoot = $PSScriptRoot
$logDir = Split-Path -Parent $log
if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
function Log([string]$level, [string]$message) {
    $line = '[{0}] {1,-5} {2}' -f (Get-Date -Format 'HH:mm:ss'), $level, $message
    Write-Host $line
    Add-Content -LiteralPath $log -Value $line -Encoding UTF8
}
function Require-File([string]$path, [int64]$minBytes) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "missing file: $path" }
    $size = (Get-Item -LiteralPath $path).Length
    if ($size -lt $minBytes) { throw "file is too small: $path ($size bytes, expected >= $minBytes)" }
    Log INFO ("checked {0} bytes={1}" -f $path, $size)
}
try {
    Log INFO ("start: project={0} debug_console={1} log={2}" -f $projectRoot, $DebugConsole, $log)
    Log INFO '== STAGE 1/5: check source and build tools =='
    if (-not $Python) {
        $candidate = Join-Path $env:LOCALAPPDATA 'ScreenSpeecher\ScreenSpeecherRus\Scripts\python.exe'
        if (Test-Path -LiteralPath $candidate) { $Python = $candidate } else { $Python = 'python' }
    }
    $pythonCommand = Get-Command $Python -ErrorAction SilentlyContinue
    if (-not $pythonCommand) { throw "Python executable not found: $Python" }
    Log INFO ("python={0}" -f $pythonCommand.Source)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $Python -m PyInstaller --version 2>&1 | ForEach-Object { Log INFO ("pyinstaller: {0}" -f $_) }
    $rc = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($rc -ne 0) { throw "PyInstaller is not installed (rc=$rc); install requirements-build.txt first" }
    $spec = Join-Path $projectRoot 'ScreenSpeecher.spec'
    $versionFile = Join-Path $projectRoot 'version_info.txt'
    $stage = Join-Path $projectRoot 'build_bundle'
    Require-File (Join-Path $projectRoot 'model.pt') 30000000
    Require-File (Join-Path $projectRoot 'RealESRGAN_x4plus_anime_6B.pth') 10000000
    Require-File (Join-Path $projectRoot 'russian-dict.txt') 20000000
    Require-File (Join-Path $projectRoot 'assets\ScreenSpeecher.ico') 10000
    Require-File $spec 1000
    Require-File $versionFile 100
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'THIRD_PARTY_LICENSES'))) {
        throw 'missing THIRD_PARTY_LICENSES directory'
    }
    Log INFO '== STAGE 2/5: stage model files =='
    if (Test-Path -LiteralPath $stage) {
        $rootResolved = (Resolve-Path -LiteralPath $projectRoot).Path
        $stageResolved = (Resolve-Path -LiteralPath $stage).Path
        if (-not $stageResolved.StartsWith($rootResolved + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "unexpected staging path: $stageResolved"
        }
        Remove-Item -LiteralPath $stageResolved -Recurse -Force
    }
    $easyocrSrc = Join-Path $env:USERPROFILE '.EasyOCR\model'
    $easyocrDst = Join-Path $stage 'models\easyocr'
    New-Item -ItemType Directory -Path $easyocrDst -Force | Out-Null
    foreach ($name in @('craft_mlt_25k.pth', 'cyrillic_g2.pth')) {
        $src = Join-Path $easyocrSrc $name
        if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { throw "missing EasyOCR model: $src" }
        Copy-Item -LiteralPath $src -Destination (Join-Path $easyocrDst $name) -Force
        Log INFO ("staged EasyOCR {0} bytes={1}" -f $name, (Get-Item -LiteralPath (Join-Path $easyocrDst $name)).Length)
    }
    $ruaccRoot = Join-Path $env:LOCALAPPDATA 'ScreenSpeecher\ruaccent'
    if ($env:SCREENSPEECHER_RUACCENT_DIR) { $ruaccRoot = $env:SCREENSPEECHER_RUACCENT_DIR }
    $ruaccMain = Join-Path $ruaccRoot 'ruaccent--accentuator-v2\main'
    if (-not (Test-Path -LiteralPath $ruaccMain -PathType Container)) { throw "missing RUAccent model tree: $ruaccMain" }
    foreach ($dirName in @('homograph_small', 'stress_small')) {
        if (-not (Test-Path -LiteralPath (Join-Path $ruaccMain $dirName) -PathType Container)) {
            throw "incomplete RUAccent model tree: missing $dirName in $ruaccMain"
        }
    }
    $ruaccParentDst = Join-Path $stage 'ruaccent\ruaccent--accentuator-v2'
    New-Item -ItemType Directory -Path $ruaccParentDst -Force | Out-Null
    Copy-Item -LiteralPath $ruaccMain -Destination $ruaccParentDst -Recurse -Force
    Log INFO ("staged RUAccent to {0}" -f (Join-Path $ruaccParentDst 'main'))
    Log INFO '== STAGE 3/5: run PyInstaller =='
    $resourceKey = 'release'
    $dist = Join-Path $projectRoot 'dist'
    $work = Join-Path $projectRoot 'build\pyinstaller'
    if ($DebugConsole) {
        $resourceKey = 'debug-console'
        $dist = Join-Path $projectRoot 'dist\debug-console'
        $work = Join-Path $projectRoot 'build\pyinstaller-console'
    }
    $pyiLog = Join-Path $logDir ("screenspeecher-pyinstaller-{0}.log" -f $stamp)
    $env:SCREENSPEECHER_ROOT = $projectRoot
    $env:SCREENSPEECHER_BUNDLE = $stage
    if ($DebugConsole) { $env:SCREENSPEECHER_BUILD_CONSOLE = '1' } else { $env:SCREENSPEECHER_BUILD_CONSOLE = '0' }
    Push-Location -LiteralPath $projectRoot
    try {
        $ErrorActionPreference = 'Continue'
        & $Python -m PyInstaller --noconfirm --clean --log-level INFO --distpath $dist --workpath $work $spec 2>&1 | ForEach-Object {
            $line = [string]$_
            Add-Content -LiteralPath $pyiLog -Value $line -Encoding UTF8
            Log INFO ("pyi: {0}" -f $line)
        }
        $rc = $LASTEXITCODE
        $ErrorActionPreference = $old
    } finally {
        Pop-Location
    }
    if ($rc -ne 0) { throw "PyInstaller failed with rc=$rc; detailed log: $pyiLog" }
    Log INFO ("PyInstaller finished; log={0}" -f $pyiLog)
    Log INFO '== STAGE 4/5: verify executable =='
    $exe = Join-Path $dist 'ScreenSpeecher.exe'
    Require-File $exe 100000000
    $hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
    $sumFile = Join-Path $dist 'SHA256SUMS.txt'
    $sumLine = "{0}  ScreenSpeecher.exe" -f $hash.ToLowerInvariant()
    Set-Content -LiteralPath $sumFile -Value $sumLine -Encoding ASCII
    $exeInfo = Get-Item -LiteralPath $exe
    Log INFO ("artifact {0} bytes={1} sha256={2}" -f $exe, $exeInfo.Length, $hash.ToLowerInvariant())
    Log INFO '== STAGE 5/5: done =='
    Log INFO ("result: OK kind={0} exe={1} sha256_file={2} log={3}" -f $resourceKey, $exe, $sumFile, $log)
    exit 0
} catch {
    Log ERROR ("result: FAIL {0}" -f $_.Exception.Message)
    Log ERROR ("log={0}" -f $log)
    exit 1
}
