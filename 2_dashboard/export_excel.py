"""Export the MEPs' social-media activity to Excel.

Run:  python3 build_map.py      (refreshes output/people.json from the member sheet + post files)
      python3 export_excel.py   (writes ../1_social_media/meps_activity.xlsx)

Sheets: MEPs (one row per MEP, with filters), Top 20 in each of the two periods (config.json), Groups,
About (definitions). Same numbers as the dashboard.
"""
import json, os, statistics, datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
OUT_XLSX = os.path.join(SRC, '1_social_media', 'meps_activity.xlsx')
data = json.load(open(os.path.join(HERE, 'output', 'people.json'), encoding='utf-8'))
META, PEOPLE = data['meta'], data['people']
PL = [('fb', 'FB'), ('ig', 'IG'), ('yt', 'YT'), ('x', 'X'), ('li', 'LinkedIn'), ('tt', 'TikTok')]
day = datetime.date.fromisoformat
DAYS = [(day(META['pre'][1]) - day(META['pre'][0])).days + 1, (day(META['rec'][1]) - day(META['rec'][0])).days + 1]
TOP, SMALL = 20, 5
LAB = META.get('labels') or ['First period', 'Last period']
SHORT = {g['name']: g['short'] for g in META.get('groups', [])}


def full(p, k):
    """whole period: posts (incl. spreadsheet-only counts), reactions, posts that have reaction data"""
    w = {'fb': ('wfp', 'wfr', 'fbx'), 'ig': ('wip', 'wir', 'igx'), 'yt': ('wyp', 'wyr', 'ytx'), 'x': ('wxp', 'wxr', 'xx'), 'li': ('wlp', 'wlr', 'lix'), 'tt': ('wtp', 'wtr', 'ttx')}[k]
    q = sum(p.get(w[0]) or [])
    return q + (p.get(w[2]) or 0 if w[2] else 0), sum(p.get(w[1]) or []), q

def comp_rank(values):
    """competition ranking: ties share a rank (1, 2, 2, 4); 0 posts = no rank"""
    order = sorted((v for v in values if v > 0), reverse=True)
    first = {}
    for i, v in enumerate(order): first.setdefault(v, i + 1)
    return [first.get(v) if v > 0 else None for v in values]

for p in PEOPLE:
    p['_full'] = {k: full(p, k) for k, _ in PL}
    p['_posts'] = sum(v[0] for v in p['_full'].values()); p['_r'] = sum(v[1] for v in p['_full'].values()); p['_q'] = sum(v[2] for v in p['_full'].values())
    p['_pre'], p['_rec'] = sum(p['pw'][0]), sum(p['pw'][1])
for j, key in ((0, '_rank_pre'), (1, '_rank_rec')):
    for p, r in zip(PEOPLE, comp_rank([sum(p['pw'][j]) for p in PEOPLE])): p[key] = r
for p, r in zip(PEOPLE, comp_rank([p['_posts'] for p in PEOPLE])): p['_rank_full'] = r

br = lambda p: p.get('br') or {}
per_week = lambda n, j: round(n / DAYS[j] * 7, 1)
def change(p):
    a, b = per_week(p['_pre'], 0), per_week(p['_rec'], 1)
    return round(b / a - 1, 3) if a else None

