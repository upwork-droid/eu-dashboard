"""Export the MEPs' platform cards (their own posts and audience, per platform: LinkedIn, X, Facebook) for MAIA, beside the member
cards: what the dashboard shows, written as points in plain English, nothing re-derived and no AI calls.

Reads   output/people.json (written by build_map.py; LinkedIn = each MEP's 'la', X = 'xa', Facebook = 'fa': own_post_platforms.py)
Writes  output/chroma/platform_cards.jsonl   one line per record: {"id", "document", "metadata"} (as member_cards.jsonl)
        output/chroma/platform_cards.csv     the same records as a table (for reading / checking)

One record per MEP, platform and kind of point; metadata.category is one of:
  posts_about   what they post about (topics with their share of posts)
  who_engages   who reacts and comments: by role, by industry, organisations, the people who engage most (named, as on the dashboard)
  tobacco       tobacco-industry / tobacco-control engagers and their own posts mentioning tobacco or nicotine (or that none were found)
  top_posts     their most-engaged posts
Ids are '<mep_id>-<platform>-<category>', so they stay the same when the people list changes. A new platform
with own-post deliveries = one entry in 1_social_media/own_post_platforms.py. Metadata values are flat (str / int / float / bool), as for the member cards.

Run:  python3 export_platform_cards.py      (scripts/refresh.py and scripts/add_data.py run it in their dashboard step)
"""
import csv, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '1_social_media'))
from own_post_platforms import PLATFORMS as OWN_POSTS  # noqa: E402  (the one list of own-post platforms)
OUT = os.path.join(HERE, 'output', 'chroma')


def flat(d):   # metadata: no None, no lists
    out = {}
    for k, v in d.items():
        if v is None or v == '': continue
        out[k] = v if isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False)
    return out


def pct(x):
    try:
        return f"{float(x):.0f}%"
    except (TypeError, ValueError):
        return '?'


def linkedin_points(p):
    """people.json 'la' -> [(category, text)], and the platform's own figures for the metadata."""
    la, name = p['la'], p.get('n', '')
    points = []
    topics = [t for t in (la.get('tp') or []) if t and t[0]]
    if topics:
        points.append(('posts_about', f"What {name} posts about on LinkedIn ({la.get('n', '?')} posts): "
                       + '; '.join(f"{t[0]} ({pct(t[1])} of posts): {t[3] if len(t) > 3 and t[3] else ''}".rstrip(': ') for t in topics[:6])))
    seg = [s for s in (la.get('sg') or []) if s and s[0]]
    ind = [s for s in (la.get('in') or []) if s and s[0]]
    org = [o[0] for o in (la.get('org') or []) if o and o[0]]
    top = [t for t in (la.get('top') or []) if t and t[0]]
    if seg or ind or org or top:
        parts = []
        if seg: parts.append('by role: ' + ', '.join(f"{s[0]} ({pct(s[1])})" for s in seg[:5]))
        if ind: parts.append('by industry: ' + ', '.join(f"{s[0]} ({pct(s[1])})" for s in ind[:5]))
        if org: parts.append('organisations: ' + ', '.join(org[:8]))
        if top: parts.append('people who engage most: ' + '; '.join(f"{t[0]}" + (f" ({t[1]})" if len(t) > 1 and t[1] else '') for t in top[:10]))
        points.append(('who_engages', f"Who engages with {name}'s LinkedIn posts ({la.get('r', '?')} reactions, "
                       f"{la.get('c', '?')} comments): " + '; '.join(parts)))
    tob = la.get('tob') or {}
    ind_e, ctl_e, tposts = tob.get('ind') or [], tob.get('ctl') or [], tob.get('posts') or []
    label = lambda x: x[0] if isinstance(x, list) and x else str(x)
    if ind_e or ctl_e or tposts:
        bits = []
        if ind_e: bits.append('tobacco-industry people or organisations among the engagers: ' + ', '.join(label(x) for x in ind_e[:10]))
        if ctl_e: bits.append('tobacco-control people or organisations among the engagers: ' + ', '.join(label(x) for x in ctl_e[:10]))
        if tposts:
            bits.append(f"{len(tposts)} of their own posts mention tobacco or nicotine: "
                        + ' | '.join(str(x[1] if isinstance(x, list) and len(x) > 1 else x)[:200] for x in tposts[:3]))
        points.append(('tobacco', f"Tobacco on {name}'s LinkedIn: " + '; '.join(bits)))
    else:
        points.append(('tobacco', f"Tobacco on {name}'s LinkedIn: no tobacco-industry or tobacco-control engagers and no posts "
                       f"mentioning tobacco or nicotine were found (scan of their {la.get('n', '?')} posts)."))
    best = [t for t in (la.get('tpo') or []) if t and len(t) > 1 and t[1]]
    if best:
        points.append(('top_posts', f"{name}'s most-engaged LinkedIn posts: " + ' | '.join(f"{t[0]}: {str(t[1])[:240]}" for t in best[:5])))
    figures = {'posts': la.get('n'), 'reactions': la.get('r'), 'comments': la.get('c'), 'post_dates': la.get('pd'), 'account': p.get('liu')}
    return points, figures


