@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Extended simulator, on Windows: double-click. The first start installs what
rem it needs in sim\extended\.venv (a few minutes, Internet needed).
rem Options go after the name, e.g.: Simulator.bat --lan
setlocal
cd /d "%~dp0"
title Rocky simulator
set PYTHONUTF8=1
set VENV=.venv\Scripts\python.exe
fc /b requirements.txt .venv\installed.txt >nul 2>&1 && goto start

if exist "%VENV%" goto packages
set PY=
for %%v in (3.14 3.11 3.12 3.13) do py -%%v -c "" >nul 2>&1 && set PY=py -%%v
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1 && set PY=python
if not defined PY goto nopython
echo Installing the simulator, only this time...
%PY% -m venv .venv || goto failed

:packages
"%VENV%" -m pip install --disable-pip-version-check -r requirements.txt || goto failed
"%VENV%" -m pip install --disable-pip-version-check -r requirements-physics.txt || echo The studios will not have the test with Rocky's real weight. Everything else works.
rem Its first import is slow: the antivirus reads it
"%VENV%" -c "import pybullet" >nul 2>&1
copy /y requirements.txt .venv\installed.txt >nul

:start
"%VENV%" run.py %*
if errorlevel 1 goto stopped
exit /b 0

:nopython
echo Python 3.11 or later is needed. Install Python 3.13 from
echo     https://www.python.org/downloads/windows/
echo with "Add python.exe to PATH" ticked, then start this file again.
goto stopped
:failed
echo.
echo The installation did not finish. Check the Internet connection and start this file again.
:stopped
echo.
echo Press any key to close.
pause >nul
exit /b 1
