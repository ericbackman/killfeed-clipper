@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
) else (
  ".venv\Scripts\python.exe" "recorder\change_settings.py"
)
echo.
pause
