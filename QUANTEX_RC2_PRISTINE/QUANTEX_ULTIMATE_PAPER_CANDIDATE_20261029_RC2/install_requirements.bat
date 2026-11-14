@echo off
setlocal
title QUANTEX - Use setup_windows.bat instead
echo ============================================================
echo   This installer has been retired.
echo ============================================================
echo.
echo install_requirements.bat installed packages into your GLOBAL
echo Python, which could silently conflict with unrelated projects
echo on this machine, and it accepted Python 3.10+ even though
echo requirements.txt is pinned to versions that specifically
echo require Python 3.12.x (numpy==2.5.2 and xgboost==3.4.1 both
echo require Python ^>=3.12).
echo.
echo QUANTEX now has ONE canonical install path, which creates an
echo isolated .venv instead and checks the Python version correctly:
echo.
echo     setup_windows.bat
echo.
echo Running that now...
echo.
call "%~dp0setup_windows.bat"
