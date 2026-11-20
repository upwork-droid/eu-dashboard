#!/usr/bin/env python3
"""One-time Auth0 setup for the EU dashboard, in the tenant shared with KAI and ARIA, with its own login database (re-runnable: updates what exists).

  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/provision.py                                  # dev app only (a local run of the login service)
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/provision.py --prod-url https://<cloud run service>.run.app \
        --prod-url https://<cloud run service>.run.app --store-prod-secrets research-tool-pro1

Creates or updates:
  - ONE Regular Web Application, "EU dashboard", for the --dev-url addresses (default http://localhost:8080) and the --prod-url ones;
    callback <url>/auth/callback, logout <url>/, ID token signed RS256 (app/auth.py checks it against the tenant's keys);
  - the roles eu-user and eu-admin (only these open the dashboard);
  - a post-login Action "eu-add-roles" that puts the user's eu-* roles in the ID token claim https://eu-dashboard/roles
    (other Actions and claims are left alone);
  - the dashboard's own login database "eu-users" (sign-up off, brute-force protection on): the dashboard apps use ONLY it and are detached
    from every other connection (Username-Password-Authentication, Google, ...), so its accounts and passwords are separate
    from any other app's. Other apps and connections are not changed.
Writes the DEV app's AUTH0_DOMAIN / AUTH0_CLIENT_ID / AUTH0_CLIENT_SECRET (+ a new SESSION_SECRET if there is none) into
hosting/login/.env for a local run of the login service. --store-prod-secrets PROJECT puts the PROD client secret and a new session secret into GCP
Secret Manager (eu-auth0-client-secret, eu-session-secret) for deploy_cloudrun.sh. Secrets are never printed.

Management API scopes needed: read:clients create:clients update:clients read:actions create:actions update:actions
read:roles create:roles read:connections create:connections update:connections. Login to the API: see mgmt.py.
"""
from __future__ import annotations

import argparse
import secrets
import subprocess
import sys
import time

from mgmt import (CHATBOT_ENV, CONFIG, DB_CONNECTION, ROLE_ADMIN, ROLE_USER, ROLES_CLAIM, Auth0, allow_admin_app, connect, die,
                  read_env_file, write_env)

ACTION = "eu-add-roles"
APP = "EU dashboard"   # ONE Auth0 app for the project: its local address and its live one
OLD_APPS = ("EU TPD dashboard dev", "EU TPD dashboard")   # the two apps it replaces (20 Nov): deleted when found
ACTION_CODE = """\
exports.onExecutePostLogin = async (event, api) => {{
  // the dashboard's roles only (no other roles go in this claim)
  const roles = (event.authorization?.roles || []).filter(r => r.startsWith("eu-"));
  api.idToken.setCustomClaim("{claim}", roles);
}};
"""


def app_settings(urls: list[str]) -> dict:
    urls = [u.rstrip("/") for u in urls]
    return {
        "app_type": "regular_web",
        "callbacks": [f"{u}/auth/callback" for u in urls],
        "allowed_logout_urls": [f"{u}/" for u in urls],
        "web_origins": urls,
        "grant_types": ["authorization_code"],
        "token_endpoint_auth_method": "client_secret_post",
        "oidc_conformant": True,
        "jwt_configuration": {"alg": "RS256"},
    }


def upsert_client(api: Auth0, name: str, urls: list[str]) -> dict:
    existing = next((c for c in api.get("/clients", params={"fields": "client_id,name", "include_fields": "true", "per_page": 100})
                     if c.get("name") == name), None)
    if existing:
        client = api.patch(f"/clients/{existing['client_id']}", app_settings(urls))
        print(f"  updated app '{name}' ({client['client_id']}): {', '.join(urls)}")
    else:
        client = api.post("/clients", {"name": name, **app_settings(urls)})
        print(f"  created app '{name}' ({client['client_id']}): {', '.join(urls)}")
    return client


