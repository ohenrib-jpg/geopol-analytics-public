"""
Trade-Bot P0 — Outils d'intelligence (Phase IV)
5 fonctions autonomes pour interroger Archiviste, Oracle, OMEGA.
Utilisees par ContextBuilder (pre-fetch) et MetaAnalyst (rebuttal).
Zero appel LLM — Python pur, sources reelles uniquement.
"""

import json
import logging
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


def _get_archiviste_db():
    """Retourne la DB Archiviste via le service partage (Flask) ou instanciation directe (Celery)."""
    try:
        from flask import current_app
        svc = current_app.config.get('archiviste_v4_service')
        if svc and hasattr(svc, 'resilient_db'):
            return svc.resilient_db
    except (RuntimeError, ImportError):
        pass  # Hors contexte Flask (Celery worker)
    from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
    return ArchivisteDatabaseV4()


# Classes d'actifs du Trade-Bot (config.ASSETS) → classes de l'Archiviste
# (equity, bond, commodity, forex, crypto). « commodity_future », « equity_index »
# ou « etf_strategic » ne correspondaient a aucune section ni chaine causale :
# 21 actifs sur 33 n'obtenaient jamais de precedent par leur classe.
_ARCHIVISTE_ASSET_CLASS = {
    'commodity': 'commodity', 'commodity_future': 'commodity',
    'equity_index': 'equity', 'etf_sector': 'equity', 'etf_strategic': 'equity',
    'strategic_stock': 'equity',
    'forex': 'forex', 'forex_index': 'forex',
    'crypto': 'crypto',
}


def _archiviste_asset_class(asset_class: Optional[str]) -> Optional[str]:
    if not asset_class:
        return None
    return _ARCHIVISTE_ASSET_CLASS.get(asset_class, asset_class)


# ═══════════════════════════════════════════════════════════════════════════════
# OUTIL 1 — Recherche documentaire Archiviste
# ═══════════════════════════════════════════════════════════════════════════════

def search_archiviste(query: str = None, keywords: List[str] = None,
                      asset_class: str = None, crisis_type: str = None,
                      mechanism: str = None, limit: int = 5) -> List[Dict]:
    """
    Recherche dans la base documentaire Archiviste V4.
    Retourne des sections de documents pertinentes (PDFs, rapports).
    """
    try:
        db = _get_archiviste_db()
        results = db.search_documents(
            query=query,
            keywords=keywords,
            asset_class=_archiviste_asset_class(asset_class),
            crisis_type=crisis_type,
            mechanism=mechanism,
            limit=limit,
        )
        return [
            {
                'document_id': r['document_id'],
                'source_file': r['source_file'],
                'section_title': r['section_title'],
                'text_excerpt': r.get('text_content', '')[:300],
                'mechanisms': r.get('mechanisms', []),
                'page': r.get('page'),
            }
            for r in results
        ]
    except Exception as e:
        logger.debug("[TRADEBOT-TOOLS] search_archiviste error: %s", e)
        return []


# ═══════════════════════════════════════════════════════════════════════════════
# OUTIL 2 — Chaines causales
# ═══════════════════════════════════════════════════════════════════════════════

def get_causal_chains(cause_keyword: str = None, effect_keyword: str = None,
                      mechanism: str = None, asset_class: str = None,
                      min_confidence: float = 0.3, limit: int = 5) -> List[Dict]:
    """
    Interroge les chaines causales Boyer/historiques de l'Archiviste.
    Retourne les mecanismes connus reliant cause → effet.
    """
    try:
        db = _get_archiviste_db()
        results = db.search_causal_chains(
            cause_keyword=cause_keyword,
            effect_keyword=effect_keyword,
            mechanism=mechanism,
            asset_class=_archiviste_asset_class(asset_class),
            min_confidence=min_confidence,
            limit=limit,
        )
        return [
            {
                'chain_id': c['chain_id'],
                'cause': c['cause'],
                'effect': c['effect'],
                'mechanism': c['mechanism'],
                'confidence': c['confidence'],
                'reliability': c.get('reliability', c['confidence']),
                'validation_count': c.get('validation_count', 0),
                'invalidation_count': c.get('invalidation_count', 0),
                'historical_examples': c.get('historical_examples', [])[:3],
                'source_type': c.get('source_type', 'unknown'),
            }
            for c in results
        ]
    except Exception as e:
        logger.debug("[TRADEBOT-TOOLS] get_causal_chains error: %s", e)
        return []


