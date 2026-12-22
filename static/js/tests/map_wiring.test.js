// Câblage de /map : gabarit ↔ scripts ↔ dictionnaires. node --test static/js/tests/map_wiring.test.js
// Audit /map (AUDIT_CARTE_2026-10.md) : ces vérifications statiques auraient attrapé les écarts constatés
// (case 3D sans commande, OSoME rangé dans le mauvais onglet, mise en page codée en dur, clés i18n absentes).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.join(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const TPL = read('templates/geopol_data_map.html');
const BASE = read('templates/base_emma.html');
const MAP_JS = read('static/js/geopol_map.js');
const BATCHES = require('../layer_batches.js');

const idsOf = html => new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]));
const TPL_IDS = idsOf(TPL);

function tabBlock(id) {
  const start = TPL.indexOf(`id="${id}"`);
  assert.ok(start > 0, id);
  const next = TPL.indexOf('<!-- TAB:', start);
  return TPL.slice(start, next > 0 ? next : undefined);
}

test('les lots de couches ne visent que des cases qui existent dans le gabarit', () => {
  for (const mode of ['2d', '3d']) for (const id of BATCHES.allIds(mode))
    assert.ok(TPL_IDS.has(id), `${id} (${mode}) absent du gabarit`);
});

test('les couches du globe sont toutes reliées à une case existante', () => {
  const block = MAP_JS.match(/const GLOBE_LAYER_TOGGLES = \{([\s\S]*?)\};/)[1];
  const pairs = [...block.matchAll(/(\w+):\s*'([^']+)'/g)];
  assert.ok(pairs.length >= 16, 'une entrée par couche du globe');
  for (const [, key, id] of pairs) assert.ok(TPL_IDS.has(id), `${key} → ${id}`);
  // chaque couche du globe a une case : plus de couche « sans commande » (la météo 3D n'en avait pas)
  const G = require('../globe3d.js');
  const layers = Object.keys(new G()._layerDefs);
  for (const l of layers) assert.ok(pairs.some(p => p[1] === l), `couche du globe sans case : ${l}`);
});

test('OSoME est dans l\'onglet Géo (couche 2D et flux 3D), plus dans Environnement', () => {
  const geo = tabBlock('tab-geo'), env = tabBlock('tab-env');
  for (const id of ['toggle-osome', 'toggle-osome-flows', 'osome-stats', 'osome-legend']) {
    assert.ok(geo.includes(`id="${id}"`), `${id} dans tab-geo`);
    assert.ok(!env.includes(`id="${id}"`), `${id} ne doit plus être dans tab-env`);
  }
  assert.ok(env.includes('id="toggle-weather-3d"'), 'météo 3D dans Environnement');
});

test('le curseur « Degré min » est réel : défaut 1 (2 % des nœuds ont un degré ≥ 3 en production)', () => {
  assert.match(TPL, /id="osome-degree-slider"[^>]*min="1"[^>]*value="1"/);
  assert.match(MAP_JS, /degOf\(n\) >= minDeg/);
});

