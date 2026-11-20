#!/usr/bin/env python3
"""Comments per MEP by platform before the cap (EU): the same chart as the Japan project's, for five platforms.

  python3 -I scripts/generate_comment_distribution_graphs.py            (from EU_TPD_dashboard; after step 1)

Counts step 1's usable top-level comments per MEP (1_social_media/cleaned_comments: in the period, translated, not the MEP's
own, a repeated wording once), i.e. what step 3 caps. Marks where a 50,000 cap would trim. Writes
1_social_media/comment_distribution_all_platforms.png and prints MEPs and comments per bin.
"""

from __future__ import annotations

import csv
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Callable, Mapping, Tuple

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent          # EU_TPD_dashboard
DATA = ROOT / "1_social_media"
csv.field_size_limit(1_000_000_000)

BIN_SPECS = [
    (1, 49, "1–49"), (50, 99, "50–99"), (100, 199, "100–199"), (200, 499, "200–499"), (500, 999, "500–999"),
    (1000, 1999, "1k–2k"), (2000, 4999, "2k–5k"), (5000, 9999, "5k–10k"), (10000, 19999, "10k–20k"),
    (20000, 50000, "20k–50k"), (50001, 99999, "50k–100k"), (100000, None, "100k+"),
]
THRESHOLD = 50000       # the cap drawn on the panels (orange bars: MEPs it trims)
# Cap options (n = one MEP's comments on that platform).
OPTIONS: dict[str, Tuple[str, Callable[[str, int], float]]] = {
    "A": ("No cap", lambda platform, n: n),
    "B": ("50,000 on Facebook only (decided)", lambda platform, n: min(n, THRESHOLD) if platform == "Facebook" else n),
    "C": ("50,000 on every platform", lambda platform, n: min(n, THRESHOLD)),
}

BG, CARD, INK, MUTED, GRID = "#f2f5fa", "#fbfcfe", "#172238", "#586983", "#d9e1ee"
BLUE, ORANGE, TEAL, PALE_BLUE = "#3972d3", "#f07d37", "#006d69", "#e7f0fd"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for candidate in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(candidate, size=size, index=1 if bold and candidate.endswith(".ttc") else 0)
        except OSError:
            continue
    return ImageFont.load_default()


