@echo off
REM run_paper_trade.bat
REM NEW in RS-1 -- did not exist before. Paper trading always starts
REM through the dashboard's Control tab (or POST /api/start) -- there
REM is no separate CLI path in this codebase. This script starts the
REM dashboard and tells you the next manual step, rather than
REM pretending to auto-start trading in a way the real code doesn't
REM support.
echo Starting the dashboard -- once it's up, open your browser to
echo http://localhost:5000, go to the Control tab, and click Start scanner.
echo (Or: curl -X POST http://localhost:5000/api/start)
echo.
call "%~dp0run_dashboard.bat"
