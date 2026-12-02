"""Shared helpers for the Auth0 scripts (provision.py, users.py): a thin Management API client and how to log in to it.
Taken from KAI (hosting/auth0, itself from ARIA) for the EU dashboard: its own apps, roles and login database in the tenant shared with KAI and ARIA (trustlogin).

Management API access (pick ONE; never committed, never printed):
  A) a short-lived token: Auth0 dashboard -> Applications -> APIs -> Auth0 Management API -> API Explorer -> copy the token,
     then  export AUTH0_MGMT_TOKEN=eyJ...   (valid ~24 h; read from the environment only, never saved)
     The token is too long to paste into a terminal line; this waits while you copy it, then reads the clipboard:
       read -r "?Copy the token in Auth0, then press Enter " && export AUTH0_MGMT_TOKEN="$(pbpaste)" && pbcopy < /dev/null
  B) a Machine-to-Machine app authorised for the Auth0 Management API (a tenant usually has the "API Explorer Application"):
     AUTH0_M2M_CLIENT_ID / AUTH0_M2M_CLIENT_SECRET in the environment, or saved in hosting/auth0/.auth0-provision.env (chmod 600,
     git-ignored) after the first interactive run.
AUTH0_DOMAIN (e.g. <tenant>.eu.auth0.com) comes from the environment, that file, or hosting/login/.env.
"""
from __future__ import annotations

import base64
import getpass
import json
import os
import sys
from pathlib import Path
from typing import Any

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CONFIG = HERE / ".auth0-provision.env"
CHATBOT_ENV = ROOT / "hosting" / "login" / ".env"   # the dev app's settings, for a local run of the login service
TIMEOUT = 30

ROLES_CLAIM = "https://eu-dashboard/roles"
ROLE_USER, ROLE_ADMIN = "eu-user", "eu-admin"
ROLE_MAIA = "eu-maia"   # MAIA's chat, on top of the dashboard (maia-be MAIA_ROLES="eu-admin eu-maia"; 2 Dec 2026)
DB_CONNECTION = "eu-users"   # the EU dashboard's own login database in the shared tenant (KAI's is kai-users)
                              # (Username-Password-Authentication). provision.py creates it; override with AUTH0_DB_CONNECTION.


def die(msg: str):
    print(f"error: {msg}", file=sys.stderr)
    raise SystemExit(1)


