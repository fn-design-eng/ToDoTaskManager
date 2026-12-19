@echo off
setlocal
cd /d "%~dp0"
set "TTM_EXE=%~dp0dist\1.0.2\ToDoTaskManager\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0build\native-release-1.0.2\Release\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0dist\1.0.2-dev.1\ToDoTaskManager\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0build\native-release-1.0.2-dev.1\Release\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0dist\1.0.1\ToDoTaskManager\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0build\native-release-1.0.1\Release\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0dist\1.0.1-dev.3\ToDoTaskManager\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" set "TTM_EXE=%~dp0build\native-release-1.0.1-dev.3\Release\ToDoTaskManager.exe"
if not exist "%TTM_EXE%" (
  echo Build the C++ version with scripts\build-cpp.ps1 first.
  pause
  exit /b 1
)
start "" "%TTM_EXE%" %*
