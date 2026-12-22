# Flask/lib/intelligence_engine.py
"""
Intelligence Engine — Phase 1-3

Fournit le contexte stratégique enrichi pour les rapports IA :
  - Événements stratégiques actifs (avec persistence score / inertie)
  - Pont cross-domaine (top events des autres domaines)
  - Chaînes causales automatiques (co-occurrences cross-domaines)

Appelé par report_generator._build_augmented_prompt() pour injecter
le contexte inter-domaines dans le prompt LLM.
"""

import logging
import math
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────

# Mapping report_type → domain pour filtrage
REPORT_DOMAIN_MAP = {
    'geopolitique':           'geopolitique',
    'economique':             'economique',
    'securite':               'securite',
    'synthese':               None,   # synthèse = tous les domaines
    'oracle':                 None,
    'economique-strategique': None,   # cross-domaine : éco + stratégique → tous
    'geopolitique-securite':  None,   # cross-domaine : géopol + sécu → tous
}

# Labels lisibles pour les types d'événements
EVENT_TYPE_LABELS = {
    'conflict_escalation': 'Escalade conflictuelle',
    'diplomatic_crisis':   'Crise diplomatique',
    'sanctions_pressure':  'Pression sanctions',
    'social_unrest':       'Troubles sociaux',
    'market_shock':        'Choc de marché',
    'energy_crisis':       'Crise énergétique',
    'political_crisis':    'Crise politique',
    'election':            'Élection',
}

# Labels d'importance
IMPORTANCE_LABELS = {
    'systemique':  'SYSTÉMIQUE',
    'structurel':  'STRUCTUREL',
    'ponctuel':    'ponctuel',
}


# ──────────────────────────────────────────────────────────────────────────────
# Phase 1 — Événements stratégiques actifs
# ──────────────────────────────────────────────────────────────────────────────

def get_strategic_context(report_type: str, max_events: int = 8) -> str:
    """
    Retourne un bloc texte des événements stratégiques actifs, prêt à injecter
    dans le prompt LLM.

    Pour un rapport domaine X : top events du domaine X + top events cross-domaine.
    Pour synthèse/oracle : tous les domaines.
    """
    try:
        from Flask.oracle.oracle_db import get_strategic_events
    except ImportError:
        try:
            from oracle.oracle_db import get_strategic_events
        except ImportError:
            logger.debug('[INTELLIGENCE_ENGINE] oracle_db non disponible')
            return ''

    try:
        current_domain = REPORT_DOMAIN_MAP.get(report_type)

        # Récupérer tous les événements stratégiques actifs
        all_events = get_strategic_events(
            limit=30,
            max_age_days=60.0,
            min_persistence=0.05,
        )

        if not all_events:
            return ''

        # Séparer : événements du domaine courant vs cross-domaine
        if current_domain:
            same_domain = [e for e in all_events if e.get('domain') == current_domain]
            cross_domain = [e for e in all_events if e.get('domain') != current_domain]
        else:
            same_domain = all_events
            cross_domain = []

        sections = []

        # ── Phase 1 : Événements stratégiques du domaine ──
        domain_events = same_domain[:max_events]
        if domain_events:
            lines = _format_events_block(domain_events, "ÉVÉNEMENTS STRATÉGIQUES ACTIFS")
            sections.append(lines)

        # ── Phase 2 : Pont cross-domaine ──
        cross_events = cross_domain[:3]
        if cross_events:
            lines = _format_events_block(cross_events, "CONTEXTE INTER-DOMAINES (événements majeurs d'autres domaines)")
            sections.append(lines)

        # ── Phase 3 : Chaînes causales détectées ──
        causal_chains = _detect_causal_chains(all_events)
        if causal_chains:
            chain_text = "CONNEXIONS CAUSALES DÉTECTÉES :\n"
            for chain in causal_chains[:3]:
                chain_text += f"• {chain['description']}\n"
                chain_text += f"  Événements liés : {' → '.join(chain['event_labels'])}\n"
            chain_text += (
                "\nCes connexions causales DOIVENT être intégrées dans l'analyse "
                "et les scénarios prospectifs.\n\n"
            )
            sections.append(chain_text)

        return '\n'.join(sections)

    except Exception as e:
        logger.warning('[INTELLIGENCE_ENGINE] Erreur contexte stratégique: %s', e)
        return ''


def _format_events_block(events: list, title: str) -> str:
    """Formate une liste d'événements en bloc texte pour le prompt."""
    lines = f"{title} :\n"
    for e in events:
        etype = EVENT_TYPE_LABELS.get(e.get('type', ''), e.get('type', ''))
        importance = IMPORTANCE_LABELS.get(e.get('importance_level', 'ponctuel'), '')
        location = e.get('location', 'Global')
        label = e.get('label', etype)
        persistence = e.get('persistence_score', 0)
        n_articles = e.get('article_count', 0)
        domain = e.get('domain', '')

        lines += (
            f"• [{importance}] {label} — {location} "
            f"(type: {etype}, domaine: {domain}, "
            f"persistance: {persistence:.0%}, articles: {n_articles})\n"
        )

    lines += (
        "\nCes événements représentent le contexte stratégique persistant. "
        "Intègre-les prioritairement dans l'analyse, même si les articles récents "
        "ne les mentionnent plus directement.\n\n"
    )
    return lines


