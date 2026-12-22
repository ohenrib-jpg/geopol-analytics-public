// Contrôle en navigateur réel (Chromium) : sur la vraie page /dashboard, une valeur ABSENTE ne s'affiche jamais comme un
// zéro ou un « neutre » (REGLES_DU_PROJET.md « Vérité des données » 1 et 3) ; le rapport OMEGA n'est affiché qu'une fois ; les textes du
// bandeau et de la Console font au moins 10 px. Défauts 2, 3, 4, 6 de PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md.
// Hors de `node --test` : exige Playwright, python3 + jinja2, accès à jsdelivr.
//   Lancer :  node static/js/tests/browser/dashboard_absent_values.check.js
// Les réponses d'API sont FABRIQUÉES ici (champ absent / null / 0 réel) : ce contrôle prouve la logique d'affichage, pas
// les données du serveur. Contrôle des vraies valeurs, par exemple :
//   curl -s 'https://geopolanalytics.fr/oracle/events' | head -c 600 ; curl -s 'https://geopolanalytics.fr/api/articles?limit=5' | head -c 800
const { chromium } = require('playwright');
const { openDashboard, timelineRows } = require('./_dashboard_page');

const ART = (id, score, extra) => Object.assign({ id, title: 'Titre ' + id, source: 'Source ' + id, pub_date: new Date().toISOString(), sentiment_score: score }, extra);
const API = {
  '/oracle/events': { success: true, count: 2, events: [
    { type: 'sanctions_pressure', location: 'Taiwan', confidence: null, label: 'confiance absente' },
    { type: 'energy_crisis', location: 'Sahel', confidence: 0.4, label: 'confiance mesurée' }] },
  '/economic/api/markets/indices': { data: [
    { name: 'IndexSansVariation', symbol: 'SV', price: 100, change_percent: null },
    { name: 'IndexBaisse', symbol: 'IB', price: 50, change_percent: -1.2 }] },
  '/economic/api/markets/quote/': { success: true, price: 10, change_pct: null, currency: 'USD' },
  '/api/articles': { articles: [ART(1, null), ART(2, 0.0), ART(3, -0.5)] },
  '/flux-strategiques/api/materials': { materials: [
    { name: 'MatSansScore', score: null, score_class: null },
    { name: 'MatStatique', score: 40, score_class: 'static' },
    { name: 'MatCalculeZero', score: 0, score_class: 'computed', score_updated_at: '2026-10-25T08:00:00' }] },
  '/api/omega/situation': { risk_level: 'ÉLEVÉ', ds_agent_report: { report: 'BRIEF-OMEGA-UNIQUE', timestamp: new Date().toISOString() } },
  '/investo-meter/api/countries': { success: true, countries: [{ code: 'FR', name: 'France', risk: 80 }, { code: 'XX', name: 'Sans risque', risk: null }] },
  '/api/stats/timeline': { timeline: [] },
};
const api = (pathname, search) => {
  if (pathname.startsWith('/economic/api/markets/quote/')) return API['/economic/api/markets/quote/'];
  if (pathname === '/economic/api/markets/quotes') {      // un seul appel groupé : cours sans variation, relevé il y a 5 min
    const syms = decodeURIComponent((search || '').replace(/^\?symbols=/, '')).split(',');
    const quotes = {}; syms.forEach(x => { quotes[x.toUpperCase()] = { success: true, price: 10, change_pct: null, currency: 'USD', fetched_at: new Date(Date.now() - 5 * 60000).toISOString() }; });
    return { success: true, count: syms.length, quotes };
  }
  return API[pathname];
};

