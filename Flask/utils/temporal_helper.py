# -*- coding: utf-8 -*-
"""
Helper cache-first pour consommer les résultats temporal-query.

Utilisé par 3 consumers : Investo-meter, Rapports IA, Oracle.
Pattern : redis_get (cache 3-tiers) → calcul direct dans le site → None.

Lot 6 de l'audit fonctionnel (20/12/2026). Le secours passait par `test_client` vers une route enregistrée dans le seul
site : dans les workers (Investo-mètre, Oracle, rapports, `geopol-llm-worker`), il échouait toujours, en silence ou
« hors du contexte d'application » (A18, A24). Les workers lisent désormais le cache, rempli par le pré-calcul ; le
site, qui porte le service de l'Archiviste, calcule directement. Les formateurs ne publient plus de part de sentiment
sans statistiques mesurées.
"""

import hashlib
import logging
import time

logger = logging.getLogger(__name__)

TQ_TTL = 21600  # 6h — cohérent avec precompute Beat


def fetch_temporal_context(query, days=30):
    """Récupère un résultat temporal-query depuis le cache, fallback test_client.

    Returns:
        dict avec clés success/results/sources_hit/..., ou None.
    """
    cache_key = 'archiviste:tq:' + hashlib.md5(
        f"{query}:{days}".encode()
    ).hexdigest()

    # 1. Cache hit (Redis + Tier-2 SQLite)
    try:
        from Flask.utils.redis_cache import redis_get
        cached = redis_get(cache_key)
        if cached and isinstance(cached, dict) and cached.get('success'):
            age = time.time() - cached.get('_cached_at', 0)
            if age < TQ_TTL:
                logger.debug("[TQ:HELPER] Cache hit '%s' (age %ds)", query[:30], int(age))
                return cached
    except Exception:
        pass

    # 2. Calcul direct, dans le site seulement (le service de l'Archiviste n'existe que là). Dans un worker, une requête
    #    temporelle complète (plusieurs balayages d'articles) pèserait sur les limites de temps de l'appelant : le
    #    contexte vient du cache du pré-calcul, ou manque, et le journal le dit.
    service = None
    try:
        from flask import current_app
        service = current_app.config.get('archiviste_v4_service')
    except RuntimeError:
        pass                            # hors du contexte d'une application Flask
    if service is None:
        logger.info("[TQ:HELPER] Pas de contexte temporel en cache pour '%s' : non calculé hors du site", query[:30])
        return None
    try:
        from Flask.archiviste_v4.routes.api_routes import run_temporal_query
        data = run_temporal_query(service, query, days=days, limit=10, with_sentiment=False)
        if data and data.get('success'):
            logger.debug("[TQ:HELPER] Live fetch '%s' (%d results)", query[:30], data.get('total_results', 0))
            return data
        logger.warning("[TQ:HELPER] Requête temporelle en échec '%s': %s", query[:30], (data or {}).get('error'))
    except Exception as e:
        if type(e).__name__ == 'SoftTimeLimitExceeded':
            raise
        logger.warning("[TQ:HELPER] Fallback failed '%s': %s", query[:30], e)
    return None


def _sentiment_counts(tq_data):
    """Statistiques de sentiment mesurées, ou None. Le pré-calcul ne demande pas le sentiment : `sentiment_stats` vaut
    alors None, que les formateurs lisaient par `.get` (exception avalée par les appelants, donc aucun contexte)."""
    stats = tq_data.get('sentiment_stats')
    if not isinstance(stats, dict) or not stats.get('total'):
        return None
    return stats


# ─────────────────────────────────────────────────────────────
# Formateurs spécifiques par consumer
# ─────────────────────────────────────────────────────────────

def format_for_investo(tq_data, topic='general', country=None,
                       sector=None, max_chars=400):
    """Résumé compact pour enrichir le prompt Investo-meter."""
    if not tq_data or not isinstance(tq_data, dict):
        return ''

    results = tq_data.get('results', {})
    stats = _sentiment_counts(tq_data)
    days = tq_data.get('days', 30)
    parts = []

    # RSS ; la part de sentiment seulement si elle est mesurée (jamais d'un total par défaut)
    rss_count = len(results.get('rss', []))
    if rss_count:
        if stats and stats.get('negative') is not None and stats.get('positive') is not None:
            neg, pos = stats['negative'], stats['positive']
            dominant = 'negatif' if neg > pos else 'positif' if pos > neg else 'neutre'
            pct = max(neg, pos) * 100 // stats['total']
            parts.append(f"{rss_count} articles RSS ({pct}% {dominant})")
        else:
            parts.append(f"{rss_count} articles RSS")

    # PM top 2
    pm_items = results.get('politico', [])
    if pm_items:
        pm_strs = []
        for p in pm_items[:2]:
            name = p.get('name', '')
            score = p.get('composite_score', 0)
            if name:
                pm_strs.append(f"{name} ({score:.1f})" if score else name)
        if pm_strs:
            parts.append("PM: " + ", ".join(pm_strs))

    # Sécurité
    sec_items = results.get('security', [])
    if sec_items:
        overview = [s for s in sec_items if s.get('type') == 'overview']
        threats = [s for s in sec_items if s.get('type') in ('cve', 'apt')]
        if overview:
            conflicts = overview[0].get('active_conflicts', 0)
            if conflicts:
                parts.append(f"Secu: {conflicts} conflits actifs")
        elif threats:
            parts.append(f"Secu: {len(threats)} menaces")

    # Matériaux stratégiques top 2
    strat_items = results.get('strategic', [])
    if strat_items:
        strat_strs = []
        for s in strat_items[:2]:
            code = s.get('code', '')
            hhi = s.get('hhi', 0)
            if code:
                strat_strs.append(f"{code} HHI {hhi:.2f}" if hhi else code)
        if strat_strs:
            parts.append("Materiaux: " + ", ".join(strat_strs))

    if not parts:
        return ''

    header = f"Contexte temporel ({days}j)"
    text = f"{header}: " + ". ".join(parts) + "."
    return text[:max_chars]


