// Analyseurs et chargeurs du globe 3D (static/js/globe3d.js) : node --test static/js/tests/globe3d.test.js
// Audit /map (AUDIT_CARTE_2026-10.md, C9-C11) : les formes de réponse sont celles de la PRODUCTION du 6 octobre 2026.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const G = require('../globe3d.js');
const BLOCS = require('../osome_platform_blocs.js');
G.blocs = BLOCS;

const XP = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'osome_cross_platform_2026-10-06.json'), 'utf8'));

const FS = require('../firms_style.js');
G.firms = FS;
const FG = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'firms_grid_2026-10-06.json'), 'utf8'));

const cell = (lat, lon, frpTotal, count = 3, extra = {}) => ({
  type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] },
  properties: { count, frp_total: frpTotal, frp_max: frpTotal / 2, high_confidence: 0, acq_date: '2026-10-06', acq_time: '0033', ...extra },
});
const gridResponse = (features, metadata = { detections_total: 100, low_confidence_dropped: 7, cells_total: features.length, acq_latest: '2026-10-06 00:33' }) =>
  ({ success: true, mode: 'api', count: features.length, metadata, data: { type: 'FeatureCollection', features, metadata } });

// ── FIRMS : grille agrégée côté serveur (A4) ────────────────────────────────
test('FIRMS : la réponse de la grille {data: FeatureCollection} est lue, une cellule = un point', () => {
  const gm = new G();
  const items = gm._parseGeoJSON('activeFires', gridResponse([cell(48, 2, 5), cell(-3, 120, 260)]), gm._layerDefs.activeFires);
  assert.equal(items.length, 2);
  assert.equal(items[0].label, 'Feux actifs');
  assert.equal(gm._layerDefs.activeFires.api, '/satellite/api/firms/grid');
});

test('FIRMS : couleur et taille par puissance TOTALE de la cellule (mêmes classes que la 2D et la légende)', () => {
  const gm = new G(), def = gm._layerDefs.activeFires;
  const items = gm._parseGeoJSON('activeFires', gridResponse([cell(1, 1, 5), cell(2, 2, 20), cell(3, 3, 80), cell(4, 4, 900)]), def);
  const byFrp = Object.fromEntries(items.map(i => [i.meta.frp_total, i]));
  for (const f of [5, 20, 80, 900]) assert.equal(byFrp[f].color, FS.classify(f).rgba, `${f} MW`);
  assert.equal(new Set(items.map(i => i.color)).size, 4, 'quatre classes, quatre couleurs');
  assert.ok(byFrp[5].size < byFrp[20].size && byFrp[20].size < byFrp[80].size && byFrp[80].size < byFrp[900].size, 'la taille croît aussi : lisible sans la couleur');
});

test('FIRMS : la grille réelle du 6 octobre (300 cellules de toutes classes) est lue sans perte', () => {
  const gm = new G(), def = gm._layerDefs.activeFires;
  const items = gm._parseGeoJSON('activeFires', FG, def);
  assert.equal(items.length, FG.data.features.length);
  const classes = new Set(items.map(i => FS.classify(i.meta.frp_total).key));
  assert.equal(classes.size, 4, 'les quatre classes de puissance sont représentées dans les vraies données');
  for (const it of items) { assert.ok(it.lat >= -90 && it.lat <= 90 && it.lng >= -180 && it.lng <= 180); assert.ok(it.meta.count >= 1); }
});

test('FIRMS : « N cellules · M détections » (les détections de confiance faible écartées sont comptées à part)', () => {
  const gm = new G(), def = gm._layerDefs.activeFires;
  gm._parseGeoJSON('activeFires', FG, def);
  const m = gm._meta.activeFires;
  assert.equal(m.kind, 'grid');
  assert.equal(m.total, 58493);                       // détections brutes de la réponse de production
  assert.equal(m.droppedLow, 5921);                   // confiance faible, écartées par le serveur
  assert.equal(m.cells, FG.data.features.length);
});

test('FIRMS : filet de sécurité, au plus 6 000 cellules (les plus puissantes) même si le serveur en envoyait plus', () => {
  const gm = new G(), def = gm._layerDefs.activeFires;
  const features = [];
  for (let i = 0; i < 7000; i++) features.push(cell((i % 130) - 60, (i % 340) - 170, i / 10));
  const items = gm._parseGeoJSON('activeFires', gridResponse(features), def);
  assert.equal(items.length, 6000);
  assert.ok(Math.min(...items.map(i => i.meta.frp_total)) >= 100, 'les 1 000 plus faibles sont tombées');
});