# ═══════════════════════════════════════════════════════════════════════════════
# OUTIL 3 — Historique Oracle (predictions + precision)
# ═══════════════════════════════════════════════════════════════════════════════

def get_oracle_history(rc, weeks_back: int = 4) -> Dict:
    """
    Lit l'historique Oracle depuis Redis : predictions, precision par domaine.
    Utilise oracle:adjusted (Phase II) avec fallback oracle:latest.

    Args:
        rc: connexion Redis
        weeks_back: non utilise en v1 (Oracle ne stocke que le dernier run)

    Returns:
        Dict avec latest_prediction, domain_precision, source_weights
    """
    result = {
        'available': False,
        'latest_prediction': None,
        'domain_precision': {},
        'source_weights': {},
        'reliability_summary': '',
    }

    if not rc:
        return result

    try:
        # Prediction ajustee (Phase II) avec fallback
        for key in ('oracle:adjusted', 'oracle:latest'):
            raw = rc.get(key)
            if raw:
                if isinstance(raw, bytes):
                    raw = raw.decode('utf-8', errors='replace')
                result['latest_prediction'] = json.loads(raw)
                result['available'] = True
                break

        # Precision par domaine et poids des sources : ceux de la methode en cours de l'Oracle seulement (addenda 58 et
        # 64) ; les precisions de l'ancienne methode mesuraient des composites fabriques
        from Flask.oracle.components import DOMAINS, METHOD
        from .oracle_precision import factor
        from .utils import safe_json
        prec = safe_json(rc.get('oracle:domain_precision'))
        if isinstance(prec, dict) and prec.get('method') == METHOD:
            result['domain_precision'] = {d: prec[d] for d in DOMAINS if isinstance(prec.get(d), (int, float))}
        weights = safe_json(rc.get('oracle:source_weights'))
        if isinstance(weights, dict) and weights.get('method') == METHOD:
            result['source_weights'] = {d: weights[d] for d in DOMAINS if isinstance(weights.get(d), (int, float))}
        result['precision_factor'] = factor(prec)

        # Resume lisible pour le LLM (avant : cles eco/pol/emo inexistantes, resume toujours vide)
        labels = {'economic': 'economique', 'supply': 'approvisionnement', 'political': 'politique',
                  'emotional': 'emotionnel', 'game_theory': 'theorie des jeux'}
        parts = []
        for domain, val in result['domain_precision'].items():
            level = 'haute' if val > 0.7 else 'moyenne' if val > 0.4 else 'faible'
            parts.append(f"{labels.get(domain, domain)}: {val:.0%} ({level})")
        result['reliability_summary'] = ('Precision Oracle: ' + ', '.join(parts) if parts else
                                         'Precision Oracle: non disponible (aucune prevision validee sous la methode '
                                         'en cours)')

    except Exception as e:
        logger.debug("[TRADEBOT-TOOLS] get_oracle_history error: %s", e)

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# OUTIL 4 — Correlations OMEGA (Phase III)
# ═══════════════════════════════════════════════════════════════════════════════

