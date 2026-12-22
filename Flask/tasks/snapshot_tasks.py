"""
Snapshot Tasks — Pré-calcul des snapshots page par page.
Chaque snapshot agrège toutes les données nécessaires à une page en un seul JSON Redis.
Le front fait UN fetch au lieu de 12+.

Architecture Niveau 2 : Celery calcule → Redis stocke → Nginx/Flask sert le cache.
"""

import json
import logging
import os
import time
from datetime import datetime

from Flask.module_registry import MODULE_COUNT

# Durée de vie de l'instantané de la page d'accueil : deux intervalles du planificateur (10 min) plus 10 minutes, pour
# qu'un passage manqué ou tué ne fasse pas répondre la page « snapshot_not_ready » (503). L'instantané porte sa date
# (`ts`). Audit fonctionnel du 18/12/2026, lot 4 : 10 min de durée de vie pour un passage toutes les 3 min auparavant.
HOMEPAGE_SNAPSHOT_TTL = 2 * 600 + 600

logger = logging.getLogger(__name__)


def _redis():
    """Connexion Redis réutilisable."""
    import redis
    return redis.from_url(
        os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
        decode_responses=True, socket_timeout=5
    )


def _safe_json(raw):
    """Parse JSON string, retourne None si invalide."""
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def _get_system_stats(r, db_url):
    """Statistiques articles/sources/social (équivalent /api/system-stats)."""
    # Essayer le cache existant d'abord — mais jamais un cache écrit par une
    # ancienne version sans compteur Archiviste (évite de perpétuer le bug après deploy).
    cached = _safe_json(r.get('system:stats:cache'))
    if cached and 'archiviste_docs' in cached and 'tasks_completed' in cached:
        return cached

    stats = {
        'articles': 0, 'sources': 0, 'social_posts': 0,
        'rag_documents': 0, 'countries': None, 'modules': MODULE_COUNT,
        'celery_queue': 0, 'tasks_completed': 0
    }

    if db_url:
        try:
            import psycopg2
            conn = psycopg2.connect(db_url)
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) FROM articles")
                    stats['articles'] = cur.fetchone()[0]
                    cur.execute("SELECT COUNT(*) FROM rss_feeds WHERE enabled = true")
                    stats['sources'] = cur.fetchone()[0]
                    try:
                        cur.execute("SELECT COUNT(*) FROM social_posts")
                        stats['social_posts'] = cur.fetchone()[0]
                    except Exception:
                        conn.rollback()
            finally:
                conn.close()
        except Exception as e:
            logger.warning(f"[SNAPSHOT] DB stats error: {e}")

    # Redis stats
    try:
        # RAG documents — Redis doc_count (source de verite post-reindex),
        # fallback sur fichiers .count si Redis absent.
        rag_count = r.get('rag:index:doc_count')
        if rag_count:
            rag_total = int(rag_count)
        else:
            try:
                from Flask.database_paths import get_rag_doc_count
                rag_total = get_rag_doc_count() or 0
            except Exception:
                rag_total = 0
        stats['rag_documents'] = rag_total

        q_total = 0
        for q in ['celery', 'data', 'llm', 'stream']:
            q_total += r.llen(q)
        stats['celery_queue'] = q_total

        feeds_count = r.get('rss:feeds:count')
        if feeds_count:
            stats['feeds'] = int(feeds_count)

        # Pays et territoires des avis aux voyageurs, même calcul que /api/system-stats
        # (addendum 86) ; sans avis lisible, absent
        adv = r.get('travel:advisories:latest')
        if adv:
            from Flask.modules.core.routes import territories_covered
            stats['countries'] = territories_covered(_safe_json(adv))
    except Exception as e:
        logger.warning(f"[SNAPSHOT] Redis stats error: {e}")

    # Tâches cumulées — compteur PG atomique, incrémenté à chaque tâche terminée
    # (signal task_postrun). Anciennement dbsize(Redis DB1) = clés résultat
    # volatiles TTL 1h, PAS un cumul.
    try:
        from Flask.task_counter import get_task_counter
        stats['tasks_completed'] = get_task_counter()
    except Exception as e:
        logger.warning(f"[SNAPSHOT] task counter error: {e}")
        stats['tasks_completed'] = 0

    # Archiviste (PDFs + sections) — SQLite archiviste_v4.db (pas le PG db_manager)
    # Compteur homepage "Sources Archiviste" — même logique que /api/system-stats.
    try:
        import sqlite3
        from Flask.database_paths import get_database_path
        arch_db = get_database_path('archiviste_v4.db')
        conn = sqlite3.connect(arch_db, timeout=5)
        cur = conn.cursor()
        cur.execute("SELECT COUNT(DISTINCT document_id), COUNT(*) FROM document_content")
        row = cur.fetchone()
        conn.close()
        stats['archiviste_docs'] = row[0] if row else 0
        stats['archiviste_sections'] = row[1] if row else 0
    except Exception as e:
        logger.debug(f"[SNAPSHOT] archiviste: {e}")
        stats['archiviste_docs'] = 0
        stats['archiviste_sections'] = 0

    # Mettre en cache pour les routes individuelles aussi
    try:
        r.setex('system:stats:cache', 300, json.dumps(stats))
    except Exception:
        pass

    return stats


