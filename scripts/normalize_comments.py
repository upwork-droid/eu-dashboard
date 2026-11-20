#!/usr/bin/env python3
"""Deterministically cap profile-level social-media comment samples.

The script selects rows only. It preserves all input columns and values, retains
all comments for profiles at or below the cap, and uses month/post Hamilton
allocation plus newest-comment selection for profiles above the cap.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
import uuid
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Set, Tuple

ALGORITHM_VERSION = "social-month-post-hamilton-v6"
AUDIT_PROFILE = "normalization_audit_profiles.csv"
AUDIT_MONTH = "normalization_audit_months.csv"
AUDIT_POST = "normalization_audit_posts.csv"
AUDIT_CONFIG = "normalization_config.json"
CSV_FIELD_LIMIT = 100_000_000

# EU (17 Nov 2026): the columns of the cleaned files step 1 writes (1_social_media/cleaned_comments/). Every preset caps per
# MEP (member_id, the cap is "comments per MEP per platform"), not per account URL as in the Japan copy.
PRESETS = {
    "x": {
        "profile_column": "member_id",
        "timestamp_column": "comment_created_at_utc",
        "post_id_column": "post_id",
        "comment_id_column": "comment_id",
        "post_url_column": "post_url",
        "rank_column": None,
        "timestamp_semantics": "comment timestamp",
    },
    "instagram": {
        "profile_column": "member_id",
        "timestamp_column": "timestamp",
        "post_id_column": "post_id",
        "comment_id_column": "comment_id",
        "post_url_column": "post_url",
        "rank_column": None,
        "timestamp_semantics": "comment timestamp",
    },
    "linkedin": {
        "profile_column": "member_id",
        "timestamp_column": "comment_created_at_utc",
        "post_id_column": "post_id",
        "comment_id_column": "comment_id",
        "post_url_column": "post_url",
        "rank_column": None,
        "timestamp_semantics": "comment timestamp",
    },
    "tiktok": {
        "profile_column": "member_id",
        "timestamp_column": "published_at",
        "post_id_column": "post_id",
        "comment_id_column": "comment_id",
        "post_url_column": "post_url",
        "rank_column": None,
        "timestamp_semantics": "comment timestamp",
    },
    "youtube": {
        "profile_column": "member_id",
        "timestamp_column": "comment_published_at",
        "post_id_column": "video_id",
        "comment_id_column": "comment_id",
        "post_url_column": None,
        "rank_column": None,
        "timestamp_semantics": "comment timestamp",
    },
    "facebook": {
        "profile_column": "member_id",
        "timestamp_column": "post_created_at_utc",
        "post_id_column": "fixed_post_id",
        "comment_id_column": None,
        "post_url_column": "source_url",
        "rank_column": None,
        "timestamp_semantics": (
            "post timestamp proxy; current Facebook source has no comment timestamp"
        ),
    },
}


class NormalizationError(RuntimeError):
    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Cap comments per profile deterministically while preserving UTC month "
            "and post representation. Supports X, Instagram, YouTube, Facebook, "
            "TikTok and custom schemas."
        )
    )
    parser.add_argument(
        "--input", required=True, nargs="+",
        help=(
            "One or more source comment CSVs. Columns must be identical unless "
            "--union-columns is used."
        ),
    )
    parser.add_argument(
        "--union-columns", action="store_true",
        help=(
            "Allow input CSVs with different optional columns. The output uses a "
            "first-seen union of all columns; configured required columns must exist "
            "in every input. Requires a configured source comment-ID column."
        ),
    )
    parser.add_argument("--output", required=True, help="Destination normalized CSV")
    parser.add_argument("--audit-dir", required=True, help="Directory for audit files")
    parser.add_argument(
        "--profile-cap", type=int, default=400,
        help="Maximum retained comments per profile (default: 400)",
    )
    parser.add_argument(
        "--platform", choices=["x", "instagram", "linkedin", "tiktok", "youtube", "facebook", "custom"],
        default="x", help="Column preset (default: x)",
    )
    parser.add_argument("--profile-column", default=None)
    parser.add_argument("--timestamp-column", default=None)
    parser.add_argument("--post-id-column", default=None)
    parser.add_argument(
        "--comment-id-column", default=None,
        help="Use an empty string to generate deterministic internal row fingerprints",
    )
    parser.add_argument(
        "--post-url-column", default=None,
        help="Use an empty string when no post URL column is available",
    )
    parser.add_argument(
        "--rank-column", default=None,
        help="Optional numeric profile-rank column used first in output sorting",
    )
    parser.add_argument(
        "--select-by-column", default=None,
        help=(
            "Numeric column (e.g. likes) that decides which comments fill each post's quota: "
            "higher first, then newest. Blank or non-numeric counts as 0. Default: newest first only."
        ),
    )
    parser.add_argument(
        "--min-chars-first", type=int, default=0,
        help=(
            "Within each post's quota, comments whose --min-chars-column is at least this value "
            "go first (before --select-by-column and the timestamp). 0 = off."
        ),
    )
    parser.add_argument(
        "--priority-rules", default=None,
        help=(
            "JSON file with topic and greeting patterns (e.g. scripts/comment_priority_rules.json). Inside each post's quota: "
            "comments that mention a topic and aren't greeting-only first, then other non-greeting comments of at least "
            "--min-chars-first characters, then the rest; within each, --select-by-column, then newest."
        ),
    )
    parser.add_argument(
        "--tags", default=None,
        help=(
            "CSV of comment kinds from 5_member_analysis/audit/classify_usefulness.py (key,kind; S = specific). Inside each "
            "post's quota specific comments go first, the rest (generic support / criticism / other) last; within each, "
            "--select-by-column, then newest. Replaces --priority-rules."
        ),
    )
    parser.add_argument(
        "--text-column", default=None,
        help="Comment text column the priority rules read (default per platform: text / comment_text / comment)",
    )
    parser.add_argument(
        "--min-chars-column", default="meaningful_character_count",
        help="Character-count column used by --min-chars-first (default: meaningful_character_count)",
    )
    parser.add_argument(
        "--exclude-replies", action="store_true",
        help="Exclude reply rows before profile capping and allocation",
    )
    parser.add_argument(
        "--reply-column", default="is_reply",
        help="Reply indicator column used with --exclude-replies (default: is_reply)",
    )
    parser.add_argument(
        "--reply-value", action="append", default=None,
        help=(
            "Value that marks a reply; repeat for multiple values. "
            "Defaults to 1,true,t,yes,y."
        ),
    )
    parser.add_argument(
        "--timestamp-fallback-csv", default=None,
        help=(
            "Optional CSV mapping post IDs to timestamps when the comment timestamp "
            "is blank. Used for sampling only; output values are unchanged."
        ),
    )
    parser.add_argument(
        "--fallback-key-column", default=None,
        help="Key column in the fallback CSV (default: configured post ID column)",
    )
    parser.add_argument(
        "--fallback-timestamp-column", default="post_created_at_utc",
        help="Timestamp column in the fallback CSV (default: post_created_at_utc)",
    )
    parser.add_argument(
        "--start-date", default=None,
        help=(
            "Inclusive UTC start date in YYYY-MM-DD format. Rows before midnight "
            "on this date are excluded before profile capping."
        ),
    )
    parser.add_argument(
        "--require-nonempty-column", action="append", default=None,
        help=(
            "Exclude rows where this column is blank; repeat for multiple columns. "
            "For completed translations only, use translated_text."
        ),
    )
    return parser


def resolve_columns(args: argparse.Namespace) -> Dict[str, Optional[str]]:
    if args.platform == "custom":
        base = {
            "profile_column": "priority_profile_url",
            "timestamp_column": "comment_created_at_utc",
            "post_id_column": "post_id",
            "comment_id_column": "comment_id",
            "post_url_column": "post_url",
            "rank_column": "priority_profile_rank",
            "timestamp_semantics": "configured timestamp",
        }
    else:
        base = dict(PRESETS[args.platform])

    for key in (
        "profile_column", "timestamp_column", "post_id_column",
        "comment_id_column", "post_url_column", "rank_column",
    ):
        supplied = getattr(args, key)
        if supplied is not None:
            base[key] = supplied.strip() or None

    for key in ("profile_column", "timestamp_column", "post_id_column"):
        if not base.get(key):
            raise NormalizationError(f"{key.replace('_', '-')} cannot be blank")
    return base


REPLY_TRUE_VALUES = {"1", "true", "t", "yes", "y"}


def row_is_reply(
    row: Mapping[str, object], reply_column: str, reply_values: Set[str]
) -> bool:
    return str(row.get(reply_column) or "").strip().casefold() in reply_values


def parse_utc(value: str, row_number: int, column: str) -> datetime:
    raw = str(value or "").strip()
    if not raw:
        raise NormalizationError(
            f"Row {row_number}: blank timestamp in column {column!r}"
        )
    candidate = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise NormalizationError(
            f"Row {row_number}: invalid timestamp {raw!r} in {column!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise NormalizationError(
            f"Row {row_number}: timestamp must be timezone-aware: {raw!r}"
        )
    return parsed.astimezone(timezone.utc)


def parse_start_date(value: Optional[str]) -> Optional[datetime]:
    if value is None:
        return None
    text = value.strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
    except ValueError as exc:
        raise NormalizationError("--start-date must use YYYY-MM-DD format") from exc
    return parsed.replace(tzinfo=timezone.utc)


def load_timestamp_fallback(
    path: Path, key_column: str, timestamp_column: str
) -> Dict[str, datetime]:
    encoding = detect_encoding(path)
    mapping: Dict[str, datetime] = {}
    with path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        missing = [column for column in (key_column, timestamp_column) if column not in fields]
        if missing:
            raise NormalizationError(
                "Fallback CSV is missing required columns: " + ", ".join(missing)
            )
        for row_number, row in enumerate(reader, start=2):
            key = str(row.get(key_column) or "").strip()
            raw_timestamp = str(row.get(timestamp_column) or "").strip()
            if not key or not raw_timestamp:
                continue
            timestamp = parse_utc(raw_timestamp, row_number, timestamp_column)
            previous = mapping.get(key)
            if previous is not None and previous != timestamp:
                raise NormalizationError(
                    f"Fallback CSV has conflicting timestamps for key {key!r}"
                )
            mapping[key] = timestamp
    if not mapping:
        raise NormalizationError("Fallback CSV contains no usable key/timestamp rows")
    return mapping


def resolve_row_timestamp(
    row: Mapping[str, object],
    row_number: int,
    columns: Mapping[str, Optional[str]],
    timestamp_fallback: Mapping[str, datetime],
) -> Tuple[datetime, bool]:
    timestamp_column = str(columns["timestamp_column"])
    raw = str(row.get(timestamp_column) or "").strip()
    if raw:
        return parse_utc(raw, row_number, timestamp_column), False
    post_id = str(row.get(columns["post_id_column"]) or "").strip()
    fallback = timestamp_fallback.get(post_id)
    if fallback is None:
        raise NormalizationError(
            f"Row {row_number}: blank timestamp in {timestamp_column!r} and no "
            f"fallback for post ID {post_id!r}"
        )
    return fallback, True


def canonical_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def detect_encoding(path: Path) -> str:
    with path.open("rb") as handle:
        prefix = handle.read(3)
    return "utf-8-sig" if prefix == b"\xef\xbb\xbf" else "utf-8"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_row(row: Mapping[str, str], columns: Sequence[str]) -> str:
    payload = json.dumps(
        [str(row.get(column) or "") for column in columns],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def synthetic_occurrence_id(base_fingerprint: str, occurrence: int) -> str:
    return f"{base_fingerprint}#{occurrence:012d}"


def synthetic_base(identifier: str) -> str:
    return identifier.rsplit("#", 1)[0]


def ratio_text(numerator: int, denominator: int, places: int = 12) -> str:
    if denominator <= 0:
        return ""
    scale = 10 ** places
    scaled = (numerator * scale + denominator // 2) // denominator
    whole, fraction = divmod(scaled, scale)
    if not fraction:
        return str(whole)
    return f"{whole}.{fraction:0{places}d}".rstrip("0")


def rank_key(value: str) -> Tuple[int, Decimal, str]:
    text = str(value or "").strip()
    try:
        return (0, Decimal(text), "")
    except (InvalidOperation, ValueError):
        return (1, Decimal(0), text)


def hamilton_allocate(
    counts: Mapping[str, int],
    target: int,
    latest: Mapping[str, datetime],
    tie_mode: str,
) -> Tuple[Dict[str, int], Dict[str, int]]:
    total = sum(counts.values())
    if target < 0 or target > total:
        raise NormalizationError(
            f"Invalid Hamilton target {target} for stratum total {total}"
        )
    if total == 0:
        return {}, {}

    quotas: Dict[str, int] = {}
    remainders: Dict[str, int] = {}
    for key, count in counts.items():
        numerator = count * target
        quotas[key] = numerator // total
        remainders[key] = numerator % total

    units = target - sum(quotas.values())
    keys = sorted(counts)
    if tie_mode == "month":
        # Stable sorts are applied from the lowest-priority tie breaker upward.
        keys.sort(reverse=True)  # month string descending
        keys.sort(key=lambda key: latest[key], reverse=True)
        keys.sort(key=lambda key: remainders[key], reverse=True)
    elif tie_mode == "post":
        keys.sort()  # post ID ascending
        keys.sort(key=lambda key: latest[key], reverse=True)
        keys.sort(key=lambda key: remainders[key], reverse=True)
    else:
        raise NormalizationError(f"Unknown Hamilton tie mode: {tie_mode}")

    for key in keys[:units]:
        quotas[key] += 1
    if sum(quotas.values()) != target:
        raise NormalizationError("Hamilton allocation did not reach its target")
    if any(quotas[key] > counts[key] for key in counts):
        raise NormalizationError("Hamilton allocation exceeded a stratum count")
    return quotas, remainders


def new_profile_state() -> MutableMapping[str, object]:
    return {"count": 0, "months": {}, "posts": set()}


def new_month_state() -> MutableMapping[str, object]:
    return {"count": 0, "latest": None, "posts": {}}


def new_post_state() -> MutableMapping[str, object]:
    return {"count": 0, "latest": None, "post_url": "", "comments": []}


TEXT_COLUMNS = {"x": "text", "instagram": "text", "linkedin": "text", "tiktok": "comment", "youtube": "comment", "facebook": "text"}
TRANSLATION_COLUMNS = {"x": "translated_comment", "instagram": "translated_comment", "linkedin": "translated_comment",
                       "tiktok": "translated_text",
                       "youtube": "translated_text", "facebook": "translated_comment"}


def comment_key(original: str, translation: str) -> str:
    """The same key classify_usefulness.py writes: the comment's original text + its translation."""
    return hashlib.sha256(f"{original}\x1f{translation}".encode("utf-8")).hexdigest()[:24]


