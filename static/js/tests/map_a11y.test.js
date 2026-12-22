// Accessibilité du panneau de la carte (audit /map, A9). node --test static/js/tests/map_a11y.test.js
// Avant : onglets <div onclick> inaccessibles au clavier, points d'état distingués par la couleur seule,
// animations qui ignoraient « réduire les animations ».
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.join(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const A = require('../map_a11y.js');
const G = require('../globe3d.js');
const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const DICT = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));
const lookup = (dict, key) => key.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), dict);
const HTML = read('templates/geopol_data_map.html');

// ── Logique clavier ─────────────────────────────────────────────────────────
test('nextTabIndex : flèches (avec boucle), Début, Fin ; autre touche = null', () => {
  assert.equal(A.nextTabIndex('ArrowRight', 0, 5), 1);
  assert.equal(A.nextTabIndex('ArrowRight', 4, 5), 0);       // boucle
  assert.equal(A.nextTabIndex('ArrowLeft', 0, 5), 4);        // boucle
  assert.equal(A.nextTabIndex('ArrowLeft', 3, 5), 2);
  assert.equal(A.nextTabIndex('Home', 3, 5), 0);
  assert.equal(A.nextTabIndex('End', 1, 5), 4);
  assert.equal(A.nextTabIndex('a', 1, 5), null);
  assert.equal(A.nextTabIndex('Tab', 1, 5), null);           // Tab n'est jamais détourné
  assert.equal(A.nextTabIndex('ArrowRight', 0, 0), null);
});

test('statusLabel : un texte pour CHAQUE état, y compris inactif ; l\'infobulle précise l\'emporte', () => {
  const tr = (k, f) => `[${k}] ${f}`;
  for (const state of ['on', 'loading', 'warn', 'err', '']) {
    const label = A.statusLabel(state, tr);
    assert.ok(label && label.length > 2, `état « ${state} » sans texte`);
  }
  assert.equal(A.statusLabel('', tr), '[map.st_off] Inactif');
  assert.equal(A.statusLabel('on', null), 'Actif');                        // sans traducteur : français d'origine
  assert.equal(A.statusLabel('warn', tr, '12 éléments'), '12 éléments');   // le message du chargeur ('{n} éléments') prime
  const labels = new Set(['on', 'loading', 'warn', 'err', ''].map(s => A.statusLabel(s, null)));
  assert.equal(labels.size, 5, 'cinq états, cinq textes distincts');
});

test('reducedMotion : lit la préférence système, jamais d\'exception', () => {
  assert.equal(A.reducedMotion({ matchMedia: q => ({ matches: /reduce/.test(q) }) }), true);
  assert.equal(A.reducedMotion({ matchMedia: () => ({ matches: false }) }), false);
  assert.equal(A.reducedMotion({}), false);
  assert.equal(A.reducedMotion(null), false);
  assert.equal(A.reducedMotion({ matchMedia: () => { throw new Error('boom'); } }), false);
});

// ── Onglets : mini DOM ──────────────────────────────────────────────────────
function makeEl(attrs = {}, classes = []) {
  const el = {
    attrs: { ...attrs }, classes: new Set(classes), handlers: {}, focused: false, id: attrs.id || '',
    getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; },
    setAttribute(n, v) { this.attrs[n] = String(v); },
    addEventListener(t, f) { (this.handlers[t] = this.handlers[t] || []).push(f); },
    focus() { this.focused = true; },
    classList: {
      contains: c => el.classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !el.classes.has(c) : on) el.classes.add(c); else el.classes.delete(c); },
    },
    key(k) {
      const ev = { key: k, prevented: false, preventDefault() { this.prevented = true; } };
      (el.handlers.keydown || []).forEach(h => h(ev));
      return ev;
    },
  };
  return el;
}

function makeDoc() {
  const ids = ['tab-geo', 'tab-signals', 'tab-env', 'tab-mobility', 'tab-satellite'];
  const tabs = ids.map((id, i) => makeEl({ 'data-tab': id }, ['panel-tab'].concat(i === 0 ? ['active'] : [])));
  const panels = Object.fromEntries(ids.map((id, i) => [id, makeEl({ id }, ['tab-content'].concat(i === 0 ? ['active'] : []))]));
  const list = makeEl();
  list.querySelectorAll = () => tabs;
  const doc = {
    querySelector: s => (s === '.panel-tabs' ? list : null),
    getElementById: id => panels[id] || null,
  };
  return { doc, list, tabs, panels, ids };
}

test('initTabs : rôles ARIA, un seul onglet dans l\'ordre de tabulation, panneaux reliés aux onglets', () => {
  const { doc, list, tabs, panels, ids } = makeDoc();
  const ctl = A.initTabs(doc);
  assert.ok(ctl);
  assert.equal(list.getAttribute('role'), 'tablist');
  tabs.forEach((t, i) => {
    assert.equal(t.getAttribute('role'), 'tab');
    assert.equal(t.getAttribute('aria-controls'), ids[i]);
    assert.equal(t.getAttribute('aria-selected'), i === 0 ? 'true' : 'false');
    assert.equal(t.getAttribute('tabindex'), i === 0 ? '0' : '-1');
    assert.equal(panels[ids[i]].getAttribute('role'), 'tabpanel');
    assert.equal(panels[ids[i]].getAttribute('aria-labelledby'), t.id);
    assert.ok(t.id, 'chaque onglet a un id pour aria-labelledby');
  });
  assert.equal(new Set(tabs.map(t => t.id)).size, tabs.length, 'ids d\'onglets uniques');
});

