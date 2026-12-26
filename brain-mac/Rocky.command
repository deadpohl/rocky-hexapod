#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Starts Rocky on the robot, in the language of settings.conf (French by default).
# Double-click it, or run it in the Terminal; the LLM (light, standard or large) and
# extra options go after it,
# e.g.: ./Rocky.command --mic MacBook --speaker JBL
cd "$(dirname "$0")" || exit 1
# caffeinate: the Mac does not go to sleep while Rocky is awake
exec caffeinate -i .venv/bin/python ../brain/rocky_voice.py --robot --default-mode fr "$@"