test("FIRMS : heure d'acquisition sans zéro initial (« 33 » = 00:33) et zéro-remplie par le serveur (« 0033 »)", () => {
  assert.equal(G._hhmm('33'), ' 00:33 UTC');
  assert.equal(G._hhmm('0033'), ' 00:33 UTC');
  assert.equal(G._hhmm('1234'), ' 12:34 UTC');
  assert.equal(G._hhmm('5'), ' 00:05 UTC');
  assert.equal(G._hhmm(null), '');
});

// ── Classes de puissance (static/js/firms_style.js) ──────────────────────────
test('firms_style : classes contiguës, seuils aux bornes, couleurs distinctes, rayon croissant et plafonné', () => {
  const C = FS.CLASSES;
  assert.equal(C[0].min, 0);
  for (let i = 1; i < C.length; i++) assert.equal(C[i].min, C[i - 1].max, 'pas de trou ni de chevauchement');
  assert.equal(C[C.length - 1].max, Infinity);
  assert.equal(FS.classify(9.99).key, 'lt10'); assert.equal(FS.classify(10).key, '10_50');
  assert.equal(FS.classify(49.99).key, '10_50'); assert.equal(FS.classify(50).key, '50_200');
  assert.equal(FS.classify(199.99).key, '50_200'); assert.equal(FS.classify(200).key, 'gte200');
  assert.equal(FS.classify(null).key, 'lt10'); assert.equal(FS.classify('abc').key, 'lt10'); assert.equal(FS.classify(-5).key, 'lt10');
  assert.equal(new Set(C.map(c => c.color)).size, C.length);
  let prev = 0;
  for (const f of [0, 4, 13, 52, 172, 1154, 11295, 1e9]) { const r = FS.radius2d(f); assert.ok(r >= prev && r <= 14, `${f} MW → ${r}`); prev = r; }
  assert.ok(FS.size3d(1e9) <= 0.37 + 1e-9 && FS.size3d(0) >= 0.07);
});

test('firms_style : la taille de la légende croît avec la classe (l\'information ne repose pas sur la seule couleur)', () => {
  const radii = FS.CLASSES.map(c => c.legendRadius);
  assert.deepEqual([...radii].sort((a, b) => a - b), radii);
  assert.equal(new Set(radii).size, radii.length);
});

// ── Foudre : densité éclaircie par le serveur (A7) ───────────────────────────
const strike = (lat, lon, age, signal = 100) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] },
  properties: { age_minutes: age, signal_strength: signal, signal_category: 'moderate', station_count: 5, polarity: 0 } });

test('foudre : la 3D demande la réponse allégée (plafond de densité + format compact), pas les 14 Mo', () => {
  const api = new G()._layerDefs.lightning.api;
  assert.match(api, /max_features=6000/); assert.match(api, /compact=1/);
});

test('foudre : « shown sur total » vient du total de la SOURCE (la réponse éclaircie ne ment pas sur l\'exhaustivité)', () => {
  const gm = new G(), def = gm._layerDefs.lightning;
  const feats = []; for (let i = 0; i < 100; i++) feats.push(strike(i % 80, i % 170, i % 30));
  const items = gm._parseGeoJSON('lightning', { success: true, count: 100, total: 36603, geojson: { features: feats } }, def);
  assert.equal(items.length, 100);
  assert.deepEqual(gm._meta.lightning, { total: 36603, shown: 100 });
  gm._parseGeoJSON('lightning', { success: true, count: 100, total: 100, geojson: { features: feats } }, def);
  assert.equal(gm._meta.lightning, undefined, 'réponse complète : rien à signaler');
});

test('foudre : filet de sécurité navigateur, au plus 9 000 points, les plus récents d\'abord', () => {
  const gm = new G(), def = gm._layerDefs.lightning;
  assert.equal(def.maxItems, 9000);
  const feats = []; for (let i = 0; i < 10000; i++) feats.push(strike((i % 120) - 60, (i % 340) - 170, i % 100));
  const items = gm._parseGeoJSON('lightning', { success: true, geojson: { features: feats } }, def);
  assert.equal(items.length, 9000);
  assert.ok(Math.max(...items.map(i => i.meta.age_minutes)) <= 89, 'les plus anciennes (90-99 min) sont tombées');
});

