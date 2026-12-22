/**
 * Confiance des liens OSoME sur la carte (audit /map, A5) — mêmes bandes que la page /osome (OsomeConstellation).
 *
 * La confiance d'un lien est la similarité entre un post et son origine : 0,7 × mots communs + 0,3 × entités nommées
 * (propagation_detector.py). Sous 0,50 elle repose surtout sur des entités partagées : à lire avec prudence. Mesuré le
 * 6 octobre 2026 sur 941 liens : 439 faibles (47 %), 208 moyens, 294 élevés — la carte les traçait tous pareil.
 *
 * La carte masque ou estompe sans jamais supprimer en silence : le compteur dit « n liens sur N ». Un lien faible reste
 * visible quand le filtre est sur « tous », mais en POINTILLÉ et pâle (une forme, pas seulement une couleur : lisible en
 * niveaux de gris). Les seuils sont recopiés de osome_constellation.js : un test vérifie que les deux restent identiques.
 *
 *   OsomeConfidence.band(0.62)              → 'medium'     ('high' ≥ 0,70, 'medium' ≥ 0,50, 'low', 'unknown')
 *   OsomeConfidence.visible(edge, 0.5)      → bool         (un lien sans confiance connue reste affiché)
 *   OsomeConfidence.style(band)             → { alpha, dash }
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.OsomeConfidence = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  const BANDS = { high: 0.70, medium: 0.50 };
  const LEVELS = [
    { value: 0,    key: 'all' },
    { value: 0.50, key: 'medium' },
    { value: 0.70, key: 'high' },
  ];

  function band(value) {
    if (value === null || value === undefined || value === '') return 'unknown';
    const x = Number(value);
    if (!Number.isFinite(x)) return 'unknown';
    return x >= BANDS.high ? 'high' : x >= BANDS.medium ? 'medium' : 'low';
  }

  function visible(edge, minConfidence) {
    const min = Number(minConfidence) || 0;
    if (min <= 0 || !edge) return true;
    if (edge.confidence === null || edge.confidence === undefined) return true;      // confiance inconnue : on ne masque pas
    const c = Number(edge.confidence);
    return !Number.isFinite(c) || c >= min;
  }

  // Opacité (comme la page /osome : 1 / 0,7 / 0,35) et pointillé pour les liens faibles
  const STYLES = {
    high:    { alpha: 1,    dash: null },
    medium:  { alpha: 0.7,  dash: null },
    low:     { alpha: 0.35, dash: '3 6' },
    unknown: { alpha: 0.7,  dash: null },
  };
  const style = b => STYLES[b] || STYLES.unknown;

  return { BANDS, LEVELS, band, visible, style };
});
