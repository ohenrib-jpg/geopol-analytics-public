"""
omega_bridge.py — DS_Agent / EMMA Intelligence Platform

Client HTTP pour l'Omega Engine d'EMMA.
Fournit un accès aux sweep, résultats courants, historique et métriques.
Fallback élégant si Flask down.

Usage:
    from omega_bridge import trigger_sweep, get_current
    sweep_result = trigger_sweep()  # déclenche un sweep et attend le résultat
    current = get_current()         # dernier delta calculé
"""

import urllib.request
import urllib.parse
import urllib.error
import json
import logging
import time

from internal_auth import internal_headers

logger = logging.getLogger(__name__)

FLASK_BASE = 'http://localhost:5000'  # API principale Flask (différent de RAG 5001)
TIMEOUT    = 3.0   # secondes — ne jamais bloquer l'agent
_UA        = 'EMMA-DS-Agent/1.0'


# ─── Helpers HTTP ──────────────────────────────────────────────────────────

def _make_request(endpoint: str, method: str = 'GET', data: dict = None) -> dict:
    """
    Requête HTTP simple avec timeout et gestion d'erreur.
    Retourne toujours un dict (peut être vide en cas d'erreur).
    """
    url = f"{FLASK_BASE}{endpoint}"
    req = None
    try:
        if method == 'POST':
            if data:
                data_bytes = json.dumps(data).encode('utf-8')
                req = urllib.request.Request(url, data=data_bytes, headers={
                    'User-Agent': _UA,
                    'Content-Type': 'application/json',
                    **internal_headers(),
                }, method='POST')
            else:
                req = urllib.request.Request(url, headers={'User-Agent': _UA, **internal_headers()},
                                             method='POST')
        else:
            req = urllib.request.Request(url, headers={'User-Agent': _UA})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            resp_data = resp.read().decode('utf-8', errors='replace')
            if resp_data:
                return json.loads(resp_data)
            return {}
    except urllib.error.URLError as e:
        logger.debug('[OMEGA] %s %s: URLError %s', method, endpoint, e)
    except json.JSONDecodeError as e:
        logger.debug('[OMEGA] %s %s: JSON decode error %s', method, endpoint, e)
    except Exception as e:
        logger.debug('[OMEGA] %s %s: %s', method, endpoint, e)
    return {}


# ─── Fonctions principales ────────────────────────────────────────────────

def trigger_sweep() -> dict:
    """
    Déclenche un sweep Omega manuel et retourne le résultat.
    Si le serveur est indisponible, retourne un dict vide.
    """
    logger.info('[OMEGA] Déclenchement sweep manuel')
    return _make_request('/api/omega/sweep', method='POST')


def get_current() -> dict:
    """
    Récupère le dernier OmegaResult calculé.
    Retourne un dict avec les clés 'direction', 'changes', etc.
    """
    return _make_request('/api/omega/current')


def get_situation() -> dict:
    """
    Récupère la situation Omega enrichie (risk_level calculé, sparklines, ds_agent_report).
    Contrairement à get_current() qui retourne le delta brut,
    cette route calcule le risk_level depuis critical_count + direction.
    """
    return _make_request('/api/omega/situation')


def get_history(limit: int = 3) -> dict:
    """
    Récupère l'historique des derniers runs Omega.
    Retourne un dict avec 'runs' (liste) et 'count'.
    """
    return _make_request(f'/api/omega/history?limit={limit}')


def get_metrics() -> dict:
    """
    Récupère les définitions des seuils (NUMERIC_METRICS, COUNT_METRICS).
    """
    return _make_request('/api/omega/metrics')


def get_stats() -> dict:
    """
    Statistiques de la mémoire Omega (hot_runs, alerted_signals, etc.)
    """
    return _make_request('/api/omega/stats')


# ─── Fonction de test de connectivité ─────────────────────────────────────

def test_connection() -> bool:
    """
    Vérifie si l'API Omega est accessible.
    Retourne True si GET /api/omega/current répond avec un statut 200.
    """
    try:
        data = get_current()
        return 'direction' in data  # réponse valide (même vide)
    except Exception:
        return False


# ─── Classe wrapper pour daemon_analyzer ────────────────────────────────

class OmegaBridge:
    """
    Wrapper orienté-objet autour des fonctions du module omega_bridge.
    Utilisé par daemon_analyzer.py pour l'intégration DS_Agent ↔ Omega.
    """

    def trigger_sweep(self) -> dict:
        return trigger_sweep()

    def get_current(self) -> dict:
        return get_current()

    def get_situation(self) -> dict:
        return get_situation()

    def get_history(self, limit: int = 3) -> dict:
        return get_history(limit=limit)

    def get_metrics(self) -> dict:
        return get_metrics()

    def get_stats(self) -> dict:
        return get_stats()

    def test_connection(self) -> bool:
        return test_connection()


# ─── Exemple d'usage ──────────────────────────────────────────────────────

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    print('Test de connexion Omega Engine…')
    if test_connection():
        print('[OK] Connecte')
        print('Metriques:', json.dumps(get_metrics(), indent=2, ensure_ascii=False))
        print('Courant:', json.dumps(get_current(), indent=2, ensure_ascii=False))
    else:
        print('[ERROR] Serveur Omega inaccessible (Flask down ou port different)')
        print('Assurez-vous que Flask tourne sur', FLASK_BASE)