def _get_fear_greed(r):
    """Fear & Greed depuis Redis (pré-calculé par Celery economic tasks)."""
    result = {}

    # Crypto F&G
    crypto = _safe_json(r.get('economic:fear_greed:latest'))
    if crypto:
        result['value'] = crypto.get('value', 0)
        result['classification'] = crypto.get('classification', 'Neutral')
        result['timestamp'] = crypto.get('timestamp')

    # Market F&G composite
    market = _safe_json(r.get('economic:market_fear_greed:latest'))
    if market:
        result['market'] = {
            'value': market.get('value', 0),
            'classification': market.get('classification', 'Neutral'),
        }
    else:
        result['market'] = {'value': 50, 'classification': 'Neutral'}

    if not result.get('value'):
        result['value'] = 50
        result['classification'] = 'Neutral'

    return result


def _get_omega(r):
    """OMEGA situation + resonance + DS_Agent brief depuis Redis."""
    # Absent : None, jamais « STABLE » ni une résonance nulle (O0, audit OMEGA du 22/10/2026)
    from Flask.lib.omega_engine import final_risk_level
    result = {
        'situation': {'risk_level': final_risk_level(r), 'direction': None},
        'resonance': {'score': None},
        'brief': None
    }

    # Situation — delta ring buffer est en mémoire process, on lit ce qui est dispo en Redis
    situation = _safe_json(r.get('omega:situation:latest'))
    if situation:
        result['situation'] = situation

    # Resonance
    resonance_score = _safe_json(r.get('omega:resonance:score'))
    if resonance_score:
        result['resonance'] = {'score': resonance_score}

    # DS_Agent brief
    brief = _safe_json(r.get('omega:ds_agent_report'))
    if brief:
        result['brief'] = {'report': brief}

    return result


def _get_death_stats(r):
    """Death stats 7j depuis Redis (pré-calculé par Celery)."""
    cached = _safe_json(r.get('sec:death:days7'))
    if cached:
        cached['success'] = True
        return cached
    return {'success': False, 'total_deaths_mentioned': 0, 'articles_with_deaths': 0}