# ──────────────────────────────────────────────────────────────────────────────
# Phase 3 — Chaînes causales automatiques
# ──────────────────────────────────────────────────────────────────────────────

# Entités/secteurs partagés entre domaines → liens causaux potentiels
_CAUSAL_LINKS = {
    # (type1, type2) → description du lien causal
    ('energy_crisis', 'market_shock'): "Crise énergétique → impact marchés financiers",
    ('conflict_escalation', 'energy_crisis'): "Escalade conflictuelle → perturbation approvisionnement énergétique",
    ('conflict_escalation', 'market_shock'): "Escalade conflictuelle → volatilité marchés",
    ('sanctions_pressure', 'energy_crisis'): "Sanctions → restriction flux énergétiques",
    ('sanctions_pressure', 'market_shock'): "Sanctions → perturbation chaînes d'approvisionnement",
    ('diplomatic_crisis', 'sanctions_pressure'): "Crise diplomatique → escalade sanctions",
    ('social_unrest', 'market_shock'): "Instabilité sociale → incertitude marchés",
    ('diplomatic_crisis', 'conflict_escalation'): "Rupture diplomatique → risque d'escalade militaire",
    # Chaînes causales logistiques (LSI)
    ('energy_crisis', 'logistics_stress'): "Crise énergétique → perturbation logistique (coûts transport, rerouting)",
    ('sanctions_pressure', 'logistics_stress'): "Sanctions → restriction corridors commerciaux",
    ('conflict_escalation', 'logistics_stress'): "Escalade conflictuelle → fermeture chokepoints maritimes",
    ('logistics_stress', 'market_shock'): "Stress logistique → choc chaînes d'approvisionnement",
    ('social_unrest', 'energy_crisis'): "Troubles sociaux → perturbation production énergétique",
    # Crises politiques (27/10/2026)
    ('election', 'political_crisis'): "Élection contestée → crise politique",
    ('political_crisis', 'social_unrest'): "Crise politique → mobilisations de rue",
    ('political_crisis', 'diplomatic_crisis'): "Crise politique → prises de position des États (reconnaissance, contestation)",
    ('political_crisis', 'market_shock'): "Crise politique → incertitude marchés, prime de risque du pays",
}

# Zones géopolitiques liées
_LINKED_REGIONS = {
    'Iran': {'Hormuz', 'Mer Rouge', 'Irak', 'Yémen', 'Moyen-Orient', 'Middle East'},
    'Russie': {'Ukraine', 'Géorgie', 'Moldavie', 'Europe', 'Russia'},
    'Russia': {'Ukraine', 'Georgia', 'Moldova', 'Europe', 'Russie'},
    'Chine': {'Taiwan', 'Mer de Chine', 'South China Sea', 'China'},
    'China': {'Taiwan', 'South China Sea', 'Mer de Chine', 'Chine'},
    'Israël': {'Gaza', 'Liban', 'Syrie', 'Iran', 'Moyen-Orient', 'Israel'},
    'Israel': {'Gaza', 'Lebanon', 'Syria', 'Iran', 'Middle East', 'Israël'},
    # Régions chokepoints maritimes
    'Hormuz': {'Iran', 'Oman', 'UAE', 'Émirats', 'Gulf', 'Golfe Persique', 'Moyen-Orient', 'Middle East'},
    'Suez': {'Égypte', 'Egypt', 'Mer Rouge', 'Red Sea', 'Yémen', 'Yemen'},
    'Malacca': {'Singapour', 'Singapore', 'Malaisie', 'Malaysia', 'Indonésie', 'Indonesia'},
    'Bosphore': {'Turquie', 'Turkey', 'Russie', 'Russia', 'Mer Noire', 'Black Sea'},
    'Panama': {'Panama', 'Amérique Centrale', 'Central America'},
}


