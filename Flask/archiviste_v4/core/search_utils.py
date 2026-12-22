"""
Outils de la recherche de l'Archiviste : mot entier sans accents dans PostgreSQL,
filtre des résultats sémantiques, résultats compacts pour l'historique.
"""

import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .database import term_stem, term_variants, word_pattern

# ── PostgreSQL : mot entier, accents et casse indifférents ───────────────────
# translate() suffit (l'extension unaccent n'est pas requise)
_PG_ACCENTS = ('àâäáãåéèêëîïíìôöóòõùûüúçñÿý', 'aaaaaaeeeeiiiiooooouuuucnyy')
_PG_FOLD = 'translate(lower({}), %s, %s)'


def pg_word_filter(keywords: List[str]) -> Tuple[str, List[str]]:
    """Clause sur une colonne repliée `folded` : chaque mot-clé en mot entier
    (pluriel en -s, -x, -es toléré). LIKE sélectionne, l'expression régulière
    (\\m, \\M : bornes de mot) écarte les sous-chaînes (« delos » dans « modelos »)."""
    clauses, params = [], []
    for kw in keywords:
        stem = term_stem(kw)
        if not stem:
            continue
        clauses.append('(folded LIKE %s AND folded ~ %s)')
        params += [f'%{stem}%', r'\m' + re.escape(stem) + r'(s|x|es)?\M']
    return (' AND '.join(clauses) or 'TRUE'), params


# ── Recherche sémantique : plancher de pertinence et confirmation lexicale ───
# Cosinus BGE-M3 normalisé. Valeur de départ, à calibrer sur l'historique des
# recherches (les scores retenus et écartés y sont conservés).
RAG_MIN_SCORE = 0.5
RAG_NEWS_DOMAINS = {'rss', 'social', 'conflict', 'security', 'sdr'}


def _parse_date(value) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def filter_semantic_results(docs: List[Dict], terms: List[str], days: Optional[int] = None,
                            now: Optional[datetime] = None) -> Tuple[List[Dict], List[Dict]]:
    """(retenus, écartés). Un document est retenu s'il contient un terme ou l'un de
    ses équivalents français/anglais, ou, pour une requête de plus de deux termes, si
    son score atteint le plancher. Un nom rare (« Delos ») n'a pas de voisins
    sémantiques fiables : ses plus proches voisins étaient arbitraires. Les domaines
    d'actualité respectent la fenêtre de dates."""
    groups = [[word_pattern(v) for v in term_variants(t)] for t in terms if t]
    short = len(groups) <= 2
    limit_date = (now or datetime.now()) - timedelta(days=days) if days else None
    kept, rejected = [], []
    for doc in docs:
        text = f"{doc.get('title', '')} {doc.get('text', '')}"
        lexical = any(p.search(text) for group in groups for p in group)
        score = float(doc.get('relevance_score') or 0)
        domain = doc.get('domain') or doc.get('source') or ''
        reason = None
        if not lexical and (short or score < RAG_MIN_SCORE):
            reason = 'sans terme de la requête' if short else f'score {score:.2f} < {RAG_MIN_SCORE}'
        elif limit_date and domain in RAG_NEWS_DOMAINS:
            dated = _parse_date(doc.get('date'))
            if dated and dated < limit_date:
                reason = 'hors de la fenêtre de dates'
        doc['_lexical'] = lexical
        if reason:
            rejected.append({'title': (doc.get('title') or '')[:120], 'domain': domain,
                             'score': round(score, 3), 'reason': reason})
        else:
            kept.append(doc)
    return kept, rejected


# ── Carte : pays mentionnés ──────────────────────────────────────────────────

def detect_countries(text: str, limit: int = 3) -> List[str]:
    """Codes ISO des pays nommés dans un texte (dictionnaire de l'analyse narrative,
    mot entier sans accents ; « Athènes » → GR), dans l'ordre du dictionnaire."""
    try:
        from Flask.geo_narrative_analyzer import GeoNarrativeAnalyzer, _fold, _word_position
    except Exception:
        return []
    folded = _fold(text or '')
    found: List[str] = []
    for name, iso in GeoNarrativeAnalyzer.ENTITY_TO_ISO.items():
        if iso not in found and _word_position(folded, name) >= 0:
            found.append(iso)
            if len(found) >= limit:
                break
    return found


def article_view(article: Dict) -> Dict:
    """Résultat d'archive allégé pour l'interface (avec les pays, pour la carte)."""
    title = article.get('title') or ''
    description = article.get('description') or ''
    return {
        'id': article.get('id'),
        'title': title,
        'url': article.get('url') or '',
        'year': article.get('year'),
        'date': article.get('date') or '',
        'newspaper': article.get('newspaper') or '',
        'source': article.get('source') or '',
        'description': description[:300],
        'relevance_score': round(float(article.get('relevance_score') or 0), 3),
        'from_memory': bool(article.get('from_memory')),
        'countries': detect_countries(f'{title} {description}'),
    }


# ── Historique : résultats compacts ──────────────────────────────────────────

def compact_results(results: Dict[str, List[Dict]], limit_per_source: int = 50) -> List[Dict]:
    """[{source, id, title, url, date, score}] pour l'historique des recherches."""
    out = []
    for source, items in (results or {}).items():
        for item in (items or [])[:limit_per_source]:
            if not isinstance(item, dict):
                continue
            title = (item.get('title') or item.get('cause') or item.get('section_title')
                     or item.get('name') or item.get('code') or item.get('content') or '')
            out.append({
                'source': source,
                'id': str(item.get('id') or item.get('chain_id') or item.get('document_id')
                          or item.get('url') or '')[:200],
                'title': str(title)[:200],
                'url': item.get('url') or '',
                'date': str(item.get('date') or item.get('year') or '')[:25],
                'score': item.get('relevance') if item.get('relevance') is not None
                else item.get('relevance_score', item.get('confidence')),
            })
    return out
