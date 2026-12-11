"""Build the EU TPD dashboard: MEPs' social media activity on a map of the EU, plus their tobacco evidence.

Run:  python3 build_map.py        (from anywhere; an .xlsx member sheet needs `pip install openpyxl`)

Reads   config.json                                     settings: period, the two compared windows, file paths, labels
        ../1_social_media/meps.xlsx (or meps.csv)       one row per MEP (columns: README.md, "Input files")
        ../1_social_media/all_*_posts.csv / *_videos.csv one row per post or video, one file per platform
        ../3_tobacco_ties/                              evidence.csv, plenary_summaries.csv, web_profiles.csv,
                                                        searched.csv, networks.csv, group_survey.json (all optional)
        data/europe.geojson, photos/, template/head.html + template/tail.html
Writes  ../eu_tpd_dashboard.html      one self-contained file (open it in any browser)
        output/pub/                   published version: index.html (the app) + data.js (its data) + photos.js / photos.json
        output/people.json            the joined data (read by export_excel.py, export_bundle.py, export_for_chroma.py)

Only the member sheet is needed to show MEPs; with no sheet the build writes the empty dashboard (the template itself).
"""
import collections, csv, glob, datetime, json, os, re, base64, shutil, subprocess, unicodedata
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))     # 2_dashboard/
SRC = os.path.dirname(HERE)                           # project folder (EU_TPD_dashboard)
DATA = os.path.join(HERE, 'data')
OUT = os.path.join(HERE, 'output')
CFG = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
_FX = os.path.join(DATA, 'build_fixes.json')          # optional: corrections and page notes kept as data, not in the code
FIXES = json.load(open(_FX, encoding='utf-8')) if os.path.exists(_FX) else {}
TOB = os.path.join(SRC, CFG.get('tobacco_folder') or '3_tobacco_ties')
path = lambda rel: os.path.join(SRC, rel) if rel else ''


# ---------------------------------------------------------------- helpers
def norm(u):
    """one key per social account, whatever form the URL was written in"""
    if not u: return ''
    u = str(u).strip().lower().replace('http://', 'https://').replace('://m.', '://www.').replace('://facebook.com', '://www.facebook.com').replace('://instagram.com', '://www.instagram.com')
    u = re.sub(r'://(?:web|[a-z]{2}-[a-z]{2})\.facebook\.com', '://www.facebook.com', u)
    u = re.sub(r'://(?:[a-z]{2}\.)?linkedin\.com', '://www.linkedin.com', u)   # fi.linkedin.com, linkedin.com -> www.linkedin.com   # country / web subdomains (sk-sk.facebook.com)
    m = re.search(r'redirect_after_login=(?:%2f|/)([^&#]+)', u)   # X login-wall links: x.com/i/flow/login?redirect_after_login=%2FUser
    if m and re.match(r'https://(?:www\.)?(?:twitter|x)\.com/i/flow/login', u): return 'x:' + m.group(1)
    m = re.match(r'https://(?:www\.|mobile\.)?(?:twitter|x)\.com/@?([^/?#]+)', u)   # X: twitter.com/x.com, with or without @
    if m: return 'x:' + m.group(1)
    if 'profile.php' in u:
        m = re.search(r'id=(\d+)', u)
        return 'fbid:' + m.group(1) if m else u
    u = unquote(u).replace('://youtube.com', '://www.youtube.com').split('?')[0].split('#')[0].rstrip('/')
    m = re.match(r'(https://www\.linkedin\.com/(?:in|company)/[^/]+)', u)   # a page inside a LinkedIn profile (/overlay/…, /detail/…) -> the profile
    if m: u = m.group(1)
    for suffix in ('/videos', '/featured', '/streams', '/shorts', '/about', '/podcasts', '/playlists'):   # YouTube channel sub-pages
        if u.endswith(suffix): u = u[:-len(suffix)]
    return u

def num(v):
    if v in (None, ''): return None
    if isinstance(v, (int, float)): return int(v)
    s = re.sub(r'[^\d.]', '', str(v))
    return int(float(s)) if s and s != '.' else None

def fold(s):
    """lower case, no accents, no punctuation: for matching names and labels across files"""
    s = unicodedata.normalize('NFKD', str(s or '')).lower()
    s = ''.join(c for c in s if not unicodedata.combining(c))
    for a, b in (('ł', 'l'), ('ø', 'o'), ('ß', 'ss'), ('đ', 'd'), ('æ', 'ae'), ('œ', 'oe'), ('þ', 'th'), ('ı', 'i')): s = s.replace(a, b)
    return re.sub(r'[^0-9a-zα-ωа-я]+', ' ', s).strip()

def name_keys(n):
    f = fold(n)
    return {f, ' '.join(sorted(f.split()))} if f else set()   # "Maria GARCÍA LÓPEZ" = "García López, Maria"

def text(v):
    return re.sub(r'\s+', ' ', str(v)).strip() if v not in (None, '') else ''

def read_table(p):
    """rows of a .csv or the first sheet of an .xlsx, as dicts keyed by a normalised header ("Twitter / X URL" -> "twitter x url")"""
    if not p: return []
    if not os.path.exists(p):
        base, ext = os.path.splitext(p)
        p = next((base + e for e in ('.xlsx', '.csv') if e != ext and os.path.exists(base + e)), None)
        if not p: return []
    hk = lambda s: re.sub(r'[^a-z0-9]+', ' ', str(s or '').lower()).strip()
    if p.endswith('.xlsx'):
        import openpyxl
        rows = list(openpyxl.load_workbook(p, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True))
        if not rows: return []
        head = [hk(h) for h in rows[0]]
        return [dict(zip(head, r)) for r in rows[1:] if any(v not in (None, '') for v in r)]
    with open(p, encoding='utf-8-sig', newline='') as f:
        return [{hk(k): v for k, v in r.items()} for r in csv.DictReader(f)]

def col(r, *names):
    for n in names:
        if n in r and r[n] not in (None, ''): return r[n]
    return None


# ---------------------------------------------------------------- reference lists (European Parliament, 10th term)
GEO = json.load(open(os.path.join(DATA, 'europe.geojson'), encoding='utf-8'))
def _densify(ring, step=0.5):
    """add points along long edges: D3 draws each edge as a great-circle arc, which bulges on a flat (Mercator) map
    where the shapes were cut straight along a parallel or meridian (Russia at 75°N, Greenland at 30°W)"""
    out = []
    for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
        n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / step))
        out += [[x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n] for i in range(n)]
    return out + [ring[-1]]
for _f in GEO['features']:
    _g = _f['geometry']
    if _f['properties'].get('name') == 'Russia' and _g['type'] == 'MultiPolygon':   # the cut at 60°E left stray points at 30°W (Chukotka wraps round the globe): drop them
        _g['coordinates'] = [[[pt for pt in r if pt[0] > -29.99] for r in poly] for poly in _g['coordinates']]
        _g['coordinates'] = [poly for poly in _g['coordinates'] if len(poly[0]) >= 4 and max(pt[0] for pt in poly[0]) - min(pt[0] for pt in poly[0]) > 0]
    if _g['type'] == 'Polygon': _g['coordinates'] = [_densify(r) for r in _g['coordinates']]
    elif _g['type'] == 'MultiPolygon': _g['coordinates'] = [[_densify(r) for r in poly] for poly in _g['coordinates']]
MS = {}   # anything a sheet may write for a member state -> the map's English name
for f in GEO['features']:
    pr = f['properties']
    if not pr.get('eu'): continue
    for k in [pr['name'], pr['iso'], *pr['nat'].split(' · ')]: MS[fold(k)] = pr['name']
MS.update({fold(k): v for k, v in {'GR': 'Greece', 'Czech Republic': 'Czechia', 'The Netherlands': 'Netherlands', 'Slovak Republic': 'Slovakia'}.items()})