class CommentTags:
    """key -> kind (S/P/C/O) from classify_usefulness.py; S = specific, the rest generic."""

    def __init__(self, path: Path) -> None:
        raw = path.read_bytes()
        self.path, self.sha256 = path, hashlib.sha256(raw).hexdigest()
        self.kind: Dict[str, str] = {}
        versions: Counter[str] = Counter()
        for row in csv.DictReader(raw.decode("utf-8").splitlines()):
            if row.get("kind") in ("S", "P", "C", "O"):
                self.kind[row["key"]] = row["kind"]
                versions[f"{row.get('model', '')} / {row.get('prompt_version', '')}"] += 1
        self.versions = dict(versions)
        self.missing = 0

    def tier(self, original: str, translation: str) -> int:
        kind = self.kind.get(comment_key(original, translation))
        if kind is None:
            self.missing += 1
            return 1          # untagged: between specific and generic
        return 2 if kind == "S" else 0


class PriorityRules:
    """Topic / greeting patterns from a JSON file (versioned; its SHA-256 goes into the audit config)."""

    def __init__(self, path: Path) -> None:
        raw = path.read_bytes()
        data = json.loads(raw.decode("utf-8"))
        self.path, self.sha256, self.version = path, hashlib.sha256(raw).hexdigest(), str(data.get("version") or "")
        self.use_topic = bool(data.get("use_topic_priority", True))
        self.topic = re.compile("|".join(f"(?:{t})" for t in data["topic_patterns"]), re.IGNORECASE)
        greet = sorted(data["greeting_patterns"], key=len, reverse=True) + list(data.get("greeting_patterns_en") or [])
        self.greeting = re.compile("|".join(f"(?:{g})" for g in greet), re.IGNORECASE)
        self.greeting_max_letters = int(data.get("greeting_max_letters", 3))

    def tier(self, text: str, long_enough: bool) -> int:
        text = unicodedata.normalize("NFKC", text or "")
        rest = self.greeting.sub("", text)
        greeting_only = sum(1 for c in rest if unicodedata.category(c)[0] in "LN") <= self.greeting_max_letters
        if greeting_only:
            return 0
        if self.use_topic and self.topic.search(text):
            return 2
        return 1 if long_enough else 0


