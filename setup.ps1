# One-step setup. Safe to run again: it keeps your settings, recordings and clips.
param(
    [switch]$NoAutoStart  # set everything up, but don't start recording automatically
)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$ObsVersion = '33.0.3'
$ObsUrl = "https://github.com/obsproject/obs-studio/releases/download/$ObsVersion/OBS-Studio-$ObsVersion-Windows-x64.zip"
$ObsSha256 = '18a68c325adbda6f6082d5281021a8d1e35a6432842800618e8690b71925c107'  # from the release notes
$TaskName = 'Valorant-Recorder'
$Config = Join-Path $PSScriptRoot 'config.toml'

function Find-Python {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:ProgramFiles 'Python312\python.exe')
    )
    # The WindowsApps "python" only opens the Microsoft Store, so it is skipped.
    $candidates += Get-Command python -All -ErrorAction SilentlyContinue |
        Where-Object Source -notlike '*WindowsApps*' | ForEach-Object Source
    foreach ($path in $candidates) {
        if (-not (Test-Path $path)) { continue }
        & $path -c 'import sys; sys.exit(sys.version_info < (3, 11))'
        if ($LASTEXITCODE -eq 0) { return $path }
    }
}

function Install-Obs([string]$Folder) {
    $zip = Join-Path ([IO.Path]::GetTempPath()) "obs-$ObsVersion-$PID.zip"
    try {
        Invoke-WebRequest $ObsUrl -OutFile $zip -UseBasicParsing -TimeoutSec 900
        if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $ObsSha256) {
            throw 'The OBS download is damaged. Check your internet connection and run setup again.'
        }
        New-Item -ItemType Directory -Force $Folder | Out-Null
        tar.exe -xf $zip -C $Folder
        if ($LASTEXITCODE) { throw "OBS could not be unpacked (exit code $LASTEXITCODE)." }
    } finally {
        if (Test-Path $zip) { Remove-Item $zip }
    }
}

try {
    if (Get-Process 'VALORANT-Win64-Shipping', obs64 -ErrorAction SilentlyContinue) {
        throw 'Please close Valorant and OBS first, then run setup again.'
    }

    Write-Host '1/5  Checking for Python...'
    $python = Find-Python
    if (-not $python) {
        Write-Host '     Installing Python (this can take a few minutes)...'
        winget install --id Python.Python.3.12 --source winget --scope user --silent `
            --accept-package-agreements --accept-source-agreements | Out-Null
        $python = Find-Python
        if (-not $python) { throw 'Python could not be installed. Get it from python.org, then run setup again.' }
    }

    Write-Host '2/5  Getting the clip maker (this can take a minute)...'
    $venv = Join-Path $PSScriptRoot '.venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (-not (Test-Path $venvPython)) {
        & $python -m venv $venv
        if ($LASTEXITCODE) { throw "The clip maker's folder could not be created." }
    }
    & $venvPython -m pip install --quiet --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
    if ($LASTEXITCODE) { throw 'The clip maker could not be installed. Check your internet connection and run setup again.' }

    Write-Host '3/5  Saving your settings...'
    if (-not (Test-Path $Config)) { Copy-Item (Join-Path $PSScriptRoot 'config.example.toml') $Config }
    $recorder = Join-Path $PSScriptRoot 'recorder'
    $obsDir = & $python -c "import sys; sys.path.insert(0, sys.argv[1]); from settings import load; print(load().obs_dir)" $recorder
    if ($LASTEXITCODE) { throw 'Fix config.toml (see the message above), then run setup again.' }

    Write-Host '4/5  Getting OBS, the recording program...'
    if (-not (Test-Path (Join-Path $obsDir 'bin\64bit\obs64.exe'))) {
        Write-Host '     Downloading about 225 MB...'
        Install-Obs $obsDir
    }
    & $python (Join-Path $recorder 'configure_obs.py')
    if ($LASTEXITCODE) { throw 'OBS could not be set up (see the message above).' }

    if ($NoAutoStart) {
        Write-Host '5/5  Skipped automatic recording, as asked.'
        exit 0
    }
    Write-Host '5/5  Turning on automatic recording...'
    $user = "$env:USERDOMAIN\$env:USERNAME"
    $action = New-ScheduledTaskAction -Execute (Join-Path (Split-Path $python) 'pythonw.exe') `
        -Argument "`"$(Join-Path $recorder 'watch.py')`"" -WorkingDirectory $recorder
    $options = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    # Interactive, because OBS can only record from your own desktop session.
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    if (Get-ScheduledTask $TaskName -ErrorAction SilentlyContinue) { Stop-ScheduledTask $TaskName }
    Register-ScheduledTask $TaskName -Force -Action $action -Settings $options -Principal $principal `
        -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $user) `
        -Description 'Waits for Valorant, then records it with OBS until it closes.' | Out-Null
    Start-ScheduledTask $TaskName
    Start-Sleep 3
    if ((Get-ScheduledTask $TaskName).State -ne 'Running') {
        throw "Automatic recording did not start. Details: $(Join-Path $obsDir 'watcher.log')"
    }
    Write-Host "`nAll set. Open Valorant and it records by itself. Close it and your clips are made." -ForegroundColor Green
    Write-Host 'To choose which kills are clipped or how many games are kept, double-click settings.bat.'
} catch {
    Write-Host "`nSetup stopped: $_" -ForegroundColor Red
    exit 1
}
