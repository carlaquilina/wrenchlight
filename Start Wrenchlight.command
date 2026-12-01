#!/bin/bash
# Double-click to start Wrenchlight. It opens in your browser.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
  echo "Python 3 is needed. Installing Apple's command line tools (a window will appear)..."
  xcode-select --install
  echo "When that finishes, double-click this file again."
  read -n 1 -s -r -p "Press any key to close."
  exit 1
fi
python3 -m wrenchlight
