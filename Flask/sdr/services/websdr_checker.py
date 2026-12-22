"""
Service WebSDR Checker - Vérification des stations WebSDR

Ce service est responsable de :
- Vérification de la disponibilité des serveurs WebSDR/KiwiSDR
- Mise à jour du statut dans la base de données
- Récupération des informations des serveurs

LOGIQUE DE STATUT:
- 'online': Serveur VIVANT (répond à la requête, peu importe le code HTTP)
  Un serveur qui renvoie 403, 401, 500, etc. est VIVANT car il répond!
- 'offline': Serveur MORT (pas de réponse, timeout, erreur DNS/réseau)
  Seuls les serveurs qui ne répondent pas du tout sont "offline"
- 'unknown': Erreur inattendue lors de la vérification
"""

import logging
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class WebSDRChecker:
    """Vérifie la disponibilité des stations WebSDR et KiwiSDR"""

    def __init__(self, db_manager: Optional[Any] = None):
        """
        Initialise le checker WebSDR

        Args:
            db_manager: Gestionnaire de base de données (optionnel)
        """
        self.db_manager = db_manager
        self.timeout = 5  # Secondes pour le timeout HTTP
        logger.info("[WebSDR] WebSDRChecker initialisé")

    def _get_db_conn(self):
        """Obtient une connexion optimisée vers sdr.db (websdr_servers y est stocké)"""
        # Toujours connexion directe — le db_manager global pointe sur rss_analyzer.db
        project_root = Path(__file__).parent.parent.parent.parent
        db_path = project_root / 'instance' / 'sdr.db'
        if not db_path.exists():
            db_path = project_root / 'instance' / 'geopol.db'
        conn = sqlite3.connect(str(db_path), timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def check_server(self, url: str) -> Dict[str, Any]:
        """
        Vérifie si un serveur WebSDR est accessible.
        Stratégie "smart check" : essaie d'abord HEAD (rapide),
        puis GET si HEAD échoue ou retourne une erreur inattendue.
        Un retry automatique est effectué en cas d'erreur réseau transitoire.

        LOGIQUE DE STATUT CORRIGÉE:
        - 'online': Serveur VIVANT (répond à la requête HTTP)
          Un code 403, 401, 500 signifie que le serveur est VIVANT mais pas accessible
        - 'offline': Serveur MORT (pas de réponse, timeout, erreur DNS/réseau)
        - 'unknown': Erreur inattendue

        Args:
            url: URL du serveur à vérifier

        Returns:
            Dictionnaire avec status, response_time, accessible, etc.
        """
        def _do_request(method: str) -> Dict[str, Any]:
            start = time.time()
            try:
                req = urllib.request.Request(
                    url,
                    method=method,
                    headers={'User-Agent': 'GeoPolSDR/1.0'}
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    status_code = resp.status
                    response_time = time.time() - start
                    # Le serveur répond avec un code de succès
                    return {
                        'status': 'online',
                        'status_code': status_code,
                        'accessible': status_code < 400,
                        'response_time': response_time,
                        'checked_at': datetime.utcnow().isoformat(),
                        'method': method
                    }
            except urllib.error.HTTPError as e:
                # HEAD non supporté (405) → fallback GET
                if method == 'HEAD' and e.code in (405, 501):
                    return None  # signal pour retenter en GET
                response_time = time.time() - start
                # ✅ CORRECTION: HTTPError signifie que le serveur a RÉPONDU!
                # Le serveur est VIVANT (online) même s'il refuse l'accès (403, 401, 500)
                # Un serveur est "mort" uniquement s'il ne répond pas (URLError)
                return {
                    'status': 'online',  # Le serveur a répondu, il est vivant!
                    'status_code': e.code,
                    'accessible': e.code < 400,  # 403, 401, 500 = pas accessible mais vivant
                    'response_time': response_time,
                    'checked_at': datetime.utcnow().isoformat(),
                    'method': method,
                    'http_error': str(e.reason) if hasattr(e, 'reason') else f'HTTP {e.code}'
                }
            except urllib.error.URLError as e:
                # ❌ C'est ICI qu'un serveur est vraiment "offline" (pas de réponse)
                return {
                    'status': 'offline',  # Pas de réponse = serveur mort
                    'status_code': 0,
                    'accessible': False,
                    'response_time': None,
                    'checked_at': datetime.utcnow().isoformat(),
                    'error': str(e.reason),
                    'method': method
                }
            except Exception as e:
                logger.warning(f"[WebSDR] Erreur check {url} ({method}): {e}")
                return {
                    'status': 'unknown',
                    'status_code': 0,
                    'accessible': False,
                    'response_time': None,
                    'checked_at': datetime.utcnow().isoformat(),
                    'method': method,
                    'error': str(e)
                }

        max_retries = 2
        for attempt in range(1, max_retries + 1):
            # 1. Essai HEAD
            result = _do_request('HEAD')
            # Si HEAD non supporté → fallback GET
            if result is None:
                result = _do_request('GET')

            if result and result['status'] in ('online', 'offline'):
                if attempt > 1:
                    logger.debug(f"[WebSDR] {url} → {result['status']} (tentative {attempt})")
                else:
                    logger.debug(f"[WebSDR] {url} → {result['status']} ({result.get('method','?')}, {result.get('response_time') or '?':.3f}s)" if result.get('response_time') else f"[WebSDR] {url} → {result['status']}")
                return result

            if attempt < max_retries:
                logger.debug(f"[WebSDR] Retry {attempt}/{max_retries} pour {url}...")
                time.sleep(1)

        # Tous les essais ont échoué
        logger.warning(f"[WebSDR] {url} inaccessible après {max_retries} tentatives")
        return result or {
            'status': 'unknown',
            'status_code': 0,
            'accessible': False,
            'response_time': None,
            'checked_at': datetime.utcnow().isoformat()
        }

    def check_all_servers(self) -> List[Dict[str, Any]]:
        """
        Vérifie tous les serveurs enregistrés en base

        Returns:
            Liste des résultats de vérification
        """
        results = []
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute(
                'SELECT id, name, url FROM websdr_servers ORDER BY name'
            )
            rows = cursor.fetchall()
            conn.close()

            for row in rows:
                server_id, name, url = row
                if not url:
                    continue
                result = self.check_server(url)
                result['id'] = server_id
                result['name'] = name
                result['url'] = url

                # Mettre à jour le statut en DB
                self._update_server_status(
                    server_id,
                    result['status'],
                    result.get('response_time')
                )
                results.append(result)

        except Exception as e:
            logger.error(f"[WebSDR] Erreur check all servers: {e}")

        return results

    def _update_server_status(
        self, server_id: int, status: str, response_time: Optional[float]
    ):
        """Met à jour le statut d'un serveur en base"""
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE websdr_servers
                SET status = ?, last_seen = ?, response_time = ?
                WHERE id = ?
            ''', (status, datetime.utcnow().isoformat(), response_time, server_id))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"[WebSDR] Erreur update status server {server_id}: {e}")

    def get_all_servers(self) -> List[Dict[str, Any]]:
        """Retourne tous les serveurs enregistrés"""
        try:
            conn = self._get_db_conn()
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, name, url, location, country,
                       latitude, longitude, status, last_seen,
                       response_time, freq_range, sdr_type
                FROM websdr_servers
                ORDER BY status DESC, name
            ''')
            rows = cursor.fetchall()
            conn.close()

            return [{
                'id': row[0],
                'name': row[1],
                'url': row[2],
                'location': row[3],
                'country': row[4],
                'latitude': float(row[5]) if row[5] else None,
                'longitude': float(row[6]) if row[6] else None,
                'status': row[7] or 'unknown',
                'last_seen': row[8],
                'response_time': float(row[9]) if row[9] else None,
                'freq_range': row[10] or '0-30',
                'type': row[11] or 'websdr'
            } for row in rows]

        except Exception as e:
            logger.error(f"[WebSDR] Erreur get_all_servers: {e}")
            return []