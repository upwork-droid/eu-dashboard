"""Export the Commissioners for MAIA, beside the MEPs' files and never in them (29 Dec 2026): the same records by the same writers.

Reads   output/pub/data.js             the build's Commissioners (meta.comm, their own period in meta.commPeriod)
        data/commissioners.csv         their ids (990001 on), matched on the protocol order and the name
Writes  output/chroma/commissioners.json               one record per Commissioner (as people.json's), with 'mep' = their id
        output/chroma/commissioner_cards.jsonl/.csv    as member_cards      (export_for_chroma.py)
        output/chroma/commissioner_platform_cards.*    as platform_cards    (export_platform_cards.py)

Run:  python3 export_commissioners.py      (after build_map.py; scripts/add_data.py and scripts/refresh.py run it with the other two)
"""
import csv, json, os

import export_for_chroma, export_platform_cards

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'output', 'chroma')
COMMISSION = 'European Commission'   # their place for an MEP's political group on a card (1_social_media/commissioners.py)


def commissioners():
    js = open(os.path.join(HERE, 'output', 'pub', 'data.js'), encoding='utf-8').read()
    start = js.index('window.DASH = ') + len('window.DASH = ')
    meta = json.JSONDecoder().raw_decode(js[start:])[0]['meta']
    if not meta.get('commPosts'):
        return None, None
    with open(os.path.join(HERE, 'data', 'commissioners.csv'), encoding='utf-8-sig', newline='') as f:
        listed = {(int(r['order']), r['name'].strip()): r['mep_id'] for r in csv.DictReader(f)}
    people = [{**c, 'mep': int(listed[(c['o'], c['n'])])} for c in meta['comm']]
    if len(people) != len(listed):
        raise SystemExit(f"{len(listed)} Commissioners listed, {len(people)} in the build: build the dashboard again first")
    return people, meta['commPeriod']


def main():
    people, period = commissioners()
    if people is None:
        print("the dashboard was built without the Commissioners' posts (config.json commissioner_posts): nothing exported")
        return
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'commissioners.json'), 'w', encoding='utf-8') as f:
        json.dump({'period': period, 'people': people}, f, ensure_ascii=False, separators=(',', ':'))
    cards = [{**p, 'party': COMMISSION} for p in people]
    export_for_chroma.main(cards, 'commissioner_cards')
    export_platform_cards.main(cards, 'commissioner_platform_cards')


if __name__ == '__main__':
    main()
