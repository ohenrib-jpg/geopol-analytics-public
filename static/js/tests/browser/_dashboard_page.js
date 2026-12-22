// Banc commun des contrôles en navigateur : la VRAIE page /dashboard (gabarit templates/dashboard_analyses.html rendu par
// Jinja, fichiers statiques du dépôt) dans Chromium, API simulées par `api(pathname, search)` -> objet JSON ou undefined
// (réponse {} par défaut). Exige Playwright, python3 + jinja2 et l'accès à jsdelivr (Chart.js). Les réponses simulées
// sont fabriquées par chaque contrôle : elles prouvent la logique d'affichage, pas les données de production.
const { execFileSync } = require('child_process');
const fs = require('fs'), path = require('path');

const ROOT = path.resolve(__dirname, '../../../..');
const PY = `
import jinja2, sys
env = jinja2.Environment(loader=jinja2.FileSystemLoader(sys.argv[1] + '/templates'), autoescape=False)
class Any(dict):
    def __getattr__(self, k): return ''
env.globals.update(url_for=lambda e, **kw: '/static/' + kw['filename'] if e == 'static' else '/' + e,
    request=Any(path='/dashboard', endpoint='dashboard'), session=Any(), g=Any(), current_user=Any(),
    get_flashed_messages=lambda *a, **k: [], csrf_token=lambda: '', config=Any())
sys.stdout.write(env.get_template('dashboard_analyses.html').render(is_superadmin=False, user_authenticated=False))
`;
let _html = null;
const pageHtml = () => (_html = _html || execFileSync('python3', ['-c', PY, ROOT], { encoding: 'utf8', maxBuffer: 1 << 26 }));

async function openDashboard(browser, { width, height, api, lang = 'fr' }) {
  const page = await browser.newPage({ viewport: { width, height } });
  // Visiteur de retour : langue choisie et cookies refusés (sans quoi le bandeau de consentement, présent pour tout nouveau
  // visiteur, recouvre le bas de la page et intercepte les clics). Aucune mesure d'audience n'est chargée.
  await page.addInitScript(l => {
    try { localStorage.setItem('geopol_lang', l); localStorage.setItem('geopol_consent', JSON.stringify({ v: 1, analytics: false, ts: Date.now() })); }
    catch (e) { /* stockage indisponible */ }
  }, lang);
  page.errors = []; page.on('pageerror', e => page.errors.push(e.message));
  await page.route('**/*', route => {
    const u = new URL(route.request().url());
    if (u.hostname !== 'geopol.test') return route.continue().catch(() => route.abort());
    if (u.pathname === '/dashboard') return route.fulfill({ contentType: 'text/html', body: pageHtml() });
    if (u.pathname.startsWith('/static/')) { const f = path.join(ROOT, u.pathname); return fs.existsSync(f) ? route.fulfill({ path: f }) : route.fulfill({ status: 404, body: '' }); }
    const body = api(u.pathname, u.search);
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify(body === undefined ? {} : body) });
  });
  await page.goto('http://geopol.test/dashboard');
  return page;
}

function timelineRows(days = 30) {
  const rows = [];
  for (let i = days; i >= 1; i--) rows.push({ date: new Date(Date.now() - i * 864e5).toISOString().slice(0, 10), negative: 2000 + i * 7 % 300, neutral_negative: 2500, neutral_positive: 3000, positive: 1500 + i * 11 % 200, total: 9000 });
  return rows;
}

module.exports = { openDashboard, timelineRows, ROOT };
