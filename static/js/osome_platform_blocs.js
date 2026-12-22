/**
 * Blocs idéologiques / culturels des plateformes sociales — placement SYMBOLIQUE sur la carte et le globe.
 *
 * Il est très difficile de géolocaliser des posts ; on procède de façon empirique. Les sources sociales du
 * système ont été choisies pour refléter « naturellement » les blocs de pensée et de culture dominants,
 * quelles que soient les opinions politiques nationales : chaque plateforme représente donc le bloc
 * dominant de SES utilisateurs, et son point d'ancrage est la capitale (ou le pôle) de ce bloc.
 * Ce n'est JAMAIS la localisation d'un compte ou d'un post (audit /map, A5 : la légende le dit).
 *
 * Source unique pour la 2D (static/js/geopol_map.js) et la 3D (static/js/globe3d.js).
 * Ajouter une plateforme : une ligne dans BLOCS (les noms inconnus tombent sur « Autres », en pleine mer).
 *
 *   OSOME_PLATFORM_BLOCS.resolve('Mastodon') → { key, lat, lng, label, bloc, color, known }
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.OSOME_PLATFORM_BLOCS = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  const BLOCS = {
    // — Blocs non occidentaux (le contrepoint voulu : Chine, Russie, Eurasie / Moyen-Orient)
    weibo:      { lat: 39.90, lng: 116.40,  label: 'Weibo',        bloc: 'Bloc sinophone (Chine)',                   color: '#e6162d' },
    vkontakte:  { lat: 55.75, lng:  37.62,  label: 'VKontakte',    bloc: 'Bloc russophone (Russie)',                 color: '#4a76a8' },
    telegram:   { lat: 25.20, lng:  55.27,  label: 'Telegram',     bloc: 'Eurasie / Moyen-Orient',                   color: '#29a9eb' },
    // — Bloc occidental, décliné par culture dominante
    mastodon:   { lat: 52.52, lng:  13.40,  label: 'Mastodon',     bloc: 'Occident — Europe (Fédiverse)',            color: '#6364ff' },
    bluesky:    { lat: 40.71, lng: -74.01,  label: 'Bluesky',      bloc: 'Occident — Amérique du Nord',              color: '#0085ff' },
    youtube:    { lat: 34.05, lng: -118.24, label: 'YouTube',      bloc: 'Plateforme mondiale (Occident dominant)',  color: '#ff3b3b' },
    hackernews: { lat: 37.77, lng: -122.42, label: 'Hacker News',  bloc: 'Tech anglo-américaine',                    color: '#ff6600' },
    reddit:     { lat: 41.88, lng:  -87.63, label: 'Reddit',       bloc: 'Forums anglophones',                       color: '#ff4500' },
    twitter:    { lat: 30.27, lng:  -97.74, label: 'X / Twitter',  bloc: 'Occident — Amérique du Nord',              color: '#9aa4b2' },
    gab:        { lat: 40.44, lng:  -79.99, label: 'Gab',          bloc: 'Droite américaine alternative',            color: '#21cf7a' },
    truth:      { lat: 27.77, lng:  -82.64, label: 'Truth Social', bloc: 'Droite américaine',                        color: '#5448ee' },
    quora:      { lat: 37.42, lng: -122.10, label: 'Quora',        bloc: 'Tech anglo-américaine',                    color: '#b92b27' },
    // — Presse et expertise
    thinktank:  { lat: 38.90, lng:  -77.04, label: 'Think tanks',  bloc: 'Think tanks transatlantiques',             color: '#1f77b4' },
    rss:        { lat: 48.86, lng:   2.35,  label: 'RSS / Flux',   bloc: 'Presse (flux RSS)',                        color: '#f59e0b' },
  };

  const ALIASES = {
    vk: 'vkontakte', 'vk.com': 'vkontakte',
    x: 'twitter', nitter: 'twitter', 'x.com': 'twitter',
    'hacker news': 'hackernews', hacker_news: 'hackernews', hn: 'hackernews',
    think_tank: 'thinktank', 'think tank': 'thinktank', 'think tanks': 'thinktank',
    'rss/flux': 'rss', 'rss / flux': 'rss',
    truthsocial: 'truth', 'truth social': 'truth',
  };

  // Plateforme absente de la table : aucun bloc ne lui est prêté, elle reste « non classée » en plein Atlantique
  const UNKNOWN = { lat: 0, lng: -30, label: 'Autres', bloc: 'Non classé', color: '#8892a6' };

  function norm(name) { return String(name == null ? '' : name).trim().toLowerCase(); }

  function hash(str) {
    let h = 0;
    for (let i = 0; i < str.length; i++) h = ((h << 5) - h + str.charCodeAt(i)) | 0;
    return Math.abs(h);
  }

  function prettify(name) {
    const t = String(name == null ? '' : name).trim();
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : UNKNOWN.label;
  }

  /** Bloc d'une plateforme ; une plateforme inconnue garde SON nom (jamais « Autres » pour un nom connu des données). */
  function resolve(name) {
    const raw = norm(name);
    const key = ALIASES[raw] || raw;
    const b = BLOCS[key];
    if (b) return Object.assign({ key, known: true }, b);
    // Plusieurs plateformes inconnues ne se superposent pas : décalage déterministe autour du point « Autres »
    const a = (hash(key) % 360) * Math.PI / 180;
    return {
      key: key || 'unknown', known: false,
      lat: UNKNOWN.lat + 6 * Math.sin(a), lng: UNKNOWN.lng + 9 * Math.cos(a),
      label: key && key !== 'unknown' ? prettify(name) : UNKNOWN.label,
      bloc: UNKNOWN.bloc, color: UNKNOWN.color,
    };
  }

  /** Hex #rrggbb → 'rgba(r,g,b,a)' (couleurs d'arcs et de légende). */
  function rgba(hex, alpha) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
    if (!m) return 'rgba(136,146,166,' + alpha + ')';
    const n = parseInt(m[1], 16);
    return 'rgba(' + (n >> 16) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }

  return { BLOCS, ALIASES, UNKNOWN, resolve, rgba, norm };
});
