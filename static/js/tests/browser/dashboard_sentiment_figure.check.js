// Contrôle en navigateur réel (Chromium) sur la VRAIE page /dashboard : gabarit templates/dashboard_analyses.html rendu
// par Jinja, fichiers statiques du dépôt, API simulées. Vérifie que, depuis la vue « Tableau » de « Évolution
// émotionnelle », la barre d'outils reste dans la colonne centrale et que le retour à la figure est possible, sur un
// portable de 15" (1366 px) comme sur un écran de 22" (1920 px).
// Hors de `node --test` : exige Playwright, python3 + jinja2, et l'accès à jsdelivr (Chart.js).
//   Lancer :  node static/js/tests/browser/dashboard_sentiment_figure.check.js
// Les lignes de timeline sont fabriquées ici : ce contrôle prouve la mise en page, pas les données de production.
// Pour les vraies valeurs : curl -s 'https://geopolanalytics.fr/api/stats/timeline?days=30' | head -c 600
const { chromium } = require('playwright');
const { openDashboard, timelineRows } = require('./_dashboard_page');

const rows = timelineRows();

(async () => {
  const browser = await chromium.launch();
  const fails = [];
  for (const [w, h] of [[1366, 768], [1920, 1080]]) {
    const p = await openDashboard(browser, { width: w, height: h, api: (pathname) => (pathname === '/api/stats/timeline' ? { timeline: rows } : undefined) });
    const errors = p.errors;
    await p.waitForSelector('#ra-evolution-fig .sf-bar', { timeout: 15000 });
    await p.waitForTimeout(1500);
    // Sélecteur de vue (nouveau) ou, à défaut, bouton unique qui change de libellé (ancien code)
    const toTable = '#ra-evolution-fig .sf-seg .sf-btn:last-child, #ra-evolution-fig .sf-bar > button.sf-btn:first-of-type';
    const toPlot = '#ra-evolution-fig .sf-seg .sf-btn:first-child, #ra-evolution-fig .sf-bar > button.sf-btn:first-of-type';
    await p.click(toTable); await p.waitForTimeout(400);
    const m = await p.evaluate(() => {
      const c = document.getElementById('rss-analyse-container'), cr = c.getBoundingClientRect();
      const first = document.querySelector('#ra-evolution-fig .sf-seg .sf-btn:first-child') || document.querySelector('#ra-evolution-fig .sf-bar > button.sf-btn:first-of-type');
      const r = first.getBoundingClientRect();
      return { overflow: c.scrollWidth - c.clientWidth, plotsHidden: document.querySelector('#ra-evolution-fig .sf-plots').hidden,
               backVisible: r.left >= cr.left && r.right <= cr.right && r.right <= innerWidth };
    });
    const tag = `${w}px`;
    if (!m.plotsHidden) fails.push(`${tag} : la vue Tableau ne masque pas la figure`);
    if (m.overflow > 1) fails.push(`${tag} : la colonne centrale défile horizontalement de ${m.overflow} px en vue Tableau`);
    if (!m.backVisible) fails.push(`${tag} : le bouton de retour à la figure est hors de la colonne ou de l'écran`);
    await p.click(toPlot); await p.waitForTimeout(300);
    if (await p.$eval('#ra-evolution-fig .sf-plots', e => e.hidden)) fails.push(`${tag} : le retour ne ré-affiche pas les graphiques`);
    if (errors.length) fails.push(`${tag} : erreurs JS : ${errors.join(' | ').slice(0, 300)}`);
    await p.close();
  }
  await browser.close();
  if (fails.length) { fails.forEach(f => console.error('FAIL ' + f)); process.exit(1); }
  console.log('OK : retour Tableau → Figure possible à 1366 et 1920 px, aucune sortie de cadre');
})();
