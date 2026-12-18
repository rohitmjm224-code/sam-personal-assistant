#!/bin/bash
# Starts Sam for your phone.
#
#   bash app/phone.sh                 start (the first run creates your token)
#   bash app/phone.sh --show-token    print the token again
#
# The server only listens on this Mac (127.0.0.1). Tailscale Serve is what
# makes it reachable, over HTTPS, from your own devices.

cd "$(dirname "$0")/.." || exit 1
PYTHON="${SAM_PYTHON:-.venv/bin/python}"

if [ "$1" = "--show-token" ]; then
  grep '^SAM_API_TOKEN=' .env 2>/dev/null | tail -1 | cut -d= -f2-
  exit 0
fi

if ! grep -q '^SAM_API_TOKEN=.\{16,\}' .env 2>/dev/null; then
  TOKEN=$("$PYTHON" -c "import secrets; print(secrets.token_urlsafe(32))") || exit 1
  # Drop any empty or short token line, keep everything else as it was.
  if [ -f .env ]; then
    grep -v '^SAM_API_TOKEN=' .env > .env.tmp
    mv .env.tmp .env
    [ -n "$(tail -c1 .env)" ] && echo >> .env
  fi
  echo "SAM_API_TOKEN=$TOKEN" >> .env
  chmod 600 .env
  echo "Created your phone access token (also saved in .env):"
  echo
  echo "    $TOKEN"
  echo
  echo "Type it into the Sam page on your phone once. Do not share it."
  echo
fi

echo "Starting Sam for your phone. Press Control+C to stop."
exec "$PYTHON" -W ignore::ResourceWarning -m uvicorn app.main:app --host 127.0.0.1 --port 8000