// ── Flux OSoME (C11) ─────────────────────────────────────────────────────────
test('flux OSoME : la réponse de production (platform_flows) donne un arc par flux, sans perte', () => {
  const gm = new G();
  const flows = XP.flows.platform_flows;
  assert.ok(flows.length >= 15 && !('cross_flows' in XP.flows), 'forme de production : platform_flows seul');
  const arcs = gm._parseArcs('osomeFlows', XP);
  assert.equal(arcs.length, flows.length, 'aucun flux perdu (mastodon et thinktank avaient disparu : 71 % du volume)');
  const used = new Set(flows.flatMap(f => [f.from, f.to]));
  assert.ok(used.has('mastodon') && used.has('thinktank'));
});

test('flux OSoME : le repli base de données (cross_flows) est lu aussi', () => {
  const gm = new G();
  const arcs = gm._parseArcs('osomeFlows', { flows: { cross_flows: [{ from: 'telegram', to: 'vkontakte', count: 4 }] } });
  assert.equal(arcs.length, 1);
});

test('flux OSoME : arcs visibles (jamais colocalisés), couleur de la plateforme d\'origine, sens retour plus haut', () => {
  const gm = new G();
  const arcs = gm._parseArcs('osomeFlows', XP);
  for (const a of arcs) {
    const d = G._centralAngle({ lat: a.startLat, lng: a.startLng }, { lat: a.endLat, lng: a.endLng });
    assert.ok(d > 3, `${a.label} : arc de ${d.toFixed(1)}° (invisible sous 3°)`);
  }
  const ab = arcs.find(a => a.meta.from === 'bluesky' && a.meta.to === 'mastodon');
  const ba = arcs.find(a => a.meta.from === 'mastodon' && a.meta.to === 'bluesky');
  assert.ok(ab && ba);
  assert.notEqual(ab.altitude, ba.altitude, 'les deux sens d\'une paire ne se superposent pas');
  assert.equal(ba.color[0], BLOCS.rgba(BLOCS.BLOCS.mastodon.color, 0.85));
  assert.match(ba.label, /Mastodon → Bluesky : 207 liens/);   // mastodon → bluesky = 207, bluesky → mastodon = 110 (production)
  assert.ok(arcs.every(a => a.stroke >= 0.3 && a.stroke <= 2.3));
});

test('flux OSoME : une plateforme inconnue n\'est pas perdue et ne recouvre pas « Autres »', () => {
  const gm = new G();
  const arcs = gm._parseArcs('osomeFlows', { flows: { platform_flows: [
    { from: 'nouvelle_plateforme', to: 'mastodon', count: 2 }, { from: 'autre_inconnue', to: 'telegram', count: 1 }] } });
  assert.equal(arcs.length, 2);
  assert.notDeepEqual([arcs[0].startLat, arcs[0].startLng], [arcs[1].startLat, arcs[1].startLng]);
});

test('flux OSoME : réponse vide ou autre forme → aucun arc, sans exception', () => {
  const gm = new G();
  for (const raw of [null, {}, { flows: {} }, { flows: { platform_flows: [] } }, { flows: { cross_flows: [{ from: 'a', to: 'a', count: 1 }] } }])
    assert.deepEqual(gm._parseArcs('osomeFlows', raw), []);
});

// ── Anomalies marché (C1, rendu 3D) ─────────────────────────────────────────
test('anomalies marché : la FeatureCollection du serveur est dessinée, vide si le serveur est vide', () => {
  const gm = new G(), def = gm._layerDefs.marketAnomalies;
  const raw = { type: 'FeatureCollection', metadata: { status: 'ok' }, features: [
    { type: 'Feature', geometry: { type: 'Point', coordinates: [21.7, -4.0] },
      properties: { material: 'COBALT', country: 'CD', z_score: 3.1, color: '#ef4444', radius: 17 } }] };
  const items = gm._parseGeoJSON('marketAnomalies', raw, def);
  assert.equal(items.length, 1);
  assert.equal(items[0].color, '#ef4444');
  assert.deepEqual(gm._parseGeoJSON('marketAnomalies', { type: 'FeatureCollection', features: [], metadata: {} }, def), []);
});