GROUPS = [   # full name, short label (charts), colour token, other ways the sheets may write it; order = seating, left to right
    ('The Left in the European Parliament (GUE/NGL)', 'The Left', '--g-left', ['the left', 'left', 'gue ngl', 'gue']),
    ('Progressive Alliance of Socialists and Democrats (S&D)', 'S&D', '--g-sd', ['s d', 'sd', 'socialists and democrats', 'progressive alliance of socialists and democrats']),
    ('Greens/European Free Alliance (Greens/EFA)', 'Greens/EFA', '--g-greens', ['greens efa', 'greens', 'verts ale', 'european free alliance']),
    ('Renew Europe', 'Renew', '--g-renew', ['renew', 'renew europe']),
    ("European People's Party (EPP)", 'EPP', '--g-epp', ['epp', 'european people s party', 'ppe']),
    ('European Conservatives and Reformists (ECR)', 'ECR', '--g-ecr', ['ecr', 'european conservatives and reformists']),
    ('Patriots for Europe (PfE)', 'PfE', '--g-pfe', ['pfe', 'patriots', 'patriots for europe']),
    ('Europe of Sovereign Nations (ESN)', 'ESN', '--g-esn', ['esn', 'europe of sovereign nations']),
    ('Non-attached Members (NI)', 'NI', '--g-ni', ['ni', 'non attached', 'non attached members', 'non inscrits']),
]
def group_of(v):
    f = fold(v)
    if not f: return ''
    for full, short, _, alias in GROUPS:
        if f in (fold(full), fold(short), *alias): return full
    for full, short, _, alias in GROUPS:
        if any(len(a) > 3 and a in f for a in alias): return full
    return text(v)

COMMITTEES = {'AFET': 'Foreign Affairs', 'DROI': 'Human Rights', 'SEDE': 'Security and Defence', 'DEVE': 'Development', 'INTA': 'International Trade',
              'BUDG': 'Budgets', 'CONT': 'Budgetary Control', 'ECON': 'Economic and Monetary Affairs', 'FISC': 'Tax Matters',
              'EMPL': 'Employment and Social Affairs', 'ENVI': 'Environment, Climate and Food Safety', 'SANT': 'Public Health',
              'ITRE': 'Industry, Research and Energy', 'IMCO': 'Internal Market and Consumer Protection', 'TRAN': 'Transport and Tourism',
              'REGI': 'Regional Development', 'AGRI': 'Agriculture and Rural Development', 'PECH': 'Fisheries', 'CULT': 'Culture and Education',
              'JURI': 'Legal Affairs', 'LIBE': 'Civil Liberties, Justice and Home Affairs', 'AFCO': 'Constitutional Affairs',
              'FEMM': "Women's Rights and Gender Equality", 'PETI': 'Petitions',
              'EUDS': 'European Democracy Shield (special)', 'HOUS': 'Housing Crisis (special)'}
COM_BY_NAME = {fold(v): k for k, v in COMMITTEES.items()}
def role_of(s):
    f = fold(s)
    if not f: return 'Member'
    if 'vice' in f and 'chair' in f: return 'Vice-Chair'
    if 'chair' in f: return 'Chair'
    if 'substitut' in f: return 'Substitute'
    if 'coordinator' in f: return 'Coordinator'
    if f in ('member', 'full member', 'm'): return 'Member'
    return text(s).capitalize()
def committees_of(cell):
    """"SANT (Chair); ENVI (Member); AGRI - Substitute" -> [{en, ab, role}]"""
    s = text(cell)
    if not s: return []
    parts = re.split(r'\s*[;\n|]\s*', s)
    if len(parts) == 1 and re.fullmatch(r'[A-Z]{4}(\s*\([^)]*\))?(\s*,\s*[A-Z]{4}(\s*\([^)]*\))?)+', s): parts = re.split(r'\s*,\s*', s)
    out = []
    for part in filter(None, parts):
        m = re.match(r'^([A-Za-z -]+):\s*([A-Z]{4})$', part)   # EP roster form: "Substitute: INTA"
        if m: part = f'{m.group(2)} ({m.group(1)})'
        m = re.match(r'^(.+?)\s*(?:\(([^)]*)\)|\s[-–:]\s*(.+))?$', part)
        name, role = (m.group(1), m.group(2) or m.group(3)) if m else (part, '')
        ab = name.strip().upper() if name.strip().upper() in COMMITTEES else COM_BY_NAME.get(fold(name), '')
        out.append({'en': COMMITTEES.get(ab, name.strip()), 'ab': ab, 'role': role_of(role)})
    return out

def level_of(posts):
    t = ' '.join(posts).lower()
    if not t: return None
    if re.search(r'quaestor|president of (the )?(european )?parliament', t): return 'EP Bureau'
    if 'group' in t and re.search(r'chair|president|leader|head|vice', t): return 'Group leadership'
    if 'chair' in t and re.search(r'committee|subcommittee|delegation', t): return 'Committee chair'
    return 'Other post'
def ep_posts(r):
    """leadership posts from the EP roster's own columns (1_social_media/All_MEPs/EU_Parliament_all_MEPs_enriched.csv),
    used when the sheet has no 'leadership post' column"""
    out = []
    for part in re.split(r'\s*;\s*', text(col(r, 'other parliamentary positions'))):
        m = re.match(r'^(.+?):\s*(.+)$', part)
        if not m: continue
        role, body = m.groups()
        if body == 'Quaestors': out.append('Quaestor')
        elif role != 'Member' and body != "Parliament's Bureau": out.append(f'{role} of the {body}')
    gr = text(col(r, 'political group role'))
    if gr and gr not in ('Member', 'Member of the Bureau'):
        g = group_of(col(r, 'political group'))
        out.append(f"{gr} of the {next((x[1] for x in GROUPS if x[0] == g), g)} group")
    for part in re.split(r'\s*;\s*', text(col(r, 'committee roles'))):
        m = re.match(r'^Chair:\s*([A-Z]{4})$', part)
        if m: out.append(f"Chair of the {COMMITTEES.get(m.group(1), m.group(1))} committee")
    return out
# other links from the EP roster, kept on each card (websites first): (column, label)
EXTRA_LINKS = [('website url', 'Website'), ('website url 2', 'Website (2)'), ('website url 3', 'Website (3)'), ('blog url', 'Blog'), ('linktree url', 'Linktree'),
               ('linkedin url 2', 'LinkedIn (2)'), ('bluesky url', 'Bluesky'), ('threads url', 'Threads'),
               ('mastodon url', 'Mastodon'), ('telegram url', 'Telegram'), ('whatsapp url', 'WhatsApp'), ('snapchat url', 'Snapchat'), ('signal url', 'Signal'),
               ('flickr url', 'Flickr'), ('dailymotion url', 'Dailymotion'), ('vimeo url', 'Vimeo'), ('pinterest url', 'Pinterest'), ('twitch url', 'Twitch'),
               ('academia url', 'Academia'), ('facebook url 2', 'Facebook (2)'), ('instagram url 2', 'Instagram (2)'), ('x url 2', 'X (2)'),
               ('youtube url 2', 'YouTube (2)'), ('other social url', 'Other'), ('website', 'Website')]
cv_lines = lambda v: [x.strip() for x in str(v or '').splitlines() if x.strip()]   # an EP CV section ("1998-2006 : ...", one entry per line) -> list
LEVELS = ['EP Bureau', 'Group leadership', 'Committee chair', 'Other post']

def lean_of(v):
    f = fold(v)
    if not f: return ''
    if 'mix' in f or 'both' in f: return 'mixed'
    if 'industry' in f: return 'industry-aligned'
    if 'control' in f or 'public health' in f: return 'tobacco-control'
    if 'neutral' in f or 'mention' in f: return 'neutral/mention'
    return 'unclear' if 'unclear' in f else text(v)
def strength_of(v): return 'strong' if 'strong' in fold(v) else 'some'


