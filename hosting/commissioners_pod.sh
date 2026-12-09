#!/bin/bash
# The dashboard WITH the Commissioners' posts, on this Mac only (9 Dec 2026): its own image (eu-dashboard:commissioners) and container
# (eu-dashboard-commissioners), built from a copy of hosting/, so the shared hosting/site (what deploy_cloudrun.sh and the MAIA test
# pod take) stays without them (2_dashboard/config.json "commissioner_posts": false).
# It runs on http://localhost:8080 (the only local address the Auth0 login accepts), so it takes turns with the MAIA test pod's
# dashboard (eu-dashboard-test): start stops that one; the chat goes to the MAIA test pod's maia-be (localhost:18080) when it runs.
#   bash hosting/commissioners_pod.sh [start]   build (two dashboard builds, ~30 s) and start it: http://localhost:8080
#   bash hosting/commissioners_pod.sh stop      stop it; the MAIA test pod comes back with: bash <maia-fe-dev>/run_local.sh start
# MAIA_FE=<folder>: whose chat panel the page carries (default: the one the shared page carries now, so it goes back unchanged).
set -euo pipefail
EU="$(cd "$(dirname "$0")/.." && pwd)"
MAIA="$(cd "$EU/../maia" && pwd)"
carries() {   # does the shared page carry this folder's chat panel, word for word (run_local.sh's check)?
  python3 -c 'import sys; page = open(sys.argv[1], encoding="utf-8").read(); sys.exit(not all(open(f, encoding="utf-8").read() in page for f in sys.argv[2:]))' \
    "$EU/hosting/site/index.html" "$1"/panel/panel.{js,css,html} 2>/dev/null
}
# both builds take the panel the shared page carries now (dev or prod), so the page goes back exactly as it was
if [ -z "${MAIA_FE:-}" ]; then
  if carries "$MAIA/maia-fe-dev"; then MAIA_FE="$MAIA/maia-fe-dev"; elif carries "$MAIA/maia-fe"; then MAIA_FE="$MAIA/maia-fe"; else MAIA_FE="$MAIA/maia-fe-dev"; fi
fi
export MAIA_FE
P="podman --connection maia"
NAME=eu-dashboard-commissioners
case "${1:-start}" in
  start)
    test -f "$EU/hosting/login/.env" || { echo "hosting/login/.env is missing: hosting/auth0/provision.py writes it"; exit 1; }
    CTX="$(mktemp -d)"; chmod 700 "$CTX"; trap 'rm -rf "$CTX"' EXIT
    echo "building the dashboard with the Commissioners' posts (panel: $(basename "$MAIA_FE")) ..."
    (cd "$EU/2_dashboard" && COMMISSIONER_POSTS=1 python3 build_map.py > "$CTX/build_on.log" 2>&1) || { tail -20 "$CTX/build_on.log"; exit 1; }
    grep -E "^Commissioners' posts|^commissioners " "$CTX/build_on.log"
    mkdir -p "$CTX/hosting"
    cp -R "$EU/hosting/Dockerfile" "$EU/hosting/login" "$EU/hosting/nginx" "$EU/hosting/site" "$CTX/hosting/"
    rm -f "$CTX/hosting/login/.env"   # the image never carries the settings (they go in through the env file below)
    # the shared site back to the committed setting (no Commissioner posts), so a deploy or the MAIA test pod never takes them
    (cd "$EU/2_dashboard" && python3 build_map.py > "$CTX/build_off.log" 2>&1) || { echo "REBUILD WITHOUT THEM FAILED: hosting/site still has the Commissioners' posts; run: cd 2_dashboard && python3 build_map.py"; tail -20 "$CTX/build_off.log"; exit 1; }
    echo "shared site rebuilt as committed: $(grep -E "^Commissioners' posts" "$CTX/build_off.log")"
    $P build -q -t eu-dashboard:commissioners "$CTX/hosting" >/dev/null
    podman machine ssh maia "sudo date -u -s '$(date -u '+%Y-%m-%d %H:%M:%S')'" >/dev/null 2>&1 || echo "NOTE: couldn't set the Podman machine's clock"
    $P rm -f eu-dashboard-test "$NAME" >/dev/null 2>&1 || true
    { grep -v -E '^(AUTH0_ALLOWED_ROLES|AUTH0_ADMIN_ROLE|AUTH_BASE_URL|MAIA_BE_URL)=' "$EU/hosting/login/.env"
      echo "AUTH0_ALLOWED_ROLES=eu-admin,eu-user"
      echo "AUTH0_ADMIN_ROLE=eu-admin"
      echo "AUTH_BASE_URL=http://localhost:8080"
      echo "MAIA_BE_URL=http://host.containers.internal:18080"; } > "$CTX/fe.env"
    $P run -d --name "$NAME" -p 8080:8080 --env-file "$CTX/fe.env" eu-dashboard:commissioners >/dev/null
    for _ in $(seq 1 60); do curl -fsS localhost:8080/healthz >/dev/null 2>&1 && break; sleep 1; done
    curl -fsS localhost:8080/healthz >/dev/null 2>&1 || { echo "the dashboard did not start:"; $P logs --tail 20 "$NAME"; exit 1; }
    curl -fsS localhost:18080/api/health >/dev/null 2>&1 && CHAT="the chat goes to the MAIA test pod's maia-be (MEPs only)" || CHAT="no maia-be on 18080: the chat stays hidden"
    echo
    echo "The dashboard with the Commissioners: http://localhost:8080 (Map and Tobacco: switch to Commissioners); $CHAT"
    echo "Stop: bash hosting/commissioners_pod.sh stop";;
  stop)
    $P rm -f "$NAME" >/dev/null 2>&1 || true
    echo "stopped. The MAIA test pod back on 8080: bash \"$MAIA/maia-fe-dev/run_local.sh\" start";;
  *) echo "usage: bash hosting/commissioners_pod.sh start|stop"; exit 1;;
esac