def _number(value: object) -> float:
    try:
        number = float(str(value or "").strip() or 0)
    except ValueError:
        return 0.0
    return number if number == number else 0.0   # NaN counts as 0


def selection_priority(
    row: Mapping[str, str],
    select_by_column: Optional[str],
    min_chars_first: int,
    min_chars_column: str,
    rules: Optional[PriorityRules] = None,
    text_column: Optional[str] = None,
    tags: Optional["CommentTags"] = None,
    translation_column: Optional[str] = None,
) -> Tuple[int, float]:
    """Higher sorts first inside a post's quota: (tier, likes). Without rules the tier is just "long enough" (1/0);
    with rules 2 = topic and not greeting-only, 1 = not greeting-only and long enough, 0 = the rest.
    (0, 0.0) for everyone = newest first only."""
    long_enough = min_chars_first > 0 and _number(row.get(min_chars_column)) >= min_chars_first
    if tags and text_column and translation_column:
        tier = tags.tier(str(row.get(text_column) or ""), str(row.get(translation_column) or ""))
    elif rules and text_column:
        tier = rules.tier(str(row.get(text_column) or ""), long_enough)
    else:
        tier = int(long_enough)
    score = _number(row.get(select_by_column)) if select_by_column else 0.0
    return (tier, score)


