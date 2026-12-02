#!/usr/bin/env python3
"""Who can open the dashboard: add, remove and list people (Auth0: the EU dashboard's own login database in the shared tenant). Run provision.py once first.

  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py list
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add someone@example.com --name "Some One"        # role eu-user
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add someone@example.com --admin                  # role eu-admin
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add someone@example.com --show-password          # print a password instead of a link
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add you+eu_user_1@gmail.com --username eu_user_1 --show-password
                                                                    # log in as eu_user_1 (the email is a plus address of your inbox)
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py remove someone@example.com                       # takes the dashboard roles away
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py add someone@example.com --maia                   # eu-user + MAIA (eu-maia)
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py maia someone@example.com --on | --off            # MAIA for an existing account
  ~/miniconda3/envs/profile_analysis/bin/python hosting/auth0/users.py delete someone@example.com                       # deletes the dashboard account

Accounts live in the dashboard's own login database (eu-users, made by provision.py) in the shared tenant: separate from KAI's and ARIA's
app's accounts and passwords, even for the same email.
add: a new person gets an account with a random password nobody sees, plus a one-time link (valid 7 days) to set their own
password; send them that link. Someone who already has a dashboard account just gets the role (--reset-link makes a password link for
them too). Access is the role: remove takes it away and keeps the account.
--show-password: instead of the link, the new account gets a generated password that is printed ONCE (Auth0 keeps only a hash,
so it can never be shown again; nothing is saved). For an existing account it is refused unless --reset-password is also given.
A person already logged in keeps their session until it ends (SESSION_HOURS, 8 h by default); to cut everyone off at once, set a
new SESSION_SECRET and redeploy.

Management API scopes needed: read:users create:users update:users delete:users read:roles read:role_members
create:role_members delete:role_members create:user_tickets read:connections update:connections. Login to the API: see mgmt.py.
"""
from __future__ import annotations

import argparse
import re
import secrets
import string
import sys

from mgmt import ROLE_ADMIN, ROLE_MAIA, ROLE_USER, Auth0, allow_admin_app, connect, db_connection, die, role_ids

TICKET_DAYS = 7


def random_password(length: int = 20) -> str:
    """Satisfies Auth0's password rules. Shown only with --show-password (once), never stored."""
    pool = string.ascii_letters + string.digits + "!@#$%^&*()-_=+"
    while True:
        pw = "".join(secrets.choice(pool) for _ in range(length))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw) and any(not c.isalnum() for c in pw):
            return pw


def find_user(api: Auth0, email: str) -> dict | None:
    """The dashboard account for this email (in the dashboard's own login database)."""
    for u in api.get("/users-by-email", params={"email": email}):
        if any(i.get("connection") == db_connection() for i in u.get("identities", [])):
            return u
    return None


def free_username(api: Auth0, email: str) -> str:
    """The login database asks for a username as well as the email (provision.py). Without --username: the part of the email before
    the @ (letters, digits and _ only, 3-30 characters), with _2, _3 ... added when someone in this database already has it."""
    base = (re.sub(r"[^a-z0-9_]+", "_", email.split("@")[0]).strip("_") or "user")[:26].ljust(3, "_")
    for n in range(1, 100):
        name = base if n == 1 else f"{base}_{n}"
        found = api.get("/users", params={"q": f'username:"{name}"', "search_engine": "v3", "fields": "identities", "include_fields": "true"})
        if not any(i.get("connection") == db_connection() for u in found for i in u.get("identities", [])):
            return name
    die(f"no free username for {email}: give one with --username")


def password_link(api: Auth0, user_id: str, return_url: str) -> str:
    body = {"user_id": user_id, "ttl_sec": TICKET_DAYS * 86400, "mark_email_as_verified": True}
    if return_url:
        body["result_url"] = return_url
    return api.post("/tickets/password-change", body)["ticket"]


def maia_role_id(api: Auth0) -> str:
    """The eu-maia role's id, made the first time (its users see MAIA when maia-be's MAIA_ROLES lists it)."""
    for r in api.get("/roles", params={"name_filter": ROLE_MAIA}):
        if r.get("name") == ROLE_MAIA:
            return r["id"]
    return api.post("/roles", {"name": ROLE_MAIA, "description": "can use MAIA (the chat) on the EU dashboard"})["id"]


