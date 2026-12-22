// Contrôle en navigateur réel (Chromium) de la Console et du bandeau-pouls sur la VRAIE page /dashboard : la Console pousse la
// grille au lieu de la recouvrir, aucun défilement horizontal de la page à 1366 / 1920 / 2560 px, onglets au clavier, quatre
// cours (2 meilleurs, 2 pires) avec leur âge, état mémorisé, bloc « Marchés » du rail gauche supprimé.
// Hors de `node --test` : exige Playwright, python3 + jinja2, accès à jsdelivr.   Lancer :
//   node static/js/tests/browser/dashboard_console.check.js
// Les réponses d'API sont FABRIQUÉES ici : ce contrôle prouve la mise en page et la logique d'affichage, pas les données du serveur.
const { chromium } = require('playwright');
const fs = require('fs'), path = require('path');
const { openDashboard, timelineRows } = require('./_dashboard_page');

const FIX = (f) => JSON.parse(fs.readFileSync(path.join(__dirname, '../fixtures', f), 'utf8'));
const hoursAgo = (h) => new Date(Date.now() - h * 3600e3).toISOString();
const IDX = (symbol, name, change, extra) => Object.assign({ symbol, name, region: 'X', current_price: 1000, change_pct: change, cached_at: hoursAgo(2) }, extra);
const INDICES = [
  IDX('^GSPC', 'S&P 500', 1.2), IDX('^DJI', 'Dow Jones', 0.4), IDX('^IXIC', 'NASDAQ', -0.3), IDX('^FCHI', 'CAC 40', -1.5),
  IDX('^GDAXI', 'DAX', 0.9), IDX('^FTSE', 'FTSE 100', -0.1), IDX('^N225', 'Nikkei 225', null),          // sans variation : écarté
  IDX('sz399006', 'ChiNext', 9.5), IDX('sh000045', 'Shanghai Pharma', -9.5),                              // hors univers
  IDX('^HSI', 'Hang Seng', 0.2, { current_price: null })                                                   // sans cours : écarté
];
const ART = (id, score, source) => ({ id, title: 'Titre ' + id, source, pub_date: hoursAgo(1), link: 'https://exemple.org/' + id, sentiment_score: score });
const QUOTES = (search) => {
  const syms = decodeURIComponent((search || '').replace(/^\?symbols=/, '')).split(',');
  const quotes = {}; syms.forEach(x => { quotes[x.toUpperCase()] = { success: true, price: 61.2, change_pct: -0.8, currency: 'USD', fetched_at: hoursAgo(0.5) }; });
  return { success: true, count: syms.length, quotes };
};
// Archive de prix FABRIQUÉE : une série qui monte (séance du jour close), une qui baisse (séance du jour provisoire), une non archivée (null),
// et ^FTSE absent de la réponse (le serveur répond pour chaque symbole demandé : le client ne doit rien inventer si l'un manque).
const SPARK_SERIES = (from, to, partialLast) => {
  const points = []; for (let i = 0; i < 20; i++) points.push({ d: `2026-10-${String(i + 1).padStart(2, '0')}`, c: from + (to - from) * i / 19, partial: partialLast && i === 19 });
  return { points, n: 20, last_day: '2026-10-20', partial_last: !!partialLast, change_pct: Math.round((to / from - 1) * 1000) / 10 };
};
const SPARKS = (search) => {
  const syms = decodeURIComponent((search || '').replace(/^\?symbols=/, '').split('&')[0]).split(',');
  const series = {};
  syms.forEach(x => { if (x === '^FTSE') return; series[x] = x === '^DJI' ? null : x === '^FCHI' ? SPARK_SERIES(100, 90, true) : SPARK_SERIES(100, 110, false); });
  return { success: true, source: 'series_archive:prices:yfinance', sessions: 20, series };
};
// Alertes des flux FABRIQUÉES, à la forme de `/flux-strategiques/api/alerts` (relevé du 25/10/2026) : une critique RSS, une élevée GDELT
// sans score, une sans gravité, et une dont l'heure est un ancien « GMT » illisible (ne doit pas devenir un âge inventé).
const ALERTS = { success: true, source: 'FluxStrategiques', count: 4, alerts: [
  { id: 4, severity: 'critical', material_code: 'LITHIUM', source: 'RSS_INTERNAL', title: 'Signal RSS CRITICAL: LITHIUM', description: 'Score signal RSS: 61/100', score: 61.4, created_at: hoursAgo(1) },
  { id: 3, severity: 'high', material_code: 'TERBIUM', source: 'GDELT', title: 'GDELT: TERBIUM — Mine halt', score: null, created_at: hoursAgo(30) },
  { id: 2, severity: null, material_code: 'COBALT', source: 'PRICE', title: 'Prix COBALT +9 %', score: 0, created_at: hoursAgo(50) },
  { id: 1, severity: 'high', material_code: 'NICKEL', source: 'RSS_INTERNAL', title: 'Ancien format', score: 44, created_at: 'Sun, 25 Oct 2026 20:28:28 GMT' }] };