def read_input_metadata(
    paths: Sequence[Path],
    encoding: str,
    columns: Mapping[str, Optional[str]],
    exclude_replies: bool = False,
    reply_column: str = "is_reply",
    reply_values: Optional[Set[str]] = None,
    timestamp_fallback: Optional[Mapping[str, datetime]] = None,
    start_timestamp: Optional[datetime] = None,
    union_columns: bool = False,
    required_nonempty_columns: Optional[Sequence[str]] = None,
    select_by_column: Optional[str] = None,
    min_chars_first: int = 0,
    min_chars_column: str = "meaningful_character_count",
    rules: Optional[PriorityRules] = None,
    text_column: Optional[str] = None,
    tags: Optional[CommentTags] = None,
    translation_column: Optional[str] = None,
) -> Tuple[List[str], Dict[str, MutableMapping[str, object]], Set[str], int, int, int, int, int, int]:
    csv.field_size_limit(CSV_FIELD_LIMIT)
    profiles: Dict[str, MutableMapping[str, object]] = {}
    identifiers: Set[str] = set()
    fingerprint_occurrences: Counter[str] = Counter()
    row_count = 0
    source_row_count = 0
    excluded_reply_count = 0
    excluded_period_count = 0
    excluded_required_empty_count = 0
    fallback_timestamp_count = 0
    effective_reply_values = reply_values or REPLY_TRUE_VALUES
    effective_fallback = timestamp_fallback or {}

    required = [
        str(columns["profile_column"]),
        str(columns["timestamp_column"]),
        str(columns["post_id_column"]),
    ]
    for optional_required in (
        columns.get("comment_id_column"),
        columns.get("post_url_column"),
    ):
        if optional_required:
            required.append(str(optional_required))
    if exclude_replies:
        required.append(reply_column)
    for required_nonempty in required_nonempty_columns or []:
        required.append(required_nonempty)
    if select_by_column:
        required.append(select_by_column)
    if min_chars_first > 0:
        required.append(min_chars_column)
    if (rules or tags) and text_column:
        required.append(text_column)
    if tags and translation_column:
        required.append(translation_column)

    if union_columns and not columns.get("comment_id_column"):
        raise NormalizationError(
            "--union-columns requires a configured source comment-ID column"
        )

    # Read every header before processing data. This prevents a late schema error
    # from occurring after a large earlier input has already been scanned.
    headers_by_path: Dict[Path, List[str]] = {}
    expected_fields: List[str] = []
    first_fields: Optional[List[str]] = None
    for path in paths:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.reader(handle)
            fieldnames = next(reader, [])
        if not fieldnames:
            raise NormalizationError(f"Input CSV has no header: {path}")
        if len(fieldnames) != len(set(fieldnames)):
            duplicates = sorted(
                column for column, count in Counter(fieldnames).items() if count > 1
            )
            raise NormalizationError(
                f"Input CSV has duplicate header columns in {path}: "
                + ", ".join(duplicates)
            )
        missing = [column for column in required if column not in fieldnames]
        if missing:
            raise NormalizationError(
                f"Missing required configured columns in {path}: " + ", ".join(missing)
            )
        if first_fields is None:
            first_fields = list(fieldnames)
        elif not union_columns and fieldnames != first_fields:
            raise NormalizationError(
                f"Input columns/order differ in {path}; use --union-columns only "
                "when the differences are optional metadata columns"
            )
        headers_by_path[path] = list(fieldnames)
        for column in fieldnames:
            if column not in expected_fields:
                expected_fields.append(column)

    for path in paths:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.DictReader(handle)
            fieldnames = list(reader.fieldnames or [])
            if fieldnames != headers_by_path[path]:
                raise NormalizationError(
                    f"Input header changed while scanning: {path}"
                )

            for source_row_number, row in enumerate(reader, start=2):
                source_row_count += 1
                row_label = f"{path.name} row {source_row_number}"
                if None in row:
                    raise NormalizationError(
                        f"{row_label}: more fields than header columns"
                    )
                if any(row.get(column) is None for column in fieldnames):
                    raise NormalizationError(
                        f"{row_label}: fewer fields than header columns"
                    )
                if any(
                    not str(row.get(column) or "").strip()
                    for column in required_nonempty_columns or []
                ):
                    excluded_required_empty_count += 1
                    continue
                if exclude_replies and row_is_reply(
                    row, reply_column, effective_reply_values
                ):
                    excluded_reply_count += 1
                    continue
                profile = str(row.get(columns["profile_column"]) or "").strip()
                if not profile:
                    raise NormalizationError(f"{row_label}: blank profile identifier")
                post_id = str(row.get(columns["post_id_column"]) or "")
                timestamp, used_fallback = resolve_row_timestamp(
                    row, source_row_number, columns, effective_fallback
                )
                if start_timestamp is not None and timestamp < start_timestamp:
                    excluded_period_count += 1
                    continue
                row_count += 1
                fallback_timestamp_count += int(used_fallback)
                month = timestamp.strftime("%Y-%m")

                comment_id_column = columns.get("comment_id_column")
                if comment_id_column:
                    comment_id = str(row.get(comment_id_column) or "").strip()
                    if not comment_id:
                        raise NormalizationError(f"{row_label}: blank comment ID")
                else:
                    base_fingerprint = fingerprint_row(row, expected_fields)
                    fingerprint_occurrences[base_fingerprint] += 1
                    comment_id = synthetic_occurrence_id(
                        base_fingerprint, fingerprint_occurrences[base_fingerprint]
                    )
                if comment_id in identifiers:
                    raise NormalizationError(
                        f"{row_label}: duplicate comment ID: {comment_id}"
                    )
                identifiers.add(comment_id)

                profile_state = profiles.setdefault(profile, new_profile_state())
                profile_state["count"] = int(profile_state["count"]) + 1
                profile_state["posts"].add(post_id)  # type: ignore[union-attr]
                months = profile_state["months"]  # type: ignore[assignment]
                month_state = months.setdefault(month, new_month_state())
                month_state["count"] = int(month_state["count"]) + 1
                if month_state["latest"] is None or timestamp > month_state["latest"]:
                    month_state["latest"] = timestamp
                posts = month_state["posts"]  # type: ignore[assignment]
                post_state = posts.setdefault(post_id, new_post_state())
                post_state["count"] = int(post_state["count"]) + 1
                if post_state["latest"] is None or timestamp > post_state["latest"]:
                    post_state["latest"] = timestamp
                post_url_column = columns.get("post_url_column")
                post_url = str(row.get(post_url_column) or "") if post_url_column else ""
                existing_url = str(post_state["post_url"] or "")
                if post_url and (not existing_url or post_url < existing_url):
                    post_state["post_url"] = post_url
                post_state["comments"].append(  # type: ignore[union-attr]
                    (timestamp, comment_id, selection_priority(
                        row, select_by_column, min_chars_first, min_chars_column, rules, text_column,
                        tags, translation_column))
                )

    if row_count == 0:
        raise NormalizationError("Input CSV files contain no data rows")
    return (
        expected_fields, profiles, identifiers, row_count,
        source_row_count, excluded_reply_count, excluded_period_count,
        fallback_timestamp_count, excluded_required_empty_count,
    )


