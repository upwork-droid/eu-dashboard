// Trade-press name scanner (browser console). Open the outlet's home page, paste this file, then e.g.
//   __start({site:'vapingpost.com', kind:'wp', maxArt:10, delay:150, names:[[197607,'Pietro','Fiocchi',['"Pietro Fiocchi"']]]})
// kind 'wp' uses the WordPress search API; kind 'html' needs q:(term)=>searchUrl and linkRe:/article-url-pattern/.
// Poll window.__job for progress; results in __job.hits (tobacco word in article) and __job.nameOnly.
window.__N = s => (s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase().replace(/ς/g,'σ').replace(/[’'`]/g,"'").replace(/\s+/g,' ');
window.__TOB = /tobac|tabac|tabak|tabák|tabacco|tabaco|nicotin|nikotin|cigar|zigar|sigar|papieros|tyto[nń]|dohány|dohany|tutun|ţigar|țigar|tigar|snus|vap|e-cig|heated|iqos|καπν|τσιγαρ|νικοτ|acciz|akcyz|excise|accise|spotřební|jövedéki/i;
window.__sleep = ms => new Promise(r => setTimeout(r, ms));
// Name match: surname stem (accents removed, last 1-2 letters dropped for case endings) with first-name stem within 40 characters
window.__verify = function(text, first, last) {
  const t = __N(text); const F = __N(first).split(/[ -]/)[0], L = __N(last).split(/[ -]/)[0];
  const ls = L.length > 6 ? L.slice(0, L.length - 2) : (L.length > 4 ? L.slice(0, L.length - 1) : L);
  const fs = F.length > 4 ? F.slice(0, 4) : F; let i = -1;
  while ((i = t.indexOf(ls, i + 1)) >= 0) { if (i > 0 && /[a-zα-ω0-9]/.test(t[i - 1])) continue; if (t.slice(Math.max(0, i - 40), i + ls.length + 40).includes(fs)) return i; }
  return -1;
};
// Article text: the largest article/main/content block (navigation, sidebars, related posts removed)
window.__getArticle = async function(u) {
  const ah = await fetch(u, {credentials: 'include'}).then(r => r.text()); const ad = new DOMParser().parseFromString(ah, 'text/html');
  const title = ((ad.querySelector('meta[property="og:title"]') || {}).content || ad.title || '').trim();
  const pub = (ad.querySelector('meta[property="article:published_time"]') || {}).content || ''; const tt = ad.querySelector('time[datetime]');
  ad.querySelectorAll('script,style,noscript,nav,footer,aside,header,form,.related,.related-posts,.sidebar,#sidebar,.widget,.comments,#comments').forEach(e => e.remove());
  let el = null, best = 0;
  for (const c of ad.querySelectorAll('[itemprop=articleBody], .entry-content, .post-content, .article-content, .td-post-content, .article-body, .post-body, article, main')) { const n = (c.textContent || '').length; if (n > best) { best = n; el = c; } }
  let body = el && best >= 800 ? el.textContent : '';
  if (!body) body = ah.replace(/<[^>]+>/g, ' ').replace(/\\u([0-9a-fA-F]{4})/g, (m, h) => String.fromCharCode(parseInt(h, 16)));   // server-rendered JSON pages (2Firsts)
  const date = (pub || (tt && tt.getAttribute('datetime')) || (u.match(/\/(20\d\d)[\/-](\d\d)[\/-](\d\d)/) || []).slice(1).join('-') || '').slice(0, 10);
  return { body: body.replace(/\s+/g, ' '), title, date };
};
window.__start = async function(cfg) {
  const J = window.__job = { site: cfg.site, total: cfg.names.length, done: 0, queries: 0, checked: 0, hits: [], nameOnly: [], errs: [], urls: [], running: true };
  let baseline = new Set();
  if (cfg.kind === 'html') { const d = new DOMParser().parseFromString(await fetch(cfg.q('zzqxjvwk')).then(r => r.text()), 'text/html'); baseline = new Set([...d.querySelectorAll('a[href]')].map(a => a.href.split('#')[0])); }
  for (const [id, first, last, terms] of cfg.names) {
    const urls = new Map();
    for (const term of terms) {
      J.queries++;
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          if (cfg.kind === 'wp') { const js = await fetch('/wp-json/wp/v2/search?per_page=' + (cfg.maxArt || 15) + '&search=' + encodeURIComponent(term)).then(r => r.json()); (Array.isArray(js) ? js : []).forEach(x => x.url && urls.set(x.url, x.title)); }
          else { const d = new DOMParser().parseFromString(await fetch(cfg.q(term)).then(r => r.text()), 'text/html'); [...d.querySelectorAll('a[href]')].map(a => a.href.split('#')[0]).filter(u => !baseline.has(u) && cfg.linkRe.test(u)).slice(0, cfg.maxArt || 15).forEach(u => urls.set(u, '')); }
          break;
        } catch (e) { if (attempt === 2) J.errs.push(id + ' q ' + e); await __sleep(5000); }
      }
      await __sleep(cfg.delay || 150);
    }
    for (const u of urls.keys()) {
      J.checked++; J.urls.push([id, u]);
      try { const a = await __getArticle(u); const idx = __verify(a.body, first, last); if (idx < 0) continue;
            const ctx = a.body.slice(Math.max(0, idx - 300), idx + 400);
            const rec = { id, name: first + ' ' + last, u, title: a.title, date: a.date, tob: __TOB.test(a.body), tobNear: __TOB.test(ctx), ctx };
            (rec.tob ? J.hits : J.nameOnly).push(rec); } catch (e) { J.errs.push(id + ' a ' + e); }
      await __sleep(cfg.delay || 150);
    }
    J.done++;
  }
  J.running = false;
};
