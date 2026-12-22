// Textes propres au panneau satellite dans la langue du site (static/js/satellite.js) :
// node --test static/js/tests/satellite_panel_i18n.test.js
// Audit satellite de décembre 2026, 3.10 (S26, § 34). Constat sur l'ancien code (3ef3f5c) : messages, badges, fenêtres
// et barres du panneau étaient en français quelle que soit la langue. Les quatre tests y échouent (satT n'existe pas).
//
// Doublures : le moteur de langue du site réduit à `currentLang` et `t`, sur les vrais dictionnaires de la branche
// (static/i18n/*.json) ; une carte et un DOM réduits. Elles prouvent la logique ; test_panel_i18n.py garde la
// concordance des dictionnaires avec le code ; l'affichage est vu au § 34.4 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const DICT = lang => JSON.parse(fs.readFileSync(path.join(ROOT, `static/i18n/${lang}.json`), 'utf8'));

function context(lang) {
  const dict = DICT(lang);
  const t = key => key.split('.').reduce((v, k) => (v == null ? v : v[k]), dict) ?? key;
  const ctx = { window: { i18n: { currentLang: () => lang, t } }, document: { getElementById: () => null, querySelectorAll: () => [] },
    URLSearchParams, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} }, console: { log() {}, error() {}, warn() {} } };
  vm.createContext(ctx);
  vm.runInContext(SRC + '\n;globalThis.__satT = satT;', ctx);
  return ctx;
}

test('les textes du panneau suivent la langue : anglais, chinois, russe ; valeurs insérées', () => {
  const en = context('en'), zh = context('zh'), ru = context('ru');
  assert.equal(en.__satT('layers_available', '{n} couches disponibles', { n: 49 }), '49 layers available');
  assert.equal(zh.__satT('fr_none', 'Aucun feu actif détecté dans cette zone ({hours} dernières heures)', { hours: 24 }), '该区域未探测到活跃火点（过去 24 小时）');
  assert.equal(ru.__satT('cdse_not_configured', 'Copernicus non configuré sur ce serveur', {}), 'Copernicus не настроен на этом сервере');
});

test('en français, ou sans traduction, le texte français du code', () => {
  const fr = context('fr'), en = context('en');
  assert.equal(fr.__satT('layers_available', '{n} couches disponibles', { n: 3 }), '3 couches disponibles');
  assert.equal(en.__satT('cle_absente', 'Texte français de repli {x}', { x: 1 }), 'Texte français de repli 1');
});

test('lecture d\'un point en anglais : intervalle, point décimal, kelvins et degrés, ligne de la date', () => {
  const en = context('en');
  const P = en.window.SatellitePanel;
  const lines = P._valueLines({ name: 'VIIRS NOAA-21 Thermique I5 (Nuit)', i18n: { en: { name: 'VIIRS NOAA-21 Thermal I5 (Night)' } } }, {
    success: true, state: 'value', date: '2026-12-07', served_check: 'verified', pixel_m: 265,
    colormap: { name: 'VIIRS_Brightness_Temp_BandI5' },
    reading: { kind: 'interval', units: 'K', min: 280.3, max: 281.0, min_closed: false, max_closed: true } });
  assert.deepEqual(JSON.parse(JSON.stringify(lines)), ['VIIRS NOAA-21 Thermal I5 (Night)', '280.3 to 281 K (7.15 to 7.85 °C)',
    'image of 07/12/2026 · pixel of about 265 m · official GIBS table VIIRS_Brightness_Temp_BandI5']);
});

test('classes et santé des sources en chinois', () => {
  const zh = context('zh');
  const P = zh.window.SatellitePanel;
  assert.equal(P._classFr('Flood'), '洪水');
  assert.equal(P._classFr('Some New Class'), 'Some New Class（NASA 标签）');
  const panel = new P({});
  const tip = panel._sourceHealthDetail('gibs', { verified: 27, layers_checked: 29, no_data: ['gibs_x'] }, '2026-12-09T15:00:00Z');
  assert.equal(tip, '29 个图层中 27 个的提供图像已核实\n无图像：gibs_x\n测量于 2026-12-09 15:00 UTC');
});