def allocate_profiles(
    profiles: Mapping[str, MutableMapping[str, object]],
    profile_cap: int,
) -> Tuple[
    Set[str],
    Dict[Tuple[str, str, str], Set[str]],
    List[Dict[str, object]],
    List[Dict[str, object]],
    List[Dict[str, object]],
]:
    selected_ids: Set[str] = set()
    expected_by_group: Dict[Tuple[str, str, str], Set[str]] = {}
    profile_audit: List[Dict[str, object]] = []
    month_audit: List[Dict[str, object]] = []
    post_audit: List[Dict[str, object]] = []

    for profile in sorted(profiles):
        pstate = profiles[profile]
        original = int(pstate["count"])
        target = min(original, profile_cap)
        downsampled = original > profile_cap
        months = pstate["months"]  # type: ignore[assignment]
        month_counts = {month: int(state["count"]) for month, state in months.items()}
        month_latest = {month: state["latest"] for month, state in months.items()}
        if downsampled:
            month_quotas, _ = hamilton_allocate(
                month_counts, target, month_latest, "month"
            )
        else:
            month_quotas = dict(month_counts)

        retained_months = 0
        retained_posts: Set[str] = set()
        for month in sorted(months):
            mstate = months[month]
            month_original = int(mstate["count"])
            month_target = int(month_quotas[month])
            if month_target:
                retained_months += 1
            posts = mstate["posts"]  # type: ignore[assignment]
            post_counts = {post: int(state["count"]) for post, state in posts.items()}
            post_latest = {post: state["latest"] for post, state in posts.items()}
            if month_target == month_original:
                post_quotas = dict(post_counts)
            else:
                post_quotas, _ = hamilton_allocate(
                    post_counts, month_target, post_latest, "post"
                )

            month_selected = 0
            for post_id in sorted(posts):
                post_state = posts[post_id]
                post_original = int(post_state["count"])
                post_target = int(post_quotas[post_id])
                comments = list(post_state["comments"])
                comments.sort(key=lambda item: item[1])
                comments.sort(key=lambda item: item[0], reverse=True)
                # stable: equal priorities keep newest first (all equal when the selection options are off)
                comments.sort(key=lambda item: item[2], reverse=True)
                chosen = comments[:post_target]
                chosen_ids = {item[1] for item in chosen}
                expected_by_group[(profile, month, post_id)] = chosen_ids
                selected_ids.update(chosen_ids)
                month_selected += len(chosen_ids)
                if chosen_ids:
                    retained_posts.add(post_id)
                oldest_retained = min((item[0] for item in chosen), default=None)
                post_audit.append({
                    "profile_identifier": profile,
                    "month_utc": month,
                    "post_id": post_id,
                    "post_url": str(post_state["post_url"] or ""),
                    "original_comments": post_original,
                    "retained_comments": len(chosen_ids),
                    "removed_comments": post_original - len(chosen_ids),
                    "retention_rate": ratio_text(len(chosen_ids), post_original),
                    "sampling_weight": (
                        ratio_text(post_original, len(chosen_ids)) if chosen_ids else ""
                    ),
                    "newest_available_comment_utc": canonical_utc(post_state["latest"]),
                    "oldest_retained_comment_utc": (
                        canonical_utc(oldest_retained) if oldest_retained else ""
                    ),
                })
            if month_selected != month_target:
                raise NormalizationError(
                    f"Post quotas do not reconcile for {profile} {month}"
                )
            month_audit.append({
                "profile_identifier": profile,
                "month_utc": month,
                "original_comments": month_original,
                "retained_comments": month_selected,
                "removed_comments": month_original - month_selected,
                "retention_rate": ratio_text(month_selected, month_original),
                "sampling_weight": (
                    ratio_text(month_original, month_selected) if month_selected else ""
                ),
            })

        retained = sum(
            int(row["retained_comments"])
            for row in month_audit
            if row["profile_identifier"] == profile
        )
        if retained != target:
            raise NormalizationError(f"Month quotas do not reconcile for {profile}")
        profile_audit.append({
            "profile_identifier": profile,
            "original_comments": original,
            "retained_comments": retained,
            "removed_comments": original - retained,
            "downsampled": "true" if downsampled else "false",
            "normalization_method": (
                "month_post_hamilton_recent" if downsampled else "unchanged"
            ),
            "retention_rate": ratio_text(retained, original),
            "sampling_weight": ratio_text(original, retained),
            "months_represented": retained_months,
            "posts_represented_before": len(pstate["posts"]),
            "posts_represented_after": len(retained_posts),
        })

    return selected_ids, expected_by_group, profile_audit, month_audit, post_audit


def collect_selected_rows(
    paths: Sequence[Path],
    encoding: str,
    fieldnames: Sequence[str],
    columns: Mapping[str, Optional[str]],
    selected_ids: Set[str],
    exclude_replies: bool = False,
    reply_column: str = "is_reply",
    reply_values: Optional[Set[str]] = None,
    timestamp_fallback: Optional[Mapping[str, datetime]] = None,
    start_timestamp: Optional[datetime] = None,
    required_nonempty_columns: Optional[Sequence[str]] = None,
) -> List[Tuple[Tuple[object, ...], Dict[str, str], str, str, str]]:
    selected: List[Tuple[Tuple[object, ...], Dict[str, str], str, str, str]] = []
    fingerprint_occurrences: Counter[str] = Counter()
    effective_reply_values = reply_values or REPLY_TRUE_VALUES
    effective_fallback = timestamp_fallback or {}
    for path in paths:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.DictReader(handle)
            for source_row_number, row in enumerate(reader, start=2):
                if any(
                    not str(row.get(column) or "").strip()
                    for column in required_nonempty_columns or []
                ):
                    continue
                if exclude_replies and row_is_reply(
                    row, reply_column, effective_reply_values
                ):
                    continue
                comment_id_column = columns.get("comment_id_column")
                if comment_id_column:
                    comment_id = str(row.get(comment_id_column) or "").strip()
                else:
                    base_fingerprint = fingerprint_row(row, fieldnames)
                    fingerprint_occurrences[base_fingerprint] += 1
                    comment_id = synthetic_occurrence_id(
                        base_fingerprint, fingerprint_occurrences[base_fingerprint]
                    )
                if comment_id not in selected_ids:
                    continue
                profile = str(row.get(columns["profile_column"]) or "").strip()
                post_id = str(row.get(columns["post_id_column"]) or "")
                timestamp, _ = resolve_row_timestamp(
                    row, source_row_number, columns, effective_fallback
                )
                if start_timestamp is not None and timestamp < start_timestamp:
                    continue
                month = timestamp.strftime("%Y-%m")
                rank_column = columns.get("rank_column")
                output_key: Tuple[object, ...]
                if rank_column and rank_column in row:
                    output_key = (
                        rank_key(row.get(rank_column) or ""),
                        profile, post_id, timestamp, comment_id,
                    )
                else:
                    output_key = (profile, post_id, timestamp, comment_id)
                selected.append((output_key, dict(row), profile, month, post_id))
    selected.sort(key=lambda item: item[0])
    return selected


