/**
 * Utilitaires d'insertion sûre pour la carte /map (audit /map, C19-C20).
 *
 * Les popups, info-bulles et le modal d'alertes insèrent des textes venus de sources externes (USGS, GDELT,
 * ACLED, flux RSS, noms d'alertes saisis par n'importe quel visiteur) : tout passe par ces fonctions.
 * Mêmes règles que static/js/osome_constellation.js (escapeHtml, safeUrl), éprouvées par ses tests.
 *
 *   MapSafe.escHtml(x)     texte → HTML (contenu ET attribut entre guillemets)
 *   MapSafe.safeUrl(u)     '' sauf http(s) absolu sans espace ni guillemet
 *   MapSafe.safeColor(c,f) couleur CSS sûre (#hex, rgb[a](), hsl[a]()) ou repli f
 *   MapSafe.sanitizeHtml(h) HTML d'un serveur de confiance limitée → balises de mise en forme seulement
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.MapSafe = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

  function escHtml(v) {
    if (v === null || v === undefined) return '';
    return String(v).replace(/[&<>"']/g, ch => ESC[ch]);
  }

  function safeUrl(u) {
    if (typeof u !== 'string') return '';
    return /^https?:\/\/[^\s"'<>`]+$/i.test(u.trim()) ? u.trim() : '';
  }

  function safeColor(c, fallback) {
    const s = String(c == null ? '' : c).trim();
    const ok = /^#[0-9a-f]{3,8}$/i.test(s)
      || /^(rgb|hsl)a?\(\s*[0-9.%\s,\/-]+\)$/i.test(s)
      || /^[a-z]{3,20}$/i.test(s);                       // couleurs nommées (red, orange…)
    return ok ? s : (fallback || '#888');
  }

  const ALLOWED_TAGS = new Set(['B', 'STRONG', 'I', 'EM', 'U', 'BR', 'P', 'DIV', 'SPAN', 'H3', 'H4', 'H5', 'UL', 'OL', 'LI',
    'TABLE', 'TBODY', 'THEAD', 'TR', 'TD', 'TH', 'SMALL', 'A', 'HR']);
  const ALLOWED_ATTRS = new Set(['style', 'class', 'href', 'target', 'rel', 'title', 'colspan', 'rowspan']);

  /** Nettoie un fragment HTML (navigateur : DOMParser). Hors navigateur, tout est échappé. */
  function sanitizeHtml(html) {
    if (typeof DOMParser === 'undefined') return escHtml(html);
    const doc = new DOMParser().parseFromString('<body>' + String(html == null ? '' : html) + '</body>', 'text/html');
    (function walk(node) {
      Array.from(node.childNodes).forEach(ch => {
        if (ch.nodeType === 8) { node.removeChild(ch); return; }          // commentaires
        if (ch.nodeType !== 1) return;                                     // texte : conservé
        if (!ALLOWED_TAGS.has(ch.tagName)) {                               // balise inconnue : texte seul (script/style/iframe → rien)
          if (['SCRIPT', 'STYLE', 'IFRAME', 'OBJECT', 'EMBED', 'LINK', 'META', 'SVG', 'MATH', 'FORM', 'INPUT', 'BUTTON', 'TEXTAREA', 'SELECT'].includes(ch.tagName)) {
            node.removeChild(ch);
          } else {
            walk(ch);                                                      // d'abord nettoyer le sous-arbre, puis le déplier
            while (ch.firstChild) node.insertBefore(ch.firstChild, ch);
            node.removeChild(ch);
          }
          return;
        }
        Array.from(ch.attributes).forEach(at => {
          const n = at.name.toLowerCase();
          if (!ALLOWED_ATTRS.has(n) || n.startsWith('on')) { ch.removeAttribute(at.name); return; }
          if (n === 'href' && !safeUrl(at.value)) ch.removeAttribute(at.name);
          if (n === 'style' && /expression\s*\(|url\s*\(|javascript:|@import|behavior\s*:/i.test(at.value)) ch.removeAttribute(at.name);
        });
        if (ch.tagName === 'A') { ch.setAttribute('target', '_blank'); ch.setAttribute('rel', 'noopener noreferrer'); }
        walk(ch);
      });
    })(doc.body);
    return doc.body.innerHTML;
  }

  return { escHtml, safeUrl, safeColor, sanitizeHtml };
});
