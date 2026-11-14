@echo off
REM run_engine.bat
REM NEW in RS-1 -- did not exist before. This project has no standalone
REM "engine-only, no dashboard" mode -- app.py IS what constructs the
REM MultiSymbolScanner. This script is an honest alias to
REM run_dashboard.bat, not separate functionality. If you need a truly
REM headless mode, that's new feature work, not something this package
REM already supports.
call "%~dp0run_dashboard.bat"