const STATUS = { success: true, age_hours: 2, stale: false,
  last_run: { at: hoursAgo(2), error: null, stats: { gdelt_alerts: 0, rss_alerts: 1, gdelt_skipped: { LITHIUM: 'composantes absentes : tone', COBALT: 'composantes absentes : tone' } }, unavailable: ['gdelt'] } };
const api = (extra) => (pathname, search) => {
  if (extra && extra[pathname] !== undefined) return extra[pathname];
  switch (pathname) {
    case '/api/stats/timeline': return { timeline: timelineRows() };
    case '/economic/api/markets/indices': return { data: INDICES };
    case '/api/omega/situation': return { risk_level: 'HIGH', ds_agent_report: { report: 'x', timestamp: hoursAgo(3) } };
    case '/flux-strategiques/api/stress-index': return { success: true, score: 62.4, level: 'HIGH', data_quality: { available_sources: 3, total_sources: 4 }, timestamp: hoursAgo(1) };
    case '/signals/api/signals': return FIX('signals_2026-10-25.json');          // relevé RÉEL du 25/10/2026 (4 écarts)
    case '/api/articles': return { articles: [ART(1, null, 'Alpha'), ART(2, 0.5, 'Beta'), ART(3, -0.5, 'Alpha'), ART(4, 0.0, 'Gamma')] };
    case '/economic/api/watchlist/my': return { data: [{ symbol: 'AAA', name: 'Ma valeur', price: 12.5, change_percent: 1.5 }] };
    case '/oracle/events': return FIX('oracle_events_2026-10-26.json');          // relevé RÉEL du 26/10/2026
    case '/economic/api/markets/quotes': return QUOTES(search);
    case '/economic/api/markets/sparklines': return SPARKS(search);
    case '/flux-strategiques/api/materials': return { materials: [{ name: 'M1', score: 40, score_class: 'static' }] };
    case '/flux-strategiques/api/alerts': return ALERTS;
    case '/flux-strategiques/api/alerts/status': return STATUS;
    default: return undefined;
  }
};

