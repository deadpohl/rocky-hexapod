@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Like Rocky.bat, with the previous setting: LLM served by Ollama (~0.5s
rem more per exchange, ~200 MB less VRAM). A fallback if llama.cpp causes
rem trouble (Rocky.bat also falls back to Ollama by itself if llama.cpp does
rem not start).
cd /d "%~dp0"
title Rocky (Ollama)
.venv-tts\Scripts\python.exe rocky_voice.py --robot --model gemma4-12b-nodraft --whisper-compute int8_float16 --mode fr --llm ollama %*
echo.
echo Rocky has stopped. Press any key to close.
pause >nul
