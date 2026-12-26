#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Installs the brain on a Mac with Apple Silicon: llama.cpp and Python through
# Homebrew, the Python packages in brain-mac/.venv, the small recognition
# models. Can be run again: it only does what is missing.
# The big models (LLM, voice, Whisper: ~7 to 10 GB) download on the first start.
set -euo pipefail
cd "$(dirname "$0")"

[ "$(uname -s)" = "Darwin" ] || { echo "This installer is for macOS."; exit 1; }
[ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ] || { echo "An Apple Silicon Mac is needed (M1 or later)."; exit 1; }
[ "$(uname -m)" = "arm64" ] || { echo "This Terminal runs under Rosetta: open a normal one."; exit 1; }
macos=$(sw_vers -productVersion)
[ "${macos%%.*}" -ge 15 ] || { echo "macOS 15 or later is needed (this Mac: $macos)."; exit 1; }

brew=$(command -v brew || true)
[ -n "$brew" ] || { [ -x /opt/homebrew/bin/brew ] && brew=/opt/homebrew/bin/brew; }
[ -n "$brew" ] || { echo "Homebrew is missing: install it from https://brew.sh, then run this script again."; exit 1; }
prefix=$("$brew" --prefix)
[ -x "$prefix/bin/llama-server" ] || "$brew" install llama.cpp
[ -x "$prefix/bin/python3.13" ] || "$brew" install python@3.13

[ -x .venv/bin/python ] || "$prefix/bin/python3.13" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

[ -f ../brain/settings.conf ] || cp ../brain/settings.example.conf ../brain/settings.conf
.venv/bin/python ../brain/faces.py --fetch
.venv/bin/python ../brain/voice_id.py --fetch
chmod +x ./*.command

echo
echo "Installed. Next:"
echo "  ./Rocky_dry_run.command     talk to Rocky without the robot (webcam, Mac speakers)"
echo "  .venv/bin/python bench.py     measure this Mac"