(async () => {
  const browser = await chromium.launch();
  const fails = [];
  const check = (ok, msg) => { if (!ok) fails.push(msg); };

  for (const [w, h] of [[1366, 768], [1920, 1080], [2560, 1440]]) {
    const tag = `${w}×${h}`;
    const p = await openDashboard(browser, { width: w, height: h, api: api({}) });
    await p.waitForSelector('#pulse-bar', { timeout: 15000 });
    await p.waitForTimeout(2500);
    const rect = (sel) => p.$eval(sel, e => { const r = e.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, height: r.height }; });
    const noHScroll = () => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
    const noVScroll = () => p.evaluate(() => document.documentElement.scrollHeight <= innerHeight + 2);   // +2 : région aria-live du bandeau cookies (1 px)

    // Console fermée : la grille s'arrête au bandeau, rien ne déborde, le bandeau est visible en entier
    let g = await rect('#emma-grid'), bar = await rect('#pulse-bar'), con = await rect('#console');
    check(Math.abs(g.bottom - bar.top) <= 1, `${tag} fermée : la grille (bas ${g.bottom}) ne finit pas au bandeau (haut ${bar.top})`);
    check(con.height <= 1, `${tag} fermée : la Console garde ${con.height}px`);
    check(bar.bottom <= h + 1, `${tag} le bandeau dépasse le bas de l'écran`);
    const ticker = await p.$eval('#ticker-banner', e => e.getBoundingClientRect().top).catch(() => null);
    check(ticker !== null, `${tag} le bandeau défilant (#ticker-banner) n'est pas présent : le test ne couvre plus le recouvrement`);
    check(ticker === null || bar.bottom <= ticker + 1, `${tag} le bandeau-pouls (bas ${bar.bottom}) passe sous le bandeau défilant (haut ${ticker})`);
    check(await noHScroll(), `${tag} fermée : la page défile horizontalement`);
    check(await noVScroll(), `${tag} fermée : la page défile verticalement (en-tête plus haut que prévu ?)`);

    // Bandeau : quatre cours = 2 meilleurs puis 2 pires parmi les grands indices cotés, avec âge ; OMEGA, stress, signaux
    const quotes = await p.$$eval('#pulse-movers .pulse-quote', q => q.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
    check(quotes.length === 4, `${tag} bandeau : ${quotes.length} cours au lieu de 4 : ${JSON.stringify(quotes)}`);
    const names = quotes.map(q => q.replace(/[▲▼◆].*$/, '').trim());
    check(JSON.stringify(names) === JSON.stringify(['S&P 500', 'DAX', 'CAC 40', 'NASDAQ']), `${tag} bandeau : sélection inattendue ${JSON.stringify(names)}`);
    check(!quotes.some(q => /ChiNext|Pharma|Nikkei|Hang/.test(q)), `${tag} bandeau : un indice hors univers, sans variation ou sans cours est classé`);
    check(quotes[0].includes('▲') && quotes[0].includes('+1.20%') && quotes[3].includes('▼') && quotes[3].includes('-0.30%'), `${tag} bandeau : signes ou valeurs faux ${JSON.stringify(quotes)}`);
    const age = await p.$eval('#pulse-movers .pulse-age', e => e.innerText);
    check(/2 h/.test(age), `${tag} bandeau : âge du relevé absent ou faux : ${JSON.stringify(age)}`);
    const pulse = await p.$eval('#pulse-bar', e => e.innerText.replace(/\s+/g, ' '));
    check(/OMEGA\s+HIGH/.test(pulse) && /STRESS\s+62/.test(pulse) && /SIGNAUX\s+4/.test(pulse), `${tag} bandeau : OMEGA / stress / signaux : ${JSON.stringify(pulse.slice(0, 120))}`);

    // Rail gauche : le bloc Marchés a disparu
    check(!(await p.$('#markets-quick')), `${tag} le bloc « Marchés » du rail gauche existe encore`);

    // Ouverture : la Console pousse la grille (aucun recouvrement), tient dans l'écran
    await p.click('#console-toggle'); await p.waitForTimeout(600);
    g = await rect('#emma-grid'); bar = await rect('#pulse-bar'); con = await rect('#console');
    check(Math.abs(con.height - 240) <= 2, `${tag} ouverte : hauteur ${con.height} au lieu de 240`);
    check(g.bottom <= bar.top + 1 && bar.bottom <= con.top + 1, `${tag} ouverte : recouvrement (grille ${g.bottom}, bandeau ${bar.top}–${bar.bottom}, Console ${con.top})`);
    check(con.bottom <= h + 1, `${tag} ouverte : la Console dépasse l'écran (${con.bottom} > ${h})`);
    const ticker2 = await p.$eval('#ticker-banner', e => e.getBoundingClientRect().top);
    check(con.bottom <= ticker2 + 1, `${tag} ouverte : la Console (bas ${con.bottom}) passe sous le bandeau défilant (haut ${ticker2})`);
    check(g.height >= 300, `${tag} ouverte : la grille est écrasée (${g.height}px)`);
    check(await noHScroll(), `${tag} ouverte : la page défile horizontalement`);
    check(await noVScroll(), `${tag} ouverte : la page défile verticalement`);
    check(await p.$eval('#console-toggle', e => e.getAttribute('aria-expanded') === 'true'), `${tag} aria-expanded non mis à jour`);

    // Grande taille
    await p.click('#console-size'); await p.waitForTimeout(600);
    con = await rect('#console'); g = await rect('#emma-grid');
    check(Math.abs(con.height - 480) <= 2, `${tag} grande taille : hauteur ${con.height} au lieu de 480`);
    check(g.height >= 150, `${tag} grande taille : la grille est écrasée (${g.height}px)`);
    await p.click('#console-size'); await p.waitForTimeout(400);

    // Onglets : un seul panneau visible ; clavier ; chaque onglet affiche du contenu
    for (const tab of ['news', 'markets', 'signals', 'flux']) {
      await p.click(`#console-tabs [data-tab="${tab}"]`); await p.waitForTimeout(900);
      const vis = await p.$$eval('#console-body [role="tabpanel"]', ps => ps.filter(x => !x.hidden).map(x => x.id));
      check(JSON.stringify(vis) === JSON.stringify(['ctab-' + tab]), `${tag} onglet ${tab} : panneaux visibles ${JSON.stringify(vis)}`);
      check(await p.$eval(`#console-tabs [data-tab="${tab}"]`, e => e.getAttribute('aria-selected') === 'true'), `${tag} onglet ${tab} : aria-selected`);
      const txt = await p.$eval('#ctab-' + tab, e => e.innerText.trim());
      check(txt.length > 20 && !/\.\.\.$/.test(txt), `${tag} onglet ${tab} : contenu vide`);
    }
    await p.focus('#console-tabs [data-tab="flux"]'); await p.keyboard.press('ArrowRight'); await p.waitForTimeout(700);
    check(await p.$eval('#console-tabs [data-tab="news"]', e => e.getAttribute('aria-selected') === 'true'), `${tag} flèche droite : l'onglet suivant (retour au premier) n'est pas sélectionné`);
    await p.keyboard.press('ArrowLeft'); await p.waitForTimeout(700);
    check(await p.$eval('#console-tabs [data-tab="flux"]', e => e.getAttribute('aria-selected') === 'true'), `${tag} flèche gauche : onglet précédent`);

    if (w === 1366) {
      // Veille : filtres de polarité et de source ; un article sans score n'est ni neutre ni 0
      await p.click('#console-tabs [data-tab="news"]'); await p.waitForTimeout(700);
      let rows = await p.$$eval('#console-news .cn-row', r => r.length);
      check(rows === 4, `veille : ${rows} lignes au lieu de 4`);
      await p.click('#console-news-pol [data-pol="na"]');
      rows = await p.$$eval('#console-news .cn-row', r => r.length);
      check(rows === 1, `veille : le filtre n/d garde ${rows} ligne(s) au lieu de 1`);
      await p.click('#console-news-pol [data-pol="neun"]');
      check(await p.$$eval('#console-news .cn-row', r => r.length) === 1, 'veille : le vrai zéro (neutre) doit être classé N−');
      await p.click('#console-news-pol [data-pol="all"]'); await p.fill('#console-news-src', 'alpha');
      check(await p.$$eval('#console-news .cn-row', r => r.length) === 2, 'veille : le filtre de source « alpha » doit garder 2 lignes');
      const href = await p.$eval('#console-news .cn-row a', a => a.getAttribute('href'));
      check(/^https:\/\/exemple\.org\//.test(href), `veille : lien ${href}`);
      // Marchés : « Ma liste » présente (liste de suivi non vide)
      await p.click('#console-tabs [data-tab="markets"]'); await p.waitForTimeout(900);
      check(await p.$('#console-market-chips [data-chip="list"]') !== null, 'marchés : la pastille « Ma liste » manque alors que la liste de suivi est non vide');
      // Mini-courbes de l'onglet Indices : lues dans l'archive, couleur selon le sens, point creux pour la séance provisoire, n/d si non archivé
      const sp = await p.$$eval('#console-markets .cm-row', rows => rows.map(r => {
        const c = r.querySelector('.cm-spark'), svg = c.querySelector('svg');
        return { sym: r.title, svg: !!svg, stroke: svg && svg.querySelector('path').getAttribute('stroke'), dot: svg && svg.querySelector('circle').getAttribute('fill'),
                 tip: svg ? svg.querySelector('title').textContent : c.title, text: c.innerText.trim(), cellTitle: c.title };
      }));
      const spOf = (x) => sp.find(r => r.sym === x) || {};
      check(sp.filter(r => r.svg).length === 7, `mini-courbes : ${sp.filter(r => r.svg).length} courbes au lieu de 7 : ${JSON.stringify(sp.map(r => [r.sym, r.svg]))}`);
      check(spOf('^GSPC').stroke === '#4ade80' && spOf('^GSPC').dot === '#4ade80', `mini-courbes : ^GSPC (hausse, séance close) : ${JSON.stringify(spOf('^GSPC'))}`);
      check(/20 séances/.test(spOf('^GSPC').tip) && /\+10[.,]0 %/.test(spOf('^GSPC').tip) && /2026-10-01 → 2026-10-20/.test(spOf('^GSPC').tip), `mini-courbes : info-bulle ^GSPC : ${spOf('^GSPC').tip}`);
      check(spOf('^FCHI').stroke === '#ff5f63' && spOf('^FCHI').dot === 'none' && /provisoire/.test(spOf('^FCHI').tip), `mini-courbes : ^FCHI (baisse, séance provisoire = point creux) : ${JSON.stringify(spOf('^FCHI'))}`);
      check(!spOf('^DJI').svg && spOf('^DJI').text === 'n/d' && /non archivé/.test(spOf('^DJI').cellTitle), `mini-courbes : ^DJI non archivé doit afficher n/d : ${JSON.stringify(spOf('^DJI'))}`);
      check(!spOf('^FTSE').svg && spOf('^FTSE').text === '' && /indisponible/.test(spOf('^FTSE').cellTitle), `mini-courbes : ^FTSE absent de la réponse : cellule vide, rien d'inventé : ${JSON.stringify(spOf('^FTSE'))}`);
      // Signaux & événements : relevé réel, deux colonnes séparées, la radio repliée, pas de pourcentage inventé
      await p.click('#console-tabs [data-tab="signals"]'); await p.waitForTimeout(1200);
      const cols = await p.$$eval('#ctab-signals .cs-col', c => c.map(x => x.id || x.querySelector('[id]').id));
      check(cols.length === 2, `signaux : ${cols.length} colonnes au lieu de 2`);
      check(await p.$eval('#console-events', e => !e.closest('.cs-col').contains(document.getElementById('console-signals'))), 'signaux : les deux sources sont dans la même colonne (fusion interdite)');
      const evTxt = await p.$eval('#console-events', e => e.innerText.replace(/\s+/g, ' '));
      check(/Houthis/.test(evTxt) && /Riyad/.test(evTxt) && /Kharkiv/.test(evTxt), `signaux : les trois événements d'actualité (liste + à la une du résumé) ne sont pas tous là : ${evTxt.slice(0, 200)}`);
      check(await p.$eval('#console-events details.cs-radio', d => !d.open), 'signaux : le groupe radio doit être replié par défaut');
      check(/Anomalies radio HF · 19/.test(evTxt), `signaux : le compte radio (19) manque : ${evTxt.slice(-160)}`);
      check(!/\d\s?%/.test(evTxt), `signaux : un pourcentage de confiance est affiché : ${evTxt.slice(0, 200)}`);
      check(/0[.,]80/.test(evTxt) && /modèle/i.test(evTxt), 'signaux : la plausibilité de l\'événement d\'actualité doit être marquée « modèle »');
      check(await p.$eval('#console-events-count', e => /20\s*\/\s*144/.test(e.innerText)), 'signaux : le compte « 20 / 144 » (affichés / actifs) manque');
      await p.click('#console-events summary'); await p.waitForTimeout(300);
      const radio = await p.$$eval('#console-events .ce-radio', rows => rows.map(r => r.innerText.replace(/\s+/g, ' ')));
      check(radio.length === 19, `signaux : ${radio.length} lignes radio au lieu de 19`);
      check(radio.some(r => /Atlantique Nord \(± 1[  ]?215 km\)/.test(r)), 'radio : la zone du SDR (± 1 215 km) doit être affichée avec son rayon');
      check(radio.some(r => /Europe \(± 8[  ]?172 km\)/.test(r)), 'radio : la zone du SDR (± 8 172 km) doit être affichée telle que publiée, avec son rayon, sans seuil du dashboard');
      check(!radio.some(r => /indéterminée/.test(r)), 'radio : aucune zone ne doit être masquée par un seuil du dashboard');
      check(radio.some(r => /non triangulée/.test(r)), 'radio : une anomalie sans triangulation doit le dire');
      check(radio.some(r => /4[  ]?770 kHz.*MODÉRÉ.*×2/.test(r)), 'radio : le niveau et le rapport viennent des signaux du dernier relevé (modéré, ×2), pas du libellé figé');
      const sgRows = await p.$$eval('#console-signals .cg-row', rows => rows.map(r => r.innerText.replace(/\s+/g, ' ')));
      check(sgRows.length === 4, `écarts : ${sgRows.length} lignes au lieu de 4`);
      check(sgRows.slice(0, 2).every(r => /dérivé/.test(r)) && sgRows.every(r => /jour partiel/.test(r)), `écarts : « dérivé » et « jour partiel » doivent être signalés : ${JSON.stringify(sgRows.slice(0, 2))}`);
      check(/EXTRÊME/.test(sgRows[0]) && /z -8\.0/.test(sgRows[0]), `écarts : niveau et z du premier : ${sgRows[0]}`);
      await p.click('#console-signals .cg-more summary'); await p.waitForTimeout(200);
      check(await p.$eval('#console-signals .cg-more', d => /Méthode et limites/.test(d.innerText) && /recombine/.test(d.innerText)), 'écarts : la méthode et les limites ne se déplient pas');

      // Marchés : secteur en un seul appel groupé, cours horodaté, lien vers le graphique en chandeliers
      let quoteCalls = 0, sparkCalls = 0;
      p.on('request', r => { if (/\/economic\/api\/markets\/quote/.test(r.url())) quoteCalls++; if (/\/economic\/api\/markets\/sparklines/.test(r.url())) sparkCalls++; });
      await p.click('#console-tabs [data-tab="markets"]'); await p.waitForTimeout(500);
      sparkCalls = 0;                                  // l'ouverture de l'onglet a rechargé les indices : on ne compte que le secteur
      await p.click('#console-market-chips [data-chip="ÉNERGIE"]'); await p.waitForTimeout(1500);
      check(quoteCalls === 1, `marchés : ${quoteCalls} requêtes de cours pour un secteur au lieu d'un appel groupé`);
      const secTxt = await p.$eval('#console-markets', e => e.innerText);
      check(/il y a 30 min/.test(secTxt), `marchés : l'âge du relevé manque : ${JSON.stringify(secTxt.slice(0, 160))}`);
      check(!/non horodatés/.test(secTxt), 'marchés : la mention « non horodatés » ne devrait plus apparaître');
      const chartHref = await p.$eval('#console-markets .cm-chart', a => a.getAttribute('href'));
      check(chartHref === '/economic/markets/chart/CL%3DF', `marchés : lien du graphique ${chartHref}`);
      check(sparkCalls === 1, `marchés : ${sparkCalls} requêtes de mini-courbes pour un secteur au lieu d'un appel groupé`);
      check(await p.$$eval('#console-markets .cm-spark svg', s => s.length) > 0, 'marchés : aucune mini-courbe dans l\'onglet secteur');

      // Flux : stress composite
      await p.click('#console-tabs [data-tab="flux"]'); await p.waitForTimeout(1000);
      const fluxTxt = await p.$eval('#console-flux', e => e.innerText.replace(/\s+/g, ' '));
      check(/STRESS COMPOSITE DES FLUX/i.test(fluxTxt) && /62/.test(fluxTxt) && /3\/4 sources/.test(fluxTxt), `flux : bloc de stress : ${fluxTxt.slice(0, 200)}`);
      // Alertes des flux : lignes, gravité, source, score absent = n/d, âge illisible = n/d, état du générateur
      const al = await p.$$eval('#console-flux-alerts .ca-row', rows => rows.map(r => ({ text: r.innerText.replace(/\s+/g, ' ').trim(), pill: r.querySelector('.cs-pill').className, tip: r.title })));
      check(al.length === 4, `flux : ${al.length} alertes au lieu de 4`);
      check(/CRITIQUE LITHIUM RSS Signal RSS CRITICAL: LITHIUM 61 il y a 1 h/.test(al[0].text) && /lvl-major/.test(al[0].pill), `flux : alerte critique : ${JSON.stringify(al[0])}`);
      check(/ÉLEVÉE TERBIUM GDELT .*Mine halt n\/d il y a 30 h/.test(al[1].text) && /lvl-moderate/.test(al[1].pill), `flux : alerte élevée sans score doit afficher n/d (pas 0) : ${JSON.stringify(al[1])}`);
      check(/^n\/d COBALT PRIX .* 0 /.test(al[2].text) && /lvl-na/.test(al[2].pill), `flux : gravité absente = n/d, un score de 0 reste 0 : ${JSON.stringify(al[2])}`);
      check(/NICKEL/.test(al[3].text) && /n\/d$/.test(al[3].text), `flux : une heure illisible ne doit pas devenir un âge : ${JSON.stringify(al[3])}`);
      check(al[0].tip === 'Score signal RSS: 61/100', `flux : info-bulle de l'alerte : ${al[0].tip}`);
      const gen = await p.$eval('#console-flux-alerts .cf-gen', e => ({ text: e.innerText, warn: e.classList.contains('warn') }));
      check(/dernier passage il y a 2 h/.test(gen.text) && /sources muettes : gdelt/.test(gen.text) && /GDELT : 2 matériau\(x\) sans score mesuré/.test(gen.text) && gen.warn, `flux : état du générateur : ${JSON.stringify(gen)}`);
      check(await p.$eval('#console-flux-alerts', e => e.closest('.cs-col') !== e.parentElement.querySelector('.cs-col:last-child')), 'flux : les alertes et le stress sont dans la même colonne');

      // Échap ferme et rend le focus
      await p.focus('#console-tabs [data-tab="markets"]'); await p.keyboard.press('Escape'); await p.waitForTimeout(500);
      con = await rect('#console'); g = await rect('#emma-grid'); bar = await rect('#pulse-bar');
      check(con.height <= 1 && Math.abs(g.bottom - bar.top) <= 1, 'Échap : la Console ne se referme pas (grille rendue au bandeau)');
      // État mémorisé : on rouvre sur l'onglet Flux, taille grande, puis on recharge
      await p.click('#console-toggle'); await p.click('#console-tabs [data-tab="flux"]'); await p.click('#console-size'); await p.waitForTimeout(500);
      await p.reload(); await p.waitForSelector('#pulse-bar'); await p.waitForTimeout(2500);
      con = await rect('#console');
      check(Math.abs(con.height - 480) <= 2, `rechargement : la taille n'est pas restaurée (${con.height})`);
      check(await p.$eval('#console-tabs [data-tab="flux"]', e => e.getAttribute('aria-selected') === 'true'), 'rechargement : l\'onglet n\'est pas restauré');
    }
    check(p.errors.length === 0, `${tag} erreurs JS : ${p.errors.join(' | ').slice(0, 300)}`);
    await p.close();
  }

  // Liste de suivi vide : pas de pastille « Ma liste » ; moins de quatre cours : on montre ce qu'on a ; stress sans source : n/d
  {
    const p = await openDashboard(browser, { width: 1366, height: 768, api: api({
      '/economic/api/watchlist/my': { data: [] },
      '/economic/api/markets/indices': { data: [IDX('^GSPC', 'S&P 500', 1.0), IDX('^DJI', 'Dow Jones', -1.0), IDX('^IXIC', 'NASDAQ', null)] },
      '/flux-strategiques/api/stress-index': { success: true, score: 0, level: 'LOW', data_quality: { available_sources: 0, total_sources: 4 }, timestamp: hoursAgo(1) },
      '/signals/api/signals': { success: true, warming: true, events: [] },
      '/economic/api/markets/sparklines': { success: false, error: 'archive de prix indisponible' },
      '/flux-strategiques/api/alerts': { success: true, count: 0, alerts: [] },
      '/flux-strategiques/api/alerts/status': { success: true, last_run: null, age_hours: null, stale: true }
    }) });
    await p.waitForSelector('#pulse-bar'); await p.waitForTimeout(2500);
    const quotes = await p.$$eval('#pulse-movers .pulse-quote', q => q.length);
    check(quotes === 2, `peu de cours : ${quotes} au lieu de 2`);
    const pulse = await p.$eval('#pulse-bar', e => e.innerText.replace(/\s+/g, ' '));
    check(/STRESS\s+n\/d/.test(pulse), `stress sans source : doit afficher n/d (pas 0) : ${JSON.stringify(pulse.slice(0, 160))}`);
    check(/SIGNAUX\s+préparation/.test(pulse), `signaux en préparation : ${JSON.stringify(pulse.slice(0, 160))}`);
    await p.click('#console-toggle'); await p.click('#console-tabs [data-tab="flux"]'); await p.waitForTimeout(1000);
    const noStress = await p.$eval('#console-flux', e => e.innerText.replace(/\s+/g, ' '));
    check(/n\/d/.test(noStress) && /Aucune source disponible/.test(noStress) && !/\b0\s*\/100/.test(noStress), `flux : stress sans source doit afficher n/d : ${noStress.slice(0, 200)}`);
    // Générateur jamais passé, alertes vides : le vide est dit « sans passage », pas présenté comme une situation saine
    check(/aucun passage enregistré/.test(noStress) && /Aucune alerte sur 7 jours/.test(noStress) && await p.$eval('#console-flux-alerts .cf-gen', e => e.classList.contains('warn')),
          `flux : générateur sans passage : ${noStress.slice(0, 300)}`);
    await p.click('#console-tabs [data-tab="signals"]'); await p.waitForTimeout(800);
    check(await p.$eval('#console-signals', e => /préparation/.test(e.innerText)), 'écarts en préparation : message attendu');
    await p.click('#console-tabs [data-tab="markets"]');
    await p.waitForTimeout(1200);
    check(await p.$('#console-market-chips [data-chip="list"]') === null, 'liste de suivi vide : la pastille « Ma liste » ne doit pas exister');
    // Archive de prix indisponible : les cours restent affichés, les cellules de tendance restent vides (ni courbe, ni valeur par défaut)
    const down = await p.$$eval('#console-markets .cm-row', rows => rows.map(r => ({ svg: !!r.querySelector('.cm-spark svg'), text: r.querySelector('.cm-spark').innerText.trim(), tip: r.querySelector('.cm-spark').title, px: r.querySelector('.cm-px').innerText })));
    check(down.length === 3, `archive indisponible : ${down.length} lignes de cours au lieu de 3`);
    check(down.every(r => !r.svg && r.text === '' && /indisponible/.test(r.tip) && r.px.trim() !== ''), `archive indisponible : cellules de tendance ou cours incorrects : ${JSON.stringify(down)}`);
    check(p.errors.length === 0, 'erreurs JS (cas limites) : ' + p.errors.join(' | ').slice(0, 300));
    await p.close();
  }

  await browser.close();
  if (fails.length) { fails.forEach(f => console.error('FAIL ' + f)); process.exit(1); }
  console.log('OK : Console et bandeau-pouls — pas de recouvrement, pas de défilement horizontal, onglets, quatre cours, état mémorisé');
})();
