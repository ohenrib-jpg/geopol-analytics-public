"""
proactive_feeder.py — DS_Agent / EMMA Intelligence Platform

Daemon proactif qui fetch des données internet toutes les 10 minutes,
les injecte dans les bases d'EMMA et notifie le pipeline RAG.
Le système nerveux proactif d'EMMA — données avant le RSS.

Usage:
    python proactive_feeder.py              # un cycle
    python proactive_feeder.py --daemon     # boucle infinie (10min)
    python proactive_feeder.py --status     # état courant
"""

import json
import logging
import os
import sys
import time
from datetime import datetime

from web_fetcher import fetch_topic
from pipeline_injector import (
    inject_articles,
    inject_flux_alert,
    inject_flux_alerts_batch,
    notify_rag_update,
    get_inject_stats,
)
from rag_bridge import search_rag

logger = logging.getLogger(__name__)

_BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
_CONFIG_PATH = os.path.join(_BASE_DIR, 'feeder_config.json')
_STATUS_PATH = os.path.join(_BASE_DIR, 'feeder_status.json')


# ── Configuration ────────────────────────────────────────────────────

def load_config() -> dict:
    """Charge la configuration du feeder depuis feeder_config.json."""
    try:
        with open(_CONFIG_PATH, 'r', encoding='utf-8') as f:
            config = json.load(f)
        logger.info('[CONFIG] %d topics chargés', len(config.get('topics', [])))
        return config
    except FileNotFoundError:
        logger.warning('[CONFIG] feeder_config.json introuvable, configuration par défaut')
        return {
            'interval_seconds': 600,
            'topics': [],
            'notify_rag': True,
            'max_total_articles_per_cycle': 60,
            'log_level': 'INFO',
        }
    except json.JSONDecodeError as e:
        logger.error('[CONFIG] JSON invalide: %s', e)
        return {'interval_seconds': 600, 'topics': [], 'notify_rag': True}


# ── Status tracking ──────────────────────────────────────────────────

def _save_status(status: dict):
    """Sauvegarde le statut courant."""
    try:
        with open(_STATUS_PATH, 'w', encoding='utf-8') as f:
            json.dump(status, f, indent=2, default=str)
    except Exception as e:
        logger.debug('[STATUS] Erreur écriture: %s', e)


