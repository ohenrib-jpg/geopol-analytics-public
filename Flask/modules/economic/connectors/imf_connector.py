"""
FMI (IMF) Connector — Indicateurs macro-economiques internationaux
API SDMX 2.1 REST gratuite, sans cle.
Endpoint : https://api.imf.org/external/sdmx/2.1/

Sources :
  - WEO via IMF.RES (previsions PIB, inflation, balance courante)
  - IFS via IMF.STA (CPI, reserves, taux directeur, production industrielle)

Mise a jour 2026-07-27 : refonte IFS — chaque indicateur a son propre
dataflow vintage. L'auto-discovery choisit le vintage le plus recent
contenant des donnees (certains vintages sont publies mais vides).
Codes IFS remappes selon le mapping officiel IMF.
"""

import re
import logging
import requests
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

logger = logging.getLogger(__name__)

# Mapping ISO2 → ISO3 (tous les dataflows IMF utilisent ISO3)
_ISO2_TO_ISO3 = {
    'FR': 'FRA', 'DE': 'DEU', 'US': 'USA', 'CN': 'CHN', 'RU': 'RUS',
    'SA': 'SAU', 'BR': 'BRA', 'AU': 'AUS', 'CD': 'COD', 'TW': 'TWN',
    'JP': 'JPN', 'GB': 'GBR', 'IN': 'IND', 'KR': 'KOR', 'MX': 'MEX',
    'ZA': 'ZAF', 'TR': 'TUR', 'ID': 'IDN', 'EG': 'EGY', 'NG': 'NGA',
    'AR': 'ARG', 'CL': 'CHL', 'CO': 'COL', 'PL': 'POL', 'TH': 'THA',
    'MY': 'MYS', 'PH': 'PHL', 'VN': 'VNM', 'PK': 'PAK', 'BD': 'BGD',
    # Pays de l'Investo-Meter : sans code ISO3, l'API renvoyait une reponse vide
    # (« CH » au lieu de « CHE ») et le pays n'avait aucune donnee FMI
    'CA': 'CAN', 'CH': 'CHE', 'SG': 'SGP', 'HK': 'HKG', 'NL': 'NLD',
    'SE': 'SWE', 'NO': 'NOR', 'DK': 'DNK', 'IE': 'IRL', 'ES': 'ESP',
    'IT': 'ITA', 'IL': 'ISR', 'AE': 'ARE', 'QA': 'QAT', 'IR': 'IRN',
    'GR': 'GRC', 'FI': 'FIN', 'BE': 'BEL', 'AT': 'AUT', 'PT': 'PRT',
    'KW': 'KWT', 'LU': 'LUX', 'NZ': 'NZL', 'KY': 'CYM', 'BM': 'BMU',
    'UA': 'UKR', 'IQ': 'IRQ', 'VE': 'VEN', 'LY': 'LBY', 'DZ': 'DZA',
    'KZ': 'KAZ', 'UZ': 'UZB', 'MM': 'MMR', 'NE': 'NER', 'CI': 'CIV',
    'GH': 'GHA', 'PE': 'PER',
}

# WEO indicators (agence IMF.RES)
WEO_INDICATORS = {
    'gdp_growth': {
        'code': 'NGDP_RPCH',
        'label': 'Croissance PIB reel',
        'unit': '%',
    },
    'inflation': {
        'code': 'PCPIPCH',
        'label': 'Inflation (CPI)',
        'unit': '%',
    },
    'current_account': {
        'code': 'BCA_NGDPD',
        'label': 'Balance courante (% PIB)',
        'unit': '% PIB',
    },
}

# IFS indicators — nouveau mapping officiel IMF (migration 2026)
# Chaque indicateur a son propre dataflow vintage.
# Le vintage le plus recent AVEC donnees est selectionne par auto-discovery.
IFS_INDICATORS = {
    'cpi': {
        'dataflow_prefix': 'CPI',
        'key_template': '{iso3}.CPI._T.IX.M',
        'probe_key': 'USA.CPI._T.IX.M',
        'label': 'Indice CPI',
        'unit': 'idx',
    },
    'reserves': {
        'dataflow_prefix': 'IL',
        'key_template': None,  # Utilise all + filtre country
        'probe_key': 'all',
        'label': 'Reserves de change',
        'unit': 'Md USD',
    },
    'policy_rate': {
        'dataflow_prefix': 'MFS_IR',
        'key_template': None,
        'probe_key': 'all',
        'label': 'Taux directeur',
        'unit': '%',
    },
    'industrial_prod': {
        'dataflow_prefix': 'PI',
        'key_template': '{iso3}.IND.IX.M',
        'probe_key': 'USA.IND.IX.M',
        'label': 'Production industrielle',
        'unit': 'idx',
    },
}

