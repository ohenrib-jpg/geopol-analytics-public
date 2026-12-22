/**
 * Classes de puissance des feux actifs FIRMS — UNE table pour la 2D, la 3D et la légende (audit /map, A4).
 *
 * La carte ne montre plus des détections isolées mais des cellules de 0,5° (Flask/modules/satellite/firms_grid.py) :
 * une cellule porte la puissance radiative TOTALE (FRP, en MW) des feux qu'elle contient. Les seuils découpent la
 * distribution réelle du 6 octobre 2026 (58 493 détections → 5 620 cellules : quartiles à 4, 13 et 52 MW, 90 % à 172 MW).
 * La couleur ne porte pas seule l'information : la TAILLE du symbole croît aussi avec la puissance (lisible en niveaux
 * de gris, par un daltonien), et la légende affiche les deux (audit A9).
 *
 *   FirmsStyle.classify(frpTotal)   → classe { key, min, max, color, rgba, label, legendRadius }
 *   FirmsStyle.radius2d(frpTotal)   → rayon du cercle Leaflet (px)
 *   FirmsStyle.size3d(frpTotal)     → taille du point sur le globe
 *   FirmsStyle.CLASSES              → table ordonnée (la légende en est dessinée)
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.FirmsStyle = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  const CLASSES = [
    { key: 'lt10',   min: 0,   max: 10,       color: '#ffd23f', rgba: 'rgba(255,210,63,0.78)', label: '< 10 MW',     legendRadius: 4 },
    { key: '10_50',  min: 10,  max: 50,       color: '#ff9800', rgba: 'rgba(255,152,0,0.84)',  label: '10 – 50 MW',  legendRadius: 5.5 },
    { key: '50_200', min: 50,  max: 200,      color: '#ff4d1a', rgba: 'rgba(255,77,26,0.90)',  label: '50 – 200 MW', legendRadius: 7 },
    { key: 'gte200', min: 200, max: Infinity, color: '#c20000', rgba: 'rgba(194,0,0,0.94)',    label: '≥ 200 MW',    legendRadius: 9 },
  ];

  function classify(frpTotal) {
    const f = Number(frpTotal);
    const v = Number.isFinite(f) && f > 0 ? f : 0;
    for (let i = CLASSES.length - 1; i >= 0; i--) if (v >= CLASSES[i].min) return CLASSES[i];
    return CLASSES[0];
  }

  function log1p10(frp) {
    const f = Number(frp);
    return Math.log10(1 + (Number.isFinite(f) && f > 0 ? f : 0));
  }

  const radius2d = frp => Math.min(14, 3 + 2.2 * log1p10(frp));
  const size3d = frp => 0.07 + Math.min(0.30, log1p10(frp) / 11);

  /** Dessine la légende (une pastille de la taille ET de la couleur de chaque classe) : elle ne peut pas diverger de la carte. */
  function renderLegend(el) {
    if (!el || typeof document === 'undefined') return;
    el.textContent = '';
    CLASSES.forEach(c => {
      const item = document.createElement('span');
      item.className = 'fl-item';
      const dot = document.createElement('i');
      dot.className = 'fl-dot';
      dot.setAttribute('aria-hidden', 'true');
      dot.style.width = dot.style.height = (c.legendRadius * 2) + 'px';
      dot.style.background = c.color;
      item.appendChild(dot);
      item.appendChild(document.createTextNode(c.label));
      el.appendChild(item);
    });
  }

  if (typeof document !== 'undefined') {
    const draw = () => renderLegend(document.getElementById('fires-legend-items'));
    if (document.readyState !== 'loading') draw(); else document.addEventListener('DOMContentLoaded', draw);
  }

  return { CLASSES, classify, radius2d, size3d, renderLegend };
});
