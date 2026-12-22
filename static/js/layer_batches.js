/**
 * Lots de couches de /map : sélection automatique des couches par usage.
 *
 * Audit /map (AUDIT_CARTE_2026-10.md, C23) : le gestionnaire de profils (config_manager.js) ne connaissait que
 * 4 couches d'avant la refonte (entités, séismes, SDR, météo), pointait la météo vers un identifiant inexistant
 * (`toggle-meteo`) et son bouton avait disparu du gabarit. Ces lots reprennent le même besoin sur les couches
 * actuelles : un clic règle d'un coup toutes les cases, en 2D comme en 3D (OSoME → flux en 3D, météo → stations
 * en 3D, etc.). Les lots se définissent ICI, dans une seule table.
 *
 *   LayerBatches.apply('veille')   applique un lot (les couches hors lot sont décochées)
 *   LayerBatches.clear()           décoche tout
 *   LayerBatches.plan('veille', '3d') → { 'toggle-…': true|false } (fonction pure, testée)
 *
 * Profils personnalisés (réservés aux comptes) : « enregistrer SA sélection » est une fonction de compte, les
 * lots intégrés restent ouverts à tous (principe : ne pas être inscrit ne tronque pas les données, être inscrit
 * ajoute des fonctions). Un profil = un nom + des clés de couches LOGIQUES (celles de LAYERS), donc valable en 2D
 * comme en 3D ; stocké par compte côté serveur (/auth/map-profiles). Visiteur : le menu l'indique et propose de
 * se connecter, au lieu de masquer la fonction.
 *
 *   LayerBatches.selection('2d')               → clés des couches cochées (fonction pure : selectionFrom)
 *   LayerBatches.planLayers(['osome'], '3d')    → { 'toggle-…': true|false } (fonction pure, testée)
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.LayerBatches = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  // Couche logique → cases à cocher, par mode (2D : Leaflet ; 3D : globe)
  const LAYERS = {
    entities:       { '2d': ['toggle-geopol-entities'],  '3d': ['toggle-geopol-entities'] },
    narratives:     { '2d': ['toggle-narratives'],       '3d': ['toggle-narratives'] },
    osome:          { '2d': ['toggle-osome'],            '3d': ['toggle-osome-flows'] },
    conflicts:      { '2d': ['toggle-conflicts'],        '3d': ['toggle-conflicts'] },
    local_conflicts:{ '2d': ['toggle-local-conflicts'],  '3d': ['toggle-local-conflicts'] },
    rss_geo:        { '2d': ['toggle-rss-geo'],          '3d': ['toggle-rss-geo'] },
    market:         { '2d': ['toggle-market-anomalies'], '3d': ['toggle-market-anomalies'] },
    climate:        { '2d': ['toggle-climate'],          '3d': ['toggle-weather-3d'] },
    earthquakes:    { '2d': ['toggle-earthquakes'],      '3d': ['toggle-earthquakes'] },
    lightning:      { '2d': ['toggle-lightning'],        '3d': ['toggle-lightning'] },
    sdr:            { '2d': ['toggle-sdr'],              '3d': ['toggle-sdr'] },
    air:            { '2d': ['toggle-airtraffic'],       '3d': ['toggle-airtraffic'] },
    maritime:       { '2d': ['toggle-maritime'],         '3d': ['toggle-maritime'] },
    cables:         { '2d': ['toggle-cables'],           '3d': ['toggle-cables', 'toggle-cable-landings'] },
    fires:          { '2d': ['toggle-fires'],            '3d': ['toggle-fires-3d'] },
    nightlights:    { '2d': ['toggle-nightlights'],      '3d': [] },
    modis:          { '2d': ['toggle-modis'],            '3d': [] },
  };

  // Lots par usage. Les clés i18n : map.batch_<key>_label / map.batch_<key>_desc (static/i18n/*.json).
  // L'imagerie lourde (lumières nocturnes, MODIS) n'est dans aucun lot : à cocher à la main.
  const BATCHES = [
    { key: 'veille',          layers: ['entities', 'narratives', 'conflicts', 'local_conflicts', 'rss_geo', 'osome'],
      label: 'Veille géopolitique', desc: 'Alliances, patterns transnationaux, conflits, tensions locales, presse, réseaux' },
    { key: 'securite',        layers: ['conflicts', 'local_conflicts', 'air', 'maritime', 'sdr'],
      label: 'Sécurité & conflits', desc: 'Conflits armés, tensions locales, trafic aérien et maritime, réseau SDR' },
    { key: 'environnement',   layers: ['climate', 'earthquakes', 'lightning', 'fires'],
      label: 'Environnement & risques naturels', desc: 'Climat, séismes, foudre, feux actifs' },
    { key: 'infrastructures', layers: ['maritime', 'cables', 'air', 'market'],
      label: 'Infrastructures & flux', desc: 'Trafic maritime et aérien, câbles sous-marins, anomalies de marché' },
    { key: 'influence',       layers: ['narratives', 'osome', 'rss_geo', 'entities'],
      label: 'Influence & réseaux sociaux', desc: 'Patterns transnationaux, réseaux OSoME, couverture RSS, alliances' },
  ];

  const STORAGE_KEY = 'geopol_map_batch';

  function allIds(mode) {
    return [].concat(...Object.values(LAYERS).map(l => l[mode] || []));
  }

  /** Cases à cocher / décocher pour une liste de couches logiques dans un mode : { id: bool }. Une case commune à deux
   *  couches reste cochée si l'une l'est ; une clé inconnue est ignorée (profil enregistré avec une version antérieure). */
  function planLayers(layerKeys, mode) {
    mode = mode === '3d' ? '3d' : '2d';
    const out = {};
    allIds(mode).forEach(id => { out[id] = false; });
    (layerKeys || []).forEach(l => ((LAYERS[l] && LAYERS[l][mode]) || []).forEach(id => { out[id] = true; }));
    return out;
  }

  /** Cases à cocher / décocher pour un lot intégré dans un mode : { id: bool }. */
  function plan(batchKey, mode) {
    if (!batchKey) return planLayers([], mode);
    const b = BATCHES.find(x => x.key === batchKey);
    if (!b) throw new Error('Lot inconnu : ' + batchKey);
    return planLayers(b.layers, mode);
  }

  /** Couches logiques actuellement affichées dans un mode, d'après `isChecked(id)` (testable sans DOM).
   *  Une couche sans case dans ce mode (imagerie lourde en 3D) ne peut pas être « cochée » : elle est omise. */
  function selectionFrom(isChecked, mode) {
    mode = mode === '3d' ? '3d' : '2d';
    return Object.keys(LAYERS).filter(l => {
      const ids = LAYERS[l][mode] || [];
      return ids.length > 0 && ids.every(id => isChecked(id));
    });
  }

  // ── Application au DOM (navigateur seulement) ────────────────────────────
  let _applying = false;
  let _current = null;          // clé du lot intégré ('veille'…) ou 'profile:<id>' — null : sélection libre
  let _currentLayers = null;    // couches logiques du lot / profil actif (pour détecter une modification à la main)
  let _currentLabel = null;     // nom d'un profil actif (un lot intégré se traduit par sa clé i18n)

  // Profils du compte. _auth : 'unknown' (pas encore su), 'in' (compte), 'out' (visiteur)
  let _auth = 'unknown';
  let _profiles = [];
  let _profileMax = 10;
  let _profilesLoaded = false;

  function currentMode() {
    const c = typeof document !== 'undefined' && document.getElementById('globe-3d-container');
    return c && c.style.display && c.style.display !== 'none' ? '3d' : '2d';
  }

  function selection(mode) {
    return selectionFrom(id => { const el = document.getElementById(id); return !!(el && el.checked); }, mode || currentMode());
  }

  function _applyPlan(p, key, layers, label) {
    _applying = true;
    try {
      // décocher d'abord (libère les requêtes et le rendu), cocher ensuite
      const ids = Object.keys(p).sort((a, b) => Number(p[a]) - Number(p[b]));
      ids.forEach(id => {
        const el = document.getElementById(id);
        if (!el || el.checked === p[id]) return;
        el.checked = p[id];
        el.dispatchEvent(new Event('change'));            // déclenche le onchange du gabarit (une seule voie d'activation)
      });
    } finally { _applying = false; }
    _current = key || null;
    _currentLayers = key ? layers : null;
    _currentLabel = key ? (label || null) : null;
    try { if (key) localStorage.setItem(STORAGE_KEY, key); else localStorage.removeItem(STORAGE_KEY); } catch (e) { /* stockage indisponible */ }
    _renderState();
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent('layerBatchApplied', { detail: { batch: key || null } }));
  }

  function apply(batchKey) {
    const b = batchKey && BATCHES.find(x => x.key === batchKey);
    _applyPlan(plan(batchKey, currentMode()), batchKey, b ? b.layers : null, null);
  }

  function clear() { apply(null); }

  /** Applique un profil du compte (par id). */
  function applyProfile(id) {
    const prof = _profiles.find(x => String(x.id) === String(id));
    if (!prof) return;
    _applyPlan(planLayers(prof.layers, currentMode()), 'profile:' + prof.id, prof.layers, prof.name);
  }

  /** L'utilisateur coche / décoche à la main : le lot affiché n'est plus « actif » (ses couches ont changé). */
  function _onManualChange() {
    if (_applying || !_current) return;
    const p = planLayers(_currentLayers, currentMode());
    const same = Object.keys(p).every(id => { const el = document.getElementById(id); return !el || el.checked === p[id]; });
    if (!same) { _current = null; _currentLayers = null; _currentLabel = null; _renderState(true); }
  }

  function _tr(key, fallback) {
    try {
      const v = window.i18n && window.i18n.ready() ? window.i18n.t(key) : key;
      return v && v !== key ? v : fallback;
    } catch (e) { return fallback; }
  }

  function _renderState(custom) {
    const btn = document.getElementById('batchBtn');
    const label = btn && btn.querySelector('.batch-btn-label');
    const b = _current && BATCHES.find(x => x.key === _current);
    const isProfile = !!(_current && _current.indexOf('profile:') === 0);
    if (label) {
      if (isProfile) { label.textContent = _currentLabel || _tr('map.profiles_title', 'Mes profils'); label.removeAttribute('data-i18n'); }
      else {
        label.textContent = b ? _tr('map.batch_' + b.key + '_label', b.label) : _tr('map.batch_button', 'Lots');
        if (b) label.removeAttribute('data-i18n'); else label.setAttribute('data-i18n', 'map.batch_button');
      }
    }
    if (btn) btn.classList.toggle('active', !!(b || isProfile));
    document.querySelectorAll('#batchMenu [data-batch]').forEach(el => {
      const on = el.getAttribute('data-batch') === (_current || '');
      el.classList.toggle('active', on);
      el.setAttribute('aria-checked', on ? 'true' : 'false');
    });
    if (custom && btn) btn.title = _tr('map.batch_custom', 'Sélection modifiée à la main');
  }

  function _closeMenu() {
    const menu = document.getElementById('batchMenu'), btn = document.getElementById('batchBtn');
    if (menu) menu.hidden = true;
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }

  function toggleMenu(ev) {
    if (ev) ev.stopPropagation();
    const menu = document.getElementById('batchMenu'), btn = document.getElementById('batchBtn');
    if (!menu) return;
    const open = menu.hidden;
    menu.hidden = !open;
    if (btn) btn.setAttribute('aria-expanded', String(open));
    if (open) {
      if (!_profilesLoaded && _auth !== 'out') loadProfiles();
      const first = menu.querySelector('.batch-item'); if (first) first.focus();
    }
  }

  // ── Profils du compte ────────────────────────────────────────────────────

  function _el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;            // textContent : un nom de profil est une saisie, jamais du HTML
    return e;
  }

  function _openLogin() {
    _closeMenu();
    if (typeof window.openAuthModal === 'function') window.openAuthModal('login');
  }

  function _api(method, url, body) {
    return fetch(url, {
      method, credentials: 'same-origin',
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    }).then(r => r.json().catch(() => ({})).then(data => ({ status: r.status, data })));
  }

  /** Charge les profils du compte ; 401 → visiteur (l'invitation à se connecter remplace la liste). */
  function loadProfiles() {
    return _api('GET', '/auth/map-profiles').then(({ status, data }) => {
      if (status === 401) { _auth = 'out'; _profiles = []; }
      else if (data && data.ok) {
        _auth = 'in'; _profiles = data.profiles || []; _profileMax = data.max || _profileMax; _profilesLoaded = true;
      }
      _renderProfiles();
    }).catch(() => { _renderProfiles(); });
  }

  function _msg(text) {
    const m = document.getElementById('batchProfileMsg');
    if (!m) return;
    m.textContent = text || '';
    m.hidden = !text;
  }

  function saveCurrentAs(name) {
    const layers = selection();
    if (!layers.length) { _msg(_tr('map.profiles_need_layer', 'Cochez au moins une couche avant d\'enregistrer.')); return Promise.resolve(false); }
    return _api('POST', '/auth/map-profiles', { name, layers }).then(({ status, data }) => {
      if (status === 401) { _auth = 'out'; _renderProfiles(); return false; }
      if (!data || !data.ok) { _msg((data && data.error) || _tr('map.profiles_error', 'Enregistrement impossible')); return false; }
      _msg('');
      return loadProfiles().then(() => {
        const saved = _profiles.find(x => x.id === data.profile.id);
        if (saved) {           // la sélection affichée EST ce profil : on le marque actif sans rien re-cocher
          _current = 'profile:' + saved.id; _currentLayers = saved.layers; _currentLabel = saved.name;
          try { localStorage.setItem(STORAGE_KEY, _current); } catch (e) { /* stockage indisponible */ }
          _renderState();
        }
        return true;
      });
    }).catch(() => { _msg(_tr('map.profiles_error', 'Enregistrement impossible')); return false; });
  }

  function deleteProfile(id) {
    return _api('DELETE', '/auth/map-profiles/' + encodeURIComponent(id)).then(({ status }) => {
      if (status === 401) _auth = 'out';
      if (_current === 'profile:' + id) { _current = null; _currentLayers = null; _currentLabel = null; }
      return loadProfiles();
    });
  }

  /** Dessine la section « Mes profils » : liste + formulaire (compte), invitation à se connecter (visiteur). */
  function _renderProfiles() {
    const box = document.getElementById('batchProfiles');
    if (!box) return;
    box.textContent = '';
    box.appendChild(_el('div', 'batch-section', _tr('map.profiles_title', 'Mes profils')));
    box.lastChild.setAttribute('data-i18n', 'map.profiles_title');

    if (_auth === 'out') {
      const lock = _el('div', 'batch-locked');
      const txt = _el('span', 'batch-desc', _tr('map.profiles_locked', 'Enregistrer vos propres profils de couches est réservé aux comptes inscrits.'));
      txt.setAttribute('data-i18n', 'map.profiles_locked');
      const go = _el('button', 'batch-login', _tr('map.profiles_login', 'Se connecter'));
      go.type = 'button'; go.setAttribute('data-i18n', 'map.profiles_login');
      go.addEventListener('click', _openLogin);
      lock.appendChild(txt); lock.appendChild(go);
      box.appendChild(lock);
      _renderState();
      return;
    }
    if (_auth === 'unknown') { box.appendChild(_el('div', 'batch-desc batch-empty', '…')); return; }

    if (!_profiles.length) {
      const empty = _el('div', 'batch-desc batch-empty', _tr('map.profiles_empty', 'Aucun profil enregistré'));
      empty.setAttribute('data-i18n', 'map.profiles_empty');
      box.appendChild(empty);
    }
    _profiles.forEach(prof => {
      const row = _el('div', 'batch-row');
      const item = _el('button', 'batch-item batch-profile');
      item.type = 'button'; item.setAttribute('data-batch', 'profile:' + prof.id); item.setAttribute('role', 'menuitemradio');
      item.appendChild(_el('span', 'batch-name', prof.name));
      item.addEventListener('click', () => { applyProfile(prof.id); _closeMenu(); });
      const del = _el('button', 'batch-del', '×');
      del.type = 'button';
      del.title = _tr('map.profiles_delete', 'Supprimer le profil') + ' : ' + prof.name;
      del.setAttribute('aria-label', del.title);
      del.addEventListener('click', e => { e.stopPropagation(); deleteProfile(prof.id); });
      row.appendChild(item); row.appendChild(del);
      box.appendChild(row);
    });

    if (_profiles.length < _profileMax) {
      const form = _el('form', 'batch-form');
      const input = _el('input', 'batch-input');
      input.type = 'text'; input.maxLength = 40; input.required = true;
      input.placeholder = _tr('map.profiles_name_ph', 'Nom du profil'); input.setAttribute('data-i18n-placeholder', 'map.profiles_name_ph');
      input.setAttribute('aria-label', input.placeholder);
      const ok = _el('button', 'batch-save', _tr('map.profiles_save', 'Enregistrer la sélection'));
      ok.type = 'submit'; ok.setAttribute('data-i18n', 'map.profiles_save');
      form.appendChild(input); form.appendChild(ok);
      form.addEventListener('submit', e => {
        e.preventDefault();
        const name = input.value.trim();
        if (name) saveCurrentAs(name).then(done => { if (done) input.value = ''; });
      });
      box.appendChild(form);
    }
    const msg = _el('div', 'batch-msg'); msg.id = 'batchProfileMsg'; msg.hidden = true; msg.setAttribute('role', 'alert');
    box.appendChild(msg);
    box.appendChild(_el('div', 'batch-desc batch-count', _profiles.length + ' / ' + _profileMax));
    _renderState();
  }

  /** Construit le menu (une fois) et branche les écouteurs. */
  function init() {
    const menu = document.getElementById('batchMenu');
    if (!menu || menu.dataset.ready) return;
    menu.dataset.ready = '1';
    menu.setAttribute('role', 'menu');
    // état de connexion connu du serveur (gabarit) : évite un aller-retour pour afficher l'invitation aux visiteurs
    if (menu.dataset.auth === '0') _auth = 'out';
    BATCHES.forEach(b => {
      const item = document.createElement('button');
      item.type = 'button'; item.className = 'batch-item'; item.setAttribute('data-batch', b.key);
      item.setAttribute('role', 'menuitemradio');
      const name = document.createElement('span'); name.className = 'batch-name';
      name.setAttribute('data-i18n', 'map.batch_' + b.key + '_label'); name.textContent = b.label;
      const desc = document.createElement('span'); desc.className = 'batch-desc';
      desc.setAttribute('data-i18n', 'map.batch_' + b.key + '_desc'); desc.textContent = b.desc;
      item.appendChild(name); item.appendChild(desc);
      item.addEventListener('click', () => { apply(b.key); _closeMenu(); });
      menu.appendChild(item);
    });
    const none = document.createElement('button');
    none.type = 'button'; none.className = 'batch-item batch-none'; none.setAttribute('data-batch', '');
    none.setAttribute('role', 'menuitem');
    const nn = document.createElement('span'); nn.className = 'batch-name';
    nn.setAttribute('data-i18n', 'map.batch_none'); nn.textContent = 'Aucune couche';
    none.appendChild(nn);
    none.addEventListener('click', () => { clear(); _closeMenu(); });
    menu.appendChild(none);
    const profiles = document.createElement('div'); profiles.id = 'batchProfiles'; profiles.className = 'batch-profiles';
    menu.appendChild(profiles);
    _renderProfiles();

    document.addEventListener('click', e => { if (!menu.hidden && !menu.contains(e.target) && e.target.id !== 'batchBtn' && !e.target.closest('#batchBtn')) _closeMenu(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !menu.hidden) { _closeMenu(); const b = document.getElementById('batchBtn'); if (b) b.focus(); } });
    const panel = document.getElementById('layerPanel');
    if (panel) panel.addEventListener('change', _onManualChange);
    if (window.i18n && window.i18n.ready && window.i18n.ready()) window.i18n.applyTranslations(menu);
    _renderState();
    // Changement de langue : le libellé du lot actif et la section profils suivent
    document.addEventListener('i18n:ready', () => { _renderProfiles(); _renderState(); });
    // Bascule 2D ↔ 3D : un lot / profil actif est ré-appliqué (ses couches existent sous une autre forme dans l'autre mode :
    // OSoME → flux, météo → stations, feux → FIRMS 3D) au lieu de rester affiché « actif » avec des cases décochées
    window.addEventListener('mapmodechange', () => {
      if (!_current) return;
      if (_current.indexOf('profile:') === 0) applyProfile(_current.slice(8)); else apply(_current);
    });
  }

  if (typeof document !== 'undefined') {
    if (document.readyState !== 'loading') init();
    else document.addEventListener('DOMContentLoaded', init);
  }

  return { LAYERS, BATCHES, plan, planLayers, selectionFrom, selection, apply, applyProfile, clear, toggleMenu, init,
           allIds, loadProfiles, saveCurrentAs, deleteProfile, current: () => _current };
});
