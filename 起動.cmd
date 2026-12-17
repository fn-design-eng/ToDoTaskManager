@echo off
setlocal
cd /d "%~dp0"
set "TTM_EXE=%~dp0dist\1.0.0-dev.2\ToDoTaskManager\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0build\native\Release\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" (
  echo Build the C++ dev version with scripts\build-cpp.ps1 first.
  pause
  exit /b 1
)
start "" "%TTM_EXE%" %*
