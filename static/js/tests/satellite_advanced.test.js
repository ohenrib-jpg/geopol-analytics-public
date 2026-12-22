// Bouton « Couches Copernicus » du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_advanced.test.js
// Audit satellite du 07/12/2026, constat C2, tâche 2.3 (PR S3). Sur l'ancien code (7b35bf3 ; S2 n'a pas changé ce
// bouton), un clic sur le bouton, mode avancé actif, appelait /advanced/disable : il coupait Copernicus pour tous les
// visiteurs. Le bouton dit maintenant où sont les couches ; la coupure est réservée au superadmin, par l'API
// (test_advanced_credentials.py). Les deux premiers tests échouent sur l'ancien code (POST /advanced/disable) ; la
// garde y passe.
//
// Doublures : un document réduit aux éléments du bouton, des réponses d'API aux formes de /satellite/api. Elles
// prouvent la logique, pas l'affichage réel : contrôle au § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');

function element(id) {
  const classes = new Set();
  return {
    id, style: {}, textContent: '', innerHTML: '', onclick: null,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c) },
  };
}

/** Panneau chargé sans carte : seules les méthodes du mode avancé sont appelées. */
function load(status) {
  const fetches = [], toasts = [];
  const elements = {};
  for (const id of ['toggleAdvancedBtn', 'advancedIndicator', 'advancedStatusText', 'advancedModal']) {
    elements[id] = element(id);
  }
  elements.advancedModal.classList.add('hidden');
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const fetch = async (url, opts) => {
    url = String(url);
    fetches.push([url, (opts && opts.method) || 'GET']);
    if (url.includes('/advanced/status')) return json(status);
    if (url.includes('/advanced/disable')) return json({ success: true, message: 'Mode avance desactive' });
    if (url.includes('/layers')) return json({ success: true, layers: {} });
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: { getElementById: id => elements[id] || null, querySelectorAll: () => [] },
    fetch, setTimeout, clearTimeout, URLSearchParams,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({});
  panel.showToast = (message, type) => toasts.push([message, type]);
  panel.loadLayers = async () => {};
  return { panel, fetches, toasts, elements };
}

const settle = () => new Promise(r => setTimeout(r, 10));

test('mode avancé actif : le bouton ne coupe pas Copernicus pour tous, il dit où sont les couches', async () => {
  const { panel, fetches, toasts, elements } = load({ success: true, enabled: true, copernicus_layers_count: 4 });
  await panel.checkAdvancedStatus();
  elements.toggleAdvancedBtn.onclick();
  await settle();
  assert.deepEqual(fetches.filter(([url]) => url.includes('/advanced/disable')), []);   // avant : POST /advanced/disable
  assert.equal(panel.advancedMode, true);
  assert.deepEqual(toasts.at(-1), ['Copernicus actif : 4 couches Copernicus dans la liste des couches', 'info']);
});

test('sans nombre de couches servi : aucun nombre affiché, rien n\'est coupé', async () => {
  const { panel, fetches, toasts, elements } = load({ success: true, enabled: true });
  await panel.checkAdvancedStatus();
  elements.toggleAdvancedBtn.onclick();
  await settle();
  assert.deepEqual(fetches.filter(([url]) => url.includes('/advanced/disable')), []);
  assert.deepEqual(toasts.at(-1), ['Copernicus actif', 'info']);
});

test('garde : Copernicus non configuré, le bouton le dit, sans appel au serveur', async () => {
  const { panel, fetches, toasts, elements } = load({ success: true, enabled: false });
  await panel.checkAdvancedStatus();
  elements.toggleAdvancedBtn.onclick();
  await settle();
  assert.deepEqual(fetches.map(([url]) => url), ['/satellite/api/advanced/status']);
  assert.deepEqual(toasts.at(-1), ['Copernicus non configuré sur ce serveur', 'warning']);
});