# ---------------------------------------------------------------- posts: one CSV per platform
PLAT = [('fb', 'Facebook'), ('ig', 'Instagram'), ('yt', 'YouTube'), ('x', 'X'), ('li', 'LinkedIn'), ('tt', 'TikTok')]
def post_rows(k):
    """in-period posts: (account key, day, reactions). A 'Fit in period' column, when present, must say Y."""
    p = path((CFG.get('posts') or {}).get(k))
    if not p or not os.path.exists(p): return [], set(), False
    rows, seen = [], set()
    with open(p, encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            key = norm(r.get('source_url'))
            seen.add(key)
            if 'Fit in period' in r and (r['Fit in period'] or '').strip().upper() != 'Y': continue
            try: day = datetime.date.fromisoformat((r.get('post_created_at_utc') or '')[:10])
            except ValueError: continue
            rows.append((key, day, float(r.get('reactions_total') or 0)))
    return rows, seen, True
POSTS, SEEN, HAVE = {}, {}, {}
for k, _ in PLAT: POSTS[k], SEEN[k], HAVE[k] = post_rows(k)

# the Commissioners' accounts (data/commissioners.csv; their posts are in the same post files since 9 Dec 2026): their rows are
# taken out of POSTS into CPOSTS, so the MEPs' period, weeks, windows and totals come from the MEPs' posts only (adding the
# Commissioners never moves an MEP's numbers), and the Commissioners get a period and timeline of their own (below)
COMM_KEYS = {k: {norm(r[c]) for r in read_table(os.path.join(DATA, 'commissioners.csv')) for c in (f'{u} url', f'{u} url 2') if r.get(c)}
             for k, u in (('fb', 'facebook'), ('ig', 'instagram'), ('yt', 'youtube'), ('x', 'x'), ('li', 'linkedin'), ('tt', 'tiktok'))}
# config.json "commissioner_posts": false (the default) leaves their posts out of the build: their cards show "Not yet collected" as
# before they were loaded, while the posts stay in the files (the user, 9 Dec 2026: the Commissioners go live later, on their own)
SHOW_COMM = (os.environ['COMMISSIONER_POSTS'] == '1') if os.environ.get('COMMISSIONER_POSTS') else bool(CFG.get('commissioner_posts'))
# (COMMISSIONER_POSTS=1 for one build only: hosting/commissioners_pod.sh builds its own image that way, then rebuilds without)
CPOSTS = {}
for k, _ in PLAT:
    CPOSTS[k] = [row for row in POSTS[k] if row[0] in COMM_KEYS[k]] if SHOW_COMM else []
    POSTS[k] = [row for row in POSTS[k] if row[0] not in COMM_KEYS[k]]
    if not SHOW_COMM:
        SEEN[k] = SEEN[k] - COMM_KEYS[k]
print("Commissioners' posts:", 'shown' if SHOW_COMM else 'left out (config.json commissioner_posts: false)')
T0 = datetime.date.fromisoformat(CFG.get('period_start') or '2026-01-01')
_last = max((d for rows in POSTS.values() for _, d, _ in rows if d >= T0), default=None)
END = datetime.date.fromisoformat(CFG['period_end']) if CFG.get('period_end') else (_last or max(datetime.date.today(), T0))
NW = (END - T0).days // 7 + 1                       # weekly buckets from period_start; the last bar ends at END
def windows_cfg():
    w = (CFG.get('windows') or []) + [{}, {}]
    a, b = w[0], w[1]
    d = lambda s, dflt: datetime.date.fromisoformat(s) if s else dflt
    pre = (d(a.get('from'), T0), d(a.get('to'), min(END, T0 + datetime.timedelta(days=90))))
    rec = (d(b.get('from'), max(T0, END - datetime.timedelta(days=91))), d(b.get('to'), END))
    return pre, rec, [a.get('label') or 'First 3 months', b.get('label') or 'Last 3 months']
PRE, REC, WLABELS = windows_cfg()

def aggregate(rows, t0, end, nw, pre, rec):
    """per account: [posts, reactions, weekly posts, weekly reactions] over t0..end, the two windows' [posts, reactions], the total"""
    d = collections.defaultdict(lambda: [0, 0.0, [0] * nw, [0] * nw]); w = collections.defaultdict(lambda: [[0, 0.0], [0, 0.0]]); tot = 0.0
    for key, day, v in rows:
        if day < t0 or day > end: continue
        i = min(nw - 1, (day - t0).days // 7)
        d[key][0] += 1; d[key][1] += v; d[key][2][i] += 1; d[key][3][i] += round(v); tot += v
        for j, (a, b) in enumerate((pre, rec)):
            if a <= day <= b: w[key][j][0] += 1; w[key][j][1] += v
    return d, w, tot
AGG, WIN, TOTAL = {}, {}, {}
for k, _ in PLAT:
    AGG[k], WIN[k], TOTAL[k] = aggregate(POSTS[k], T0, END, NW, PRE, REC)

# the Commissioners' own period and timeline (the user, 9 Dec 2026): config.json commissioner_period_start / _end, empty = the day of
# their first / last post in the files (so it follows each delivery); their own weeks and their own first / last 3 months
_cdays = [d for rows in CPOSTS.values() for _, d, _ in rows]
CT0 = datetime.date.fromisoformat(CFG['commissioner_period_start']) if CFG.get('commissioner_period_start') else (min(_cdays) if _cdays else T0)
CEND = datetime.date.fromisoformat(CFG['commissioner_period_end']) if CFG.get('commissioner_period_end') else (max(_cdays) if _cdays else END)
CNW = (CEND - CT0).days // 7 + 1
CPRE = (CT0, min(CEND, CT0 + datetime.timedelta(days=90)))
CREC = (max(CT0, CEND - datetime.timedelta(days=91)), CEND)
CAGG, CWIN = {}, {}
for k, _ in PLAT:
    CAGG[k], CWIN[k], _ = aggregate(CPOSTS[k], CT0, CEND, CNW, CPRE, CREC)


# ---------------------------------------------------------------- MEPs
SHEET = path(CFG.get('meps_sheet') or '1_social_media/meps.xlsx')
rows = read_table(SHEET)
if not rows: print(f'no member sheet at {SHEET} (or .csv): building the empty dashboard')

PHOTOS = os.path.join(HERE, 'photos'); os.makedirs(PHOTOS, exist_ok=True)
SMALL = os.path.join(PHOTOS, '_small')
def photo(mep, name, given):
    """photos/<MEP ID>.jpg (or <name>.jpg, or the sheet's photo file/URL) -> a small JPEG as a data URI.
    With download_ep_photos on, a missing photo is fetched once from the Parliament's site by MEP ID."""
    cands = [os.path.join(PHOTOS, f'{b}{e}') for b in filter(None, [str(mep or ''), fold(name).replace(' ', '_')]) for e in ('.jpg', '.jpeg', '.png', '.webp')]
    if given and not str(given).startswith('http'): cands.insert(0, os.path.join(PHOTOS, str(given)))
    raw = next((c for c in cands if os.path.exists(c) and os.path.getsize(c) > 1500), None)
    url = given if given and str(given).startswith('http') else (f'https://www.europarl.europa.eu/mepphoto/{mep}.jpg' if mep and CFG.get('download_ep_photos', True) else None)
    if not raw and url and mep:
        dst, miss = os.path.join(PHOTOS, f'{mep}.jpg'), os.path.join(PHOTOS, f'{mep}.none')
        if not os.path.exists(miss):
            subprocess.run(['curl', '-sfL', '--max-time', '15', '-o', dst, url], check=False, capture_output=True)
            if os.path.exists(dst) and os.path.getsize(dst) > 1500: raw = dst
            else:
                open(miss, 'w').close()
                if os.path.exists(dst): os.remove(dst)
    if not raw: return None
    os.makedirs(SMALL, exist_ok=True)
    out = os.path.join(SMALL, os.path.splitext(os.path.basename(raw))[0] + '.jpg')
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(raw):
        if shutil.which('sips'):   # macOS
            subprocess.run(['sips', '-s', 'format', 'jpeg', '-s', 'formatOptions', '72', '-Z', '160', raw, '--out', out], capture_output=True)
        else:
            try:
                from PIL import Image
                im = Image.open(raw).convert('RGB'); im.thumbnail((160, 160)); im.save(out, 'JPEG', quality=72)
            except Exception:
                if os.path.getsize(raw) < 80_000: shutil.copyfile(raw, out)
    return 'data:image/jpeg;base64,' + base64.b64encode(open(out, 'rb').read()).decode() if os.path.exists(out) else None

U2 = {'fb': 'facebook', 'ig': 'instagram', 'yt': 'youtube', 'x': 'x', 'li': 'linkedin', 'tt': 'tiktok'}
def agg_merge(d, ks):
    """posts, reactions and weekly series of several accounts of one MEP, added up"""
    rs = [d[x] for x in ks if x in d]
    if not rs: return None
    return [sum(g[0] for g in rs), sum(g[1] for g in rs), [sum(v) for v in zip(*(g[2] for g in rs))], [sum(v) for v in zip(*(g[3] for g in rs))]]
def lik(u):
    """LinkedIn link -> 'in/<name>' or 'company/<name>' (lower case, accents kept), to match the audience summary"""
    m = re.search(r'linkedin\.com/(in|company)/([^/?#]+)', unicodedata.normalize('NFC', unquote(str(u or ''))).strip().lower())
    return m and f'{m.group(1)}/{m.group(2)}'
def win_merge(d, ks):
    rs = [d[x] for x in ks if x in d] or [[[0, 0], [0, 0]]]
    return [[sum(g[j][0] for g in rs), sum(g[j][1] for g in rs)] for j in (0, 1)]
fbcount = collections.Counter(norm(col(r, 'facebook url', 'facebook')) for r in rows if col(r, 'facebook url', 'facebook'))
people, unknown_ms = [], collections.Counter()
for r in rows:
    name = text(col(r, 'full name', 'name', 'mep', 'mep name')) or text(f"{col(r, 'first name') or ''} {col(r, 'last name', 'surname') or ''}")
    if not name: continue
    mep = num(col(r, 'mep id', 'ep id', 'id'))
    ms_raw = text(col(r, 'member state', 'country'))
    ms = MS.get(fold(ms_raw))
    if ms_raw and not ms: unknown_ms[ms_raw] += 1
    urls = {'fb': col(r, 'facebook url', 'facebook'), 'ig': col(r, 'instagram url', 'instagram'),
            'yt': col(r, 'youtube url', 'youtube'), 'x': col(r, 'twitter x url', 'x url', 'twitter url', 'x', 'twitter'),
            'li': col(r, 'linkedin url', 'linkedin'), 'tt': col(r, 'tiktok url', 'tiktok')}
    keys = {k: norm(u) for k, u in urls.items()}
    # every account of the MEP on each platform: the main one plus a second one ("<platform> url 2"), counted together
    ks = {k: [x for x in dict.fromkeys([keys[k], norm(col(r, f'{U2[k]} url 2'))]) if x] for k, _ in PLAT}
    sheet_n = {'fb': num(col(r, 'count of fb posts', 'facebook posts')), 'ig': num(col(r, 'count of ig posts', 'instagram posts')),
               'yt': num(col(r, 'count of yt videos', 'youtube videos')), 'x': num(col(r, 'count of x posts', 'count if x posts', 'x posts')),
               'li': num(col(r, 'count of linkedin posts', 'linkedin posts')), 'tt': num(col(r, 'count of tiktok posts', 'tiktok posts'))}
    a = {k: agg_merge(AGG[k], ks[k]) for k, _ in PLAT}
    born, age = num(col(r, 'year of birth', 'birth year')) or num(str(col(r, 'date of birth') or '')[:4]), num(col(r, 'age'))
    posts = [text(x) for x in re.split(r'\s*;\s*', text(col(r, 'leadership post', 'post', 'posts'))) if text(x)] or ep_posts(r)
    lvl = text(col(r, 'post level', 'leadership level')) or level_of(posts)
    shared = keys['fb'] and fbcount[keys['fb']] > 1
    p = {'n': name, 'ln': text(col(r, 'name own script', 'name in own script', 'native name')), 'mep': mep or '',
         'ms': ms, 'np': text(col(r, 'national party', 'party')), 'party': group_of(col(r, 'ep group', 'political group', 'group')),
         'con': text(col(r, 'constituency')), 'gender': text(col(r, 'gender', 'sex')),
         'age': age or ((END.year - born) if born else None),
         'fbu': urls['fb'], 'igu': urls['ig'], 'xu': urls['x'], 'ytu': urls['yt'], 'liu': urls['li'], 'lif': num(col(r, 'linkedin followers')), 'ttu': urls['tt'], 'ttf': num(col(r, 'tiktok followers')),
         'fbf': num(col(r, 'facebook followers')), 'igf': num(col(r, 'instagram followers')),
         'xf': num(col(r, 'x followers', 'twitter x followers', 'twitter followers')), 'ytf': num(col(r, 'youtube subscribers', 'youtube followers')),
         'shared': ({'posts': a['fb'][0], 'r': round(a['fb'][1])} if a['fb'] else {'posts': 0, 'r': 0}) if shared else None,
         'cm': committees_of(col(r, 'committees', 'committee memberships', 'committee roles')),
         'br': {'level': lvl, 'posts': posts, 'career': text(col(r, 'background', 'bio', 'biography')) or '; '.join(cv_lines(col(r, 'professional career'))),
               'edu': '; '.join(cv_lines(col(r, 'education'))), 'past': cv_lines(col(r, 'political career')), 'terms': num(col(r, 'terms', 'ep terms', 'terms in ep'))},
         'hp': text(col(r, 'ep profile', 'profile url', 'ep profile url')) or (f'https://www.europarl.europa.eu/meps/en/{mep}' if mep else ''),
         'lk': [[lbl, text(r[c])] for c, lbl in EXTRA_LINKS if text(r.get(c))],
         'img': photo(mep, name, col(r, 'photo', 'photo url', 'photo file')),
         '_lik': [lik(u) for u in (urls['li'], col(r, 'linkedin url 2'))]}   # LinkedIn account keys, for the audience section (removed below)
    for k, w in (('fb', 'f'), ('ig', 'i'), ('yt', 'y'), ('x', 'x'), ('li', 'l'), ('tt', 't')):
        g = a[k] if not (k == 'fb' and shared) else None   # a page several MEPs share is not counted toward any of them
        p[f'{k}p'], p[f'{k}r'] = (g[0], round(g[1])) if g else (0, 0)
        p[f'w{w}p'], p[f'w{w}r'] = (g[2], g[3]) if g else ([], [])
        # posts counted in the sheet for an account the post files don't have (no dates or reactions: whole-period totals only)
        p[f'{k}x'] = (sheet_n[k] or 0) if keys[k] and not any(x in SEEN[k] for x in ks[k]) and not (k == 'fb' and shared) else 0
    # [first window, last window] x [FB, IG, YT, X]: posts (pw) and reactions (rw)
    p['pw'] = [[win_merge(WIN[k], ks[k])[j][0] if keys[k] and not (k == 'fb' and shared) else 0 for k, _ in PLAT] for j in (0, 1)]
    p['rw'] = [[round(win_merge(WIN[k], ks[k])[j][1]) if keys[k] and not (k == 'fb' and shared) else 0 for k, _ in PLAT] for j in (0, 1)]
    p['nc'] = [nm for k, nm in PLAT if keys[k] and not any(x in SEEN[k] for x in ks[k]) and not sheet_n[k]]   # listed, but no posts collected yet
    people.append(p)

BY_ID = {str(p['mep']): i for i, p in enumerate(people) if p['mep']}

# gender from the European Parliament's open data (1_social_media/mep_gender.py), where the member sheet has none (it was empty
# for all 719 MEPs, 30 Nov 2026); the sheet's own value always wins. Read by MAIA (members.gender), not shown on the page
_gender = 0
for r in read_table(path('1_social_media/mep_gender.csv')):
    i = BY_ID.get(str(num(col(r, 'mep id', 'id')) or ''))
    if i is not None and not people[i]['gender'] and text(col(r, 'gender')):
        people[i]['gender'] = text(col(r, 'gender')); _gender += 1
print('gender from the EP open data:', _gender)

# researched bios (optional): fill the background of MEPs with no CV on the EP site, with the sources used
_bios = 0
for r in read_table(path(CFG.get('bios_sheet') or '')):
    i = BY_ID.get(str(num(col(r, 'mep id', 'id')) or ''))
    if i is None: continue
    br = people[i]['br']
    br['sum'] = text(col(r, 'summary'))
    br['src'] = [u for u in re.split(r'\s*\|\s*', text(col(r, 'sources'))) if u.startswith('http')]
    br['conf'] = text(col(r, 'confidence'))
    if not (br['career'] or br.get('edu') or br.get('past')):
        br['career'] = text(col(r, 'professional career')); br['edu'] = text(col(r, 'education'))
        br['past'] = [x for x in re.split(r'\s*;\s*', text(col(r, 'political career'))) if x]
    _bios += 1
print('researched bios attached:', _bios)

# short bios in the Japan dashboard's style (one-sentence background, main education, key earlier posts, doctor flag),
# condensed from the EP CV or the researched bio above; these are what the cards show
_short = 0
for r in read_table(path(CFG.get('bios_short_sheet') or '')):
    i = BY_ID.get(str(num(col(r, 'mep id', 'id')) or ''))
    if i is None: continue
    br = people[i]['br']
    br['career'] = text(col(r, 'career')); br['edu'] = text(col(r, 'education'))
    br['past'] = [x for x in re.split(r'\s*\|\s*', text(col(r, 'previous posts'))) if x]
    br['dr'] = text(col(r, 'doctor'))
    xs = text(col(r, 'extra source'))
    if xs: br['src'] = (br.get('src') or []) + [xs]
    _short += 1
print('short bios:', _short, '| medical doctors:', sum(1 for p in people if p['br'].get('dr', '').startswith(('physician', 'dentist', 'veterinarian'))))
BY_NAME = collections.defaultdict(set)
for i, p in enumerate(people):
    for kk in name_keys(p['n']) | name_keys(p['ln']): BY_NAME[kk].add(i)
def who(r):
    """index of the MEP a row of an evidence file is about: by MEP ID, else by name"""
    mid = num(col(r, 'mep id', 'ep id', 'id'))
    if mid and str(mid) in BY_ID: return BY_ID[str(mid)]
    hits = set().union(*[BY_NAME.get(k, set()) for k in name_keys(col(r, 'name', 'mep', 'full name', 'mep name'))]) if col(r, 'name', 'mep', 'full name', 'mep name') else set()
    return next(iter(hits)) if len(hits) == 1 else None
def attach(fname, fn, label):
    rs = read_table(os.path.join(TOB, fname))
    if not rs: return
    miss = []
    for r in rs:
        i = who(r)
        if i is None: miss.append(text(col(r, 'name', 'mep', 'full name', 'mep id', 'id')) or '?'); continue
        fn(people[i], r)
    print(f'{label}: {len(rs) - len(miss)} rows matched', f'| not matched: {sorted(set(miss))}' if miss else '')


# ---------------------------------------------------------------- tobacco evidence (all optional, in ../3_tobacco_ties/)
for p in people: p['tb'] = []
def add_ev(p, r):
    lean = lean_of(col(r, 'leaning', 'lean', 'side'))
    if lean not in ('industry-aligned', 'tobacco-control', 'mixed'): return
    p['tb'].append({'lean': lean, 'st': strength_of(col(r, 'strength')), 'type': text(col(r, 'evidence type', 'type')) or 'Other',
                    'date': text(col(r, 'date')), 'what': text(col(r, 'what', 'evidence', 'description')), 'src': text(col(r, 'source', 'source url', 'url')),
                    'via': 'social' if fold(col(r, 'found via')).startswith('social') else 'public'})
attach('evidence.csv', add_ev, 'tobacco evidence')
def add_said(p, r):
    yrs = [text(col(r, 'first year')), text(col(r, 'last year'))]
    p['said'] = {'lean': lean_of(col(r, 'leaning', 'lean')) or 'neutral', 's': text(col(r, 'summary')), 'en': text(col(r, 'quote english', 'quote')),
                 'orig': text(col(r, 'quote original')), 'lang': text(col(r, 'quote language', 'language')), 'd': text(col(r, 'quote date', 'date')),
                 'url': text(col(r, 'source', 'source url', 'url')), 'n': num(col(r, 'speeches')) or 1, 'yrs': yrs if all(yrs) else []}
attach('plenary_summaries.csv', add_said, 'plenary summaries')
def add_web(p, r):
    p['web'] = {'lean': lean_of(col(r, 'leaning', 'lean')) or 'unclear', 's': text(col(r, 'summary')),
                'urls': [u for u in re.split(r'\s*[|\s]\s*', text(col(r, 'urls', 'sources', 'source'))) if u.startswith('http')][:3], 'n': num(col(r, 'hits')) or 0}
    p['srch'] = 1
attach('web_profiles.csv', add_web, 'web-search profiles')
attach('searched.csv', lambda p, r: p.__setitem__('srch', 1), 'searched MEPs')
# the rest of the verified record (3_tobacco_ties/scripts/to_dashboard.py): shown on the member view, not scored, not used for the colours
def add_extra(p, r):
    p.setdefault('tbx', []).append([text(col(r, 'kind')), text(col(r, 'leaning')), text(col(r, 'signal')), text(col(r, 'date'))[:10], text(col(r, 'capacity')),
                                    text(col(r, 'organisation')), text(col(r, 'what')), text(col(r, 'source')), text(col(r, 'link'))])
attach('record_extra.csv', add_extra, 'earlier / neutral / already-counted record')
def add_screen(p, r):
    p['scr'] = {k: text(col(r, c)) for k, c in (('tier', 'tier'), ('score', 'score'), ('rank', 'rank in country'), ('orgs', 'distinct industry orgs'),
                ('earlier', 'earlier record'), ('note', 'reviewer note'), ('ctx', 'national context'), ('cmt', 'committees'), ('fisc', 'fisc'), ('country', 'country'))}
attach('screen_meps.csv', add_screen, 'screen result per MEP')
# tobacco roll-call votes (HowTheyVote.eu, 4_votes/): each MEP's position on every tobacco vote of the term
TBVOTES = []
vf, mf = os.path.join(TOB, '4_votes', 'tobacco_votes_10th_term.csv'), os.path.join(TOB, '4_votes', 'member_votes_12_countries.csv')
if os.path.exists(vf) and os.path.exists(mf):
    vs = sorted(csv.DictReader(open(vf, encoding='utf-8-sig')), key=lambda v: (v['timestamp'][:10], v['is_main'] != 'True', v['timestamp']))
    vix = {v['id']: i for i, v in enumerate(vs)}
    TBVOTES = [[v['timestamp'][:10], v['display_title'], v['reference'], v['amendment_subject'] or v['description'], v['amendment_number'], v['is_main'] == 'True',
                v['result'], num(v['count_for']), num(v['count_against']), num(v['count_abstention']), f"https://howtheyvote.eu/votes/{v['id']}"] for v in vs]
    POS = {'FOR': 'F', 'AGAINST': 'A', 'ABSTENTION': 'X', 'DID_NOT_VOTE': '-'}
    nv = 0
    for r in csv.DictReader(open(mf, encoding='utf-8-sig')):
        i = BY_ID.get(str(r['member_id']))
        if i is None or r['vote_id'] not in vix: continue
        people[i].setdefault('tv', {})[vix[r['vote_id']]] = POS.get(r['position'], '?'); nv += 1
    for q in people:
        if 'tv' in q: q['tv'] = ''.join(q['tv'].get(j, ' ') for j in range(len(TBVOTES)))   # one letter per vote, in TBVOTES order
    print('tobacco votes:', len(TBVOTES), 'votes |', sum(1 for q in people if 'tv' in q), 'MEPs |', nv, 'positions')
SCREEN = {k: [[text(v) for v in r.values()] for r in read_table(os.path.join(TOB, f)) or []] for k, f in (('ent', 'screen_entities.csv'), ('chk', 'screen_checked.csv'), ('about', 'screen_about.csv'))}
attach('networks.csv', lambda p, r: p.__setitem__('cau', text(col(r, 'network', 'group', 'intergroup')) or 'listed'), 'tobacco-related networks')
TBQ = None
qj = os.path.join(TOB, 'group_survey.json')   # optional: answers of the political groups to a survey (README: "Input files")
if os.path.exists(qj): TBQ = json.load(open(qj, encoding='utf-8'))

# what commenters say: member comment cards (Tobacco page member view): attached after the Commissioners are read (below), in one
# call for the MEPs and the Commissioners, since attach() removes the card PDFs it didn't attach


# who engages on LinkedIn (optional): 1_social_media/make_linkedin_audience.py condenses the processed LinkedIn JSONs
LA = path(CFG.get('linkedin_audience') or '1_social_media/linkedin_audience_summary.json')
LA_N = 0
la_of = la_tob = None   # (set below when the summary exists; the Commissioners' cards use them too, 10 Dec 2026)
if os.path.exists(LA):
    acc = {a['key'].lower(): a for a in json.load(open(LA, encoding='utf-8'))['accounts'] if a.get('status') == 'completed' or a.get('posts')}   # a file whose AI step failed still has the collected posts and engagers
    def bare(n):   # "Dr. Jan-Niclas Gesenhues, MEP" -> "jan niclas gesenhues"
        f = fold(n).split(); 
        while f and f[0] in ('dr', 'prof', 'mep', 'mr', 'mrs', 'ms', 'ing', 'mag'): f = f[1:]
        while f and f[-1] in ('mep', 'phd', 'mba', 'md'): f = f[:-1]
        return ' '.join(f)
    mepby = {bare(p['n']): i for i, p in enumerate(people)}
    used = set()
    def la_hit(keys):
        """the summary's account for these LinkedIn account keys (the one with the most posts), or None"""
        hits = sorted((acc[k] for k in dict.fromkeys(keys) if k and k in acc), key=lambda a: -a['posts'])
        return hits[0] if hits else None
    def la_of(p, a, i=None):
        """the card's "LinkedIn: who engages" for member p (an MEP, people[i], or a Commissioner: i None) from account a"""
        m = lambda n: mepby.get(bare(n)) if mepby.get(bare(n)) != i else None
        me = bare(p['n'])   # the member's own replies on their posts are left out of the lists
        roles = {x[0]: x[1] for x in a['top'] + a['cmt'] if x[1]}   # commenters often come without a headline: borrow it from the same name
        who = lambda x: [x[0], (x[1] or roles.get(x[0], '')), x[2], x[3], x[4], x[5], x[6], x[7], m(x[0])]
        # everything the processed LinkedIn file holds, condensed (the card's "LinkedIn: who engages" section). Posts and reactions:
        # the dashboard's own counts (its LinkedIn export and the engager collection differ by a few posts), as the own-post cards
        return {'n': p['lip'], 'r': p['lir'], 'c': a['comments'], 'pe': a['people'], 'og': a['orgs'], 'pd': a['post_dates'],
                   'fe': a['fetched'], 'at': a['analysed_at'], 'mo': a['model'], 'rt': a['rtypes'], 'cap': a['capped'],
                   'tp': [[t[0], t[1], t[2], t[3]] for t in a['topics']], 'ua': a['unassigned'],
                   'tpo': [[x[0], (x[1] or ''), x[2], x[3], x[4], x[5]] for x in a['toppost'][:5]],
                   'sg': a['seg'], 'in': a['ind'], 'uc': a['uncl'], 'sm': a['sample'], 'us': a['usable'], 'ob': a['observed'],
                   'top': [who(x) for x in a['top'] if bare(x[0]) != me], 'cmt': [who(x) for x in a['cmt'] if bare(x[0]) != me],
                   'org': a['orgtop'], 'inf': [[x[0], x[1], x[2], x[3], x[4], x[5], m(x[0])] for x in a['inf'] if bare(x[0]) != me],
                   'meps': [[x[0], x[1], x[2], x[3], mepby.get(bare(x[0]))] for x in a['meps'] if bare(x[0]) != me],
                   'lim': a['limits'], 'rm': a['rank_method'], '_file': a['file'],
                   'st': None if a['status'] == 'completed' else [a['status'], a.get('stage'), a.get('translated')]}
    for i, p in enumerate(people):
        a = la_hit(p['_lik'])
        if not a: continue
        used.add(a['key'].lower()); LA_N += 1
        p['la'] = la_of(p, a, i)
    # tobacco on LinkedIn (1_social_media/linkedin_tobacco_scan.py, hand review in linkedin_tobacco_review.csv): industry and tobacco-control
    # people/organisations among the engagers (by their own headline), and the MEP's own posts that mention tobacco or nicotine
    TSD = path(CFG.get('linkedin_tobacco_scan') or '1_social_media/linkedin_tobacco_scan')
    TS = {unicodedata.normalize('NFC', os.path.basename(f)): json.load(open(f, encoding='utf-8')) for f in glob.glob(os.path.join(TSD, '*.json'))} if os.path.isdir(TSD) else {}
    tsn = 0
    def la_tob(q):
        """the LinkedIn tobacco scan's result on member q's card (q['la']['tob']); True when there is one"""
        t = TS.get(unicodedata.normalize('NFC', q['la'].pop('_file', '')).replace('_posts_data_processed.json', '.json'))
        if not t: return False
        rank = lambda x: (-(x[3] or 0), -((x[4] or 0) + (x[5] or 0)))
        q['la']['tob'] = {'ind': [[x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[8], x[9]] for x in sorted((x for x in t['industry_engagers'] if x[7] == 'ind'), key=rank)],
                          'ctl': [[x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[8], x[9]] for x in sorted((x for x in t['industry_engagers'] if x[7] == 'ctl'), key=rank)],
                          'posts': [[x[0], x[1], x[2]] for x in t['tobacco_posts']]}
        return True
    for q in people:
        if q.get('la') and la_tob(q): tsn += 1
    print('LinkedIn tobacco scan:', tsn, 'MEPs |', sum(1 for q in people if (q.get('la') or {}).get('tob', {}).get('ind')), 'with industry engagers |',
          sum(1 for q in people if (q.get('la') or {}).get('tob', {}).get('ctl')), 'with tobacco-control engagers |', sum(1 for q in people if (q.get('la') or {}).get('tob', {}).get('posts')), 'with tobacco posts')
    COMM_LI = {lik(r[c]) for r in read_table(os.path.join(DATA, 'commissioners.csv')) for c in ('linkedin_url', 'linkedin_url_2') if r.get(c)}
    print('LinkedIn audience:', LA_N, 'MEPs |', len(acc), 'accounts in the summary | not matched to an MEP:', sorted(set(acc) - used - COMM_LI) or 'none',
          '| Commissioners\' accounts:', len(set(acc) & COMM_LI))
for p in people: p.pop('_lik', None)

# what they post about on each platform with own-post deliveries (1_social_media/own_post_platforms.py: X, Facebook; topics by
# 5_member_analysis/post_topics/post_topics.py): the platform's card ('xa', 'fa', …), the LinkedIn card's shape without the engagers
# (the posts come without who reacted): topics, most-reacted posts, posts that mention tobacco
import sys; sys.path.insert(0, os.path.join(SRC, '1_social_media'))
from own_post_platforms import PLATFORMS as OWN_POSTS, topics_path
OWN_TOPICS = {}   # platform -> the topics file's members (the Commissioners' cards below take theirs from it too)
for plat, e in OWN_POSTS.items():
    f = path(CFG.get(f'{plat}_post_topics') or os.path.relpath(topics_path(SRC, plat), SRC))
    if not os.path.exists(f): continue
    pmeps, n = json.load(open(f, encoding='utf-8'))['meps'], 0
    OWN_TOPICS[plat] = pmeps
    for p in people:
        a = pmeps.get(str(p['mep'])) if p['mep'] else None
        if not a: continue
        # posts and reactions: the dashboard's own counts (its post file also has export posts a delivery lacks), so the card never
        # disagrees with the map; topics, words and comments from the delivered posts
        p[e['card']] = {'n': p[e['dash'] + 'p'], 'w': a['w'], 'r': p[e['dash'] + 'r'], 'c': a['c'], 'v': a['v'], 'pd': a['pd'], 'tp': a['tp'], 'ua': a['ua'],
                        'tpo': a['tpo'], 'tob': a['tob'], 'mo': a.get('model'), 'at': (a.get('updated') or '')[:10], 'acc': a.get('account')}
        n += 1
    print(f"{e['name']} posts card:", n, 'MEPs |', len(pmeps), 'MEPs in the topics file | not matched:', sorted(set(pmeps) - {str(p['mep']) for p in people})[:5] or 'none')


# ---------------------------------------------------------------- checks
print('MEPs', len(people), '| with a member state on the map', sum(1 for p in people if p['ms']),
      '| member states not recognised:', dict(unknown_ms) or 'none')
print('matched accounts:', ' · '.join(f"{nm} {sum(1 for p in people if p[k + 'p'])}" for k, nm in PLAT),
      '| post files found:', ', '.join(nm for k, nm in PLAT if HAVE[k]) or 'none')
print('reactions, people vs file (should match unless a page is shared):',
      ' · '.join(f"{nm} {sum(p[k + 'r'] for p in people):,} / {round(TOTAL[k]):,}" for k, nm in PLAT))
print('accounts listed but no posts collected:', sum(len(p['nc']) for p in people), 'on', sum(1 for p in people if p['nc']), 'MEPs',
      '| sheet-only counts:', sum(p['fbx'] + p['igx'] + p['ytx'] + p['xx'] for p in people))
print('shared Facebook pages (not counted):', [p['n'] for p in people if p['shared']] or 'none')
print('photos', sum(1 for p in people if p['img']), '| on committees', sum(1 for p in people if p['cm']),
      '| groups', dict(collections.Counter(p['party'] or '(none)' for p in people)))
print(f'period {T0} – {END} ({NW} weeks) | {WLABELS[0]}: {PRE[0]} – {PRE[1]} | {WLABELS[1]}: {REC[0]} – {REC[1]}')


# ---------------------------------------------------------------- commissioners (Map page, "Commissioners" switch)
# data/commissioners.csv: one row per member of the College (reference list, edit it when the College changes;
# the social account columns are optional and show as links on each card)
FAMILY = {'epp': '--g-epp', 's&d': '--g-sd', 'pes': '--g-sd', 'renew': '--g-renew', 'alde': '--g-renew', 'ecr': '--g-ecr', 'greens': '--g-greens', 'left': '--g-left'}
FAM_GROUP = {'--g-epp': 'EPP', '--g-sd': 'S&D', '--g-renew': 'Renew', '--g-ecr': 'ECR', '--g-greens': 'Greens/EFA', '--g-left': 'The Left'}
COMM = []
for r in read_table(os.path.join(DATA, 'commissioners.csv')):
    # the same record as an MEP's (so the card shows the same things), plus the Commission fields
    name, ms = text(col(r, 'name')), MS.get(fold(col(r, 'member state')))
    if not ms: print('commissioner with an unknown member state:', name); continue
    ep = text(col(r, 'european party'))
    colr = next((v for k, v in FAMILY.items() if fold(ep).startswith(fold(k))), '--g-ni')
    urls = {k: text(col(r, U2[k] + ' url')) for k, _ in PLAT}
    keys = {k: norm(u) for k, u in urls.items()}
    ks = {k: [x for x in dict.fromkeys([keys[k], norm(col(r, f'{U2[k]} url 2'))]) if x] for k, _ in PLAT}   # a second account, as for MEPs
    a = {k: agg_merge(CAGG[k], ks[k]) if ks[k] else None for k, _ in PLAT}   # on the Commissioners' own weeks (CT0 .. CEND)
    born = num(col(r, 'birth year'))
    role, pf = text(col(r, 'role')), text(col(r, 'portfolio'))
    c = {'n': name, 'ln': '', 'mep': '', 'ms': ms, 'np': text(col(r, 'national party')),
         'party': group_of(FAM_GROUP[colr]) if colr in FAM_GROUP else '', 'con': '', 'gender': text(col(r, 'gender')),
         'age': (END.year - born) if born else None,
         'fbu': urls['fb'], 'igu': urls['ig'], 'xu': urls['x'], 'ytu': urls['yt'], 'liu': urls['li'], 'ttu': urls['tt'], 'ttf': None,
         'fbf': None, 'igf': None, 'xf': None, 'ytf': None, 'lif': None, 'shared': None, 'cm': [],
         'br': {'level': 'European Commission', 'posts': [role if role in pf or role == 'President' else f'{role}, {pf}'],
                'career': text(col(r, 'background')), 'edu': text(col(r, 'education')),
                'past': [x for x in re.split(r'\s*\|\s*', text(col(r, 'previous posts'))) if x],
                'dr': text(col(r, 'doctor')), 'src': [u for u in [text(col(r, 'bio source'))] if u], 'srclbl': 'Wikipedia, read 17 Nov 2026'},
         'hp': text(col(r, 'commission page')),
         'lk': [[nm, text(col(r, k + ' url'))] for k, nm in (('bluesky', 'Bluesky'), ('threads', 'Threads'), ('other', 'Other')) if text(col(r, k + ' url'))],
         'img': photo(None, name, col(r, 'photo', 'photo file')),
         # Commission fields: map label, protocol order, role, portfolio, European party (and its colour), tobacco file, account source
         'com': 1, 'lab': text(col(r, 'label')) or name.split()[-1], 'o': num(col(r, 'order')) or 99, 'role': role, 'pf': pf,
         'ep': ep, 'col': colr, 'tob': text(col(r, 'tobacco file')), 'accsrc': text(col(r, 'accounts source'))}
    for k, w in (('fb', 'f'), ('ig', 'i'), ('yt', 'y'), ('x', 'x'), ('li', 'l'), ('tt', 't')):
        g = a[k]
        c[f'{k}p'], c[f'{k}r'] = (g[0], round(g[1])) if g else (0, 0)
        c[f'w{w}p'], c[f'w{w}r'] = (g[2], g[3]) if g else ([], [])
        c[f'{k}x'] = 0
    c['pw'] = [[win_merge(CWIN[k], ks[k])[j][0] if ks[k] else 0 for k, _ in PLAT] for j in (0, 1)]
    c['rw'] = [[round(win_merge(CWIN[k], ks[k])[j][1]) if ks[k] else 0 for k, _ in PLAT] for j in (0, 1)]
    c['nc'] = [nm for k, nm in PLAT if ks[k] and not any(x in SEEN[k] for x in ks[k])]   # account listed, posts not collected yet
    # what they post about, per platform (the Tobacco page's Commissioners switch): the MEPs' card, from the same topics files
    # (post_topics.py ran on their posts in add_posts.py); posts and reactions = their own period's counts, as on their map card.
    # Only when their posts are shown: a build without them carries no Commissioner post data at all
    cid = text(col(r, 'mep id'))
    c['_cid'] = cid   # (for the comment cards below; removed there)
    # LinkedIn: who engages (make_linkedin_audience.py, their delivery added 10 Dec 2026), the MEPs' section on their own period's counts
    la_a = la_hit([lik(urls['li']), lik(col(r, 'linkedin url 2'))]) if (SHOW_COMM and la_of) else None
    if la_a:
        c['la'] = la_of(c, la_a)
        la_tob(c)
        c['la'].pop('_file', None)
    for plat, e in OWN_POSTS.items():
        t = OWN_TOPICS.get(plat, {}).get(cid) if SHOW_COMM else None
        if t:
            c[e['card']] = {'n': c[e['dash'] + 'p'], 'w': t['w'], 'r': c[e['dash'] + 'r'], 'c': t['c'], 'v': t['v'], 'pd': t['pd'], 'tp': t['tp'], 'ua': t['ua'],
                            'tpo': t['tpo'], 'tob': t['tob'], 'mo': t.get('model'), 'at': (t.get('updated') or '')[:10], 'acc': t.get('account')}
    COMM.append(c)
COMM.sort(key=lambda c: c['o'])

# what commenters say: member comment cards (optional; Tobacco page member view), the MEPs' and, in a build with their posts, the
# Commissioners' (their comments went through the same steps, scripts/add_data.py, 10 Dec 2026)
try:
    import comment_cards
    comment_cards.attach(people, path(CFG.get('comment_cards_folder') or '5_member_analysis/clustering'), os.path.join(OUT, 'pub', 'cards'),
                         {c['_cid']: c for c in COMM} if SHOW_COMM else None)
except Exception as e:
    print('comment cards skipped:', e)
for c in COMM: c.pop('_cid', None)
print(f'commissioners: their period {CT0} – {CEND} ({CNW} weeks) | first 3 months {CPRE[0]} – {CPRE[1]} | last 3 months {CREC[0]} – {CREC[1]}')
print('commissioners', len(COMM), '| with posts in the post files:', sum(1 for c in COMM if any(c[k + 'p'] for k, _ in PLAT)),
      '| platform cards:', ', '.join(f"{e['name']} {sum(1 for c in COMM if e['card'] in c)}" for e in OWN_POSTS.values()), '| member states without one:', sorted({f['properties']['name'] for f in GEO['features'] if f['properties'].get('eu')} - {c['ms'] for c in COMM}) or 'none')


# ---------------------------------------------------------------- write
used = {p['party'] for p in people}
META = {'groups': [{'name': g[0], 'short': g[1], 'col': g[2]} for g in GROUPS] + [{'name': x, 'short': x, 'col': '--ink-3'} for x in sorted(used - {g[0] for g in GROUPS}) if x],
        'keyLevels': CFG.get('key_ring_levels') or ['EP Bureau', 'Group leadership'], 'levels': LEVELS, 'comm': COMM, 'commPosts': SHOW_COMM,
        'commPeriod': {'start': CT0.isoformat(), 'end': CEND.isoformat(), 'pre': [d.isoformat() for d in CPRE], 'rec': [d.isoformat() for d in CREC],
                       'labels': ['First 3 months', 'Last 3 months']},   # the Commissioners' own timeline (template: the Commissioners view)
        'noReact': [k for k, _ in PLAT if HAVE[k] and not any(v for _, _, v in POSTS[k])],
        'tbVotes': TBVOTES, 'screen': SCREEN,
        'ownPosts': [{'k': e['card'], 'name': e['name'], 'd': e['dash'], 'u': e['dash'] + 'u', 'note': e['note']} for e in OWN_POSTS.values()]}   # platforms whose post file has no reactions (X, TikTok: from the comment data)
WINJ = {'pre': [d.isoformat() for d in PRE], 'rec': [d.isoformat() for d in REC], 'labels': WLABELS}
tpl0 = open(os.path.join(HERE, 'template', 'head.html'), encoding='utf-8').read() + open(os.path.join(HERE, 'template', 'tail.html'), encoding='utf-8').read()
for k in ('brand', 'kicker', 'page_title'): tpl0 = tpl0.replace('{{' + k + '}}', CFG.get(k) or '')
for k, v in FIXES.get('template_notes', {}).items(): tpl0 = tpl0.replace('{{note:' + k + '}}', v)
tpl0 = re.sub(r'\{\{note:[^}]*\}\}', '', tpl0)
# MAIA's chat panel lives in its own folder (maia/maia-fe, next to this project; MAIA_FE=<folder> for another place): its three files go
# where the template has <!--__MAIA_PANEL__-->. Without them the page has no chat (the Ask tab stays hidden), as before the chatbot.
MAIA_FE = os.environ.get('MAIA_FE') or os.path.join(os.path.dirname(SRC), 'maia', 'maia-fe')
def maia_panel():
    d = os.path.join(MAIA_FE, 'panel')
    parts = [os.path.join(d, f) for f in ('panel.css', 'panel.html', 'panel.js')]
    if not all(os.path.exists(f) for f in parts):
        print('MAIA chat panel: not in', d, '- the page is built without the chat')
        return ''
    css, html, js = (open(f, encoding='utf-8').read() for f in parts)
    print('MAIA chat panel:', d)
    return f'<style>\n{css}</style>\n\n{html}\n<script>\n{js}</script>'
tpl0 = tpl0.replace('<!--__MAIA_PANEL__-->', maia_panel())
# ... and its nginx route (/api/ -> maia-be) goes into the hosting bundle, so the dashboard's image carries it (hosting/Dockerfile)
def maia_nginx():
    src, dst = os.path.join(MAIA_FE, 'nginx'), os.path.join(SRC, 'hosting', 'nginx', 'maia')
    files = ['maia-api.conf.template', '06-maia.envsh']
    if not all(os.path.exists(os.path.join(src, f)) for f in files):
        print('MAIA nginx route: not in', src, '- the image is built without the chat route')
        return
    os.makedirs(dst, exist_ok=True)
    for f in files:
        shutil.copy2(os.path.join(src, f), os.path.join(dst, f))
    print('MAIA nginx route:', src, '->', dst)
maia_nginx()
tpl = tpl0.replace('/*__START__*/"2026-01-01"', json.dumps(T0.isoformat())).replace('/*__END__*/"2026-12-31"', json.dumps(END.isoformat())) \
          .replace('/*__TBQ__*/null', json.dumps(TBQ, ensure_ascii=False)).replace('/*__WIN__*/null', json.dumps(WINJ, ensure_ascii=False)) \
          .replace('/*__META__*/null', json.dumps(META, ensure_ascii=False))
html = tpl.replace('/*__DATA__*/null', json.dumps(people, ensure_ascii=False, separators=(',', ':'))) \
          .replace('/*__GEO__*/null', json.dumps(GEO, ensure_ascii=False, separators=(',', ':')))
single = os.path.join(SRC, CFG.get('output_file') or 'eu_tpd_dashboard.html')
open(single, 'w', encoding='utf-8').write(html.replace('/*__CARDBASE__*/"cards/"', json.dumps('2_dashboard/output/pub/cards/')))

# published build: the app (index.html) and its data (data.js) are separate files, so the data can be replaced without touching
# the app; photos go in a side file (photos.js, which also loads when index.html is opened from disk, else photos.json)
os.makedirs(os.path.join(OUT, 'pub'), exist_ok=True)
photos = {i: p['img'] for i, p in enumerate(people) if p['img']}
lite = [{**p, 'img': None} for p in people]
json.dump(photos, open(os.path.join(OUT, 'pub', 'photos.json'), 'w'), separators=(',', ':'))
with open(os.path.join(OUT, 'pub', 'photos.js'), 'w') as f:
    f.write('window.DASH_PHOTOS = '); json.dump(photos, f, separators=(',', ':')); f.write(';\n')
json.dump({'meta': {'start': T0.isoformat(), 'end': END.isoformat(), **WINJ, 'groups': META['groups']}, 'people': lite},
          open(os.path.join(OUT, 'people.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
D3 = '<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js"></script>'
dash = {'people': lite, 'geo': GEO, 'start': T0.isoformat(), 'end': END.isoformat(), 'tbq': TBQ, 'win': WINJ, 'meta': META}
with open(os.path.join(OUT, 'pub', 'data.js'), 'w', encoding='utf-8') as f:
    f.write(f'// EU TPD dashboard data, built {datetime.datetime.now():%Y-%m-%d %H:%M}\nwindow.DASH = ')
    json.dump(dash, f, ensure_ascii=False, separators=(',', ':')); f.write(';\n')
app = tpl0.replace('/*__DATA__*/null', 'window.DASH.people').replace('/*__GEO__*/null', 'window.DASH.geo') \
          .replace('/*__START__*/"2026-01-01"', 'window.DASH.start').replace('/*__END__*/"2026-12-31"', 'window.DASH.end') \
          .replace('/*__TBQ__*/null', 'window.DASH.tbq').replace('/*__WIN__*/null', 'window.DASH.win').replace('/*__META__*/null', 'window.DASH.meta') \
          .replace(D3, '<script src="data.js"></script>\n<script>if (!window.DASH) document.write(\'<p style="padding:24px">The dashboard data (data.js) did not load. Please reload the page.</p>\');</script>\n' + D3)
open(os.path.join(OUT, 'pub', 'index.html'), 'w', encoding='utf-8').write(app)
print('html size', len(html) // 1024, 'KB ->', single)

# keep the hosting bundle (../hosting: site, data tables, Chroma export) in step with the dashboard
try:
    import export_bundle; export_bundle.main()
except Exception as e:
    print('hosting bundle skipped:', e)
