"""
Flask/services/report_resources.py
Ressources EFFECTIVEMENT mobilisées par un rapport (lot 1 du 15 octobre 2026, point 4).

La notice méthodologique d'un rapport doit dire ce qui a servi, pas ce que la plateforme sait faire : un lecteur ne doit pas croire
que tous les modules de GEOPOL interviennent à chaque génération. Elle distingue trois couches :
  1. données sources     — ce que GEOPOL a lu ou relevé : articles, données de marché publiées, documents de la base documentaire,
                           observations satellite (insérées par le système, JAMAIS lues par le modèle) ;
  2. analyses dérivées   — résultats calculés par GEOPOL à partir de ces données (Fear & Greed, Facteur Z, Quant Lab, ESI, théorie
                           des jeux, Intelligence Engine, Pattern Engine…), listés seulement s'ils figurent dans le texte transmis ;
  3. synthèse du rapport — le modèle, ce qui lui a été transmis, ce qui a été retenu, les limites de couverture.

Le générateur de rapport remplit un dictionnaire `resources` pendant qu'il construit le prompt (`_build_augmented_prompt`) :
  snapshot_used   identifiants des sections du cliché de marché écrites dans le prompt (`format_snapshot_for_prompt(used=…)`)
  sentiment_stats les statistiques de sentiment du corpus sont dans le prompt
  rag_docs        nombre de documents de la base documentaire cités dans le prompt
  rag_summary     le contexte structuré de la base documentaire est dans le prompt
  intelligence    l'Intelligence Engine a fourni des événements stratégiques / liens inter-domaines
  pattern         le Pattern Engine a fourni des précédents causaux validés
  prompt_chars    taille du texte transmis au modèle
Un `resources` absent (None) signifie « on ne sait pas ce qui a été transmis » : la notice le dit au lieu de l'inventer.
"""

from typing import Dict, List, Optional

try:
    from Flask.services.report_labels import labels
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services.report_labels import labels

# Sections du cliché de marché : données publiées par des tiers, relevées telles quelles ...
SOURCE_SECTIONS = ('indices', 'commodities', 'vix', 'fear_greed_crypto', 'macro_weo', 'macro_credit_gap', 'macro_reer',
                   'macro_property', 'macro_credit_total', 'energy_mix', 'energy_france_realtime')
# ... et résultats calculés par GEOPOL à partir de données
DERIVED_SECTIONS = ('fear_greed_market', 'facteur_z', 'facteur_z_sectors', 'flux_risk', 'energy_security', 'maslow_pyramid',
                    'carry_trade', 'cascade', 'correlations', 'regime', 'logistics', 'transit_volumes', 'rss_maritime', 'game_theory')

# Figures dont les données n'entrent PAS dans le texte transmis au modèle (séries sur trois mois, chronologie, répartition par thème)
FIGURES_NOT_READ = ('market_indices', 'commodities_evolution', 'sentiment_timeline', 'theme_distribution')
FIGURE_LABEL = {'market_indices': 'fig_market_indices', 'commodities_evolution': 'fig_commodities_evolution',
                'sentiment_timeline': 'fig_sentiment_timeline', 'theme_distribution': 'fig_theme_distribution'}


def _names(keys: List[str], L: dict) -> str:
    return ', '.join(L[f'res_{k}'] for k in keys)


def used_sections(resources: Optional[dict]) -> List[str]:
    """Sections du cliché réellement transmises, sans doublon, dans l'ordre."""
    seen: List[str] = []
    for k in (resources or {}).get('snapshot_used') or []:
        if k not in seen:
            seen.append(k)
    return seen


def uses(resources: Optional[dict], *sections: str) -> bool:
    used = used_sections(resources)
    return any(s in used for s in sections)


def describe(resources: Optional[dict], *, lang: str, stats: dict, snapshot: Optional[dict], model: str, fallback_from: str = '',
             figure_ids: Optional[List[str]] = None, satellite_places: Optional[List[str]] = None,
             cited_articles: int = 0, selected: int = 0, data_refs: int = 0, chains: int = 0,
             citation_check: Optional[dict] = None) -> Dict[str, List[str]]:
    """{'source': [phrases], 'derived': [phrases], 'synth': [phrases]} : une phrase par ressource effectivement mobilisée.
    Une couche vide est possible (le rendu ne l'affiche pas)."""
    L = labels(lang)
    used = used_sections(resources)
    ts = ((snapshot or {}).get('snapshot_at') or '')[:16].replace('T', ' ') or '—'
    source: List[str] = []
    derived: List[str] = []
    synth: List[str] = []

    # 1. données sources
    if stats.get('selected'):
        if stats.get('window_hours'):
            source.append(L['ml_articles'].format(selected=stats['selected'], pool=stats.get('pool', stats['selected']),
                                                  hours=stats['window_hours'],
                                                  off_topic=stats.get('off_topic', 0) + stats.get('excluded_topics', 0),
                                                  duplicates=stats.get('duplicates', 0)))
        else:
            source.append(L['ml_articles_nowin'].format(selected=stats['selected']))
    market = [k for k in used if k in SOURCE_SECTIONS]
    if market:
        source.append(L['ml_market'].format(ts=ts, list=_names(market, L)))
    n_rag = int((resources or {}).get('rag_docs') or 0)
    if n_rag:
        source.append(L['ml_rag'].format(n=n_rag))
    if satellite_places:
        source.append(L['ml_satellite'].format(places=', '.join(satellite_places)))

    # 2. analyses dérivées (seulement celles qui figurent dans le texte transmis)
    names = [k for k in used if k in DERIVED_SECTIONS]
    items = [L[f'res_{k}'] for k in names]
    if resources:
        if resources.get('sentiment_stats'):
            items.append(L['res_sentiment_stats'])
        if resources.get('rag_summary'):
            items.append(L['res_rag_context'])
        if resources.get('intelligence'):
            items.append(L['res_intelligence'])
        if resources.get('pattern'):
            items.append(L['res_pattern'])
    if items:
        derived.append(', '.join(items) + '.')
    figures = list(figure_ids or [])
    if figures:
        text = L['ml_figs'].format(n=len(figures))
        unread = [L[FIGURE_LABEL[f]] for f in figures if f in FIGURES_NOT_READ]
        if unread:
            text += L['ml_figs_unread'].format(unread=', '.join(unread))
        derived.append(text)

    # 3. synthèse
    if model:
        synth.append(L['ml_model_fb'].format(model=model, origin=fallback_from) if fallback_from else L['ml_model'].format(model=model))
    chars = int((resources or {}).get('prompt_chars') or 0)
    if chars >= 1000:
        synth.append(L['ml_sent'].format(k=round(chars / 1000)))
    if selected:
        text = L['ml_retained'].format(cited=cited_articles, selected=selected, pct=round(100 * cited_articles / selected))
        if data_refs:
            text += L['ml_retained_data'].format(data=data_refs)
        if chains:
            text += L['ml_retained_chains'].format(chains=chains)
        synth.append(text)
    if chains:
        synth.append(L['ml_causal'])
    cc = citation_check or {}
    if cc.get('checked') is not None and 'error' not in cc:
        synth.append(L['ml_qa'].format(flagged=cc.get('flagged_total', 0), checked=cc.get('checked', 0)))
    if resources is None and snapshot:
        synth.append(L['ml_unknown'])
    return {'source': source, 'derived': derived, 'synth': synth}
