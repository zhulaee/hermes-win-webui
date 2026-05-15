@echo off
REM Hermes Web UI -- Windows process control script (equivalent to ctl.sh)
REM Usage: ctl.bat <command> [args]
REM Commands: start, stop, restart, status, logs

setlocal enabledelayedexpansion

set "REPO_ROOT=%~dp0"
set "REPO_ROOT=%REPO_ROOT:~0,-1%"

set "HERMES_HOME=%HERMES_HOME%"
if not defined HERMES_HOME (
    for /f "tokens=2" %%u in ('whoami /user /fo:csv /nh') do (
        set "USERPROFILE=%USERPROFILE%"
    )
    set "HERMES_HOME=%USERPROFILE%\.hermes"
)

set "PID_FILE=%HERMES_WEBUI_PID_FILE%"
if not defined PID_FILE set "PID_FILE=%HERMES_HOME%\webui.pid"

set "LOG_FILE=%HERMES_WEBUI_LOG_FILE%"
if not defined LOG_FILE set "LOG_FILE=%HERMES_HOME%\webui.log"

set "STATE_FILE=%HERMES_WEBUI_CTL_STATE_FILE%"
if not defined STATE_FILE set "STATE_FILE=%HERMES_HOME%\webui.ctl.env"

set "DEFAULT_STATE_DIR=%HERMES_WEBUI_STATE_DIR%"
if not defined DEFAULT_STATE_DIR set "DEFAULT_STATE_DIR=%HERMES_HOME%\webui"

set "CMD=%~1"
if "%CMD%"=="" goto usage

if "%CMD%"=="start" goto cmd_start
if "%CMD%"=="stop" goto cmd_stop
if "%CMD%"=="restart" goto cmd_restart
if "%CMD%"=="status" goto cmd_status
if "%CMD%"=="logs" goto cmd_logs
if "%CMD%"=="-h" goto usage
if "%CMD%"=="--help" goto usage
if "%CMD%"=="help" goto usage
echo Unknown command: %CMD% >&2
exit /b 1

:usage
echo Usage: ctl.bat ^<command^> [args]
echo.
echo Commands:
echo   start [args...]   Start Hermes WebUI as a background daemon
echo   stop              Stop the daemon
echo   restart [args...] Stop, then start again
echo   status            Show daemon status, host/port, log, and health
echo   logs [--lines N] [--follow^|--no-follow]
echo                     Show daemon log (defaults to tail -n 100 -f)
exit /b 0

:cmd_start
REM Load .env if exists (skip UID/GID vars)
if exist "%REPO_ROOT%\.env" (
    for /f "usebackq tokens=1,* delims==" %%a in ("%REPO_ROOT%\.env") do (
        echo %%a | findstr /i "UID GID EUID EGID PPID" >nul
        if errorlevel 1 (
            set "%%a=%%b"
        )
    )
)

if not exist "%HERMES_HOME%" mkdir "%HERMES_HOME%"
if not exist "%DEFAULT_STATE_DIR%" mkdir "%DEFAULT_STATE_DIR%"

set "CTL_HOST=%HERMES_WEBUI_HOST%"
if not defined CTL_HOST set "CTL_HOST=127.0.0.1"
set "CTL_PORT=%HERMES_WEBUI_PORT%"
if not defined CTL_PORT set "CTL_PORT=8787"

REM Check if already running
if exist "%PID_FILE%" (
    set /p existing_pid=<"%PID_FILE%"
    if defined existing_pid (
        tasklist /fi "PID eq %existing_pid%" /fo csv /nh | findstr /i "%existing_pid%" >nul
        if not errorlevel 1 (
            echo [ctl] Hermes WebUI is already running (PID %existing_pid%)
            exit /b 0
        )
        echo [ctl] Removing stale PID file
        del /f /q "%PID_FILE%" "%STATE_FILE%" >nul 2>&1
    )
)

REM Find Python
set "PYTHON_EXE=%HERMES_WEBUI_PYTHON%"
if not defined PYTHON_EXE (
    where python >nul 2>&1
    if !ERRORLEVEL! equ 0 (
        set "PYTHON_EXE=python"
    ) else (
        where python3 >nul 2>&1
        if !ERRORLEVEL! equ 0 (
            set "PYTHON_EXE=python3"
        ) else (
            echo [ctl] Python 3 is required to run bootstrap.py >&2
            exit /b 1
        )
    )
)

REM Start the process
set "STARTUP_LOG=%LOG_FILE%"
echo [ctl] Starting Hermes WebUI on http://%CTL_HOST%:%CTL_PORT%
start /b "" "%PYTHON_EXE%" "%REPO_ROOT%\bootstrap.py" --no-browser --foreground --host "%CTL_HOST%" "%CTL_PORT%" > "%STARTUP_LOG%" 2>&1

REM Get PID (Windows: use WMIC or powershell to get PID of started process)
for /f "tokens=2 delims===" %%a in ('wmic process where "commandline like '%%%PYTHON_EXE%%%bootstrap.py%%%REPO_ROOT%%%'" call getProcessId 2^>nul ^| findstr /i "ProcessId"') do (
    set "NEW_PID=%%a"
    goto :found_pid
)
echo [ctl] Started Hermes WebUI
echo [ctl] Bound: %CTL_HOST%:%CTL_PORT%
echo [ctl] Log: %LOG_FILE%
exit /b 0

