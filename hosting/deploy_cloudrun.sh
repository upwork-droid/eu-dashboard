#!/bin/bash
# Build the EU dashboard container and deploy it to Cloud Run, behind its own Auth0 login; with MAIA_BE_URL, with MAIA's chat.
# Usage (from the EU_TPD_dashboard folder):
#   AUTH0_DOMAIN=trustlogin.eu.auth0.com AUTH0_CLIENT_ID=<id of the "EU dashboard" app> VERSION=v1.0 \
#       bash hosting/deploy_cloudrun.sh [PROJECT_ID] [SERVICE_NAME] [REGION]
#   defaults: research-tool-pro1, eu-dashboard, asia-southeast1 (Singapore, next to KAI)
# Needs: gcloud installed and logged in. Docker is NOT needed locally: Cloud Build builds the image from hosting/Dockerfile.
# Login: the "EU dashboard" app in the Auth0 tenant shared with KAI (trustlogin.eu.auth0.com) (hosting/auth0/provision.py makes it, its roles eu-user / eu-admin and
#   the claim https://eu-dashboard/roles). Its client secret and a session secret come from Secret Manager (eu-auth0-client-secret,
#   eu-session-secret: provision.py --store-prod-secrets <project> puts them there). People and roles: hosting/auth0/users.py.
# Optional: PUBLIC_URL (the address the login returns to; default the service's run.app address), MIN_INSTANCES (default 0).
# MAIA (the chat): MAIA_BE_URL=<maia-be's address, printed by maia/maia-be/deploy_cloudrun.sh>. nginx then forwards /api/ to it
#   (maia-fe's route, hosting/nginx/maia/), and the dashboard's outgoing traffic goes through the private network (NETWORK / SUBNET,
#   default "default"): maia-be takes requests from inside the network only. Auth0 is on the internet, so that network needs a NAT
#   gateway (~$4-5 a month, mostly its external address); the script checks and prints how to make it. Without MAIA_BE_URL: no chat.
# Versions: the image is built from the working folder, so the script refuses uncommitted changes in anything that goes into it
#   (ALLOW_UNCOMMITTED=1 for an emergency fix). VERSION=v1.0 names the revision after it and prints the git tag command.
set -euo pipefail
PROJECT="${1:-research-tool-pro1}"
SERVICE="${2:-eu-dashboard}"
REGION="${3:-asia-southeast1}"
AUTH0_DOMAIN="${AUTH0_DOMAIN:?set AUTH0_DOMAIN to the shared Auth0 tenant, trustlogin.eu.auth0.com}"
AUTH0_CLIENT_ID="${AUTH0_CLIENT_ID:?set AUTH0_CLIENT_ID (the "EU dashboard" app, printed by hosting/auth0/provision.py)}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"
MAIA_BE_URL="${MAIA_BE_URL:-}"
NETWORK="${NETWORK:-dashboard-vpc}"
SUBNET="${SUBNET:-dashboard-vpc}"
HOSTING="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HOSTING/.." && pwd)"

# ---- what goes live must be in git, so every live revision can be traced to its code
git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1 || { echo "$REPO is not a git repository yet. Run 'git init' there and commit first (nothing was deployed)."; exit 1; }
SHIPPED="hosting/Dockerfile hosting/.dockerignore hosting/.gcloudignore hosting/nginx hosting/login hosting/deploy_cloudrun.sh 2_dashboard/template 2_dashboard/build_map.py"
# (hosting/nginx/maia/ is a copy of maia/maia-fe/nginx/: the build refreshes it; commit it with the rest)
DIRTY="$(cd "$REPO" && git status --porcelain -- $SHIPPED)"
if [ -n "$DIRTY" ] && [ "${ALLOW_UNCOMMITTED:-}" != "1" ]; then
  echo "Uncommitted changes in files that go into the image. Commit them first (nothing was deployed):"
  echo "$DIRTY"
  echo "(ALLOW_UNCOMMITTED=1 deploys anyway: only for an emergency fix, and commit it straight after)"
  exit 1
fi
COMMIT="$(git -C "$REPO" rev-parse --short HEAD)"
[ -n "$DIRTY" ] && COMMIT="$COMMIT-uncommitted"
VERSION="${VERSION:-}"
REVISION_ARGS=""
if [ -n "$VERSION" ]; then
  [[ "$VERSION" =~ ^v[0-9]+(\.[0-9]+){1,2}$ ]] || { echo "VERSION must look like v1.0 or v1.0.1 (nothing was deployed)"; exit 1; }
  git -C "$REPO" rev-parse -q --verify "refs/tags/$VERSION" >/dev/null && { echo "Tag $VERSION already exists: give the next version (nothing was deployed)"; exit 1; }
  REVISION_ARGS="--revision-suffix=$(printf '%s' "$VERSION" | tr . -)-${COMMIT%%-*}"
fi

# ---- the page and the cards must be today's: built after the templates and after the last card redraw
test -f "$HOSTING/site/index.html" || { echo "hosting/site/index.html is missing: build the dashboard first (cd 2_dashboard && python3 build_map.py)"; exit 1; }
for T in "$REPO/2_dashboard/template/tail.html" "$REPO/2_dashboard/template/head.html"; do
  [ "$T" -nt "$HOSTING/site/index.html" ] && { echo "The page is older than $(basename "$T"). Rebuild it first (nothing was deployed): cd 2_dashboard && python3 build_map.py"; exit 1; }
