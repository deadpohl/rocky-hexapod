@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Demo of Rocky's expressions (eyes + body), for filming. Rocky must not
rem run at the same time. Robot standing, then hold L1 + B on the gamepad.
rem Options: --eyes-only, --slow 1.5 (slower), --loop, --nose 0.3 (nose up)
cd /d "%~dp0"
title Expressions demo
.venv-tts\Scripts\python.exe expressions_demo.py %*
echo.
echo Press any key to close.
pause >nul
