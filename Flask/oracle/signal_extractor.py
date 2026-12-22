# Flask/oracle/signal_extractor.py
"""
P1 — Signal Extractor
Lit les composantes des cinq domaines dans les sources du système (catalogue commun, base de l'Oracle, posts sociaux)
et les ramène chacune sur son échelle propre (`Flask/oracle/components.py`). Aucun appel à une API externe.

Une composante dont la source manque est absente ; un domaine sans composante mesurée est absent (None) et entre dans
la fusion comme ignorance totale. Aucune valeur « par défaut » ne remplace une mesure (audit, addendum 58).
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from Flask.oracle import components as C

logger = logging.getLogger(__name__)

SOCIAL_WINDOW_HOURS = 24
MIN_SOCIAL_POSTS = 10            # en dessous, la moyenne du sentiment social n'est pas lue


def _rss_query(sql_pg: str, params: Optional[tuple] = None) -> Optional[list]:
    """Requête sur la base des articles et posts (PostgreSQL). None si la base est injoignable ou la requête en échec.

    Sans paramètre, `params` vaut None : psycopg2 n'interprète alors pas les `%` du texte (un motif LIKE '%x%'
    avec params=() levait « tuple index out of range », et la requête rendait une liste vide prise pour « aucun
    article »)."""
    db_url = os.environ.get('DATABASE_URL', '')
    if not (db_url and 'postgresql' in db_url):
        logger.debug('[ORACLE:RSS] DATABASE_URL non PostgreSQL : posts sociaux non lus')
        return None
    try:
        import psycopg2
        import psycopg2.extras
        conn = psycopg2.connect(db_url, connect_timeout=5)
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql_pg, params or None)
                return cur.fetchall()
        finally:
            conn.close()
    except Exception as e:
        logger.warning('[ORACLE:RSS] requête en échec : %s', e)
        return None


def _scored(row) -> bool:
    """Un post collecté est enregistré à 0,0 / neutre / confiance 0 jusqu'à son analyse : ce 0,0 n'est pas un sentiment
    (même critère que l'Investo-Meter, `investo_meter/press.py:search_social`)."""
    try:
        score = float(row['sentiment_score'])
        confidence = float(row.get('sentiment_confidence') or 0.0)
    except (TypeError, ValueError, KeyError):
        return False
    return not (score == 0.0 and row.get('sentiment_type') in ('neutral', None, '') and confidence == 0.0)


def social_sentiment(rows) -> dict:
    """{value: moyenne des scores analysés (−1 à +1) ou None, posts, unanalysed}."""
    if rows is None:
        return {'value': None, 'posts': None, 'unanalysed': None, 'reason': 'base injoignable'}
    scored = [float(r['sentiment_score']) for r in rows if _scored(r)]
    out = {'posts': len(scored), 'unanalysed': len(rows) - len(scored)}
    if len(scored) < MIN_SOCIAL_POSTS:
        return {**out, 'value': None, 'reason': f'{len(scored)} post(s) analysé(s) sur {SOCIAL_WINDOW_HOURS} h'}
    return {**out, 'value': round(sum(scored) / len(scored), 4)}


def _read_social(now: Optional[datetime] = None) -> dict:
    since = ((now or datetime.now(timezone.utc)) - timedelta(hours=SOCIAL_WINDOW_HOURS)).replace(tzinfo=None)
    rows = _rss_query(
        'SELECT sentiment_score, sentiment_type, sentiment_confidence FROM social_posts '
        'WHERE pub_date >= %s AND sentiment_score IS NOT NULL ORDER BY pub_date DESC LIMIT 2000',
        (since.isoformat(),))
    return social_sentiment(rows)


def events_context() -> dict:
    """Événements actifs de l'Oracle sur 24 h. `value` = nombre × confiance moyenne ; 0 événement est une mesure (0)."""
    try:
        from Flask.oracle.oracle_db import get_events_summary
        summary = get_events_summary()
    except Exception as e:
        logger.warning('[ORACLE:P1] événements illisibles : %s', e)
        return {'total_active': None, 'avg_confidence': None, 'max_confidence': None, 'top_events': [],
                'value': None}
    n = summary.get('total_active') or 0
    avg = summary.get('avg_confidence') if n else None
    return {
        'total_active': n,
        'avg_confidence': avg,
        'max_confidence': summary.get('max_confidence') if n else None,
        'top_events': summary.get('top_events', []),
        'value': round(n * avg, 4) if n and avg is not None else 0.0,   # aucun événement actif : 0 mesuré
    }


def _fmt(v) -> str:
    return 'n/d' if v is None else f'{v:.2f}'


class SignalExtractor:
    """Extrait les cinq domaines de l'Oracle. Seul le passage du pipeline (`persist=True`) apprend l'histoire propre
    des composantes ; la validation des prévisions lit sans apprendre."""

    def __init__(self, rc=None, read=None):
        self._rc = rc
        self._read = read

    def _redis(self):
        if self._rc is not None:
            return self._rc
        try:
            from Flask.utils.redis_cache import redis_conn
            return redis_conn()
        except Exception as e:
            logger.warning('[ORACLE:P1] Redis injoignable : %s', e)
            return None

    def extract(self, persist: bool = False) -> dict:
        """
        {
            'timestamp', 'economic', 'supply', 'political', 'emotional' : {composite, coverage, components, sources},
            'game_theory' : sortie du pont (composite None si aucun scénario mesuré),
            'events', 'social', 'coverage' : {domaine: part des poids mesurée}, 'data_quality', 'sources_used', 'raw'
        }
        """
        ts = datetime.now().isoformat()
        rc = self._redis()
        read = self._read
        if read is None and rc is None:
            from Flask.lib import data_catalog as catalog
            read = catalog.reader()
        events = events_context()
        social = _read_social()
        domains = C.collect(rc, extra={'events': events['value'], 'social_sentiment': social['value']},
                            persist=persist, read=read)

        from .game_theory_bridge import extract_gt_signals
        gt = extract_gt_signals(read=self._read)

        coverage = {d: domains[d]['coverage'] for d in C.COMPONENT_DOMAINS}
        coverage['game_theory'] = gt.get('coverage', 0.0) if gt.get('composite') is not None else 0.0
        quality = round(sum(coverage.values()) / len(coverage), 3)
        sources = sorted({s for d in C.COMPONENT_DOMAINS for s in domains[d]['sources']} | set(gt.get('sources', [])))

        snapshot = {
            'timestamp': ts,
            **domains,
            'game_theory': gt,
            'events': events,
            'social': social,
            'coverage': coverage,
            'data_quality': quality,
            'sources_used': sources,
            'raw': {d: {n: c['raw'] for n, c in domains[d]['components'].items()} for d in C.COMPONENT_DOMAINS},
        }
        snapshot['raw']['game_theory'] = gt.get('raw', {})

        logger.info(
            '[ORACLE:P1] Snapshot — eco=%s sup=%s pol=%s emo=%s gt=%s events=%s couverture=%.0f%% sources=%d',
            *(_fmt(domains[d]['composite']) for d in C.COMPONENT_DOMAINS), _fmt(gt.get('composite')),
            events['total_active'], quality * 100, len(sources))
        return snapshot
