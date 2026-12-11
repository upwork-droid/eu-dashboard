"""What commenters say: attach the member comment cards (5_member_analysis/clustering) to the dashboard.

Reads   ../5_member_analysis/clustering/member_analysis.csv   (which members were analysed)
        ../5_member_analysis/clustering/cards/<member_id>_card.html / .pdf   (the finished cards: everything shown is read from here)
Sets    people[i]['cc'] for every analysed MEP, matched on the MEP ID (column mep_id) or else on the name (member_name_en)
Copies  the PDFs to output/pub/cards/ (export_bundle.py copies them on to hosting/site/cards/)
"""
import csv, json, os, re, shutil
from html.parser import HTMLParser

STANCES = ('supportive', 'mixed', 'neutral', 'critical')

# --- a tiny HTML tree (standard library only, so the build needs no extra packages)
class _Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []
    @property
    def cls(self): return (self.attrs.get('class') or '').split()
    def text(self):
        return ''.join(k if isinstance(k, str) else k.text() for k in self.kids)
    def all(self, test):
        for k in self.kids:
            if isinstance(k, _Node):
                if test(k): yield k
                yield from k.all(test)
    def find(self, test): return next(self.all(test), None)

class _Tree(HTMLParser):
    VOID = {'meta', 'br', 'img', 'hr', 'input', 'link', 'col', 'source', 'wbr'}
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = _Node('#root', [])
        self.feed(html); self.close()
    def handle_starttag(self, tag, attrs):
        n = _Node(tag, attrs, self.cur); self.cur.kids.append(n)
        if tag not in self.VOID: self.cur = n
    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag: n = n.parent
        if n is not self.root: self.cur = n.parent
    def handle_data(self, d): self.cur.kids.append(d)

def _c(name): return lambda n: name in n.cls
def _t(tag): return lambda n: n.tag == tag
def _txt(n): return re.sub(r'\s+', ' ', n.text()).strip() if n else ''

def _stance(style):
    m = re.search(r'var\(--(supportive|mixed|neutral|critical)\)', style or '')
    return m.group(1) if m else 'neutral'

def _stack(el):
    out = []
    for s in (el.kids if el else []):
        if isinstance(s, _Node) and s.tag == 'span':
            w = re.search(r'width:\s*([\d.]+)%', s.attrs.get('style', ''))
            if w: out.append([_stance(s.attrs.get('style')), round(float(w.group(1)), 1)])
    return out

def _num(t):
    m = re.search(r'[\d,]+', t or '')
    return int(m.group(0).replace(',', '')) if m else 0

def parse_card(path):
    doc = _Tree(open(path, encoding='utf-8').read()).root
    meta = _txt(doc.find(_c('meta')))
    m = re.search(r'comments\s+(.+)$', meta)
    hero = doc.find(_c('hero'))
    card = {'n': _num(_txt(hero.find(_c('n')))) if hero else 0,
            'per': m.group(1).strip() if m else '',
            'st': _stack(hero.find(_c('stack')) if hero else None), 'pl': []}
    # the overall answers, as printed on the card (newer cards: "What they post about" is a full-width .posts block)
    lists = {}
    for blk in doc.all(lambda n: 'posts' in n.cls or 'answer' in n.cls):
        h = blk.find(_t('h2'))
        if h: lists[_txt(h).lower()] = [_txt(li) for li in blk.all(_t('li'))]
    card['pa'] = lists.get('what they post about', [])
    card['lf'] = lists.get('what they are loved for', [])
    card['cf'] = lists.get('what they are criticised for', [])
    cv = doc.find(_c('caveats'))
    if cv: card['cv'] = [re.sub(r'^Caveats\.\s*', '', _txt(cv))]
    fl = doc.find(_c('flag'))
    if fl: card['flag'] = _txt(fl)
    for pn in doc.all(_c('panel')):
        h = _txt(pn.find(_c('panel-head')).find(_t('h2')))
        if 'off' in pn.cls:
            card['pl'].append({'k': h, 'c': 0}); continue
        th = [[_txt(li.find(_c('name'))), _stance(li.attrs.get('style')), _num(_txt(li.find(_c('pct'))))]
              for li in (pn.find(_c('themes')) or _Node('ul', [])).all(_t('li'))]
        q, more, vid = pn.find(_c('quote')), pn.find(_c('more')), pn.find(_c('video'))
        pl = {'k': h, 'c': _num(_txt(pn.find(_c('panel-head')).find(_c('num')))),
              'st': _stack(pn.find(_c('stack'))), 'th': th, 'q': _txt(q).strip('“”"') if q else ''}
        if more: pl['more'] = _txt(more)
        if vid: pl['vid'] = _txt(vid)
        card['pl'].append(pl)
    return card

def attach(people, src, out_cards, commissioners=None):
    """src = 5_member_analysis/clustering; out_cards = folder to copy the PDFs into. commissioners: {mep_id: the Commissioner's
    entry} (ids 990001 on, 10 Dec 2026), matched on the id only; None = their cards are left out (a build without their posts).
    One call for everyone: the PDFs it didn't attach are removed from out_cards."""
    commissioners = commissioners or {}
    f = os.path.join(src, 'member_analysis.csv')
    if not os.path.exists(f):
        print('comment cards: none found'); return
    fold = lambda s: ' '.join(sorted(re.sub(r'[^\w]+', ' ', str(s or '').lower()).split()))
    byname, byid = {}, {str(p.get('mep')): i for i, p in enumerate(people) if p.get('mep')}
    for i, p in enumerate(people):
        byname.setdefault(fold(p.get('n')), []).append(i)
    os.makedirs(out_cards, exist_ok=True)
    keep, missing = set(), []
    for r in csv.DictReader(open(f, encoding='utf-8-sig')):
        mid = str(r.get('mep_id') or '').strip() or (re.search(r'-(\d+)$', r.get('member_id') or '') or [None, ''])[1]   # EU: the EP id ends the member id
        com = commissioners.get(mid)
        if com is None and mid.startswith('9900'):   # a Commissioner's card in a build without them: left out, not "not matched"
            continue
        ix = [] if com is not None else [byid[mid]] if mid in byid else byname.get(fold(r.get('member_name_en')), [])
        html = os.path.join(src, 'cards', r['member_id'] + '_card.html')
        if (com is None and len(ix) != 1) or not os.path.exists(html):
            missing.append(r.get('member_name_en') or r.get('mep_id')); continue
        cc = parse_card(html)
        cc['aid'] = r['member_id']   # 5_member_analysis id (joins clusters.csv and the raw comments)
        b = json.loads(r['card'] or '{}')   # fallback only: the card file is the source (the csv can lag behind it)
        for k, kk in (('pa', 'posts_about'), ('lf', 'loved_for'), ('cf', 'criticised_for'), ('cv', 'caveats')):
            if not cc.get(k): cc[k] = b.get(kk, [])
        pdf = os.path.join(src, 'cards', r['member_id'] + '_card.pdf')
        if os.path.exists(pdf):
            name = r['member_id'] + '.pdf'
            shutil.copyfile(pdf, os.path.join(out_cards, name)); keep.add(name); cc['pdf'] = name
        (com if com is not None else people[ix[0]])['cc'] = cc
    for x in set(os.listdir(out_cards)) - keep:   # cards no longer in the analysis
        try: os.remove(os.path.join(out_cards, x))
        except OSError: pass
    print('comment cards:', sum(1 for p in people if p.get('cc')), 'MEPs', '| not matched:', missing or 'none',
          f"| Commissioners: {sum(1 for c in commissioners.values() if c.get('cc'))}" if commissioners else '')
