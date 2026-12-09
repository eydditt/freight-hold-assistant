@echo off
setlocal
cd /d "%~dp0"
set "RUNTIME_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist ".venv\Scripts\python.exe" goto venv
if exist "%RUNTIME_PY%" goto prepared
py -3 -m freight.server %*
goto finish
:venv
".venv\Scripts\python.exe" -m freight.server %*
goto finish
:prepared
"%RUNTIME_PY%" -m freight.server %*
:finish
if errorlevel 1 (
    echo.
    echo See README.md for dependencies, staff account creation, and simulator setup.
    pause
)