def write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Iterable[Mapping[str, object]],
    encoding: str,
) -> None:
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=list(fieldnames), extrasaction="ignore", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())


def read_csv_rows(path: Path, encoding: str) -> Tuple[List[str], List[Dict[str, str]]]:
    with path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def validate_staged_output(
    output_path: Path,
    encoding: str,
    input_fields: Sequence[str],
    columns: Mapping[str, Optional[str]],
    input_profiles: Mapping[str, MutableMapping[str, object]],
    selected_ids: Set[str],
    expected_by_group: Mapping[Tuple[str, str, str], Set[str]],
    profile_cap: int,
    timestamp_fallback: Optional[Mapping[str, datetime]] = None,
) -> Tuple[int, int]:
    fields, rows = read_csv_rows(output_path, encoding)
    if fields != list(input_fields):
        raise NormalizationError("Output columns/order differ from input")

    uses_source_ids = bool(columns.get("comment_id_column"))
    seen: Set[str] = set()
    actual_fingerprints: Counter[str] = Counter()
    profile_counts: Counter[str] = Counter()
    if uses_source_ids:
        actual_by_group: MutableMapping[Tuple[str, str, str], object] = {
            key: set() for key in expected_by_group
        }
    else:
        actual_by_group = {key: Counter() for key in expected_by_group}
        expected_fingerprints = Counter(synthetic_base(value) for value in selected_ids)

    for row_number, row in enumerate(rows, start=2):
        comment_id_column = columns.get("comment_id_column")
        base_fingerprint = fingerprint_row(row, input_fields)
        if comment_id_column:
            identifier = str(row.get(comment_id_column) or "").strip()
            if identifier not in selected_ids:
                raise NormalizationError("Output contains a row not selected from input")
            if identifier in seen:
                raise NormalizationError(f"Duplicate output identifier: {identifier}")
            seen.add(identifier)
        else:
            actual_fingerprints[base_fingerprint] += 1

        profile = str(row.get(columns["profile_column"]) or "").strip()
        post_id = str(row.get(columns["post_id_column"]) or "")
        timestamp, _ = resolve_row_timestamp(
            row, row_number, columns, timestamp_fallback or {}
        )
        key = (profile, timestamp.strftime("%Y-%m"), post_id)
        if uses_source_ids:
            actual_by_group.setdefault(key, set()).add(identifier)
        else:
            actual_by_group.setdefault(key, Counter())[base_fingerprint] += 1
        profile_counts[profile] += 1

    if uses_source_ids:
        if seen != selected_ids:
            raise NormalizationError("Staged output is missing selected input rows")
        duplicate_output_ids = len(rows) - len(seen)
    else:
        if actual_fingerprints != expected_fingerprints:
            raise NormalizationError(
                "Staged output row-value multiplicities differ from selected input rows"
            )
        duplicate_output_ids = 0  # Internal occurrence identifiers are unique.

    for profile, state in input_profiles.items():
        original = int(state["count"])
        expected = min(original, profile_cap)
        actual = profile_counts[profile]
        if actual != expected:
            raise NormalizationError(
                f"Profile count mismatch for {profile}: {actual} != {expected}"
            )
        if actual > profile_cap:
            raise NormalizationError(f"Profile exceeds cap: {profile}")

    if uses_source_ids:
        if actual_by_group != dict(expected_by_group):
            raise NormalizationError(
                "Selected rows do not match recorded post quotas/newest-comment rules"
            )
    else:
        expected_base_by_group = {
            key: Counter(synthetic_base(value) for value in values)
            for key, values in expected_by_group.items()
        }
        if actual_by_group != expected_base_by_group:
            raise NormalizationError(
                "Selected rows do not match recorded post quotas/newest-comment rules"
            )
    return len(rows), duplicate_output_ids


def validate_audits(
    profile_path: Path,
    month_path: Path,
    post_path: Path,
    input_rows: int,
    output_rows: int,
) -> None:
    _, profiles = read_csv_rows(profile_path, "utf-8")
    _, months = read_csv_rows(month_path, "utf-8")
    _, posts = read_csv_rows(post_path, "utf-8")
    if sum(int(row["original_comments"]) for row in profiles) != input_rows:
        raise NormalizationError("Profile audit input total does not reconcile")
    if sum(int(row["retained_comments"]) for row in profiles) != output_rows:
        raise NormalizationError("Profile audit output total does not reconcile")
    profile_month_original: Counter[str] = Counter()
    profile_month_retained: Counter[str] = Counter()
    for row in months:
        profile_month_original[row["profile_identifier"]] += int(row["original_comments"])
        profile_month_retained[row["profile_identifier"]] += int(row["retained_comments"])
    for row in profiles:
        profile = row["profile_identifier"]
        if profile_month_original[profile] != int(row["original_comments"]):
            raise NormalizationError("Monthly audit original totals do not reconcile")
        if profile_month_retained[profile] != int(row["retained_comments"]):
            raise NormalizationError("Monthly audit retained totals do not reconcile")
    month_post_original: Counter[Tuple[str, str]] = Counter()
    month_post_retained: Counter[Tuple[str, str]] = Counter()
    for row in posts:
        key = (row["profile_identifier"], row["month_utc"])
        month_post_original[key] += int(row["original_comments"])
        month_post_retained[key] += int(row["retained_comments"])
    for row in months:
        key = (row["profile_identifier"], row["month_utc"])
        if month_post_original[key] != int(row["original_comments"]):
            raise NormalizationError("Post audit original totals do not reconcile")
        if month_post_retained[key] != int(row["retained_comments"]):
            raise NormalizationError("Post audit retained totals do not reconcile")