:found_pid
echo !NEW_PID! > "%PID_FILE%"
(
    echo PID=!NEW_PID!
    echo REPO_ROOT=%REPO_ROOT%
    echo PYTHON_EXE=%PYTHON_EXE%
    echo HOST=%CTL_HOST%
    echo PORT=%CTL_PORT%
    echo LOG_FILE=%LOG_FILE%
    echo STATE_DIR=%DEFAULT_STATE_DIR%
) > "%STATE_FILE%"

echo [ctl] Started Hermes WebUI (PID !NEW_PID!)
echo [ctl] Bound: %CTL_HOST%:%CTL_PORT%
echo [ctl] Log: %LOG_FILE%
exit /b 0

:cmd_stop
if not exist "%PID_FILE%" (
    echo [ctl] Hermes WebUI is stopped
    if exist "%PID_FILE%" del /f /q "%PID_FILE%" >nul 2>&1
    exit /b 0
)

set /p pid=<"%PID_FILE%"
if not defined pid (
    echo [ctl] Hermes WebUI is stopped
    exit /b 0
)

tasklist /fi "PID eq %pid%" /fo csv /nh | findstr /i "%pid%" >nul
if errorlevel 1 (
    echo [ctl] Process not found, clearing PID file
    del /f /q "%PID_FILE%" "%STATE_FILE%" >nul 2>&1
    exit /b 0
)

echo [ctl] Stopping Hermes WebUI (PID %pid%)
taskkill /pid %pid% /f >nul 2>&1

REM Wait for process to exit
for /L %%i in (1,1,50) do (
    tasklist /fi "PID eq %pid%" /fo csv /nh | findstr /i "%pid%" >nul
    if errorlevel 1 goto stopped
    timeout /t 1 /nobreak >nul
)

REM Force kill
taskkill /pid %pid% /f >nul 2>&1

:stopped
if exist "%PID_FILE%" del /f /q "%PID_FILE%" >nul 2>&1
if exist "%STATE_FILE%" del /f /q "%STATE_FILE%" >nul 2>&1
echo [ctl] Stopped
exit /b 0

:cmd_restart
call :cmd_stop
call :cmd_start
exit /b 0

:cmd_status
if not exist "%PID_FILE%" (
    echo [ctl] Hermes WebUI is stopped
    exit /b 0
)

set /p pid=<"%PID_FILE%"
if not defined pid (
    echo [ctl] Hermes WebUI is stopped
    exit /b 0
)

if exist "%STATE_FILE%" (
    for /f "tokens=1,* delims==" %%a in ('type "%STATE_FILE%" 2^>nul') do (
        set "%%a=%%b"
    )
)

set "HOST=%HERMES_WEBUI_HOST%"
if not defined HOST set "HOST=127.0.0.1"
set "PORT=%HERMES_WEBUI_PORT%"
if not defined PORT set "PORT=8787"

tasklist /fi "PID eq %pid%" /fo csv /nh | findstr /i "%pid%" >nul
if errorlevel 1 (
    echo [ctl] Hermes WebUI is stopped (stale PID file)
    del /f /q "%PID_FILE%" "%STATE_FILE%" >nul 2>&1
    exit /b 0
)

echo [ctl] Hermes WebUI is running
echo   PID: %pid%
echo   Bound: %HOST%:%PORT%
echo   Log: %LOG_FILE%

REM Health check via curl or powershell
where curl >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%r in ('curl -fs --max-time 2 "http://%HOST%:%PORT%/health" 2^>nul') do set "HEALTH=%%r"
    if defined HEALTH (
        echo   Health: ok
    ) else (
        echo   Health: unreachable
    )
) else (
    echo   Health: unknown (curl not found)
)
exit /b 0

:cmd_logs
set "LINES=100"
set "FOLLOW=0"
:logs_parse
if "%~1"=="" goto logs_do
if "%~1"=="--lines" (
    set "LINES=%~2"
    shift
    shift
    goto logs_parse
)
if "%~1"=="--lines=*" (
    set "LINES=%~1"
    set "LINES=!LINES:~8!"
    shift
    goto logs_parse
)
if "%~1"=="--follow" (
    set "FOLLOW=1"
    shift
    goto logs_parse
)
if "%~1"=="-f" (
    set "FOLLOW=1"
    shift
    goto logs_parse
)
if "%~1"=="--no-follow" (
    set "FOLLOW=0"
    shift
    goto logs_parse
)

:logs_do
if not exist "%LOG_FILE%" (
    echo Log file not found: %LOG_FILE%
    exit /b 1
)

if %FOLLOW% equ 1 (
    powershell -Command "Get-Content '%LOG_FILE%' -Tail %LINES% -Wait"
) else (
    powershell -Command "Get-Content '%LOG_FILE%' -Tail %LINES%"
)
exit /b 0