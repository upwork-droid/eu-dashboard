"""Machine translation into English with the GTech / Straker MT API (https://mt-api.straker.global, Watson-compatible).

  from mt_api import translate
  results = asyncio.run(translate(["Labas rytas", "Good morning"]))
  # -> [{"mt": "Good morning", "language": "lt", "confidence": 1.0}, {"mt": "Good morning", "language": "en", "confidence": 1.0}]

1. /v3/identify   every text on its own (the API takes one a call), many calls at once
2. /v3/translate  the texts of one language together, up to BATCH texts or BATCH_CHARS characters a call, source = that language,
                  target = en. English texts are kept as they are.
A text that could not be done comes back as None. Credentials: ~/.config/straker/credentials.json (never printed).
"""
import asyncio
import collections
import json
from pathlib import Path

import httpx

URL = "https://mt-api.straker.global/v3"
CREDENTIALS = Path("~/.config/straker/credentials.json").expanduser()
AT_ONCE = 48            # calls at the same time (measured 29 Dec 2026: 12 -> 1,700 texts a minute, 24 -> 3,200, 48 -> 4,400, no errors)
BATCH = 25              # texts in one translate call
BATCH_CHARS = 10_000    # and at most this many characters


class MT:
    def __init__(self, http, at_once=AT_ONCE):
        self.http, self.gate, self.lock = http, asyncio.Semaphore(at_once), asyncio.Lock()
        self.token, self.errors = None, collections.Counter()

    async def login(self, refused=None):
        """The access token (valid an hour), fetched once and again when the API refuses it."""
        async with self.lock:
            if self.token is None or self.token == refused:
                c = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
                r = await self.http.post(c["oAuthServerUrl"].rstrip("/") + "/token", data={"grant_type": "client_credentials"},
                                         auth=(c["clientId"], c["secret"]))
                if r.status_code != 200:
                    raise SystemExit(f"the MT login was refused ({r.status_code}): check {CREDENTIALS}")
                self.token = r.json()["access_token"]
            return self.token

    async def call(self, path, headers=None, **body):
        """POST -> the JSON; busy or broken answers are tried again, None when it fails for good."""
        for attempt in range(5):
            token = await self.login()
            try:
                async with self.gate:
                    r = await self.http.post(URL + path, headers={**(headers or {}), "Authorization": f"Bearer {token}"}, **body)
            except httpx.HTTPError as e:
                self.errors[type(e).__name__] += 1
            else:
                if r.status_code == 200:
                    return r.json()
                self.errors[f"{path} {r.status_code}: {r.text[:100]}"] += 1
                if r.status_code == 401:
                    await self.login(refused=token)
                    continue
                if r.status_code not in (429, 500, 502, 503, 504):
                    return None
            await asyncio.sleep(2 ** attempt)
        return None

    async def identify(self, text):
        d = await self.call("/identify", headers={"Content-Type": "text/plain;charset=UTF-8"}, content=text.encode("utf-8"))
        best = (d or {}).get("languages") or [{}]
        return best[0].get("language"), best[0].get("confidence")

    async def translate(self, texts, source):
        """One language's texts -> their English; a batch the API refuses is halved until the bad text is alone."""
        d = await self.call("/translate", json={"text": texts, "source": source, "target": "en"})
        got = [t["translation"] for t in (d or {}).get("translations", [])]
        if len(got) == len(texts):
            return got
        if len(texts) == 1:
            return [None]
        half = len(texts) // 2
        return sum(await asyncio.gather(self.translate(texts[:half], source), self.translate(texts[half:], source)), [])


def batches(indexes, texts):
    batch, size = [], 0
    for i in indexes:
        if batch and (len(batch) >= BATCH or size + len(texts[i]) > BATCH_CHARS):
            yield batch
            batch, size = [], 0
        batch.append(i)
        size += len(texts[i])
    if batch:
        yield batch


async def translate(texts, at_once=AT_ONCE, transport=None, errors=None):
    limits = httpx.Limits(max_connections=at_once, max_keepalive_connections=at_once)
    async with httpx.AsyncClient(timeout=90, limits=limits, transport=transport) as http:
        api, out = MT(http, at_once), [None] * len(texts)
        found = await asyncio.gather(*(api.identify(t) for t in texts))
        by_language = collections.defaultdict(list)
        for i, (language, sure) in enumerate(found):
            if language == "en":
                out[i] = {"mt": texts[i], "language": "en", "confidence": sure}
            elif language:
                by_language[language].append(i)

        async def one(batch, language):
            for i, english in zip(batch, await api.translate([texts[i] for i in batch], language)):
                if english is not None:
                    out[i] = {"mt": english, "language": language, "confidence": found[i][1]}
        await asyncio.gather(*(one(b, language) for language, idx in by_language.items() for b in batches(idx, texts)))
    if errors is not None:
        errors.update(api.errors)
    return out
