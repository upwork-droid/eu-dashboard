"""Condense the processed LinkedIn JSONs (one per account, from Linkedin_ICA_Processing.ipynb) into
linkedin_audience_summary.json for the dashboard's member card: post topics, who engages (segments,
industries), the people and organisations that engage most, and the most prominent engagers.

Usage:  python3 make_linkedin_audience.py [folder with *_posts_data_processed.json]
        (default: deliveries/Linkedin_processed_data)
Each account is condensed once into linkedin_audience/<account>.json (redone when the source file changes),
then all of them are combined. Run it again after new files are added."""
import json, sys, os, glob, time, unicodedata
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'deliveries', 'Linkedin_processed_data')
CACHE = os.path.join(HERE, 'linkedin_audience')
OUT = os.path.join(HERE, 'linkedin_audience_summary.json')
BUDGET = float(os.environ.get('BUDGET', 1e9))   # seconds; lets the work be split into several runs
os.makedirs(CACHE, exist_ok=True)
VERSION = 5   # bump to redo every account

# MEP names, to list the MEPs among each account's engagers (matched on the full name, titles dropped)
import csv, re
def fold(s):
    s = unicodedata.normalize('NFKD', str(s or '')).lower(); s = ''.join(c for c in s if not unicodedata.combining(c))
    for a, b in (('ł', 'l'), ('ø', 'o'), ('ß', 'ss'), ('đ', 'd'), ('æ', 'ae'), ('œ', 'oe'), ('þ', 'th'), ('ı', 'i')): s = s.replace(a, b)
    return re.sub(r'[^0-9a-zα-ωа-я]+', ' ', s).strip()
def bare(n):
    f = fold(n).split()
    while f and f[0] in ('dr', 'prof', 'mep', 'mr', 'mrs', 'ms', 'ing', 'mag'): f = f[1:]
    while f and f[-1] in ('mep', 'phd', 'mba', 'md'): f = f[:-1]
    return ' '.join(f)
ROSTER = os.path.join(HERE, 'All_MEPs', 'EU_Parliament_all_MEPs_enriched.csv')
MEPS = {bare(r['full_name']): r['full_name'] for r in csv.DictReader(open(ROSTER, encoding='utf-8-sig'))} if os.path.exists(ROSTER) else {}

def nfc(s): return unicodedata.normalize('NFC', s or '')
def short(s, n=220): s = ' '.join((s or '').split()); return s if len(s) <= n else s[:n - 1].rstrip() + '…'