def wait_until_built(api: Auth0, action_id: str, seconds: int = 90) -> None:
    """Auth0 builds an action in the background after every change, and refuses to deploy it until that has finished."""
    for _ in range(seconds):
        status = api.get(f"/actions/actions/{action_id}").get("status")
        if status == "built":
            return
        if status == "failed":
            die(f"Auth0 could not build the action '{ACTION}'")
        time.sleep(1)
    die(f"Auth0 had not built the action '{ACTION}' after {seconds} s: run this script again")


def upsert_action(api: Auth0, claim: str) -> None:
    code = ACTION_CODE.format(claim=claim)
    listing = api.get("/actions/actions", params={"actionName": ACTION})
    match = next((a for a in listing.get("actions", []) if a.get("name") == ACTION), None)
    if match:
        api.patch(f"/actions/actions/{match['id']}", {"code": code})
        action_id = match["id"]
        print(f"  updated action '{ACTION}'")
    else:
        action_id = api.post("/actions/actions", {"name": ACTION, "supported_triggers": [{"id": "post-login", "version": "v3"}],
                                                  "code": code, "dependencies": []})["id"]
        print(f"  created action '{ACTION}'")
    wait_until_built(api, action_id)
    api.post(f"/actions/actions/{action_id}/deploy", {})
    current = api.get("/actions/triggers/post-login/bindings").get("bindings", [])
    if any(b.get("display_name") == ACTION or (b.get("action") or {}).get("name") == ACTION for b in current):
        print("  action already in the post-login flow")
        return
    bindings = [{"ref": {"type": "binding_id", "value": b["id"]}, "display_name": b.get("display_name", "")} for b in current]
    api.patch("/actions/triggers/post-login/bindings",
              {"bindings": bindings + [{"ref": {"type": "action_name", "value": ACTION}, "display_name": ACTION}]})
    print("  added action to the post-login flow (after any existing ones)")


def upsert_roles(api: Auth0) -> None:
    for role, what in ((ROLE_USER, "can use the EU dashboard"), (ROLE_ADMIN, "dashboard user + admin")):
        if any(r.get("name") == role for r in api.get("/roles", params={"name_filter": role})):
            print(f"  role '{role}' exists")
        else:
            api.post("/roles", {"name": role, "description": what})
            print(f"  created role '{role}'")


def connections(api: Auth0, client_ids: list[str], name: str) -> None:
    """The dashboard's own login database (created if missing, sign-up off) and no other connection for the dashboard apps."""
    conns = api.get("/connections", params={"per_page": 100})
    db = next((c for c in conns if c.get("name") == name), None)
    if db and db.get("strategy") != "auth0":
        die(f"connection '{name}' exists but is not a database connection")
    wanted = {"disable_signup": True, "brute_force_protection": True, "passwordPolicy": "good",
              # a username (e.g. eu_user_1) as well as the email: log in with either
              "requires_username": True, "validation": {"username": {"min": 3, "max": 30}}}
    if not db:
        db = api.post("/connections", {"name": name, "strategy": "auth0", "display_name": "EU dashboard", "options": wanted})
        print(f"  created login database '{name}' (sign-up off, usernames on)")
    else:
        options = dict(db.get("options") or {})
        if any(options.get(k) != v for k, v in wanted.items()):
            options.update(wanted)
            api.patch(f"/connections/{db['id']}", {"options": options})
        print(f"  login database '{name}' exists (sign-up off, usernames on)")
    api.patch(f"/connections/{db['id']}/clients", [{"client_id": cid, "status": True} for cid in client_ids])
    print(f"  '{name}': on for the dashboard apps")
    for c in conns:
        if c["id"] != db["id"]:
            api.patch(f"/connections/{c['id']}/clients", [{"client_id": cid, "status": False} for cid in client_ids])
            print(f"  '{c.get('name')}' ({c.get('strategy')}): off for the dashboard apps")