class Auth0:
    """Thin Management API client."""

    def __init__(self, domain: str, token: str) -> None:
        self.domain = domain
        self.token = token
        self.base = f"https://{domain}/api/v2"
        self.session = requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}", "Content-Type": "application/json"})

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        resp = self.session.request(method, f"{self.base}{path}", timeout=TIMEOUT, **kw)
        if resp.status_code >= 400:
            die(f"{method} {path} -> {resp.status_code}: {resp.text[:400]}")
        return resp.json() if resp.content else {}

    def get(self, path: str, **kw: Any) -> Any:
        return self._req("GET", path, **kw)

    def post(self, path: str, body: Any) -> Any:
        return self._req("POST", path, data=json.dumps(body))

    def patch(self, path: str, body: Any) -> Any:
        return self._req("PATCH", path, data=json.dumps(body))

    def delete(self, path: str, body: Any = None) -> Any:
        return self._req("DELETE", path, **({"data": json.dumps(body)} if body is not None else {}))


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines -> dict (blank lines and comments ignored)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def write_env(path: Path, values: dict[str, str]) -> None:
    """Merge KEY=VALUE pairs into a file, keeping its other lines; chmod 600. Prints the keys, never the values."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    remaining = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        out.append(f"{key}={remaining.pop(key)}" if key in remaining else line)
    out += [f"{k}={v}" for k, v in remaining.items()]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    print(f"  wrote {', '.join(values)} to {path}")


def mgmt_token(domain: str, client_id: str, client_secret: str) -> str:
    """A Management API token from M2M credentials (client_credentials grant)."""
    resp = requests.post(f"https://{domain}/oauth/token", timeout=TIMEOUT, json={
        "client_id": client_id, "client_secret": client_secret, "audience": f"https://{domain}/api/v2/",
        "grant_type": "client_credentials"})
    if resp.status_code >= 400:
        die(f"could not get a Management API token: {resp.status_code}: {resp.text[:300]}")
    return resp.json()["access_token"]


def connect() -> Auth0:
    """Log in to the Management API (token or M2M, prompting in a terminal) and remember the durable settings (not the token)."""
    interactive = sys.stdin.isatty()
    cfg = {**read_env_file(CHATBOT_ENV), **read_env_file(CONFIG)}

    def val(key: str) -> str:
        return (os.getenv(key, "") or cfg.get(key, "")).strip()

    domain = val("AUTH0_DOMAIN").removeprefix("https://").rstrip("/")
    if not domain and interactive:
        domain = input("Auth0 domain (the tenant shared with KAI and ARIA: trustlogin.eu.auth0.com): ").strip()
    if not domain:
        die("set AUTH0_DOMAIN (or run in a terminal to be prompted)")
    token = os.getenv("AUTH0_MGMT_TOKEN", "").strip()
    m2m_id, m2m_secret = val("AUTH0_M2M_CLIENT_ID"), val("AUTH0_M2M_CLIENT_SECRET")
    if not token and not (m2m_id and m2m_secret) and interactive:
        print("Log in to the Auth0 Management API:")
        print("  paste a token from Dashboard -> APIs -> Auth0 Management API -> API Explorer,")
        print("  or leave it blank to enter Machine-to-Machine client credentials instead.")
        token = getpass.getpass("  Management API token (hidden): ").strip()
        if not token:
            m2m_id = input("  M2M Client ID: ").strip()
            m2m_secret = getpass.getpass("  M2M Client Secret (hidden): ").strip()
    if token and (not token.startswith("eyJ") or any(c.isspace() for c in token) or token.count(".") != 2):
        die("AUTH0_MGMT_TOKEN doesn't look like a Management API token (it should start with eyJ and have no spaces or line "
            "breaks). Copy the token in Auth0's API Explorer right before setting it, e.g. with the waiting command in mgmt.py.")
    if not token:
        if not (m2m_id and m2m_secret):
            die("set AUTH0_MGMT_TOKEN, or AUTH0_M2M_CLIENT_ID + AUTH0_M2M_CLIENT_SECRET (or run in a terminal to be prompted)")
        token = mgmt_token(domain, m2m_id, m2m_secret)
    saved = {"AUTH0_DOMAIN": domain}
    if m2m_id and m2m_secret:
        saved.update(AUTH0_M2M_CLIENT_ID=m2m_id, AUTH0_M2M_CLIENT_SECRET=m2m_secret)
    write_env(CONFIG, saved)
    return Auth0(domain, token)


def token_client_id(api: Auth0) -> str:
    """The app the Management API token belongs to (its azp claim), e.g. the tenant's "API Explorer Application"."""
    try:
        part = api.token.split(".")[1]
        return str(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("azp") or "")
    except (IndexError, ValueError):
        return ""


def allow_admin_app(api: Auth0, name: str) -> None:
    """Auth0 only lets an app create users in a login database that is switched on for that app. The admin app (whose token
    this is) is machine-to-machine: it can't log anyone in, so switching the dashboard's database on for it only allows these scripts to
    create and update dashboard accounts."""
    cid = token_client_id(api)
    db = next((c for c in api.get("/connections", params={"per_page": 100}) if c.get("name") == name), None)
    if cid and db:
        api.patch(f"/connections/{db['id']}/clients", [{"client_id": cid, "status": True}])


def db_connection() -> str:
    """The login database the dashboard's accounts live in (environment, then the saved config, then eu-users)."""
    return (os.getenv("AUTH0_DB_CONNECTION") or read_env_file(CONFIG).get("AUTH0_DB_CONNECTION") or DB_CONNECTION).strip()


def role_ids(api: Auth0) -> dict[str, str]:
    """The dashboard roles' ids by name (dies if provision.py hasn't created them yet)."""
    have = {r["name"]: r["id"] for r in api.get("/roles", params={"per_page": 100})}
    missing = [r for r in (ROLE_USER, ROLE_ADMIN) if r not in have]
    if missing:
        die(f"role(s) {', '.join(missing)} missing: run hosting/auth0/provision.py first")
    return {r: have[r] for r in (ROLE_USER, ROLE_ADMIN)}
