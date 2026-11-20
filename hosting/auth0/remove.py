#!/usr/bin/env python3
"""Remove everything provision.py made in a tenant (e.g. one it was run in by mistake). Nothing else is touched.

  export AUTH0_DOMAIN=<that tenant's domain>  AUTH0_MGMT_TOKEN="$(pbpaste)"
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/remove.py            # lists what it would delete, then asks you to type the domain

Deletes, if present: the app "EU dashboard" (and the two it replaced, "EU TPD dashboard dev" and "EU TPD dashboard"), the roles eu-user and eu-admin, the post-login Action "eu-add-roles"
(taken out of the flow first), and the dashboard's login database "eu-users" (with its accounts; add --keep-database to keep it).
Other apps, roles, actions and connections are left as they are.

Management API scopes needed: read:clients delete:clients read:roles delete:roles read:actions update:actions delete:actions
read:connections delete:connections. Login to the API: see mgmt.py.
"""
from __future__ import annotations

import argparse
import sys

from mgmt import ROLE_ADMIN, ROLE_USER, connect, db_connection, die

APPS = ("EU dashboard", "EU TPD dashboard dev", "EU TPD dashboard")
ACTION = "eu-add-roles"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--keep-database", action="store_true", help="don't delete the dashboard's login database (and its accounts)")
    ap.add_argument("--yes", action="store_true", help="no prompt (non-interactive)")
    a = ap.parse_args()
    api = connect()

    apps = [c for c in api.get("/clients", params={"fields": "client_id,name", "include_fields": "true", "per_page": 100})
            if c.get("name") in APPS]
    roles = [r for r in api.get("/roles", params={"per_page": 100}) if r.get("name") in (ROLE_USER, ROLE_ADMIN)]
    actions = [x for x in api.get("/actions/actions", params={"actionName": ACTION}).get("actions", []) if x.get("name") == ACTION]
    db = [] if a.keep_database else [c for c in api.get("/connections", params={"per_page": 100})
                                     if c.get("name") == db_connection() and c.get("strategy") == "auth0"]
    print(f"Tenant {api.domain}: will delete")
    for label, items in (("apps", [x["name"] for x in apps]), ("roles", [r["name"] for r in roles]),
                         ("actions", [x["name"] for x in actions]), ("login database", [c["name"] for c in db])):
        print(f"  {label}: {', '.join(items) or '(none)'}")
    if not (apps or roles or actions or db):
        print("Nothing to delete.")
        return 0
    if not a.yes:
        if not sys.stdin.isatty():
            die("add --yes to delete without a prompt")
        if input(f"Type the tenant domain ({api.domain}) to delete these: ").strip() != api.domain:
            print("Not deleted.")
            return 0

    if actions:
        current = api.get("/actions/triggers/post-login/bindings").get("bindings", [])
        keep = [b for b in current if b.get("display_name") != ACTION and (b.get("action") or {}).get("name") != ACTION]
        if len(keep) != len(current):
            api.patch("/actions/triggers/post-login/bindings",
                      {"bindings": [{"ref": {"type": "binding_id", "value": b["id"]}, "display_name": b.get("display_name", "")}
                                    for b in keep]})
            print(f"  took '{ACTION}' out of the post-login flow")
        for x in actions:
            api.delete(f"/actions/actions/{x['id']}?force=true")
            print(f"  deleted action '{x['name']}'")
    for r in roles:
        api.delete(f"/roles/{r['id']}")
        print(f"  deleted role '{r['name']}'")
    for c in apps:
        api.delete(f"/clients/{c['client_id']}")
        print(f"  deleted app '{c['name']}'")
    for c in db:
        api.delete(f"/connections/{c['id']}")
        print(f"  deleted login database '{c['name']}' (and its accounts)")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