MEMBER_COLS = [   # same short set as the website's Data export download
    ('Name', 24, lambda p: p['n']), ('Name (own script)', 16, lambda p: p.get('ln') or None), ('MEP ID', 9, lambda p: p.get('mep') or None),
    ('Political group', 34, lambda p: p.get('party') or None), ('National party', 26, lambda p: p.get('np') or None),
    ('Member state', 14, lambda p: p.get('ms')), ('Constituency', 16, lambda p: p.get('con') or None),
    ('Committees', 30, lambda p: ', '.join(c.get('ab') or c['en'] for c in p.get('cm') or []) or None),
    ('Leadership post', 30, lambda p: (br(p).get('posts') or [None])[0]), ('Background', 60, lambda p: br(p).get('career') or None),
    ('Posts, whole period', 12, lambda p: p['_posts']), ('Rank, whole period', 9, lambda p: p['_rank_full']),
    ('Reactions per post, whole period', 12, lambda p: round(p['_r'] / p['_q']) if p['_q'] else None),
    (f'Posts, {LAB[0].lower()}', 12, lambda p: p['_pre']), (f'Rank, {LAB[0].lower()}', 9, lambda p: p['_rank_pre']),
    (f'Posts, {LAB[1].lower()}', 12, lambda p: p['_rec']), (f'Rank, {LAB[1].lower()}', 9, lambda p: p['_rank_rec']),
    ('Change in posts per week', 11, change),
    ('Facebook', 30, lambda p: p.get('fbu')), ('Instagram', 30, lambda p: p.get('igu')), ('X', 30, lambda p: p.get('xu')), ('YouTube', 30, lambda p: p.get('ytu')), ('LinkedIn', 30, lambda p: p.get('liu')), ('TikTok', 30, lambda p: p.get('ttu')),
    ('Website', 30, lambda p: ' '.join(u for l, u in (p.get('lk') or []) if l.startswith(('Website', 'Blog'))) or None),
    ('Other links', 40, lambda p: ' | '.join(f'{l}: {u}' for l, u in (p.get('lk') or []) if not l.startswith(('Website', 'Blog'))) or None),
    ('EP profile', 30, lambda p: p.get('hp') or None),
]
PCT = {'Change in posts per week'}

HEAD = Font(bold=True, color='FFFFFF'); FILL = PatternFill('solid', fgColor='1D1C22')
def sheet(ws, cols, rows):
    ws.append([c[0] for c in cols])
    for c in ws[1]: c.font = HEAD; c.fill = FILL; c.alignment = Alignment(wrap_text=True, vertical='top')
    ws.row_dimensions[1].height = 42
    for r in rows: ws.append([f(r) for _, _, f in cols])
    for i, (name, width, _) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
        fmt = '0%' if name in PCT else '#,##0' if name not in ('Name', 'Name (own script)', 'MEP ID') else None
        for (cell,) in ws.iter_rows(min_row=2, min_col=i, max_col=i):
            if isinstance(cell.value, (int, float)) and fmt: cell.number_format = fmt
            if name == 'Background': cell.alignment = Alignment(wrap_text=False)
    ws.freeze_panes = 'B2'; ws.auto_filter.ref = ws.dimensions

wb = Workbook()
sheet(wb.active, MEMBER_COLS, sorted(PEOPLE, key=lambda p: -p['_posts'])); wb.active.title = 'MEPs'
TOP_COLS = lambda j: [('Rank', 6, lambda p: p['_rank_pre' if j == 0 else '_rank_rec']), ('Name', 24, lambda p: p['n']), ('Political group', 30, lambda p: p.get('party') or None),
    ('National party', 22, lambda p: p.get('np') or None), ('Member state', 14, lambda p: p.get('ms')),
    ('Posts', 9, lambda p: p['_pre' if j == 0 else '_rec']), ('Posts / week', 10, lambda p: per_week(p['_pre' if j == 0 else '_rec'], j)),
    *[(n, 7, (lambda i: lambda p: p['pw'][j][i])(i)) for i, (k, n) in enumerate(PL)],
    ('Rank in the other period', 12, lambda p: p['_rank_rec' if j == 0 else '_rank_pre']), ('Leadership post', 30, lambda p: (br(p).get('posts') or [None])[0]),
    ('Background', 60, lambda p: br(p).get('career'))]
for j, title in ((0, f"Top {TOP} · {LAB[0]}"[:31]), (1, f"Top {TOP} · {LAB[1]}"[:31])):
    key = '_rank_pre' if j == 0 else '_rank_rec'
    top = sorted([p for p in PEOPLE if p[key] and p[key] <= TOP], key=lambda p: (p[key], p['n']))   # ties at #20 are all kept
    sheet(wb.create_sheet(title), TOP_COLS(j), top)

