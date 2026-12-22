/**
 * Avis d'accès refusé — commun à toutes les pages.
 *
 * Les routes d'action protégées répondent 401 (connexion requise), 403 (réservé à
 * l'administrateur) ou 429 (quota ou limite de débit atteints) avec un JSON
 * { code: 'AUTH_REQUIRED' | 'FORBIDDEN' | 'QUOTA_EXCEEDED' | 'RATE_LIMITED' }.
 * Beaucoup d'appels existants ignorent ces réponses : ce script enveloppe fetch()
 * et affiche un message bref pour les actions (POST, PUT, DELETE…) refusées.
 * Les lectures (GET) et /auth/ (qui affiche ses propres erreurs) sont ignorés.
 *
 * API : window.GeopolAccess.message(code, data) → texte localisé ;
 *       window.GeopolAccess.notify(code, data)  → affiche l'avis.
 */
(function () {
  'use strict';
  if (window.GeopolAccess || typeof window.fetch !== 'function') return;

  var FALLBACK = {
    AUTH_REQUIRED: 'Connexion requise pour cette action.',
    FORBIDDEN: "Action réservée à l'administrateur.",
    QUOTA_EXCEEDED: 'Quota atteint pour cette action.',
    RATE_LIMITED: 'Trop de requêtes.',
    LOGIN: 'Se connecter',
    RETRY: 'Nouvel essai possible dans'
  };
  var KEYS = {
    AUTH_REQUIRED: 'auth.denied_login',
    FORBIDDEN: 'auth.denied_admin',
    QUOTA_EXCEEDED: 'auth.denied_quota',
    RATE_LIMITED: 'auth.denied_rate',
    LOGIN: 'auth.denied_login_btn',
    RETRY: 'auth.denied_retry'
  };

  function tr(name) {
    try {
      var key = KEYS[name];
      var s = window.i18n && window.i18n.t(key);
      if (s && s !== key) return s;
    } catch (e) { /* dictionnaire pas encore chargé */ }
    return FALLBACK[name];
  }

  function message(code, data) {
    var text = tr(code);
    var wait = data && Number(data.retry_after);
    if ((code === 'QUOTA_EXCEEDED' || code === 'RATE_LIMITED') && wait > 0) {
      text += ' ' + tr('RETRY') + ' ' + (wait >= 120 ? Math.ceil(wait / 60) + ' min' : wait + ' s') + '.';
    }
    return text;
  }

  var box = null, timer = null, lastText = '', lastAt = 0;

  function notify(code, data) {
    if (!FALLBACK[code]) return;
    var text = message(code, data);
    var now = Date.now();
    if (text === lastText && now - lastAt < 4000) return;
    lastText = text; lastAt = now;

    if (!box) {
      box = document.createElement('div');
      box.setAttribute('role', 'status');
      box.setAttribute('aria-live', 'polite');
      box.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);z-index:9500;' +
        'max-width:min(92vw,460px);display:flex;align-items:center;gap:10px;padding:10px 14px;' +
        'background:#10151d;color:#e6edf3;border:1px solid #f0883e;border-radius:6px;' +
        'box-shadow:0 6px 24px rgba(0,0,0,.45);font:12px/1.4 system-ui,sans-serif';
    }
    box.textContent = '';
    var span = document.createElement('span');
    span.textContent = text;
    box.appendChild(span);
    if (code === 'AUTH_REQUIRED' && typeof window.openAuthModal === 'function') {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = tr('LOGIN');
      btn.style.cssText = 'flex-shrink:0;padding:4px 10px;background:transparent;color:#f0883e;' +
        'border:1px solid #f0883e;border-radius:4px;cursor:pointer;font:inherit';
      btn.onclick = function () { hide(); window.openAuthModal('login'); };
      box.appendChild(btn);
    }
    if (!box.parentNode) document.body.appendChild(box);
    clearTimeout(timer);
    timer = setTimeout(hide, 6000);
  }

  function hide() {
    if (box && box.parentNode) box.parentNode.removeChild(box);
  }

  function isWatched(input, init) {
    var method = (init && init.method) || (input && typeof input === 'object' && input.method) || 'GET';
    if (/^(GET|HEAD)$/i.test(method)) return false;
    var url = typeof input === 'string' ? input : (input && input.url) || '';
    try {
      var u = new URL(url, window.location.href);
      if (u.origin !== window.location.origin) return false;
      // module qui affiche lui-même ses refus
      return u.pathname.indexOf('/auth/') !== 0;
    } catch (e) {
      return false;
    }
  }

  var nativeFetch = window.fetch;
  window.fetch = function (input, init) {
    var promise = nativeFetch.apply(this, arguments);
    if (!isWatched(input, init)) return promise;
    return promise.then(function (resp) {
      if (resp.status === 401 || resp.status === 403 || resp.status === 429) {
        resp.clone().json().then(function (d) {
          if (d && d.code) notify(d.code, d);
        }).catch(function () { /* réponse non JSON : rien à signaler */ });
      }
      return resp;
    });
  };

  window.GeopolAccess = { message: message, notify: notify };
})();
