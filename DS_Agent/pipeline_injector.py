"""
pipeline_injector.py — DS_Agent / EMMA Intelligence Platform

Écriture bypass SQLite direct dans les bases de données d'EMMA.
Injecte les articles récupérés et les alertes stratégiques, puis notifie
le pipeline RAG pour indexation incrémentale.

Usage:
    from pipeline_injector import inject_articles, inject_flux_alert, notify_rag_update

    # Injecter des articles
    result = inject_articles([
        {'title': '...', 'content': '...', 'link': '...', 'pub_date': '...', 'feed_url': '...'},
        ...
    ])
    # result = {'injected': 3, 'skipped': 1, 'errors': 0}

    # Injecter une alerte stratégique
    inject_flux_alert(title='Crisis in Red Sea', material_code='CRUDE_OIL', severity='critical')

    # Notifier le RAG
    notify_rag_update()
"""

import sqlite3
import os
import json
import urllib.request
import urllib.error
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# ── Chemins des bases ────────────────────────────────────────────────
_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT  = os.path.dirname(_BASE_DIR)

# Chemins relatifs depuis DS_Agent/ vers les bases
_RSS_DB   = os.path.join(_PROJECT, 'instance', 'rss_analyzer.db')
_GEO_DB   = os.path.join(_PROJECT, 'instance', 'geopol.db')

FLASK_BASE = 'http://localhost:5001'
_TIMEOUT   = 3.0


