"""Write the dashboard's post files (same format as the Japan pipeline) from the combined platform exports.

Run:  python3 make_post_files.py        (from anywhere; re-run whenever the exports are updated)

Reads   Committiees_enriched/aggregate_analysis_2026-10-14/{facebook,instagram,linkedin}_posts_combined.csv
        YouTube/youtube_video_inventory.csv  (copy of October 2026/EU_MEPs_YT/youtube_video_inventory.csv)
Run make_comment_post_files.py first: it writes the X and TikTok post files and the newer Instagram like counts used below.
The MEPs' own post deliveries (own_post_platforms.py, own_posts.py) are laid over the files written here (Facebook now).

Writes  all_fb_profiles_posts.csv, all_ig_profiles_posts.csv, all_linkedin_profiles_posts.csv, all_profiles_yt_videos.csv   (next to this script)

Columns 2_dashboard/build_map.py reads: source_url (the account URL, matched to the member sheet), post_created_at_utc (ISO date),
reactions_total and, when present, 'Fit in period' (must be Y). The other columns are kept for reference.
A new platform = one more entry in PLATFORMS below, plus its path in 2_dashboard/config.json ("posts").
"""
import csv, os, sys
csv.field_size_limit(sys.maxsize)
HERE = os.path.dirname(os.path.abspath(__file__))
AGG = os.path.join(HERE, 'Committiees_enriched', 'aggregate_analysis_2026-10-14')
COLS = ['account_key', 'mep_id', 'full_name', 'country', 'political_group', 'source_url', 'post_id', 'post_created_at_utc', 'post_url',
        'post_type', 'reactions_total', 'comments_total', 'shares_total', 'Fit in period', 'source_file']
g = lambda *ks: (lambda r: next((r[k] for k in ks if r.get(k) not in (None, '')), ''))
PLATFORMS = {   # output file: (export file, {output column: how to get it from an export row})
    'all_fb_profiles_posts.csv': ('facebook_posts_combined.csv', {}),    # already in the Japan format: columns copied as they are
    'all_ig_profiles_posts.csv': ('instagram_posts_combined.csv', {
        'source_url': g('profile_url'), 'post_created_at_utc': g('published_at'), 'reactions_total': g('reactions_count'),
        'comments_total': g('comments_count'), 'post_id': lambda r: r.get('post_url', '').rstrip('/').rsplit('/', 1)[-1], 'Fit in period': lambda r: 'Y'}),
    'all_linkedin_profiles_posts.csv': ('linkedin_posts_combined.csv', {
        'source_url': g('profile_url'), 'post_created_at_utc': g('published_at'), 'reactions_total': g('reactions_count'),
        'comments_total': g('comments_count'), 'shares_total': g('reposts_count'), 'post_id': g('post_urn'), 'Fit in period': lambda r: 'Y'}),
    # YouTube: the video inventory of the YouTube comment scraper (October 2026/EU_MEPs_YT), copied into YouTube/; already in this format
    'all_profiles_yt_videos.csv': ('../../YouTube/youtube_video_inventory.csv', {}),
}
for out, (src, how) in PLATFORMS.items():
    n = 0
    with open(os.path.join(AGG, src), encoding='utf-8-sig', newline='') as f, open(os.path.join(HERE, out), 'w', encoding='utf-8', newline='') as o:
        rd = csv.DictReader(f)
        cols = rd.fieldnames if not how else COLS
        w = csv.DictWriter(o, cols, extrasaction='ignore'); w.writeheader()
        for r in rd:
            w.writerow({c: (how[c](r) if c in how else r.get(c, '')) for c in cols} if how else r); n += 1
    print(f'{out}: {n:,} posts from {src}')

# Instagram: like counts re-collected with the comments (ig_post_likes_latest.csv, from make_comment_post_files.py) are newer for many posts.
# Likes only grow, so each post keeps the higher of the two counts.
LK = os.path.join(HERE, 'ig_post_likes_latest.csv')
if os.path.exists(LK):
    latest = {r['post_id']: int(r['likes']) for r in csv.DictReader(open(LK, encoding='utf-8'))}
    out = os.path.join(HERE, 'all_ig_profiles_posts.csv')
    with open(out, encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f); cols = rd.fieldnames; rows = list(rd)
    n = 0
    for r in rows:
        new = latest.get(r['post_id'])
        old = float(r['reactions_total'] or 0)
        if new is not None and new > old: r['reactions_total'] = str(new); n += 1
    with open(out, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    print(f'all_ig_profiles_posts.csv: {n:,} posts updated with a newer (higher) like count')

# The MEPs' own post deliveries (own_post_platforms.py: Facebook): every post they made, laid over the export's posts (it has only
# some of them), with the delivery's counts
from own_post_platforms import lay_over_files
lay_over_files(set(PLATFORMS))

# Accounts added later (scripts/add_data.py): their posts replace the export's rows of the same account (1_social_media/added_data.py)
from added_data import apply_posts
for platform in ('facebook', 'instagram'):
    out_n, in_n = apply_posts(platform)
    if in_n: print(f'{platform}: {in_n:,} posts of accounts added later (in place of {out_n:,} export rows)')

# The Commissioners' LinkedIn posts (commissioner_linkedin.py keeps them in commissioner_linkedin_posts.csv): added after every
# rebuild of the LinkedIn post file, which the export above writes with the MEPs' posts only (11 Dec 2026)
from commissioner_linkedin import lay_over as commissioner_linkedin
added, with_mep = commissioner_linkedin()
if added or with_mep: print(f'LinkedIn: {added:,} Commissioner posts added from commissioner_linkedin_posts.csv'
                            + (f' ({with_mep:,} already an MEP\'s, left with the MEP)' if with_mep else ''))
