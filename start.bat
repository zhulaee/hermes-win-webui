@echo off
REM Hermes Web UI -- Windows launcher (equivalent to start.sh on Linux/macOS)

set "REPO_ROOT=%~dp0"
set "REPO_ROOT=%REPO_ROOT:~0,-1%"

REM Load .env if it exists (skip UID/GID vars that bash exports)
if exist "%REPO_ROOT%\.env" (
    for /f "usebackq tokens=1,* delims==" %%a in ("%REPO_ROOT%\.env") do (
        echo %%a | findstr /i "UID GID EUID EGID PPID" >nul
        if errorlevel 1 (
            set "%%a=%%b"
        )
    )
)

set "PYTHON=%HERMES_WEBUI_PYTHON%"
if not defined PYTHON (
    where python >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        set "PYTHON=python"
    ) else (
        where python3 >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            set "PYTHON=python3"
        ) else (
            echo [XX] Python 3 is required to run bootstrap.py >&2
            exit /b 1
        )
    )
)

"%PYTHON%" "%REPO_ROOT%\bootstrap.py" --no-browser %*