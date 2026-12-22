"""
Module System - Routes système sécurisées
Inclut shutdown et statistiques système avec authentification
"""

import hmac
import os
import sys
import signal
import psutil
import time
import threading
import logging
from flask import Blueprint, jsonify, request
from functools import wraps
from typing import Optional, Callable

from Flask.utils.access import is_authenticated, is_superadmin

logger = logging.getLogger(__name__)

# ============================================================================
# CONFIGURATION SÉCURITÉ
# ============================================================================

# Plus de liste blanche d'IP : derriere nginx, gunicorn (127.0.0.1:5000) voit
# TOUTES les requetes venir de 127.0.0.1 — l'arret etait ouvert a tout internet.
# SHUTDOWN_ALLOWED_IPS et SHUTDOWN_SECURITY_ENABLED ne sont plus lus.

# Jeton pour les appels scriptes (en-tete « Authorization: Bearer <jeton> »)
SHUTDOWN_TOKEN = os.getenv('SHUTDOWN_AUTH_TOKEN', '')


# ============================================================================
# DÉCORATEURS DE SÉCURITÉ
# ============================================================================

def _valid_bearer_token() -> bool:
    """Jeton de l'en-tete Authorization (jamais dans l'URL : il finirait dans les
    journaux nginx), compare en temps constant ; un jeton non configure ne vaut rien."""
    auth_header = request.headers.get('Authorization', '')
    if not SHUTDOWN_TOKEN or not auth_header.startswith('Bearer '):
        return False
    return hmac.compare_digest(auth_header[len('Bearer '):].strip().encode(),
                               SHUTDOWN_TOKEN.encode())


