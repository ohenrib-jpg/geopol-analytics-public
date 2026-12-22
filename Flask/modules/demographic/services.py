# Flask/demographic_module.py
"""
Module de collecte et gestion des données démographiques et socio-économiques
Sources: Eurostat, BCE, Banque Mondiale, OECD
"""

import requests
import logging
from datetime import datetime
from typing import Dict, List, Optional, Any
import json
from dataclasses import dataclass, asdict
import time

logger = logging.getLogger(__name__)

# Import du connecteur OECD
try:
    from .oecd_connector import OECDConnector
    OECD_AVAILABLE = True
except ImportError:
    try:
        from oecd_connector import OECDConnector
        OECD_AVAILABLE = True
    except ImportError:
        logger.warning("[WARN]  OECD Connector non disponible")
        OECD_AVAILABLE = False


@dataclass
class DemographicIndicator:
    """Structure pour un indicateur démographique"""
    indicator_id: str
    country_code: str
    country_name: str
    value: float
    year: int
    source: str  # 'eurostat', 'ecb', 'worldbank'
    category: str  # 'population', 'economy', 'social', 'health', 'education'
    unit: str
    last_update: str


class DemographicDataService:
    """Service de collecte de données démographiques multi-sources"""

    # Mapping des indicateurs vers leurs catégories
    INDICATOR_CATEGORIES = {
        # Population
        'demo_pjan': 'population',
        'demo_gind': 'population',
        'SP.POP.TOTL': 'population',
        'SP.POP.GROW': 'population',
        'SP.URB.TOTL': 'population',

        # Économie
        'nama_10_gdp': 'economy',
        'NY.GDP.MKTP.CD': 'economy',
        'NY.GDP.PCAP.CD': 'economy',
        'NY.GDP.MKTP.KD.ZG': 'economy',
        'GC.DOD.TOTL.GD.ZS': 'economy',
        'ICP': 'economy',
        'EXR': 'economy',

        # Social
        'une_rt_a': 'social',
        'SL.UEM.TOTL.ZS': 'social',
        'SI.POV.GINI': 'social',

        # Santé
        'hlth_rs_prshp': 'health',
        'SH.MED.PHYS.ZS': 'health',
        'SP.DYN.LE00.IN': 'health',

        # Éducation
        'educ_uoe_enra': 'education',
        'SE.XPD.TOTL.GD.ZS': 'education',
        'SE.PRM.NENR': 'education',
    }

    # Mapping des indicateurs vers des noms lisibles (pour frontend et RAG)
    INDICATOR_NAMES = {
        # OECD
        'oecd_population': 'Population totale',
        'oecd_health': 'Indicateurs de santé',
        'oecd_education': 'Niveau d\'éducation',
        'oecd_labour': 'Marché du travail',
        'oecd_inequality': 'Inégalités sociales',
        'oecd_wellbeing': 'Bien-être social',
        'oecd_migration': 'Flux migratoires',
        'oecd_family': 'Structures familiales',

        # Eurostat
        'demo_pjan': 'Population par âge et sexe',
        'demo_gind': 'Indicateurs démographiques',
        'demo_r_d2jan': 'Densité de population',
        'demo_find': 'Taux de fécondité',
        'demo_magec': 'Âge moyen de la maternité',

        # World Bank
        'SP.POP.TOTL': 'Population totale',
        'SP.POP.GROW': 'Croissance démographique',
        'SP.DYN.LE00.IN': 'Espérance de vie à la naissance',
        'SP.DYN.TFRT.IN': 'Taux de fécondité',
        'SP.URB.TOTL.IN.ZS': 'Population urbaine (%)',
        'NY.GDP.PCAP.CD': 'PIB par habitant',

        # INSEE
        'insee_population': 'Population INSEE',
        'insee_natalite': 'Taux de natalité',
        'insee_mortalite': 'Taux de mortalité',

        # Autres indicateurs existants
        'nama_10_gdp': 'PIB (Eurostat)',
        'une_rt_a': 'Taux de chômage',
        'hlth_rs_prshp': 'Personnel de santé',
        'educ_uoe_enra': 'Inscriptions éducation',
        'SL.UEM.TOTL.ZS': 'Taux de chômage (%)',
        'SI.POV.GINI': 'Indice de Gini',
        'SH.MED.PHYS.ZS': 'Médecins pour 1000 habitants',
        'SE.XPD.TOTL.GD.ZS': 'Dépenses éducation (% PIB)',
        'SE.PRM.NENR': 'Taux de scolarisation primaire',
        'ICP': 'Parité de pouvoir d\'achat',
        'EXR': 'Taux de change',

        # World Bank supplémentaires
        'NY.GDP.MKTP.CD': 'PIB (valeur nominale, USD)',
        'NY.GDP.MKTP.KD.ZG': 'Croissance du PIB (%)',
        'GC.DOD.TOTL.GD.ZS': 'Dette publique (% PIB)',
        'SL.UEM.TOTL.ZS': 'Taux de chômage (% de la main-d\'œuvre)',
        'SI.POV.GINI': 'Coefficient de Gini (inégalité)',
        'SP.DYN.LE00.IN': 'Espérance de vie à la naissance (années)',
        'SP.DYN.TFRT.IN': 'Taux de fécondité (naissances par femme)',
        'SP.URB.TOTL.IN.ZS': 'Population urbaine (% du total)',

        # Eurostat supplémentaires
        'nama_10_gdp': 'PIB et composantes (Eurostat)',
        'une_rt_a': 'Taux de chômage (Eurostat)',
        'hlth_rs_prshp': 'Personnel de santé (Eurostat)',
        'educ_uoe_enra': 'Inscriptions dans l\'éducation (Eurostat)',
    }

    def __init__(self, db_manager):
        self.db = db_manager
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

        # Cache en mémoire (5 minutes)
        self._cache = {}
        self._cache_duration = 300
        self._cache_timestamps = {}

        # Initialiser le connecteur OECD si disponible
        if OECD_AVAILABLE:
            try:
                self.oecd_connector = OECDConnector()
                logger.info("[OK] OECD Connector initialisé dans DemographicDataService")
            except Exception as e:
                logger.warning(f"[WARN]  Erreur init OECD Connector: {e}")
                self.oecd_connector = None
        else:
            self.oecd_connector = None

        self._init_database()

    def _get_category(self, indicator_id: str) -> str:
        """Détermine la catégorie d'un indicateur"""
        return self.INDICATOR_CATEGORIES.get(indicator_id, 'unknown')

    def _get_indicator_name(self, indicator_id: str) -> str:
        """Retourne un nom lisible pour un indicateur, avec fallback intelligent"""
        # D'abord chercher dans le mapping explicite
        if indicator_id in self.INDICATOR_NAMES:
            return self.INDICATOR_NAMES[indicator_id]

        # Règles de fallback pour les indicateurs non mappés
        # OECD: oecd_xxx -> "Indicateur OECD XXX"
        if indicator_id.startswith('oecd_'):
            return f"Indicateur OECD {indicator_id[5:].replace('_', ' ').title()}"

        # World Bank: codes avec points -> remplacer les points par des espaces
        if '.' in indicator_id:
            # Mapping partiel pour certains codes connus
            if indicator_id.startswith('SP.'):
                return f"Indicateur Banque Mondiale {indicator_id[3:].replace('.', ' ').replace('_', ' ').title()}"
            elif indicator_id.startswith('NY.'):
                return f"Indicateur économique {indicator_id[3:].replace('.', ' ').replace('_', ' ').title()}"
            else:
                return f"Indicateur {indicator_id.replace('.', ' ').replace('_', ' ').title()}"

        # Eurostat: remplacer les underscores
        if '_' in indicator_id:
            return f"Indicateur Eurostat {indicator_id.replace('_', ' ').title()}"

        # Fallback général
        return indicator_id.replace('_', ' ').replace('.', ' ').title()

    def _fetch_with_retry(self, url: str, params: Dict = None, max_retries: int = 3) -> Optional[requests.Response]:
        """Effectue une requête HTTP avec retry en cas d'erreur"""
        for attempt in range(max_retries):
            try:
                response = self.session.get(url, params=params, timeout=15)
                response.raise_for_status()
                return response
            except requests.exceptions.Timeout:
                logger.warning(f"Timeout (tentative {attempt + 1}/{max_retries}): {url}")
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 429:
                    logger.warning(f"Rate limit atteint (tentative {attempt + 1}/{max_retries})")
                    if attempt < max_retries - 1:
                        time.sleep(5 * (attempt + 1))
                elif e.response.status_code >= 500:
                    logger.warning(f"Erreur serveur {e.response.status_code} (tentative {attempt + 1}/{max_retries})")
                    if attempt < max_retries - 1:
                        time.sleep(3 ** attempt)
                else:
                    raise
            except requests.exceptions.RequestException as e:
                logger.warning(f"Erreur requête (tentative {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
        return None

    def _init_database(self):
        """Initialise les tables pour stocker les données démographiques"""
        try:
            # Utiliser execute_update pour DDL (pas de résultat à fetch)
            self.db.execute_update("""
                CREATE TABLE IF NOT EXISTS demographic_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    indicator_id TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    country_name TEXT,
                    value REAL,
                    year INTEGER,
                    source TEXT,
                    category TEXT,
                    unit TEXT,
                    metadata TEXT,
                    last_update TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(indicator_id, country_code, year, source)
                )
            """)

            self.db.execute_update("""
                CREATE INDEX IF NOT EXISTS idx_demographic_country
                ON demographic_data(country_code, year)
            """)

            self.db.execute_update("""
                CREATE INDEX IF NOT EXISTS idx_demographic_indicator
                ON demographic_data(indicator_id, year)
            """)

            logger.info("[OK] Tables démographiques initialisées")
        except Exception as e:
            logger.error(f"Erreur init DB démographique: {e}")

    def _get_from_cache(self, cache_key: str) -> Optional[Any]:
        """Récupère une valeur du cache si elle est encore valide"""
        if cache_key in self._cache:
            timestamp = self._cache_timestamps.get(cache_key, 0)
            if time.time() - timestamp < self._cache_duration:
                logger.debug(f"Cache hit: {cache_key}")
                return self._cache[cache_key]
            else:
                # Cache expiré
                del self._cache[cache_key]
                del self._cache_timestamps[cache_key]
        return None

    def _set_cache(self, cache_key: str, value: Any):
        """Stocke une valeur dans le cache"""
        self._cache[cache_key] = value
        self._cache_timestamps[cache_key] = time.time()
        logger.debug(f"Cache set: {cache_key}")

    # ============================================================
    # EUROSTAT API
    # ============================================================
    
    def fetch_eurostat_data(self, dataset_code: str, filters: Dict = None) -> List[Dict]:
        """
        Récupère des données Eurostat
        Ex: demo_pjan (population), nama_10_gdp (PIB)
        """
        # Vérifier le cache
        cache_key = f"eurostat_{dataset_code}_{json.dumps(filters, sort_keys=True) if filters else ''}"
        cached = self._get_from_cache(cache_key)
        if cached is not None:
            return cached

        try:
            base_url = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
            url = f"{base_url}/{dataset_code}"

            params = {
                'format': 'JSON',
                'lang': 'EN'
            }

            if filters:
                params.update(filters)

            logger.info(f"[DATA] Eurostat: {dataset_code}")
            response = self._fetch_with_retry(url, params=params)

            if response is None:
                logger.error(f"Échec après retries: Eurostat {dataset_code}")
                return []

            data = response.json()
            results = self._parse_eurostat_response(data, dataset_code)

            # Mettre en cache
            self._set_cache(cache_key, results)
            return results

        except Exception as e:
            logger.error(f"Erreur parsing Eurostat: {e}")
            return []

    def _parse_eurostat_response(self, data: Dict, dataset_code: str) -> List[Dict]:
        """Parse la réponse complexe d'Eurostat"""
        results = []

        try:
            # Structure Eurostat: data.value contient les valeurs
            if 'value' not in data or 'dimension' not in data:
                return results

            values = data['value']
            dimensions = data['dimension']

            # Récupérer les dimensions (pays, temps)
            geo_dim = dimensions.get('geo', {}).get('category', {}).get('index', [])
            time_dim = dimensions.get('time', {}).get('category', {}).get('index', [])
            geo_labels = dimensions.get('geo', {}).get('category', {}).get('label', {})
            time_labels = dimensions.get('time', {}).get('category', {}).get('label', {})

            # Récupérer les tailles des dimensions
            dim_sizes = data.get('size', [])
            if not dim_sizes:
                return results

            # Parcourir les valeurs
            for idx_str, value in values.items():
                if value is None:
                    continue

                try:
                    idx = int(idx_str)

                    # Calculer les indices multidimensionnels
                    # Format: index = geo_idx * time_size + time_idx (pour 2D)
                    if len(dim_sizes) >= 2:
                        time_size = dim_sizes[-1]
                        geo_idx = idx // time_size
                        time_idx = idx % time_size

                        # Récupérer les codes à partir des indices
                        geo_codes = list(geo_labels.keys())
                        time_codes = list(time_labels.keys())

                        if geo_idx < len(geo_codes) and time_idx < len(time_codes):
                            geo_code = geo_codes[geo_idx]
                            time_code = time_codes[time_idx]
                            country_name = geo_labels.get(geo_code, geo_code)

                            # Parser l'année
                            year = int(time_code) if time_code.isdigit() else int(time_code[:4])

                            results.append({
                                'indicator_id': dataset_code,
                                'country_code': geo_code,
                                'country_name': country_name,
                                'value': float(value),
                                'year': year,
                                'source': 'eurostat',
                                'category': self._get_category(dataset_code),
                                'unit': data.get('extension', {}).get('datasetId', '')
                            })
                except (ValueError, TypeError, IndexError) as e:
                    continue

            logger.info(f"[OK] Eurostat: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse Eurostat: {e}")
            return results

    # ============================================================
    # BCE (European Central Bank) API
    # ============================================================
    
    def fetch_ecb_data(self, flow_ref: str, key: str = None) -> List[Dict]:
        """
        Récupère des données BCE
        Ex: EXR (taux de change), ICP (inflation)
        """
        # Vérifier le cache
        cache_key = f"ecb_{flow_ref}_{key or ''}"
        cached = self._get_from_cache(cache_key)
        if cached is not None:
            return cached

        try:
            base_url = "https://data-api.ecb.europa.eu/service/data"
            url = f"{base_url}/{flow_ref}"

            if key:
                url += f"/{key}"

            params = {
                'format': 'jsondata',
                'detail': 'dataonly'
            }

            logger.info(f"[BANK] BCE: {flow_ref}")
            response = self._fetch_with_retry(url, params=params)

            if response is None:
                logger.error(f"Échec après retries: BCE {flow_ref}")
                return []

            data = response.json()
            results = self._parse_ecb_response(data, flow_ref)

            # Mettre en cache
            self._set_cache(cache_key, results)
            return results

        except Exception as e:
            logger.error(f"Erreur parsing BCE: {e}")
            return []

    def _parse_ecb_response(self, data: Dict, flow_ref: str) -> List[Dict]:
        """Parse la réponse BCE (format SDMX-JSON)"""
        results = []

        try:
            if 'dataSets' not in data or not data['dataSets']:
                return results

            dataset = data['dataSets'][0]
            structure = data.get('structure', {})
            dimensions = structure.get('dimensions', {})

            # Récupérer la dimension temporelle
            obs_dimensions = dimensions.get('observation', [])
            time_values = []
            for dim in obs_dimensions:
                if dim.get('id') == 'TIME_PERIOD':
                    time_values = [v.get('id') for v in dim.get('values', [])]
                    break

            # Récupérer les observations
            if 'series' in dataset:
                for series_key, series_data in dataset['series'].items():
                    observations = series_data.get('observations', {})

                    for time_idx_str, obs_list in observations.items():
                        value = obs_list[0] if obs_list else None

                        if value is not None:
                            try:
                                time_idx = int(time_idx_str)
                                # Extraire l'année de la période temporelle
                                if time_idx < len(time_values):
                                    time_period = time_values[time_idx]
                                    # Format BCE: YYYY, YYYY-MM, YYYY-QX, etc.
                                    year = int(time_period.split('-')[0]) if '-' in time_period else int(time_period[:4])
                                else:
                                    year = datetime.now().year

                                results.append({
                                    'indicator_id': flow_ref,
                                    'country_code': 'EU',
                                    'country_name': 'Zone Euro',
                                    'value': float(value),
                                    'year': year,
                                    'source': 'ecb',
                                    'category': self._get_category(flow_ref),
                                    'unit': 'index'
                                })
                            except (ValueError, IndexError):
                                continue

            logger.info(f"[OK] BCE: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse BCE: {e}")
            return results

    # ============================================================
    # BANQUE MONDIALE API
    # ============================================================
    
    def fetch_worldbank_data(self, indicator: str, countries: List[str] = None) -> List[Dict]:
        """
        Récupère des données Banque Mondiale
        Ex: SP.POP.TOTL (population), NY.GDP.MKTP.CD (PIB)
        """
        # Vérifier le cache
        if countries is None:
            countries = ['all']
        cache_key = f"worldbank_{indicator}_{';'.join(sorted(countries))}"
        cached = self._get_from_cache(cache_key)
        if cached is not None:
            return cached

        try:
            country_str = ';'.join(countries)
            url = f"https://api.worldbank.org/v2/country/{country_str}/indicator/{indicator}"

            params = {
                'format': 'json',
                'per_page': 20000,   # WB max ~32767 ; 200 pays × 15 ans ≪ 20000
                'date': '2010:2024'
            }

            logger.info(f"[GLOBAL] World Bank: {indicator}")
            response = self._fetch_with_retry(url, params=params)

            if response is None:
                logger.error(f"Échec après retries: World Bank {indicator}")
                return []

            data = response.json()
            results = self._parse_worldbank_response(data, indicator)

            # Mettre en cache
            self._set_cache(cache_key, results)
            return results

        except Exception as e:
            logger.error(f"Erreur parsing World Bank: {e}")
            return []

    def _parse_worldbank_response(self, data: List, indicator: str) -> List[Dict]:
        """Parse la réponse Banque Mondiale"""
        results = []
        
        try:
            if len(data) < 2:
                return results
            
            records = data[1]  # Les données sont dans le 2e élément
            
            for record in records:
                if record.get('value') is None:
                    continue
                
                country_info = record.get('country', {})
                
                results.append({
                    'indicator_id': indicator,
                    'country_code': record.get('countryiso3code', ''),
                    'country_name': country_info.get('value', ''),
                    'value': float(record['value']),
                    'year': int(record.get('date', 0)),
                    'source': 'worldbank',
                    'category': self._get_category(indicator),
                    'unit': record.get('unit', '')
                })
            
            logger.info(f"[OK] World Bank: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse World Bank: {e}")
            return results

    def fetch_insee_data(self) -> List[Dict]:
        """
        Récupère les indicateurs clés de l'INSEE via scraping léger
        Source: Page d'accueil INSEE avec indicateurs dynamiques
        """
        # Vérifier le cache
        cache_key = "insee_homepage_indicators"
        cached = self._get_from_cache(cache_key)
        if cached is not None:
            return cached

        try:
            from bs4 import BeautifulSoup
            import re

            url = "https://www.insee.fr/fr/accueil"
            logger.info("🇫🇷 INSEE: Scraping page d'accueil...")

            response = self._fetch_with_retry(url)
            if response is None:
                logger.error("Échec après retries: INSEE homepage")
                return self._get_insee_fallback()

            soup = BeautifulSoup(response.content, 'html.parser')
            results = []

            # L'INSEE affiche des indicateurs clés sur sa page d'accueil
            # Format typique: "Population: 67.8 millions", "Chômage: 7.3%", etc.

            # Chercher les blocs d'indicateurs
            indicator_blocks = soup.find_all(['div', 'span', 'p'], class_=re.compile(r'indicateur|chiffre|donnee|indicator', re.I))

            current_year = datetime.now().year

            for block in indicator_blocks:
                text = block.get_text(strip=True)

                # Chercher des patterns numériques
                # Pattern: "Population: 67.8 millions" ou "Chômage : 7,3 %"
                match = re.search(r'(\d+[.,]\d+|\d+)\s*(millions?|%|milliards?)?', text, re.I)
                if match:
                    value_str = match.group(1).replace(',', '.')
                    try:
                        value = float(value_str)
                        unit = match.group(2) or ''

                        # Identifier le type d'indicateur
                        indicator_id = 'insee_unknown'
                        category = 'economy'

                        if re.search(r'population', text, re.I):
                            indicator_id = 'insee_population'
                            category = 'population'
                            if 'million' in unit.lower():
                                value *= 1_000_000
                        elif re.search(r'chômage|chomage|unemployment', text, re.I):
                            indicator_id = 'insee_unemployment'
                            category = 'social'
                        elif re.search(r'pib|gdp', text, re.I):
                            indicator_id = 'insee_gdp'
                            category = 'economy'
                            if 'milliard' in unit.lower():
                                value *= 1_000_000_000
                        elif re.search(r'inflation', text, re.I):
                            indicator_id = 'insee_inflation'
                            category = 'economy'
                        elif re.search(r'salaire|wage', text, re.I):
                            indicator_id = 'insee_wage'
                            category = 'social'

                        if indicator_id != 'insee_unknown':
                            results.append({
                                'indicator_id': indicator_id,
                                'country_code': 'FR',
                                'country_name': 'France',
                                'value': value,
                                'year': current_year,
                                'source': 'insee',
                                'category': category,
                                'unit': unit or 'number'
                            })
                    except ValueError:
                        continue

            # Si le scraping n'a rien trouvé, utiliser le fallback
            if not results:
                logger.warning("[WARN] Aucun indicateur trouvé sur INSEE, utilisation du fallback")
                results = self._get_insee_fallback()
            else:
                logger.info(f"[OK] INSEE: {len(results)} indicateurs récupérés")

            # Mettre en cache
            self._set_cache(cache_key, results)
            return results

        except ImportError:
            logger.error("[ERROR] BeautifulSoup4 non installé. Utilisez: pip install beautifulsoup4")
            return self._get_insee_fallback()
        except Exception as e:
            logger.error(f"Erreur scraping INSEE: {e}")
            return self._get_insee_fallback()

    def _get_insee_fallback(self) -> List[Dict]:
        """Fallback INSEE — valeurs de reference statiques (annee 2023).
        IMPORTANT: year=2023 fixe (pas current_year) car valeurs historiques.
        donnees_reelles=False sur chaque entree."""
        _REF_YEAR = 2023
        return [
            {
                'indicator_id': 'insee_population',
                'country_code': 'FR',
                'country_name': 'France',
                'value': 68_000_000,
                'year': _REF_YEAR,
                'source': 'insee_fallback',
                'category': 'population',
                'unit': 'habitants',
                'donnees_reelles': False
            },
            {
                'indicator_id': 'insee_unemployment',
                'country_code': 'FR',
                'country_name': 'France',
                'value': 7.3,
                'year': _REF_YEAR,
                'source': 'insee_fallback',
                'category': 'social',
                'unit': '%',
                'donnees_reelles': False
            },
            {
                'indicator_id': 'insee_gdp',
                'country_code': 'FR',
                'country_name': 'France',
                'value': 2_800_000_000_000,
                'year': _REF_YEAR,
                'source': 'insee_fallback',
                'category': 'economy',
                'unit': 'euros',
                'donnees_reelles': False
            },
            {
                'indicator_id': 'insee_inflation',
                'country_code': 'FR',
                'country_name': 'France',
                'value': 4.9,
                'year': _REF_YEAR,
                'source': 'insee_fallback',
                'category': 'economy',
                'unit': '%',
                'donnees_reelles': False
            }
        ]

    # ============================================================
    # STOCKAGE ET RÉCUPÉRATION
    # ============================================================
    
    def _validate_indicator(self, ind: Dict) -> bool:
        """Valide un indicateur avant stockage"""
        required_fields = ['indicator_id', 'country_code', 'value', 'year', 'source']

        # Vérifier les champs requis
        for field in required_fields:
            if field not in ind or ind[field] is None:
                logger.warning(f"Indicateur invalide - champ manquant: {field}")
                return False

        # Vérifier les types
        try:
            float(ind['value'])
            int(ind['year'])
        except (ValueError, TypeError):
            logger.warning(f"Indicateur invalide - types incorrects: {ind}")
            return False

        # Vérifier l'année
        current_year = datetime.now().year
        if ind['year'] < 1900 or ind['year'] > current_year + 1:
            logger.warning(f"Indicateur invalide - année hors limites: {ind['year']}")
            return False

        return True

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs en base de données"""
        stored = 0

        for ind in indicators:
            # Valider l'indicateur
            if not self._validate_indicator(ind):
                continue

            try:
                success = self.db.execute_update("""
                    INSERT OR REPLACE INTO demographic_data
                    (indicator_id, country_code, country_name, value, year,
                     source, category, unit, metadata, last_update)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (
                    ind.get('indicator_id'),
                    ind.get('country_code'),
                    ind.get('country_name'),
                    ind.get('value'),
                    ind.get('year'),
                    ind.get('source'),
                    ind.get('category', 'unknown'),
                    ind.get('unit'),
                    json.dumps(ind.get('metadata', {}))
                ))
                if success:
                    stored += 1
                    logger.debug(f"Stored: {ind.get('country_code')} - {ind.get('indicator_id')} - {ind.get('year')}")
                else:
                    logger.warning(f"Failed to store indicator: {ind.get('indicator_id')}")
            except Exception as e:
                logger.error(f"Erreur stockage indicateur {ind.get('indicator_id')}: {e}")

        return stored

    def get_country_data(self, country_code: str, year: int = None) -> Dict[str, Any]:
        """Récupère toutes les données d'un pays"""
        query = """
            SELECT indicator_id, value, year, source, category, unit
            FROM demographic_data
            WHERE country_code = ?
        """
        params = [country_code]
        
        if year:
            query += " AND year = ?"
            params.append(year)
        else:
            query += " ORDER BY year DESC"
        
        results = self.db.execute_query(query, params)
        
        # Organiser par catégorie
        data_by_category = {}
        for row in results:
            category = row[4]
            if category not in data_by_category:
                data_by_category[category] = []

            data_by_category[category].append({
                'indicator_id': row[0],
                'indicator': row[0],  # Compatibilité avec frontend existant
                'indicator_name': self._get_indicator_name(row[0]),
                'value': row[1],
                'year': row[2],
                'source': row[3],
                'unit': row[5]
            })

        return data_by_category

    def get_indicator_comparison(self, indicator_id: str, countries: List[str], 
                                  start_year: int = None) -> Dict:
        """Compare un indicateur entre plusieurs pays"""
        query = """
            SELECT country_code, country_name, year, value, unit
            FROM demographic_data
            WHERE indicator_id = ?
            AND country_code IN ({})
        """.format(','.join('?' * len(countries)))
        
        params = [indicator_id] + countries
        
        if start_year:
            query += " AND year >= ?"
            params.append(start_year)
        
        query += " ORDER BY year DESC, country_code"
        
        results = self.db.execute_query(query, params)

        # Organiser par pays
        comparison = {}
        for row in results:
            country = row[0]
            if country not in comparison:
                comparison[country] = {
                    'name': row[1],
                    'data': []
                }

            comparison[country]['data'].append({
                'year': row[2],
                'value': row[3],
                'unit': row[4]
            })

        return {
            'indicator_id': indicator_id,
            'indicator_name': self._get_indicator_name(indicator_id),
            'comparison': comparison
        }

    # ============================================================
    # OECD API (NOUVEAU)
    # ============================================================

    def fetch_oecd_data(self, country: str = 'FR') -> List[Dict]:
        """
        Récupère des données OECD pour indicateurs socio-démographiques
        Ex: Population, Santé, Éducation, Inégalités, Bien-être
        """
        if not self.oecd_connector:
            logger.warning("[WARN]  OECD Connector non disponible")
            return []

        # Vérifier le cache
        cache_key = f"oecd_{country}"
        cached = self._get_from_cache(cache_key)
        if cached is not None:
            return cached

        try:
            logger.info(f"[DATA] OECD: Récupération données pour {country}")

            oecd_data = self.oecd_connector.get_demographic_indicators(country)

            if not oecd_data.get('success'):
                logger.warning(f"[WARN]  OECD: Pas de données pour {country}")
                return []

            results = []

            # Convertir les données OECD au format standard
            for dataset_key, indicator in oecd_data.get('indicators', {}).items():
                if indicator.get('value') is None:
                    continue

                # Parser l'année depuis la période (format: "2023", "2023-Q1", etc.)
                period = indicator.get('period', '2023')
                try:
                    year = int(period.split('-')[0]) if '-' in period else int(period)
                except (ValueError, IndexError):
                    year = datetime.now().year

                results.append({
                    'indicator_id': f'oecd_{dataset_key}',
                    'country_code': country.upper(),
                    'country_name': self._get_country_name(country),
                    'value': float(indicator['value']),
                    'year': year,
                    'source': 'oecd',
                    'category': indicator.get('category', 'unknown'),
                    'unit': indicator.get('unit', '')
                })

            logger.info(f"[OK] OECD: {len(results)} indicateurs récupérés")

            # Mettre en cache
            self._set_cache(cache_key, results)
            return results

        except Exception as e:
            logger.error(f"Erreur récupération OECD: {e}")
            return []

    def _get_country_name(self, country_code: str) -> str:
        """Retourne le nom d'un pays depuis son code"""
        country_names = {
            'FR': 'France',
            'DE': 'Allemagne',
            'IT': 'Italie',
            'ES': 'Espagne',
            'UK': 'Royaume-Uni',
            'US': 'États-Unis',
            'JP': 'Japon',
            'CA': 'Canada',
            'AU': 'Australie'
        }
        return country_names.get(country_code.upper(), country_code)

    # ============================================================
    # COLLECTIONS PRÉDÉFINIES
    # ============================================================

    def collect_essential_indicators(self, countries: List[str] = None) -> Dict:
        """Collecte les indicateurs essentiels pour analyse"""
        
        all_data = []
        stats = {
            'eurostat': 0,
            'ecb': 0,
            'worldbank': 0,
            'oecd': 0,
            'total': 0
        }

        # 1. Population (Eurostat)
        pop_data = self.fetch_eurostat_data('demo_pjan')
        all_data.extend(pop_data)
        stats['eurostat'] += len(pop_data)

        # 2. PIB (World Bank)
        gdp_data = self.fetch_worldbank_data('NY.GDP.MKTP.CD', countries)
        all_data.extend(gdp_data)
        stats['worldbank'] += len(gdp_data)

        # 3. Inflation (BCE)
        inflation_data = self.fetch_ecb_data('ICP')
        all_data.extend(inflation_data)
        stats['ecb'] += len(inflation_data)

        # 4. OECD - Indicateurs socio-démographiques (NOUVEAU)
        if self.oecd_connector and countries:
            for country in countries:
                oecd_data = self.fetch_oecd_data(country)
                all_data.extend(oecd_data)
                stats['oecd'] += len(oecd_data)

        # Stocker
        stored = self.store_indicators(all_data)
        stats['total'] = stored

        logger.info(f"[DATA] Collecte terminée: {stored} indicateurs stockés")
        logger.info(f"   Sources: Eurostat={stats['eurostat']}, BCE={stats['ecb']}, World Bank={stats['worldbank']}, OECD={stats['oecd']}")

        return {
            'success': True,
            'stats': stats,
            'indicators_count': len(all_data)
        }

    def get_available_countries(self) -> List[Dict]:
        """Liste des pays disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT country_code, country_name, 
                   COUNT(*) as indicator_count,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE country_code IS NOT NULL
            GROUP BY country_code, country_name
            ORDER BY country_name
        """)
        
        return [
            {
                'code': row[0],
                'name': row[1],
                'indicators': row[2],
                'latest_year': row[3]
            }
            for row in results
        ]

    def get_available_indicators(self) -> List[Dict]:
        """Liste des indicateurs disponibles"""
        results = self.db.execute_query("""
            SELECT DISTINCT indicator_id, source, category,
                   COUNT(DISTINCT country_code) as country_count,
                   MAX(year) as latest_year
            FROM demographic_data
            GROUP BY indicator_id, source, category
            ORDER BY category, indicator_id
        """)

        return [
            {
                'id': row[0],
                'name': self._get_indicator_name(row[0]),
                'source': row[1],
                'category': row[2],
                'countries': row[3],
                'latest_year': row[4]
            }
            for row in results
        ]

    def get_world_map_data(self, indicator_id: str, year: int = None) -> List[Dict]:
        """Retourne les données choroplèthe mondiales pour un indicateur (valeur la plus récente par pays)"""
        if year:
            query = """
                SELECT country_code, country_name, value, year
                FROM demographic_data
                WHERE indicator_id = ? AND year = ?
                AND country_code IS NOT NULL AND value IS NOT NULL
                ORDER BY value DESC
            """
            results = self.db.execute_query(query, [indicator_id, year])
        else:
            query = """
                SELECT d.country_code, d.country_name, d.value, d.year
                FROM demographic_data d
                INNER JOIN (
                    SELECT country_code, MAX(year) as max_year
                    FROM demographic_data
                    WHERE indicator_id = ?
                    GROUP BY country_code
                ) latest ON d.country_code = latest.country_code AND d.year = latest.max_year
                WHERE d.indicator_id = ?
                AND d.country_code IS NOT NULL AND d.value IS NOT NULL
                ORDER BY d.value DESC
            """
            results = self.db.execute_query(query, [indicator_id, indicator_id])

        return [
            {
                'code': row[0],
                'name': row[1],
                'value': row[2],
                'year': row[3]
            }
            for row in results
        ]

    def get_rankings(self, indicator_id: str, limit: int = 30, order: str = 'desc', year: int = None) -> List[Dict]:
        """Retourne le classement des pays pour un indicateur (valeur la plus récente)"""
        direction = 'DESC' if order.lower() == 'desc' else 'ASC'

        if year:
            query = f"""
                SELECT country_code, country_name, value, year
                FROM demographic_data
                WHERE indicator_id = ? AND year = ?
                AND country_code IS NOT NULL AND value IS NOT NULL
                ORDER BY value {direction}
                LIMIT ?
            """
            results = self.db.execute_query(query, [indicator_id, year, limit])
        else:
            query = f"""
                SELECT d.country_code, d.country_name, d.value, d.year
                FROM demographic_data d
                INNER JOIN (
                    SELECT country_code, MAX(year) as max_year
                    FROM demographic_data
                    WHERE indicator_id = ?
                    GROUP BY country_code
                ) latest ON d.country_code = latest.country_code AND d.year = latest.max_year
                WHERE d.indicator_id = ?
                AND d.country_code IS NOT NULL AND d.value IS NOT NULL
                ORDER BY d.value {direction}
                LIMIT ?
            """
            results = self.db.execute_query(query, [indicator_id, indicator_id, limit])

        return [
            {
                'rank': rank,
                'country_code': row[0],
                'country_name': row[1],
                'value': row[2],
                'year': row[3]
            }
            for rank, row in enumerate(results, 1)
        ]

    # ============================================================
    # DONNÉES BOOTSTRAP STATIQUES (30 pays clés × 11 indicateurs, valeurs 2022)
    # Utilisées pour initialiser rapidement la carte sans collecte réseau
    # Sources : World Bank DataBank 2022 (données publiées 2023)
    # ============================================================

    # Format par indicateur : [ISO3, nom_pays, valeur, année]
    _BOOTSTRAP = {
        'NY.GDP.PCAP.CD': [  # PIB par habitant (USD)
            ['USA','United States',76399,2022], ['CHE','Switzerland',92434,2022],
            ['NOR','Norway',106149,2022],       ['AUS','Australia',65100,2022],
            ['CAN','Canada',55523,2022],        ['DEU','Germany',48756,2022],
            ['NLD','Netherlands',57768,2022],   ['SWE','Sweden',60031,2022],
            ['GBR','United Kingdom',45851,2022],['FRA','France',43659,2022],
            ['ARE','United Arab Emirates',49518,2022], ['JPN','Japan',33815,2022],
            ['ITA','Italy',34745,2022],         ['KOR','Korea, Rep.',32237,2022],
            ['SAU','Saudi Arabia',23185,2022],  ['POL','Poland',18014,2022],
            ['RUS','Russian Federation',15345,2022],['ARG','Argentina',13738,2022],
            ['CHN','China',12720,2022],         ['TUR','Turkiye',10674,2022],
            ['MEX','Mexico',10948,2022],        ['ZAF','South Africa',6999,2022],
            ['THA','Thailand',7066,2022],       ['BRA','Brazil',8919,2022],
            ['IDN','Indonesia',4691,2022],      ['VNM','Viet Nam',4163,2022],
            ['PHL','Philippines',3623,2022],    ['EGY','Egypt, Arab Rep.',3514,2022],
            ['IND','India',2389,2022],          ['NGA','Nigeria',2085,2022],
        ],
        'SP.DYN.LE00.IN': [  # Espérance de vie (ans)
            ['JPN','Japan',83.3,2021],          ['CHE','Switzerland',83.4,2021],
            ['KOR','Korea, Rep.',83.6,2021],    ['AUS','Australia',83.2,2021],
            ['ITA','Italy',83.2,2021],          ['NOR','Norway',82.9,2021],
            ['SWE','Sweden',82.4,2021],         ['NLD','Netherlands',82.0,2021],
            ['FRA','France',82.3,2021],         ['CAN','Canada',81.9,2021],
            ['GBR','United Kingdom',80.7,2021], ['DEU','Germany',80.6,2021],
            ['ARE','United Arab Emirates',78.0,2021],['THA','Thailand',77.5,2021],
            ['USA','United States',76.1,2021],  ['ARG','Argentina',76.3,2021],
            ['TUR','Turkiye',76.0,2021],        ['POL','Poland',75.8,2021],
            ['SAU','Saudi Arabia',75.1,2021],   ['PHL','Philippines',72.0,2021],
            ['EGY','Egypt, Arab Rep.',71.8,2021],['MEX','Mexico',70.3,2021],
            ['CHN','China',78.2,2021],          ['RUS','Russian Federation',68.8,2021],
            ['IND','India',67.2,2021],          ['IDN','Indonesia',67.6,2021],
            ['VNM','Viet Nam',73.6,2021],       ['BRA','Brazil',72.8,2021],
            ['ZAF','South Africa',62.3,2021],   ['NGA','Nigeria',52.7,2021],
        ],
        'SP.POP.TOTL': [  # Population totale
            ['IND','India',1417173173,2022],    ['CHN','China',1412175000,2022],
            ['USA','United States',334805269,2022],['IDN','Indonesia',275501339,2022],
            ['PAK','Pakistan',231402117,2022],  ['BRA','Brazil',215313498,2022],
            ['NGA','Nigeria',220000000,2022],   ['BGD','Bangladesh',169828911,2022],
            ['RUS','Russian Federation',143826000,2022],['ETH','Ethiopia',123379924,2022],
            ['MEX','Mexico',130207371,2022],    ['JPN','Japan',125124989,2022],
            ['PHL','Philippines',115590000,2022],['EGY','Egypt, Arab Rep.',104258327,2022],
            ['VNM','Viet Nam',96208984,2022],   ['TUR','Turkiye',85341241,2022],
            ['DEU','Germany',84079811,2022],    ['THA','Thailand',71697030,2022],
            ['FRA','France',67897000,2022],     ['GBR','United Kingdom',67220000,2022],
            ['ZAF','South Africa',59893885,2022],['ITA','Italy',59030133,2022],
            ['ARG','Argentina',45510318,2022],  ['KOR','Korea, Rep.',51745911,2022],
            ['POL','Poland',37958138,2022],     ['SAU','Saudi Arabia',35844909,2022],
            ['CAN','Canada',38781291,2022],     ['AUS','Australia',26006476,2022],
            ['NLD','Netherlands',17900000,2022],['ARE','United Arab Emirates',9441129,2022],
        ],
        'SL.UEM.TOTL.ZS': [  # Taux de chômage (%)
            ['KOR','Korea, Rep.',2.9,2022],     ['JPN','Japan',2.6,2022],
            ['THA','Thailand',1.4,2022],        ['CHE','Switzerland',2.2,2022],
            ['NLD','Netherlands',3.5,2022],     ['USA','United States',3.6,2022],
            ['AUS','Australia',3.5,2022],       ['DEU','Germany',3.1,2022],
            ['GBR','United Kingdom',3.7,2022],  ['RUS','Russian Federation',3.9,2022],
            ['NOR','Norway',3.2,2022],          ['MEX','Mexico',2.9,2022],
            ['POL','Poland',2.9,2022],          ['CAN','Canada',5.2,2022],
            ['VNM','Viet Nam',2.4,2022],        ['CHN','China',5.6,2022],
            ['SWE','Sweden',8.3,2022],          ['FRA','France',7.3,2022],
            ['IDN','Indonesia',5.9,2022],       ['SAU','Saudi Arabia',6.6,2022],
            ['ARE','United Arab Emirates',3.1,2022],['IND','India',7.4,2022],
            ['EGY','Egypt, Arab Rep.',7.3,2022],['TUR','Turkiye',10.3,2022],
            ['ITA','Italy',8.2,2022],           ['BRA','Brazil',9.3,2022],
            ['PHL','Philippines',5.4,2022],     ['ARG','Argentina',6.8,2022],
            ['NGA','Nigeria',4.2,2022],         ['ZAF','South Africa',33.5,2022],
        ],
        'SI.POV.GINI': [  # Indice Gini (inégalités)
            ['NOR','Norway',27.7,2019],         ['SWE','Sweden',28.8,2020],
            ['NLD','Netherlands',29.2,2021],    ['DEU','Germany',31.7,2019],
            ['KOR','Korea, Rep.',31.4,2019],    ['JPN','Japan',32.9,2013],
            ['FRA','France',32.4,2019],         ['CHE','Switzerland',33.1,2020],
            ['CAN','Canada',33.3,2019],         ['GBR','United Kingdom',36.1,2019],
            ['AUS','Australia',34.3,2018],      ['ITA','Italy',33.9,2020],
            ['POL','Poland',30.8,2020],         ['CHN','China',38.5,2019],
            ['USA','United States',39.8,2021],  ['RUS','Russian Federation',36.0,2020],
            ['TUR','Turkiye',44.0,2020],        ['IND','India',35.7,2019],
            ['IDN','Indonesia',38.2,2022],      ['VNM','Viet Nam',36.1,2020],
            ['THA','Thailand',36.4,2021],       ['PHL','Philippines',40.7,2021],
            ['EGY','Egypt, Arab Rep.',31.5,2019],['ARE','United Arab Emirates',32.5,2018],
            ['MEX','Mexico',45.4,2020],         ['SAU','Saudi Arabia',45.9,2013],
            ['ARG','Argentina',42.3,2022],      ['BRA','Brazil',52.9,2022],
            ['NGA','Nigeria',35.1,2018],        ['ZAF','South Africa',63.0,2014],
        ],
        'SP.URB.TOTL.IN.ZS': [  # Urbanisation (%)
            ['NLD','Netherlands',92.5,2022],    ['ARG','Argentina',92.4,2022],
            ['JPN','Japan',91.9,2022],          ['AUS','Australia',86.4,2022],
            ['GBR','United Kingdom',84.6,2022], ['SAU','Saudi Arabia',84.2,2022],
            ['ARE','United Arab Emirates',86.9,2022],['BRA','Brazil',87.3,2022],
            ['USA','United States',82.9,2022],  ['CAN','Canada',81.5,2022],
            ['KOR','Korea, Rep.',81.4,2022],    ['FRA','France',81.1,2022],
            ['SWE','Sweden',87.4,2022],         ['MEX','Mexico',80.7,2022],
            ['TUR','Turkiye',76.6,2022],        ['DEU','Germany',77.5,2022],
            ['RUS','Russian Federation',74.7,2022],['CHE','Switzerland',74.1,2022],
            ['ZAF','South Africa',68.4,2022],   ['ITA','Italy',71.4,2022],
            ['CHN','China',63.9,2022],          ['POL','Poland',60.1,2022],
            ['IDN','Indonesia',57.9,2022],      ['NGA','Nigeria',53.5,2022],
            ['THA','Thailand',52.0,2022],       ['PHL','Philippines',47.8,2022],
            ['EGY','Egypt, Arab Rep.',43.0,2022],['IND','India',35.9,2022],
            ['VNM','Viet Nam',38.4,2022],       ['NOR','Norway',82.0,2022],
        ],
        'SP.DYN.TFRT.IN': [  # Taux de fécondité (naissances/femme)
            ['NGA','Nigeria',5.2,2021],         ['EGY','Egypt, Arab Rep.',2.8,2021],
            ['SAU','Saudi Arabia',2.4,2021],    ['PHL','Philippines',2.7,2021],
            ['ZAF','South Africa',2.5,2021],    ['IND','India',2.0,2021],
            ['MEX','Mexico',1.9,2021],          ['TUR','Turkiye',1.8,2021],
            ['VNM','Viet Nam',2.0,2021],        ['FRA','France',1.8,2021],
            ['ARG','Argentina',2.2,2021],       ['IDN','Indonesia',2.2,2021],
            ['USA','United States',1.7,2021],   ['AUS','Australia',1.7,2021],
            ['BRA','Brazil',1.7,2021],          ['SWE','Sweden',1.7,2021],
            ['GBR','United Kingdom',1.6,2021],  ['CAN','Canada',1.4,2021],
            ['RUS','Russian Federation',1.5,2021],['DEU','Germany',1.5,2021],
            ['NLD','Netherlands',1.5,2021],     ['CHE','Switzerland',1.5,2021],
            ['NOR','Norway',1.5,2021],          ['POL','Poland',1.3,2021],
            ['CHN','China',1.2,2021],           ['ITA','Italy',1.2,2021],
            ['JPN','Japan',1.2,2021],           ['THA','Thailand',1.1,2021],
            ['KOR','Korea, Rep.',0.8,2021],     ['ARE','United Arab Emirates',1.5,2021],
        ],
        'NY.GDP.MKTP.KD.ZG': [  # Croissance PIB (%)
            ['VNM','Viet Nam',8.0,2022],        ['PHL','Philippines',7.6,2022],
            ['SAU','Saudi Arabia',8.7,2022],    ['IND','India',7.2,2022],
            ['ARE','United Arab Emirates',7.4,2022],['EGY','Egypt, Arab Rep.',6.6,2022],
            ['TUR','Turkiye',5.5,2022],         ['IDN','Indonesia',5.3,2022],
            ['ARG','Argentina',5.2,2022],       ['POL','Poland',5.1,2022],
            ['NLD','Netherlands',4.5,2022],     ['GBR','United Kingdom',4.1,2022],
            ['AUS','Australia',3.7,2022],       ['ITA','Italy',3.7,2022],
            ['NGA','Nigeria',3.2,2022],         ['MEX','Mexico',3.8,2022],
            ['NOR','Norway',3.3,2022],          ['CAN','Canada',3.4,2022],
            ['BRA','Brazil',2.9,2022],          ['KOR','Korea, Rep.',2.6,2022],
            ['SWE','Sweden',2.8,2022],          ['FRA','France',2.5,2022],
            ['THA','Thailand',2.5,2022],        ['ZAF','South Africa',2.0,2022],
            ['CHE','Switzerland',2.1,2022],     ['USA','United States',2.1,2022],
            ['DEU','Germany',1.8,2022],         ['CHN','China',3.0,2022],
            ['JPN','Japan',1.0,2022],           ['RUS','Russian Federation',-2.1,2022],
        ],
        'GC.DOD.TOTL.GD.ZS': [  # Dette publique (% PIB)
            ['JPN','Japan',261.3,2022],         ['ITA','Italy',144.4,2022],
            ['USA','United States',122.0,2022], ['FRA','France',111.8,2022],
            ['CAN','Canada',107.4,2022],        ['GBR','United Kingdom',101.5,2022],
            ['EGY','Egypt, Arab Rep.',92.0,2022],['IND','India',83.0,2022],
            ['ARG','Argentina',88.0,2022],      ['BRA','Brazil',88.1,2022],
            ['ZAF','South Africa',71.4,2022],   ['DEU','Germany',66.3,2022],
            ['THA','Thailand',61.7,2022],       ['PHL','Philippines',61.1,2022],
            ['NOR','Norway',41.2,2022],         ['IDN','Indonesia',39.7,2022],
            ['NGA','Nigeria',37.5,2022],        ['SWE','Sweden',33.7,2022],
            ['TUR','Turkiye',32.5,2022],        ['ARE','United Arab Emirates',29.0,2022],
            ['CHN','China',51.9,2022],          ['KOR','Korea, Rep.',54.3,2022],
            ['NLD','Netherlands',52.4,2022],    ['AUS','Australia',55.5,2022],
            ['CHE','Switzerland',17.8,2022],    ['RUS','Russian Federation',18.2,2022],
            ['SAU','Saudi Arabia',24.9,2022],   ['MEX','Mexico',49.8,2022],
            ['POL','Poland',53.6,2022],         ['VNM','Viet Nam',34.7,2022],
        ],
        'SE.XPD.TOTL.GD.ZS': [  # Dépenses éducation (% PIB)
            ['NOR','Norway',7.4,2020],          ['SWE','Sweden',7.1,2020],
            ['SAU','Saudi Arabia',7.8,2020],    ['ZAF','South Africa',6.2,2020],
            ['BRA','Brazil',6.3,2020],          ['USA','United States',6.0,2020],
            ['GBR','United Kingdom',6.0,2020],  ['ARG','Argentina',6.2,2020],
            ['CAN','Canada',5.5,2020],          ['FRA','France',5.5,2020],
            ['NLD','Netherlands',5.3,2020],     ['POL','Poland',5.3,2020],
            ['CHE','Switzerland',5.2,2020],     ['AUS','Australia',5.2,2020],
            ['VNM','Viet Nam',5.2,2020],        ['KOR','Korea, Rep.',5.1,2020],
            ['IND','India',4.5,2020],           ['CHN','China',4.3,2020],
            ['MEX','Mexico',4.3,2020],          ['DEU','Germany',4.7,2020],
            ['ITA','Italy',4.2,2020],           ['TUR','Turkiye',3.9,2020],
            ['ARE','United Arab Emirates',3.9,2020],['RUS','Russian Federation',3.8,2020],
            ['NGA','Nigeria',3.7,2020],         ['IDN','Indonesia',3.3,2020],
            ['THA','Thailand',3.3,2020],        ['EGY','Egypt, Arab Rep.',3.2,2020],
            ['PHL','Philippines',3.2,2020],     ['JPN','Japan',3.4,2019],
        ],
        'SH.MED.PHYS.ZS': [  # Médecins pour 1000 habitants
            ['NOR','Norway',4.8,2020],          ['DEU','Germany',4.5,2021],
            ['CHE','Switzerland',4.3,2020],     ['SWE','Sweden',4.0,2020],
            ['AUS','Australia',3.7,2020],       ['RUS','Russian Federation',3.7,2020],
            ['ITA','Italy',4.1,2019],           ['NLD','Netherlands',3.6,2020],
            ['FRA','France',3.2,2020],          ['GBR','United Kingdom',3.0,2020],
            ['ARG','Argentina',4.1,2020],       ['USA','United States',2.6,2019],
            ['JPN','Japan',2.6,2020],           ['KOR','Korea, Rep.',2.6,2020],
            ['CHN','China',2.4,2020],           ['CAN','Canada',2.4,2020],
            ['MEX','Mexico',2.4,2018],          ['SAU','Saudi Arabia',2.6,2020],
            ['ARE','United Arab Emirates',2.6,2020],['POL','Poland',2.4,2020],
            ['BRA','Brazil',2.3,2018],          ['TUR','Turkiye',1.9,2020],
            ['VNM','Viet Nam',0.8,2016],        ['THA','Thailand',0.9,2020],
            ['ZAF','South Africa',0.8,2018],    ['EGY','Egypt, Arab Rep.',0.8,2019],
            ['PHL','Philippines',0.6,2020],     ['IND','India',0.7,2020],
            ['IDN','Indonesia',0.4,2019],       ['NGA','Nigeria',0.4,2018],
        ],
    }

    def bootstrap_static_data(self) -> Dict:
        """
        Charge les données bootstrap statiques en base de données.
        30 pays × 11 indicateurs = ~330 entrées — instantané, sans appel réseau.
        """
        all_data = []

        for indicator_id, rows in self._BOOTSTRAP.items():
            category = self._get_category(indicator_id)
            for row in rows:
                iso3, country_name, value, year = row
                all_data.append({
                    'indicator_id': indicator_id,
                    'country_code': iso3,
                    'country_name': country_name,
                    'value': float(value),
                    'year': year,
                    'source': 'worldbank_static',
                    'category': category,
                    'unit': '',
                })

        stored = self.store_indicators(all_data)
        logger.info(f"[BOOTSTRAP] {stored} entrées chargées depuis données statiques")

        return {
            'success': True,
            'message': f'{stored} données bootstrap chargées (30 pays × 11 indicateurs)',
            'stats': {'stored': stored, 'prepared': len(all_data)},
        }

    def collect_strategic_indicators(self) -> Dict:
        """Collecte les 11 indicateurs géopolitiques essentiels depuis World Bank (tous les pays)"""

        STRATEGIC_WB_INDICATORS = [
            # Économie
            ('NY.GDP.PCAP.CD', 'economy'),       # PIB par habitant (USD)
            ('NY.GDP.MKTP.KD.ZG', 'economy'),    # Croissance PIB %
            ('GC.DOD.TOTL.GD.ZS', 'economy'),   # Dette publique % PIB
            # Social/Démographie
            ('SP.POP.TOTL', 'population'),        # Population totale
            ('SL.UEM.TOTL.ZS', 'social'),        # Chômage %
            ('SI.POV.GINI', 'social'),            # Indice Gini (inégalités)
            ('SP.DYN.TFRT.IN', 'population'),    # Taux de fécondité
            ('SP.URB.TOTL.IN.ZS', 'population'), # Urbanisation %
            # Santé / Éducation
            ('SP.DYN.LE00.IN', 'health'),         # Espérance de vie
            ('SE.XPD.TOTL.GD.ZS', 'education'),  # Dépenses éducation % PIB
            ('SH.MED.PHYS.ZS', 'health'),         # Médecins pour 1000 habitants
        ]

        all_data = []
        stats = {'worldbank': 0, 'total': 0}

        for indicator, category in STRATEGIC_WB_INDICATORS:
            try:
                logger.info(f"[STRATEGIC] Collecte WB: {indicator}")
                data = self.fetch_worldbank_data(indicator, None)  # None → 'all' countries

                # Force la catégorie correcte
                for item in data:
                    item['category'] = category

                all_data.extend(data)
                stats['worldbank'] += len(data)
                logger.info(f"[OK] {indicator}: {len(data)} entrées")
            except Exception as e:
                logger.error(f"[ERROR] Erreur collecte {indicator}: {e}")

        stored = self.store_indicators(all_data)
        stats['total'] = stored

        logger.info(f"[STRATEGIC] Collecte terminée: {stored} indicateurs stockés")

        return {
            'success': True,
            'message': f'{stored} indicateurs stratégiques collectés (11 indicateurs × tous les pays)',
            'stats': stats
        }
