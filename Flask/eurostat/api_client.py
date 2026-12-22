import logging
import requests
import os
import json
import re
from datetime import datetime, timedelta # Import datetime and timedelta
from typing import Dict, List, Optional, Any, Tuple

from Flask.cache_manager import CacheManager # Use injected cache manager
from Flask.config import Config # Import the main Config class
from .config import KEY_DATASETS, PERIODS_BY_FREQUENCY

logger = logging.getLogger(__name__)


class EurostatAPIClient:
    """Client principal pour l'API Eurostat JSON-stat 2.0"""

    def __init__(self, cache_manager: CacheManager):
        self.base_url = Config.Eurostat.BASE_URL
        self.metadata_url = Config.Eurostat.METADATA_URL
        self.timeout = Config.Eurostat.TIMEOUT
        
        self.cache_dir = cache_manager.cache_dir # Use the cache manager's directory for consistency
        os.makedirs(self.cache_dir, exist_ok=True) # Ensure it exists

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'EconomicDashboard/2.0 (educational)',
            'Accept': 'application/json',
            'Accept-Language': 'en,fr;q=0.9'
        })

        self.cache = cache_manager # Use the injected cache manager

        logger.info("[OK] Eurostat API Client initialisé")

    def get_dataset_info(self, dataset_code: str) -> Optional[Dict]:
        """Récupère les métadonnées d'un dataset"""
        cache_key = f"eurostat_meta_{dataset_code}"
        ttl_hours = 7 * 24  # 7 jours

        cached_data = self.cache.get('eurostat', cache_key, ignore_expiration=False)
        if cached_data:
            logger.debug(f"[CACHE] Métadonnées Eurostat récupérées du cache: {dataset_code}")
            return cached_data['data']

        try:
            url = f"{self.metadata_url}/metadata/{dataset_code}"
            response = self.session.get(url, timeout=25)

            if response.status_code == 200:
                data = response.json()
                self.cache.set('eurostat', cache_key, data, ttl_hours=ttl_hours, compress=True)
                return data
        except Exception as e:
            logger.error(f"Erreur métadonnées {dataset_code}: {e}")

        return None

    def get_data(self, dataset_code: str, params: Dict = None,
                 frequency: str = None) -> Optional[Dict]:
        """
        Récupère les données d'un dataset avec paramètres

        Args:
            dataset_code: Code du dataset Eurostat
            params: Paramètres de filtre (geo, time, unit, etc.)
            frequency: 'monthly', 'quarterly', 'annual' — contrôle lastTimePeriod
        """
        cache_key = self._generate_cache_key(dataset_code, params)
        ttl_hours = 24 # 24 heures pour les données

        cached_data = self.cache.get('eurostat', cache_key, ignore_expiration=False)
        if cached_data:
            logger.debug(f"[CACHE] Données Eurostat récupérées du cache: {dataset_code}")
            return cached_data['data']

        try:
            url = f"{self.base_url}/{dataset_code}"
            last_n = PERIODS_BY_FREQUENCY.get(frequency, 12) if frequency else 12
            default_params = {
                'format': 'JSON',
                'lang': 'EN',
                'lastTimePeriod': last_n
            }

            if params:
                default_params.update(params)

            logger.debug(f"[API] Requête Eurostat: {dataset_code} avec {default_params}")

            response = self.session.get(url, params=default_params, timeout=self.timeout)

            if response.status_code == 200:
                data = response.json()
                if self._validate_eurostat_data(data):
                    self.cache.set('eurostat', cache_key, data, ttl_hours=ttl_hours, compress=True)
                    return data
                else:
                    logger.warning(f"Données invalides pour {dataset_code}")
            else:
                logger.warning(f"Statut {response.status_code} pour {dataset_code}")

        except Exception as e:
            logger.error(f"Erreur récupération {dataset_code}: {e}")

        return None

    def _generate_cache_key(self, dataset_code: str, params: Dict) -> str:
        """Génère une clé de cache unique"""
        if not params:
            return dataset_code

        # Trier les paramètres pour une clé cohérente
        sorted_params = sorted(params.items())
        param_str = '_'.join(f"{k}_{v}" for k, v in sorted_params)

        # Limiter la longueur et remplacer les caractères spéciaux
        param_str = re.sub(r'[^\w]', '_', param_str)[:100]

        return f"{dataset_code}_{param_str}"

    def _validate_eurostat_data(self, data: Dict) -> bool:
        """Valide les données Eurostat"""
        try:
            # Vérifier la structure de base
            if not isinstance(data, dict):
                return False

            # Vérifier la présence de valeurs
            if 'value' not in data:
                return False

            # Vérifier qu'il y a au moins une valeur
            values = data.get('value', {})
            if not values:
                return False

            # Vérifier les dimensions
            dimensions = data.get('dimension', {})
            if not dimensions:
                return False

            # Vérifier la dimension temps
            time_dim = dimensions.get('time', {})
            if not time_dim:
                return False

            return True

        except Exception:
            return False

    def parse_time_series(self, data: Dict, value_key: str = 'value') -> List[Dict]:
        """Parse les données Eurostat en séries temporelles"""
        try:
            values = data.get(value_key, {})
            dimensions = data.get('dimension', {})

            # Obtenir la dimension temps
            time_dim = dimensions.get('time', {})
            time_categories = time_dim.get('category', {}).get('index', {})
            time_labels = time_dim.get('category', {}).get('label', {})

            if not values or not time_categories:
                return []

            # Créer un mapping index -> label via category.label (plus robuste)
            time_mapping = {}
            for period, idx in time_categories.items():
                label = time_labels.get(period, period)
                time_mapping[str(idx)] = label

            # Collecter les valeurs
            series = []
            for idx_str, value in values.items():
                period = time_mapping.get(idx_str)
                if period and value is not None:
                    try:
                        series.append({
                            'period': period,
                            'value': float(value),
                            'index': idx_str
                        })
                    except (ValueError, TypeError):
                        continue

            # Trier par période
            series.sort(key=lambda x: self._parse_period(x['period']))

            return series

        except Exception as e:
            logger.error(f"Erreur parsing time series: {e}")
            return []

    def _parse_period(self, period_str: str) -> datetime:
        """Convertit une période Eurostat en datetime"""
        try:
            # Formats: 2024, 2024-Q1, 2024M01, 2024W01
            if 'Q' in period_str:
                year, quarter = period_str.split('-')
                month = (int(quarter[1]) - 1) * 3 + 1
                return datetime(int(year), month, 1)
            elif 'M' in period_str:
                year, month = period_str.split('M')
                return datetime(int(year), int(month), 1)
            elif 'W' in period_str:
                year, week = period_str.split('W')
                # Approximation: première journée de la semaine
                return datetime(int(year), 1, 1) + timedelta(weeks=int(week)-1)
            else:
                # Année seule
                return datetime(int(period_str), 1, 1)
        except:
            return datetime.min

    def get_latest_value(self, dataset_code: str, params: Dict = None,
                        frequency: str = None) -> Optional[Dict]:
        """Récupère la dernière valeur d'un dataset"""
        data = self.get_data(dataset_code, params, frequency=frequency)

        if not data:
            return None

        series = self.parse_time_series(data)
        if not series:
            return None

        # Dernière valeur (la plus récente)
        latest = series[-1]

        # Valeur précédente si disponible
        previous = series[-2] if len(series) > 1 else latest

        return {
            'value': latest['value'],
            'period': latest['period'],
            'previous_value': previous['value'],
            'previous_period': previous['period'],
            'change': latest['value'] - previous['value'],
            'change_percent': ((latest['value'] - previous['value']) / previous['value'] * 100
                              if previous['value'] != 0 else 0),
            'series_length': len(series)
        }