def require_auth(f: Callable) -> Callable:
    """
    Routes systeme sensibles : session super-admin, ou jeton Bearer
    (SHUTDOWN_AUTH_TOKEN) pour les appels scriptes.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        client_ip = (request.headers.get('X-Real-IP')
                     or (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
                     or request.remote_addr)
        if is_superadmin() or _valid_bearer_token():
            logger.info(f"[SECURITY] Acces autorise a {request.path} depuis {client_ip}")
            return f(*args, **kwargs)

        logger.warning(f"[SECURITY] ACCES REFUSE a {request.path} depuis {client_ip}")
        if not is_authenticated():
            return jsonify({'status': 'error', 'error': 'Connexion requise',
                            'code': 'AUTH_REQUIRED'}), 401
        return jsonify({'status': 'error', 'error': "Accès réservé à l'administrateur",
                        'code': 'FORBIDDEN'}), 403

    return decorated_function


def audit_log(action: str, details: dict):
    """
    Logger les actions sensibles pour audit
    """
    client_ip = request.remote_addr if request else 'N/A'
    user_agent = request.headers.get('User-Agent', 'N/A') if request else 'N/A'

    log_entry = {
        'timestamp': time.time(),
        'action': action,
        'client_ip': client_ip,
        'user_agent': user_agent,
        'details': details
    }

    logger.warning(f"[AUDIT] {action} | IP: {client_ip} | Details: {details}")

    # TODO: Sauvegarder dans fichier d'audit ou base de données
    # with open('audit.log', 'a') as f:
    #     f.write(json.dumps(log_entry) + '\n')


# ============================================================================
# FONCTIONS DE SHUTDOWN
# ============================================================================

def shutdown_geopol_services() -> tuple[bool, list]:
    """
    Arrête proprement tous les services GEOPOL

    Returns:
        (success, services_stopped)
    """
    logger.info("🔴 Arrêt propre de GEOPOL...")
    services_stopped = []

    try:
        # 1. Arrêter le serveur Flask (celui qui exécute ce script)
        logger.info("  → Arrêt du serveur Flask...")
        services_stopped.append("Flask")

        # 2. Trouver et arrêter le serveur Llama (modèle GGUF)
        logger.info("  → Recherche du serveur IA...")
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                # Détecter llama-server.exe
                if 'llama-server.exe' in proc.info['name'].lower():
                    logger.info(f"  → Arrêt du serveur IA (PID: {proc.info['pid']})")
                    proc.terminate()
                    services_stopped.append("Serveur IA (GGUF)")

                    # Attendre la fermeture gracieuse (max 5 secondes)
                    try:
                        proc.wait(timeout=5)
                    except psutil.TimeoutExpired:
                        logger.warning(f"  [WARN] Forçage de l'arrêt du serveur IA...")
                        proc.kill()

            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # 3. Nettoyer les processus Python liés à GEOPOL
        current_pid = os.getpid()
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                if proc.info['pid'] == current_pid:
                    continue

                cmdline = ' '.join(proc.info['cmdline'] or [])
                if 'run.py' in cmdline or 'flask' in cmdline.lower():
                    logger.info(f"  → Arrêt du processus Flask (PID: {proc.info['pid']})")
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except psutil.TimeoutExpired:
                        proc.kill()

            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        logger.info("[OK] Arrêt terminé avec succès")
        logger.info(f"Services arrêtés: {', '.join(services_stopped)}")

        return True, services_stopped

    except Exception as e:
        logger.error(f"[ERROR] Erreur lors de l'arrêt: {e}")
        return False, []


def delayed_shutdown():
    """Arrête Flask après un délai pour permettre la réponse HTTP"""
    time.sleep(2)
    logger.info("[SHUTDOWN] Arrêt de Flask...")
    os.kill(os.getpid(), signal.SIGTERM)


# ============================================================================
# BLUEPRINT ET ROUTES
# ============================================================================

def create_system_blueprint() -> Blueprint:
    """
    Crée le blueprint pour les routes système sécurisées

    Returns:
        Blueprint Flask configuré
    """
    bp = Blueprint('system', __name__)

    # ========================================================================
    # ROUTE: SHUTDOWN (SÉCURISÉE)
    # ========================================================================
    @bp.route('/shutdown', methods=['POST'])
    @require_auth
    def shutdown():
        """
        Arrête proprement le système GEOPOL

        SÉCURITÉ:
        - Session super-admin, ou en-tête Authorization: Bearer <SHUTDOWN_AUTH_TOKEN>
        - Logs d'audit automatiques
        - Méthode POST uniquement

        Returns:
            200: Arrêt en cours
            401 / 403: Accès non autorisé
            500: Erreur
        """
        try:
            # Audit log
            audit_log('SHUTDOWN_REQUESTED', {
                'client_ip': request.remote_addr,
                'method': request.method
            })

            # Exécuter shutdown
            success, services = shutdown_geopol_services()

            # Audit log
            audit_log('SHUTDOWN_EXECUTED', {
                'success': success,
                'services_stopped': services
            })

            # Arrêter Flask après avoir envoyé la réponse
            threading.Thread(target=delayed_shutdown, daemon=True).start()

            return jsonify({
                'status': 'success' if success else 'error',
                'message': 'Arrêt en cours...',
                'services_stopped': services,
                'redirect': '/shutdown-complete'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur shutdown: {e}")
            audit_log('SHUTDOWN_ERROR', {'error': str(e)})

            return jsonify({
                'status': 'error',
                'message': str(e)
            }), 500


    # ========================================================================
    # ROUTE: SYSTEM STATS (SÉCURISÉE)
    # ========================================================================
    @bp.route('/stats', methods=['GET'])
    @require_auth
    def system_stats():
        """
        Retourne les statistiques système

        SÉCURITÉ: Requiert authentification

        Returns:
            200: Statistiques système
            403: Accès non autorisé
        """
        try:
            # CPU
            cpu_percent = psutil.cpu_percent(interval=0.1)
            cpu_count = psutil.cpu_count()

            # Mémoire
            memory = psutil.virtual_memory()
            memory_used_gb = memory.used / (1024 ** 3)
            memory_total_gb = memory.total / (1024 ** 3)

            # Processus Python actuel
            process = psutil.Process(os.getpid())
            process_memory_mb = process.memory_info().rss / (1024 ** 2)

            # Disque
            if os.name == 'nt':  # Windows
                disk = psutil.disk_usage('C:\\')
            else:  # Linux/Mac
                disk = psutil.disk_usage('/')

            return jsonify({
                'status': 'success',
                'cpu': {
                    'percent': round(cpu_percent, 1),
                    'count': cpu_count,
                    'status': 'high' if cpu_percent > 80 else 'medium' if cpu_percent > 50 else 'low'
                },
                'memory': {
                    'used_gb': round(memory_used_gb, 2),
                    'total_gb': round(memory_total_gb, 2),
                    'percent': round(memory.percent, 1),
                    'process_mb': round(process_memory_mb, 1)
                },
                'disk': {
                    'used_gb': round(disk.used / (1024 ** 3), 2),
                    'total_gb': round(disk.total / (1024 ** 3), 2),
                    'percent': round(disk.percent, 1)
                },
                'process': {
                    'pid': os.getpid(),
                    'memory_mb': round(process_memory_mb, 1)
                },
                'timestamp': time.time()
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur system_stats: {e}")
            return jsonify({
                'status': 'error',
                'error': str(e)
            }), 500


    # ========================================================================
    # ROUTE: TEST AUTH (PUBLIC - pour tester l'auth)
    # ========================================================================
    @bp.route('/test-auth', methods=['GET'])
    @require_auth
    def test_auth():
        """
        Verifie l'acces aux routes systeme (super-admin ou jeton).
        N'est plus public : elle indiquait a chaque visiteur qu'il etait autorise.
        """
        return jsonify({
            'status': 'info',
            'authorized': True,
            'via': 'superadmin' if is_superadmin() else 'token',
            'token_configured': bool(SHUTDOWN_TOKEN),
            'usage': 'curl -X POST -H "Authorization: Bearer <jeton>" /api/system/shutdown',
        })


    logger.info("[OK] Blueprint system créé avec routes sécurisées")
    return bp


# ============================================================================
# INTÉGRATION AVEC APP_FACTORY
# ============================================================================

def init_system_routes(ctx):
    """
    Initialise les routes système dans le contexte de l'application

    Args:
        ctx: AppContext avec app Flask

    Returns:
        AppContext mis à jour
    """
    logger.info("[SYSTEM] Initialisation routes système sécurisées...")

    try:
        # Créer le blueprint
        system_bp = create_system_blueprint()

        # Enregistrer dans Flask avec prefix /api/system
        ctx.app.register_blueprint(system_bp, url_prefix='/api/system')

        # Stocker dans le contexte
        ctx.system_module = {
            'initialized': True,
            'security_enabled': True,
            'routes': ['/api/system/shutdown', '/api/system/stats', '/api/system/test-auth']
        }

        logger.info("[OK] Routes système enregistrées:")
        logger.info("  - POST /api/system/shutdown (SÉCURISÉ)")
        logger.info("  - GET  /api/system/stats (SÉCURISÉ)")
        logger.info("  - GET  /api/system/test-auth (SÉCURISÉ)")

        if not SHUTDOWN_TOKEN:
            logger.info("[SYSTEM] SHUTDOWN_AUTH_TOKEN non défini : arrêt réservé à la session super-admin")

        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Erreur initialisation routes système: {e}")
        ctx.system_module = {'initialized': False, 'error': str(e)}
        return ctx
