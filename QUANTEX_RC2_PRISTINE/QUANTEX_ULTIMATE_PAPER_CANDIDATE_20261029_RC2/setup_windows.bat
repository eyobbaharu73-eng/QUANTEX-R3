@echo off
setlocal enabledelayedexpansion
title QUANTEX Installation ^& Setup
REM Always run from the project folder, whatever directory the user launched this from.
cd /d "%~dp0"
echo ============================================================
echo   QUANTEX - Installation ^& Setup
echo ============================================================
echo.
echo NOTE: this script creates an ISOLATED virtual environment
echo (.venv\) rather than installing into your system Python.
echo This is a deliberate change from the previous install script,
echo which installed directly into your global Python and could
echo silently conflict with packages from other, unrelated
echo projects already on your system.
echo.

set LOGFILE=installation_setup_log.txt
echo QUANTEX installation log - %DATE% %TIME% > "%LOGFILE%"

REM -- Step 1-2: Find a 64-bit Python 3.12 interpreter ----------------
REM The python.exe first on PATH is NOT trusted (it may be 3.13). The py
REM launcher is asked for 3.12 explicitly, then PATH python is accepted
REM only if it is itself 64-bit 3.12. Other Python versions stay installed.
echo [1/9] Detecting Python...
set "PY312="
where py >nul 2>>"%LOGFILE%"
if not errorlevel 1 (
    for /f "delims=" %%p in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do set "PY312=%%p"
)
if defined PY312 (
    "%PY312%" -c "import sys; sys.exit(0 if (sys.version_info[:2]==(3,12) and sys.maxsize>2**32) else 1)" >nul 2>&1
    if errorlevel 1 set "PY312="
)
if not defined PY312 (
    where python >nul 2>>"%LOGFILE%"
    if not errorlevel 1 (
        python -c "import sys; sys.exit(0 if (sys.version_info[:2]==(3,12) and sys.maxsize>2**32) else 1)" >nul 2>&1
        if not errorlevel 1 (
            for /f "delims=" %%p in ('python -c "import sys; print(sys.executable)"') do set "PY312=%%p"
        )
    )
)
set "PYVER=none found"
del "%TEMP%\qtx_pyver.txt" 2>nul
if not defined PY312 (
    where python >nul 2>>"%LOGFILE%"
    if not errorlevel 1 python --version > "%TEMP%\qtx_pyver.txt" 2>&1
    if exist "%TEMP%\qtx_pyver.txt" set /p PYVER=<"%TEMP%\qtx_pyver.txt"
    call :FAIL "Unsupported Python version (!PYVER!)" ^
        "py -3.12 --version" ^
        "No 64-bit Python 3.12.x was found. requirements.txt is pinned to exact versions that need Python 3.12.x (numpy==2.5.2 and xgboost==3.4.1). Install 64-bit Python 3.12 from https://python.org - your other Python versions can stay installed; this script finds 3.12 through the py launcher. Run py -0p to list installed Pythons."
    exit /b 1
)
"%PY312%" --version > "%TEMP%\qtx_pyver.txt" 2>&1
set /p PYVER=<"%TEMP%\qtx_pyver.txt"
echo       Found: %PYVER%  (%PY312%)
echo Found: %PYVER%  (%PY312%) >> "%LOGFILE%"
echo.

REM -- Step 3: Verify the selected interpreter ------------------------
echo [2/9] Checking Python version is supported...
"%PY312%" -c "import sys; sys.exit(0 if (sys.version_info[:2]==(3,12) and sys.maxsize>2**32) else 1)" 2>>"%LOGFILE%"
if errorlevel 1 (
    call :FAIL "Unsupported Python version (%PYVER%)" ^
        "%PY312% --version" ^
        "The selected interpreter is not 64-bit Python 3.12.x."
    exit /b 1
)
echo       OK - 64-bit Python 3.12 selected.
echo.

REM -- System requirements (Windows version, 64-bit, RAM, disk) --------
echo [2b/9] Checking system requirements...
"%PY312%" check_system.py >>"%LOGFILE%" 2>&1
"%PY312%" check_system.py
if errorlevel 1 (
    call :FAIL "System requirements not met" ^
        "%PY312% check_system.py" ^
        "See the FAIL lines above (Windows 10/11 x64, 64-bit Python 3.12, >=4 GB RAM, >=3 GB free disk)."
    exit /b 1
)
echo.

REM -- Step 4: Create a virtual environment ----------------------------
echo [3/9] Creating virtual environment (.venv)...
if exist .venv (
    echo       .venv already exists, reusing it.
) else (
    "%PY312%" -m venv .venv 2>>"%LOGFILE%"
    if errorlevel 1 (
        call :FAIL "Failed to create virtual environment" ^
            "%PY312% -m venv .venv" ^
            "See %LOGFILE% for the full error. A common cause on Windows is insufficient disk space or permissions in this folder."
        exit /b 1
    )
)
echo       OK
echo.

