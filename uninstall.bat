@echo off
powershell -NoProfile -Command "Stop-ScheduledTask 'Valorant-Recorder' -ErrorAction SilentlyContinue; Unregister-ScheduledTask 'Valorant-Recorder' -Confirm:$false -ErrorAction Stop; Write-Host 'Automatic recording is off. Your recordings and clips were not touched.'"
echo.
pause