def query_omega_correlations(rc, metric_a: str = None, metric_b: str = None) -> Dict:
    """
    Lit les correlations Spearman avec lag temporel depuis Redis.
    Ecrites par lib/omega_resonance sous omega:resonance:correlations
    (l'ancienne cle omega:correlations n'est plus ecrite par aucune tache).

    Args:
        rc: connexion Redis
        metric_a: filtre sur premiere metrique (optionnel)
        metric_b: filtre sur seconde metrique (optionnel)
    """
    result = {
        'available': False,
        'correlations': [],
        'strongest': None,
    }

    if not rc:
        return result

    try:
        raw = rc.get('omega:resonance:correlations')
        if not raw:
            return result

        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', errors='replace')
        all_corr = json.loads(raw)

        if not isinstance(all_corr, list):
            all_corr = all_corr.get('correlations', []) if isinstance(all_corr, dict) else []
        # Format omega_resonance : series_a/series_b/rho/lag_days → format de l'outil
        all_corr = [
            {
                'metric_a': c.get('metric_a', c.get('series_a')),
                'metric_b': c.get('metric_b', c.get('series_b')),
                'correlation': c.get('correlation', c.get('rho', 0)),
                'lag': c.get('lag', c.get('lag_days', 0)),
                'label': c.get('label'),
            }
            for c in all_corr if isinstance(c, dict)
        ]

        filtered = all_corr
        if metric_a:
            metric_a_lower = metric_a.lower()
            filtered = [c for c in filtered
                        if metric_a_lower in str(c.get('metric_a', '')).lower()
                        or metric_a_lower in str(c.get('metric_b', '')).lower()]
        if metric_b:
            metric_b_lower = metric_b.lower()
            filtered = [c for c in filtered
                        if metric_b_lower in str(c.get('metric_a', '')).lower()
                        or metric_b_lower in str(c.get('metric_b', '')).lower()]

        # Trier par force absolue decroissante
        filtered.sort(key=lambda c: abs(c.get('correlation', 0)), reverse=True)

        result['correlations'] = filtered[:10]
        result['available'] = len(filtered) > 0
        if filtered:
            s = filtered[0]
            result['strongest'] = {
                'pair': f"{s.get('metric_a', '?')} <-> {s.get('metric_b', '?')}",
                'correlation': s.get('correlation', 0),
                'lag_days': s.get('lag', 0),
            }

    except Exception as e:
        logger.debug("[TRADEBOT-TOOLS] query_omega_correlations error: %s", e)

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# OUTIL 5 — Validation d'hypothese (rebuttal)
# ═══════════════════════════════════════════════════════════════════════════════