def _get_facteur_z(r, db_url):
    """Facteur Z (dernier comparison-history) — Redis cache ou DB fallback."""
    # Essayer Redis d'abord
    cached = _safe_json(r.get('social:facteur_z:latest'))
    history = []
    if cached:
        # Normaliser en valeur absolue (le Facteur Z mesure la tension, pas la direction)
        if 'factor_z' in cached:
            cached['factor_z'] = abs(float(cached['factor_z']))
        if 'factor_z_value' in cached:
            cached['factor_z_value'] = abs(float(cached['factor_z_value']))
        history.append(cached)

    # Toujours lire DB pour avoir l'entrée précédente (badge delta)
    if db_url:
        try:
            import psycopg2
            conn = psycopg2.connect(db_url)
            try:
                with conn.cursor() as cur:
                    try:
                        cur.execute("""
                            SELECT timestamp, factor_z_value,
                                   factor_z_interpretation
                            FROM social_comparison_v3
                            ORDER BY id DESC LIMIT 2
                        """)
                        rows = cur.fetchall()
                        for row in rows:
                            if row and row[1] is not None:
                                fz_abs = abs(float(row[1]))
                                entry = {
                                    'timestamp': row[0].isoformat() if hasattr(row[0], 'isoformat') else str(row[0]),
                                    'factor_z': fz_abs,
                                    'factor_z_value': fz_abs,
                                    'interpretation': row[2]
                                }
                                # Éviter doublon si le Redis cached est le même que le DB[0]
                                if not history or entry.get('timestamp') != history[0].get('timestamp'):
                                    history.append(entry)
                    except Exception:
                        pass

                    # Si Redis était vide, cacher la dernière entrée DB
                    if not cached and history:
                        r.setex('social:facteur_z:latest', 600, json.dumps(history[0]))
            finally:
                conn.close()
        except Exception as e:
            logger.warning(f"[SNAPSHOT] Facteur Z DB error: {e}")

    return {'success': True, 'history': history[:2]}


