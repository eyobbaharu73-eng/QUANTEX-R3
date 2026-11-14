@echo off
setlocal
title QUANTEX Stage F1 - Multi-Symbol Research Scanner
cd /d "%~dp0"

echo ============================================================
echo   QUANTEX Stage F1 - Multi-Symbol Research Scanner
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [FAIL] .venv not found or incomplete.
    echo        Run setup_windows.bat first -- it creates the isolated
    echo        virtual environment every other step here depends on.
    echo        (This project intentionally has ONE canonical install
    echo        path: setup_windows.bat / setup.ps1. Installing into
    echo        your global Python is no longer supported, to avoid
    echo        silently conflicting with unrelated projects on this
    echo        machine.)
    pause
    exit /b 1
)

echo Running pre-flight checks...
.venv\Scripts\python.exe setup_check.py
if errorlevel 1 (
    echo.
    echo [FAIL] Setup check failed - see above. Run setup_windows.bat to
    echo        fix missing dependencies.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   Starting dashboard server...
echo   The scanner itself does NOT start automatically - use the
echo   Control tab in your browser (or POST /api/start) once the
echo   dashboard is up.
echo ============================================================
echo.

.venv\Scripts\python.exe app.py

echo.
echo Server stopped.
pause
