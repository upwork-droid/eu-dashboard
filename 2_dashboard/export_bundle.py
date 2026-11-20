"""Collect everything the dashboard uses and shows into one folder for hosting: ../hosting/

  hosting/site/     what gets served: index.html (the app), data.js (its data), photos.js / photos.json, cards/ (comment-card PDFs)
  hosting/data/     the processed data shown on the dashboard, as clean tables
      meps.csv             one row per MEP (profile, social accounts, followers, posts and reactions, tobacco category)
      evidence.csv         one row per piece of tobacco evidence
      weekly_activity.csv  posts and reactions per MEP, platform and week (the timelines)
  hosting/chroma/   member_cards.jsonl (the evidence in Chroma format, from export_for_chroma.py)
  hosting/MANIFEST.md  what each file is, record counts, checksums

Everything is taken from the build's own output (output/people.json, output/pub/, output/chroma/), so the bundle
always matches the dashboard. Run by build_map.py after every build, or alone:  python3 export_bundle.py
"""
import csv, datetime, hashlib, json, os, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'output')
B = os.path.join(ROOT, 'hosting')
PLAT = [('Facebook', 'fb', 'f'), ('Instagram', 'ig', 'i'), ('YouTube', 'yt', 'y'), ('X', 'x', 'x'), ('LinkedIn', 'li', 'l'), ('TikTok', 'tt', 't')]


