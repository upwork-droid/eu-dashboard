"""Step 2's shared pieces: the EU prompt (kind + stance), reading the replies, the comment key, the ICA key and client.
Used by tag_comments.py (the full run) and tagging_test.py (the speed / quality test), so both send the same prompt.
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from openai import AsyncOpenAI

ROOT = Path(__file__).resolve().parent.parent.parent   # EU_TPD_dashboard


def comment_key(original, translation):
    """The key the tags are stored under: the same as the Japan pipeline and scripts/normalize_comments.py."""
    return hashlib.sha256(f"{original}\x1f{translation}".encode("utf-8")).hexdigest()[:24]


MODEL = "gpt-6-luna"


PROMPT_VERSION = "eu-kind-stance-v1 (18 Nov 2026)"


KINDS, STANCES = "SPCO", "+-0"


SYSTEM = """You sort social-media comments written under the posts of Members of the European Parliament (MEPs).

For each comment give its KIND:
S = specific: names a topic, policy, law, party, event or issue, or makes a specific claim, request, question, criticism or
    evaluation ("against the Green Deal", "why did you vote for the migration pact?", "great work on the farmers' protest",
    pointed sarcasm about something the MEP did).
P = generic support: thanks, greetings, congratulations, cheering, praise or loyalty with nothing specific
    ("Bravo!", "Well done, Marion", "Happy birthday", "you're the best", "I support you").
C = generic criticism: insults, "resign", "liar", "traitor", "go away" with nothing specific.
O = other: off-topic chat, comments on looks / food / photos, ads, spam, chain messages, fragments that can't be understood.

and its STANCE toward the MEP who posted:
+ = supports or praises the MEP, or agrees with their post
- = criticises or opposes the MEP, or disagrees with their post
0 = neither, mixed, unclear, or only about someone else (criticism of other politicians, parties or the EU is not
    criticism of the MEP)

Each comment comes as "n. ORIGINAL: <text> | EN: <English translation>" or "n. EN: <English>". Reply with JSON only:
{"labels": ["S+", "P+", "C-", "O0", ...]}: exactly one kind letter + one stance sign per comment, in order."""


def env(name):
    if os.environ.get(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip()
    return ""


ICA_KEY_FILE = Path.home() / ".config" / "ica" / "api_key"   # where the translation notebook saves the ICA key


def ica_key():
    """The key the translation notebook saved (ICA_KEY_FILE) first, as the notebook does, then ICA_API_KEY from the shell or
    EU_TPD_dashboard/.env. Never printed; 'Bearer ' and surrounding spaces are removed."""
    for value in (ICA_KEY_FILE.read_text(encoding="utf-8") if ICA_KEY_FILE.is_file() else "", env("ICA_API_KEY")):
        key = value.strip()
        if key.casefold().startswith("bearer "):
            key = key[7:].strip()
        if key:
            if any(c.isspace() for c in key):
                sys.exit("the ICA key has spaces or line breaks inside it: paste only the key")
            return key
    sys.exit(f"no ICA key: run the translation notebook's key cell once (saves {ICA_KEY_FILE}) or set ICA_API_KEY")


def client_for(key):
    return AsyncOpenAI(api_key=key, base_url=env("ICA_BASE_URL") or "https://api.servicesessentials.ibm.com/v1/agents",
                       timeout=240, max_retries=0, default_headers={"User-Agent": "eu-mep-comments/1.0"})


def client():
    return client_for(ica_key())


def saved_keys():
    """Every saved ICA key: [(file name, key)] from ~/.config/ica/api_key, api_key_2, api_key_3, ... ('Bearer ' and
    surrounding spaces removed); falls back to ICA_API_KEY. Never printed."""
    found = []
    for path in sorted(ICA_KEY_FILE.parent.glob("api_key*")):
        key = path.read_text(encoding="utf-8").strip()
        key = key[7:].strip() if key.casefold().startswith("bearer ") else key
        if key and not any(c.isspace() for c in key):
            found.append((path.name, key))
    return found or ([("ICA_API_KEY", env("ICA_API_KEY"))] if env("ICA_API_KEY") else [])


def clip(s, n=400):
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def error_text(e):
    """The error with ICA's own reply (body and request ID), which the plain message leaves out."""
    response, body = getattr(e, "response", None), getattr(e, "body", None)
    reply = ""
    if response is not None:
        try:
            reply = response.text
        except Exception:   # noqa: BLE001
            reply = ""
        request_id = response.headers.get("x-request-id") or response.headers.get("x-correlation-id")
        reply += f" [request id {request_id}]" if request_id else ""
    if not reply and body:
        reply = json.dumps(body)
    return f"{type(e).__name__}: {e} | ICA replied: {reply or '(nothing)'}"[:900]


def parse(text, n):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        labels = json.loads(m.group(0))["labels"] if m else None
    except (ValueError, KeyError, TypeError):
        labels = None
    if not isinstance(labels, list):
        labels = re.findall(r'"([SPCO][+\-0])"', text or "")   # salvage from broken JSON
    labels = [str(x).strip().upper() for x in labels]
    if len(labels) == n and all(len(x) == 2 and x[0] in KINDS and x[1] in STANCES for x in labels):
        return labels
    return None
