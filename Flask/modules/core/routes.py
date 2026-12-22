"""
Module Core - Routes

Ce module définit les routes spécifiques au module core.
Les routes sont conçues pour être indépendantes et testables en isolation.
"""

from flask import Blueprint, send_from_directory, jsonify, current_app
import logging
import os

from Flask.module_registry import MODULE_COUNT
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def territories_covered(advisories) -> 'int | None':
    """Pays et territoires couverts par les avis aux voyageurs (dict plat {code ISO2: avis}) : États et territoires, comme le
    compteur « Territoires » de la page démographique (décision déjà tranchée) ; None sans avis lisible. Sert à
    /api/system-stats et à l'instantané de la page d'accueil (snapshot_tasks)."""
    if not isinstance(advisories, dict) or not advisories:
        return None
    return len(advisories)


def create_core_blueprint(ctx):
    """Crée et configure le blueprint pour le module core.

    Args:
        ctx (AppContext): Contexte de l'application

    Returns:
        Blueprint: Blueprint Flask configuré avec les routes core
    """
    bp = Blueprint('core', __name__)

    # NOTE: /static/data/<path:filename> est géré dans init/core.py (serve_geojson)

    @bp.route('/debug/static')
    @superadmin_required  # liste les fichiers et le chemin du dossier sur le serveur
    def debug_static_files():
        """Route de diagnostic pour les fichiers statiques.

        Cette route fournit des informations de diagnostic sur les
        fichiers statiques disponibles. Elle est utilisée pour le
        débogage et la vérification de la configuration.

        Returns:
            Response: JSON contenant la liste des fichiers statiques
        """
        try:
            # Récupérer le dossier statique
            static_folder = current_app.config.get('STATIC_FOLDER', 'static/data')

            # Lister les fichiers
            if os.path.exists(static_folder):
                files = [f for f in os.listdir(static_folder) if os.path.isfile(os.path.join(static_folder, f))]
                total_size = sum(os.path.getsize(os.path.join(static_folder, f)) for f in files)
            else:
                files = []
                total_size = 0

            # Retourner les informations
            return jsonify({
                "status": "success",
                "static_folder": static_folder,
                "files": files,
                "count": len(files),
                "total_size_bytes": total_size,
                "total_size_human": f"{total_size / 1024:.2f} KB"
            })

        except Exception as e:
            logger.error(f"Erreur dans debug_static_files: {e}")
            return jsonify({
                "error": str(e),
                "details": "Impossible de lire le dossier des fichiers statiques"
            }), 500

    @bp.route('/core/health')
    def health_check():
        """Point de contrôle de santé du module core.

        Cette route fournit des informations sur l'état de santé
        du module core et de ses dépendances.

        Returns:
            Response: JSON contenant l'état de santé
        """
        try:
            # Récupérer le service core
            core_service = ctx.get_component('core_service')

            if core_service:
                status = core_service.get_status()
                return jsonify({
                    "status": "healthy",
                    "module": "core",
                    "details": status
                })
            else:
                return jsonify({
                    "status": "degraded",
                    "module": "core",
                    "message": "CoreService non initialisé"
                }), 503

        except Exception as e:
            logger.error(f"Erreur dans health_check: {e}")
            return jsonify({
                "status": "unhealthy",
                "module": "core",
                "error": str(e)
            }), 500

    @bp.route('/api/system-stats')
    def system_stats():
        """Statistiques vitrine -- cache Redis 5 min pour eviter timeout."""
        import json as _json
        import redis as _r

        try:
            r = _r.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True, socket_timeout=3
            )
            cached = r.get('system:stats:cache')
            if cached:
                return jsonify(_json.loads(cached))
        except Exception:
            r = None

        import time as _time
        stats = {}
        t0 = _time.monotonic()

        # 1. Articles + sources RSS
        try:
            db = ctx.get_component('db_manager')
            if db and hasattr(db, 'execute_query'):
                row = db.execute_query("SELECT COUNT(*) as c FROM articles")
                stats['articles'] = row[0]['c'] if row else 0
                row2 = db.execute_query(
                    "SELECT COUNT(*) as c FROM rss_feeds WHERE enabled = true"
                )
                stats['sources'] = row2[0]['c'] if row2 else 0
            else:
                stats['articles'] = 0
                stats['sources'] = 0
        except Exception as e:
            logger.warning(f"system-stats articles: {e}")
            stats['articles'] = 0
            stats['sources'] = 0

        # 2. Posts sociaux
        try:
            db = ctx.get_component('db_manager')
            if db and hasattr(db, 'execute_query'):
                row = db.execute_query("SELECT COUNT(*) as c FROM social_posts")
                stats['social_posts'] = row[0]['c'] if row else 0
            else:
                stats['social_posts'] = 0
        except Exception:
            stats['social_posts'] = 0

        # 3. Redis stats
        try:
            if r is None:
                r = _r.from_url(
                    os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                    decode_responses=True, socket_timeout=3
                )

            # RAG documents — calcule apres archiviste (articles PG + sections)

            # Celery queues
            q_total = 0
            for q in ['celery', 'data', 'llm', 'stream']:
                q_total += r.llen(q)
            stats['celery_queue'] = q_total

            # Tâches cumulées — compteur PG atomique (signal task_postrun),
            # plus de dbsize(Redis DB1) qui mesurait des clés résultat volatiles.
            try:
                from Flask.task_counter import get_task_counter
                stats['tasks_completed'] = get_task_counter()
            except Exception:
                stats['tasks_completed'] = 0

            # RSS feeds count
            feeds_count = r.get('rss:feeds:count')
            if feeds_count:
                stats['feeds'] = int(feeds_count)
        except Exception as e:
            logger.warning(f"system-stats redis: {e}")
            stats.setdefault('rag_documents', 0)
            stats.setdefault('celery_queue', 0)
            stats.setdefault('tasks_completed', 0)

        # 3b. Archiviste (PDFs + sections) — SQLite archiviste_v4.db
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
            logger.debug(f"system-stats archiviste: {e}")
            stats['archiviste_docs'] = 0
            stats['archiviste_sections'] = 0

        # Compteur RAG : vecteurs FAISS indexes (Redis), fallback Archiviste sections
        try:
            rag_count = r.get('rag:index:doc_count') if r else None
            stats['rag_documents'] = int(rag_count) if rag_count else stats.get('archiviste_sections', 0)
        except Exception:
            stats['rag_documents'] = stats.get('archiviste_sections', 0)

        # 4. Modules — registre de la nav (module_registry.py), plus de 14 hardcodé
        stats['modules'] = MODULE_COUNT

        # 5. Pays et territoires (champ `countries`, nom conservé pour les lecteurs) : les entrées des avis aux
        # voyageurs, États et territoires, sous le libellé « Pays et territoires » (ONU, ISO 3166) (relevé de l'auteur du 06/11/2026 :
        # 239 « pays » ; addendum 86). Sans donnée : absent (« — »), jamais 161, l'ancien chiffre fixe.
        stats['countries'] = None
        try:
            adv = r.get('travel:advisories:latest') if r else None
            if adv:
                stats['countries'] = territories_covered(_json.loads(adv))
        except Exception:
            stats['countries'] = None

        stats['elapsed_ms'] = round((_time.monotonic() - t0) * 1000, 1)

        # Cache 5 min
        try:
            if r:
                r.setex('system:stats:cache', 300, _json.dumps(stats))
        except Exception:
            pass

        return jsonify(stats)

    return bp