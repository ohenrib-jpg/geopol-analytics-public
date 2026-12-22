/**
 * Traduction des textes produits par le JavaScript de /map (popups, messages d'état, infobulles).
 *
 * Audit /map, A8 : le gabarit passait par i18n.js (attributs data-i18n) mais aucun texte généré par le JS ne le faisait :
 * popups, panneau pays et messages d'état restaient en français quelle que soit la langue choisie.
 *
 *   MapI18n.tr(key, fallback, vars)   texte traduit (dictionnaire i18n.js, 5 langues) ou, à défaut, `fallback` ;
 *                                     les {nom} du texte sont remplacés par vars.nom
 *   MapI18n.num(v, digits, signed)    nombre formaté selon la langue de la page (« 3,50 » / « 3.50 »), « + » facultatif
 *   MapI18n.format(text, vars)        remplacement des {nom} seul
 *   MapI18n.lang()                    langue de la page (dates : toLocaleString(lang))
 *
 * Les valeurs insérées dans un texte restent à échapper par l'appelant (MapSafe.escHtml) quand le résultat va dans du HTML.
 * Le repli (fallback) est le texte français d'origine : sans dictionnaire (hors ligne, Node), l'affichage reste correct.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.MapI18n = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  function format(text, vars) {
    return String(text).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined && vars[k] !== null ? vars[k] : m));
  }

  function lookup(key) {
    try {
      const i18n = typeof window !== 'undefined' ? window.i18n : null;
      if (i18n && i18n.ready && i18n.ready()) {
        const v = i18n.t(key);
        if (v && v !== key) return v;
      }
    } catch (e) { /* dictionnaire indisponible : repli */ }
    return null;
  }

  function tr(key, fallback, vars) {
    const found = lookup(key);
    return format(found !== null ? found : fallback, vars);
  }

  function lang() {
    try { return (typeof document !== 'undefined' && document.documentElement.lang) || 'fr'; } catch (e) { return 'fr'; }
  }

  function num(v, digits, signed) {
    const n = Number(v);
    if (!Number.isFinite(n)) return '';
    const d = digits === undefined ? 2 : digits;
    let s;
    try { s = n.toLocaleString(lang(), { minimumFractionDigits: d, maximumFractionDigits: d }); }
    catch (e) { s = n.toFixed(d); }
    return signed && n > 0 ? '+' + s : s;
  }

  return { tr, num, format, lang };
});
