#!/bin/bash
# EU step 3 (17 Nov 2026): caps each MEP's comments per platform and writes the six normalised files the preprocessing
# notebook's build stage reads.
#   bash scripts/normalize_v2.sh                      (all six platforms; from EU_TPD_dashboard, refuses to run elsewhere)
#   bash scripts/normalize_v2.sh facebook x linkedin  (only these)
# Input: step 1's cleaned files (1_social_media/cleaned_comments/; replies are dropped here, by step 1's is_top_level flag).
# Cap = comments kept per MEP per platform (0 = no cap). Decided 18 Nov: 50,000 on every platform (X, TikTok and YouTube were
# 20,000 for an hour); LinkedIn none (its largest MEP has 21,620).
# MEPs above a cap keep the same share of every month and post (Hamilton allocation); inside each post's quota:
#   USE_TAGS=1: specific comments first (tag S from 5_member_analysis/audit/classify_usefulness.py), generic ones last;
#   USE_TAGS=0: comments of at least 10 letters first;
# then the most liked, then the newest. Settings (+ the tag file's SHA-256) are recorded in each platform's
# normalization_audit/normalization_config.json.
set -euo pipefail
cd "$(dirname "$0")/.."
case "$(basename "$PWD")" in EU_TPD_dashboard) ;; *) echo "not the EU_TPD_dashboard folder: $PWD"; exit 1;; esac

CAP_FACEBOOK=50000
CAP_INSTAGRAM=50000
CAP_X=50000
CAP_LINKEDIN=0
CAP_TIKTOK=50000
CAP_YOUTUBE=50000
USE_TAGS=${USE_TAGS:-0}
ONLY=" $* "   # platforms named on the command line; none = all

D=1_social_media
T=5_member_analysis/audit/usefulness_tags
if [ "$USE_TAGS" = 1 ]; then
  for p in facebook instagram x linkedin tiktok youtube; do
    [ "$ONLY" = "  " ] || [[ "$ONLY" == *" $p "* ]] || continue
    [ -s "$T/$p.csv" ] || { echo "missing tags: $T/$p.csv (run classify_usefulness.py full first, or USE_TAGS=0)"; exit 1; }
  done
fi
run() {
  p=$1; a=$2; cap=$3; likes=$4
  [ "$ONLY" = "  " ] || [[ "$ONLY" == *" $p "* ]] || return 0
  tags=(); [ "$USE_TAGS" = 1 ] && tags=(--tags "$T/$p.csv")
  [ "$cap" = 0 ] && cap=1000000000   # no cap
  python3 scripts/normalize_comments.py --platform "$p" "${tags[@]+"${tags[@]}"}" \
    --exclude-replies --reply-column is_top_level --reply-value False \
    --profile-cap "$cap" --select-by-column "$likes" --min-chars-first 10 \
    --input "$D/cleaned_comments/${p}_comments_cleaned.csv" \
    --output "$D/normalized_comments/${p}_comments_normalized.csv" \
    --audit-dir "$D/${a}_translated_comments/normalization_audit" > /dev/null
  python3 - "$D/${a}_translated_comments/normalization_audit/normalization_config.json" "$p" <<'PY'
import json, sys
c = json.load(open(sys.argv[1])); t = c["selection_order"]["tags"]
cap = "no cap" if c["profile_cap"] >= 10**9 else f"cap {c['profile_cap']:,} per MEP"
print(f"{sys.argv[2]:10} kept {c['output_row_count']:>10,} of {c['eligible_input_row_count']:>10,} ({cap})"
      + (f" | rows without a tag: {t['eligible_rows_without_tag']:,}" if t else ""))
PY
}
run facebook FB "$CAP_FACEBOOK" reaction_count
run instagram IG "$CAP_INSTAGRAM" likes
run x X "$CAP_X" reactions_total
run linkedin LI "$CAP_LINKEDIN" likes
run tiktok TT "$CAP_TIKTOK" like_count
run youtube YT "$CAP_YOUTUBE" like_count
echo "done: now run the preprocessing notebook with STAGE = \"build\""
