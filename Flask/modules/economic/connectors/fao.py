"""
FAO Food Price Index Connector
Indices mensuels prix alimentaires mondiaux (5 sous-indices + composite).
Source : CSV FAO téléchargé directement — pas d'API REST officielle.
https://www.fao.org/worldfoodsituation/foodpricesindex/
"""

import csv
import io
import logging
import requests
from datetime import datetime
from typing import Dict, List, Optional, Any

from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)

# CSV nominal mensuel de l'indice FAO, lien de la page https://www.fao.org/worldfoodsituation/foodpricesindex/
# (relevé le 07/11/2026 : 442 mois, de 1990-01 à 2026-10). L'ancienne adresse
# (fileadmin/…/Food_price_indices_data_jul14.csv) répond 404.
FAO_CSV_URL = "https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/food_price_indices_data.csv"


class FAOFoodIndexConnector(ConnectorBase):
    """Connecteur FAO Food Price Index — CSV mensuel"""

    CONNECTOR_NAME = 'fao'
    BASE_URL = "https://www.fao.org"
    REQUIRED_CONFIG = []
    TIMEOUT_DEFAULT = 30

    # Colonnes attendues dans le CSV FAO
    INDEX_COLUMNS = {
        'Food Price Index': 'composite',
        'Meat': 'meat',
        'Dairy': 'dairy',
        'Cereals': 'cereals',
        'Oils': 'oils',
        'Sugar': 'sugar',
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        config = config or {}
        super().__init__(config, **kwargs)
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GeopolAnalytics/2.0 (ICR module)',
        })
        self._csv_cache = None
        self._csv_cached_at = None
        self.logger.info("[FAO] Connecteur initialisé")

    def test_connection(self) -> bool:
        try:
            self._apply_rate_limit()
            resp = self.session.head(FAO_CSV_URL, timeout=self.TIMEOUT_DEFAULT)
            return resp.status_code in (200, 302)
        except Exception as e:
            self.logger.error("[FAO] Test connexion: %s", e)
            return False

    def health_check(self) -> Dict[str, Any]:
        ok = self.test_connection()
        return {
            'status': 'healthy' if ok else 'unhealthy',
            'service': 'FAO Food Price Index',
        }

    # ── Parsing CSV ──────────────────────────────────────────────────

    def _fetch_csv(self) -> Optional[List[Dict]]:
        """Télécharge et parse le CSV FAO. Cache en mémoire 24h."""
        # Cache mémoire simple
        if (self._csv_cache and self._csv_cached_at and
                (datetime.utcnow() - self._csv_cached_at).total_seconds() < 86400):
            return self._csv_cache

        # Cache connecteur (Redis via ConnectorBase)
        cache_key = "fao_csv_parsed"
        cached = self._get_cached(cache_key)
        if cached:
            self._csv_cache = cached
            self._csv_cached_at = datetime.utcnow()
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', FAO_CSV_URL)

            resp = self.session.get(FAO_CSV_URL, timeout=self.TIMEOUT_DEFAULT)
            if resp.status_code != 200:
                self.logger.warning("[FAO] CSV HTTP %s", resp.status_code)
                return None

            text = resp.text
            rows = []

            # Le CSV FAO a un format particulier :
            # Date, Food Price Index, Meat, Dairy, Cereals, Oils, Sugar
            reader = csv.reader(io.StringIO(text))
            header = None

            for row in reader:
                if not row or len(row) < 3:
                    continue

                # Chercher la ligne d'en-tête
                if any('food price' in cell.lower() for cell in row):
                    header = row
                    continue

                if header is None:
                    # Essayer de détecter si c'est une ligne de données (commence par date)
                    if row[0].strip() and '/' in row[0] or '-' in row[0]:
                        # Format date détecté sans header explicite
                        header = ['Date', 'Food Price Index', 'Meat', 'Dairy',
                                  'Cereals', 'Oils', 'Sugar']

                if header is None:
                    continue

                try:
                    date_str = row[0].strip()
                    if not date_str:
                        continue

                    entry = {'date_raw': date_str}

                    for i, col_name in enumerate(header[1:], 1):
                        col_name_clean = col_name.strip()
                        mapped = None
                        for fao_name, our_name in self.INDEX_COLUMNS.items():
                            if fao_name.lower() in col_name_clean.lower():
                                mapped = our_name
                                break

                        if mapped and i < len(row):
                            try:
                                val = float(row[i].strip())
                                entry[mapped] = round(val, 1)
                            except (ValueError, IndexError):
                                pass

                    if 'composite' in entry:
                        rows.append(entry)

                except (IndexError, ValueError):
                    continue

            if rows:
                self._csv_cache = rows
                self._csv_cached_at = datetime.utcnow()
                self._set_cache(cache_key, rows, ttl=86400)
                self.logger.info("[FAO] CSV parsé: %d entrées", len(rows))

            return rows if rows else None

        except Exception as e:
            self.logger.error("[FAO] Erreur CSV: %s", e)
            return None

    # ── Méthodes métier ──────────────────────────────────────────────

    def get_food_price_index(self) -> Optional[Dict]:
        """Dernier indice FAO disponible (5 sous-indices + composite)."""
        cache_key = "fao_latest"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        rows = self._fetch_csv()
        if not rows:
            return None

        latest = rows[-1]

        # Calculer variation vs mois précédent
        prev = rows[-2] if len(rows) > 1 else None
        changes = {}
        if prev:
            for key in ('composite', 'meat', 'dairy', 'cereals', 'oils', 'sugar'):
                cur = latest.get(key)
                pre = prev.get(key)
                if cur and pre and pre > 0:
                    changes[key] = round((cur - pre) / pre * 100, 1)

        # Variation vs même mois année précédente
        yoy_changes = {}
        if len(rows) > 12:
            yoy = rows[-13]
            for key in ('composite', 'meat', 'dairy', 'cereals', 'oils', 'sugar'):
                cur = latest.get(key)
                pre = yoy.get(key)
                if cur and pre and pre > 0:
                    yoy_changes[key] = round((cur - pre) / pre * 100, 1)

        result = {
            'success': True,
            'indices': {
                'composite': latest.get('composite'),
                'meat': latest.get('meat'),
                'dairy': latest.get('dairy'),
                'cereals': latest.get('cereals'),
                'oils': latest.get('oils'),
                'sugar': latest.get('sugar'),
            },
            'mom_changes': changes,
            'yoy_changes': yoy_changes,
            'date': latest.get('date_raw', ''),
            'data_points': len(rows),
            'timestamp': datetime.utcnow().isoformat(),
            'source': 'FAO',
        }

        self._set_cache(cache_key, result, ttl=86400)
        return result

    def get_index_history(self, months: int = 24) -> Optional[Dict]:
        """Historique N derniers mois des indices FAO."""
        cache_key = f"fao_history_{months}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        rows = self._fetch_csv()
        if not rows:
            return None

        recent = rows[-months:] if len(rows) >= months else rows

        result = {
            'success': True,
            'history': recent,
            'months': len(recent),
            'timestamp': datetime.utcnow().isoformat(),
            'source': 'FAO',
        }

        self._set_cache(cache_key, result, ttl=86400)
        return result
