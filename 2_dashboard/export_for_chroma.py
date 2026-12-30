"""Export the dashboard's MEP cards for Chroma — exactly what the dashboard shows, nothing re-derived.

Reads   output/people.json (written by build_map.py)
Writes  output/chroma/member_cards.jsonl   one line per record: {"id", "document", "metadata"}
        output/chroma/member_cards.csv     the same records as a table (for reading / checking)

One profile record per MEP, then one record per piece of evidence. Each document starts with the MEP and the category
("Name · group · national party · member state | category · detail | evidence ..."); metadata.category is one of:
  profile    one per MEP: group, party, member state, committees, leadership post, background + tobacco status
  evidence   one per evidence line on the card (side, strength, type, date, source)
  plenary    what they said in plenary (summary + quote)
  web        the automated web-search profile (context only, not evidence)
  comments_overview / comments_posts_about / comments_loved_for / comments_criticised_for / comments_platform / comments_theme
             what people say in the comments on the MEP's own posts (from the comment cards, via comment_cards.py)
metadata.section groups the records like the dashboard's MEP view: profile / public_search / social_media.
Metadata values are flat (str / int / float / bool), as Chroma requires. Join key to other data: member_id (also mep_id).

Run:  python3 export_for_chroma.py
"""
import csv, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'output', 'chroma')
CLUSTERS = os.path.join(os.path.dirname(HERE), '5_member_analysis', 'clustering', 'clusters.csv')
SEAT = {'ind2': 'Industry ties · strong', 'ind1': 'Industry ties · some', 'ctl2': 'Tobacco-control · strong', 'ctl1': 'Tobacco-control · some',
        'mixed': 'Mixed evidence', 'wind': 'Searched: leans industry (unverified)', 'wctl': 'Searched: leans tobacco-control (unverified)',
        'wunc': 'Searched: unclear / no position', 'meet': 'Met tobacco-industry representatives only', 'none': 'Not searched, nothing on file'}


def seat(p):   # same rule as tbCat() on the dashboard's Tobacco page
    ev = p.get('tb') or []
    if not ev:
        wl = (p.get('web') or {}).get('lean')
        return 'wind' if wl == 'industry-aligned' else 'wctl' if wl == 'tobacco-control' else 'wunc' if p.get('srch') or p.get('web') else 'none'
    if any(e['lean'] == 'mixed' for e in ev): return 'mixed'
    ind = [e for e in ev if e['lean'] == 'industry-aligned']; ctl = [e for e in ev if e['lean'] == 'tobacco-control']
    if ind and ctl: return 'mixed'
    if ind and all(e['type'].lower().startswith('meeting') and e['st'] != 'strong' for e in ind): return 'meet'
    strong = lambda a: any(e['st'] == 'strong' for e in a)
    return ('ind2' if strong(ind) else 'ind1') if ind else ('ctl2' if strong(ctl) else 'ctl1')


def flat(d):   # Chroma metadata: no None, no lists
    out = {}
    for k, v in d.items():
        if v is None or v == '': continue
        out[k] = v if isinstance(v, (str, int, float, bool)) else json.dumps(v, ensure_ascii=False)
    return out


def commissioner_profile(p):   # (export_commissioners.py: the same records, for the Commissioners)
    br = p.get('br') or {}
    return (f"Profile: Member of the European Commission from {p.get('ms') or 'an unknown member state'}: {p['pf'] if p.get('role') == 'President' else '; '.join(br.get('posts') or [])}."
            + (f" European party: {p['ep']}." if p.get('ep') else '') + (f" National party: {p['np']}." if p.get('np') else '')
            + (f" Responsible for: {p['tob']}." if p.get('tob') else '')
            + (f" Background: {br['career']}" if br.get('career') else '') + (f" Education: {br['edu']}." if br.get('edu') else '')
            + (f" Earlier posts: {'; '.join(br['past'])}." if br.get('past') else '')
            + " Not an MEP: no EP group, committees or votes in the Parliament. Tobacco ties of Commissioners were not searched.")


