"""
Carburants Gouv Connector — Prix des carburants en France
Source : data.economie.gouv.fr (Ministères économiques et financiers)
API publique sans authentification. Flux instantané v2.
"""

import logging
import requests
from datetime import datetime
from typing import Dict, Optional, Any

from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)

# Types de carburants et poids dans le panier énergie
FUEL_TYPES = {
    'gazole':  {'label': 'Gazole',  'weight': 0.45},
    'e10':     {'label': 'E10',     'weight': 0.35},
    'sp98':    {'label': 'SP98',    'weight': 0.10},
    'sp95':    {'label': 'SP95',    'weight': 0.05},
    'e85':     {'label': 'E85',     'weight': 0.03},
    'gplc':    {'label': 'GPLc',    'weight': 0.02},
}


class CarburantsGouvConnector(ConnectorBase):
    """Connecteur prix carburants France — data.economie.gouv.fr"""

    CONNECTOR_NAME = 'carburants_gouv'
    BASE_URL = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets"
    DATASET_ID = "prix-des-carburants-en-france-flux-instantane-v2"
    REQUIRED_CONFIG = []
    TIMEOUT_DEFAULT = 20

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        config = config or {}
        super().__init__(config, **kwargs)
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/2.0 (ICR module)',
            'Accept': 'application/json',
        })
        self.logger.info("[CARBURANTS] Connecteur initialisé")

    def test_connection(self) -> bool:
        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/{self.DATASET_ID}/records",
                params={'limit': 1},
                timeout=self.TIMEOUT_DEFAULT,
            )
            return resp.status_code == 200
        except Exception as e:
            self.logger.error("[CARBURANTS] Test connexion: %s", e)
            return False

    def health_check(self) -> Dict[str, Any]:
        ok = self.test_connection()
        return {
            'status': 'healthy' if ok else 'unhealthy',
            'service': 'Prix Carburants France (data.economie.gouv.fr)',
        }

    # ── Méthodes métier ──────────────────────────────────────────────

    def get_fuel_prices(self, sample_size: int = 200) -> Dict[str, Any]:
        """Prix moyens nationaux par type de carburant.

        Échantillonne N stations et calcule les moyennes.
        """
        cache_key = f"carb_prices_{sample_size}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/{self.DATASET_ID}/records', {'limit': sample_size})

            resp = self.session.get(
                f"{self.BASE_URL}/{self.DATASET_ID}/records",
                params={
                    'limit': sample_size,
                    'select': 'gazole_prix,e10_prix,sp98_prix,sp95_prix,e85_prix,gplc_prix',
                },
                timeout=self.TIMEOUT_DEFAULT,
            )

            if resp.status_code != 200:
                return self._handle_error(
                    Exception(f"HTTP {resp.status_code}"),
                    "get_fuel_prices"
                )

            data = resp.json()
            records = data.get('results', [])

            if not records:
                return {'success': False, 'error': 'no_data'}

            # Agréger les prix par type
            fuel_prices = {}
            for fuel_key, fuel_def in FUEL_TYPES.items():
                field = f"{fuel_key}_prix"
                values = []
                for rec in records:
                    v = rec.get(field)
                    if v and isinstance(v, (int, float)) and v > 0:
                        # L'API renvoie les prix en millièmes d'euro
                        price_eur = v / 1000 if v > 100 else v
                        if 0.5 < price_eur < 5.0:
                            values.append(price_eur)

                if values:
                    fuel_prices[fuel_key] = {
                        'label': fuel_def['label'],
                        'avg_price': round(sum(values) / len(values), 3),
                        'min_price': round(min(values), 3),
                        'max_price': round(max(values), 3),
                        'stations': len(values),
                        'weight': fuel_def['weight'],
                    }

            # Prix moyen pondéré national
            weighted_sum = 0.0
            weight_total = 0.0
            for fk, fp in fuel_prices.items():
                w = FUEL_TYPES[fk]['weight']
                weighted_sum += fp['avg_price'] * w
                weight_total += w

            weighted_avg = weighted_sum / weight_total if weight_total > 0 else 0

            result = {
                'success': True,
                'fuels': fuel_prices,
                'weighted_avg_price': round(weighted_avg, 3),
                'stations_sampled': len(records),
                'timestamp': datetime.utcnow().isoformat(),
                'source': 'data.economie.gouv.fr',
            }

            self._set_cache(cache_key, result, ttl=3600 * 6)
            return result

        except Exception as e:
            return self._handle_error(e, "get_fuel_prices")

    def get_fuel_index(self, base_price: float = 1.50) -> Dict[str, Any]:
        """Indice de prix carburant par rapport à un prix de base.

        Args:
            base_price: prix de référence en EUR/L (défaut: 1.50 = ~jan 2020)

        Returns:
            index base 100 + variation %
        """
        prices = self.get_fuel_prices()
        if not prices.get('success'):
            return prices

        current = prices['weighted_avg_price']
        index_value = round(current / base_price * 100, 1)
        variation = round((current - base_price) / base_price * 100, 1)

        return {
            'success': True,
            'index': index_value,
            'current_price': current,
            'base_price': base_price,
            'variation_pct': variation,
            'fuels': prices['fuels'],
            'timestamp': prices['timestamp'],
        }