test('mise en page : plus de hauteur d\'en-tête ni de bandeau codée en dur', () => {
  assert.match(TPL, /--header-height: 44px;/);                                   // valeur de repli seulement
  assert.match(TPL, /--ticker-height: 27px;/);
  assert.match(TPL, /\.timeline-bar \{[^}]*bottom: var\(--ticker-height\)/s);
  assert.match(TPL, /\.layer-panel \{[^}]*var\(--ticker-height\)/s);
  assert.match(TPL, /\.sidebar \{[^}]*var\(--ticker-height\)/s);
  assert.match(TPL, /\.fab-alerts \{[^}]*bottom: calc\(var\(--timeline-height\) \+ var\(--ticker-height\)/s);
  assert.match(TPL, /\.source-health \{[^}]*top: calc\(var\(--header-height\)/s);
  assert.doesNotMatch(TPL, /top:44px;left:0;width:100%;height:calc\(100vh - 44px\)/);
  assert.match(read('static/js/ticker-banner.js'), /setProperty\(\s*'--ticker-height'/);
});

test('le panneau pays est fermé au départ', () => {
  assert.match(TPL, /<div class="sidebar hidden" id="sidebar">/);
});

test('chaque gestionnaire inline du gabarit appelle une fonction définie', () => {
  const defined = new Set([
    ...[...MAP_JS.matchAll(/function\s+(\w+)/g)].map(m => m[1]),
    ...[...MAP_JS.matchAll(/window\.(\w+)\s*=/g)].map(m => m[1]),
    ...[...TPL.matchAll(/function\s+(\w+)/g)].map(m => m[1]),
    ...[...TPL.matchAll(/window\.(\w+)\s*=/g)].map(m => m[1]),
    ...[...BASE.matchAll(/function\s+(\w+)/g)].map(m => m[1]),      // fonctions globales de la plateforme (openAlertsModal…)
  ]);
  const called = [...TPL.matchAll(/\son(?:change|click|input|submit)="(?:if\([^)]*\)\s*)?([A-Za-z_][\w.]*)\(/g)].map(m => m[1]);
  assert.ok(called.length > 30);
  const SAT = read('static/js/satellite_intelligence.js');
  for (const fn of new Set(called)) {
    if (fn === 'LayerBatches.toggleMenu') { assert.equal(typeof BATCHES.toggleMenu, 'function'); continue; }
    if (fn.startsWith('window.satIntel.')) {                       // méthodes de SatelliteIntelligenceManager
      assert.match(SAT, new RegExp(`\\b${fn.split('.').pop()}\\(`), `${fn} absente de satellite_intelligence.js`);
      continue;
    }
    assert.ok(defined.has(fn), `${fn} n'est définie nulle part`);
  }
});

test('les clés i18n du gabarit et des lots existent dans les 5 langues', () => {
  const keys = new Set([...TPL.matchAll(/data-i18n(?:-html|-title|-placeholder)?="([^"]+)"/g)].map(m => m[1]));
  for (const b of BATCHES.BATCHES) { keys.add(`map.batch_${b.key}_label`); keys.add(`map.batch_${b.key}_desc`); }
  ['map.batch_button', 'map.batch_none', 'map.batch_custom', 'map.batch_title'].forEach(k => keys.add(k));
  for (const lang of ['fr', 'en', 'es', 'zh', 'ru']) {
    const dict = JSON.parse(read(`static/i18n/${lang}.json`));
    const missing = [...keys].filter(k => k.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), dict) === undefined);
    assert.deepEqual(missing, [], `${lang} : clés manquantes`);
  }
});

test('les scripts sont chargés dans l\'ordre qui convient (aides avant leurs utilisateurs, versions de cache à jour)', () => {
  const order = [...TPL.matchAll(/filename='js\/([\w.]+\.js)'\) \}\}\?v=(\d+)/g)].map(m => m[1]);
  const at = n => order.indexOf(n);
  assert.ok(at('osome_platform_blocs.js') > -1 && at('osome_platform_blocs.js') < at('globe3d.js'));
  assert.ok(at('map_safe.js') > -1 && at('map_safe.js') < at('geopol_map.js'));
  assert.ok(at('geopol_map.js') < at('layer_batches.js'));
  assert.ok(at('satellite_intelligence.js') < at('geopol_map.js'));
});

test('aucun code des nuages ni alias historique ne subsiste (retirés : ~200 lignes mortes)', () => {
  for (const dead of ['_startCloudSat', '_renderCloudCanvas', '_stopCloudSat', 'toggleWeatherLayer', 'toggleWindLayer', 'toggleWeatherHeatmap', '_redrawNarratives'])
    assert.ok(!MAP_JS.includes(dead), dead);
});

test('plus de popup qui insère un texte externe sans échappement (régression C19)', () => {
  // motifs relevés à l'audit : ${p.place}, ${p.country}, href="${p.url}", ${a.source}… ; une interpolation est sûre
  // quand un _escHtml( / _S. la précède sur la même ligne (tooltips : tout le texte est échappé d'un bloc)
  for (const bad of ['${p.place}', '${p.country}', 'href="${p.url}"', '${a.source}', '${p.latest_date', '${p.material}'])
    MAP_JS.split('\n').forEach((line, i) => {
      const at = line.indexOf(bad);
      if (at >= 0) assert.ok(/_escHtml\(|_S\./.test(line.slice(0, at)), `ligne ${i + 1} : interpolation brute ${bad}`);
    });
  assert.doesNotMatch(TPL, /\$\{a\.name\}/);
});

test('alertes : le bouton ouvre la modale de la plateforme, la carte ne redéfinit plus openAlertsModal (C20)', () => {
  // Avant : la carte définissait openAlertsModal pour #alertsModal, mais base_emma.html définit la même fonction
  // (pour #alerts-modal, « MES ALERTES ») dans un script chargé APRÈS : la modale de la carte était inaccessible.
  assert.match(BASE, /function openAlertsModal\(\)/);
  assert.match(BASE, /getElementById\('alerts-modal'\)/);
  assert.doesNotMatch(TPL, /function openAlertsModal/);
  assert.doesNotMatch(TPL, /id="alertsModal"/);
  assert.match(TPL, /class="fab fab-alerts" onclick="openAlertsModal\(\)"/);
});

test('modale « MES ALERTES » : mots-clés et zones saisis par l\'utilisateur échappés', () => {
  const body = BASE.slice(BASE.indexOf('function renderAlertsList'), BASE.indexOf('function submitNewAlert'));
  assert.match(body, /escAlertHtml\(a\.params\.keyword\)/);
  assert.match(body, /escAlertHtml\(a\.params\.zone\)/);
  assert.doesNotMatch(body, /\+ a\.params\.keyword \+/);
  assert.doesNotMatch(body, /\+ a\.type_label \+/);
});


// ── Profils de compte et alertes (audit /map, chantier « réservé aux comptes ») ─────────────────────────────────
const LB_JS = read('static/js/layer_batches.js');
const ECO_TPL = read('templates/economic/alerts.html');
const ECO_JS = read('static/economic/alerts-page.js');

test('profils personnalisés : le menu connaît l\'état de connexion du serveur et l\'ancien gestionnaire a disparu', () => {
  assert.match(TPL, /id="batchMenu"[^>]*data-auth="\{\{ '1' if user_authenticated else '0' \}\}"/);
  assert.doesNotMatch(TPL, /config_manager\.js/);
  assert.doesNotMatch(TPL, /openProfileManager/);
  assert.ok(!fs.existsSync(path.join(ROOT, 'static/js/config_manager.js')), 'config_manager.js est orphelin : supprimé');
});

test('profils personnalisés : un visiteur est invité à se connecter, l\'API de compte est la seule voie d\'écriture', () => {
  assert.match(LB_JS, /openAuthModal\('login'\)/);
  assert.match(LB_JS, /\/auth\/map-profiles/);
  assert.doesNotMatch(LB_JS, /\/api\/geopol\/profiles/);              // l'API partagée (super-admin) n'est plus appelée
  assert.match(LB_JS, /status === 401\) \{ _auth = 'out'/);          // 401 → visiteur
  // un nom de profil est une saisie : textContent, jamais innerHTML
  const renderer = LB_JS.slice(LB_JS.indexOf('function _renderProfiles'), LB_JS.indexOf('function init()'));
  assert.doesNotMatch(renderer, /innerHTML/);
});

test('profils personnalisés : toutes les clés i18n utilisées existent dans les 5 langues', () => {
  const keys = new Set([...LB_JS.matchAll(/'(map\.profiles_[a-z_]+)'/g)].map(m => m[1]));
  assert.ok(keys.size >= 8, 'clés profiles_* repérées dans layer_batches.js');
  for (const lang of ['fr', 'en', 'es', 'zh', 'ru']) {
    const dict = JSON.parse(read(`static/i18n/${lang}.json`));
    const missing = [...keys].filter(k => k.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), dict) === undefined);
    assert.deepEqual(missing, [], `${lang} : clés manquantes`);
  }
});

