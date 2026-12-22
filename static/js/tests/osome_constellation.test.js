// Fonctions pures du rendu OSoME (static/js/osome_constellation.js) : node --test static/js/tests/osome_constellation.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('../osome_constellation.js');

test('escapeHtml neutralise les caractères HTML (info-bulle : nom d\'auteur piégé)', () => {
  assert.equal(C.escapeHtml('<img src=x onerror=alert(1)>'), '&lt;img src=x onerror=alert(1)&gt;');
  assert.equal(C.escapeHtml('a & "b" \'c\''), 'a &amp; &quot;b&quot; &#39;c&#39;');
  assert.equal(C.escapeHtml(null), '');
  assert.equal(C.escapeHtml(42), '42');
});

test('safeUrl n\'accepte que http(s) absolu', () => {
  assert.equal(C.safeUrl('https://example.org/post/1'), 'https://example.org/post/1');
  assert.equal(C.safeUrl('HTTP://example.org'), 'HTTP://example.org');
  for (const bad of ['javascript:alert(1)', 'data:text/html,<script>', '/relatif', '//example.org', 'ftp://x', '', null, undefined, 'https://a b', 'https://x"onmouseover=']) {
    assert.equal(C.safeUrl(bad), '', String(bad));
  }
});

test('getCategory : mots entiers, plateformes sociales prioritaires', () => {
  const cases = {
    mastodon: 'social', bluesky: 'social', telegram: 'social', vkontakte: 'social', weibo: 'social',
    youtube: 'video', hackernews: 'forum', reddit: 'forum', thinktank: 'thinktank',
    'Mastodon - World News': 'social',          // « news » ne l'emporte plus sur la plateforme
    'pm_US_bluesky': 'social', 'VK comment @РИА Новости': 'social',
    'Atlantic Council': 'thinktank', 'ECFR': 'thinktank', 'Hacker News - Best Stories': 'media',
    'BBC World': 'media'
  };
  for (const [src, cat] of Object.entries(cases)) assert.equal(C.getCategory(src), cat, src);
});

test('getCategory : plus de fausses reconnaissances par sous-chaîne', () => {
  assert.equal(C.getCategory('grande-bretagne'), 'unknown');   // « rand »
  assert.equal(C.getCategory('gabon-info'), 'unknown');        // « gab »
  assert.equal(C.getCategory(''), 'unknown');
  assert.equal(C.getCategory(undefined), 'unknown');
});

test('roleOf : graine, relais, récepteur, isolé', () => {
  assert.equal(C.roleOf({ out_degree: 2 }), 'seed');
  assert.equal(C.roleOf({ out_degree: 1, in_degree: 1 }), 'relay');
  assert.equal(C.roleOf({ in_degree: 1 }), 'leaf');
  assert.equal(C.roleOf({}), 'isolated');
});

test('computeFit : centre = médiane, pas l\'origine', () => {
  const pts = [];
  for (let i = 0; i < 40; i++) pts.push([1000 + (i % 5), -500 + (i % 7), 200 + (i % 3)]);
  const fit = C.computeFit(pts, { fov: 40, aspect: 1.7 });
  assert.ok(Math.abs(fit.center.x - 1002) < 3 && Math.abs(fit.center.y + 497) < 4 && Math.abs(fit.center.z - 201) < 2);
});

test('computeFit : un nœud très éloigné ne dicte pas la distance (percentile)', () => {
  const pts = [];
  for (let i = 0; i < 100; i++) pts.push([Math.cos(i) * 100, Math.sin(i) * 100, 0]);
  const clean = C.computeFit(pts, { fov: 40, aspect: 1.7 });
  const withOutlier = C.computeFit(pts.concat([[50000, 0, 0]]), { fov: 40, aspect: 1.7 });
  assert.ok(withOutlier.distance < clean.distance * 1.2, 'le point aberrant est ignoré');
  assert.ok(clean.distance > 100 && clean.distance < 600);
});

test('computeFit : cadre étroit = caméra plus loin ; distance bornée', () => {
  const pts = [];
  for (let i = 0; i < 60; i++) pts.push([Math.cos(i) * 300, Math.sin(i) * 300, Math.cos(i * 2) * 300]);
  const wide = C.computeFit(pts, { fov: 40, aspect: 2 });
  const narrow = C.computeFit(pts, { fov: 40, aspect: 0.5 });
  assert.ok(narrow.distance > wide.distance);
  const capped = C.computeFit(pts.map(p => p.map(v => v * 1000)), { fov: 40, aspect: 1.7, maxDistance: 4000 });
  assert.equal(capped.distance, 4000);
});

test('computeFit : ignore les coordonnées invalides, null sans point', () => {
  assert.equal(C.computeFit([]), null);
  assert.equal(C.computeFit([[NaN, 0, 0], [Infinity, 1, 1]]), null);
  const fit = C.computeFit([[NaN, 0, 0], [10, 0, 0], [-10, 0, 0]], { fov: 40, aspect: 1.6 });
  assert.ok(fit && Number.isFinite(fit.distance));
});

test('PRESETS : le module et le dashboard partagent répulsion et liens, avec rappel central dans les deux', () => {
  assert.equal(C.PRESETS.full.charge, C.PRESETS.panel.charge);
  assert.equal(C.PRESETS.full.linkDistance, C.PRESETS.panel.linkDistance);
  assert.ok(C.PRESETS.full.gravity > 0 && C.PRESETS.panel.gravity > 0, 'rappel vers le centre toujours actif');
});

// ── Lot 3 : confiance des liens, navigation, alternative textuelle ───────────

