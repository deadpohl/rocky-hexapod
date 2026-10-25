@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Rocky all in English, its voice on the PC's audio output (e.g. a speaker
rem paired with the PC): like Rocky_EN.bat, with --voice-out pc.
call "%~dp0Rocky_EN.bat" --voice-out pc %*