test('alertes : un visiteur reçoit l\'invitation à se connecter, pas une modale vide ; session expirée gérée', () => {
  const fn = BASE.slice(BASE.indexOf('function openAlertsModal'), BASE.indexOf('function closeAlertsModal'));
  assert.match(fn, /GEOPOL_USER\.authenticated/);
  assert.match(fn, /openAuthModal\('login'/);
  assert.match(BASE, /function openAuthModal\(tab, notice\)/);
  const load = BASE.slice(BASE.indexOf('function loadAlerts'), BASE.indexOf('function escAlertHtml'));
  assert.match(load, /r\.status === 401/);
});

test('alertes : « deleteAlert » et « toggleAlert » de la modale de compte ne masquent plus les fonctions des pages', () => {
  // Avant : base_emma.html (script chargé APRÈS les pages) redéfinissait deleteAlert/toggleAlert et écrasait celles de
  // economic_dashboard_unified.js et du tableau /alerts : leurs boutons « supprimer » appelaient l'API de compte.
  assert.doesNotMatch(BASE, /function deleteAlert\b/);
  assert.doesNotMatch(BASE, /function toggleAlert\b/);
  assert.match(BASE, /function deleteAccountAlert\(/);
  assert.match(BASE, /function toggleAccountAlert\(/);
});

test('alertes : la modale de compte présente aussi les alertes économiques et un réglage e-mail unique', () => {
  assert.match(BASE, /id="eco-alerts-container"/);
  assert.match(BASE, /\/economic\/api\/alerts\?mine=1/);
  assert.match(BASE, /data-i18n="account\.notify_hint"/);                 // texte traduit (5 langues), plus de français en dur
});

test('alertes économiques : plus de réglage e-mail ni de liste d\'indicateurs codée en dur, condition obligatoire', () => {
  assert.doesNotMatch(ECO_TPL, /email-notification|email-address|test-email|save-settings|check-frequency/);
  assert.doesNotMatch(ECO_JS, /email_notification|email-notification|threshold-type/);
  assert.doesNotMatch(ECO_JS, /fed_rate|us_inflation|usd_jpy/);        // indicateurs jamais lus par la tâche
  assert.match(ECO_JS, /\/indicators/);                                // catalogue servi par l'API
  assert.match(ECO_JS, /Choisissez une condition de déclenchement/);
  // GEOPOL_USER est défini APRÈS ce script (base_emma.html) : l'état de connexion se lit à l'usage, jamais au chargement
  assert.match(ECO_JS, /function isAuth\(\)/);
  assert.doesNotMatch(ECO_JS, /const IS_AUTH/);
  // échappement des champs de la liste « Déclenchées » (nom saisi par l'utilisateur)
  const trig = ECO_JS.slice(ECO_JS.indexOf('function renderTriggeredAlert'), ECO_JS.indexOf('// Fonctions utilitaires'));
  assert.doesNotMatch(trig, /\$\{alert\.(alert_name|indicator_id|indicator_type)[^}]*\}(?!\))/);
  assert.match(trig, /escapeHtml\(String\(alert\.alert_name/);
});

test('le dictionnaire i18n est invalidé avec la nouvelle version (i18n.js et son appel dans le gabarit)', () => {
  const v1 = read('static/js/i18n.js').match(/\.json\?v=(\w+)/)[1];
  const v2 = BASE.match(/js\/i18n\.js'\) \}\}\?v=(\w+)/)[1];
  assert.equal(v1, v2);
  assert.notEqual(v1, '20261006a');
});
