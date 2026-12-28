[CmdletBinding()]
param(
    [switch]$NoLaunch,
    [switch]$RecreateVenv
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Root = $PSScriptRoot
if (-not $Root) { $Root = Split-Path -Parent $MyInvocation.MyCommand.Path }
$Root = (Resolve-Path -LiteralPath $Root).Path

$TempDir = Join-Path $env:TEMP 'ScreenSpeecher-install'
if (-not (Test-Path -LiteralPath $TempDir)) {
    New-Item -ItemType Directory -Path $TempDir -Force | Out-Null
}
$Stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$LogFile = Join-Path $TempDir ("install-{0}.log" -f $Stamp)
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:LogFile = $LogFile
$script:Utf8NoBom = $Utf8NoBom
$script:TempDir = $TempDir
$script:Stamp = $Stamp
$script:StepCounter = 0
$script:TotalSteps = 6
$script:StartTime = Get-Date

function Write-Log {
    param(
        [Parameter(Mandatory = $true)][string]$Level,
        [Parameter(Mandatory = $true)][string]$Message
    )
    $line = '[{0}] {1,-5} {2}' -f (Get-Date -Format 'HH:mm:ss'), $Level, $Message
    Write-Host $line
    try {
        [System.IO.File]::AppendAllText($script:LogFile, $line + [Environment]::NewLine, $script:Utf8NoBom)
    } catch {
        Write-Host ("[{0}] ERROR cannot write install log: {1}" -f (Get-Date -Format 'HH:mm:ss'), $_.Exception.Message)
    }
}

function Start-Stage {
    param([Parameter(Mandatory = $true)][string]$Title)
    $script:StepCounter = $script:StepCounter + 1
    Write-Log INFO ("== STAGE {0}/{1}: {2} ==" -f $script:StepCounter, $script:TotalSteps, $Title)
}

function Join-Arguments {
    param([string[]]$Arguments)
    $parts = @()
    foreach ($a in @($Arguments)) {
        if ($null -eq $a) { continue }
        if ($a -match '[\s"]') {
            $parts += '"' + ($a -replace '"', '\"') + '"'
        } else {
            $parts += $a
        }
    }
    return ($parts -join ' ')
}

function Invoke-Capture {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @()
    )
    $outFile = [System.IO.Path]::GetTempFileName()
    $errFile = [System.IO.Path]::GetTempFileName()
    try {
        $argLine = Join-Arguments $ArgumentList
        $p = Start-Process -FilePath $FilePath -ArgumentList $argLine -Wait -PassThru -NoNewWindow -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        $out = [System.IO.File]::ReadAllText($outFile, [System.Text.Encoding]::UTF8)
        $err = [System.IO.File]::ReadAllText($errFile, [System.Text.Encoding]::UTF8)
        return @{ ExitCode = $p.ExitCode; Output = (($out + $err).Trim()) }
    } catch {
        return @{ ExitCode = 127; Output = $_.Exception.Message }
    } finally {
        Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-LoggedProcess {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [Parameter(Mandatory = $true)][string]$Activity,
        [int]$TimeoutSec = 1800,
        [int]$HeartbeatSec = 20,
        [string]$WorkingDirectory = ''
    )
    $safeName = (($Activity -replace '[^A-Za-z0-9]+', '-').Trim('-'))
    $outFile = Join-Path $script:TempDir ("{0}-{1}.out.log" -f $safeName, $script:Stamp)
    $errFile = Join-Path $script:TempDir ("{0}-{1}.err.log" -f $safeName, $script:Stamp)
    $argLine = Join-Arguments $ArgumentList
    Write-Log INFO ("step start: {0}" -f $Activity)
    Write-Log INFO ("command: {0} {1}" -f $FilePath, $argLine)
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $sp = @{
        FilePath = $FilePath
        ArgumentList = $argLine
        PassThru = $true
        NoNewWindow = $true
        RedirectStandardOutput = $outFile
        RedirectStandardError = $errFile
    }
    if ($WorkingDirectory) { $sp['WorkingDirectory'] = $WorkingDirectory }
    $proc = Start-Process @sp
    # Keep the process handle open so ExitCode is available after the process exits.
    $null = $proc.Handle
    $lastBeat = Get-Date
    $timedOut = $false
    while (-not $proc.HasExited) {
        Start-Sleep -Milliseconds 1000
        if (((Get-Date) - $lastBeat).TotalSeconds -ge $HeartbeatSec) {
            Write-Log INFO ("still running: {0}, elapsed {1:N0}s, timeout {2}s" -f $Activity, $sw.Elapsed.TotalSeconds, $TimeoutSec)
            $lastBeat = Get-Date
        }
        if ($sw.Elapsed.TotalSeconds -ge $TimeoutSec) {
            $timedOut = $true
            try { $proc.Kill() } catch { Write-Log WARN ("failed to kill timed out process: {0}" -f $_.Exception.Message) }
            break
        }
    }
    if (-not $timedOut) {
        try { $proc.WaitForExit() } catch { Write-Log WARN ("wait for exit failed: {0}" -f $_.Exception.Message) }
    }
    $rc = 124
    if (-not $timedOut) {
        try { $rc = $proc.ExitCode } catch { $rc = 127 }
    }
    $sw.Stop()
    foreach ($f in @($outFile, $errFile)) {
        if (-not (Test-Path -LiteralPath $f)) { continue }
        try {
            $text = [System.IO.File]::ReadAllText($f, [System.Text.Encoding]::UTF8)
            if ($text) {
                $text = $text.Replace("`r", "`n")
                foreach ($line in ($text -split "`n")) {
                    if ($line.Trim().Length -gt 0) {
                        Write-Log INFO ("[{0}] {1}" -f $Activity, $line.TrimEnd())
                    }
                }
            }
        } catch {
            Write-Log WARN ("cannot read process output {0}: {1}" -f $f, $_.Exception.Message)
        }
    }
    if ($timedOut) {
        Write-Log ERROR ("step timeout: {0} after {1}s" -f $Activity, $TimeoutSec)
        throw ("timeout after {0}s: {1}" -f $TimeoutSec, $Activity)
    }
    if ($rc -ne 0) {
        Write-Log ERROR ("step failed: {0}, rc={1}, elapsed={2:N1}s, stdout={3}, stderr={4}" -f $Activity, $rc, $sw.Elapsed.TotalSeconds, $outFile, $errFile)
        throw ("command failed rc={0}: {1}" -f $rc, $Activity)
    }
    Write-Log INFO ("step done: {0}, rc=0, elapsed={1:N1}s" -f $Activity, $sw.Elapsed.TotalSeconds)
}

function Invoke-CommandWithRetries {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [Parameter(Mandatory = $true)][string]$Activity,
        [int]$Attempts = 3,
        [int]$DelaySec = 15,
        [int]$TimeoutSec = 1800,
        [int]$HeartbeatSec = 20,
        [string]$WorkingDirectory = ''
    )
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            Invoke-LoggedProcess -FilePath $FilePath -ArgumentList $ArgumentList -Activity ("{0} (attempt {1}/{2})" -f $Activity, $attempt, $Attempts) -TimeoutSec $TimeoutSec -HeartbeatSec $HeartbeatSec -WorkingDirectory $WorkingDirectory
            return
        } catch {
            if ($attempt -ge $Attempts) { throw }
            Write-Log WARN ("{0} attempt {1}/{2} failed: {3}; retrying in {4}s" -f $Activity, $attempt, $Attempts, $_.Exception.Message, $DelaySec)
            Start-Sleep -Seconds $DelaySec
        }
    }
}

