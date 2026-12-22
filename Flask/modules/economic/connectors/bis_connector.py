"""
BRI (BIS) Connector — Banque des Reglements Internationaux
API SDMX gratuite, sans cle.
Base URL : https://stats.bis.org/api/v1/ (data.bis.org/api/v2 mort depuis ~2026-09)

Sources cles :
  - Credit gap (ecart credit/PIB) — meilleur indicateur macro-prudentiel Bale III
  - REER (taux de change effectif reel) — superieur au DXY, pondere commerce
  - Prix immobiliers residentiels — indicateur avance de bulles
  - Credit total non-financier — dette privee / soutenabilite
"""

import logging
import requests
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# Mapping ISO2 → codes BIS
_BIS_COUNTRY = {
    'FR': 'FR', 'DE': 'DE', 'US': 'US', 'CN': 'CN', 'RU': 'RU',
    'SA': 'SA', 'BR': 'BR', 'AU': 'AU', 'JP': 'JP', 'GB': 'GB',
    'IN': 'IN', 'KR': 'KR', 'MX': 'MX', 'TW': 'TW',
}

# Datasets BIS pertinents
BIS_DATASETS = {
    'credit_gap': {
        'dataset': 'WS_CREDIT_GAP',
        'key_pattern': 'Q.{country}.P.A.C',  # Credit-to-GDP gap (FREQ.BORROWERS_CTY.TC_BORROWERS=Private.TC_LENDERS=All.CG_DTYPE=Gap)
        'label': 'Credit gap (credit/PIB)',
        'unit': 'pp',
        'description': 'Ecart credit/PIB vs tendance HP — signal macro-prudentiel Bale III',
    },
    'reer': {
        'dataset': 'WS_EER',
        'key_pattern': 'M.R.B.{country}',  # REER broad (FREQ.EER_TYPE=Real.EER_BASKET=Broad.REF_AREA)
        'label': 'Taux de change effectif reel',
        'unit': 'idx (100=2020)',
        'description': 'Pondere par le commerce, multi-devises — plus precis que le DXY',
    },
    'property_prices': {
        'dataset': 'WS_SPP',
        'key_pattern': 'Q.{country}.N.628',  # Residential property prices, nominal
        'label': 'Prix immobilier residentiel',
        'unit': 'idx',
        'description': 'Indicateur avance de bulles immobilieres',
    },
    'credit_total': {
        'dataset': 'WS_TC',
        'key_pattern': 'Q.{country}.P.A.M.770.A',  # Total credit to non-financial, % GDP
        'label': 'Credit total non-financier',
        'unit': '% PIB',
        'description': 'Dette privee / soutenabilite',
    },
}


