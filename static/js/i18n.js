/**
 * GEOPOL i18n Engine — Hybrid approach
 *
 * Static JSON dictionaries for UI strings.
 * Auto-detect browser language, cookie/localStorage override.
 * Attribute-based: data-i18n="key" for textContent,
 *   data-i18n-html="key" for innerHTML (trusted strings only),
 *   data-i18n-placeholder="key", data-i18n-title="key", data-i18n-aria-label="key"
 */
(function () {
  'use strict';

  const SUPPORTED = ['fr', 'en', 'es', 'zh', 'ru'];
  const FALLBACK  = 'fr';
  const CACHE_KEY = 'geopol_i18n_dict';
  const LANG_KEY  = 'geopol_lang';

  // Flag metadata for the language selector
  const LANG_META = {
    fr: { img: '/static/images/flags/fr.png', label: 'Français' },
    en: { img: '/static/images/flags/en.png', label: 'English' },
    es: { img: '/static/images/flags/es.png', label: 'Español' },
    zh: { img: '/static/images/flags/zh.png', label: '中文' },
    ru: { img: '/static/images/flags/ru.png', label: 'Русский' }
  };

  let _currentLang = FALLBACK;
  let _dict = {};
  let _ready = false;

  // ── Detect language ─────────────────────────────────────────
  function detectLang() {
    // 1. Cookie / localStorage explicit choice
    const stored = localStorage.getItem(LANG_KEY);
    if (stored && SUPPORTED.includes(stored)) return stored;

    // 2. Browser language
    const nav = (navigator.language || navigator.userLanguage || '').toLowerCase();
    const short = nav.split('-')[0];
    if (SUPPORTED.includes(short)) return short;

    // 3. Fallback
    return FALLBACK;
  }

  // ── Get nested key from dict ────────────────────────────────
  function t(key) {
    if (!key) return '';
    const parts = key.split('.');
    let val = _dict;
    for (const p of parts) {
      if (val == null) return key; // key not found — return key as-is
      val = val[p];
    }
    return (val != null) ? String(val) : key;
  }

  // ── Apply translations to DOM ───────────────────────────────
  function applyTranslations(root) {
    if (!_ready) return;
    const scope = root || document;

    // textContent
    scope.querySelectorAll('[data-i18n]').forEach(el => {
      const key = el.getAttribute('data-i18n');
      const val = t(key);
      if (val !== key) el.textContent = val;
    });

    // innerHTML (for strings with embedded HTML like bold/spans — trusted only)
    scope.querySelectorAll('[data-i18n-html]').forEach(el => {
      const key = el.getAttribute('data-i18n-html');
      const val = t(key);
      if (val !== key) el.innerHTML = val;
    });

    // placeholder
    scope.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
      const key = el.getAttribute('data-i18n-placeholder');
      const val = t(key);
      if (val !== key) el.placeholder = val;
    });

    // title
    scope.querySelectorAll('[data-i18n-title]').forEach(el => {
      const key = el.getAttribute('data-i18n-title');
      const val = t(key);
      if (val !== key) el.title = val;
    });

    // aria-label (lecteurs d'écran : contrôles sans texte visible, ou dont le texte visible est un symbole)
    scope.querySelectorAll('[data-i18n-aria-label]').forEach(el => {
      const key = el.getAttribute('data-i18n-aria-label');
      const val = t(key);
      if (val !== key) el.setAttribute('aria-label', val);
    });

    // Update html lang attribute
    document.documentElement.lang = _currentLang;

    // Update active flag in selector (hero big flags)
    document.querySelectorAll('.i18n-flag-btn').forEach(btn => {
      const isActive = btn.dataset.lang === _currentLang;
      btn.classList.toggle('active', isActive);
      btn.style.opacity = isActive ? '1' : '.6';
      btn.style.borderColor = isActive ? 'rgba(100,200,255,.8)' : 'rgba(255,255,255,.3)';
      btn.style.boxShadow = isActive ? '0 0 8px rgba(100,200,255,.4)' : 'none';
      btn.style.transform = 'scale(1)';
    });

    // Update compact header dropdown label
    const ddLabel = document.getElementById('i18n-dd-label');
    if (ddLabel) ddLabel.textContent = _currentLang.toUpperCase();
  }

  // Signale aux pages dont le HTML est genere en JS (Investo-Meter...) que le
  // dictionnaire est pret : leur premier rendu a pu utiliser les textes de secours
  function _notifyReady() {
    try { document.dispatchEvent(new CustomEvent('i18n:ready', { detail: { lang: _currentLang } })); } catch (e) { /* vieux navigateur */ }
  }

  // ── Load dictionary ─────────────────────────────────────────
  async function loadDict(lang) {
    // Try localStorage cache first (instant)
    const cacheRaw = localStorage.getItem(CACHE_KEY + '_' + lang);
    if (cacheRaw) {
      try {
        const cached = JSON.parse(cacheRaw);
        if (cached && cached._v) {
          _dict = cached;
          _ready = true;
          applyTranslations();
          _notifyReady();
        }
      } catch (e) { /* invalid cache, fetch fresh */ }
    }

    // Fetch fresh (with version bust)
    try {
      const resp = await fetch(`/static/i18n/${lang}.json?v=20261221`);
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      // Dictionnaire different de la copie locale (ou absente) : les pages qui
      // generent leur HTML en JS doivent re-rendre (evenement i18n:ready)
      let changed = true;
      if (cacheRaw) {
        try { const c = JSON.parse(cacheRaw); delete c._v; changed = JSON.stringify(c) !== JSON.stringify(data); } catch (e) { /* changed */ }
      }
      data._v = Date.now(); // cache version stamp
      _dict = data;
      _ready = true;
      localStorage.setItem(CACHE_KEY + '_' + lang, JSON.stringify(data));
      applyTranslations();
      if (changed) _notifyReady();
    } catch (e) {
      console.warn('[i18n] Failed to load', lang, e);
      // If we have cache, we're still good
      if (!_ready && lang !== FALLBACK) {
        // Fallback to French
        return loadDict(FALLBACK);
      }
    }
  }

  // ── Switch language ─────────────────────────────────────────
  async function switchLang(lang) {
    if (!SUPPORTED.includes(lang)) return;
    _currentLang = lang;
    localStorage.setItem(LANG_KEY, lang);
    _ready = false;
    await loadDict(lang);
  }

  // ── Build flag selector HTML ────────────────────────────────

  // Big flag buttons (hero on index page)
  function _buildFlagButtons(container) {
    container.innerHTML = SUPPORTED.map(lang => {
      const meta = LANG_META[lang];
      const isActive = lang === _currentLang ? ' active' : '';
      return `<button class="i18n-flag-btn${isActive}" data-lang="${lang}"
                title="${meta.label}"
                style="background:rgba(255,255,255,.92);border:2px solid ${isActive ? 'rgba(100,200,255,.8)' : 'rgba(255,255,255,.3)'};border-radius:8px;
                       padding:4px 6px;cursor:pointer;line-height:0;
                       transition:border-color .2s,opacity .2s,transform .2s,box-shadow .2s;
                       opacity:${isActive ? '1' : '.6'};display:inline-flex;align-items:center;
                       box-shadow:${isActive ? '0 0 8px rgba(100,200,255,.4)' : 'none'}"
                onmouseover="this.style.opacity='1';this.style.transform='scale(1.12)';this.style.boxShadow='0 0 10px rgba(100,200,255,.35)'"
                onmouseout="if(!this.classList.contains('active')){this.style.opacity='.6';this.style.boxShadow='none'}else{this.style.boxShadow='0 0 8px rgba(100,200,255,.4)'}this.style.transform='scale(1)'"
              ><img src="${meta.img}" alt="${meta.label}" style="height:36px;width:auto;object-fit:contain;display:block"></button>`;
    }).join('');
    container.querySelectorAll('.i18n-flag-btn').forEach(btn => {
      btn.addEventListener('click', () => switchLang(btn.dataset.lang));
    });
  }

  // Compact dropdown (header)
  function _buildLangDropdown(container) {
    const cur = _currentLang.toUpperCase();
    container.innerHTML = `
      <div class="i18n-dropdown" style="position:relative">
        <button id="i18n-dd-toggle" title="Language"
          style="background:none;border:1px solid rgba(120,180,255,.25);border-radius:4px;
                 color:var(--accent,#64f0c8);font-family:var(--mono);font-size:9px;
                 padding:3px 6px;cursor:pointer;letter-spacing:.08em;
                 display:flex;align-items:center;gap:3px;transition:all .2s"
          onmouseover="this.style.borderColor='rgba(120,180,255,.5)'"
          onmouseout="this.style.borderColor='rgba(120,180,255,.25)'">
          <span id="i18n-dd-label">${cur}</span><span style="font-size:7px;opacity:.6">▾</span>
        </button>
        <div id="i18n-dd-menu"
          style="display:none;position:absolute;top:calc(100% + 4px);right:0;z-index:9999;
                 background:rgba(8,14,28,.95);border:1px solid rgba(120,180,255,.25);
                 border-radius:6px;padding:4px 0;min-width:90px;
                 box-shadow:0 4px 16px rgba(0,0,0,.5);backdrop-filter:blur(8px)">
          ${SUPPORTED.map(lang => {
            const meta = LANG_META[lang];
            const sel = lang === _currentLang;
            return `<div class="i18n-dd-item" data-lang="${lang}"
              style="padding:5px 12px;cursor:pointer;font-family:var(--mono);font-size:9px;
                     letter-spacing:.06em;color:${sel ? '#64f0c8' : 'var(--dim)'};
                     display:flex;align-items:center;gap:6px;transition:all .15s"
              onmouseover="this.style.background='rgba(100,200,255,.08)';this.style.color='#e5f4ff'"
              onmouseout="this.style.background='none';this.style.color='${sel ? '#64f0c8' : 'var(--dim)'}'"
              >${lang.toUpperCase()} <span style="opacity:.5;font-size:8px">${meta.label}</span></div>`;
          }).join('')}
        </div>
      </div>`;

    // Toggle dropdown
    const toggle = container.querySelector('#i18n-dd-toggle');
    const menu = container.querySelector('#i18n-dd-menu');
    toggle.addEventListener('click', e => {
      e.stopPropagation();
      menu.style.display = menu.style.display === 'none' ? 'block' : 'none';
    });
    document.addEventListener('click', () => { menu.style.display = 'none'; });

    // Language switch
    container.querySelectorAll('.i18n-dd-item').forEach(item => {
      item.addEventListener('click', () => {
        switchLang(item.dataset.lang);
        menu.style.display = 'none';
      });
    });
  }

  function buildSelector() {
    // Header — compact dropdown
    const header = document.getElementById('i18n-selector');
    if (header) _buildLangDropdown(header);

    // Hero — big flags (page index)
    const hero = document.getElementById('i18n-hero-selector');
    if (hero) _buildFlagButtons(hero);
  }

  // ── Public API ──────────────────────────────────────────────
  window.i18n = {
    t: t,
    switchLang: switchLang,
    currentLang: () => _currentLang,
    supported: () => SUPPORTED,
    applyTranslations: applyTranslations,
    ready: () => _ready
  };

  // ── Init ────────────────────────────────────────────────────
  _currentLang = detectLang();
  document.addEventListener('DOMContentLoaded', () => {
    buildSelector();
    loadDict(_currentLang);
  });

  // If DOM already loaded (script at bottom of body)
  if (document.readyState !== 'loading') {
    buildSelector();
    loadDict(_currentLang);
  }
})();