def datasets() -> dict[str, Counter]:
    """Usable top-level comments per MEP, from step 1's cleaned files."""
    files = {"Facebook": "facebook", "Instagram": "instagram", "TikTok": "tiktok", "YouTube": "youtube", "X": "x",
             "LinkedIn": "linkedin"}
    data = {}
    for platform, name in files.items():
        counts = Counter()
        with open(DATA / "cleaned_comments" / f"{name}_comments_cleaned.csv", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["is_top_level"] == "True" and row["analysis_eligible"] == "True":
                    counts[row["member_id"]] += 1
        data[platform] = counts
    return data


NOTES = {
    "Facebook": "Comments under the MEP's posts",
    "Instagram": "An MEP's accounts counted together",
    "TikTok": "Replies excluded",
    "YouTube": "Parts 1–3, all translated; replies excluded",
    "X": "Direct replies to the MEP's posts",
    "LinkedIn": "Comments under the MEP's posts (no replies in the data)",
}


def kept(counts: Mapping[str, int], option: str, platform: str) -> int:
    rule = OPTIONS[option][1]
    return int(sum(min(n, rule(platform, n)) for n in counts.values()))


def binned(counts: Mapping[str, int]) -> list[int]:
    return [sum(lower <= n and (upper is None or n <= upper) for n in counts.values()) for lower, upper, _ in BIN_SPECS]


def draw_panel(draw: ImageDraw.ImageDraw, box, platform: str, counts: Mapping[str, int]) -> None:
    x0, y0, x1, y1 = box
    draw.rounded_rectangle(box, radius=18, fill=CARD, outline=GRID, width=1)
    total = sum(counts.values())
    draw.text((x0 + 28, y0 + 20), platform, font=font(28, True), fill=INK)
    right = f"{len(counts):,} MEPs · {total:,} comments"
    draw.text((x1 - 28 - draw.textbbox((0, 0), right, font=font(18))[2], y0 + 25), right, font=font(18), fill=MUTED)
    keep_c = kept(counts, "C", platform)
    trimmed = sum(n > THRESHOLD for n in counts.values())
    line = (f"A {THRESHOLD:,} cap{' (decided)' if platform == 'Facebook' else ''}: keeps {keep_c:,} ({keep_c / total:.0%}); "
            f"trims {trimmed} MEP{'s' if trimmed != 1 else ''}")
    draw.text((x0 + 28, y0 + 62), line, font=font(18, True), fill=TEAL)
    biggest = max(counts.values(), default=0)
    draw.text((x0 + 28, y0 + 92), f"{NOTES[platform]} · largest {biggest:,}", font=font(16), fill=MUTED)

    chart_left, chart_right, chart_top, chart_bottom = x0 + 55, x1 - 28, y0 + 135, y1 - 82
    values = binned(counts)
    tick_max = ((max(values + [1]) + 4) // 5) * 5
    for fraction in (0, 0.5, 1):
        y = int(chart_bottom - fraction * (chart_bottom - chart_top))
        draw.line((chart_left, y, chart_right, y), fill=GRID, width=1)
        label = f"{int(round(tick_max * fraction))}"
        draw.text((chart_left - 12 - draw.textbbox((0, 0), label, font=font(14))[2], y - 8), label, font=font(14), fill=MUTED)
    gap = 6
    width = (chart_right - chart_left - gap * (len(values) - 1)) / len(values)
    for index, value in enumerate(values):
        lower, _, label = BIN_SPECS[index]
        bx0 = int(chart_left + index * (width + gap)); bx1 = int(bx0 + width)
        height = 0 if not value else max(2, int(value / tick_max * (chart_bottom - chart_top)))
        draw.rounded_rectangle((bx0, chart_bottom - height, bx1, chart_bottom), radius=6,
                               fill=ORANGE if lower > THRESHOLD else BLUE)
        text = str(value)
        draw.text(((bx0 + bx1 - draw.textbbox((0, 0), text, font=font(14, True))[2]) / 2, chart_bottom - height - 21),
                  text, font=font(14, True), fill=INK)
        draw.text(((bx0 + bx1 - draw.textbbox((0, 0), label, font=font(12))[2]) / 2, chart_bottom + 17 + (18 if index % 2 else 0)),
                  label, font=font(12), fill=MUTED)
    index = next(i for i, (lower, _, _) in enumerate(BIN_SPECS) if lower > THRESHOLD)
    cap_x = int(chart_left + index * (width + gap)) - gap // 2
    draw.line((cap_x, chart_top - 4, cap_x, chart_bottom), fill="#8190aa", width=2)
    draw.text((cap_x + 6, chart_top + 4), f"{THRESHOLD:,}", font=font(13), fill=MUTED)
    axis = "Usable comments for one MEP (before the cap)"
    draw.text(((chart_left + chart_right - draw.textbbox((0, 0), axis, font=font(15, True))[2]) / 2, y1 - 28),
              axis, font=font(15, True), fill=MUTED)


def main() -> int:
    data = datasets()
    image = Image.new("RGB", (1800, 2010), BG)
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((42, 32, 1758, 1978), radius=24, fill="#ffffff", outline=GRID)
    draw.text((88, 58), "Usable comments per MEP by platform, before the cap", font=font(42, True), fill=INK)
    draw.text((88, 116), "EU MEPs · after step 1: top-level, translated, not the MEP's own, a repeated wording once · "
              "26 Oct 2025 to 26 Oct 2026",
              font=font(20), fill=MUTED)
    boxes = {"X": (88, 190, 880, 610), "YouTube": (920, 190, 1712, 610), "Instagram": (88, 660, 880, 1080),
             "Facebook": (920, 660, 1712, 1080), "TikTok": (88, 1130, 880, 1550), "LinkedIn": (920, 1130, 1712, 1550)}
    for platform, box in boxes.items():
        draw_panel(draw, box, platform, data[platform])

    # the options, side by side, under the six panels
    x0, y0, x1, y1 = 88, 1600, 1712, 1880
    draw.rounded_rectangle((x0, y0, x1, y1), radius=18, fill=PALE_BLUE)
    draw.text((x0 + 28, y0 + 20), "Cap options (per MEP and platform)", font=font(26, True), fill="#27446c")
    total_all = sum(sum(c.values()) for c in data.values())
    for n, (key, (label, _)) in enumerate(OPTIONS.items()):
        keep_all = sum(kept(c, key, platform) for platform, c in data.items())
        x = x0 + 28 + n * 530
        draw.text((x, y0 + 80), f"{key}. {label}", font=font(19, True), fill=INK)
        draw.text((x, y0 + 112), f"keeps {keep_all:,} of {total_all:,} ({keep_all / total_all:.0%})",
                  font=font(17), fill=MUTED)
    draw.text((x0 + 28, y0 + 180), f"Orange bars: MEPs a {THRESHOLD:,} cap trims", font=font(16), fill="#27446c")
    draw.text((x0 + 28, y0 + 208), "Japan kept 232,000 (fixed caps)", font=font(16), fill=MUTED)
    note = f"Source: EU_TPD_dashboard/1_social_media/cleaned_comments (step 1), drawn {date.today():%d %b %Y}"
    draw.text((1712 - draw.textbbox((0, 0), note, font=font(13))[2], 1930), note, font=font(13), fill="#75849b")

    out = DATA / "comment_distribution_all_platforms.png"
    image.save(out, format="PNG", optimize=True)
    for platform, counts in data.items():
        print(f"{platform:<10} MEPs={len(counts):,} comments={sum(counts.values()):,} max={max(counts.values()):,} "
              + " ".join(f"{k}={kept(counts, k, platform):,}" for k in OPTIONS))
        for lower, upper, label in BIN_SPECS:
            inside = [n for n in counts.values() if lower <= n and (upper is None or n <= upper)]
            print(f"    {label:>9}: {len(inside):>4} MEPs, {sum(inside):>10,} comments")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
