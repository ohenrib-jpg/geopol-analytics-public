"""
Dev CLI Agent - Lanceur du process agent
Gestion start/stop/PID/status
"""
import os
import sys
import json
import signal
import subprocess
import logging
from typing import Dict, Any, Optional
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOG_DIR = os.path.join(PROJECT_ROOT, 'instance', 'dev_cli')
PID_FILE = os.path.join(LOG_DIR, 'agent.pid')
AGENT_SCRIPT = os.path.join(PROJECT_ROOT, 'Flask', 'dev_cli', 'agent_core.py')
STATUS_FILE = os.path.join(LOG_DIR, 'agent_status.json')


def _get_pid() -> Optional[int]:
    """Lit le PID du process agent"""
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, 'r') as f:
                return int(f.read().strip())
    except (ValueError, IOError):
        pass
    return None


def _is_process_running(pid: int) -> bool:
    """Vérifie si un process est en cours d'exécution"""
    if pid is None:
        return False

    try:
        if sys.platform == 'win32':
            # Windows: utiliser tasklist
            result = subprocess.run(
                ['tasklist', '/FI', f'PID eq {pid}'],
                capture_output=True,
                text=True
            )
            return str(pid) in result.stdout
        else:
            # Unix: utiliser kill -0
            os.kill(pid, 0)
            return True
    except (OSError, subprocess.SubprocessError):
        return False


def start_agent() -> Dict[str, Any]:
    """Démarre l'agent CLI"""
    # Vérifier si déjà en cours
    pid = _get_pid()
    if pid and _is_process_running(pid):
        return {
            'success': False,
            'error': f'Agent déjà en cours (PID: {pid})',
            'pid': pid,
            'status': 'already_running'
        }

    try:
        # Créer les répertoires
        os.makedirs(LOG_DIR, exist_ok=True)

        # Démarrer le process
        if sys.platform == 'win32':
            # Windows: utiliser CREATE_NEW_PROCESS_GROUP pour isolation
            process = subprocess.Popen(
                [sys.executable, AGENT_SCRIPT],
                cwd=PROJECT_ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
                close_fds=True
            )
        else:
            # Unix: utiliser start_new_session
            process = subprocess.Popen(
                [sys.executable, AGENT_SCRIPT],
                cwd=PROJECT_ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True
            )

        pid = process.pid

        # Sauvegarder le statut
        _save_status({
            'pid': pid,
            'started_at': datetime.now().isoformat(),
            'status': 'running'
        })

        logger.info(f"Agent démarré (PID: {pid})")

        return {
            'success': True,
            'pid': pid,
            'status': 'started',
            'message': f'Agent démarré (PID: {pid})'
        }

    except Exception as e:
        logger.error(f"Erreur démarrage agent: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'status': 'error'
        }


def stop_agent() -> Dict[str, Any]:
    """Arrête l'agent CLI"""
    pid = _get_pid()

    if not pid:
        return {
            'success': False,
            'error': 'Aucun agent en cours',
            'status': 'not_running'
        }

    if not _is_process_running(pid):
        # Nettoyer le PID file
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
        return {
            'success': True,
            'message': 'Agent déjà arrêté',
            'status': 'stopped'
        }

    try:
        if sys.platform == 'win32':
            # Windows: utiliser taskkill
            subprocess.run(['taskkill', '/F', '/PID', str(pid)], capture_output=True)
        else:
            # Unix: SIGTERM puis SIGKILL
            os.kill(pid, signal.SIGTERM)
            import time
            time.sleep(2)
            if _is_process_running(pid):
                os.kill(pid, signal.SIGKILL)

        # Nettoyer
        try:
            os.remove(PID_FILE)
        except OSError:
            pass

        _save_status({
            'stopped_at': datetime.now().isoformat(),
            'status': 'stopped'
        })

        logger.info(f"Agent arrêté (PID: {pid})")

        return {
            'success': True,
            'pid': pid,
            'status': 'stopped',
            'message': f'Agent arrêté (PID: {pid})'
        }

    except Exception as e:
        logger.error(f"Erreur arrêt agent: {e}", exc_info=True)
        return {
            'success': False,
            'error': str(e),
            'status': 'error'
        }


def is_running() -> bool:
    """Vérifie si l'agent est en cours d'exécution"""
    pid = _get_pid()
    return _is_process_running(pid) if pid else False


def get_status() -> Dict[str, Any]:
    """Récupère le statut de l'agent"""
    pid = _get_pid()
    running = _is_process_running(pid) if pid else False

    # Charger le statut sauvegardé
    saved_status = {}
    if os.path.exists(STATUS_FILE):
        try:
            with open(STATUS_FILE, 'r') as f:
                saved_status = json.load(f)
        except (json.JSONDecodeError, IOError):
            pass

    # Calculer l'uptime
    uptime = None
    if running and saved_status.get('started_at'):
        try:
            started = datetime.fromisoformat(saved_status['started_at'])
            delta = datetime.now() - started
            uptime = str(delta).split('.')[0]  # Sans les microsecondes
        except (ValueError, TypeError):
            pass

    # Compter les tâches en attente
    tasks_dir = os.path.join(LOG_DIR, 'tasks')
    results_dir = os.path.join(LOG_DIR, 'results')
    pending_tasks = 0
    completed_tasks = 0

    try:
        if os.path.exists(tasks_dir):
            task_files = [f for f in os.listdir(tasks_dir) if f.endswith('.json')]
            if os.path.exists(results_dir):
                result_files = set(os.listdir(results_dir))
                pending_tasks = sum(1 for f in task_files if f not in result_files)
                completed_tasks = sum(1 for f in task_files if f in result_files)
            else:
                pending_tasks = len(task_files)
    except OSError:
        pass

    return {
        'running': running,
        'pid': pid,
        'status': 'running' if running else 'stopped',
        'uptime': uptime,
        'pending_tasks': pending_tasks,
        'completed_tasks': completed_tasks,
        'provider': saved_status.get('provider', 'openrouter'),
        'started_at': saved_status.get('started_at')
    }


def _save_status(status: Dict[str, Any]):
    """Sauvegarde le statut de l'agent"""
    os.makedirs(LOG_DIR, exist_ok=True)
    try:
        # Fusionner avec le statut existant
        existing = {}
        if os.path.exists(STATUS_FILE):
            try:
                with open(STATUS_FILE, 'r') as f:
                    existing = json.load(f)
            except (json.JSONDecodeError, IOError):
                pass

        existing.update(status)

        with open(STATUS_FILE, 'w') as f:
            json.dump(existing, f, indent=2, ensure_ascii=False)
    except IOError as e:
        logger.warning(f"Erreur sauvegarde statut: {e}")