// ── Chargement différé, fenêtre temporelle (C9, C14) ─────────────────────────
function fakeFetch(log, body = { features: [] }) {
  return async url => { log.push(url); return { ok: true, json: async () => body }; };
}

test('chargement différé : cocher une couche la charge ; toggleLayer et refreshLayer croisés = une seule requête', async () => {
  const log = []; global.fetch = fakeFetch(log);
  const gm = new G();
  gm.toggleLayer('conflicts', true);
  await gm.refreshLayer('conflicts');
  assert.equal(log.length, 1);
  assert.match(log[0], /\/api\/signals\/conflicts\/geojson\?days=7&limit=300/);
  gm.toggleLayer('conflicts', false); gm.toggleLayer('conflicts', true);
  assert.equal(log.length, 1, 'données déjà là : pas de nouvelle requête');
});

test('chargement différé : décocher ne charge rien ; loadVisible ne charge que les couches visibles', async () => {
  const log = []; global.fetch = fakeFetch(log);
  const gm = new G(); gm._ready = true; gm._globe = { pointsData() { return this; }, ringsData() { return this; }, labelsData() { return this; },
    htmlElementsData() { return this; }, pathsData() { return this; }, arcsData() { return this; } };
  gm.toggleLayer('earthquakes', false);
  assert.equal(log.length, 0);
  gm._layerDefs.sdr.visible = true; gm._layerDefs.maritime.visible = true;
  await gm.loadVisible();
  assert.deepEqual(log.sort(), ['/api/geopol/maritime-traffic/geojson', '/api/sdr-network/geojson']);
});

test('fenêtre temporelle : setDays recharge les couches visibles concernées, invalide les autres', async () => {
  const log = []; global.fetch = fakeFetch(log);
  const gm = new G();
  gm._layerDefs.conflicts.visible = true; await gm.refreshLayer('conflicts');
  gm._data.rssGeo = [{}];                                  // chargée mais non visible
  log.length = 0;
  await gm.setDays(14);
  assert.deepEqual(log, ['/api/signals/conflicts/geojson?days=14&limit=300']);
  assert.equal(gm._data.rssGeo, undefined, 'couche cachée : rechargée à la prochaine activation, avec la bonne fenêtre');
  log.length = 0;
  gm.toggleLayer('rssGeo', true); await gm.refreshLayer('rssGeo');
  assert.match(log[0], /rss-geo\/geojson\?days=14&limit=200/);
});

test('trafic aérien 3D : même échantillon mondial que la 2D (plus de bbox=europe)', () => {
  assert.equal(new G()._layerDefs.air.api, '/api/geopol/air-traffic/geojson');
});

// ── Blocs de plateformes ────────────────────────────────────────────────────
test('blocs : les plateformes réelles ont chacune un bloc et des ancrages distincts', () => {
  const real = ['bluesky', 'hackernews', 'mastodon', 'telegram', 'thinktank', 'vkontakte', 'youtube', 'weibo', 'reddit', 'rss'];
  const spots = new Set();
  for (const p of real) {
    const r = BLOCS.resolve(p);
    assert.equal(r.known, true, p);
    assert.ok(r.bloc && r.color && r.label, p);
    spots.add(r.lat.toFixed(1) + ',' + r.lng.toFixed(1));
  }
  assert.equal(spots.size, real.length, 'aucune superposition');
  // la logique de blocs validée : Weibo → Chine, VKontakte → Russie, Telegram → Eurasie / Moyen-Orient
  assert.match(BLOCS.resolve('weibo').bloc, /Chine/);
  assert.match(BLOCS.resolve('vkontakte').bloc, /Russie/);
  assert.match(BLOCS.resolve('telegram').bloc, /Eurasie/);
  assert.equal(BLOCS.resolve('VK').key, 'vkontakte');
  assert.equal(BLOCS.resolve('Hacker News').key, 'hackernews');
});

test('blocs : plateforme inconnue = non classée, garde son nom, position déterministe', () => {
  const a = BLOCS.resolve('FooNet'), b = BLOCS.resolve('foonet');
  assert.equal(a.known, false);
  assert.equal(a.label, 'FooNet');
  assert.equal(a.bloc, 'Non classé');
  assert.deepEqual([a.lat, a.lng], [b.lat, b.lng]);
  assert.equal(BLOCS.resolve(null).label, 'Autres');
});