def own_points(platform):
    """people.json's card of a platform with own-post deliveries ('xa', 'fa': 5_member_analysis/post_topics, their own posts) ->
    [(category, text)]: LinkedIn's kinds without engagers."""
    e = OWN_POSTS[platform]
    def write(p):
        xa, name, pn = p[e['card']], p.get('n', ''), e['name']
        points = []
        if xa.get('tp'):
            points.append(('posts_about', f"What {name} posts about on {pn} ({xa.get('w', '?')} posts with text, of {xa.get('n', '?')}): "
                           + '; '.join(f"{t[0]} ({pct(t[1])} of posts): {t[3] or ''}".rstrip(': ') for t in xa['tp'][:6])))
        tposts = (xa.get('tob') or {}).get('posts') or []
        if tposts:
            points.append(('tobacco', f"Tobacco on {name}'s {pn}: {len(tposts)} of their own posts mention tobacco or nicotine (word match; "
                           f"some only in passing): " + ' | '.join(str(x[2])[:200] for x in tposts[:3])))
        else:
            points.append(('tobacco', f"Tobacco on {name}'s {pn}: none of their {xa.get('n', '?')} posts mention tobacco or nicotine."))
        best = [t for t in xa.get('tpo') or [] if t and len(t) > 1 and t[1]]
        if best:
            points.append(('top_posts', f"{name}'s most-reacted {pn} posts: " + ' | '.join(f"{t[0]} ({t[2]} reactions): {str(t[1])[:240]}" for t in best[:5])))
        figures = {'posts': xa.get('n'), 'reactions': xa.get('r'), 'comments': xa.get('c'), 'views': xa.get('v') if 'views_total' in e['map'] else None,
                   'post_dates': xa.get('pd'), 'account': xa.get('acc') or p.get(e['dash'] + 'u')}
        return points, figures
    return write


# platform -> (its key in people.json, the function that writes its points): LinkedIn (engagers), then every platform with own-post
# deliveries (1_social_media/own_post_platforms.py)
POINTS = {'linkedin': ('la', linkedin_points), **{k: (e['card'], own_points(k)) for k, e in OWN_POSTS.items()}}
NAMES = {'linkedin': 'LinkedIn', **{k: e['name'] for k, e in OWN_POSTS.items()}}


def main(people=None, name='platform_cards'):   # (export_commissioners.py passes the Commissioners)
    if people is None:
        data = json.load(open(os.path.join(HERE, 'output', 'people.json'), encoding='utf-8'))
        people = data['people'] if isinstance(data, dict) else data
    os.makedirs(OUT, exist_ok=True)
    recs = []
    for p in people:
        if not p.get('mep'): continue
        head = ' · '.join(x for x in (p.get('n'), p.get('party'), p.get('np'), p.get('ms')) if x)
        for platform, (key, write) in POINTS.items():
            if not p.get(key): continue
            points, figures = write(p)
            base = flat({'mep_id': p['mep'], 'name_en': p.get('n'), 'political_group': p.get('party'), 'national_party': p.get('np'),
                         'member_state': p.get('ms'), 'platform': platform, 'source': NAMES[platform], **figures})
            for category, text in points:
                recs.append({'id': f"{p['mep']}-{platform}-{category}", 'document': f"{head} | {platform} · {category} | {text.strip()}",
                             'metadata': {**base, 'category': category}})

    with open(os.path.join(OUT, f'{name}.jsonl'), 'w', encoding='utf-8') as f:
        for r in recs: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    keys = ['id', 'document'] + sorted({k for r in recs for k in r['metadata']})
    with open(os.path.join(OUT, f'{name}.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, keys); w.writeheader()
        for r in recs: w.writerow({'id': r['id'], 'document': r['document'], **r['metadata']})
    meps = len({r['metadata']['mep_id'] for r in recs})
    print(f"{len(recs)} platform-card records for {meps} {'Commissioners' if name != 'platform_cards' else 'MEPs'} ->", os.path.join(OUT, f'{name}.jsonl'))


if __name__ == '__main__':
    main()
