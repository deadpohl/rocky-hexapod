@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Starts Rocky on the robot, with the usual settings.
rem Extra options go after it, e.g.: Rocky.bat --mic DJI --speaker JBL
rem LLM served by llama.cpp (the default, see llm.py): close Photoshop first,
rem VRAM is tight. Previous Ollama setting: Rocky_ollama.bat
cd /d "%~dp0"
title Rocky
.venv-tts\Scripts\python.exe rocky_voice.py --robot --model gemma4-12b-nodraft --whisper-compute int8_float16 --mode fr %*
echo.
echo Rocky has stopped. Press any key to close.
pause >nul