def _detect_causal_chains(events: list) -> list:
    """
    Détecte des chaînes causales potentielles entre événements actifs.

    Deux événements sont liés si :
    1. Leurs types forment une paire causale connue (_CAUSAL_LINKS)
    2. ET leurs locations sont la même OU sont dans la même zone géopolitique
    """
    chains = []

    for i, e1 in enumerate(events):
        for e2 in events[i + 1:]:
            t1, t2 = e1.get('type', ''), e2.get('type', '')
            loc1, loc2 = e1.get('location', ''), e2.get('location', '')

            # Vérifier le lien causal par type
            pair = (t1, t2)
            pair_rev = (t2, t1)
            causal_desc = _CAUSAL_LINKS.get(pair) or _CAUSAL_LINKS.get(pair_rev)
            if not causal_desc:
                continue

            # Vérifier la proximité géographique
            if not _locations_linked(loc1, loc2):
                continue

            # Chaîne trouvée
            chains.append({
                'description': causal_desc,
                'event_labels': [
                    e1.get('label', t1),
                    e2.get('label', t2),
                ],
                'locations': [loc1, loc2],
                'combined_persistence': (
                    e1.get('persistence_score', 0) + e2.get('persistence_score', 0)
                ) / 2,
            })

    # Multi-hop : si A→B et B→C existent, créer A→B→C (3 hops)
    if len(chains) >= 2:
        multi_hop = []
        for c1 in chains:
            tail = c1['event_labels'][-1]
            for c2 in chains:
                if c2 is c1:
                    continue
                if c2['event_labels'][0] == tail:
                    desc_tail = c2['description'].split('→')[-1].strip()
                    multi_hop.append({
                        'description': f"{c1['description']} → {desc_tail}",
                        'event_labels': c1['event_labels'] + [c2['event_labels'][-1]],
                        'locations': list(set(c1['locations'] + c2['locations'])),
                        'combined_persistence': (
                            c1['combined_persistence'] + c2['combined_persistence']
                        ) / 2,
                        'hops': 3,
                    })
        chains.extend(multi_hop[:5])

    # Trier par persistence combinée
    chains.sort(key=lambda c: c['combined_persistence'], reverse=True)
    return chains


def _locations_linked(loc1: str, loc2: str) -> bool:
    """Vérifie si deux locations sont géopolitiquement liées. Un événement sans lieu (« Global ») n'est lié à rien,
    pas même à un autre événement sans lieu (décision de l'auteur du 14/11/2026, addendum 110) : avant, « Global est lié
    à tout », et une crise politique non située (« Démission du président du Paraguay ») se reliait par des chaînes
    causales à des élections en Haïti, au Soudan du Sud, au Pakistan et au Brésil, dans l'Oracle comme dans le graphe
    d'OMEGA (`omega_graph`, liens causaux). Une indication absente vaut mieux qu'une fausse."""
    if not loc1 or not loc2:
        return False
    if loc1 == 'Global' or loc2 == 'Global':
        return False
    if loc1 == loc2:
        return True

    # Vérifier les régions liées
    linked1 = _LINKED_REGIONS.get(loc1, set())
    linked2 = _LINKED_REGIONS.get(loc2, set())

    return loc2 in linked1 or loc1 in linked2


# ──────────────────────────────────────────────────────────────────────────────
# Enrichissement OMEGA pour contexte cross-domaine
# ──────────────────────────────────────────────────────────────────────────────

def get_omega_cross_domain_context(report_type: str) -> str:
    """
    Lit les dernières métriques OMEGA et retourne un résumé des signaux
    pertinents des AUTRES domaines (pont cross-domaine via métriques temps réel).
    """
    try:
        from Flask.utils.redis_cache import redis_get
        omega = redis_get('omega:latest')
        if not omega:
            return ''
    except Exception:
        return ''

    current_domain = REPORT_DOMAIN_MAP.get(report_type)
    if current_domain is None:
        return ''  # Synthèse/oracle = pas de filtrage nécessaire

    # Métriques OMEGA par domaine
    domain_metrics = {
        'financial':    ['VIX', 'WTI', 'Gold', 'BTC', 'S&P500'],
        'conflict':     ['conflict_events', 'conflict_fatalities'],
        'cyber':        ['cyber_threats'],
        'environment':  ['thermal_world_24h'],
        'strategic':    ['flux_alerts'],
    }

    # Domaines à croiser selon le rapport en cours
    cross_domains = {
        'geopolitique': ['financial', 'cyber', 'strategic'],
        'economique':   ['conflict', 'strategic', 'environment'],
        'securite':     ['conflict', 'financial', 'strategic'],
    }

    domains_to_check = cross_domains.get(current_domain, [])
    if not domains_to_check:
        return ''

    metrics = omega.get('metrics', {})
    signals = []

    for domain in domains_to_check:
        for metric_key in domain_metrics.get(domain, []):
            m = metrics.get(metric_key, {})
            if isinstance(m, dict) and m.get('level') in ('HIGH', 'CRITICAL'):
                pct = m.get('pct_change', 0)
                direction = '↑' if pct > 0 else '↓'
                signals.append(
                    f"  • {metric_key}: {direction}{abs(pct):.1f}% "
                    f"({m.get('current', '?')}) — niveau {m['level']}"
                )

    if not signals:
        return ''

    return (
        "SIGNAUX OMEGA INTER-DOMAINES (alertes temps réel des autres domaines) :\n"
        + '\n'.join(signals)
        + "\nCes signaux proviennent de domaines connexes et peuvent influencer "
        "les dynamiques analysées.\n\n"
    )
