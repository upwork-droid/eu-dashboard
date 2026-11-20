#!/bin/sh
# Starts the login service (app.auth_app on 127.0.0.1:8001) before nginx: login, callback, logout, and the check nginx asks
# before every request. Restarted within 2 s if it stops. If it isn't up after 20 s nginx starts anyway, and nothing is served
# until it is (the check fails closed).
cd /opt/login || exit 1
UV=/opt/login/venv/bin/uvicorn
( while true; do
    $UV app.auth_app:app --host 127.0.0.1 --port 8001 --workers 1 --no-access-log --timeout-keep-alive 75
    echo "10-login: login service stopped (exit $?); restarting in 2 s" >&2; sleep 2
  done ) &
i=0
while [ $i -lt 20 ]; do
  if curl -fsS http://127.0.0.1:8001/auth/health >/dev/null 2>&1; then
    echo "10-login: login service is up after ${i}s"
    exit 0
  fi
  i=$((i + 1)); sleep 1
done
echo "10-login: WARNING login service not up after 20s (nothing is served until it is)" >&2
exit 0
