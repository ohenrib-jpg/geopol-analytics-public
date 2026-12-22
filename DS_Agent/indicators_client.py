"""
indicators_client.py — DS_Agent / EMMA Intelligence Platform

Client HTTP unifié pour les indicateurs temps réel d'EMMA (économique, géopolitique, social, flux, thématique).
Fournit un accès aux données quantitatives avec cache mémoire et gestion d'erreur élégante.

Usage:
    from indicators_client import IndicatorsClient
    client = IndicatorsClient()
    snapshot = client.get_all()  # récupère tous les indicateurs
    summary = client.format_summary(snapshot)
"""

import urllib.request
import urllib.parse
import urllib.error
import json
import logging
import time
from typing import Dict, List, Optional, Any
import os

# Configuration (identique à config.py mais définie localement pour éviter les problèmes d'import)
FLASK_API_BASE = 'http://localhost:5000'  # API principale Flask (différent de RAG 5001)
INDICATORS_TIMEOUT = 8.0   # secondes — court pour éviter la contention des workers Gunicorn
INDICATORS_CACHE_TTL = 300  # secondes — 5 min : le daemon tourne toutes les 10 min

logger = logging.getLogger(__name__)

_UA = 'EMMA-DS-Agent/1.0'


class IndicatorsClient:
    """Client HTTP unifié pour les indicateurs EMMA."""

    def __init__(self):
        self.base_url = FLASK_API_BASE
        self.timeout = INDICATORS_TIMEOUT
        self.cache_ttl = INDICATORS_CACHE_TTL
        self._cache: Dict[str, dict] = {}
        self._cache_timestamps: Dict[str, float] = {}

    def _make_request(self, endpoint: str, method: str = 'GET', data: dict = None) -> dict:
        """
        Requête HTTP simple avec timeout et gestion d'erreur.
        Retourne toujours un dict (peut être vide en cas d'erreur).
        """
        url = f"{self.base_url}{endpoint}"
        req = None
        try:
            if method == 'POST':
                if data:
                    data_bytes = json.dumps(data).encode('utf-8')
                    req = urllib.request.Request(url, data=data_bytes, headers={
                        'User-Agent': _UA,
                        'Content-Type': 'application/json',
                    }, method='POST')
                else:
                    req = urllib.request.Request(url, headers={'User-Agent': _UA}, method='POST')
            else:
                req = urllib.request.Request(url, headers={'User-Agent': _UA})
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                resp_data = resp.read().decode('utf-8', errors='replace')
                if resp_data:
                    return json.loads(resp_data)
                return {}
        except urllib.error.URLError as e:
            logger.debug('[INDICATORS] %s %s: URLError %s', method, endpoint, e)
        except json.JSONDecodeError as e:
            logger.debug('[INDICATORS] %s %s: JSON decode error %s', method, endpoint, e)
        except Exception as e:
            logger.debug('[INDICATORS] %s %s: %s', method, endpoint, e)
        return {}

    def _get_cached(self, key: str) -> Optional[dict]:
        """Récupère une valeur du cache si elle est valide."""
        if key in self._cache and key in self._cache_timestamps:
            age = time.time() - self._cache_timestamps[key]
            if age < self.cache_ttl:
                return self._cache[key]
        return None

    def _set_cached(self, key: str, value: dict):
        """Stocke une valeur dans le cache."""
        self._cache[key] = value
        self._cache_timestamps[key] = time.time()

    # ===== Méthodes par domaine =====

    def get_economic(self) -> dict:
        """
        Récupère les indicateurs économiques (endpoints légers uniquement).

        Endpoints:
            - /api/economic/indices
            - /api/economic/commodities
        Note: /economic/api/markets/dashboard et /api/economic/currencies
        sont exclus car trop lents (appels yfinance/akshare externes).
        """
        cache_key = 'economic'
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        result = {
            'indices': {},
            'commodities': {},
            'success': False,
            'timestamp': time.time()
        }

        try:
            # Indices boursiers
            indices = self._make_request('/api/economic/indices')
            if indices.get('success') and 'data' in indices:
                result['indices'] = indices['data']

            # Matières premières
            commodities = self._make_request('/api/economic/commodities')
            if commodities.get('success') and 'data' in commodities:
                result['commodities'] = commodities['data']

            result['success'] = any([
                result['indices'],
                result['commodities'],
            ])

        except Exception as e:
            logger.debug('[INDICATORS] Erreur récupération économique: %s', e)

        self._set_cached(cache_key, result)
        return result

    def get_geopolitical(self) -> dict:
        """
        Récupère les indicateurs géopolitiques.

        Endpoints:
            - /api/signals/local-conflicts/geojson?days=1
            - /security-governance/api/acled/recent-news?hours=48
            - /api/signals/death-stats?days=7
        """
        cache_key = 'geopolitical'
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        result = {
            'conflicts': {},
            'acled_news': {},
            'death_stats': {},
            'success': False,
            'timestamp': time.time()
        }

        try:
            # Conflits locaux (GeoJSON) - l'endpoint peut retourner {geojson: FeatureCollection, ...}
            conflicts = self._make_request('/api/signals/local-conflicts/geojson?days=1')
            # Extraire le geojson s'il est imbriqué
            if isinstance(conflicts, dict):
                if 'geojson' in conflicts:
                    result['conflicts'] = conflicts['geojson']
                elif conflicts.get('type') == 'FeatureCollection' or conflicts.get('features'):
                    result['conflicts'] = conflicts

            # Actualités ACLED
            acled = self._make_request('/security-governance/api/acled/recent-news?hours=48')
            if acled.get('success') and 'news' in acled:
                result['acled_news'] = acled['news']
            elif isinstance(acled, list):
                result['acled_news'] = acled

            # Statistiques décès RSS
            deaths = self._make_request('/api/signals/death-stats?days=7')
            if deaths.get('success') and 'stats' in deaths:
                result['death_stats'] = deaths['stats']
            elif isinstance(deaths, dict) and 'day' in deaths:
                result['death_stats'] = deaths

            result['success'] = any([
                result['conflicts'],
                result['acled_news'],
                result['death_stats']
            ])

        except Exception as e:
            logger.debug('[INDICATORS] Erreur récupération géopolitique: %s', e)

        self._set_cached(cache_key, result)
        return result

    def get_social(self) -> dict:
        """
        Récupère les indicateurs sociaux.

        Endpoints:
            - /api/osome/metrics (seulement, car /analyze peut être lent/timeout)
        """
        cache_key = 'social'
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        result = {
            'osome_metrics': {},
            'success': False,
            'timestamp': time.time()
        }

        try:
            # Métriques OSoME (GET rapide)
            metrics = self._make_request('/api/osome/metrics')
            if isinstance(metrics, dict) and metrics.get('success'):
                # Extraire les métriques: peuvent être dans 'data', 'metrics', ou direct
                if 'data' in metrics:
                    result['osome_metrics'] = metrics['data']
                elif 'metrics' in metrics:
                    result['osome_metrics'] = metrics['metrics']
                else:
                    # Prendre toutes les clés sauf 'success' et 'period_days'
                    result['osome_metrics'] = {k: v for k, v in metrics.items() if k not in ['success', 'period_days', 'error']}
            result['success'] = bool(result['osome_metrics'])

        except Exception as e:
            logger.debug('[INDICATORS] Erreur récupération social: %s', e)

        self._set_cached(cache_key, result)
        return result

    def get_flux(self) -> dict:
        """
        Récupère les indicateurs flux stratégiques (HHI uniquement).

        Endpoints:
            - /flux-strategiques/api/indicators/hhi/<material> (exemple Lithium)
        Note: /flux-strategiques/api/gdelt/alerts exclu — scanne 12 matériaux
        via API externe GDELT, trop lent pour un cycle daemon.
        """
        cache_key = 'flux'
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        result = {
            'hhi': None,
            'success': False,
            'timestamp': time.time()
        }

        try:
            # Indicateur HHI (exemple Lithium)
            hhi = self._make_request('/flux-strategiques/api/indicators/hhi/lithium')
            if isinstance(hhi, dict) and 'value' in hhi:
                result['hhi'] = hhi
            elif isinstance(hhi, dict) and hhi.get('success') and 'hhi' in hhi:
                result['hhi'] = hhi.get('hhi', {})

            result['success'] = result['hhi'] is not None

        except Exception as e:
            logger.debug('[INDICATORS] Erreur récupération flux: %s', e)

        self._set_cached(cache_key, result)
        return result

    def get_thematic(self) -> dict:
        """
        Récupère les indicateurs thématiques.

        Endpoints:
            - /api/themes (liste uniquement, car les appels supplémentaires sont lents)
        """
        cache_key = 'thematic'
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        result = {
            'themes_count': 0,
            'themes_list': [],
            'success': False,
            'timestamp': time.time()
        }

        try:
            # Liste des thèmes — peut être {"success": true, "data": [...]} ou [...]
            themes = self._make_request('/api/themes')
            if isinstance(themes, dict):
                if themes.get('success') and 'data' in themes:
                    result['themes_list'] = themes['data']
                    result['themes_count'] = len(themes['data'])
                elif 'themes' in themes:
                    result['themes_list'] = themes['themes']
                    result['themes_count'] = len(themes['themes'])
            elif isinstance(themes, list):
                result['themes_list'] = themes
                result['themes_count'] = len(themes)

            result['success'] = result['themes_count'] > 0

        except Exception as e:
            logger.debug('[INDICATORS] Erreur récupération thématique: %s', e)

        self._set_cached(cache_key, result)
        return result

    def get_all(self) -> dict:
        """
        Récupère tous les indicateurs (snapshot complet).
        Gestion d'erreur partielle : si un domaine échoue, les autres sont conservés.
        """
        snapshot = {
            'economic': self.get_economic(),
            'geopolitical': self.get_geopolitical(),
            'social': self.get_social(),
            'flux': self.get_flux(),
            'thematic': self.get_thematic(),
            'timestamp': time.time(),
            'timestamp_iso': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        }
        return snapshot

    def format_summary(self, snapshot: dict) -> str:
        """
        Formate un résumé texte des indicateurs pour inclusion dans un prompt.

        Args:
            snapshot: dictionnaire retourné par get_all()

        Returns:
            Chaîne formatée avec les métriques clés.
        """
        lines = []
        lines.append("=== INDICATEURS TEMPS RÉEL ===")

        # Économique
        econ = snapshot.get('economic', {})
        if econ.get('success'):
            lines.append("\nÉCONOMIE:")

            # Indices
            indices = econ.get('indices', {})
            if isinstance(indices, list):
                for idx in indices[:3]:
                    name = idx.get('name', idx.get('symbol', '?'))
                    value = idx.get('value', idx.get('last', '?'))
                    change = idx.get('change', idx.get('change_percent', 0))
                    if isinstance(change, (int, float)):
                        lines.append(f"  • {name}: {value} ({change:+.1f}%)")
                    else:
                        lines.append(f"  • {name}: {value}")

            # Commodities
            commodities = econ.get('commodities', {})
            if isinstance(commodities, list):
                for comm in commodities[:2]:
                    name = comm.get('name', comm.get('symbol', '?'))
                    value = comm.get('value', comm.get('last', '?'))
                    change = comm.get('change', comm.get('change_percent', 0))
                    if isinstance(change, (int, float)):
                        lines.append(f"  • {name}: {value} ({change:+.1f}%)")
                    else:
                        lines.append(f"  • {name}: {value}")
        else:
            lines.append("\nÉCONOMIE: (données indisponibles)")

        # Géopolitique
        geo = snapshot.get('geopolitical', {})
        if geo.get('success'):
            lines.append("\nGÉOPOLITIQUE:")

            # Conflits
            conflicts = geo.get('conflicts', {})
            if isinstance(conflicts, dict) and 'features' in conflicts:
                count = len(conflicts.get('features', []))
                lines.append(f"  • Conflits actifs: {count}")

            # Décès
            deaths = geo.get('death_stats', {})
            if isinstance(deaths, dict):
                day = deaths.get('day', 0)
                week = deaths.get('week', 0)
                month = deaths.get('month', 0)
                lines.append(f"  • Victimes 24h: {day}, semaine: {week}, mois: {month}")
        else:
            lines.append("\nGÉOPOLITIQUE: (données indisponibles)")

        # Social
        social = snapshot.get('social', {})
        if social.get('success'):
            lines.append("\nSOCIAL:")
            metrics = social.get('osome_metrics', {})
            if isinstance(metrics, dict):
                posts = metrics.get('total_posts', 0) or metrics.get('node_count', 0)
                lines.append(f"  • Posts 24h: {posts:,}")
            # Autres métriques disponibles: propagation détectée si présente
            propagation = metrics.get('propagation_detected', 0) if isinstance(metrics, dict) else 0
            if propagation:
                lines.append(f"  • Propagations: {propagation}")
        else:
            lines.append("\nSOCIAL: (données indisponibles)")

        # Flux
        flux = snapshot.get('flux', {})
        if flux.get('success'):
            lines.append("\nFLUX:")

            # Alertes
            alerts = flux.get('alerts', [])
            if isinstance(alerts, list):
                count = len(alerts)
                lines.append(f"  • Alertes matières critiques: {count}")
                for alert in alerts[:2]:
                    material = alert.get('material', alert.get('name', '?'))
                    severity = alert.get('severity', '?')
                    lines.append(f"    - {material} ({severity})")

            # HHI
            hhi = flux.get('hhi', {})
            if isinstance(hhi, dict) and 'value' in hhi:
                value = hhi.get('value')
                material = hhi.get('material', 'Lithium')
                lines.append(f"  • HHI {material}: {value}")
        else:
            lines.append("\nFLUX: (données indisponibles)")

        # Thématique
        thematic = snapshot.get('thematic', {})
        if thematic.get('success'):
            lines.append("\nTHÉMATIQUE:")
            count = thematic.get('themes_count', 0)
            if count:
                lines.append(f"  • Thèmes actifs: {count}")
        else:
            lines.append("\nTHÉMATIQUE: (données indisponibles)")

        lines.append("\n=== FIN INDICATEURS ===")
        return "\n".join(lines)

    def save_snapshot(self, snapshot: dict, directory: str = 'snapshots'):
        """
        Sauvegarde le snapshot JSON dans un fichier avec horodatage.

        Args:
            snapshot: dictionnaire retourné par get_all()
            directory: répertoire de sauvegarde (relatif au script)
        """
        try:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            target_dir = os.path.join(script_dir, directory)
            os.makedirs(target_dir, exist_ok=True)

            timestamp = snapshot.get('timestamp_iso', time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
            filename = f"indicators_{timestamp.replace(':', '').replace('-', '')[:15]}.json"
            filepath = os.path.join(target_dir, filename)

            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(snapshot, f, indent=2, ensure_ascii=False)

            logger.info('[INDICATORS] Snapshot sauvegardé: %s', filepath)
            return filepath
        except Exception as e:
            logger.debug('[INDICATORS] Erreur sauvegarde snapshot: %s', e)
            return None


# ===== Fonctions utilitaires =====

def test_connection() -> bool:
    """Teste la connexion à l'API Flask."""
    client = IndicatorsClient()
    try:
        # Test simple sur un endpoint économique
        result = client._make_request('/api/economic/indices')
        return result.get('success', False) or 'data' in result
    except Exception:
        return False


# ===== Point d'entrée CLI =====

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    print('Test du client indicateurs temps reel…')
    if test_connection():
        print('[OK] Connecte a Flask API')

        client = IndicatorsClient()
        snapshot = client.get_all()

        print('\n--- Resume texte ---')
        summary = client.format_summary(snapshot)
        print(summary)

        if client.save_snapshot(snapshot):
            print('\n[OK] Snapshot sauvegarde dans snapshots/')

        print('\n--- Donnees brutes (preview) ---')
        print(json.dumps({
            'economic_success': snapshot['economic'].get('success'),
            'geopolitical_success': snapshot['geopolitical'].get('success'),
            'social_success': snapshot['social'].get('success'),
            'flux_success': snapshot['flux'].get('success'),
            'thematic_success': snapshot['thematic'].get('success'),
        }, indent=2, ensure_ascii=False))

    else:
        print('[ERROR] Serveur Flask inaccessible (Flask down ou port different)')
        print('Assurez-vous que Flask tourne sur', FLASK_API_BASE)