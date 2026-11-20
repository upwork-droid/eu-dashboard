"""Checks every saved ICA key (~/.config/ica/api_key, api_key_2, ...) with one one-comment tagging call each.
Prints which files work and ICA's reply for those that don't. Never prints a key.

  ~/miniconda3/envs/profile_analysis/bin/python 5_member_analysis/audit/check_ica_keys.py      (from EU_TPD_dashboard)
"""
import asyncio
import sys
from pathlib import Path

from openai import AsyncOpenAI

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comment_tags import MODEL, SYSTEM, env, error_text  # noqa: E402

KEY_DIR = Path.home() / ".config" / "ica"


async def check(path):
    key = path.read_text(encoding="utf-8").strip()
    key = key[7:].strip() if key.casefold().startswith("bearer ") else key
    if not key or any(c.isspace() for c in key):
        return "empty, or spaces / line breaks inside: save it again"
    client = AsyncOpenAI(api_key=key, base_url=env("ICA_BASE_URL") or "https://api.servicesessentials.ibm.com/v1/agents",
                         timeout=120, max_retries=0, default_headers={"User-Agent": "eu-mep-comments/1.0"})
    try:
        async with client:
            r = await client.chat.completions.create(model=MODEL, reasoning_effort="low", messages=[
                {"role": "system", "content": SYSTEM}, {"role": "user", "content": "1. EN: Bravo!"}])
        return f"works ({MODEL} replied {(r.choices[0].message.content or '')[:30]!r})"
    except Exception as e:   # noqa: BLE001
        return f"refused: {error_text(e)}"


async def main():
    files = sorted(KEY_DIR.glob("api_key*"))
    if not files:
        sys.exit(f"no key files in {KEY_DIR}")
    for path, result in zip(files, await asyncio.gather(*(check(p) for p in files))):
        print(f"{path.name:<12} {result}")


if __name__ == "__main__":
    asyncio.run(main())