def load_status() -> dict:
    """Charge le dernier statut."""
    try:
        with open(_STATUS_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {'status': 'never_run'}


# ── Cycle d'exécution ───────────────────────────────────────────────

def run_once(config: dict = None) -> dict:
    """
    Exécute un cycle complet : fetch → inject → notify → contexte.

    Args:
        config: configuration du feeder (recharge si None)

    Returns:
        Rapport du cycle
    """
    config = config or load_config()
    topics = config.get('topics', [])

    if not topics:
        logger.warning('[FEEDER] Aucun topic configuré, skip')
        return {'status': 'no_topics', 'cycles': 0}

    cycle_start = time.time()
    cycle_report = {
        'status': 'running',
        'started_at': datetime.utcnow().isoformat(),
        'topics_processed': 0,
        'total_injected': 0,
        'total_skipped': 0,
        'total_errors': 0,
        'alerts_injected': 0,
        'rag_notified': False,
        'topics': [],
    }

    logger.info('[FEEDER] ═══ Début du cycle — %d topics ═══', len(topics))

    for topic_cfg in topics:
        topic_name   = topic_cfg.get('name', 'unnamed')
        query        = topic_cfg.get('query', topic_name)
        gdelt_max    = topic_cfg.get('gdelt_max', 10)
        rss_max      = topic_cfg.get('rss_max', 8)
        do_inject    = topic_cfg.get('inject_articles', True)
        do_alert     = topic_cfg.get('inject_alerts', False)
        alert_sev    = topic_cfg.get('alert_severity', 'warning')
        alert_cat    = topic_cfg.get('alert_category', 'supply_chain')
        alert_code   = topic_cfg.get('alert_material_code', '')

        logger.info('[FEEDER] Topic: "%s" — query: "%s"', topic_name, query[:50])

        topic_report = {
            'name': topic_name,
            'query': query,
            'articles_fetched': 0,
            'injected': {'injected': 0, 'skipped': 0, 'errors': 0},
            'alert_injected': False,
            'rag_context': '',
        }

        try:
            # ── 1. FETCH ─────────────────────────────────
            articles = fetch_topic(query, max_gdelt=gdelt_max, max_rss=rss_max)
            topic_report['articles_fetched'] = len(articles)
            logger.info('[FEEDER]   → %d articles récupérés', len(articles))

            # ── 2. INJECT ARTICLES ───────────────────────
            if do_inject and articles:
                inject_result = inject_articles(articles)
                topic_report['injected'] = inject_result
                cycle_report['total_injected'] += inject_result['injected']
                cycle_report['total_skipped'] += inject_result['skipped']
                cycle_report['total_errors'] += inject_result['errors']
                logger.info('[FEEDER]   → %d injectés, %d doublons, %d erreurs',
                           inject_result['injected'], inject_result['skipped'], inject_result['errors'])

            # ── 3. INJECT ALERT (si articles significatifs) ─
            if do_alert and articles and len(articles) >= 3:
                alert = inject_flux_alert(
                    title=f"[{topic_name}] {len(articles)} nouveaux articles détectés",
                    description=f"Source auto: {query}\nArticles: {len(articles)}\nDerniers: "
                                + '; '.join(a['title'][:60] for a in articles[:3]),
                    material_code=alert_code,
                    severity=alert_sev,
                    category=alert_cat,
                    source='DS_AGENT',
                    region='GLOBAL',
                    score=min(1.0, len(articles) / 20),
                    metadata={
                        'query': query,
                        'article_count': len(articles),
                        'first_article_date': articles[0].get('pub_date', ''),
                    }
                )
                topic_report['alert_injected'] = alert['success']
                if alert['success']:
                    cycle_report['alerts_injected'] += 1

            # ── 4. CONTEXTE RAG ──────────────────────────
            try:
                rag_result = search_rag(query, domain='rss', top_k=3)
                if rag_result['available']:
                    topic_report['rag_context'] = rag_result['context_text'][:500]
                    logger.info('[FEEDER]   → RAG: %d chunks', len(rag_result['chunks']))
            except Exception as e:
                logger.debug('[FEEDER]   → RAG indisponible: %s', e)

        except Exception as e:
            logger.error('[FEEDER]   → Erreur topic "%s": %s', topic_name, e)
            topic_report['error'] = str(e)

        cycle_report['topics'].append(topic_report)
        cycle_report['topics_processed'] += 1

    # ── NOTIFY RAG ───────────────────────────────────────────────
    if config.get('notify_rag', True) and cycle_report['total_injected'] > 0:
        notif = notify_rag_update()
        cycle_report['rag_notified'] = notif['notified']
        logger.info('[FEEDER] RAG notifié: %s', notif['notified'])

    cycle_report['status'] = 'completed'
    cycle_report['duration_seconds'] = round(time.time() - cycle_start, 1)
    cycle_report['completed_at'] = datetime.utcnow().isoformat()

    logger.info('[FEEDER] ═══ Cycle terminé: %d injectés, %d alertes, %.1fs ═══',
                cycle_report['total_injected'], cycle_report['alerts_injected'],
                cycle_report['duration_seconds'])

    # Sauvegarder le statut
    _save_status(cycle_report)

    return cycle_report


# ── Daemon ───────────────────────────────────────────────────────────

def run_daemon(interval: int = None):
    """
    Boucle infinie qui exécute run_once() toutes les N secondes.

    Args:
        interval: intervalle en secondes (défaut: depuis config ou 600)
    """
    config = load_config()
    interval = interval or config.get('interval_seconds', 600)

    logger.info('[DAEMON] Démarrage — intervalle: %ds', interval)

    while True:
        try:
            run_once(config)
        except KeyboardInterrupt:
            logger.info('[DAEMON] Arrêt manuel (Ctrl+C)')
            break
        except Exception as e:
            logger.error('[DAEMON] Erreur cycle: %s', e)

        logger.info('[DAEMON] Prochain cycle dans %ds...', interval)
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            logger.info('[DAEMON] Arrêt manuel')
            break


# ── CLI ──────────────────────────────────────────────────────────────

if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format='[%(asctime)s] [%(levelname)s] %(message)s',
        datefmt='%H:%M:%S'
    )

    if '--daemon' in sys.argv:
        run_daemon()
    elif '--status' in sys.argv:
        status = load_status()
        stats = get_inject_stats()
        print(json.dumps({'feeder': status, 'db_stats': stats}, indent=2, default=str))
    else:
        print("Exécution d'un seul cycle...")
        report = run_once()
        print(json.dumps(report, indent=2, default=str))
