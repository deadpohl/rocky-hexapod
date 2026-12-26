@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem The Windows brain in the extended simulator. Install the brain first
rem (docs\guides\brain\01-brain-on-pc.md) and start Simulator.bat. When the page
rem says "Brain: ready", press Enter (he stands up), then K.
rem Simulated camera and body, microphone and speakers of the PC. Options go
rem after the name, e.g. in English: Brain_simulator.bat --mode en
if not exist "%~dp0..\..\brain\.venv-tts\Scripts\python.exe" (
  echo The brain is not installed: see docs\guides\brain\01-brain-on-pc.md
  pause
  exit /b 1
)
call "%~dp0..\..\brain\Rocky.bat" --robot ws://127.0.0.1:8000/ws --camera http://127.0.0.1:8080/stream --voice-out pc %*
