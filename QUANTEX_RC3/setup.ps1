#Requires -Version 5.0
<#
.SYNOPSIS
    QUANTEX Installation & Setup (PowerShell)
.DESCRIPTION
    Creates an isolated virtual environment (.venv\), installs pinned
    dependencies, and runs diagnostic + smoke tests. Never fails
    silently -- every step's exact command and error are shown and
    logged to installation_setup_log.txt.
#>

$ErrorActionPreference = "Continue"  # we handle failures explicitly per step, not via a global trap
# Always run from the project folder, whatever directory the user launched this from.
Set-Location -LiteralPath $PSScriptRoot
$LogFile = "installation_setup_log.txt"
"QUANTEX installation log - $(Get-Date)" | Out-File -FilePath $LogFile -Encoding utf8

function Write-Section($text) {
    Write-Host ""
    Write-Host "============================================================"
    Write-Host "  $text"
    Write-Host "============================================================"
}

function Fail($step, $command, $errorDetail, $pythonVer) {
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Red
    Write-Host "  QUANTEX INSTALLATION FAILED" -ForegroundColor Red
    Write-Host "========================================" -ForegroundColor Red
    Write-Host ""
    Write-Host "Python: $pythonVer"
    Write-Host ""
    Write-Host "Failed step:"
    Write-Host "  $step"
    Write-Host ""
    Write-Host "Command:"
    Write-Host "  $command"
    Write-Host ""
    Write-Host "Error:"
    Write-Host "  $errorDetail"
    Write-Host ""
    Write-Host "Diagnostic report (if it was reached): installation_diagnostic_report.txt"
    Write-Host "Full log: $LogFile"
    Write-Host ""
    Write-Host "Please send $LogFile (and installation_diagnostic_report.txt if it exists)"
    Write-Host "when requesting support."
    Write-Host "========================================" -ForegroundColor Red
    exit 1
}

Write-Section "QUANTEX - Installation & Setup (PowerShell)"
Write-Host ""
Write-Host "NOTE: this script creates an ISOLATED virtual environment (.venv\)"
Write-Host "rather than installing into your system Python."
Write-Host ""

# -- Step 1-2: Find a 64-bit Python 3.12 interpreter ------------------
# The python.exe first on PATH is NOT trusted (it may be 3.13). The py
# launcher is asked for 3.12 explicitly, then PATH python is accepted only
# if it is itself 64-bit 3.12. Other Python versions can stay installed.
function Test-Py312($exe) {
    if (-not $exe) { return $false }
    $r = & $exe -c "import sys; print('OK' if (sys.version_info[:2]==(3,12) and sys.maxsize>2**32) else 'NO')" 2>$null
    return ("$r".Trim() -eq "OK")
}
Write-Host "[1/9] Detecting Python..."
$PyExe = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $cand = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
    $candPath = "$cand".Trim()
    if ($LASTEXITCODE -eq 0 -and $candPath -and (Test-Py312 $candPath)) { $PyExe = $candPath }
}
if (-not $PyExe) {
    $pc = Get-Command python -ErrorAction SilentlyContinue
    if ($pc -and (Test-Py312 $pc.Source)) { $PyExe = $pc.Source }
}
if (-not $PyExe) {
    $found = "none found"
    if (Get-Command python -ErrorAction SilentlyContinue) { $found = "$(& python --version 2>&1)" }
    Fail "Unsupported Python version ($found)" "py -3.12 --version" `
        "No 64-bit Python 3.12.x was found. requirements.txt is pinned to exact versions that need Python 3.12.x (numpy==2.5.2 and xgboost==3.4.1). Install 64-bit Python 3.12 from https://python.org - your other Python versions can stay installed; this script finds 3.12 through the py launcher. Run py -0p to list installed Pythons." $found
}
$pyVerOutput = & $PyExe --version 2>&1
$pyVerOutput | Out-File -Append -FilePath $LogFile
Write-Host "      Found: $pyVerOutput  ($PyExe)"

# -- Step 3: Verify the selected interpreter --------------------------
Write-Host "[2/9] Checking Python version is supported..."
if (-not (Test-Py312 $PyExe)) {
    Fail "Unsupported Python version ($pyVerOutput)" "$PyExe --version" `
        "The selected interpreter is not 64-bit Python 3.12.x." $pyVerOutput
}
Write-Host "      OK - 64-bit Python 3.12 selected."

# -- Step 4: System requirements, then virtual environment -------------
Write-Host "[2b/9] Checking system requirements..."
& $PyExe check_system.py 2>&1 | Tee-Object -Append -FilePath $LogFile
if ($LASTEXITCODE -ne 0) {
    Fail "System requirements not met" "$PyExe check_system.py" `
        "See the FAIL lines above (Windows 10/11 x64, 64-bit Python 3.12, >=4 GB RAM, >=3 GB free disk)." $pyVerOutput
    exit 1
}

Write-Host "[3/9] Creating virtual environment (.venv)..."
if (Test-Path ".venv") {
    Write-Host "      .venv already exists, reusing it."
} else {
    & $PyExe -m venv .venv 2>&1 | Out-File -Append -FilePath $LogFile
    if ($LASTEXITCODE -ne 0) {
        Fail "Failed to create virtual environment" "$PyExe -m venv .venv" `
            "See $LogFile for the full error. A common cause is insufficient disk space or permissions." $pyVerOutput
    }
}
Write-Host "      OK"