def cmd_add(api: Auth0, a) -> None:
    email = a.email.strip().lower()
    ids = role_ids(api)
    want, other = (ROLE_ADMIN, ROLE_USER) if a.admin else (ROLE_USER, ROLE_ADMIN)
    user, link, shown, username = find_user(api, email), "", "", ""
    if user:
        print(f"  {email} already has an account ({user['user_id']}): adding the role only")
        if a.show_password:
            if not a.reset_password:
                die(f"{email} already has a dashboard password. To replace it and print the new one, add --reset-password")
            shown = random_password()
            allow_admin_app(api, db_connection())
            api.patch(f"/users/{user['user_id']}", {"password": shown, "connection": db_connection()})
            print("  dashboard password replaced")
        elif a.reset_link:
            link = password_link(api, user["user_id"], a.return_url)
    else:
        allow_admin_app(api, db_connection())   # Auth0: the admin app must be allowed on the database to create users in it
        password = random_password()
        username = a.username.strip() or free_username(api, email)
        user = api.post("/users", {"connection": db_connection(), "email": email, "password": password,
                                   "email_verified": bool(a.show_password), "verify_email": False,
                                   **({"name": a.name.strip()} if a.name.strip() else {}),
                                   "username": username})
        print(f"  created account {email}, username {username} ({user['user_id']})")
        if a.show_password:
            shown = password
        else:
            link = password_link(api, user["user_id"], a.return_url)
    api.post(f"/users/{user['user_id']}/roles", {"roles": [ids[want]]})
    api.delete(f"/users/{user['user_id']}/roles", {"roles": [ids[other]]})
    if a.maia:
        api.post(f"/users/{user['user_id']}/roles", {"roles": [maia_role_id(api)]})
    print(f"  role: {want}" + (f" + {ROLE_MAIA} (MAIA)" if a.maia else ""))
    if username:
        print(f"\n  Log in as: {username}  (or {email})")
    if link:
        print(f"\n  Send {email} this link to set their password (valid {TICKET_DAYS} days, works once):\n  {link}")
    if shown:
        print(f"\n  Password for {email} (shown once, not saved anywhere; send it by a private channel and ask them to change it")
        print(f"  with 'Forgot password' on the login page):\n  {shown}")


def cmd_remove(api: Auth0, a) -> None:
    email = a.email.strip().lower()
    user = find_user(api, email) or die(f"{email}: no dashboard account ({db_connection()})")
    api.delete(f"/users/{user['user_id']}/roles", {"roles": list(role_ids(api).values()) + [maia_role_id(api)]})
    print(f"  {email}: dashboard roles removed (account kept). A current session ends within SESSION_HOURS (8 h by default).")


def cmd_delete(api: Auth0, a) -> None:
    email = a.email.strip().lower()
    user = find_user(api, email)
    if not user:
        print(f"  {email}: no account, nothing to delete")
        return
    if not a.yes:
        if not sys.stdin.isatty():
            die("add --yes to delete without a prompt")
        print("  This deletes the dashboard account. To only take access away: remove.")
        if input(f"  type 'delete' to delete {email}: ").strip() != "delete":
            print("  not deleted")
            return
    api.delete(f"/users/{user['user_id']}")
    print(f"  deleted {email} ({user['user_id']})")


def cmd_maia(api: Auth0, a) -> None:
    """MAIA on or off for an existing dashboard account: the eu-maia role (a current session sees it at its next login)."""
    email = a.email.strip().lower()
    user = find_user(api, email) or die(f"{email}: no dashboard account ({db_connection()}): add it first")
    rid = maia_role_id(api)
    if a.off:
        api.delete(f"/users/{user['user_id']}/roles", {"roles": [rid]})
        print(f"  {email}: MAIA off ({ROLE_MAIA} removed; the dashboard stays)")
    else:
        api.post(f"/users/{user['user_id']}/roles", {"roles": [rid]})
        print(f"  {email}: MAIA on ({ROLE_MAIA}); they see it after their next login")


def cmd_list(api: Auth0, a) -> None:
    for name, rid in {**role_ids(api), ROLE_MAIA: maia_role_id(api)}.items():
        users = api.get(f"/roles/{rid}/users", params={"per_page": 100})
        print(f"{name} ({len(users)}):")
        for u in sorted(users, key=lambda u: (u.get("email") or "")):
            print(f"  {u.get('email') or u.get('user_id')}" + (f"  ({u['name']})" if u.get("name") and u.get("name") != u.get("email") else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("add", help="give someone access (creates the account if needed)")
    p.add_argument("email")
    p.add_argument("--name", default="")
    p.add_argument("--username", default="", help="a login name as well as the email, e.g. eu_user_1 (new accounts only; default: made from the email)")
    p.add_argument("--admin", action="store_true", help="role eu-admin instead of eu-user")
    p.add_argument("--reset-link", action="store_true", help="also make a set-password link for an existing account")
    p.add_argument("--return-url", default="", help="where the set-password page sends them afterwards (the dashboard address)")
    p.add_argument("--show-password", action="store_true", help="print a generated password once instead of making a link")
    p.add_argument("--reset-password", action="store_true", help="with --show-password: replace an EXISTING account's password")
    p.add_argument("--maia", action="store_true", help="also MAIA (role eu-maia)")
    p = sub.add_parser("maia", help="MAIA on or off for an existing account")
    p.add_argument("email")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--on", action="store_true")
    g.add_argument("--off", action="store_true")
    p = sub.add_parser("remove", help="take the dashboard roles away (keeps the account)")
    p.add_argument("email")
    p = sub.add_parser("delete", help="delete the dashboard account")
    p.add_argument("email")
    p.add_argument("--yes", action="store_true")
    sub.add_parser("list", help="everyone with a dashboard role")
    a = ap.parse_args()
    api = connect()
    {"add": cmd_add, "remove": cmd_remove, "delete": cmd_delete, "list": cmd_list, "maia": cmd_maia}[a.cmd](api, a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
