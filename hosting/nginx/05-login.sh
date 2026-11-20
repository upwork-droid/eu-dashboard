#!/bin/sh
# Runs before nginx starts (the nginx image runs every script in /docker-entrypoint.d/ in order, and stops on a failure).
# The EU dashboard has one login mode, Auth0: it refuses to start when any of its settings is missing, so the dashboard is never
# served without a login.
set -e
for v in AUTH0_DOMAIN AUTH0_CLIENT_ID AUTH0_CLIENT_SECRET SESSION_SECRET; do
  eval "val=\${$v:-}"
  if [ -z "$val" ]; then
    echo "05-login: $v is missing; refusing to start (the dashboard is never served without a login)" >&2
    exit 1
  fi
done
if [ "${#SESSION_SECRET}" -lt 32 ]; then
  echo "05-login: SESSION_SECRET must be at least 32 characters; refusing to start" >&2
  exit 1
fi
echo "05-login: Auth0 login enabled (tenant $AUTH0_DOMAIN)"