class BISConnector:
    """Connecteur API BRI (BIS) pour indicateurs macro-prudentiels."""

    BASE_URL = 'https://stats.bis.org/api/v1'
    TIMEOUT = 20
    _cache = {}
    _cache_ts = {}
    CACHE_TTL = 3600 * 12  # 12h (donnees trimestrielles/mensuelles)

    def __init__(self, redis_client=None):
        self._redis = redis_client
        self._session = requests.Session()
        self._session.headers.update({
            'Accept': 'application/vnd.sdmx.data+json;version=1.0.0, application/xml;q=0.9',
            'User-Agent': 'GeopolAnalytics/1.0',
        })

    def _cache_key(self, key):
        return f'bis:{key}'

    def _read_cache(self, key):
        if self._redis:
            try:
                import json
                raw = self._redis.get(self._cache_key(key))
                if raw:
                    return json.loads(raw)
            except Exception:
                pass
        ts = self._cache_ts.get(key, 0)
        if datetime.utcnow().timestamp() - ts < self.CACHE_TTL:
            return self._cache.get(key)
        return None

    def _write_cache(self, key, data, ttl=None):
        ttl = ttl or self.CACHE_TTL
        if self._redis:
            try:
                import json
                self._redis.setex(self._cache_key(key), ttl, json.dumps(data))
            except Exception:
                pass
        self._cache[key] = data
        self._cache_ts[key] = datetime.utcnow().timestamp()

    def get_series(self, country_iso2, indicator_key, periods=20):
        """Recupere une serie BIS pour un pays.

        Args:
            country_iso2: Code ISO2 (FR, US, CN...)
            indicator_key: Cle dans BIS_DATASETS (credit_gap, reer, property_prices, credit_total)
            periods: Nombre de periodes a retourner

        Returns:
            dict avec latest_value, latest_date, observations, label, unit, description
        """
        cfg = BIS_DATASETS.get(indicator_key)
        if not cfg:
            return None

        country = _BIS_COUNTRY.get(country_iso2, country_iso2)
        cache_k = f'{indicator_key}:{country}'
        cached = self._read_cache(cache_k)
        if cached:
            return None if cached.get('_negative') else cached

        dataset = cfg['dataset']
        key = cfg['key_pattern'].format(country=country)

        # SDMX REST v1 : /data/{dataflow}/{key}
        url = f"{self.BASE_URL}/data/{dataset}/{key}"

        try:
            params = {
                'startPeriod': (datetime.utcnow() - timedelta(days=365 * 5)).strftime('%Y'),
                'detail': 'dataonly',
            }
            resp = self._session.get(url, params=params, timeout=self.TIMEOUT)

            if resp.status_code == 404:
                logger.info("[BIS] %s/%s: serie non disponible (404) — cache négatif 1h", country, indicator_key)
                self._write_cache(cache_k, {'_negative': True}, ttl=3600)
                return None
            if resp.status_code != 200:
                logger.warning("[BIS] %s/%s HTTP %d", country, indicator_key, resp.status_code)
                return None

            # stats.bis.org retourne toujours du XML SDMX 2.1
            text = resp.text.strip()
            if text.startswith('<?xml') or text.startswith('<'):
                observations = self._parse_sdmx_xml(text)
            else:
                try:
                    data = resp.json()
                    observations = self._parse_sdmx_v2(data)
                except Exception:
                    observations = self._parse_sdmx_xml(text)

            if not observations:
                logger.info("[BIS] %s/%s: aucune observation", country, indicator_key)
                return None

            obs_sorted = sorted(observations, key=lambda o: o['date'])
            obs_recent = obs_sorted[-periods:]

            result = {
                'indicator': indicator_key,
                'label': cfg['label'],
                'unit': cfg['unit'],
                'description': cfg['description'],
                'country': country_iso2,
                'latest_value': obs_recent[-1]['value'] if obs_recent else None,
                'latest_date': obs_recent[-1]['date'] if obs_recent else None,
                'observations': obs_recent,
                'source': 'BIS',
            }

            self._write_cache(cache_k, result)
            return result

        except requests.Timeout:
            logger.warning("[BIS] %s/%s timeout", country, indicator_key)
            return None
        except Exception as e:
            logger.warning("[BIS] %s/%s erreur: %s", country, indicator_key, e)
            return None

    def get_credit_gap(self, country_iso2):
        """Raccourci pour le credit gap (indicateur phare BIS)."""
        return self.get_series(country_iso2, 'credit_gap', periods=20)

    def get_reer(self, country_iso2):
        """Raccourci pour le REER (taux de change effectif reel)."""
        return self.get_series(country_iso2, 'reer', periods=24)

    def get_country_macro_bis(self, country_iso2):
        """Tous les indicateurs BIS pour un pays.
        Retourne {indicator_key: result}."""
        cache_k = f'country_all:{country_iso2}'
        cached = self._read_cache(cache_k)
        if cached:
            return cached

        results = {}
        for key in BIS_DATASETS:
            data = self.get_series(country_iso2, key, periods=12)
            if data and data.get('latest_value') is not None:
                results[key] = data

        if results:
            self._write_cache(cache_k, results, ttl=3600 * 24)
        return results

    def get_multi_country_credit_gap(self, countries=None):
        """Credit gap pour N pays — usage heatmap Investo-Meter."""
        if countries is None:
            countries = ['FR', 'DE', 'US', 'CN', 'BR', 'AU', 'JP', 'GB']

        cache_k = 'multi_credit_gap'
        cached = self._read_cache(cache_k)
        if cached:
            return cached

        snapshot = {}
        for c in countries:
            data = self.get_credit_gap(c)
            if data and data.get('latest_value') is not None:
                snapshot[c] = {
                    'value': data['latest_value'],
                    'date': data.get('latest_date'),
                    'unit': 'pp',
                }

        if snapshot:
            self._write_cache(cache_k, snapshot, ttl=3600 * 12)
        return snapshot

    @staticmethod
    def _parse_sdmx_xml(xml_text):
        """Parse SDMX 2.1 XML (format par défaut du BIS).
        Structure: <Obs><ObsDimension value="2025-01"/><ObsValue value="114.5"/></Obs>"""
        import re
        observations = []
        try:
            # Pattern robuste : couvre SDMX 2.1 structure-specific et generic
            for m in re.finditer(
                r'<(?:\w+:)?Obs[^>]*>.*?</(?:\w+:)?Obs>',
                xml_text, re.DOTALL
            ):
                obs_xml = m.group(0)
                # Extraire la période (ObsDimension ou TIME_PERIOD)
                period_m = re.search(
                    r'(?:ObsDimension|TIME_PERIOD)[^>]*value="([^"]+)"', obs_xml
                )
                # Extraire la valeur (ObsValue ou OBS_VALUE)
                value_m = re.search(
                    r'(?:ObsValue|OBS_VALUE)[^>]*value="([^"]+)"', obs_xml
                )
                if period_m and value_m:
                    try:
                        observations.append({
                            'date': period_m.group(1),
                            'value': float(value_m.group(1)),
                        })
                    except ValueError:
                        pass
        except Exception as e:
            logger.debug("[BIS] Parse SDMX XML: %s", e)
        return observations

    @staticmethod
    def _parse_sdmx_v2(data):
        """Parse SDMX JSON v2 (format BIS).
        Structure: data.dataSets[0].series.{key}.observations.{idx}: [value]
        avec dimensions dans data.structure.dimensions.observation[0].values."""
        observations = []
        try:
            datasets = data.get('data', {}).get('dataSets', [])
            if not datasets:
                # Essayer format alternatif
                datasets = data.get('dataSets', [])
            if not datasets:
                return []

            ds = datasets[0]
            series_dict = ds.get('series', {})

            # Recuperer les labels de periodes
            structure = data.get('data', {}).get('structure', data.get('structure', {}))
            obs_dims = structure.get('dimensions', {}).get('observation', [])
            time_values = []
            if obs_dims:
                time_values = [v.get('id', v.get('name', '')) for v in obs_dims[0].get('values', [])]

            for _series_key, series_data in series_dict.items():
                obs_dict = series_data.get('observations', {})
                for idx_str, values in obs_dict.items():
                    idx = int(idx_str)
                    if values and len(values) > 0 and values[0] is not None:
                        period = time_values[idx] if idx < len(time_values) else str(idx)
                        observations.append({
                            'date': period,
                            'value': float(values[0]),
                        })
        except Exception as e:
            logger.debug("[BIS] Parse SDMX v2: %s", e)

        return observations
