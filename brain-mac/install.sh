#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Installs the brain on a Mac with Apple Silicon: llama.cpp and Python through
# Homebrew, the Python packages in brain-mac/.venv, the small recognition
# models, then the big ones (LLM, voice, hearing: see models.py). Can be run
# again: it only does what is missing.
#   ./install.sh               light: Gemma 4 E4B, about 9 GB of models
#   ./install.sh standard      the 12B instead, about 11 GB (light standard: both)
#   ./install.sh none          without the big models: they download on the first start
set -euo pipefail
cd "$(dirname "$0")"

for word in "$@"; do
  case "$word" in
    light|standard|large|none) ;;
    *) echo "Unknown: $word (light, standard, large or none)"; exit 1 ;;
  esac
done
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

if [ "${1:-light}" != "none" ]; then
  echo
  echo "Rocky's models (the longest step, once):"
  .venv/bin/python models.py "$@"
fi

echo
echo "Installed. Next:"
echo "  ./Rocky_dry_run.command --check     is everything there? (macOS asks for the microphone and the camera)"
echo "  ./Rocky_dry_run.command       talk to Rocky without the robot (webcam, Mac speakers)"
echo "  .venv/bin/python bench.py     measure this Mac"
