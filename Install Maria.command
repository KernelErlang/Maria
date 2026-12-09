#!/bin/sh
# Double-click in Finder to install (or update) Maria from this folder, then open her.
# The first time, macOS may refuse a downloaded script: right-click it, choose Open, then Open again.
cd "$(dirname "$0")" || exit 1
sh ./install.sh --launch
status=$?
echo
echo "You may close this window."
exit $status