def _get_reports_meta(r):
    """Métadonnées des rapports IA (scan fichiers instance/reports/ + Investo Redis).

    Onglets actifs : economique (Investo), economique-strategique, geopolitique-securite.
    """
    reports_dir = os.environ.get(
        'REPORTS_DIR',
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                     'instance', 'reports')
    )

    # Rapports IA fusionnés (fichiers JSON)
    DOMAINS = {
        'economique-strategique': ['latest_economique-strategique.json', 'latest_eco-strategic.json'],
        'geopolitique-securite': ['latest_geopolitique-securite.json', 'latest_geo-security.json'],
    }

    result = {}

    if os.path.isdir(reports_dir):
        for domain, filenames in DOMAINS.items():
            for fn in filenames:
                fpath = os.path.join(reports_dir, fn)
                if os.path.isfile(fpath):
                    try:
                        with open(fpath, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                        # Base report is now EN — serve directly
                        result[domain] = {
                            'available': True,
                            'generated_at': data.get('generated_at', ''),
                            'model': data.get('model', ''),
                            'articles_used': data.get('articles_used', 0),
                            'rag_docs': data.get('rag_docs', 0),
                            'html_content': data.get('html_content') or data.get('html', ''),
                            'lang': data.get('lang', 'en'),
                        }
                        break
                    except Exception as e:
                        logger.warning(f"[SNAPSHOT] Report {fn} error: {e}")

    # Rapport Investo-meter depuis Redis (onglet "economique")
    try:
        investo_history = _safe_json(r.get('investo:reports:history'))
        if investo_history and len(investo_history) > 0:
            latest = investo_history[0]
            # Convertir le texte brut en HTML basique
            content = (latest.get('content', '') or '').replace('<', '&lt;').replace('>', '&gt;')
            paragraphs = content.split('\n\n')
            html_parts = []
            for p in paragraphs:
                p = p.strip()
                if p:
                    html_parts.append('<p>' + p.replace('\n', '<br>') + '</p>')
            html_content = '<div class="investo-report">' + ''.join(html_parts) + '</div>'
            result['economique'] = {
                'available': True,
                'generated_at': latest.get('generated', ''),
                'model': latest.get('model', ''),
                'articles_used': latest.get('context_sources', 0),
                'rag_docs': 0,
                'html_content': html_content,
                'lang': latest.get('lang', 'fr'),
            }
    except Exception as e:
        logger.warning(f"[SNAPSHOT] Investo report error: {e}")

    return result


def _get_editorial(db_url):
    """Dernières notes éditoriales (DB query)."""
    if not db_url:
        return []
    try:
        import psycopg2
        conn = psycopg2.connect(db_url)
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT EXISTS (
                        SELECT FROM information_schema.tables
                        WHERE table_name = 'editorial_notes'
                    )
                """)
                if not cur.fetchone()[0]:
                    return []
                cur.execute("""
                    SELECT id, title, content, published_at
                    FROM editorial_notes
                    ORDER BY published_at DESC
                    LIMIT 5
                """)
                return [
                    {
                        'id': row[0],
                        'title': row[1],
                        'content': row[2],
                        'published_at': row[3].isoformat() if hasattr(row[3], 'isoformat') else str(row[3])
                    }
                    for row in cur.fetchall()
                ]
        finally:
            conn.close()
    except Exception as e:
        logger.warning(f"[SNAPSHOT] Editorial error: {e}")
        return []


# ============================================================
# CELERY TASK
# ============================================================

from Flask.celery_app import celery_app


@celery_app.task(name='tasks.snapshot.build_homepage', time_limit=600, soft_time_limit=540)
def build_homepage_snapshot():
    """
    Agrège TOUTES les données de la homepage en un seul JSON Redis.
    Exécuté toutes les 3 minutes par Beat.
    Le front fait UN fetch → zero calcul côté requête HTTP.
    """
    t0 = time.time()
    r = _redis()
    db_url = os.environ.get('DATABASE_URL', '')

    snapshot = {
        'ts': datetime.utcnow().isoformat() + 'Z',
        'version': 2,
    }

    # 1. System stats
    try:
        snapshot['system'] = _get_system_stats(r, db_url)
    except Exception as e:
        logger.error(f"[SNAPSHOT] system_stats failed: {e}")
        snapshot['system'] = {}

    # 2. Fear & Greed
    try:
        snapshot['fear_greed'] = _get_fear_greed(r)
    except Exception as e:
        logger.error(f"[SNAPSHOT] fear_greed failed: {e}")
        snapshot['fear_greed'] = {}

    # 3. OMEGA (situation + resonance + brief)
    try:
        snapshot['omega'] = _get_omega(r)
    except Exception as e:
        logger.error(f"[SNAPSHOT] omega failed: {e}")
        snapshot['omega'] = {}

    # 4. Death stats
    try:
        snapshot['deaths'] = _get_death_stats(r)
    except Exception as e:
        logger.error(f"[SNAPSHOT] deaths failed: {e}")
        snapshot['deaths'] = {}

    # 5. Facteur Z
    try:
        snapshot['facteur_z'] = _get_facteur_z(r, db_url)
    except Exception as e:
        logger.error(f"[SNAPSHOT] facteur_z failed: {e}")
        snapshot['facteur_z'] = {}

    # 6. Rapports IA (metadata + HTML content)
    try:
        snapshot['reports'] = _get_reports_meta(r)
    except Exception as e:
        logger.error(f"[SNAPSHOT] reports failed: {e}")
        snapshot['reports'] = {}

    # 7. Notes éditoriales
    try:
        snapshot['editorial'] = _get_editorial(db_url)
    except Exception as e:
        logger.error(f"[SNAPSHOT] editorial failed: {e}")
        snapshot['editorial'] = []

    elapsed = round((time.time() - t0) * 1000, 1)
    snapshot['build_ms'] = elapsed

    # Store in Redis — durée de vie HOMEPAGE_SNAPSHOT_TTL (reconstruit toutes les 10 min)
    try:
        r.setex('snapshot:homepage', HOMEPAGE_SNAPSHOT_TTL, json.dumps(snapshot, default=str))
        logger.info(f"[SNAPSHOT] Homepage snapshot built in {elapsed}ms")
    except Exception as e:
        logger.error(f"[SNAPSHOT] Redis write failed: {e}")

    return {'status': 'ok', 'build_ms': elapsed}
