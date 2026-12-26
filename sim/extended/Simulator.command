#!/bin/bash
# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# Extended simulator, on a Mac: double-click (on Linux: run it in a terminal).
# The first start installs what it needs in sim/extended/.venv (a few minutes,
# Internet needed). Options go after the name, e.g.: ./Simulator.command --lan
cd "$(dirname "$0")" || exit 1
python=.venv/bin/python

find_python() {
  export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
  for p in python3.13 python3.12 python3.11 python3.14 python3; do
    "$p" -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>/dev/null && { echo "$p"; return; }
  done
  return 1
}

if ! cmp -s requirements.txt .venv/installed.txt; then
  if ! [ -x $python ]; then
    found=$(find_python) || { echo "Python 3.11 or later is needed. Install Python 3.13 from https://www.python.org/downloads/ then start this file again."; exit 1; }
    echo "Installing the simulator, only this time..."
    "$found" -m venv .venv || exit 1
  fi
  $python -m pip install --disable-pip-version-check -r requirements.txt \
    || { echo "The installation did not finish. Check the Internet connection and start this file again."; exit 1; }
  $python -m pip install --disable-pip-version-check -r requirements-physics.txt \
    || echo "The studios will not have the test with Rocky's real weight. Everything else works."
  cp requirements.txt .venv/installed.txt
fi
exec $python run.py "$@"