test('initTabs : flèches/Début/Fin déplacent sélection ET focus ; le panneau suit', () => {
  const { doc, tabs, panels, ids } = makeDoc();
  const seen = [];
  A.initTabs(doc, id => seen.push(id));
  const ev = tabs[0].key('ArrowRight');
  assert.equal(ev.prevented, true);
  assert.equal(tabs[1].focused, true);
  assert.equal(tabs[1].getAttribute('aria-selected'), 'true');
  assert.equal(tabs[0].getAttribute('aria-selected'), 'false');
  assert.equal(tabs[1].getAttribute('tabindex'), '0');
  assert.equal(tabs[0].getAttribute('tabindex'), '-1');
  assert.ok(panels['tab-signals'].classes.has('active'));
  assert.ok(!panels['tab-geo'].classes.has('active'));
  tabs[1].key('End');
  assert.equal(tabs[4].getAttribute('aria-selected'), 'true');
  tabs[4].key('ArrowRight');                                  // boucle vers le premier
  assert.equal(tabs[0].getAttribute('aria-selected'), 'true');
  tabs[0].key('ArrowLeft');                                   // et en arrière vers le dernier
  assert.equal(tabs[4].getAttribute('aria-selected'), 'true');
  assert.deepEqual(seen, ['tab-signals', 'tab-satellite', 'tab-geo', 'tab-satellite']);
  assert.equal(ids.filter(id => panels[id].classes.has('active')).length, 1, 'un seul panneau visible');
});

test('initTabs : une touche étrangère (Tab, lettres) n\'est pas interceptée ; select() programmatique sans voler le focus', () => {
  const { doc, tabs, panels } = makeDoc();
  const ctl = A.initTabs(doc);
  assert.equal(tabs[0].key('Tab').prevented, false);
  assert.equal(tabs[0].key('x').prevented, false);
  ctl.select('tab-env');                                      // clic souris / switchTab() : on ne déplace pas le focus
  assert.equal(tabs[2].getAttribute('aria-selected'), 'true');
  assert.equal(tabs[2].focused, false);
  assert.ok(panels['tab-env'].classes.has('active'));
});

test('initTabs sans onglets dans la page : renvoie null sans lever d\'exception', () => {
  assert.equal(A.initTabs({ querySelector: () => null }), null);
});

// ── Câblage dans la page et dans le JS ──────────────────────────────────────
test('gabarit : les onglets sont de vrais <button>, reliés par data-tab, script chargé avant geopol_map.js', () => {
  const block = HTML.slice(HTML.indexOf('<div class="panel-tabs"'), HTML.indexOf('<div class="layer-panel-body">'));
  const buttons = block.match(/<button type="button" class="panel-tab/g) || [];
  assert.equal(buttons.length, 5);
  assert.ok(!/<div class="panel-tab[ "]/.test(block), 'plus de <div> cliquable');
  for (const m of block.matchAll(/data-tab="(tab-[a-z]+)"/g)) {
    assert.ok(HTML.includes(`id="${m[1]}"`), `panneau ${m[1]} introuvable`);
  }
  assert.ok((block.match(/aria-hidden="true"/g) || []).length === 5, 'points décoratifs cachés');
  assert.ok(block.includes('data-i18n-aria-label="map.tabs_label"'));
  const iA = HTML.indexOf('js/map_a11y.js'), iM = HTML.indexOf('js/geopol_map.js');
  assert.ok(iA > 0 && iA < iM, 'map_a11y.js avant geopol_map.js');
});

test('gabarit : focus clavier visible et texte réservé aux lecteurs d\'écran définis', () => {
  assert.match(HTML, /\.panel-tab:focus-visible[\s\S]*?outline:\s*2px solid/);
  assert.match(HTML, /\.sr-only\s*\{[^}]*clip:/);
});