done
NEWER_CARD="$(find "$REPO/5_member_analysis/clustering/cards" -name '*_card.pdf' -newer "$HOSTING/site/index.html" 2>/dev/null | head -1)"
[ -n "$NEWER_CARD" ] && { echo "Member cards were redrawn after the last dashboard build ($(basename "$NEWER_CARD")). Rebuild it first (nothing was deployed): cd 2_dashboard && python3 build_map.py"; exit 1; }

gcloud config set project "$PROJECT" >/dev/null
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
SA="$NUMBER-compute@developer.gserviceaccount.com"   # the service's identity: it reads the two secrets at start-up (as KAI's)
for S in eu-auth0-client-secret eu-session-secret; do
  gcloud secrets describe "$S" --project "$PROJECT" >/dev/null 2>&1 || {
    echo "Secret '$S' is missing in $PROJECT (nothing was deployed). Make the Auth0 apps and store the secrets once:"
    echo "  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/provision.py --prod-url https://$SERVICE-$NUMBER.$REGION.run.app --store-prod-secrets $PROJECT"
    exit 1; }
  gcloud secrets get-iam-policy "$S" --project "$PROJECT" --format=json 2>/dev/null | grep -q "serviceAccount:$SA" || {
    echo "The service can't read secret '$S' yet (nothing was deployed). Grant it once:"
    echo "  gcloud secrets add-iam-policy-binding $S --project $PROJECT --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor"
    exit 1; }
done

# ---- MAIA: the chat route and the private network it needs
NETWORK_ARGS=""
if [ -n "$MAIA_BE_URL" ]; then
  [[ "$MAIA_BE_URL" =~ ^https://[a-z0-9.-]+\.run\.app/?$ ]] || { echo "MAIA_BE_URL must be maia-be's https://....run.app address (nothing was deployed)"; exit 1; }
  test -f "$HOSTING/nginx/maia/maia-api.conf.template" || { echo "hosting/nginx/maia/ is missing: rebuild the dashboard (build_map.py copies maia-fe's route; nothing was deployed)"; exit 1; }
  grep -q "maia-panel\|pgChat" "$HOSTING/site/index.html" || { echo "The page was built without MAIA's chat panel (maia-fe/panel): rebuild it first (nothing was deployed)"; exit 1; }
  ROUTER="$(gcloud compute routers list --filter="network~/$NETWORK\$ AND region~/$REGION\$" --format='value(name)' 2>/dev/null | head -1)"
  NAT=""
  [ -n "$ROUTER" ] && NAT="$(gcloud compute routers nats list --router "$ROUTER" --region "$REGION" --format='value(name)' 2>/dev/null | head -1)"
  if [ -z "$NAT" ]; then
    echo "The private network has no NAT gateway in $REGION, so the login (Auth0, on the internet) would stop working. Nothing was deployed."
    echo "Make it once (~\$4-5 a month):"
    [ -z "$ROUTER" ] && echo "  gcloud compute routers create maia-router --network $NETWORK --region $REGION"
    echo "  gcloud compute routers nats create maia-nat --router ${ROUTER:-maia-router} --region $REGION --auto-allocate-nat-external-ips --nat-all-subnet-ip-ranges"
    exit 1
  fi
  NETWORK_ARGS="--network $NETWORK --subnet $SUBNET --vpc-egress all-traffic"
fi

PUBLIC_URL="${PUBLIC_URL:-https://$SERVICE-$NUMBER.$REGION.run.app}"   # the address on the Auth0 allow-list (KAI: the same form)
# separated by @ (gcloud's ^@^ form), because the allowed roles are themselves a comma list
ENV_VARS="AUTH0_DOMAIN=$AUTH0_DOMAIN@AUTH0_CLIENT_ID=$AUTH0_CLIENT_ID@AUTH0_ROLES_CLAIM=https://eu-dashboard/roles@AUTH0_ALLOWED_ROLES=eu-admin,eu-user@AUTH0_ADMIN_ROLE=eu-admin"
ENV_VARS="$ENV_VARS@AUTH_BASE_URL=$PUBLIC_URL@EU_COMMIT=$COMMIT@EU_VERSION=${VERSION:-untagged}"
[ -n "$MAIA_BE_URL" ] && ENV_VARS="$ENV_VARS@MAIA_BE_URL=${MAIA_BE_URL%/}"
SECRETS="AUTH0_CLIENT_SECRET=eu-auth0-client-secret:latest,SESSION_SECRET=eu-session-secret:latest"

echo "Building and deploying $HOSTING to Cloud Run service '$SERVICE' in $REGION (login: Auth0 $AUTH0_DOMAIN, address $PUBLIC_URL, chat: ${MAIA_BE_URL:-none}) ..."
gcloud run deploy "$SERVICE" \
  --source "$HOSTING" \
  --region "$REGION" \
  --allow-unauthenticated \
  --set-env-vars "^@^$ENV_VARS" \
  --set-secrets "$SECRETS" \
  --port 8080 \
  --memory 512Mi --cpu 1 --concurrency 80 \
  `# 300 s: MAIA answers stream through here and have no length cap (4 Dec 2026); billed only for the time used` \
  --timeout 300 \
  --min-instances "$MIN_INSTANCES" --max-instances 3 \
  $NETWORK_ARGS \
  $REVISION_ARGS

echo
echo "Done. Link to share: $PUBLIC_URL"
REVISION="$(gcloud run services describe "$SERVICE" --region "$REGION" --format 'value(status.latestReadyRevisionName)')"
echo "Live: $REVISION (commit $COMMIT, version ${VERSION:-untagged})"
if [ -n "$VERSION" ]; then
  echo "Tag the commit so this version can be found later:"
  echo "  git tag -a $VERSION ${COMMIT%%-*} -m \"Live as $REVISION\" && git push origin $VERSION"
fi