$exitCode = 0
try {
    Write-Log INFO ("start: root={0}, log={1}, powershell={2}" -f $Root, $LogFile, $PSVersionTable.PSVersion)
    Write-Log INFO ("options: NoLaunch={0}, RecreateVenv={1}" -f $NoLaunch, $RecreateVenv)
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'

    Start-Stage 'locating Python 3.13'
    $pyExe = $null
    $pyArgs = @()
    $pyLabel = ''

    $pyCmd = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyCmd) {
        $probe = Invoke-Capture -FilePath $pyCmd.Source -ArgumentList @('-3.13', '--version')
        if ($probe.ExitCode -eq 0 -and $probe.Output -match 'Python 3\.13\.') {
            $pyExe = $pyCmd.Source
            $pyArgs = @('-3.13')
            $pyLabel = "$($pyCmd.Source) -3.13"
            Write-Log INFO ("found Python 3.13 via launcher: {0} ({1})" -f $pyLabel, ($probe.Output -replace '\s+', ' '))
        }
    }

    if (-not $pyExe) {
        $fixedCandidates = @(
            'C:\Python\Python313\python.exe',
            (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
            (Join-Path $env:ProgramFiles 'Python313\python.exe')
        )
        foreach ($cand in $fixedCandidates) {
            if (-not (Test-Path -LiteralPath $cand)) { continue }
            $probe = Invoke-Capture -FilePath $cand -ArgumentList @('--version')
            if ($probe.ExitCode -eq 0 -and $probe.Output -match 'Python 3\.13\.') {
                $pyExe = $cand
                $pyArgs = @()
                $pyLabel = $cand
                Write-Log INFO ("found Python 3.13: {0} ({1})" -f $pyLabel, ($probe.Output -replace '\s+', ' '))
                break
            }
            Write-Log WARN ("candidate is not Python 3.13: {0} ({1})" -f $cand, ($probe.Output -replace '\s+', ' '))
        }
    }

    if (-not $pyExe) {
        $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
        if ($pythonCmd) {
            $probe = Invoke-Capture -FilePath $pythonCmd.Source -ArgumentList @('--version')
            if ($probe.ExitCode -eq 0 -and $probe.Output -match 'Python 3\.13\.') {
                $pyExe = $pythonCmd.Source
                $pyArgs = @()
                $pyLabel = $pythonCmd.Source
                Write-Log INFO ("found Python 3.13 in PATH: {0}" -f $pyLabel)
            } else {
                Write-Log WARN ("python in PATH is not Python 3.13: {0} ({1})" -f $pythonCmd.Source, ($probe.Output -replace '\s+', ' '))
            }
        }
    }

    if (-not $pyExe) {
        Write-Log WARN 'Python 3.13 not found; downloading official Python 3.13.14 installer'
        $installerUrl = 'https://www.python.org/ftp/python/3.13.14/python-3.13.14-amd64.exe'
        $installerPath = Join-Path $script:TempDir 'python-3.13.14-amd64.exe'
        $needDownload = $true
        if (Test-Path -LiteralPath $installerPath) {
            if ((Get-Item -LiteralPath $installerPath).Length -gt 1000000) { $needDownload = $false }
        }
        if ($needDownload) {
            $curlCmd = Get-Command curl.exe -ErrorAction SilentlyContinue
            if ($curlCmd) {
                Invoke-LoggedProcess -FilePath $curlCmd.Source -ArgumentList @('-L', '--fail', '--silent', '--show-error', '--output', $installerPath, $installerUrl) -Activity 'download Python 3.13.14 installer' -TimeoutSec 900
            } else {
                Write-Log INFO ("downloading {0} (timeout 300s)" -f $installerUrl)
                Invoke-WebRequest -Uri $installerUrl -OutFile $installerPath -UseBasicParsing -TimeoutSec 300
                Write-Log INFO ("downloaded installer: {0}" -f $installerPath)
            }
        }
        if (-not (Test-Path -LiteralPath $installerPath)) { throw ("Python installer was not downloaded: {0}" -f $installerPath) }
        Invoke-LoggedProcess -FilePath $installerPath -ArgumentList @('/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_test=0', 'Include_pip=1', 'Include_launcher=0') -Activity 'install Python 3.13.14' -TimeoutSec 1200
        $postInstallPython = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'
        if (Test-Path -LiteralPath $postInstallPython) {
            $probe = Invoke-Capture -FilePath $postInstallPython -ArgumentList @('--version')
            if ($probe.ExitCode -eq 0 -and $probe.Output -match 'Python 3\.13\.') {
                $pyExe = $postInstallPython
                $pyArgs = @()
                $pyLabel = $postInstallPython
                Write-Log INFO ("installed Python 3.13: {0} ({1})" -f $pyLabel, ($probe.Output -replace '\s+', ' '))
            }
        }
    }

    if (-not $pyExe) {
        throw 'Python 3.13 was not found and automatic installation did not succeed. Install Python 3.13.14 manually and rerun Install.cmd.'
    }
    $venvProbe = Invoke-Capture -FilePath $pyExe -ArgumentList (@($pyArgs) + @('-m', 'venv', '--help'))
    if ($venvProbe.ExitCode -ne 0) {
        throw ("Python at {0} cannot create virtual environments: {1}" -f $pyExe, ($venvProbe.Output -replace '\s+', ' '))
    }
    Write-Log INFO ("using Python 3.13: {0}" -f $pyLabel)

    Start-Stage 'preparing virtual environment'
    # Keep the environment outside the project folder. On this machine executables
    # inside the workspace run at low integrity and cannot use temp/cache folders.
    $VenvParent = Join-Path $env:LOCALAPPDATA 'ScreenSpeecher'
    $VenvDir = Join-Path $VenvParent 'ScreenSpeecherRus'
    $VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
    Write-Log INFO ("virtual environment location: {0}" -f $VenvDir)
    $recreate = [bool]$RecreateVenv
    if (-not (Test-Path -LiteralPath $VenvPython)) {
        $recreate = $true
        Write-Log INFO 'virtual environment not found; creating a new one'
    } elseif (-not $recreate) {
        $v = Invoke-Capture -FilePath $VenvPython -ArgumentList @('--version')
        if ($v.ExitCode -eq 0 -and $v.Output -match 'Python 3\.13\.') {
            Write-Log INFO ("reusing existing venv: {0} ({1})" -f $VenvDir, ($v.Output -replace '\s+', ' '))
        } else {
            $recreate = $true
            Write-Log WARN ("existing venv is not Python 3.13 or is broken: {0} ({1})" -f $VenvDir, ($v.Output -replace '\s+', ' '))
        }
    }
    if ($recreate) {
        if (Test-Path -LiteralPath $VenvDir) {
            $resolvedVenv = (Resolve-Path -LiteralPath $VenvDir).Path
            $expectedVenv = [System.IO.Path]::GetFullPath($VenvDir)
            if (-not [string]::Equals($resolvedVenv, $expectedVenv, [System.StringComparison]::OrdinalIgnoreCase)) {
                throw ("refusing to remove unexpected path: {0} (expected {1})" -f $resolvedVenv, $expectedVenv)
            }
            Write-Log INFO ("removing old virtual environment: {0}" -f $resolvedVenv)
            Remove-Item -LiteralPath $resolvedVenv -Recurse -Force
            Write-Log INFO 'old virtual environment removed'
        }
        if (-not (Test-Path -LiteralPath $VenvParent)) {
            New-Item -ItemType Directory -Path $VenvParent -Force | Out-Null
        }
        $createArgs = @($pyArgs) + @('-m', 'venv', $VenvDir)
        Invoke-LoggedProcess -FilePath $pyExe -ArgumentList $createArgs -Activity 'create virtual environment' -TimeoutSec 300
    }
    if (-not (Test-Path -LiteralPath $VenvPython)) { throw ("virtual environment python not found: {0}" -f $VenvPython) }
    $pipProbe = Invoke-Capture -FilePath $VenvPython -ArgumentList @('-m', 'pip', '--version')
    if ($pipProbe.ExitCode -ne 0) {
        Write-Log WARN ("pip is missing in the venv ({0}); running ensurepip" -f ($pipProbe.Output -replace '\s+', ' '))
        Invoke-LoggedProcess -FilePath $VenvPython -ArgumentList @('-m', 'ensurepip', '--default-pip') -Activity 'bootstrap pip in virtual environment' -TimeoutSec 300
    }
    $venvVersion = Invoke-Capture -FilePath $VenvPython -ArgumentList @('--version')
    Write-Log INFO ("virtual environment ready: {0} ({1})" -f $VenvDir, ($venvVersion.Output -replace '\s+', ' '))

    Start-Stage 'installing Python dependencies'
    $requirementsFile = Join-Path $Root 'requirements.txt'
    if (-not (Test-Path -LiteralPath $requirementsFile)) { throw ("requirements.txt not found: {0}" -f $requirementsFile) }
    $buildToolsArgs = @(
        '-m', 'pip', 'install',
        '--upgrade',
        '--disable-pip-version-check',
        '--progress-bar', 'off',
        '--timeout', '60',
        '--retries', '5',
        'pip',
        'setuptools==78.1.0',
        'wheel'
    )
    Invoke-CommandWithRetries -FilePath $VenvPython -ArgumentList $buildToolsArgs -Activity 'install build tools' -Attempts 3 -TimeoutSec 900 -WorkingDirectory $script:TempDir

    $pipArgs = @(
        '-m', 'pip', 'install',
        '--disable-pip-version-check',
        '--progress-bar', 'off',
        '--timeout', '60',
        '--retries', '5',
        '--no-build-isolation',
        '--extra-index-url', 'https://download.pytorch.org/whl/cpu',
        '-r', $requirementsFile
    )
    Invoke-CommandWithRetries -FilePath $VenvPython -ArgumentList $pipArgs -Activity 'pip install requirements' -Attempts 3 -TimeoutSec 3600 -WorkingDirectory $script:TempDir
    Invoke-LoggedProcess -FilePath $VenvPython -ArgumentList @('-m', 'pip', 'check') -Activity 'pip check' -TimeoutSec 120 -WorkingDirectory $script:TempDir

    Start-Stage 'preparing Russian dictionary'
    $dictScript = Join-Path $Root 'fetch_dict.py'
    if (-not (Test-Path -LiteralPath $dictScript)) { throw ("fetch_dict.py not found: {0}" -f $dictScript) }
    Invoke-LoggedProcess -FilePath $VenvPython -ArgumentList @($dictScript) -Activity 'prepare Russian dictionary' -TimeoutSec 900

    Start-Stage 'preloading RUAccent stress model'
    Write-Log INFO 'the first run downloads about 142 MB into %LOCALAPPDATA%\ScreenSpeecher\ruaccent; timeout 1800s'
    $warmArgs = @('-m', 'screenspeecher.warm')
    Invoke-CommandWithRetries -FilePath $VenvPython -ArgumentList $warmArgs -Activity 'preload RUAccent stress model' -Attempts 3 -TimeoutSec 1800 -WorkingDirectory $Root

    Start-Stage 'verifying installation'
    $verifyFile = Join-Path $script:TempDir ("verify-{0}.py" -f $script:Stamp)
    $verifyCode = @'
import importlib
import sys
import time
import traceback

root = sys.argv[1]
sys.path.insert(0, root)
modules = [
    'tkinter', 'pyautogui', 'easyocr', 'soundfile', 'torch', 'torchvision',
    'keyboard', 'PIL', 'loguru', 'num2words', 'sounddevice', 'cv2', 'numpy',
    'ruaccent', 'onnxruntime', 'razdel', 'pymorphy3', 'psutil', 'pystray',
    'pytest',
]
failed = []
for name in modules:
    t0 = time.time()
    try:
        importlib.import_module(name)
        print('IMPORT OK %s %.2fs' % (name, time.time() - t0))
    except Exception:
        failed.append(name)
        print('IMPORT FAIL %s' % name)
        print(traceback.format_exc())
try:
    t0 = time.time()
    from screenspeecher.stresser import load_ruaccent_stresser, RuAccentStresser
    from screenspeecher.esrgan import RRDBNet, RealESRGANUpsampler
    print('IMPORT OK stresser/esrgan symbols %.2fs' % (time.time() - t0))
except Exception:
    failed.append('screenspeecher-stresser-esrgan-symbols')
    print('IMPORT FAIL stresser/esrgan symbols')
    print(traceback.format_exc())
try:
    t0 = time.time()
    import ScreenSpeecher
    print('IMPORT OK ScreenSpeecher module %.2fs' % (time.time() - t0))
except Exception:
    failed.append('ScreenSpeecher-module')
    print('IMPORT FAIL ScreenSpeecher module')
    print(traceback.format_exc())
if failed:
    print('VERIFY FAIL failed=%s' % ','.join(failed))
    sys.exit(1)
print('VERIFY OK checked=%d' % (len(modules) + 2))
'@
    [System.IO.File]::WriteAllText($verifyFile, $verifyCode, $script:Utf8NoBom)
    Invoke-LoggedProcess -FilePath $VenvPython -ArgumentList @($verifyFile, $Root) -Activity 'verify imports' -TimeoutSec 900

    Write-Log INFO ("installation verified, venv={0}" -f $VenvDir)
    if (-not $NoLaunch) {
        $appPath = Join-Path $Root 'ScreenSpeecher.py'
        Write-Log INFO ("launching application: {0} {1}" -f $VenvPython, $appPath)
        Write-Log INFO 'application is running; close its window to return to this installer'
        $appProcess = Start-Process -FilePath $VenvPython -ArgumentList (Join-Arguments @($appPath)) -WorkingDirectory $Root -NoNewWindow -PassThru -Wait
        $appRc = $appProcess.ExitCode
        if ($appRc -ne 0) { throw ("application exited with code {0}" -f $appRc) }
        Write-Log INFO 'application closed normally'
    } else {
        Write-Log INFO 'application launch skipped (-NoLaunch)'
    }

    $elapsed = (Get-Date) - $script:StartTime
    Write-Log INFO ("RESULT: OK, elapsed={0:N0}s, venv={1}, log={2}" -f $elapsed.TotalSeconds, $VenvDir, $LogFile)
    $exitCode = 0
} catch {
    Write-Log ERROR ("RESULT: FAIL, {0}" -f $_.Exception.Message)
    if ($_.ScriptStackTrace) { Write-Log ERROR ("stack: {0}" -f ($_.ScriptStackTrace -replace "\r?\n", ' | ')) }
    Write-Log ERROR ("log file: {0}" -f $LogFile)
    $exitCode = 1
}

exit $exitCode