def write_csv(path, rows, cols):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def main():
    import export_for_chroma
    data = json.load(open(os.path.join(OUT, 'people.json'), encoding='utf-8'))
    meta, people = data['meta'], data['people']
    T0 = datetime.date.fromisoformat(meta['start'])
    for d in ('site', 'data', 'chroma'): os.makedirs(os.path.join(B, d), exist_ok=True)
    for f in ('index.html', 'data.js', 'photos.json', 'photos.js'):
        shutil.copyfile(os.path.join(OUT, 'pub', f), os.path.join(B, 'site', f))
    cdir = os.path.join(OUT, 'pub', 'cards')
    if os.path.isdir(cdir):
        os.makedirs(os.path.join(B, 'site', 'cards'), exist_ok=True)
        cards = set(os.listdir(cdir))
        for f in cards: shutil.copyfile(os.path.join(cdir, f), os.path.join(B, 'site', 'cards', f))
        for f in set(os.listdir(os.path.join(B, 'site', 'cards'))) - cards:
            try: os.remove(os.path.join(B, 'site', 'cards', f))
            except OSError: pass

    mem = []
    for i, p in enumerate(people):
        br = p.get('br') or {}
        r = {'member_id': f'm{i:03d}', 'mep_id': p.get('mep'), 'name': p.get('n'), 'name_own_script': p.get('ln'), 'political_group': p.get('party'),
             'national_party': p.get('np'), 'member_state': p.get('ms'), 'constituency': p.get('con'), 'gender': p.get('gender'), 'age': p.get('age'),
             'terms': br.get('terms'), 'leadership_post': '; '.join(br.get('posts') or []), 'leadership_level': br.get('level'), 'background': br.get('career'),
             'committees': '; '.join(f"{c.get('ab') or c.get('en')} ({c.get('role')})" for c in (p.get('cm') or [])), 'ep_profile': p.get('hp'),
             'summary': br.get('sum'), 'bio_sources': ' | '.join(br.get('src') or []), 'education': br.get('edu'), 'political_career': '; '.join(br.get('past') or []),
             'websites': ' '.join(u for l, u in (p.get('lk') or []) if l.startswith(('Website', 'Blog'))),
             'other_links': ' | '.join(f'{l}: {u}' for l, u in (p.get('lk') or []) if not l.startswith(('Website', 'Blog'))),
             'tobacco_category': export_for_chroma.SEAT[export_for_chroma.seat(p)], 'tobacco_searched': bool(p.get('srch')), 'network': p.get('cau') or '',
             'tobacco_evidence_items': len(p.get('tb') or [])}
        for name, k, _ in PLAT:
            r[f'{name.lower()}_url'] = p.get(f'{k}u')
            r[f'{name.lower()}_followers'] = p.get(f'{k}f')
            r[f'{name.lower()}_posts'] = p.get(f'{k}p'); r[f'{name.lower()}_reactions'] = p.get(f'{k}r')
        for j, per in ((0, 'period_1'), (1, 'period_2')):
            for n, (name, _, _) in enumerate(PLAT):
                r[f'{name.lower()}_posts_{per}'] = (p.get('pw') or [[0] * 4, [0] * 4])[j][n]
                r[f'{name.lower()}_reactions_{per}'] = (p.get('rw') or [[0] * 4, [0] * 4])[j][n]
        mem.append(r)
    mcols = list(mem[0].keys()) if mem else ['member_id', 'mep_id', 'name']
    write_csv(os.path.join(B, 'data', 'meps.csv'), mem, mcols)

    wk = []
    for i, p in enumerate(people):
        for name, k, w in PLAT:
            ps, rs = p.get(f'w{w}p') or [], p.get(f'w{w}r') or []
            for n in range(max(len(ps), len(rs))):
                a, b = (ps[n] if n < len(ps) else 0), (rs[n] if n < len(rs) else 0)
                if a or b: wk.append({'member_id': f'm{i:03d}', 'name': p.get('n'), 'platform': name,
                                      'week_start': (T0 + datetime.timedelta(days=7 * n)).isoformat(), 'posts': a, 'reactions': b})
    write_csv(os.path.join(B, 'data', 'weekly_activity.csv'), wk, ['member_id', 'name', 'platform', 'week_start', 'posts', 'reactions'])

    export_for_chroma.main()
    recs = [json.loads(l) for l in open(os.path.join(OUT, 'chroma', 'member_cards.jsonl'), encoding='utf-8')]
    shutil.copyfile(os.path.join(OUT, 'chroma', 'member_cards.jsonl'), os.path.join(B, 'chroma', 'member_cards.jsonl'))
    ev = [r for r in recs if r['metadata']['category'] == 'evidence']
    first = ['id', 'member_id', 'mep_id', 'name_en', 'political_group', 'member_state', 'evidence_type', 'side', 'strength', 'date', 'document', 'source_url']
    write_csv(os.path.join(B, 'data', 'evidence.csv'), [{'id': r['id'], 'document': r['document'], **r['metadata']} for r in ev],
              first + sorted({k for r in ev for k in r['metadata']} - set(first)))

    def sha(p):
        h = hashlib.sha256()
        with open(p, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
        return h.hexdigest()[:12]
    files = [('site/index.html', 'the dashboard app (page code only; reads its data from data.js)'),
             ('site/data.js', 'all data the dashboard shows (MEPs, evidence, map shapes) as window.DASH; replace this file alone to update the data'),
             ('site/photos.js', 'MEP photos as a script (used first; works when index.html is opened from disk)'), ('site/photos.json', 'the same photos as JSON'),
             ('data/meps.csv', f'{len(mem)} MEPs'), ('data/evidence.csv', f'{len(ev)} pieces of tobacco evidence'),
             ('data/weekly_activity.csv', f'{len(wk)} MEP-platform-weeks with activity'), ('chroma/member_cards.jsonl', f'{len(recs)} records for Chroma')]
    with open(os.path.join(B, 'MANIFEST.md'), 'w', encoding='utf-8') as f:
        f.write(f"# Hosting bundle — built {datetime.datetime.now():%Y-%m-%d %H:%M}\n\nData period: {meta['start']} – {meta['end']}. "
                "Regenerated by every dashboard build (2_dashboard/build_map.py → export_bundle.py); edit the sources and rebuild, not these files.\n\n"
                "| File | What it is | sha256 (first 12) |\n|---|---|---|\n")
        for rel, what in files:
            p = os.path.join(B, rel)
            f.write(f"| `{rel}` | {what} | {sha(p) if os.path.isfile(p) else '—'} |\n")
        f.write("\nTo serve: everything in `site/` as static files (index.html first).\n")
    print('hosting bundle ->', B, '|', len(mem), 'MEPs,', len(ev), 'evidence records,', len(wk), 'weekly rows')


if __name__ == '__main__':
    main()
