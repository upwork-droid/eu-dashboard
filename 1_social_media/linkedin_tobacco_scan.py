"""Scan the processed LinkedIn JSONs for tobacco: the MEP's own posts that mention tobacco/nicotine, and
people/organisations from the tobacco and nicotine industry who reacted to or commented on the MEP's posts
(matched on their LinkedIn name or headline). One result file per account in linkedin_tobacco_scan/; leads to check, not evidence yet."""
import json, os, sys, glob, re, time, unicodedata
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'deliveries', 'Linkedin_processed_data')
OUT = os.path.join(HERE, 'linkedin_tobacco_scan'); BUDGET = float(os.environ.get('BUDGET', 1e9))
TOPIC = re.compile(r'\b(tobacco|tabac\w*|tabak\w*|tabacc\w*|tytoń|tytoni\w*|tutun\w*|dohány\w*|καπν\w*|nicotin\w*|nikotin\w*|vape|vaping|e-?cig\w*|cigarett\w*|zigarett\w*|sigarett\w*|papieros\w*|snus|nicotine pouch\w*|heated tobacco|smoke-?free|harm reduction|TPD|TTD)\b', re.I)
# employers / affiliations named in a LinkedIn headline, in order (first match wins). Health side first, so "tobacco control" is not read as industry.
ORGS = [
  ('ind', 'Tobacco industry front group', r'tabakfreien genuss'),
  ('ctl', 'Tobacco-control / health group', r'smoke ?free partnership|tobacco[- ]control|contre[- ]feu|alliance contre le tabac|cancer leagues?|ligue (?:nationale )?contre le cancer|krebshilfe|krebsgesellschaft|european network for smoking|action on smoking|sans tabac|stop tabac|free from nicotine|nicotine[- ]free|big tobacco|impact unfiltered|endgame desk|tobacco lobby|tobacco[- ]free (?:kids|initiative|europe|generation|future)|tabakfrei|rauchfrei|smokefree|\bFCTC\b'),
  ('ind', 'Philip Morris International', r'philip\s*morris|\bIQOS\b|\bPMI\b(?=[^|]{0,80}(?:tobacco|nicotine|smoke-?free|iqos|zyn))'),
  ('ind', 'British American Tobacco', r'british american tobacco|\bBAT\b(?=[^|]{0,60}(?:tobacco|nicotine|vuse|velo|scandinavia|italia|germany|france|polska|hellas|españa|espana|portugal|romania|hungary|czech|plc|group|EU affairs|europe))|\b(?:at|@)\s*BAT\b(?!\s*&)'),
  ('ind', 'Japan Tobacco International', r'japan tobacco|\bJTI\b(?![- ]?(?:certific|practitioner))|JT International'),
  ('ind', 'Imperial Brands', r'imperial brands|imperial tobacco|\baltadis\b'),
  ('ind', 'Swedish Match', r'swedish match'),
  ('ind', 'Scandinavian Tobacco Group', r'scandinavian tobacco'),
  ('ind', 'Other tobacco / nicotine company', r'\breemtsma\b|\blogista\b|juul labs|\bhaypp\b|tabaqueira|papastratos|karelia tobacco|sigaro toscano|\bnjoy\b|nicoventures|\bvuse\b|\bvelo\b(?=[^|]{0,40}nicotine)'),
  ('ind', 'Tobacco / nicotine trade association', r'tobacco europe|\bCECCM\b|smoking tobacco association|cigar manufacturers|nordic nicotine|independent european vape|vape alliance|vapers.? alliance|\bBVTE\b|bündnis für tabak|\bunitab\b|buralistes|tabaccai|estanqueros|france vapotage|vaping (?:industry|association)'),
  ('ind', 'Lobbying firm with a tobacco client', r'must\s*&\s*partners|eupportunity'),
  ('ind', 'Front / consumer group (vaping, anti-tax)', r'consumer choice cent(?:er|re)|we are innovation|taxpayers protection alliance|taxpayers association of europe|considerate pouches'),
  ('ind', 'Other tobacco / nicotine work (by headline)', r'\btobacco\b|\btabac\b|\btabak\b|\btabacco\b|\btabaco\b|\bnicotine\b|\bnikotin\b|\bcigar(?:ette)?s?\b|\bsnus\b|\bvap(?:e|ing)\b'),
]
ORGS = [(side, label, re.compile(rx, re.I)) for side, label, rx in ORGS]
# hand review (linkedin_tobacco_review.csv): name -> none (drop) / ind / ctl, with a note; edit it to correct a match
import csv
REVIEW = {r['name']: r for r in csv.DictReader(open(os.path.join(HERE, 'linkedin_tobacco_review.csv'), encoding='utf-8-sig'))} if os.path.exists(os.path.join(HERE, 'linkedin_tobacco_review.csv')) else {}
def org_of(text):
    for side, label, rx in ORGS:
        m = rx.search(text)
        if m: return side, label, m.group(0)
    return None
t0 = time.time(); done = left = 0
REVIEW_T = os.path.getmtime(os.path.join(HERE, 'linkedin_tobacco_review.csv')) if REVIEW else 0   # redo all when the review changes
for f in sorted(glob.glob(os.path.join(SRC, '*_posts_data_processed.json'))):
    if os.path.basename(f).startswith('.'): continue
    out = os.path.join(OUT, unicodedata.normalize('NFC', os.path.basename(f)).replace('_posts_data_processed.json', '.json'))
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(f) and json.load(open(out, encoding='utf-8')).get('v') == 3 and os.path.getmtime(out) >= REVIEW_T: continue
    if time.time() - t0 > BUDGET: left += 1; continue
    d = json.load(open(f, encoding='utf-8')); sd = d.get('source_data') or {}
    posts = []
    for i, p in enumerate(d.get('posts') or []):
        t = p.get('text_en') or p.get('text_original') or ''
        m = TOPIC.findall(t) + TOPIC.findall(p.get('text_original') or '')
        if m: posts.append([p.get('post_url'), sorted({x.lower() for x in m}), t[:600]])
    ind = []
    for a in d.get('audience') or []:
        bio = ' | '.join(a.get('bio_role_descriptions') or [])
        txt = bio if a.get('actor_type') == 'person' else (a.get('name') or '') + ' | ' + bio   # a person's name is not an employer (e.g. the surname Juul)
        o = org_of(txt); rv = REVIEW.get(a.get('name') or '')
        if rv: o = None if rv['decision'] == 'none' else (rv['decision'], 'Tobacco-control / health group' if rv['decision'] == 'ctl' else (o or ('', 'Tobacco / nicotine industry', ''))[1], 'reviewed: ' + rv['note'])
        if o: ind.append([a.get('name'), bio[:240], a.get('actor_type'), a.get('distinct_engaged_posts'), a.get('reaction_count'), a.get('comment_count'), a.get('profile_url'), o[0], o[1], o[2]])
    json.dump({'file': os.path.basename(f), 'posts': len(d.get('posts') or []), 'tobacco_posts': posts, 'industry_engagers': ind, 'v': 3}, open(out, 'w', encoding='utf-8'), ensure_ascii=False); done += 1
R = [json.load(open(p, encoding='utf-8')) for p in glob.glob(os.path.join(OUT, '*.json'))]
print(f'scanned now {done} | left {left} | accounts {len(R)} | with tobacco posts {sum(1 for r in R if r["tobacco_posts"])} ({sum(len(r["tobacco_posts"]) for r in R)} posts) | with industry engagers {sum(1 for r in R if r["industry_engagers"])} ({sum(len(r["industry_engagers"]) for r in R)} people/orgs)')