def _get_rss_connection():
    """Connexion à rss_analyzer.db avec WAL mode pour écriture concurrente."""
    os.makedirs(os.path.dirname(_RSS_DB), exist_ok=True)
    conn = sqlite3.connect(_RSS_DB, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=3000")
    return conn


def _get_geopol_connection():
    """Connexion à geopol.db."""
    os.makedirs(os.path.dirname(_GEO_DB), exist_ok=True)
    conn = sqlite3.connect(_GEO_DB, timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=3000")
    return conn


# ── Injection d'articles ─────────────────────────────────────────────

def inject_articles(articles: list[dict]) -> dict:
    """
    Injecte des articles dans rss_analyzer.db/articles avec dedup par link.

    Args:
        articles: liste de dicts avec au minimum:
            - title (str)
            - content (str, optional)
            - link (str, optional — si absent, pas de dedup)
            - pub_date (str, optional — ISO format)
            - feed_url (str, optional)

    Returns:
        {'injected': int, 'skipped': int, 'errors': int, 'details': list}
    """
    if not articles:
        return {'injected': 0, 'skipped': 0, 'errors': 0, 'details': []}

    injected = 0
    skipped  = 0
    errors   = 0
    details  = []

    conn = _get_rss_connection()
    try:
        cursor = conn.cursor()

        for art in articles:
            title    = art.get('title', '').strip()
            link     = art.get('link', '').strip()
            content  = art.get('content', '')
            pub_date = art.get('pub_date', '')
            feed_url = art.get('feed_url', '')

            # Titre vide → skip
            if not title:
                skipped += 1
                continue

            # Dedup par link si link présent
            if link:
                existing = cursor.execute(
                    "SELECT id FROM articles WHERE link = ? LIMIT 1",
                    (link,)
                ).fetchone()
                if existing:
                    skipped += 1
                    details.append({'link': link, 'status': 'duplicate'})
                    continue

            # Normaliser la date
            if pub_date:
                try:
                    if isinstance(pub_date, str):
                        # Essayer ISO format
                        datetime.fromisoformat(pub_date.replace('Z', '+00:00'))
                except (ValueError, TypeError):
                    pub_date = datetime.utcnow().isoformat()
            else:
                pub_date = datetime.utcnow().isoformat()

            # Insertion
            try:
                cursor.execute("""
                    INSERT INTO articles (title, content, link, pub_date, feed_url, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    title[:500],       # cap title
                    content[:10000],   # cap content
                    link or None,
                    pub_date,
                    feed_url or None,
                    datetime.utcnow().isoformat()
                ))
                injected += 1
                details.append({'link': link or title[:40], 'status': 'injected'})
            except sqlite3.IntegrityError:
                skipped += 1
                details.append({'link': link or title[:40], 'status': 'integrity_error'})
            except Exception as e:
                errors += 1
                details.append({'link': link or title[:40], 'status': f'error: {e}'})
                logger.warning('[INJECT] Erreur insertion article: %s', e)

        conn.commit()
        logger.info('[INJECT] %d injectés, %d doublons, %d erreurs sur %d articles',
                     injected, skipped, errors, len(articles))

    except Exception as e:
        logger.error('[INJECT] Erreur globale: %s', e)
        conn.rollback()
        errors = len(articles)
    finally:
        conn.close()

    return {'injected': injected, 'skipped': skipped, 'errors': errors, 'details': details}


# ── Injection d'alertes stratégiques ─────────────────────────────────

def inject_flux_alert(
    title: str,
    description: str = '',
    material_code: str = '',
    severity: str = 'warning',
    category: str = 'supply_chain',
    source: str = 'GDELT',
    region: str = 'EU27',
    score: float = 0.0,
    metadata: dict = None
) -> dict:
    """
    Injecte une alerte dans geopol.db/flux_strategiques_alerts.

    Returns:
        {'success': bool, 'id': int|None, 'error': str|None}
    """
    conn = _get_geopol_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO flux_strategiques_alerts
                (material_code, title, description, severity, category, source, region, score, metadata, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            material_code,
            title[:300],
            description[:2000] if description else '',
            severity,
            category,
            source,
            region,
            score,
            json.dumps(metadata) if metadata else None,
            datetime.utcnow().isoformat()
        ))
        conn.commit()
        alert_id = cursor.lastrowid
        logger.info('[INJECT] Alerte #%d injectée: [%s] %s', alert_id, severity, title[:60])
        return {'success': True, 'id': alert_id, 'error': None}

    except Exception as e:
        logger.error('[INJECT] Erreur insertion alerte: %s', e)
        return {'success': False, 'id': None, 'error': str(e)}
    finally:
        conn.close()


def inject_flux_alerts_batch(alerts: list[dict]) -> dict:
    """
    Injecte plusieurs alertes en une seule transaction.

    Returns:
        {'injected': int, 'errors': int}
    """
    if not alerts:
        return {'injected': 0, 'errors': 0}

    injected = 0
    errors   = 0

    conn = _get_geopol_connection()
    try:
        cursor = conn.cursor()
        for alert in alerts:
            try:
                cursor.execute("""
                    INSERT INTO flux_strategiques_alerts
                        (material_code, title, description, severity, category, source, region, score, metadata, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    alert.get('material_code', ''),
                    alert.get('title', '')[:300],
                    alert.get('description', '')[:2000],
                    alert.get('severity', 'warning'),
                    alert.get('category', 'supply_chain'),
                    alert.get('source', 'GDELT'),
                    alert.get('region', 'EU27'),
                    alert.get('score', 0.0),
                    json.dumps(alert['metadata']) if alert.get('metadata') else None,
                    datetime.utcnow().isoformat()
                ))
                injected += 1
            except Exception as e:
                errors += 1
                logger.warning('[INJECT] Erreur alerte batch: %s', e)

        conn.commit()
        logger.info('[INJECT-BATCH] %d alertes injectées, %d erreurs', injected, errors)

    except Exception as e:
        logger.error('[INJECT-BATCH] Erreur transaction: %s', e)
        conn.rollback()
        errors = len(alerts)
    finally:
        conn.close()

    return {'injected': injected, 'errors': errors}


# ── Notification RAG ─────────────────────────────────────────────────

def notify_rag_update() -> dict:
    """
    Notifie le pipeline RAG pour indexation incrémentale.
    POST /api/rag/index/incremental sur Flask.

    Returns:
        {'notified': bool, 'response': dict|str|None}
    """
    url = f"{FLASK_BASE}/api/rag/index/incremental"

    try:
        req = urllib.request.Request(
            url,
            method='POST',
            headers={
                'User-Agent': 'EMMA-DS-Agent/1.0',
                'Content-Type': 'application/json'
            },
            data=json.dumps({'source': 'ds_agent', 'trigger': 'web_fetch'}).encode('utf-8')
        )

        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
            logger.info('[RAG-NOTIFY] Indexation incrémentale notifiée: %s', data)
            return {'notified': True, 'response': data}

    except urllib.error.URLError as e:
        logger.debug('[RAG-NOTIFY] Flask non disponible: %s', e)
        return {'notified': False, 'response': 'flask_unavailable'}
    except Exception as e:
        logger.warning('[RAG-NOTIFY] Erreur: %s', e)
        return {'notified': False, 'response': str(e)}


# ── Utilitaire ───────────────────────────────────────────────────────

def get_inject_stats() -> dict:
    """
    Retourne les statistiques d'injection actuelles.

    Returns:
        {'articles_count': int, 'alerts_count': int}
    """
    stats = {'articles_count': 0, 'alerts_count': 0}

    try:
        conn = _get_rss_connection()
        row = conn.execute("SELECT COUNT(*) FROM articles").fetchone()
        stats['articles_count'] = row[0] if row else 0
        conn.close()
    except Exception as e:
        logger.debug('[STATS] Erreur lecture articles: %s', e)

    try:
        conn = _get_geopol_connection()
        row = conn.execute("SELECT COUNT(*) FROM flux_strategiques_alerts").fetchone()
        stats['alerts_count'] = row[0] if row else 0
        conn.close()
    except Exception as e:
        logger.debug('[STATS] Erreur lecture alertes: %s', e)

    return stats


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')
    stats = get_inject_stats()
    print(f"Articles en base: {stats['articles_count']}")
    print(f"Alertes en base:  {stats['alerts_count']}")