def validate_hypothesis(hypothesis: str, asset_label: str,
                        trigger_reason: str, asset_class: str = None) -> Dict:
    """
    Rassemble des preuves POUR et CONTRE une hypothese de trading.
    Classification purement algorithmique — pas de LLM.

    Logique :
    - Cherche des documents et chaines causales lies au trigger
    - Classe les chaines en supporting (validation_count > invalidation_count)
      vs contradicting (l'inverse)
    - Calcule un confidence_modifier : positif = evidence supporte l'hypothese,
      negatif = evidence contredit, 0 = pas d'evidence

    Returns:
        {
            'supporting': [...],  # chaines/docs qui soutiennent
            'contradicting': [...],  # chaines/docs qui contredisent
            'confidence_modifier': float (-0.3 a +0.3),
            'has_evidence': bool,
            'summary': str,  # resume textuel pour le prompt LLM
        }
    """
    result = {
        'supporting': [],
        'contradicting': [],
        'confidence_modifier': 0.0,
        'has_evidence': False,
        'summary': '',
    }

    try:
        # Extraire les mots-cles du trigger pour la recherche
        search_terms = _extract_search_terms(trigger_reason, asset_label)

        # Chercher les chaines causales pertinentes
        all_chains = []
        for term in search_terms[:3]:
            chains = get_causal_chains(
                cause_keyword=term,
                asset_class=asset_class,
                min_confidence=0.2,
                limit=5,
            )
            for c in chains:
                if not any(existing['chain_id'] == c['chain_id'] for existing in all_chains):
                    all_chains.append(c)

        # Chercher des documents de reference
        docs = search_archiviste(
            keywords=search_terms[:3],
            asset_class=asset_class,
            limit=5,
        )

        if not all_chains and not docs:
            result['summary'] = (
                f"Aucun precedent historique trouve pour '{trigger_reason}' "
                f"sur {asset_label}. Pattern potentiellement inedit."
            )
            return result

        result['has_evidence'] = True

        # Classer les chaines causales en supporting vs contradicting
        for chain in all_chains:
            val = chain.get('validation_count', 0)
            inval = chain.get('invalidation_count', 0)

            entry = {
                'chain_id': chain['chain_id'],
                'cause': chain['cause'],
                'effect': chain['effect'],
                'mechanism': chain['mechanism'],
                'confidence': chain['confidence'],
                'reliability': chain.get('reliability', chain['confidence']),
                'examples': chain.get('historical_examples', [])[:2],
            }

            if val >= inval:
                result['supporting'].append(entry)
            else:
                result['contradicting'].append(entry)

        # Classer les documents par alignement avec l'hypothese
        # au lieu de les mettre tous en supporting
        hyp_lower = hypothesis.lower()
        # Mots-cles directionnels pour detecter la contradiction
        _bullish = {'hausse', 'monte', 'up', 'buy', 'bull', 'croissance',
                     'recovery', 'rally', 'surge', 'growth', 'appreciation'}
        _bearish = {'baisse', 'chute', 'down', 'sell', 'bear', 'recession',
                     'crash', 'decline', 'drop', 'depreciation', 'contraction'}
        hyp_is_bullish = any(w in hyp_lower for w in _bullish)
        hyp_is_bearish = any(w in hyp_lower for w in _bearish)

        for doc in docs[:3]:
            excerpt = (doc.get('text_excerpt', '') or '')[:200]
            excerpt_lower = excerpt.lower()
            doc_entry = {
                'type': 'document',
                'source_file': doc.get('source_file', ''),
                'section_title': doc.get('section_title', ''),
                'text_excerpt': excerpt,
            }
            # Determiner si le document contredit l'hypothese
            doc_bullish = any(w in excerpt_lower for w in _bullish)
            doc_bearish = any(w in excerpt_lower for w in _bearish)
            if (hyp_is_bullish and doc_bearish and not doc_bullish) or \
               (hyp_is_bearish and doc_bullish and not doc_bearish):
                result['contradicting'].append(doc_entry)
            else:
                result['supporting'].append(doc_entry)

        # Calculer le confidence_modifier
        n_sup = len([c for c in result['supporting'] if 'chain_id' in c])
        n_con = len(result['contradicting'])
        total_chains = n_sup + n_con

        if total_chains > 0:
            # Ratio supporting / total, recentre sur 0
            ratio = (n_sup - n_con) / total_chains
            # Plafonner a [-0.3, +0.3] pour ne pas eclipser le LLM
            result['confidence_modifier'] = max(-0.3, min(0.3, ratio * 0.3))

        # Construire le resume textuel pour le prompt de rebuttal
        lines = []
        if result['supporting']:
            lines.append("PREUVES FAVORABLES:")
            for s in result['supporting'][:5]:
                if 'chain_id' in s:
                    lines.append(
                        f"  - {s['cause']} -> {s['effect']} "
                        f"[Boyer {s['mechanism']}] "
                        f"(confiance {s['confidence']:.0%}, "
                        f"fiabilite {s['reliability']:.0%})"
                    )
                elif s.get('type') == 'document':
                    lines.append(
                        f"  - Doc: {s['section_title']} ({s['source_file']})"
                    )

        if result['contradicting']:
            lines.append("PREUVES DEFAVORABLES:")
            for c in result['contradicting'][:5]:
                lines.append(
                    f"  - {c['cause']} -> {c['effect']} "
                    f"[Boyer {c['mechanism']}] "
                    f"(confiance {c['confidence']:.0%}, "
                    f"fiabilite {c['reliability']:.0%}) "
                    f"— chaine plus souvent invalidee que validee"
                )

        if not lines:
            lines.append(f"Pattern inedit pour '{trigger_reason}' sur {asset_label}.")

        result['summary'] = '\n'.join(lines)

    except Exception as e:
        logger.debug("[TRADEBOT-TOOLS] validate_hypothesis error: %s", e)
        result['summary'] = f"Erreur lors de la validation: {e}"

    return result


def _extract_search_terms(trigger_reason: str, asset_label: str) -> List[str]:
    """
    Extrait des mots-cles de recherche depuis la raison du trigger.
    Heuristique simple : mots de >3 caracteres, pas de stop words.
    """
    stop_words = {
        'the', 'and', 'for', 'from', 'with', 'that', 'this', 'have', 'been',
        'les', 'des', 'une', 'dans', 'pour', 'avec', 'plus', 'sont', 'par',
        'sur', 'qui', 'que', 'est', 'pas', 'mais',
    }

    terms = []
    # Le trigger_reason peut etre du type "tension_spike:+25" ou "critical_threshold"
    # Extraire les mots significatifs
    if trigger_reason:
        words = trigger_reason.replace('_', ' ').replace(':', ' ').split()
        terms.extend(w.lower() for w in words if len(w) > 3 and w.lower() not in stop_words)

    # Ajouter l'asset label comme terme de recherche
    if asset_label:
        terms.append(asset_label.lower())

    # Deduplication en gardant l'ordre
    seen = set()
    unique = []
    for t in terms:
        if t not in seen:
            seen.add(t)
            unique.append(t)

    return unique or [asset_label.lower()] if asset_label else ['crisis']