(async () => {
  const browser = await chromium.launch();
  const fails = [];
  const p = await openDashboard(browser, { width: 1366, height: 768, api });
  await p.waitForTimeout(3500);
  await p.waitForTimeout(500);
  const text = (sel) => p.$eval(sel, e => e.innerText).catch(() => null);

  const openTab = async (tab) => { if (!(await p.$eval('#console', e => e.getAttribute('aria-hidden') === 'false'))) await p.click('#console-toggle'); await p.click(`#console-tabs [data-tab="${tab}"]`); await p.waitForTimeout(1500); };

  // Oracle events de la Console : confiance absente -> n/d, jamais « 0% »
  await openTab('signals');
  for (const sel of ['#console-events']) {
    const t = await text(sel);
    if (t === null) { fails.push(`${sel} introuvable`); continue; }
    if (/(^|\s)0\s?%/.test(t)) fails.push(`${sel} : une confiance absente s'affiche « 0 % » : ${JSON.stringify(t)}`);
    if (!/n\/d/i.test(t)) fails.push(`${sel} : la confiance absente n'est pas marquée n/d : ${JSON.stringify(t)}`);
    if (!/0[.,]40/.test(t)) fails.push(`${sel} : la plausibilité mesurée (0,40) a disparu : ${JSON.stringify(t)}`);
    if (/\d\s?%/.test(t)) fails.push(`${sel} : un pourcentage de confiance est affiché (estimation de modèle, pas probabilité) : ${JSON.stringify(t)}`);
  }

  // Marchés de la Console : variation absente -> n/d, jamais « +0,00 % » ; par secteur (une requête par symbole) idem
  await openTab('markets');
  let t = await text('#console-markets');
  if (/0[.,]00\s?%/.test(t)) fails.push(`#console-markets : variation absente affichée 0,00 % : ${JSON.stringify(t)}`);
  if (!/n\/d/i.test(t)) fails.push(`#console-markets : variation absente non marquée n/d : ${JSON.stringify(t)}`);
  await p.click('#console-market-chips [data-chip="ÉNERGIE"]');
  await p.waitForTimeout(1500);
  t = await text('#console-markets');
  if (/0[.,]00\s?%/.test(t)) fails.push(`#console-markets (secteur) : variation absente affichée 0,00 % : ${JSON.stringify(t)}`);
  if (!/n\/d/i.test(t)) fails.push(`#console-markets (secteur) : variation absente non marquée n/d : ${JSON.stringify(t)}`);

  // Flux stratégiques : score absent -> n/d ; statique marqué ; zéro calculé = vraie mesure
  await openTab('flux');
  const flux = await p.$$eval('#console-flux .cf-row', rows => rows.map(r => ({ text: r.innerText.replace(/\s+/g, ' ').trim(), html: r.innerHTML })));
  const row = (name) => flux.find(r => r.text.includes(name)) || { text: '', html: '' };
  if (!/n\/d/i.test(row('MatSansScore').text) || /\b0\b/.test(row('MatSansScore').text.replace('MatSansScore', ''))) fails.push(`#console-flux : score absent mal affiché : ${JSON.stringify(row('MatSansScore').text)}`);
  if (!/stat/i.test(row('MatStatique').text + row('MatStatique').html.replace(/<[^>]*>/g, ' ') + (row('MatStatique').html.match(/title="[^"]*"/g) || []).join(' '))) fails.push(`#console-flux : un score statique n'est pas marqué comme tel : ${JSON.stringify(row('MatStatique').text)}`);
  if (!/\b0\b/.test(row('MatCalculeZero').text)) fails.push(`#console-flux : un zéro calculé (vraie mesure) a disparu : ${JSON.stringify(row('MatCalculeZero').text)}`);

  // RSS : un article sans score n'est ni « neutre » ni « 0,00 »
  await openTab('news');
  const rssDots = await p.$$eval('#console-news .cn-row', rows => rows.map(r => ({ label: r.querySelector('.cn-pol').innerText, title: r.querySelector('.cn-pol').getAttribute('title') || '' })));
  if (!/n\/d/i.test(rssDots[0] ? rssDots[0].label : '')) fails.push(`#console-news : l'article sans score n'est pas marqué n/d : ${JSON.stringify(rssDots)}`);
  if (rssDots[1] && !/^NEUTRE|N−|N-/i.test(rssDots[1].label)) fails.push(`#console-news : le vrai zéro (0.0) doit rester un neutre classé : ${JSON.stringify(rssDots)}`);
  t = await text('#rss-articles-list');
  if (/0[.,]00/.test((t || '').split('\n').slice(0, 3).join(' ')) && !/n\/d/i.test(t)) fails.push(`#rss-articles-list : score absent affiché 0,00 : ${JSON.stringify(t)}`);
  if (!/n\/d/i.test(t || '')) fails.push(`#rss-articles-list : score absent non marqué n/d : ${JSON.stringify(t)}`);
  const total = await text('#ra-total');
  if (total !== '2') fails.push(`#ra-total : 3 articles dont 1 sans score doivent donner 2 articles classés, pas ${JSON.stringify(total)}`);

  // Investo-meter : moyenne des risques sur les pays CONNUS seulement (80 et absent -> 80, pas 40)
  t = await text('#inv-w-risk');
  if (!/^\s*80\s*\/\s*100/.test(t || '')) fails.push(`#inv-w-risk : un pays sans risque a été compté 0 dans la moyenne : ${JSON.stringify(t)}`);

  // OMEGA : le rapport n'apparaît qu'une fois, et plus dans la Console
  const occ = await p.evaluate(() => (document.body.innerText.match(/BRIEF-OMEGA-UNIQUE/g) || []).length);
  if (occ !== 1) fails.push(`le rapport OMEGA apparaît ${occ} fois (attendu : 1)`);

  // Lisibilité : aucun texte du bandeau ni de la Console sous 10 px
  const small = await p.evaluate(() => {
    const out = new Set();
    document.querySelectorAll('#pulse-bar *, #console *').forEach(e => {
      const own = [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
      if (own && parseFloat(getComputedStyle(e).fontSize) < 10) out.add(e.tagName.toLowerCase() + '.' + (e.className || '') + ' ' + getComputedStyle(e).fontSize);
    });
    return [...out].slice(0, 6);
  });
  if (small.length) fails.push(`texte du bandeau ou de la Console sous 10 px : ${small.join(' | ')}`);
  if (p.errors.length) fails.push('erreurs JS : ' + p.errors.join(' | ').slice(0, 300));

  await browser.close();
  if (fails.length) { fails.forEach(f => console.error('FAIL ' + f)); process.exit(1); }
  console.log('OK : valeurs absentes affichées n/d, OMEGA unique, texte du bandeau et de la Console ≥ 10 px');
})();
