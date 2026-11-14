@echo off
REM stop_engine.bat
REM NEW in RS-1 -- this file did not exist before this session. A thin
REM convenience wrapper around POST /api/stop. Note this project's own
REM documented, honest behavior (see TROUBLESHOOTING.md / README.md):
REM if a worker is mid-retry against an unreachable exchange, this may
REM report "stopping" rather than an immediate "stopped" -- that is
REM correct, not a bug in this script.
setlocal
set PORT=%QUANTEX_PORT%
if "%PORT%"=="" set PORT=5000

echo Stopping QUANTEX scanner...
where curl >nul 2>nul
if errorlevel 1 (
    echo [FAIL] curl not found on PATH. POST to this URL manually instead:
    echo        http://localhost:%PORT%/api/stop
    pause
    exit /b 1
)
curl -s -X POST http://localhost:%PORT%/api/stop
echo.
pause
