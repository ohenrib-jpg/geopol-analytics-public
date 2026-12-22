"""
Module Misc Routes
Gestion des routes diverses et fonctionnalités annexes
"""

import logging
import os
import time
import psutil
import requests
from datetime import datetime
from flask import Blueprint, jsonify
from Flask.context import AppContext
from Flask.utils.access import public_rate_limit, superadmin_required

logger = logging.getLogger(__name__)


def init_misc_routes(ctx: AppContext) -> AppContext:
    """
    Initialise le module des routes diverses

    Actions:
    1. Créer les blueprints pour les routes diverses
    2. Enregistrer les routes sur l'application Flask
    3. Stocker les composants dans le contexte

    Args:
        ctx: AppContext avec app déjà initialisé

    Returns:
        AppContext avec le module misc_routes initialisé
    """
    logger.info("[MODULE] Initialisation module Misc Routes...")

    try:
        # Créer le blueprint pour les routes diverses
        misc_bp = Blueprint('misc_routes', __name__)

        # NOTE: Les routes /, /dashboard sont dans le module 'main'
        # Les routes /api/stats, /api/stats/timeline sont dans 'indicators'
        # Les routes /api/articles sont dans 'articles'
        # La route /core/health est dans 'core'

        # ============================================================
        # ROUTE DE DIAGNOSTIC POUR LES FICHIERS STATIQUES
        # ============================================================
        @misc_bp.route('/debug/static-files')
        @superadmin_required  # chemins absolus du serveur : diagnostic reserve a l'admin
        def debug_static_files():
            """Diagnostic des fichiers statiques"""
            static_dir = ctx.app.static_folder
            data_dir = f"{static_dir}/data"

            files_info = {
                'static_folder': static_dir,
                'static_url_path': ctx.app.static_url_path,
                'data_dir': data_dir,
                'data_dir_exists': os.path.exists(data_dir)
            }

            if os.path.exists(data_dir):
                files_info['data_files'] = os.listdir(data_dir)

            return jsonify(files_info)

        # ============================================================
        # ROUTES DE SANTÉ ET DIAGNOSTIC
        # ============================================================
        @misc_bp.route('/system/stats')
        @superadmin_required  # diagnostic serveur ; aucune page du site ne l'appelle
        def system_stats():
            """Statistiques système"""
            # interval=None : charge depuis le dernier appel, sans attente. interval=1
            # bloquait un thread gunicorn 1 s par requete (2 workers x 4 threads :
            # quelques appels par seconde suffisaient a saturer le site)
            cpu = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory().percent

            return jsonify({
                'cpu_usage': cpu,
                'memory_usage': memory,
                'timestamp': datetime.now().isoformat()
            })

        # ============================================================
        # SNAPSHOT ENDPOINTS (Architecture Niveau 2)
        # Celery pré-calcule → Redis cache → cet endpoint sert le JSON
        # ============================================================
        @misc_bp.route('/api/snapshot/homepage')
        def snapshot_homepage():
            """Retourne le snapshot pré-calculé de la homepage (1 seul fetch)."""
            import json as _json
            import redis as _r
            try:
                r = _r.from_url(
                    os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                    decode_responses=True, socket_timeout=3
                )
                cached = r.get('snapshot:homepage')
                if cached:
                    resp = ctx.app.response_class(
                        response=cached,
                        status=200,
                        mimetype='application/json'
                    )
                    resp.headers['Cache-Control'] = 'public, max-age=60'
                    return resp
            except Exception as e:
                logger.warning(f"Snapshot homepage Redis error: {e}")

            return jsonify({'error': 'snapshot_not_ready', 'hint': 'Celery build_homepage_snapshot not yet run'}), 503

        # ============================================================
        # ROUTES DE CONFIGURATION
        # ============================================================
        @misc_bp.route('/config')
        def get_config():
            """Retourne la configuration"""
            config = ctx.get_component('config')
            if config:
                return jsonify({'config': 'loaded', 'env': config.get('ENV', 'development')})
            return jsonify({'error': 'Config not found'}), 404

        # ============================================================
        # ROUTES API - RÉ-ANALYSE
        # ============================================================
        @misc_bp.route('/api/reanalyze-articles', methods=['POST'])
        @superadmin_required  # re-analyse TOUS les articles : tres couteux
        def reanalyze_articles():
            """Ré-analyse tous les articles avec les thèmes actuels"""
            try:
                theme_analyzer = ctx.get_component('theme_analyzer')
                if not theme_analyzer:
                    return jsonify({'success': False, 'error': 'ThemeAnalyzer non disponible'}), 500

                db_manager = ctx.get_component('db_manager')
                if not db_manager:
                    return jsonify({'success': False, 'error': 'DB Manager non disponible'}), 500

                logger.info("[MIGRATION] Démarrage de la ré-analyse des articles...")
                theme_analyzer.reanalyze_all_articles()

                conn = db_manager.get_connection()
                cursor = conn.cursor()

                cursor.execute("SELECT COUNT(*) FROM articles")
                total_articles = cursor.fetchone()[0]

                cursor.execute("""
                    SELECT COUNT(DISTINCT article_id)
                    FROM theme_analyses
                    WHERE confidence >= 0.15
                """)
                analyzed_articles = cursor.fetchone()[0]

                cursor.execute("""
                    SELECT theme_id, COUNT(DISTINCT article_id) as count
                    FROM theme_analyses
                    WHERE confidence >= 0.15
                    GROUP BY theme_id
                """)

                theme_counts = {row[0]: row[1] for row in cursor.fetchall()}
                conn.close()

                return jsonify({
                    'success': True,
                    'message': 'Ré-analyse terminée avec succès',
                    'results': {
                        'total_articles': total_articles,
                        'analyzed_articles': analyzed_articles,
                        'themes_detected': len(theme_counts),
                        'theme_distribution': theme_counts
                    }
                })

            except Exception as e:
                logger.error(f"Erreur ré-analyse articles: {e}")
                return jsonify({'success': False, 'error': str(e)}), 500

        # ============================================================
        # ROUTES API - STATISTIQUES SYSTÈME
        # ============================================================
        # Cache en mémoire pour hardware-stats (évite process_iter + cpu_percent à chaque requête)
        _hw_cache = {'data': None, 'ts': 0, 'llama': None, 'llama_ts': 0}

        @misc_bp.route('/api/system/hardware-stats')
        def get_system_stats():
            """Récupère les statistiques système — cache mémoire 10s, llama check 60s"""
            now = time.time()

            # Retourner le cache si < 10s (évite saturation avec N visiteurs)
            if _hw_cache['data'] and (now - _hw_cache['ts']) < 10:
                return jsonify(_hw_cache['data'])

            cpu_percent = 0
            memory_used_gb = 0
            memory_total_gb = 0
            memory_percent = 0
            process_memory_mb = 0
            disk_percent = 0

            try:
                # CPU — interval=0 pour non-bloquant (utilise dernier delta)
                try:
                    cpu_percent = psutil.cpu_percent(interval=0)
                except Exception as e:
                    logger.warning(f"Erreur CPU: {e}")

                # Mémoire
                try:
                    memory = psutil.virtual_memory()
                    memory_used_gb = memory.used / (1024 ** 3)
                    memory_total_gb = memory.total / (1024 ** 3)
                    memory_percent = memory.percent
                except Exception as e:
                    logger.warning(f"Erreur mémoire: {e}")

                # Processus Python actuel
                try:
                    process = psutil.Process(os.getpid())
                    process_memory_mb = process.memory_info().rss / (1024 ** 2)
                except Exception as e:
                    logger.warning(f"Erreur processus: {e}")

                # Llama — check lourd (process_iter), cache 60s
                llama_active = False
                llama_memory_mb = 0
                if _hw_cache['llama'] is not None and (now - _hw_cache['llama_ts']) < 60:
                    llama_active = _hw_cache['llama']['active']
                    llama_memory_mb = _hw_cache['llama']['memory_mb']
                else:
                    try:
                        for proc in psutil.process_iter(['pid', 'name']):
                            try:
                                proc_name = proc.info.get('name', '')
                                if proc_name and 'llama-server' in proc_name.lower():
                                    llama_active = True
                                    try:
                                        mem_info = proc.memory_info()
                                        llama_memory_mb = mem_info.rss / (1024 ** 2)
                                    except:
                                        pass
                                    break
                            except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
                                continue
                    except Exception as e:
                        logger.warning(f"Erreur détection Llama: {e}")
                    _hw_cache['llama'] = {'active': llama_active, 'memory_mb': round(llama_memory_mb, 1)}
                    _hw_cache['llama_ts'] = now

                # Disque
                try:
                    if os.name == 'nt':
                        disk = psutil.disk_usage('C:\\')
                    else:
                        disk = psutil.disk_usage('/')
                    disk_percent = disk.percent
                except Exception as e:
                    logger.warning(f"Erreur lecture disque: {e}")

                result = {
                    'success': True,
                    'cpu': {
                        'percent': round(cpu_percent, 1),
                        'status': 'high' if cpu_percent > 80 else 'medium' if cpu_percent > 50 else 'low'
                    },
                    'memory': {
                        'used_gb': round(memory_used_gb, 2),
                        'total_gb': round(memory_total_gb, 2),
                        'percent': round(memory_percent, 1),
                        'process_mb': round(process_memory_mb, 1)
                    },
                    'llama': {
                        'active': llama_active,
                        'memory_mb': round(llama_memory_mb, 1) if llama_active else 0
                    },
                    'disk': {
                        'percent': round(disk_percent, 1)
                    },
                    'timestamp': now
                }

                _hw_cache['data'] = result
                _hw_cache['ts'] = now
                return jsonify(result)

            except Exception as e:
                logger.error(f"Erreur stats système: {e}")
                return jsonify({
                    'success': False,
                    'error': str(e),
                    'fallback_data': {
                        'cpu': {'percent': 0},
                        'memory': {'percent': 0},
                        'disk': {'percent': 0}
                    }
                }), 500

        # ============================================================
        # ROUTES CACHE GLOBAL
        # ============================================================
        @misc_bp.route('/api/cache/invalidate', methods=['POST'])
        @superadmin_required  # vide tous les caches (dont DELETE FROM web_cache)
        def invalidate_global_cache():
            """Invalide tous les caches applicatifs"""
            try:
                cleared = []
                cache_manager = getattr(ctx, 'cache_manager', None)
                if cache_manager and hasattr(cache_manager, 'clear'):
                    cache_manager.clear()
                    cleared.append('cache_manager')
                # web_cache table
                try:
                    db_manager_local = ctx.get_component('db_manager') or ctx.db_manager
                    conn = db_manager_local.get_connection()
                    cursor = conn.cursor()
                    cursor.execute("DELETE FROM web_cache")
                    deleted = cursor.rowcount
                    conn.commit()
                    conn.close()
                    cleared.append(f'web_cache ({deleted} entrées)')
                except Exception:
                    pass
                return jsonify({'success': True, 'cleared': cleared}), 200
            except Exception as e:
                logger.error(f"Erreur invalidate_global_cache: {e}")
                return jsonify({'success': False, 'error': str(e)}), 500

        @misc_bp.route('/api/monitoring/sources', methods=['GET'])
        def get_monitoring_sources():
            """État des sources de monitoring"""
            try:
                sources = {
                    'rss_manager': bool(getattr(ctx, 'rss_manager', None)),
                    'social_aggregator': bool(getattr(ctx, 'social_aggregator', None)),
                    'osome_analyzer': bool(getattr(ctx, 'osome_analyzer', None)),
                    'rag_indexer': bool(getattr(ctx, 'rag_indexer', None)),
                    'sentiment_analyzer': bool(getattr(ctx, 'sentiment_analyzer', None)),
                }
                return jsonify({'success': True, 'sources': sources}), 200
            except Exception as e:
                return jsonify({'success': False, 'error': str(e)}), 500

        # ── Route Contact / Demande RSS ──────────────────────────
        @misc_bp.route('/contact', methods=['POST'])
        @public_rate_limit('contact', 10, 3600)
        def contact():
            """Reçoit le formulaire de contact et envoie un email à l'administrateur."""
            from flask import request as req, jsonify as jsn
            data    = req.get_json(silent=True) or {}
            name    = (data.get('name')    or '').strip()
            email   = (data.get('email')   or '').strip()
            message = (data.get('message') or '').strip()
            is_rss  = bool(data.get('is_rss_request'))
            rss_url = (data.get('rss_url') or '').strip()

            if not email or not message:
                return jsn({'ok': False, 'error': 'Email et message requis'}), 400
            if '@' not in email:
                return jsn({'ok': False, 'error': 'Email invalide'}), 400
            if len(message) > 2000:
                return jsn({'ok': False, 'error': 'Message trop long (2000 caractères max)'}), 400

            from Flask.utils.mailer import mail_config, send_mail
            cfg = mail_config()
            if cfg is None:
                logger.warning("[CONTACT] EMAIL_ADDRESS/EMAIL_PASSWORD non configurés")
                return jsn({'ok': False, 'error': 'Service email non configuré'}), 503

            subject = ('[GEOPOL] Demande source RSS — ' if is_rss else '[GEOPOL] Contact — ') + (name or email)
            rss_line = f"\n\nSource RSS demandée : {rss_url}" if is_rss and rss_url else ''
            body_text = (
                f"De : {name or '(non renseigné)'} <{email}>\n"
                f"Type : {'Demande ajout source RSS' if is_rss else 'Message général'}\n"
                f"{rss_line}\n\n"
                f"Message :\n{message}"
            )
            # Le message du visiteur arrive sur la boîte de l'administrateur (expéditeur = destinataire), Reply-To = le visiteur
            if send_mail(cfg, cfg.address, subject, text=body_text, reply_to=email):
                logger.info(f"[CONTACT] Message reçu de {email} (RSS={is_rss})")
                return jsn({'ok': True})
            logger.error("[CONTACT] Erreur envoi (voir [MAIL] ci-dessus)")
            return jsn({'ok': False, 'error': 'Erreur lors de l\'envoi'}), 500

        # Enregistrer le blueprint
        ctx.app.register_blueprint(misc_bp)
        ctx.set_component('misc_routes_blueprint', misc_bp)
        ctx.set_component('misc_routes_initialized', True)

        logger.info("[OK] Module Misc Routes initialisé avec succès (routes principales: /, /dashboard)")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec de l'initialisation de Misc Routes: {e}")
        ctx.misc_routes_module = {'initialized': False, 'error': str(e)}
        return ctx