test('gabarit : TOUTE animation CSS est neutralisée sous prefers-reduced-motion', () => {
  const css = HTML.slice(HTML.indexOf('<style'), HTML.indexOf('</style>'));
  const reduce = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce) {\n    .eq-ring'));
  assert.ok(reduce.length > 50, 'bloc global absent');
  const reduceBlock = reduce.slice(0, reduce.indexOf('\n}\n') + 3);
  // Sélecteurs dotés d'une animation infinie (hors @keyframes)
  const animated = [];
  for (const m of css.matchAll(/([^{}@]+)\{([^{}]*animation:[^{}]*)\}/g)) {
    const decl = m[2];
    if (!/infinite/.test(decl)) continue;
    m[1].split(',').map(s => s.trim()).filter(Boolean).forEach(sel => animated.push(sel));
  }
  assert.ok(animated.length >= 6, `animations repérées : ${animated.join(' | ')}`);
  for (const sel of animated) {
    const base = sel.replace(/\.r\d$/, '').replace(/:.*$/, '');
    if (/^\.eq-ring/.test(base) || /^\.spinner/.test(base)) continue;      // couverts (aucune ou ralentie)
    assert.ok(reduceBlock.includes(base), `${sel} : pas neutralisé sous reduced-motion`);
  }
  assert.ok(reduceBlock.includes('.eq-ring'), 'ondes sismiques');
  assert.ok(/\.spinner\s*\{\s*animation-duration/.test(reduceBlock), 'le spinner reste mais ralenti');
});

test('gabarit : chaque état d\'un point a une FORME propre (pas la couleur seule)', () => {
  const rule = state => (HTML.match(new RegExp(`\\.ltoggle-status\\.${state}\\s*\\{([^}]*)\\}`)) || [])[1] || '';
  const base = (HTML.match(/\.ltoggle-status\s*\{([^}]*)\}/) || [])[1] || '';
  assert.match(base, /border:\s*1\.5px solid/, 'inactif = anneau vide');
  assert.match(rule('on'), /background:\s*var\(--success\)/);                // disque plein
  assert.match(rule('warn'), /clip-path:\s*polygon/);                        // triangle
  assert.match(rule('err'), /rotate\(45deg\)/);                              // losange
  assert.match(rule('loading'), /border:\s*1\.5px dashed/);                  // anneau pointillé
});

test('gabarit : aucun point d\'état n\'est « actif » en dur (l\'état vient de la case, jamais du HTML)', () => {
  // Constaté en production : « Alliances » décochée mais son point était vert (classe `on` écrite dans le gabarit),
  // et un lecteur d'écran aurait annoncé « Actif » pour une couche éteinte.
  const hard = [...HTML.matchAll(/<span class="ltoggle-status ([a-z]+)" id="(status-[\w-]+)"/g)].map(m => `${m[2]}=${m[1]}`);
  assert.deepEqual(hard, []);
});

test('geopol_map.js : points d\'état étiquetés, onglets câblés, anomalies sous le seuil en pointillé', () => {
  const src = read('static/js/geopol_map.js');
  assert.match(src, /function _setToggleStatus[\s\S]*?_labelToggleStatus\(el/);
  assert.match(src, /setAttribute\('role', 'img'\)/);
  assert.match(src, /_tabsController = _A\.initTabs\(document\)/);
  assert.match(src, /_initStatusLabels\(\)/);
  assert.match(src, /dashArray:\s*p\.is_top_mover \? '3 3' : null/);
  assert.match(src, /zoomAnimation: false/);                                  // carte Leaflet sans zoom animé si demandé
  assert.match(src, /tab-dot-text/);                                          // « couches actives » dit en texte
});

test('globe 3D : « réduire les animations » = pas de rotation automatique, une seule onde, arcs fixes', () => {
  const calls = [];
  const fake = { _globe: { controls: () => fake.ctrl }, ctrl: { autoRotate: false, autoRotateSpeed: 0 } };
  G.reduced = true;
  try {
    G.prototype.startAutoRotate.call(fake);
    assert.equal(fake.ctrl.autoRotate, false);
    G.reduced = false;
    G.prototype.startAutoRotate.call(fake);
    assert.equal(fake.ctrl.autoRotate, true);
    assert.equal(fake.ctrl.autoRotateSpeed, 0.3);
  } finally { delete G.reduced; }
  assert.equal(typeof G._reducedMotion(), 'boolean');
  const src = read('static/js/globe3d.js');
  assert.match(src, /ringRepeatPeriod\(Globe3DManager\._reducedMotion\(\) \? 0 : 800\)/);
  assert.match(src, /arcDashAnimateTime\(Globe3DManager\._reducedMotion\(\) \? 0 : 2000\)/);
  assert.equal(calls.length, 0);
});

// ── Traductions ─────────────────────────────────────────────────────────────
test('clés d\'accessibilité présentes dans les 5 langues, repli = français du dictionnaire', () => {
  const src = read('static/js/map_a11y.js');
  const used = [...src.matchAll(/\bt\('(map\.\w+)',\s*'([^']*)'\)/g)].map(m => ({ key: m[1], fallback: m[2] }));
  assert.ok(used.length >= 5, `clés repérées : ${used.length}`);
  const html = [...HTML.matchAll(/data-i18n(?:-aria-label)?="(map\.(?:tabs_label|legend_notable|tab_\w+))"/g)].map(m => ({ key: m[1] }));
  const extras = [{ key: 'map.tab_has_active', fallback: 'couches actives' }];
  for (const { key, fallback } of [...used, ...html, ...extras]) {
    for (const l of LANGS) {
      const v = lookup(DICT[l], key);
      assert.ok(typeof v === 'string' && v.length > 0, `${key} absente en ${l}`);
    }
    if (fallback) assert.equal(lookup(DICT.fr, key), fallback, `repli de ${key} ≠ fr.json`);
  }
  assert.notEqual(lookup(DICT.en, 'map.st_off'), lookup(DICT.fr, 'map.st_off'));
});
