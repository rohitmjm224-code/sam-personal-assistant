#!/bin/bash
# Installs the newest sam-*.zip from your Downloads folder, runs the tests,
# and saves a local commit if they pass.
#
#   ./update.sh          install, test, commit on this Mac
#   ./update.sh --push   the same, then upload to GitHub
#
# If the tests fail, nothing is committed. To undo an update, run:
#   git checkout . && git clean -fd tests brain voice app

cd "$(dirname "$0")" || exit 1

PYTHON="${SAM_PYTHON:-.venv/bin/python}"
ZIP=$(ls -t "$HOME"/Downloads/sam-*.zip 2>/dev/null | head -1)

if [ -z "$ZIP" ]; then
  echo "No sam-*.zip found in your Downloads folder."
  exit 1
fi

echo "Installing: $ZIP"
unzip -oq "$ZIP" || exit 1

echo "Running tests..."
if ! "$PYTHON" -W ignore::ResourceWarning -m unittest discover -s tests; then
  echo
  echo "TESTS FAILED. Nothing was committed. Send me the output above."
  exit 1
fi

git add brain app voice tests database chat.py README.md requirements.txt update.sh
if git commit -q -m "Update from $(basename "$ZIP")"; then
  echo "Saved a commit on this Mac."
else
  echo "Nothing new to commit."
fi

if [ "$1" = "--push" ]; then
  git push origin main || exit 1
  echo "Uploaded to GitHub."
fi

echo "DONE."