parties = {}
for p in PEOPLE: parties.setdefault(p.get('party') or 'No political group in the data', []).append(p)
allposts = sum(p['_posts'] for p in PEOPLE)
prow = []
for party, v in parties.items():
    n, posts, r, q = len(v), sum(p['_posts'] for p in v), sum(p['_r'] for p in v), sum(p['_q'] for p in v)
    top = max(v, key=lambda p: p['_r'])
    prow.append({'party': party, 'short': SHORT.get(party, party), 'n': n, 'per': posts / n, 'ratio': (posts / allposts) / (n / len(PEOPLE)),
                 'active': sum(1 for p in v if p['_posts']) / n, 'rpp': r / q if q else None, 'rpm': r / n, 'med': statistics.median(p['_r'] for p in v),
                 'top': top['n'], 'topshare': top['_r'] / r if r else None,
                 'pre': sum(p['_pre'] for p in v) / n / DAYS[0] * 7, 'rec': sum(p['_rec'] for p in v) / n / DAYS[1] * 7})
PCT |= {'vs share of MEPs', 'MEPs who posted', "Top MEP's share", 'Change'}
PARTY_COLS = [('Political group', 40, lambda d: d['party']), ('Short', 10, lambda d: d['short']), ('MEPs', 7, lambda d: d['n']),
    ('Posts per MEP', 10, lambda d: round(d['per'])), ('vs share of MEPs', 9, lambda d: round(d['ratio'], 2)), ('MEPs who posted', 9, lambda d: d['active']),
    ('Reactions per post', 10, lambda d: round(d['rpp']) if d['rpp'] else None), ('Reactions per MEP', 12, lambda d: round(d['rpm'])),
    ('Median reactions per MEP', 12, lambda d: round(d['med'])), ('Top MEP', 24, lambda d: d['top']), ("Top MEP's share", 9, lambda d: d['topshare']),
    (f'{LAB[0]}: posts / MEP / week', 12, lambda d: round(d['pre'], 1)), (f'{LAB[1]}: posts / MEP / week', 12, lambda d: round(d['rec'], 1)),
    ('Change', 9, lambda d: d['rec'] / d['pre'] - 1 if d['pre'] else None), (f'Fewer than {SMALL} MEPs', 9, lambda d: 'yes' if d['n'] < SMALL else None)]
ws = wb.create_sheet('Groups'); sheet(ws, PARTY_COLS, sorted(prow, key=lambda d: (d['n'] < SMALL, -d['per'])))
for (c,) in ws.iter_rows(min_row=2, min_col=5, max_col=5): c.number_format = '0.00"×"'

about = wb.create_sheet('About')
for line in [
    ("European Parliament: MEPs' social media activity", ''),
    ('Whole period', f"{META['start']} – {META['end']}"),
    (LAB[0], f"{META['pre'][0]} – {META['pre'][1]} ({DAYS[0]} days)"),
    (LAB[1], f"{META['rec'][0]} – {META['rec'][1]} ({DAYS[1]} days)"),
    ('Posts', 'Facebook, Instagram and X posts plus YouTube videos. Whole-period posts include counts from the member sheet for accounts whose posts were not collected (no dates); the two periods do not.'),
    ('Rank', 'Competition ranking: tied MEPs share a rank, and a tie at #20 keeps everyone tied.'),
    ('Reactions per post', 'Uses only posts that have reaction data. Reactions are as collected on each platform (likes, reactions, …), so platforms are not directly comparable.'),
    ('vs share of MEPs', "1.37× = the group's share of all posts is 1.37 times its share of the MEPs in the data."),
    ('Shared pages', 'Facebook pages used by several MEPs are not counted toward any one person.'),
    ('Generated', datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))]:
    about.append(list(line))
about['A1'].font = Font(bold=True, size=13); about.column_dimensions['A'].width = 20; about.column_dimensions['B'].width = 120
os.makedirs(os.path.dirname(OUT_XLSX), exist_ok=True)
wb.save(OUT_XLSX)
print('wrote', OUT_XLSX, '|', len(PEOPLE), 'MEPs |', ', '.join(f'{ws.title} {ws.max_row - 1}' for ws in wb.worksheets[:4]), 'rows')