test('confidenceBand : fort ≥ 0,70, moyen ≥ 0,50, faible en dessous, inconnu sans valeur', () => {
  assert.equal(C.confidenceBand(0.95), 'high');
  assert.equal(C.confidenceBand(0.70), 'high');
  assert.equal(C.confidenceBand(0.699), 'medium');
  assert.equal(C.confidenceBand(0.50), 'medium');
  assert.equal(C.confidenceBand(0.499), 'low');
  assert.equal(C.confidenceBand(0.30), 'low');
  for (const none of [null, undefined, '', 'abc', NaN]) assert.equal(C.confidenceBand(none), 'unknown', String(none));
  assert.equal(C.confidenceBand('0.8'), 'high', 'les valeurs arrivent parfois en chaîne');
});

test('hexToRgba : couleur de la source, opacité de la confiance', () => {
  assert.equal(C.hexToRgba('#1f77b4', 0.35), 'rgba(31,119,180,0.35)');
  assert.equal(C.hexToRgba('1f77b4', 1), 'rgba(31,119,180,1)');
  assert.equal(C.hexToRgba('rouge', 0.5), 'rouge', 'une valeur inconnue est rendue telle quelle');
});

const N = (id, author, platform, inD, outD, extra) => Object.assign({ id, author, source: platform, in_degree: inD, out_degree: outD }, extra || {});

test('searchNodes : préfixe avant « contient », sans accent ni casse, un auteur une seule fois', () => {
  const nodes = [
    N('a1', 'Émilie Durand', 'mastodon', 0, 3), N('a2', 'Emilie Durand', 'mastodon', 1, 0),
    N('b1', 'Marie-Émilie', 'bluesky', 1, 1), N('c1', 'Zoé', 'reddit', 0, 0, { title: 'Discours de Emilia' }),
    N('d1', 'Autre', 'reddit', 0, 0), N('e1', 'emil_x', 'telegram', 2, 2)
  ];
  const r = C.searchNodes(nodes, 'EMIL', 8);
  assert.deepEqual(r.map(x => x.author), ['emil_x', 'Émilie Durand', 'Marie-Émilie', 'Zoé'], 'à rang égal (préfixe), le plus connecté d\'abord');
  assert.equal(r[1].posts, 2, 'les deux posts de la même personne sont regroupés');
  assert.equal(r[1].id, 'a1', 'le nœud le plus connecté sert de cible');
  assert.deepEqual(C.searchNodes(nodes, 'e', 8), [], 'moins de 2 caractères : pas de recherche');
  assert.deepEqual(C.searchNodes(null, 'emil'), []);
  assert.equal(C.searchNodes(nodes, 'emil', 2).length, 2);
});

test('categoryCounts : nombre de nœuds par catégorie de source', () => {
  const nodes = [N('1', 'a', 'mastodon', 0, 1), N('2', 'b', 'Mastodon - World News', 1, 0), N('3', 'c', 'reddit', 0, 0), N('4', 'd', 'Atlantic Council', 0, 0)];
  assert.deepEqual(C.categoryCounts(nodes), { social: 2, forum: 1, thinktank: 1 });
});

test('topCascades : taille, origine, profondeur et sources de chaque cascade, les plus grandes d\'abord', () => {
  const nodes = [
    N('s1', 'Origine A', 'thinktank', 0, 2), N('r1', 'Relais', 'mastodon', 1, 1), N('l1', 'Feuille 1', 'reddit', 1, 0), N('l2', 'Feuille 2', 'reddit', 1, 0),
    N('s2', 'Origine B', 'mastodon', 0, 1), N('l3', 'Feuille 3', 'bluesky', 1, 0),
    N('x', 'Isolé', 'reddit', 0, 0)
  ];
  const edges = [{ source: 's1', target: 'r1' }, { from: 'r1', to: 'l1' }, { source: { id: 's1' }, target: { id: 'l2' } }, { source: 's2', target: 'l3' }];
  const c = C.topCascades(nodes, edges, 10);
  assert.equal(c.length, 2, 'un nœud isolé n\'est pas une cascade');
  assert.deepEqual([c[0].seed.author, c[0].size, c[0].depth], ['Origine A', 4, 2]);
  assert.deepEqual(c[0].categories, { thinktank: 1, social: 1, forum: 2 });
  assert.deepEqual([c[1].seed.author, c[1].size, c[1].depth], ['Origine B', 2, 1]);
  assert.equal(C.topCascades(nodes, edges, 1).length, 1);
  assert.deepEqual(C.topCascades([], [], 5), []);
});

test('nodeVisible / linkVisible : catégories masquées et confiance minimale', () => {
  const hidden = new Set(['forum']);
  const reddit = { _platform: 'reddit' }, masto = { _platform: 'mastodon' };
  assert.equal(C.nodeVisible(reddit, hidden), false);
  assert.equal(C.nodeVisible(masto, hidden), true);
  assert.equal(C.nodeVisible(reddit, null), true);
  assert.equal(C.linkVisible({ source: masto, target: reddit, confidence: 0.9 }, hidden, 0), false, 'extrémité masquée');
  assert.equal(C.linkVisible({ source: masto, target: masto, confidence: 0.4 }, hidden, 0.5), false, 'confiance sous le minimum');
  assert.equal(C.linkVisible({ source: masto, target: masto, confidence: 0.6 }, hidden, 0.5), true);
  assert.equal(C.linkVisible({ source: masto, target: masto }, hidden, 0.5), true, 'sans confiance connue, le lien reste');
  assert.equal(C.linkVisible({ source: 'a', target: 'b', confidence: 0.2 }, hidden, 0), true, 'avant l\'initialisation du graphe, les extrémités sont des identifiants');
});