# -- Step 5: Locate the venv's own python/pip (used directly for every
# subsequent step -- more robust than relying on activation persisting) --
Write-Host "[4/9] Locating virtual environment interpreter..."
$venvPython = ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Fail "Virtual environment appears incomplete" "$venvPython" `
        "$venvPython does not exist after venv creation. Delete .venv and re-run this script." $pyVerOutput
}
# A pre-existing .venv may have been built by a different Python.
$venvCheck = & $venvPython -c "import sys; print('OK' if (sys.version_info[:2]==(3,12) and sys.maxsize>2**32) else 'BAD')" 2>&1
if ("$venvCheck".Trim() -ne "OK") {
    Fail "The .venv folder was NOT created by 64-bit Python 3.12" "$venvPython --version" `
        "Delete the .venv folder and re-run this script (it finds Python 3.12 automatically)." $pyVerOutput
    exit 1
}
Write-Host "      OK (venv interpreter verified: Python 3.12, 64-bit)"
Write-Host "      OK"

# -- Step 6: Upgrade pip/setuptools/wheel -----------------------------
Write-Host "[5/9] Upgrading pip, setuptools, wheel..."
& $venvPython -m pip install --upgrade pip setuptools wheel 2>&1 | Tee-Object -Append -FilePath $LogFile | Out-Null
if ($LASTEXITCODE -ne 0) {
    Fail "Failed to upgrade pip/setuptools/wheel" `
        "$venvPython -m pip install --upgrade pip setuptools wheel" `
        "See $LogFile for the full error output." $pyVerOutput
}
Write-Host "      OK"

# -- Step 7: Install dependencies -------------------------------------
Write-Host "[6/9] Installing dependencies from requirements-dev.txt..."
Write-Host "      (this can take several minutes the first time)"
& $venvPython -m pip install -r requirements-dev.txt 2>&1 | Tee-Object -Append -FilePath $LogFile | Out-Null
if ($LASTEXITCODE -ne 0) {
    $errorLines = Select-String -Path $LogFile -Pattern "ERROR:" | Select-Object -First 1
    $detail = if ($errorLines) { $errorLines.Line } else { "see $LogFile for the full error" }
    Fail "pip install -r requirements-dev.txt failed" `
        "$venvPython -m pip install -r requirements-dev.txt" `
        "$detail -- full output in $LogFile" $pyVerOutput
}
Write-Host "      OK"

# -- Step 8: Check installation status --------------------------------
Write-Host "[7/9] Checking installation status..."
& $venvPython diagnose_installation.py 2>&1 | Out-File -Append -FilePath $LogFile
Write-Host "      Diagnostic report written to installation_diagnostic_report.txt"

# -- Step 9: Import/dependency smoke test -----------------------------
Write-Host "[8/9] Running import smoke test..."
& $venvPython verify_installation.py
if ($LASTEXITCODE -ne 0) {
    Fail "Import smoke test failed" "$venvPython verify_installation.py" `
        "Required functionality is missing or broken -- see the category output above." $pyVerOutput
}

# -- Step 10: compile every project file ------------------------------
Write-Host "[9/9] Compiling all project files..."
& $venvPython -m py_compile app.py quantex_engine.py multi_symbol.py historical_data_acquisition.py historical_dataset_loader.py check_system.py quantex_connectivity_check.py 2>&1 | Out-File -Append -FilePath $LogFile
if ($LASTEXITCODE -ne 0) {
    Fail "One or more project files failed to compile" `
        "$venvPython -m py_compile app.py quantex_engine.py multi_symbol.py ..." `
        "See $LogFile for the exact file and line." $pyVerOutput
}
Write-Host "      OK"

Write-Section "QUANTEX INSTALLATION SUCCEEDED"
Write-Host "Python: $pyVerOutput"
Write-Host "Virtual environment: .venv\"
Write-Host "Diagnostic report:   installation_diagnostic_report.txt"
Write-Host ""
Write-Host "Next steps (run from this folder; no activation needed -- always use the .venv interpreter):"
Write-Host "    .venv\Scripts\python.exe stage_v_validation.py --strict"
Write-Host "    .venv\Scripts\python.exe quantex_connectivity_check.py"
Write-Host "    .venv\Scripts\python.exe app.py        (or double-click run_dashboard.bat)"
Write-Host "(dashboard starts in safe paper-trading mode by default --"
Write-Host " dry_run=True, market_data_mode=public, testnet=False --"
Write-Host " see docs/INSTALLATION.md)"
Write-Host "============================================================"
exit 0
