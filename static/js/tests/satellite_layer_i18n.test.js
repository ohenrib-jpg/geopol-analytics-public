// Noms et descriptions des couches dans la langue du site (static/js/satellite.js) :
// node --test static/js/tests/satellite_layer_i18n.test.js
// Audit satellite de décembre 2026, feuille de route 3.9 (S25, § 33). Constat sur l'ancien code (b85cdb1) : les cartes
// des couches, la liste de la couche active et la recherche n'avaient que le français, quelle que soit la langue choisie.
// Les quatre premiers tests y échouent ; le cinquième (sans traduction servie : le français) y passe, puisque tout y
// était en français : il garde ce comportement.
//
// Doublures : le catalogue de /satellite/api/layers avec les traductions que le serveur joint (test_layer_i18n.py
// vérifie leur fichier et leur empreinte), le moteur de langue du site réduit à `currentLang`, un DOM réduit aux cartes.
// Elles prouvent la logique, pas l'affichage : essai du navigateur au § 33.4 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'satellite.js'), 'utf8');
const TR = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', '..', 'Flask/modules/satellite/layer_i18n.json'), 'utf8')).layers;
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', description: 'Carte vectorielle hébergée sur le serveur (OpenStreetMap / Protomaps), fond par défaut',
    type: 'basemap', category: 'basemap', pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0,
    i18n: { en: TR.geopol_local.en, es: TR.geopol_local.es, zh: TR.geopol_local.zh, ru: TR.geopol_local.ru } },
  gibs_hls_s30: { name: 'HLS Sentinel-2 couleurs naturelles (30 m)', description: 'Couleurs naturelles Sentinel-2 harmonisées par la NASA (HLS), à 30 m',
    type: 'gibs_wmts', category: 'satellite', date_support: true, min_zoom: 6, native_zoom: 12,
    i18n: { en: TR.gibs_hls_s30.en, es: TR.gibs_hls_s30.es, zh: TR.gibs_hls_s30.zh, ru: TR.gibs_hls_s30.ru } },
  eos_layer: { name: 'Couche EOS sans traduction', description: 'Ajoutée avec une clé EOS', type: 'wms', category: 'thematic', min_zoom: 5 },
};

function element(tag, id) {
  const classes = new Set();
  const el = { tag, id, children: [], dataset: {}, style: {}, title: '', className: '', value: '', _text: '',
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    get textContent() { return this._text; }, set textContent(v) { this._text = v; if (v === '') this.children = []; },
    appendChild(c) { this.children.push(c); return c; }, append(...xs) { this.children.push(...xs); },
    replaceChildren(...xs) { this.children = xs; }, setAttribute() {}, addEventListener() {} };
  return el;
}

function fakeMap() {
  const onceHandlers = {};
  return { zoom: null, center: null, layers: [],
    setView(c, z) { this.center = c; this.zoom = z; return this; }, createPane() { return { style: {} }; },
    getZoom() { return this.zoom; }, getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; },
    setZoom(z) { setTimeout(() => { this.zoom = z; (onceHandlers.zoomend || []).splice(0).forEach(f => f()); }, 2); return this; },
    getBounds() { return { getWest: () => 0, getEast: () => 1, getSouth: () => 0, getNorth: () => 1 }; },
    on() { return this; }, once(ev, fn) { (onceHandlers[ev] = onceHandlers[ev] || []).push(fn); return this; }, off() { return this; },
    addLayer(l) { this.layers.push(l); return this; }, removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; },
    hasLayer(l) { return this.layers.includes(l); }, invalidateSize() {} };
}

async function load(lang) {
  const elements = {}, docListeners = {};
  for (const id of ['layersList', 'activeLayerSelect', 'zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'opacitySlider', 'opacityValue']) {
    elements[id] = element('div', id);
  }
  const cards = () => elements.layersList.children.filter(c => c.className === 'layer-card');
  const state = { lang };
  const layer = (kind, url, opts) => { const l = { kind, url, opts, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, on() { return l; } }; return l; };
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const ctx = {
    window: { i18n: { currentLang: () => state.lang } },
    document: {
      getElementById: id => elements[id] || null, createElement: tag => element(tag),
      querySelector: sel => { const m = /data-layer-id="([^"]+)"/.exec(sel); return m ? cards().find(c => c.dataset.layerId === m[1]) || null : null; },
      querySelectorAll: sel => (sel === '.layer-card' ? cards() : []),
      addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
    },
    location: { href: 'https://geopolanalytics.fr/satellite/', search: '' }, URL,
    L: { map: () => fakeMap(), tileLayer: (u, o) => layer('tile', u, o) },
    protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) },
    fetch: async url => (String(url).includes('/layers?') ? json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)) })
      : { ok: false, status: 404, json: async () => ({ success: false }) }),
    URLSearchParams, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({});
  panel.showToast = () => {};
  await panel.init();
  return { panel, cards, elements, state, fire: ev => (docListeners[ev] || []).forEach(f => f()) };
}

const shown = cards => cards.map(c => [c.dataset.layerId, c.children[0].textContent, c.children[1].textContent]);

test('anglais : cartes et liste de la couche active dans la langue du site', async () => {
  const { cards, elements } = await load('en');
  const hls = shown(cards()).find(c => c[0] === 'gibs_hls_s30');
  assert.deepEqual(hls.slice(1), [TR.gibs_hls_s30.en.name, TR.gibs_hls_s30.en.description]);   // avant : le français
  const option = elements.activeLayerSelect.children.find(o => o.value === 'gibs_hls_s30');
  assert.equal(option.textContent, 'HLS Sentinel-2 natural colour (30 m)');
});

test('chinois et russe : les traductions jointes par le serveur', async () => {
  for (const lang of ['zh', 'ru']) {
    const { cards } = await load(lang);
    assert.equal(shown(cards()).find(c => c[0] === 'geopol_local')[1], TR.geopol_local[lang].name);
  }
});

test('langue changée : cartes et liste redites, sélection gardée', async () => {
  const { panel, cards, elements, state, fire } = await load('en');
  await panel.selectLayer('geopol_local');                                       // fond choisi
  await panel.selectLayer('gibs_hls_s30');
  state.lang = 'es';
  fire('i18n:ready');
  assert.equal(shown(cards()).find(c => c[0] === 'gibs_hls_s30')[1], 'HLS Sentinel-2 color natural (30 m)');
  assert.equal(elements.activeLayerSelect.value, 'gibs_hls_s30');
  assert.ok(cards().find(c => c.dataset.layerId === 'gibs_hls_s30').classList.contains('selected'));
  assert.ok(cards().find(c => c.dataset.layerId === 'geopol_local').classList.contains('selected'));   // le fond choisi aussi
});

test('recherche : le texte affiché et celui du catalogue', async () => {
  const { panel, cards } = await load('en');
  panel.searchLayers('natural colour');                                          // anglais affiché
  assert.equal(cards().find(c => c.dataset.layerId === 'gibs_hls_s30').style.display, 'block');
  panel.searchLayers('couleurs naturelles');                                     // français du catalogue
  assert.equal(cards().find(c => c.dataset.layerId === 'gibs_hls_s30').style.display, 'block');
  assert.equal(cards().find(c => c.dataset.layerId === 'geopol_local').style.display, 'none');
});

test('sans traduction servie (couche EOS, ou français modifié) : le français du catalogue', async () => {
  const { cards } = await load('en');
  assert.deepEqual(shown(cards()).find(c => c[0] === 'eos_layer').slice(1), ['Couche EOS sans traduction', 'Ajoutée avec une clé EOS']);
});
