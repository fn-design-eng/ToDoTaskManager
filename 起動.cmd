@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if %errorlevel% equ 0 (
  py -3.12 app.py %*
) else (
  python app.py %*
)
if errorlevel 1 pause