def format_for_ia_report(tq_data, query='', max_chars=500):
    """Section structurée pour enrichir les rapports IA auto-générés."""
    if not tq_data or not isinstance(tq_data, dict):
        return ''

    results = tq_data.get('results', {})
    stats = _sentiment_counts(tq_data) or {}
    lines = []

    # Sentiment global (mesuré seulement)
    total = stats.get('total')
    if total:
        neg = stats.get('negative', 0)
        pos = stats.get('positive', 0)
        neu = stats.get('neutral', 0)
        lines.append(f"Sentiment global: {pos} positif, {neg} negatif, {neu} neutre "
                     f"(sur {total} sources)")

    # PM
    pm_items = results.get('politico', [])
    if pm_items:
        pm_parts = []
        for p in pm_items[:3]:
            name = p.get('name', '')
            score = p.get('composite_score', 0)
            country = p.get('country', '')
            if name:
                pm_parts.append(f"{name} ({country}, score {score:.1f})"
                                if score else f"{name} ({country})")
        if pm_parts:
            lines.append("Personnalites politiques: " + ", ".join(pm_parts))

    # Sécurité
    sec_items = results.get('security', [])
    if sec_items:
        sec_parts = []
        for s in sec_items[:3]:
            if s.get('type') == 'cve':
                sec_parts.append(f"CVE {s.get('id','')} (CVSS {s.get('cvss','?')})")
            elif s.get('type') == 'apt':
                sec_parts.append(f"APT {s.get('name','')} ({s.get('country','')})")
            elif s.get('type') == 'overview':
                c = s.get('active_conflicts', 0)
                if c:
                    sec_parts.append(f"{c} conflits actifs")
        if sec_parts:
            lines.append("Menaces securitaires: " + ", ".join(sec_parts))

    # Matériaux stratégiques
    strat_items = results.get('strategic', [])
    if strat_items:
        strat_parts = []
        for s in strat_items[:3]:
            code = s.get('code', '')
            crit = s.get('criticality', '')
            tension = s.get('geopolitical_tension', '')
            if code:
                strat_parts.append(f"{code} ({crit}, tension {tension})"
                                   if crit else code)
        if strat_parts:
            lines.append("Materiaux strategiques: " + ", ".join(strat_parts))

    if not lines:
        return ''

    header = "\u2500" * 40 + " ENRICHISSEMENT CROSS-MODULE " + "\u2500" * 40
    text = header + "\n" + "\n".join(lines)
    return text[:max_chars]


def format_for_oracle(tq_data, max_chars=250):
    """Ultra-concis factuel pour le contexte Oracle (budget 250 chars)."""
    if not tq_data or not isinstance(tq_data, dict):
        return ''

    results = tq_data.get('results', {})
    stats = _sentiment_counts(tq_data)
    parts = []

    # RSS ; la part négative seulement si elle est mesurée
    rss_count = len(results.get('rss', []))
    if rss_count:
        if stats and stats.get('negative') is not None:
            parts.append(f"RSS {rss_count} art. ({stats['negative'] * 100 // stats['total']}% neg)")
        else:
            parts.append(f"RSS {rss_count} art.")

    # PM
    pm_items = results.get('politico', [])
    if pm_items:
        names = [p.get('name', '') for p in pm_items[:2] if p.get('name')]
        if names:
            parts.append(f"PM: {', '.join(names)}")

    # Sécurité
    sec_items = results.get('security', [])
    overview = [s for s in sec_items if s.get('type') == 'overview']
    if overview:
        c = overview[0].get('active_conflicts', 0)
        if c:
            parts.append(f"Secu: {c} conflits")

    # Matériaux
    strat_items = results.get('strategic', [])
    if strat_items:
        codes = [s.get('code', '') for s in strat_items[:2] if s.get('code')]
        if codes:
            parts.append(f"Strat: {', '.join(codes)}")

    if not parts:
        return ''

    text = "SIGNAUX TEMPORELS CROSS-MODULE: " + ". ".join(parts) + "."
    return text[:max_chars]
