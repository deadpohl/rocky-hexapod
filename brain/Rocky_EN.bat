@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Rocky on the robot, all in English (for English videos): you speak
cd /d "%~dp0"
title Rocky (English)
.venv-tts\Scripts\python.exe rocky_voice.py --robot --model gemma4-12b-nodraft --whisper-compute int8_float16 --mode en %*
echo.
echo Rocky has stopped. Press any key to close.
pause >nul
