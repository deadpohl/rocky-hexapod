@echo off
rem Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
rem SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
rem Rocky with its voice on the PC (not on the Pi's Bluetooth speaker): the
rem Pi's Bluetooth is then used only for the gamepad (the chip crashes with
rem speaker + gamepad together).
call "%~dp0Rocky.bat" --voice-out pc %*