def transactional_install(pairs: Sequence[Tuple[Path, Path]]) -> None:
    token = uuid.uuid4().hex
    backups: Dict[Path, Path] = {}
    installed: Set[Path] = set()
    try:
        for staged, final in pairs:
            if final.exists():
                backup = final.with_name(f".{final.name}.backup-{token}")
                os.replace(final, backup)
                backups[final] = backup
            os.replace(staged, final)
            installed.add(final)
    except Exception:
        for final in installed:
            try:
                if final.exists():
                    final.unlink()
            except OSError:
                pass
        for final, backup in backups.items():
            if backup.exists():
                os.replace(backup, final)
        raise
    else:
        for backup in backups.values():
            if backup.exists():
                backup.unlink()


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.profile_cap <= 0:
        raise NormalizationError("--profile-cap must be positive")
    start_timestamp = parse_start_date(args.start_date)

    sources = [Path(value).expanduser().resolve() for value in args.input]
    output = Path(args.output).expanduser().resolve()
    audit_dir = Path(args.audit_dir).expanduser().resolve()
    for source in sources:
        if not source.is_file():
            raise NormalizationError(f"Input file does not exist: {source}")
        if source == output:
            raise NormalizationError("Every input and output must resolve to different paths")
    if len(set(sources)) != len(sources):
        raise NormalizationError("The same input path was supplied more than once")

    columns = resolve_columns(args)
    comment_tags = CommentTags(Path(args.tags)) if args.tags else None
    priority_rules = PriorityRules(Path(args.priority_rules)) if args.priority_rules and not comment_tags else None
    text_column = (args.text_column or TEXT_COLUMNS.get(args.platform)) if (priority_rules or comment_tags) else None
    translation_column = TRANSLATION_COLUMNS.get(args.platform) if comment_tags else None
    if (priority_rules or comment_tags) and not text_column:
        raise NormalizationError("--priority-rules / --tags need --text-column for this platform")
    required_nonempty_columns: List[str] = []
    for column in args.require_nonempty_column or []:
        normalized = str(column).strip()
        if normalized and normalized not in required_nonempty_columns:
            required_nonempty_columns.append(normalized)
    if args.require_nonempty_column and not required_nonempty_columns:
        raise NormalizationError(
            "--require-nonempty-column needs a non-blank column name"
        )
    reply_values = {
        str(value).strip().casefold()
        for value in (args.reply_value or sorted(REPLY_TRUE_VALUES))
        if str(value).strip()
    }
    if args.exclude_replies and not reply_values:
        raise NormalizationError("At least one --reply-value is required")
    fallback_path: Optional[Path] = None
    timestamp_fallback: Dict[str, datetime] = {}
    fallback_hash: Optional[str] = None
    fallback_key_column = args.fallback_key_column or str(columns["post_id_column"])
    if args.timestamp_fallback_csv:
        fallback_path = Path(args.timestamp_fallback_csv).expanduser().resolve()
        if not fallback_path.is_file():
            raise NormalizationError(f"Fallback CSV does not exist: {fallback_path}")
        timestamp_fallback = load_timestamp_fallback(
            fallback_path, fallback_key_column, args.fallback_timestamp_column
        )
        fallback_hash = sha256_file(fallback_path)
    encodings = {detect_encoding(source) for source in sources}
    if len(encodings) != 1:
        raise NormalizationError("All input files must use the same UTF-8/BOM encoding")
    encoding = next(iter(encodings))
    input_hashes = {str(source): sha256_file(source) for source in sources}
    combined_hash = hashlib.sha256(
        json.dumps(input_hashes, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    (
        fields, profiles, input_ids, input_rows,
        source_input_rows, excluded_reply_rows, excluded_period_rows,
        fallback_timestamp_rows, excluded_required_empty_rows,
    ) = read_input_metadata(
        sources, encoding, columns, args.exclude_replies, args.reply_column,
        reply_values, timestamp_fallback, start_timestamp, args.union_columns,
        required_nonempty_columns, args.select_by_column, args.min_chars_first,
        args.min_chars_column, priority_rules, text_column, comment_tags, translation_column,
    )

    # No output or audit path is created until all input validation succeeds.
    output.parent.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)
    if output.parent.stat().st_dev != audit_dir.stat().st_dev:
        raise NormalizationError(
            "Output and audit directory must be on the same filesystem for atomic installation"
        )
    profiles_above = sum(int(state["count"]) > args.profile_cap for state in profiles.values())
    expected_rows = sum(min(int(state["count"]), args.profile_cap) for state in profiles.values())

    print("Inputs:")
    for source in sources:
        print(f"  {source}")
    print(f"Rows in source                : {source_input_rows:,}")
    print(f"Required-value blanks excluded: {excluded_required_empty_rows:,}")
    print(f"Replies excluded              : {excluded_reply_rows:,}")
    print(f"Rows before start date        : {excluded_period_rows:,}")
    print(f"Fallback timestamps used      : {fallback_timestamp_rows:,}")
    print(f"Rows eligible for sampling    : {input_rows:,}")
    print(f"Columns                       : {len(fields):,}")
    print(f"Profiles                      : {len(profiles):,}")
    print(f"Duplicate identifiers         : {input_rows - len(input_ids):,}")
    print(f"Blank profile identifiers     : 0")
    print(f"Blank comment identifiers     : 0")
    print(f"Invalid timestamps            : 0")
    print(f"Profiles above cap            : {profiles_above:,}")
    print(f"Expected normalized rows      : {expected_rows:,}")

    (
        selected_ids, expected_by_group, profile_audit,
        month_audit, post_audit,
    ) = allocate_profiles(profiles, args.profile_cap)
    selected_rows = collect_selected_rows(
        sources, encoding, fields, columns, selected_ids,
        args.exclude_replies, args.reply_column, reply_values, timestamp_fallback,
        start_timestamp, required_nonempty_columns,
    )

    staging_dir = Path(tempfile.mkdtemp(prefix=".normalization-stage-", dir=output.parent))
    try:
        staged_output = staging_dir / output.name
        staged_profile = staging_dir / AUDIT_PROFILE
        staged_month = staging_dir / AUDIT_MONTH
        staged_post = staging_dir / AUDIT_POST
        staged_config = staging_dir / AUDIT_CONFIG

        write_csv(
            staged_output, fields,
            (item[1] for item in selected_rows), encoding,
        )
        write_csv(
            staged_profile,
            [
                "profile_identifier", "original_comments", "retained_comments",
                "removed_comments", "downsampled", "normalization_method",
                "retention_rate", "sampling_weight", "months_represented",
                "posts_represented_before", "posts_represented_after",
            ],
            profile_audit, "utf-8",
        )
        write_csv(
            staged_month,
            [
                "profile_identifier", "month_utc", "original_comments",
                "retained_comments", "removed_comments", "retention_rate",
                "sampling_weight",
            ],
            month_audit, "utf-8",
        )
        write_csv(
            staged_post,
            [
                "profile_identifier", "month_utc", "post_id", "post_url",
                "original_comments", "retained_comments", "removed_comments",
                "retention_rate", "sampling_weight",
                "newest_available_comment_utc", "oldest_retained_comment_utc",
            ],
            post_audit, "utf-8",
        )

        output_rows, duplicate_output_ids = validate_staged_output(
            staged_output, encoding, fields, columns, profiles, selected_ids,
            expected_by_group, args.profile_cap, timestamp_fallback,
        )
        validate_audits(
            staged_profile, staged_month, staged_post, input_rows, output_rows
        )
        output_hash = sha256_file(staged_output)

        config = {
            "algorithm_version": ALGORITHM_VERSION,
            "execution_timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "platform_preset": args.platform,
            "resolved_input_paths": [str(source) for source in sources],
            "resolved_output_path": str(output),
            "audit_directory": str(audit_dir),
            "configured_columns": columns,
            "input_schema_mode": (
                "first-seen union of optional columns"
                if args.union_columns else "identical columns and order"
            ),
            "output_columns": fields,
            "identifier_mode": (
                "source comment ID" if columns.get("comment_id_column")
                else "SHA-256 row fingerprint plus deterministic occurrence number (internal only; output columns unchanged)"
            ),
            "profile_cap": args.profile_cap,
            "selection_order": {
                "tags": (
                    {"path": str(comment_tags.path), "sha256": comment_tags.sha256, "tagged": len(comment_tags.kind),
                     "eligible_rows_without_tag": comment_tags.missing, "model_and_prompt": comment_tags.versions}
                    if comment_tags else None
                ),
                "priority_rules": (
                    {"path": str(priority_rules.path), "version": priority_rules.version, "sha256": priority_rules.sha256,
                     "text_column": text_column, "topic_priority": priority_rules.use_topic} if priority_rules else None
                ),
                "min_chars_first": args.min_chars_first,
                "min_chars_column": args.min_chars_column if args.min_chars_first > 0 else None,
                "select_by_column": args.select_by_column,
                "rule": (
                    "within each post's quota: "
                    + ("specific comments (tag S) first, untagged next, generic support / criticism / other last; within each, "
                       if comment_tags else
                       "topic comments (not greeting-only) first, then other non-greeting comments of at least min_chars_first "
                       "characters, then the rest; within each, " if priority_rules and priority_rules.use_topic else
                       "non-greeting comments of at least min_chars_first characters first, greeting-only and shorter ones last; "
                       "within each, " if priority_rules else
                       "comments with at least min_chars_first characters first, then " if args.min_chars_first > 0 else "")
                    + (f"higher {args.select_by_column} first, then " if args.select_by_column else "")
                    + "newest first, then comment ID"
                ),
            },
            "row_filters": {
                "exclude_replies": args.exclude_replies,
                "required_nonempty_columns": required_nonempty_columns,
                "reply_column": args.reply_column if args.exclude_replies else None,
                "reply_true_values": sorted(reply_values) if args.exclude_replies else [],
                "start_date_utc_inclusive": args.start_date,
                "filter_order": (
                    "required-nonempty exclusion, then reply exclusion, then "
                    "start-date exclusion, then profile capping and month/post allocation"
                ),
            },
            "timestamp_fallback": {
                "path": str(fallback_path) if fallback_path else None,
                "key_column": fallback_key_column if fallback_path else None,
                "timestamp_column": args.fallback_timestamp_column if fallback_path else None,
                "mapping_rows": len(timestamp_fallback),
                "eligible_rows_using_fallback": fallback_timestamp_rows,
                "sha256": fallback_hash,
                "semantics": (
                    "allocation and ordering only; source/output timestamp values unchanged"
                    if fallback_path else None
                ),
            },
            "allocation_rules": {
                "profile": "retain all when N <= cap; otherwise retain exactly cap",
                "month": "integer Hamilton largest remainder proportional to UTC calendar-month counts",
                "month_ties": [
                    "larger remainder", "more recent latest-comment timestamp",
                    "month string descending",
                ],
                "post": "integer Hamilton largest remainder proportional within each month",
                "post_ties": [
                    "larger remainder", "more recent latest-comment timestamp",
                    "post ID ascending as string",
                ],
                "comment_selection": [
                    "comment timestamp descending", "comment ID/internal key ascending",
                ],
                "output_order": [
                    "numeric priority_profile_rank/rank column when available",
                    "profile identifier", "post ID", "comment timestamp", "comment ID/internal key",
                ],
            },
            "input_row_count": source_input_rows,
            "eligible_input_row_count": input_rows,
            "excluded_required_empty_rows": excluded_required_empty_rows,
            "excluded_reply_rows": excluded_reply_rows,
            "excluded_before_start_date_rows": excluded_period_rows,
            "fallback_timestamp_rows": fallback_timestamp_rows,
            "output_row_count": output_rows,
            "comments_removed": source_input_rows - output_rows,
            "comments_removed_by_cap": input_rows - output_rows,
            "profiles_total": len(profiles),
            "profiles_downsampled": profiles_above,
            "profiles_unchanged": len(profiles) - profiles_above,
            "monthly_strata_count": len(month_audit),
            "month_post_strata_count": len(post_audit),
            "duplicate_output_ids": duplicate_output_ids,
            "input_sha256_by_path": input_hashes,
            "combined_input_sha256": combined_hash,
            "output_sha256": output_hash,
            "input_encoding_preserved": encoding,
        }
        with staged_config.open("w", encoding="utf-8", newline="") as handle:
            json.dump(config, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        destinations = [
            (staged_output, output),
            (staged_profile, audit_dir / AUDIT_PROFILE),
            (staged_month, audit_dir / AUDIT_MONTH),
            (staged_post, audit_dir / AUDIT_POST),
            (staged_config, audit_dir / AUDIT_CONFIG),
        ]
        transactional_install(destinations)
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    print(f"Output                        : {output}")
    print(f"Audit directory               : {audit_dir}")
    print(f"Retained rows                 : {len(selected_ids):,}")
    print(f"Required-value blanks excluded: {excluded_required_empty_rows:,}")
    print(f"Replies excluded              : {excluded_reply_rows:,}")
    print(f"Rows before start date        : {excluded_period_rows:,}")
    print(f"Fallback timestamps used      : {fallback_timestamp_rows:,}")
    print(f"Removed by profile cap        : {input_rows - len(selected_ids):,}")
    print(f"Total rows removed            : {source_input_rows - len(selected_ids):,}")
    print(f"Profiles downsampled          : {profiles_above:,}")
    print(f"Output SHA-256                : {output_hash}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except NormalizationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
