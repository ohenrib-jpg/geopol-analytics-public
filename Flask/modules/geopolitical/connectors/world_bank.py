"""
Connecteur pour l'API World Bank
Récupération des indicateurs économiques, démographiques et environnementaux
Documentation: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392

Migré vers architecture ConnectorBase - 22 Janvier 2026
"""

import requests
import logging
import time
from typing import List, Dict, Any, Optional
from datetime import datetime

from Flask.modules.core.shared.connectors import ConnectorBase
from Flask.config import Config
from Flask.geopol_data.constants import CORE_INDICATORS, WORLD_BANK_INDICATORS

logger = logging.getLogger(__name__)


# ============================================================================
# EXCEPTIONS PERSONNALISÉES
# ============================================================================

class WorldBankAPIError(Exception):
    """Exception levée quand l'API World Bank est inaccessible"""
    pass


class InvalidCountryCodeError(Exception):
    """Exception levée quand le code pays est invalide"""
    pass


# ============================================================================
# CLASSE PRINCIPALE : WORLD BANK CONNECTOR
# ============================================================================

class WorldBankConnector(ConnectorBase):
    """
    Connecteur pour l'API World Bank v2
    Gère les requêtes HTTP, retry, timeout et parsing
    """

    CONNECTOR_NAME = 'world_bank'
    BASE_URL = "https://api.worldbank.org/v2"
    REQUIRED_CONFIG = []  # API publique, pas de clé requise
    TIMEOUT_DEFAULT = 15  # augmente de 10s — WB lent la nuit

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Initialise le connecteur World Bank

        Args:
            config: Configuration optionnelle (base_url, timeout, max_retries)
            **kwargs: Arguments supplémentaires pour ConnectorBase
        """
        # Configuration par défaut depuis Config.WorldBank
        default_config = {
            'base_url': Config.WorldBank.BASE_URL,
            'timeout': Config.WorldBank.TIMEOUT,
            'max_retries': Config.WorldBank.MAX_RETRIES,
            'default_params': Config.WorldBank.DEFAULT_PARAMS.copy()
        }

        # Fusionner avec config fournie
        if config:
            default_config.update(config)

        # Initialiser la classe parente
        super().__init__(default_config, **kwargs)

        # Overrides depuis config
        self.base_url = self.config.get('base_url', self.BASE_URL)
        self.timeout = self.config.get('timeout', self.TIMEOUT_DEFAULT)
        self.max_retries = self.config.get('max_retries', 3)
        self.default_params = self.config.get('default_params', {
            'format': 'json',
            'date': f"{datetime.now().year-5}:{datetime.now().year}"
        })

        # Session HTTP réutilisable
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

        self.logger.info("[WorldBank] Connecteur initialisé")

    def test_connection(self) -> bool:
        """
        Teste la connexion à l'API World Bank

        Returns:
            True si l'API est accessible
        """
        try:
            self.logger.info("Test connexion World Bank API...")

            # Requête simple sur les USA (population)
            url = f"{self.base_url}/country/US/indicator/SP.POP.TOTL"

            self._apply_rate_limit()

            response = self.session.get(
                url,
                params={'format': 'json', 'per_page': 1},
                timeout=5
            )
            response.raise_for_status()

            # Vérifier que la réponse n'est pas une erreur
            json_data = response.json()

            # Vérifier le format d'erreur
            if isinstance(json_data, list) and len(json_data) == 1:
                if isinstance(json_data[0], dict) and 'message' in json_data[0]:
                    self.logger.error("[ERROR] API retourne une erreur")
                    return False

            # Si on arrive ici, l'API fonctionne
            self.logger.info("[OK] Connexion World Bank OK")
            return True

        except Exception as e:
            self.logger.error(f"[ERROR] Connexion World Bank échouée: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """
        Retourne le statut de santé du connecteur

        Returns:
            Dict avec status, service, base_url
        """
        is_healthy = self.test_connection()
        return {
            'status': 'healthy' if is_healthy else 'unhealthy',
            'service': 'World Bank',
            'base_url': self.base_url,
            'timeout': self.timeout,
            'max_retries': self.max_retries
        }

    # ========================================================================
    # MÉTHODE PRINCIPALE : Fetch Indicators
    # ========================================================================

    def fetch_indicators(self, country_code: str,
                        indicators: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Récupère les indicateurs pour un pays

        Args:
            country_code: Code ISO Alpha-2 du pays (ex: 'FR', 'US')
            indicators: Liste des codes d'indicateurs (ex: ['NY.GDP.MKTP.CD'])
                       Si None, utilise CORE_INDICATORS

        Returns:
            Liste de dictionnaires avec les données, format:
            [
                {
                    'indicator': {'id': 'NY.GDP.MKTP.CD', 'value': 'PIB'},
                    'country': {'id': 'FR', 'value': 'France'},
                    'value': 2780000000000,
                    'date': '2022'
                },
                ...
            ]

        Raises:
            WorldBankAPIError: Si l'API est inaccessible après tous les retries
        """
        if indicators is None:
            indicators = CORE_INDICATORS

        self.logger.info(f"Fetch World Bank - Pays: {country_code} - Indicateurs: {len(indicators)}")

        all_data = []

        # Récupérer chaque indicateur
        for indicator_code in indicators:
            try:
                data = self._fetch_single_indicator(country_code, indicator_code)
                if data:
                    all_data.extend(data)
                    self.logger.debug(f"✓ {indicator_code}: {len(data)} valeurs")
                else:
                    self.logger.warning(f"[WARN] {indicator_code}: aucune donnée")

                # Petit délai pour ne pas surcharger l'API
                time.sleep(0.1)

            except Exception as e:
                self.logger.error(f"[ERROR] Erreur {indicator_code}: {e}")
                continue

        self.logger.info(f"[OK] Total: {len(all_data)} données récupérées pour {country_code}")
        return all_data

    def fetch_indicators_multi(self, country_codes: List[str], indicator: str) -> Dict[str, float]:
        """
        Récupère un indicateur pour plusieurs pays en une seule requête HTTP.
        Optimisation majeure pour réduire le nombre d'appels réseau.

        Args:
            country_codes: Liste des codes ISO Alpha-2 (ex: ['CN', 'US', 'AU'])
            indicator: Code indicateur (ex: 'TX.VAL.METL.ZS.UN')

        Returns:
            Dict[pays, valeur] avec la valeur la plus récente disponible
        """
        if not country_codes:
            return {}

        # Construire la chaîne de pays séparés par point-virgule (API World Bank)
        countries_str = ';'.join(country_codes)

        # URL: /v2/country/indicator/{indicator}?country=CN;US;AU...
        url = f"{self.base_url}/country/indicator/{indicator}"

        params = self.default_params.copy()
        params['country'] = countries_str  # Ajouter les pays comme query param
        params['per_page'] = 100  # Récupérer assez de données historiques

        self.logger.info(f"[WB-BATCH] Pays: {len(country_codes)} - Indicateur: {indicator}")

        for attempt in range(self.max_retries):
            try:
                self._apply_rate_limit()

                response = self.session.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()
                json_data = response.json()

                # Vérifier erreur API
                if isinstance(json_data, list) and len(json_data) == 1:
                    if isinstance(json_data[0], dict) and 'message' in json_data[0]:
                        error = json_data[0]['message'][0] if isinstance(json_data[0]['message'], list) else json_data[0]['message']
                        raise WorldBankAPIError(error.get('value', 'Unknown error'))

                # Format: [metadata, data]
                if isinstance(json_data, list) and len(json_data) >= 2:
                    data_list = json_data[1]
                else:
                    self.logger.warning(f"[WB-BATCH] Réponse inattendue: {type(json_data)}")
                    return {}

                # Organiser par pays: {country_code: valeur_la_plus_récente}
                result = {}
                for entry in data_list:
                    if entry.get('value') is None:
                        continue
                    country = entry.get('country', {}).get('id')
                    if country:
                        # Stocker seulement la plus récente (déjà triée par date desc d'après fetch_indicators)
                        if country not in result:  # la première est la plus récente
                            result[country] = float(entry['value'])

                self.logger.info(f"[WB-BATCH] Succès: {len(result)}/{len(country_codes)} pays avec données")
                return result

            except Exception as e:
                self.logger.warning(f"[WB-BATCH] Tentative {attempt+1}/{self.max_retries} échouée: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(2 ** attempt)  # backoff exponentiel
                else:
                    self.logger.error(f"[WB-BATCH] Échec final après {self.max_retries} tentatives")
                    return {}

    # ========================================================================
    # MÉTHODE INTERNE : Fetch Single Indicator
    # ========================================================================

    def _fetch_single_indicator(self, country_code: str,
                                indicator_code: str) -> List[Dict[str, Any]]:
        """
        Récupère un seul indicateur pour un pays
        Gère les retries en cas d'échec

        Args:
            country_code: Code ISO du pays
            indicator_code: Code de l'indicateur (ex: 'NY.GDP.MKTP.CD')

        Returns:
            Liste de données (historique si disponible)
        """
        # URL format: /v2/country/{code}/indicator/{indicator}
        url = f"{self.base_url}/country/{country_code}/indicator/{indicator_code}"

        # Paramètres: on récupère les 5 dernières années pour avoir la plus récente
        params = self.default_params.copy()
        params['per_page'] = 5  # Limiter à 5 résultats

        # Tentatives avec retry
        for attempt in range(self.max_retries):
            try:
                self.logger.debug(f"Requête {url} (tentative {attempt + 1}/{self.max_retries})")

                self._apply_rate_limit()

                response = self.session.get(
                    url,
                    params=params,
                    timeout=self.timeout
                )

                # Vérifier le status
                response.raise_for_status()

                # Parser la réponse JSON
                json_data = response.json()

                # DEBUG: Afficher le format de réponse
                self.logger.debug(f"Type réponse: {type(json_data)}")
                if isinstance(json_data, list):
                    self.logger.debug(f"Longueur liste: {len(json_data)}")

                # CAS 1: Erreur API (message d'erreur)
                if isinstance(json_data, list) and len(json_data) == 1:
                    if isinstance(json_data[0], dict) and 'message' in json_data[0]:
                        error_messages = json_data[0]['message']
                        if isinstance(error_messages, list) and len(error_messages) > 0:
                            error = error_messages[0]
                            err_val = error.get('value', 'Unknown error')
                            # Erreur "parameter value is not valid" souvent temporaire chez WB → retry
                            if 'not valid' in str(err_val).lower() and attempt < self.max_retries - 1:
                                self.logger.warning(f"Erreur API temporaire pour {country_code}/{indicator_code}: {err_val} — retry {attempt + 1}")
                                time.sleep(self.RETRY_DELAY if hasattr(self, 'RETRY_DELAY') else 2)
                                continue
                            self.logger.error(f"Erreur API pour {country_code}/{indicator_code}: {err_val}")
                            return []

                # CAS 2: Format standard [metadata, data]
                if isinstance(json_data, list) and len(json_data) >= 2:
                    metadata = json_data[0]
                    data = json_data[1]

                    # Vérifier si data est une liste non-vide
                    if isinstance(data, list) and len(data) > 0:
                        # Filtrer les valeurs null et trier par date (plus récent d'abord)
                        valid_data = [d for d in data if d.get('value') is not None]

                        if valid_data:
                            # Trier par année (plus récent en premier)
                            valid_data.sort(key=lambda x: int(x.get('date', 0)), reverse=True)

                            # Retourner seulement la valeur la plus récente
                            self.logger.debug(f"✓ Donnée trouvée: {valid_data[0].get('date')} = {valid_data[0].get('value')}")
                            return [valid_data[0]]  # Retourner seulement la plus récente
                        else:
                            self.logger.warning(f"Toutes les valeurs sont null pour {indicator_code}")
                            return []

                    # Si data est None ou vide
                    elif data is None or (isinstance(data, list) and len(data) == 0):
                        self.logger.warning(f"Liste de données vide pour {indicator_code} ({country_code})")

                        # Vérifier le message d'erreur dans metadata
                        if isinstance(metadata, dict):
                            page = metadata.get('page', 0)
                            total = metadata.get('total', 0)
                            self.logger.debug(f"Metadata: page={page}, total={total}")

                            if total == 0:
                                self.logger.warning(f"Indicateur {indicator_code} non disponible pour {country_code}")

                        return []

                    else:
                        self.logger.error(f"Format data invalide: {type(data)}")
                        return []

                # CAS 3: Format dictionnaire d'erreur
                elif isinstance(json_data, dict):
                    if 'message' in json_data:
                        self.logger.error(f"Erreur API: {json_data['message']}")
                    else:
                        self.logger.error(f"Réponse dict inattendue: {json_data}")
                    return []

                # CAS 4: Format inconnu
                else:
                    self.logger.error(f"Format réponse inconnu pour {indicator_code}: {type(json_data)}")
                    self.logger.debug(f"Contenu: {str(json_data)[:200]}")
                    return []

            except requests.Timeout:
                self.logger.warning(f"⏱ Timeout tentative {attempt + 1} pour {indicator_code}")
                if attempt < self.max_retries - 1:
                    time.sleep(1 * (attempt + 1))  # Backoff exponentiel
                    continue
                else:
                    self.logger.error(f"[ERROR] Timeout définitif pour {indicator_code}")
                    return []

            except requests.HTTPError as e:
                if e.response.status_code == 404:
                    self.logger.warning(f"[WARN] Indicateur {indicator_code} non disponible pour {country_code}")
                    return []
                else:
                    self.logger.error(f"[ERROR] Erreur HTTP {e.response.status_code}: {e}")
                    if attempt < self.max_retries - 1:
                        time.sleep(1)
                        continue
                    return []

            except requests.RequestException as e:
                self.logger.error(f"[ERROR] Erreur réseau: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(1)
                    continue
                return []

            except Exception as e:
                self.logger.error(f"[ERROR] Erreur inattendue: {e}")
                return []

        return []

    # ========================================================================
    # MÉTHODES UTILITAIRES
    # ========================================================================

    def fetch_country_info(self, country_code: str) -> Optional[Dict[str, Any]]:
        """
        Récupère les informations générales d'un pays

        Args:
            country_code: Code ISO du pays

        Returns:
            Dict avec nom, région, niveau de revenu, etc.
        """
        url = f"{self.base_url}/country/{country_code}"

        try:
            self._apply_rate_limit()

            response = self.session.get(
                url,
                params={'format': 'json'},
                timeout=self.timeout
            )
            response.raise_for_status()

            json_data = response.json()
            if isinstance(json_data, list) and len(json_data) >= 2:
                country_info = json_data[1]
                if country_info and len(country_info) > 0:
                    return country_info[0]

            return None

        except Exception as e:
            self.logger.error(f"Erreur récupération info pays {country_code}: {e}")
            return None

    def get_latest_value(self, data: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Extrait la valeur la plus récente d'une liste de données historiques

        Args:
            data: Liste de données World Bank avec dates

        Returns:
            Dict avec la valeur la plus récente
        """
        if not data:
            return None

        # Trier par date (plus récent en premier)
        sorted_data = sorted(
            data,
            key=lambda x: int(x.get('date', 0)),
            reverse=True
        )

        # Trouver la première valeur non-null
        for item in sorted_data:
            if item.get('value') is not None:
                return item

        return None

    def get_available_indicators(self) -> List[str]:
        """
        Retourne la liste des indicateurs configurés

        Returns:
            Liste des codes d'indicateurs disponibles
        """
        return list(WORLD_BANK_INDICATORS.values())

    def get_indicator_name(self, indicator_code: str) -> str:
        """
        Retourne le nom lisible d'un indicateur

        Args:
            indicator_code: Code de l'indicateur (ex: 'NY.GDP.MKTP.CD')

        Returns:
            Nom lisible (ex: 'PIB')
        """
        for name, code in WORLD_BANK_INDICATORS.items():
            if code == indicator_code:
                return name.replace('_', ' ').title()
        return indicator_code

    def get_indicator(self, country_code: str, indicator_code: str,
                     start_year: Optional[int] = None,
                     end_year: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """
        Méthode de compatibilité pour anciens codes utilisant get_indicator

        Args:
            country_code: Code ISO du pays
            indicator_code: Code de l'indicateur
            start_year: Année de début (ignoré, on récupère la plus récente)
            end_year: Année de fin (ignoré, on récupère la plus récente)

        Returns:
            Dict au format {'data': [{'value': ..., 'date': ...}]}
            ou None si aucune donnée
        """
        try:
            # Utiliser fetch_indicators pour récupérer la donnée
            data = self.fetch_indicators(country_code, [indicator_code])

            if data and len(data) > 0:
                # Convertir au format attendu par l'ancien code
                return {
                    'data': data,
                    'success': True
                }
            else:
                return None

        except Exception as e:
            self.logger.error(f"[get_indicator] Erreur pour {country_code}/{indicator_code}: {e}")
            return None

    def debug_single_request(self, country_code: str, indicator_code: str):
        """
        Méthode de debug pour examiner une requête spécifique
        Affiche tous les détails de la réponse

        Args:
            country_code: Code ISO du pays
            indicator_code: Code de l'indicateur
        """
        url = f"{self.base_url}/country/{country_code}/indicator/{indicator_code}"

        # Paramètres simplifiés (sans date)
        params = {'format': 'json', 'per_page': 5}

        print("\n" + "="*70)
        print("[SEARCH] DEBUG - Requête World Bank")
        print("="*70)
        print(f"URL: {url}")
        print(f"Params: {params}")
        print()

        try:
            self._apply_rate_limit()

            response = self.session.get(url, params=params, timeout=self.timeout)

            print(f"Status Code: {response.status_code}")
            print(f"Content-Type: {response.headers.get('Content-Type')}")
            print(f"Content-Length: {response.headers.get('Content-Length')}")
            print()

            if response.status_code == 200:
                json_data = response.json()

                print("📦 Structure de la réponse:")
                print(f"   Type: {type(json_data)}")

                if isinstance(json_data, list):
                    print(f"   Longueur: {len(json_data)}")

                    for i, item in enumerate(json_data):
                        print(f"\n   [{i}] Type: {type(item)}")

                        if isinstance(item, dict):
                            print(f"        Clés: {list(item.keys())[:10]}")

                            # Vérifier si c'est une erreur
                            if 'message' in item:
                                print(f"        [WARN] Message d'erreur détecté:")
                                print(f"           {item['message']}")

                            # Afficher metadata
                            if i == 0 and 'page' in item:
                                print(f"        Page: {item.get('page')}")
                                print(f"        Total: {item.get('total')}")
                                print(f"        Per_page: {item.get('per_page')}")

                        elif isinstance(item, list):
                            print(f"        Longueur: {len(item)}")
                            if len(item) > 0:
                                print(f"        Premier élément: {str(item[0])[:150]}")

                                # Afficher les années disponibles
                                if all(isinstance(x, dict) for x in item[:3]):
                                    years = [x.get('date') for x in item[:3] if x.get('date')]
                                    if years:
                                        print(f"        Années: {', '.join(years)}")

                print("\n📄 Réponse JSON complète (extrait):")
                print("-" * 70)
                import json
                formatted = json.dumps(json_data, indent=2, ensure_ascii=False)
                print(formatted[:1500])
                if len(formatted) > 1500:
                    print("...")
                print("-" * 70)
            else:
                print(f"[ERROR] Erreur HTTP: {response.status_code}")
                print(f"   Réponse: {response.text[:500]}")

        except Exception as e:
            print(f"[ERROR] Exception: {e}")
            import traceback
            traceback.print_exc()

        print("="*70 + "\n")
