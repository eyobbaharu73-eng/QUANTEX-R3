"""
tests/test_windows_scripts_consistency.py

The BAT and PowerShell installation paths must be interchangeable: same steps,
same safety properties, same closing instructions, same files, and the docs must
name exactly one recommended route. This is a STATIC test (it reads the scripts);
it cannot prove they run on Windows. The one dynamic part is a real PowerShell
parse of setup.ps1, executed whenever a `pwsh` or `powershell` binary exists
(on a Windows PC it always does); otherwise it is reported as [SKIP], never PASS.
"""
import os, re, sys, shutil, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILURES = []
def check(label, cond):
    print(f"[{'PASS' if cond else 'FAIL'}] {label}")
    if not cond: FAILURES.append(label)
def rd(p): return open(os.path.join(ROOT, p), encoding="utf-8", errors="replace").read()

bat, ps = rd("setup_windows.bat"), rd("setup.ps1")
dash = rd("run_dashboard.bat"); retired = rd("install_requirements.bat")
docs, notes = rd("docs/INSTALLATION.md"), rd("RELEASE_NOTES.md")

def steps(t):
    return [(m.group(1), re.sub(r"\s+", " ", m.group(2)).strip().rstrip(".").lower())
            for m in re.finditer(r"\[(\d+b?)/9\]\s+([^\r\n\"]+)", t)]

print("=" * 70); print("1 -- same steps, same order, same checks"); print("=" * 70)
sb, sp = steps(bat), steps(ps)
check("both installers have the same nine numbered steps (plus 2b) with the same titles",
      sb == sp and len(sb) == 10)
for name, t in (("setup_windows.bat", bat), ("setup.ps1", ps)):
    i_sys = t.index("check_system.py"); i_venv = t.index("-m venv .venv")
    check(f"{name}: system-requirements check runs BEFORE the venv is created", i_sys < i_venv)
    check(f"{name}: venv is created with `python -m venv .venv` (no global install)", "-m venv .venv" in t)
    check(f"{name}: a pre-existing .venv is verified to be 64-bit Python 3.12",
          "(3,12)" in t.replace(" ", "") and "sys.maxsize>2**32" in t.replace(" ", ""))
    check(f"{name}: refuses a non-3.12 system Python", "3.12" in t and "Unsupported Python version" in t)
    bad = [ln.strip() for ln in t.splitlines()
           if "pip install" in ln and "-m pip install" not in ln
           and not re.search(r"failed|^\s*REM|^\s*#|echo|^\s*\"", ln, re.I)]
    check(f"{name}: every executable `pip install` goes through `-m pip` (never a bare/global pip)"
          f" {bad[:1]}", not bad and "-m pip install" in t)
    check(f"{name}: installs from requirements-dev.txt (runtime + validation tools)",
          "-m pip install -r requirements-dev.txt" in t)
    check(f"{name}: selects Python via `py -3.12` and never runs a bare PATH python for venv/check_system",
          "py -3.12" in t and not re.search(r'(?<![\\w.\"%$])python(\\.exe)? (check_system\\.py|-m venv)', t))
    for f in ("diagnose_installation.py", "verify_installation.py"):
        check(f"{name}: runs {f}", f in t)
    check(f"{name}: never sets QUANTEX_ALLOW_LIVE_TRADING / QUANTEX_API_TOKEN",
          "QUANTEX_ALLOW_LIVE_TRADING" not in t and "QUANTEX_API_TOKEN" not in t)
_dev = rd("requirements-dev.txt")
check("requirements-dev.txt includes requirements.txt and pins pyflakes", "-r requirements.txt" in _dev and "pyflakes==" in _dev)
check("setup_check.py demands exactly 64-bit Python 3.12 (matches installers)", "== (3, 12)" in rd("setup_check.py") and "sys.maxsize" in rd("setup_check.py"))
check("setup_windows.bat prints error text via delayed expansion (no accidental > redirection)", "echo   !F3!" in bat)
check("setup_windows.bat pins its working directory to the project folder", 'cd /d "%~dp0"' in bat)
check("setup.ps1 pins its working directory to the project folder", "Set-Location -LiteralPath $PSScriptRoot" in ps)

print("=" * 70); print("2 -- identical compile list and identical closing instructions"); print("=" * 70)
def compiled(t):
    m = re.search(r"py_compile ((?:[\w]+\.py\s*)+)", t)
    return sorted(m.group(1).split()) if m else []