def main(people=None, name='member_cards'):
    if people is None:
        data = json.load(open(os.path.join(HERE, 'output', 'people.json'), encoding='utf-8'))
        people = data['people'] if isinstance(data, dict) else data
    os.makedirs(OUT, exist_ok=True)
    recs, clusters = [], {}   # (analysis id, platform, label) -> cluster row (description, size)
    if os.path.exists(CLUSTERS):
        for r in csv.DictReader(open(CLUSTERS, encoding='utf-8-sig')):
            clusters[(r['member_id'], r['platform'].lower(), r['label'].strip().lower())] = r
    for i, p in enumerate(people):
        # the card ids start with the MEP id (as the platform cards'), so adding or removing an MEP never renumbers anyone else's cards
        mid, cat, br = str(p['mep']) if p.get('mep') else f'm{i:03d}', seat(p), p.get('br') or {}
        base = flat({'member_id': mid, 'mep_id': p.get('mep'), 'name_en': p.get('n'), 'political_group': p.get('party'), 'national_party': p.get('np'),
                     'member_state': p.get('ms'), 'seat_category': SEAT[cat], 'tobacco_searched': bool(p.get('srch')), 'network': p.get('cau') or '',
                     'facebook': p.get('fbu'), 'instagram': p.get('igu'), 'x': p.get('xu'), 'youtube': p.get('ytu'), 'linkedin': p.get('liu')})
        head = ' · '.join(x for x in (p.get('n'), p.get('party'), p.get('np'), p.get('ms')) if x)
        def add(sec, n, text, tag='', **m):
            section = ('profile' if sec == 'profile' else 'social_media' if sec.startswith('comments_') or m.get('found_via') == 'Social media analysis'
                       else 'public_search')
            recs.append({'id': f'{mid}-{sec}{n}', 'document': f"{head} | {sec}{' · ' + tag if tag else ''} | {text.strip()}",
                         'metadata': {**base, 'section': section, 'category': sec, **flat(m)}})

        tb = p.get('tb') or []
        cms = '; '.join(f"{c.get('ab') or c['en']}{' (' + c['role'] + ')' if c.get('role') and c['role'] != 'Member' else ''}" for c in (p.get('cm') or []))
        n_ind = sum(e['lean'] == 'industry-aligned' for e in tb); n_ctl = sum(e['lean'] == 'tobacco-control' for e in tb)
        txt = (f"Profile: Member of the European Parliament for {p.get('ms') or 'an unknown member state'}"
               + (f", {p['party']}" if p.get('party') else '') + (f", national party {p['np']}" if p.get('np') else '') + '.'
               + (f" Elected {'once' if br['terms'] == 1 else str(br['terms']) + ' times'}." if br.get('terms') else '')
               + (f" Posts: {'; '.join(br['posts'])}." if br.get('posts') else '')
               + (f" Background: {br['career']}" if br.get('career') else '')
               + (f" Committees: {cms}." if cms else '')
               + f" Tobacco: {SEAT[cat]}."
               + (f" Member of a tobacco-related network: {p['cau']}." if p.get('cau') else '')
               + (f" On file: {len(tb)} evidence items ({n_ind} industry-side, {n_ctl} tobacco-control)." if tb else " No tobacco evidence on file."))
        if p.get('com'): txt = commissioner_profile(p)
        add('profile', '', txt, gender=p.get('gender'), age=p.get('age'), terms=br.get('terms'), leadership_post='; '.join(br.get('posts') or []),
            leadership_level=br.get('level'), committees=cms, has_tobacco_evidence=bool(tb), source_url=p.get('hp'))
        for n, e in enumerate(tb, 1):
            side = {'industry-aligned': 'Industry ties', 'tobacco-control': 'Tobacco-control', 'mixed': 'Mixed'}.get(e['lean'], e['lean'])
            add('evidence', n, f"{side} ({e['st']}), {e['type']}, {e['date']}: {e['what']} Source: {e['src']}", tag=e['type'],
                side=e['lean'], strength=e['st'], evidence_type=e['type'], date=e['date'], source_url=e['src'],
                found_via='Social media analysis' if e.get('via') == 'social' else 'Public search')
        s = p.get('said')
        if s:
            add('plenary', '', f"What they said about tobacco in plenary ({s.get('n')} speeches): {s.get('s')}"
                + (f" Quote ({s.get('d')}): \"{s.get('en')}\"" if s.get('en') else '') + (f" Original: \"{s['orig']}\"" if s.get('orig') else ''),
                side=s.get('lean'), date=s.get('d'), speeches=s.get('n'), source_url=s.get('url'))
        c = p.get('cc')
        if c:
            mix = lambda st: ', '.join(f"{round(w)}% {s}" for s, w in st or []) or 'n/a'
            pct = {s: round(w, 1) for s, w in c.get('st') or []}
            cm = dict(analysis_id=c.get('aid'), comments_total=c.get('n'), comments_period=c.get('per'), low_confidence=bool(c.get('flag')), source='Comment card')
            plats = [x for x in c.get('pl') or [] if x.get('c')]
            add('comments_overview', '', f"What people say in the comments on their own social media posts: {c.get('n'):,} usable comments, {c.get('per')}. "
                f"Stance toward this {'Commissioner' if p.get('com') else 'MEP'}: {mix(c.get('st'))}. Comments per platform: " + '; '.join(f"{x['k']} {x['c']:,}" for x in plats) + '.'
                + (f" {c['flag']}." if c.get('flag') else '') + (f" Caveats: {' '.join(c.get('cv') or [])}" if c.get('cv') else ''),
                **cm, **{f'pct_{s}': pct.get(s, 0.0) for s in ('supportive', 'mixed', 'neutral', 'critical')})
            for sec, key, lead in (('comments_posts_about', 'pa', 'What they post about'), ('comments_loved_for', 'lf', 'What they are loved for'),
                                   ('comments_criticised_for', 'cf', 'What they are criticised for')):
                for n, t in enumerate(c.get(key) or [], 1): add(sec, n, f"{lead} (from comments on their own posts): {t}", **cm)
            for x in plats:
                k = x['k'].lower()
                add('comments_platform', f"-{k}", f"Comments on their {x['k']} posts: {x['c']:,} comments; stance {mix(x.get('st'))}. Themes: "
                    + '; '.join(f"{t[0]} ({t[2]}%, {t[1]})" for t in x.get('th') or []) + '.' + (f" Example comment: \"{x['q']}\"" if x.get('q') else ''),
                    tag=x['k'], **cm, platform=x['k'], platform_comments=x['c'])
                for n, (label, stance, share) in enumerate(x.get('th') or [], 1):
                    r = clusters.get((c.get('aid'), k, label.strip().lower()), {})
                    add('comments_theme', f"-{k}{n}", f"Comment theme on {x['k']} ({share}% of {x['c']:,} comments, {stance}): {label}."
                        + (f" {r['description']}" if r.get('description') else ''), tag=x['k'], **cm, platform=x['k'], theme=label, stance=stance, share_pct=share)
        w = p.get('web')
        if w:
            add('web', '', f"Automated web-search profile (context only, not evidence; lean: {w.get('lean')}): {w.get('s')}", tag='context only',
                side=w.get('lean'), source_url=' | '.join(w.get('urls') or []))

    with open(os.path.join(OUT, f'{name}.jsonl'), 'w', encoding='utf-8') as f:
        for r in recs: f.write(json.dumps(r, ensure_ascii=False) + '\n')
    keys = ['id', 'document'] + sorted({k for r in recs for k in r['metadata']})
    with open(os.path.join(OUT, f'{name}.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, keys); w.writeheader()
        for r in recs: w.writerow({'id': r['id'], 'document': r['document'], **r['metadata']})
    print(f"{len(recs)} records for {len(people)} {'Commissioners' if name != 'member_cards' else 'MEPs'} ->", os.path.join(OUT, f'{name}.jsonl'))


if __name__ == '__main__':
    main()