def condense(path):
    d = json.load(open(path, encoding='utf-8'))
    sd, pa, aa, aud = d.get('source_data') or {}, d.get('post_analysis') or {}, d.get('audience_analysis') or {}, d.get('audience') or []
    stem = nfc(os.path.splitext(os.path.basename(sd.get('source_csv') or path))[0]).replace('_posts_data_processed', '')
    key = ('company/' + stem[len('company_'):]) if stem.startswith('company_') else 'in/' + stem
    posts = sd.get('posts') or []
    fetched = sorted(p.get('fetched_at') or '' for p in posts if p.get('fetched_at'))
    pdates = []
    for p in posts:   # LinkedIn activity ids carry the post time: (id >> 22) ms
        try: pdates.append(time.strftime('%Y-%m-%d', time.gmtime((int(p.get('post_id')) >> 22) / 1000)))
        except Exception: pass
    pdates.sort()
    ppl = [a for a in aud if a.get('actor_type') == 'person']; orgs = [a for a in aud if a.get('actor_type') == 'company']
    rank = lambda a: (-(a.get('distinct_engaged_posts') or 0), -(a.get('interaction_count') or 0), a.get('name') or '')
    role = lambda a: a.get('role_summary_en') or ((a.get('bio_role_descriptions') or [''])[0])
    smp = aa.get('sample') or {}
    segn = {x['id']: x['name'] for x in aa.get('segments') or []}; indn = {x['id']: x['name'] for x in aa.get('industries') or []}
    tpn = {x['id']: x['name'] for x in pa.get('topics') or []}
    ppost = {p.get('record_id'): p for p in d.get('posts') or []}
    rtypes = {}
    for p in posts:
        for k, v in ((p.get('post_info') or {}).get('reaction_type_counts') or {}).items(): rtypes[k] = rtypes.get(k, 0) + v
    def pdate(pid):
        try: return time.strftime('%Y-%m-%d', time.gmtime((int(pid) >> 22) / 1000))
        except Exception: return None
    # most-reacted posts, with the English text and the topic the analysis put them in
    tops = sorted(enumerate(posts), key=lambda ip: -((ip[1].get('post_info') or {}).get('reactions_count') or 0))[:6]
    toppost = []
    for i, p in tops:
        pi = p.get('post_info') or {}; pp = (d.get('posts') or [None] * len(posts))[i] if i < len(d.get('posts') or []) else None
        toppost.append([pdate(p.get('post_id')), short((pp or {}).get('text_en') or (pp or {}).get('text_original') or pi.get('content'), 1200), pi.get('reactions_count'), pi.get('comments_count'),
                        p.get('source_url'), tpn.get((pp or {}).get('topic_id'), '')])
    capped_r = sum(1 for p in posts if (p.get('post_info') or {}).get('reaction_limit_reached'))
    capped_c = sum(1 for p in posts if (p.get('post_info') or {}).get('comment_limit_reached'))
    meps = {}
    for a in ppl:
        b = bare(a.get('name'))
        if b in MEPS:
            m = meps.setdefault(MEPS[b], [MEPS[b], set(), 0, 0])
            m[1].update(a.get('engaged_post_record_ids') or []); m[2] += a.get('reaction_count') or 0; m[3] += a.get('comment_count') or 0
    meps = sorted(([m[0], len(m[1]), m[2], m[3]] for m in meps.values()), key=lambda m: (-m[1], -m[2] - m[3], m[0]))
    who = lambda a: [a.get('name'), short(role(a), 400), a.get('distinct_engaged_posts'), a.get('reaction_count'), a.get('comment_count'), a.get('profile_url'),
                     segn.get(a.get('segment_id'), ''), indn.get(a.get('industry_id'), '')]
    st = d.get('settings') or (d.get('metadata') or {}).get('settings') or {}
    return {
        'key': key, 'file': os.path.basename(path), 'status': (d.get('processing') or {}).get('status'), 'stage': (d.get('processing') or {}).get('stage'),
        'translated': sum(1 for p in d.get('posts') or [] if p.get('text_en')),
        'analysed_at': ((d.get('processing') or {}).get('updated_at') or '')[:10], 'model': st.get('model'),
        'fetched': [fetched[0][:10], fetched[-1][:10]] if fetched else None,
        'post_dates': [pdates[0], pdates[-1]] if pdates else None,
        'posts': len(posts), 'reactions': sum((p.get('post_info') or {}).get('reactions_count') or 0 for p in posts),
        'comments': sum((p.get('post_info') or {}).get('comments_count') or 0 for p in posts),
        'rtypes': sorted(rtypes.items(), key=lambda kv: -kv[1]), 'capped': [capped_r, capped_c, sd.get('max_reactions'), sd.get('max_comments')],
        'people': len(ppl), 'orgs': len(orgs),
        'topics': [[t['name'], t.get('share_percent'), t.get('count'), short(t.get('description'), 900)] for t in pa.get('topics') or []],
        'unassigned': len(pa.get('unassigned_post_record_ids') or []),
        'toppost': toppost,
        'seg': [[s['name'], s.get('share_percent'), s.get('count'), short(s.get('description'), 900)] for s in aa.get('segments') or []],
        'ind': [[s['name'], s.get('share_percent'), s.get('count'), short(s.get('description'), 900)] for s in aa.get('industries') or []],
        'uncl': [len(aa.get('unclassified_segment_member_ids') or []), len(aa.get('unclassified_industry_member_ids') or [])],
        'sample': smp.get('selected_count'), 'usable': smp.get('people_with_usable_descriptions'), 'observed': smp.get('total_observed_people'),
        'top': [who(a) for a in sorted(ppl, key=rank)[:10]],
        'cmt': [who(a) for a in sorted((a for a in ppl if a.get('comment_count')), key=lambda a: (-(a.get('comment_count') or 0), rank(a)))[:6]],
        'orgtop': [[a.get('name'), a.get('distinct_engaged_posts'), a.get('reaction_count'), a.get('comment_count'), a.get('profile_url')] for a in sorted(orgs, key=rank)[:10]],
        'inf': [[p.get('name'), short(p.get('role_summary_en'), 400), p.get('role_prominence_score'), p.get('distinct_engaged_posts'), p.get('profile_url'), short(p.get('influence_reason'), 400)] for p in (aa.get('most_influential_profiles') or [])[:10]],
        'meps': meps,
        'limits': aa.get('limitations') or [], 'rank_method': aa.get('influence_ranking_method'), 'v': VERSION,
    }

t0 = time.time(); files = sorted(f for f in glob.glob(os.path.join(SRC, '*_posts_data_processed.json')) if not os.path.basename(f).startswith('.'))
done = left = 0; errs = []
for f in files:
    out = os.path.join(CACHE, nfc(os.path.basename(f)).replace('_posts_data_processed.json', '.json'))
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(f) and json.load(open(out, encoding='utf-8')).get('v') == VERSION: continue
    if time.time() - t0 > BUDGET: left += 1; continue
    try: json.dump(condense(f), open(out, 'w', encoding='utf-8'), ensure_ascii=False); done += 1
    except Exception as e: errs.append(f'{os.path.basename(f)}: {e}')
allc = [json.load(open(p, encoding='utf-8')) for p in sorted(glob.glob(os.path.join(CACHE, '*.json')))]
json.dump({'source': SRC, 'built': time.strftime('%Y-%m-%d'), 'accounts': allc}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print(f'{len(files)} source files | condensed now {done} | still to do {left} | in summary {len(allc)} | errors {len(errs)}', *errs[:5], sep='\n')