cb, cp = compiled(bat), compiled(ps)
check("both compile exactly the same set of project files", cb == cp and len(cb) >= 7)
check("every compiled file exists in the release", all(os.path.exists(os.path.join(ROOT, f)) for f in cb))
def closing(t):
    i = t.index("INSTALLATION SUCCEEDED"); return t[i:]
def venv_cmds(t):
    return sorted(set(re.findall(r"\.venv\\Scripts\\python\.exe\s+([\w]+\.py)", t)))
kb, kp = venv_cmds(closing(bat)), venv_cmds(closing(ps))
check("both closing messages tell the user to run the same three .venv commands",
      kb == kp == sorted(["stage_v_validation.py", "quantex_connectivity_check.py", "app.py"]))
check("every script named in the closing messages exists", all(os.path.exists(os.path.join(ROOT, f)) for f in kb))
for name, t in (("setup_windows.bat", bat), ("setup.ps1", ps)):
    c = closing(t)
    check(f"{name}: closing message does NOT tell the user to activate the venv or use bare `python app.py`",
          "activate" not in c.lower() and not re.search(r"(?<![\\\w])python app\.py", c))
    check(f"{name}: closing message states the real defaults (public data, testnet=False, dry_run=True)",
          "dry_run=True" in c and "market_data_mode=public" in c and "testnet=False" in c and "testnet=True" not in c)

print("=" * 70); print("3 -- launchers"); print("=" * 70)
check("run_dashboard.bat uses the project .venv interpreter and never a bare `python`",
      ".venv\\Scripts\\python.exe app.py" in dash and ".venv\\Scripts\\python.exe setup_check.py" in dash
      and not re.search(r"^\s*python\s", dash, re.M))
check("run_dashboard.bat refuses to run (with instructions) when .venv is missing",
      'if not exist ".venv\\Scripts\\python.exe"' in dash and "setup_windows.bat" in dash)
check("run_engine.bat and run_paper_trade.bat only delegate to run_dashboard.bat",
      all("run_dashboard.bat" in rd(f) and not re.search(r"^\s*python\s", rd(f), re.M)
          for f in ("run_engine.bat", "run_paper_trade.bat")))
check("install_requirements.bat is retired: it only redirects to setup_windows.bat and never runs pip",
      "setup_windows.bat" in retired and "pip install" not in retired.replace("installed packages", ""))

print("=" * 70); print("4 -- documentation names ONE recommended route"); print("=" * 70)
check("INSTALLATION.md recommends setup_windows.bat exactly once", docs.count("**Recommended: `setup_windows.bat`**") == 1)
check("INSTALLATION.md documents setup.ps1 as an equivalent alternative with the ExecutionPolicy command",
      "powershell -ExecutionPolicy Bypass -File" in docs and "setup.ps1" in docs and "Alternative (equivalent)" in docs)
check("INSTALLATION.md 'After installation' lists the same commands as the installers",
      all(f".venv\\Scripts\\python.exe {s}" in docs for s in kb))
check("INSTALLATION.md no longer teaches activate-then-`python` as an installation route",
      "activate.bat" not in docs.lower() and "Activate.ps1" not in docs)
check("RELEASE_NOTES names setup_windows.bat as the recommended installer and lists the same commands",
      "Recommended installer: `setup_windows.bat`" in notes and all(f".venv\\Scripts\\python.exe {s}" in notes for s in kb))
check("no document claims the default is testnet=True",
      "testnet=True" not in docs and "testnet=True" not in notes)

print("=" * 70); print("5 -- real PowerShell parse of setup.ps1 (if a PowerShell engine exists)"); print("=" * 70)
engine = shutil.which("pwsh") or shutil.which("powershell")
if engine is None:
    print("[SKIP] no pwsh/powershell on this machine: setup.ps1 was NOT parsed by a PowerShell engine here")
else:
    ps_path = os.path.join(ROOT, "setup.ps1").replace("'", "''")
    cmd = ("$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile("
           f"'{ps_path}',[ref]$t,[ref]$e);if($e.Count -eq 0){{'PARSE_OK'}}else{{$e|%{{'ERR line '+$_.Extent.StartLineNumber+': '+$_.Message}}}}")
    env = dict(os.environ, DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1")
    r = subprocess.run([engine, "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=120, env=env)
    check(f"setup.ps1 parses with 0 errors under {os.path.basename(engine)} ({r.stdout.strip()[:80]})", "PARSE_OK" in r.stdout)

print("=" * 70)
if FAILURES:
    print(f"RESULT: {len(FAILURES)} FAILURE(S):"); [print("  -", f) for f in FAILURES]; sys.exit(1)
print("ALL TESTS PASSED"); sys.exit(0)