def gcloud_secret(project: str, name: str, value: str) -> None:
    """Create the secret or add a new version; the value goes through stdin, never the command line."""
    exists = subprocess.run(["gcloud", "secrets", "describe", name, "--project", project], capture_output=True).returncode == 0
    cmd = (["gcloud", "secrets", "versions", "add", name] if exists else ["gcloud", "secrets", "create", name]) + \
          ["--project", project, "--data-file=-"]
    r = subprocess.run(cmd, input=value.encode(), capture_output=True)
    if r.returncode != 0:
        die(f"gcloud could not store {name}: {r.stderr.decode()[:300]}")
    print(f"  {'new version of' if exists else 'created'} secret {name} in {project}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--dev-url", action="append", default=[],
                    help="a local address of the dashboard (repeat; default http://localhost:8080): e.g. :8080 demo and :8082 v2")
    ap.add_argument("--prod-url", action="append", default=[], help="a public address of the dashboard (repeat for each)")
    ap.add_argument("--roles-claim", default=ROLES_CLAIM)
    ap.add_argument("--db-connection", default=DB_CONNECTION, help="the dashboard's own login database (default eu-users)")
    ap.add_argument("--no-write-env", action="store_true", help="don't write the dev app's settings into hosting/login/.env")
    ap.add_argument("--store-prod-secrets", metavar="PROJECT", help="put the prod client secret + a session secret into Secret Manager")
    a = ap.parse_args()

    api = connect()
    print("Application:")
    app = upsert_client(api, APP, list(dict.fromkeys((a.dev_url or ["http://localhost:8080"]) + a.prod_url)))
    if not a.prod_url:
        print("  (local address only: give --prod-url for the live one)")
    for c in api.get("/clients", params={"fields": "client_id,name", "include_fields": "true", "per_page": 100}):
        if c.get("name") in OLD_APPS:
            api.delete(f"/clients/{c['client_id']}")
            print(f"  deleted old app '{c['name']}' ({c['client_id']})")
    print("Connections:")
    connections(api, [app["client_id"]], a.db_connection)
    write_env(CONFIG, {"AUTH0_DB_CONNECTION": a.db_connection})
    allow_admin_app(api, a.db_connection)
    print(f"  '{a.db_connection}': on for the admin app this token belongs to (needed to create users; it can't log anyone in)")
    print("Roles:")
    upsert_roles(api)
    print("Roles action:")
    upsert_action(api, a.roles_claim)

    if not a.no_write_env:
        print("Local settings (the same app):")
        env = {"AUTH0_DOMAIN": api.domain, "AUTH0_CLIENT_ID": app["client_id"], "AUTH0_CLIENT_SECRET": app["client_secret"],
               "AUTH0_ROLES_CLAIM": a.roles_claim}
        if len(read_env_file(CHATBOT_ENV).get("SESSION_SECRET", "")) < 32:
            env["SESSION_SECRET"] = secrets.token_urlsafe(48)
        write_env(CHATBOT_ENV, env)
    if a.store_prod_secrets:
        print("GCP Secret Manager:")
        gcloud_secret(a.store_prod_secrets, "eu-auth0-client-secret", app["client_secret"])
        # the session secret signs the login cookies: kept when it exists, so a re-run doesn't log everyone out
        if subprocess.run(["gcloud", "secrets", "describe", "eu-session-secret", "--project", a.store_prod_secrets], capture_output=True).returncode:
            gcloud_secret(a.store_prod_secrets, "eu-session-secret", secrets.token_urlsafe(48))
        else:
            print("  secret eu-session-secret: kept")
    print("\nDone.")
    print(f"  AUTH0_DOMAIN={api.domain}")
    print(f"  AUTH0_CLIENT_ID={app['client_id']}   (deploy: AUTH0_DOMAIN=... AUTH0_CLIENT_ID=... bash hosting/deploy_cloudrun.sh)")
    print("  next: add people with  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add <email>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
