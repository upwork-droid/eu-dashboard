"""Post files from the comment datasets, for what the platform post exports don't have.

Run:  python3 make_comment_post_files.py      (before make_post_files.py; re-run when the comment folders are updated)

Reads   X_translated_comments/*/*.csv     X comments (one file per MEP)
        TT_translated_comments/*.csv      TikTok comments
        IG_translated_comments/*/*.csv    Instagram comments, which carry each post's like count at the time they were collected
Writes  all_X_profiles_posts.csv          one row per X post: those with comments, plus every post in X_posts_translated
        all_tiktok_profiles_posts.csv     one row per TikTok video that received comments
        ig_post_likes_latest.csv          latest like and comment count per Instagram post, used by make_post_files.py

Post dates come from the post IDs: X IDs carry the time in milliseconds (id >> 22, from 4 Nov 2010), TikTok IDs in seconds (id >> 32).
X: every post of the MEPs' own post deliveries (X_posts_translated/x_posts_translated.csv, own_posts.py) is added, with its reactions and
comments; without that file, only the posts that received comments are known and reactions_total stays empty. TikTok: reactions are
not in these files, so reactions_total is left empty.
"""
import csv, datetime, glob, os, sys, collections
csv.field_size_limit(sys.maxsize)
HERE = os.path.dirname(os.path.abspath(__file__))
COLS = ['mep_id', 'full_name', 'source_url', 'post_id', 'post_created_at_utc', 'post_url', 'reactions_total', 'comments_total', 'comments_collected', 'collected_at_utc', 'Fit in period']
iso = lambda ts: datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def write(name, posts):
    with open(os.path.join(HERE, name), 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        for p in sorted(posts.values(), key=lambda p: (p['source_url'], p['post_created_at_utc'])): w.writerow(p)
    print(f'{name}: {len(posts):,} posts from {len({p["source_url"] for p in posts.values()})} accounts')

# X
posts = {}
for fn in glob.glob(os.path.join(HERE, 'X_translated_comments', 'X_members_comments_translated', '*.csv')):   # not normalization_audit/
    with open(fn, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            pid = (r.get('post_id') or '').strip()
            if not pid.isdigit(): continue
            p = posts.get(pid)
            if not p:
                p = posts[pid] = {'mep_id': r.get('mep_id'), 'full_name': r.get('mep_name'), 'source_url': r.get('source_url'), 'post_id': pid,
                                  'post_created_at_utc': iso(((int(pid) >> 22) + 1288834974657) / 1000), 'post_url': r.get('post_url'),
                                  'reactions_total': '', 'comments_total': '', 'comments_collected': 0, 'collected_at_utc': '', 'Fit in period': 'Y'}
            p['comments_collected'] += 1
            p['collected_at_utc'] = max(p['collected_at_utc'], (r.get('collected_at_utc') or '')[:10])
# every X post the MEPs made (own_posts.py: the merged post deliveries, with reactions and comments), laid over the posts known from
# the comments, which only show posts that received comments (25 Nov: 104,648 of 141,314 posts). A post in both keeps its comment count
own = os.path.join(HERE, 'X_posts_translated', 'x_posts_translated.csv')
if os.path.exists(own):
    n_new = 0
    with open(own, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            pid = (r.get('post_id') or '').strip()
            if not pid.isdigit() or (r.get('Fit in period') or 'Y').strip().upper() != 'Y': continue
            p = posts.get(pid)
            if not p:
                n_new += 1
                p = posts[pid] = {'mep_id': r.get('mep_id'), 'full_name': r.get('full_name'), 'source_url': r.get('source_url'), 'post_id': pid,
                                  'post_created_at_utc': iso(((int(pid) >> 22) + 1288834974657) / 1000), 'post_url': r.get('post_url'),
                                  'reactions_total': '', 'comments_total': '', 'comments_collected': 0, 'collected_at_utc': '', 'Fit in period': 'Y'}
            p['reactions_total'] = r.get('reactions_total') or p['reactions_total']
            p['comments_total'] = r.get('comments_total') or p['comments_total']
            p['collected_at_utc'] = max(p['collected_at_utc'], (r.get('collected_at_utc') or '')[:10])
    print(f'X: {n_new:,} posts with no collected comments added from the post deliveries (X_posts_translated)')
write('all_X_profiles_posts.csv', posts)

# TikTok
posts = {}
for fn in glob.glob(os.path.join(HERE, 'TT_translated_comments', '*.csv')):
    with open(fn, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            pid = (r.get('post_id') or '').strip()
            if not pid.isdigit(): continue
            p = posts.get(pid)
            if not p:
                p = posts[pid] = {'mep_id': r.get('mep_id'), 'full_name': r.get('mep_name'), 'source_url': r.get('video_author_profile_url'), 'post_id': pid,
                                  'post_created_at_utc': iso(int(pid) >> 32), 'post_url': r.get('post_url'), 'reactions_total': '',
                                  'comments_total': r.get('collection_reported_comment_count') or '', 'comments_collected': 0, 'collected_at_utc': '', 'Fit in period': 'Y'}
            p['comments_collected'] += 1
            p['collected_at_utc'] = max(p['collected_at_utc'], (r.get('last_collected_at') or '')[:10])
write('all_tiktok_profiles_posts.csv', posts)

# Instagram: the latest like / comment count seen for each post
latest = {}
for fn in glob.glob(os.path.join(HERE, 'IG_translated_comments', 'members_posts_translated_MEP', '*.csv')):   # not normalization_audit/
    with open(fn, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            pid, likes, when = (r.get('post_id') or '').strip(), (r.get('post_likes') or '').strip(), r.get('export_updated_at') or r.get('timestamp') or ''
            if not pid or not likes.isdigit(): continue
            if pid not in latest or when > latest[pid][2]: latest[pid] = (likes, (r.get('post_comments_count') or '').strip(), when)
with open(os.path.join(HERE, 'ig_post_likes_latest.csv'), 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f); w.writerow(['post_id', 'likes', 'comments', 'as_of'])
    for pid, (l, c, t) in sorted(latest.items()): w.writerow([pid, l, c, t[:10]])
print(f'ig_post_likes_latest.csv: {len(latest):,} Instagram posts with a re-collected like count')

# Accounts added later (scripts/add_data.py): their posts replace any earlier rows of the same account (1_social_media/added_data.py)
from added_data import apply_posts
out_n, in_n = apply_posts('x')
if in_n: print(f'x: {in_n:,} posts of accounts added later (in place of {out_n:,} earlier rows)')