REM -- Step 5: Locate the venv's own python.exe (used directly for every
REM subsequent command -- more robust than relying on activation state
REM persisting across the whole script; setup.ps1 does exactly the same) --
echo [4/9] Locating virtual environment interpreter...
if not exist .venv\Scripts\python.exe (
    call :FAIL "Virtual environment appears incomplete" ^
        ".venv\Scripts\python.exe" ^
        "'.venv\Scripts\python.exe' does not exist after venv creation. Delete the .venv folder and re-run this script."
    exit /b 1
)
REM A pre-existing .venv may have been built by a different Python.
.venv\Scripts\python.exe -c "import sys; sys.exit(0 if sys.version_info[:2]==(3,12) and sys.maxsize>2**32 else 1)" 2>>"%LOGFILE%"
if errorlevel 1 (
    call :FAIL "The .venv folder was NOT created by 64-bit Python 3.12" ^
        ".venv\Scripts\python.exe --version" ^
        "Delete the .venv folder and re-run this script (it finds Python 3.12 automatically)."
    exit /b 1
)
echo       OK (venv interpreter verified: Python 3.12, 64-bit)
echo.

REM -- Step 6: Upgrade pip/setuptools/wheel ----------------------------
echo [5/9] Upgrading pip, setuptools, wheel...
.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel >>"%LOGFILE%" 2>&1
if errorlevel 1 (
    call :FAIL "Failed to upgrade pip/setuptools/wheel" ^
        ".venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel" ^
        "See %LOGFILE% for the full error output."
    exit /b 1
)
echo       OK
echo.

REM -- Step 7: Install dependencies ------------------------------------
echo [6/9] Installing dependencies from requirements-dev.txt...
echo       (this can take several minutes the first time, especially
echo        for xgboost/lightgbm - please wait)
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt >>"%LOGFILE%" 2>&1
if errorlevel 1 (
    REM Try to pull out the specific failing package line for the
    REM operator-facing summary, without hiding the full log.
    findstr /C:"ERROR:" "%LOGFILE%" > "%TEMP%\quantex_pip_errors.txt" 2>nul
    set FAILDETAIL=see %LOGFILE% for the full error
    for /f "delims=" %%e in ('findstr /C:"ERROR:" "%LOGFILE%" 2^>nul') do (
        if "!FAILDETAIL!"=="see %LOGFILE% for the full error" set FAILDETAIL=%%e
    )
    call :FAIL "pip install -r requirements-dev.txt failed" ^
        ".venv\Scripts\python.exe -m pip install -r requirements-dev.txt" ^
        "!FAILDETAIL! -- full output in %LOGFILE%"
    exit /b 1
)
echo       OK
echo.

REM -- Step 8: Check installation status -------------------------------
echo [7/9] Checking installation status...
.venv\Scripts\python.exe diagnose_installation.py >>"%LOGFILE%" 2>&1
echo       Diagnostic report written to installation_diagnostic_report.txt
echo.

REM -- Step 9: Import/dependency smoke test ----------------------------
echo [8/9] Running import smoke test...
.venv\Scripts\python.exe verify_installation.py
if errorlevel 1 (
    call :FAIL "Import smoke test failed" ^
        ".venv\Scripts\python.exe verify_installation.py" ^
        "Required functionality is missing or broken -- see the [CORE]/[WEB]/[DATA] sections above for exactly which check failed."
    exit /b 1
)
echo.

REM -- Step 10: py_compile every project file as a final syntax check --
echo [9/9] Compiling all project files...
.venv\Scripts\python.exe -m py_compile app.py quantex_engine.py multi_symbol.py historical_data_acquisition.py historical_dataset_loader.py check_system.py quantex_connectivity_check.py 2>>"%LOGFILE%"
if errorlevel 1 (
    call :FAIL "One or more project files failed to compile" ^
        ".venv\Scripts\python.exe -m py_compile app.py quantex_engine.py multi_symbol.py ..." ^
        "See %LOGFILE% for the exact file and line."
    exit /b 1
)
echo       OK
echo.

echo ============================================================
echo   QUANTEX INSTALLATION SUCCEEDED
echo ============================================================
echo Python: %PYVER%
echo Virtual environment: .venv\
echo Diagnostic report:   installation_diagnostic_report.txt
echo.
echo Next steps (run from this folder; no activation needed -- always use the .venv interpreter):
echo     .venv\Scripts\python.exe stage_v_validation.py --strict
echo     .venv\Scripts\python.exe quantex_connectivity_check.py
echo     .venv\Scripts\python.exe app.py        (or double-click run_dashboard.bat)
echo (dashboard starts in safe paper-trading mode by default --
echo  dry_run=True, market_data_mode=public, testnet=False --
echo  see docs/INSTALLATION.md)
echo ============================================================
pause
exit /b 0

:FAIL
set "F1=%~1"
set "F2=%~2"
set "F3=%~3"
echo.
echo ========================================
echo   QUANTEX INSTALLATION FAILED
echo ========================================
echo.
echo Python: !PYVER!
echo.
echo Failed step:
echo   !F1!
echo.
echo Command:
echo   !F2!
echo.
echo Error:
echo   !F3!
echo.
echo Diagnostic report (if it was reached): installation_diagnostic_report.txt
echo Full log: %LOGFILE%
echo.
echo Please send %LOGFILE% (and installation_diagnostic_report.txt if it
echo exists) when requesting support.
echo ========================================
pause
exit /b 1