_MONTH_ORDER = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN',
                'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']


class IMFConnector:
    """Connecteur API FMI — SDMX 2.1 REST (api.imf.org).

    WEO (previsions macro annuelles) + IFS (series mensuelles).
    IFS utilise des dataflows vintage — l'auto-discovery selectionne
    le vintage le plus recent contenant des observations.
    """

    BASE_URL = 'https://api.imf.org/external/sdmx/2.1'
    TIMEOUT = 25
    _cache = {}
    _cache_ts = {}
    CACHE_TTL = 3600 * 6  # 6h
    _dataflow_cache = {}  # prefix → (dataflow_id, timestamp)
    _DATAFLOW_CACHE_TTL = 86400  # 24h
    _dataflow_list = None
    _dataflow_list_ts = 0

    def __init__(self, redis_client=None):
        self._redis = redis_client
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'GeopolAnalytics/1.0',
            'Accept': 'application/vnd.sdmx.structurespecificdata+xml;version=2.1, application/xml',
        })

    def _cache_key(self, key):
        return f'imf:{key}'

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

    # ──────────────────────────────────────────────────────────────
    # Auto-discovery dataflow vintage (avec verification donnees)
    # ──────────────────────────────────────────────────────────────
    def _get_dataflow_list(self):
        """Charge la liste des dataflows IMF.STA (cache 24h)."""
        now = datetime.utcnow().timestamp()
        if self._dataflow_list and (now - self._dataflow_list_ts) < self._DATAFLOW_CACHE_TTL:
            return self._dataflow_list

        # Redis cache
        if self._redis:
            try:
                cached = self._redis.get('imf:_dataflow_list')
                if cached:
                    self._dataflow_list = cached if isinstance(cached, str) else cached.decode()
                    self._dataflow_list_ts = now
                    return self._dataflow_list
            except Exception:
                pass

        try:
            url = f"{self.BASE_URL}/dataflow/IMF.STA?detail=allstubs"
            resp = self._session.get(url, timeout=30)
            if resp.status_code == 200:
                self._dataflow_list = resp.text
                self._dataflow_list_ts = now
                if self._redis:
                    try:
                        self._redis.setex('imf:_dataflow_list', self._DATAFLOW_CACHE_TTL, resp.text)
                    except Exception:
                        pass
                return self._dataflow_list
        except Exception as e:
            logger.warning("[IMF] Dataflow list fetch: %s", e)
        return None

    def _resolve_dataflow(self, prefix, probe_key='all'):
        """Trouve le dataflow vintage le plus recent AVEC donnees.

        Essaie du plus recent au plus ancien. Un vintage est "vide" si
        une requete probe ne retourne aucune observation (OBS_VALUE).
        """
        # Redis cache du resultat
        if self._redis:
            try:
                cached = self._redis.get(f'imf:dataflow_resolved:{prefix}')
                if cached:
                    return cached if isinstance(cached, str) else cached.decode()
            except Exception:
                pass

        # Memory cache
        entry = self._dataflow_cache.get(prefix)
        if entry:
            df_id, ts = entry
            if datetime.utcnow().timestamp() - ts < self._DATAFLOW_CACHE_TTL:
                return df_id

        text = self._get_dataflow_list()
        if not text:
            return None

        pattern = re.compile(
            rf'({re.escape(prefix)}_(\d{{4}})_([A-Z]{{3}})_VINTAGE)',
            re.IGNORECASE
        )

        candidates = []
        seen = set()
        for m in pattern.finditer(text):
            df_id = m.group(1)
            if df_id in seen:
                continue
            seen.add(df_id)
            year = int(m.group(2))
            month_str = m.group(3).upper()
            month_idx = _MONTH_ORDER.index(month_str) if month_str in _MONTH_ORDER else 0
            candidates.append((year, month_idx, df_id))

        if not candidates:
            logger.warning("[IMF] No vintage dataflow for prefix '%s'", prefix)
            return None

        # Trier du plus recent au plus ancien
        candidates.sort(reverse=True)

        # Essayer chaque vintage en verifiant qu'il contient des donnees
        for _year, _month, df_id in candidates:
            url = f"{self.BASE_URL}/data/IMF.STA,{df_id}/{probe_key}?lastNObservations=1&detail=dataonly"
            try:
                resp = self._session.get(url, timeout=15)
                if resp.status_code == 200 and 'OBS_VALUE' in resp.text:
                    logger.info("[IMF] Resolved %s → %s (with data)", prefix, df_id)
                    # Cache le resultat
                    self._dataflow_cache[prefix] = (df_id, datetime.utcnow().timestamp())
                    if self._redis:
                        try:
                            self._redis.setex(f'imf:dataflow_resolved:{prefix}',
                                              self._DATAFLOW_CACHE_TTL, df_id)
                        except Exception:
                            pass
                    return df_id
                else:
                    logger.debug("[IMF] %s empty (no OBS_VALUE), trying older vintage", df_id)
            except Exception:
                continue

        logger.warning("[IMF] No vintage with data for prefix '%s'", prefix)
        return None

    # ──────────────────────────────────────────────────────────────
    # SDMX 2.1 XML fetcher + parser
    # ──────────────────────────────────────────────────────────────
    def _fetch_sdmx_observations(self, agency, dataflow, key, start_period=None):
        """Fetch SDMX 2.1 XML data and extract observations."""
        url = f"{self.BASE_URL}/data/{agency},{dataflow}/{key}"
        params = {}
        if start_period:
            params['startPeriod'] = start_period

        try:
            resp = self._session.get(url, params=params, timeout=self.TIMEOUT)
            if resp.status_code == 404:
                logger.debug("[IMF] %s %s/%s: 404", agency, dataflow, key)
                return []
            if resp.status_code != 200:
                logger.warning("[IMF] %s %s/%s: HTTP %d", agency, dataflow, key, resp.status_code)
                return []
            return self._parse_sdmx_xml(resp.text)
        except requests.Timeout:
            logger.warning("[IMF] %s/%s timeout", dataflow, key)
            return []
        except Exception as e:
            logger.warning("[IMF] %s/%s erreur: %s", dataflow, key, e)
            return []

    @staticmethod
    def _parse_sdmx_xml(xml_text):
        """Parse SDMX StructureSpecific XML — extrait TIME_PERIOD + OBS_VALUE."""
        observations = []
        try:
            # Le SDMX du FMI n'a jamais de DTD : un document qui en declare une (entites, billion laughs) est refuse
            if '<!DOCTYPE' in xml_text[:2048] or '<!ENTITY' in xml_text:
                logger.warning('[IMF] Reponse XML avec DTD refusee')
                return observations
            # Bandit B314 : DTD refusee ci-dessus, aucune entite resolue
            root = ET.fromstring(xml_text)  # nosec B314
            for elem in root.iter():
                tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
                if tag == 'Obs':
                    period = elem.attrib.get('TIME_PERIOD', '')
                    value_str = elem.attrib.get('OBS_VALUE', '')
                    if period and value_str:
                        try:
                            observations.append({
                                'date': period,
                                'value': float(value_str),
                            })
                        except (ValueError, TypeError):
                            pass
        except ET.ParseError as e:
            logger.debug("[IMF] XML parse error: %s", e)
        return observations

    # ──────────────────────────────────────────────────────────────
    # WEO — World Economic Outlook (agence IMF.RES)
    # ──────────────────────────────────────────────────────────────
    def get_weo_forecasts(self, country_iso2):
        """Previsions WEO pour un pays (PIB, inflation, balance courante)."""
        cache_k = f'weo:{country_iso2}'
        cached = self._read_cache(cache_k)
        if cached:
            return {} if cached.get('_negative') else cached

        iso3 = _ISO2_TO_ISO3.get(country_iso2, country_iso2)
        current_year = datetime.utcnow().year
        results = {}

        for label, info in WEO_INDICATORS.items():
            key = f"{iso3}.{info['code']}"
            obs = self._fetch_sdmx_observations('IMF.RES', 'WEO', key,
                                                 start_period=str(current_year - 2))
            if not obs:
                continue

            obs.sort(key=lambda o: o['date'])
            history = [o for o in obs if o['date'].isdigit()
                       and int(o['date']) >= current_year - 2]

            if history:
                results[label] = {
                    'current': next((o['value'] for o in history
                                     if o['date'] == str(current_year)), None),
                    'next': next((o['value'] for o in history
                                  if o['date'] == str(current_year + 1)), None),
                    'history': history,
                    'unit': info['unit'],
                    'label': info['label'],
                }

        if results:
            results['source'] = 'IMF WEO'
            results['country'] = country_iso2
            self._write_cache(cache_k, results, ttl=3600 * 24)
        else:
            # Pays hors WEO (Caimans, Bermudes) : sans cache negatif, 3 requetes
            # perdues a chaque calcul horaire du board, deux fois par pays
            self._write_cache(cache_k, {'_negative': True}, ttl=7200)

        return results

    # ──────────────────────────────────────────────────────────────
    # IFS — International Financial Statistics (agence IMF.STA)
    # ──────────────────────────────────────────────────────────────
    def get_ifs_series(self, country_iso2, indicator_key, periods=12):
        """Recupere une serie IFS mensuelle pour un pays.

        Utilise les nouveaux dataflows vintage avec auto-discovery.
        Seuls CPI et production industrielle ont des cles specifiques par pays.
        Reserves et taux directeur necessitent une requete 'all' (structure variable).
        """
        ind = IFS_INDICATORS.get(indicator_key)
        if not ind:
            return None

        # Pas de key_template = pas de requete par pays possible
        if not ind.get('key_template'):
            return None

        cache_k = f'ifs:{country_iso2}:{indicator_key}'
        cached = self._read_cache(cache_k)
        if cached:
            return None if cached.get('_negative') else cached

        dataflow = self._resolve_dataflow(ind['dataflow_prefix'],
                                           probe_key=ind['probe_key'])
        if not dataflow:
            return None

        iso3 = _ISO2_TO_ISO3.get(country_iso2, country_iso2)
        key = ind['key_template'].format(iso3=iso3)
        start_year = (datetime.utcnow() - timedelta(days=365 * 3)).strftime('%Y')

        observations = self._fetch_sdmx_observations('IMF.STA', dataflow, key,
                                                      start_period=start_year)

        if not observations:
            self._write_cache(cache_k, {'_negative': True}, ttl=7200)
            return None

        obs_sorted = sorted(observations, key=lambda o: o['date'])
        obs_recent = obs_sorted[-periods:]

        result = {
            'indicator': indicator_key,
            'label': ind['label'],
            'unit': ind['unit'],
            'country': country_iso2,
            'latest_value': obs_recent[-1]['value'] if obs_recent else None,
            'latest_date': obs_recent[-1]['date'] if obs_recent else None,
            'observations': obs_recent,
            'source': 'IMF IFS',
        }
        self._write_cache(cache_k, result)
        return result

    def get_country_macro(self, country_iso2):
        """Indicateurs IFS disponibles pour un pays (CPI + prod industrielle).

        Reserves et taux directeur ne sont pas disponibles par pays via SDMX
        (necessite requete 'all') — utiliser FRED ou BIS pour ces donnees.
        """
        cache_k = f'country_macro:{country_iso2}'
        cached = self._read_cache(cache_k)
        if cached:
            return cached

        results = {}
        for key in ('cpi', 'industrial_prod'):
            data = self.get_ifs_series(country_iso2, key, periods=12)
            if data and data.get('latest_value') is not None:
                results[key] = data

        if results:
            self._write_cache(cache_k, results, ttl=3600 * 12)
        return results

    # ──────────────────────────────────────────────────────────────
    # Snapshots multi-pays
    # ──────────────────────────────────────────────────────────────
    def get_multi_country_snapshot(self, countries=None):
        """Snapshot WEO rapide pour N pays."""
        if countries is None:
            countries = ['FR', 'DE', 'US', 'CN', 'RU', 'SA', 'BR', 'AU', 'JP', 'GB']

        cache_k = 'multi_snapshot'
        cached = self._read_cache(cache_k)
        if cached:
            return cached

        snapshot = {}
        current_year = str(datetime.utcnow().year)

        for c in countries:
            weo = self.get_weo_forecasts(c)
            if not weo:
                continue
            entry = {}
            for label in ('gdp_growth', 'inflation', 'current_account'):
                data = weo.get(label, {})
                val = data.get('current')
                if val is not None:
                    entry[label] = {'value': val, 'date': current_year}
            if entry:
                snapshot[c] = entry

        if snapshot:
            self._write_cache(cache_k, snapshot, ttl=3600 * 12)
        return snapshot

    def get_multi_country_ifs(self, countries=None):
        """Snapshot IFS (CPI + prod industrielle) multi-pays."""
        if countries is None:
            countries = ['FR', 'DE', 'US', 'CN', 'JP', 'GB', 'BR', 'IN']

        cache_k = 'multi_ifs'
        cached = self._read_cache(cache_k)
        if cached:
            return cached

        snapshot = {}
        for c in countries:
            macro = self.get_country_macro(c)
            if macro:
                snapshot[c] = macro

        if snapshot:
            self._write_cache(cache_k, snapshot, ttl=3600 * 12)
        return snapshot
