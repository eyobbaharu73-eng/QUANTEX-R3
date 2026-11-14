@echo off
REM health_check.bat
REM NEW in RS-1 -- this file did not exist before this session. A thin
REM convenience wrapper around GET /api/runtime-health, added by RS-1
REM Task 6. Requires the dashboard (run_dashboard.bat) to already be
REM running.
setlocal
set PORT=%QUANTEX_PORT%
if "%PORT%"=="" set PORT=5000

echo ============================================================
echo   QUANTEX Runtime Health Check
echo ============================================================
where curl >nul 2>nul
if errorlevel 1 (
    echo [FAIL] curl not found on PATH. Open this URL in a browser instead:
    echo        http://localhost:%PORT%/api/runtime-health
    pause
    exit /b 1
)
curl -s http://localhost:%PORT%/api/runtime-health
echo.
pause
