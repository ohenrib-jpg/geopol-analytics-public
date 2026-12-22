"""
Connecteur OpenSanctions - API de recherche et matching d'entités sanctionnées
https://www.opensanctions.org/docs/api/

Datasets disponibles:
- default: Dataset complet OpenSanctions
- sanctions: Toutes les listes de sanctions
- peps: Personnes politiquement exposées
- crime: Entités criminelles (mafias, trafiquants, etc.)
- us_ofac_sdn: Liste OFAC américaine
- eu_fsf: Sanctions européennes
- un_sc_sanctions: Sanctions ONU
- ru_rupep: PEPs russes
"""

import sys
if sys.platform == 'win32':
    import codecs
    if hasattr(sys.stdout, 'buffer') and not isinstance(sys.stdout, codecs.StreamWriter):
        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'ignore')
    if hasattr(sys.stderr, 'buffer') and not isinstance(sys.stderr, codecs.StreamWriter):
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'ignore')

import requests
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import os
from collections import defaultdict

logger = logging.getLogger(__name__)

# ── Intégration QuotaBudgetTracker ───────────────────────────────────────────
try:
    from Flask.lib.quota_tracker import quota_tracker as _quota_tracker
    _QUOTA_AVAILABLE = True
except ImportError:
    _quota_tracker = None  # type: ignore
    _QUOTA_AVAILABLE = False

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method
    CACHE_ENABLED = True
    logger.debug("[OpenSanctions] Cache intelligent active")
except ImportError as e:
    logger.warning(f"[OpenSanctions] Cache non disponible: {e}")
    CACHE_ENABLED = False
    def cached_connector_method(*args, **kwargs):
        def decorator(func):
            return func
        return decorator


class OpenSanctionsConnector:
    """
    Connecteur pour l'API OpenSanctions
    Recherche et matching d'entités sanctionnées, PEPs, criminels

    Mode offline : quand OPENSANCTIONS_API_KEY est absente, le résumé et les cibles par pays viennent des données
    publiques d'OpenSanctions (instantané quotidien, `opensanctions_public`) ; la recherche et les PEPs restent
    indisponibles et le disent.
    """

    BASE_URL = "https://api.opensanctions.org"

    # Bulk download URLs (gratuit, pas de cle API requise)
    BULK_BASE_URL = "https://data.opensanctions.org/datasets/latest"
    BULK_DATASETS = {
        'crime': f"{BULK_BASE_URL}/crime/targets.nested.json",
        'interpol_red_notices': f"{BULK_BASE_URL}/crime/targets.nested.json",  # fusionne dans crime
        'sanctions': f"{BULK_BASE_URL}/sanctions/targets.nested.json",
    }

    # Datasets disponibles
    DATASETS = {
        'default': 'Dataset complet OpenSanctions',
        'sanctions': 'Toutes les sanctions',
        'peps': 'Personnes politiquement exposees',
        'crime': 'Entites criminelles (mafias, cartels, trafiquants)',
        'us_ofac_sdn': 'OFAC SDN (USA)',
        'eu_fsf': 'Sanctions UE',
        'un_sc_sanctions': 'Sanctions ONU',
        'ru_rupep': 'PEPs russes',
        'ua_nazk_sanctions': 'Sanctions Ukraine',
        'gb_hmt_sanctions': 'Sanctions UK',
        'ch_seco_sanctions': 'Sanctions Suisse',
        'interpol_red_notices': 'Interpol notices rouges (fugitifs recherches)'
    }

    # Schemas d'entites
    ENTITY_SCHEMAS = {
        'Person': 'Personne physique',
        'Company': 'Entreprise',
        'Organization': 'Organisation',
        'LegalEntity': 'Entite legale',
        'Vessel': 'Navire',
        'Aircraft': 'Aeronef',
        'CryptoWallet': 'Portefeuille crypto'
    }

    # Mapping pays -> code ISO
    COUNTRY_CODES = {
        'Russia': 'RU', 'China': 'CN', 'Iran': 'IR', 'North Korea': 'KP',
        'Syria': 'SY', 'Venezuela': 'VE', 'Belarus': 'BY', 'Myanmar': 'MM',
        'Afghanistan': 'AF', 'Cuba': 'CU', 'Libya': 'LY', 'Sudan': 'SD',
        'Iraq': 'IQ', 'Yemen': 'YE', 'Somalia': 'SO', 'Mali': 'ML',
        'France': 'FR', 'Germany': 'DE', 'Italy': 'IT', 'Spain': 'ES',
        'United States': 'US', 'United Kingdom': 'GB', 'Japan': 'JP'
    }

    # Données de référence pour le mode offline : autorités (parmi les cinq ci-dessous)
    # qui maintiennent un régime de sanctions visant l'État, son gouvernement (y compris
    # de fait) ou son économie. Vérifié le 10/10/2026 sur les listes officielles et leurs
    # synthèses (OFAC, Conseil de l'UE, GOV.UK, comités du Conseil de sécurité, SECO).
    # Base du score « sanctions » du risque pays de l'Investo-Meter (20 points par autorité) :
    # Flask/modules/investo_meter/service.py garde une copie des effectifs, testée identique.
    SANCTION_AUTHORITIES = ('US OFAC SDN', 'EU FSF', 'UK HMT', 'UN SC', 'CH SECO')
    OFFLINE_SANCTIONED_COUNTRIES = {
        # Pas de régime de l'ONU (veto russe) ; l'ancienne table comptait l'ONU
        'RU': {'name': 'Russia', 'sanctions_regimes': ['US OFAC SDN', 'EU FSF', 'UK HMT', 'CH SECO']},
        # Sanctions de l'ONU rétablies le 27/09/2025 (« snapback » ; contesté par la Russie et la Chine)
        'IR': {'name': 'Iran', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'KP': {'name': 'North Korea', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        # Programme pays américain clos en 2025 (restent des listes visant le réseau Assad) ;
        # UE, Royaume-Uni et Suisse gardent un régime allégé (embargo sur les armes, listes)
        'SY': {'name': 'Syria', 'sanctions_regimes': ['EU FSF', 'UK HMT', 'CH SECO']},
        'BY': {'name': 'Belarus', 'sanctions_regimes': ['US OFAC SDN', 'EU FSF', 'UK HMT', 'CH SECO']},
        # Assouplissements américains par licences générales en 2026, programme maintenu
        'VE': {'name': 'Venezuela', 'sanctions_regimes': ['US OFAC SDN', 'EU FSF', 'UK HMT', 'CH SECO']},
        'CU': {'name': 'Cuba', 'sanctions_regimes': ['US OFAC SDN']},
        'LY': {'name': 'Libya', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'SD': {'name': 'Sudan', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'MM': {'name': 'Myanmar', 'sanctions_regimes': ['US OFAC SDN', 'EU FSF', 'UK HMT', 'CH SECO']},
        # Talibans (gouvernement de fait) : régime 1988 de l'ONU et ses transpositions
        'AF': {'name': 'Afghanistan', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'IQ': {'name': 'Iraq', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'YE': {'name': 'Yemen', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        'SO': {'name': 'Somalia', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        # Régime de l'ONU levé en août 2023, mesures suisses abrogées
        'ML': {'name': 'Mali', 'sanctions_regimes': ['US OFAC SDN', 'EU FSF', 'UK HMT']},
        'CD': {'name': 'DR Congo', 'sanctions_regimes': list(SANCTION_AUTHORITIES)},
        # Programmes américains seuls : interdiction d'investir dans les sociétés du
        # complexe militaro-industriel chinois (liste NS-CMIC) ; sanctions liées à Hong Kong
        'CN': {'name': 'China', 'sanctions_regimes': ['US OFAC SDN']},
        'HK': {'name': 'Hong Kong', 'sanctions_regimes': ['US OFAC SDN']},
    }

    def __init__(self, api_key: str = None):
        """
        Initialise le connecteur OpenSanctions

        Args:
            api_key: Cle API OpenSanctions (optionnelle pour usage limite)
        """
        self.api_key = api_key or os.getenv('OPENSANCTIONS_API_KEY')
        self.offline_mode = not bool(self.api_key)

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

        if self.api_key:
            self.session.headers['Authorization'] = f'ApiKey {self.api_key}'
            logger.info("[OK] OpenSanctions Connector initialise avec cle API")
        else:
            logger.info("[INFO] OpenSanctions en mode offline (pas de cle API - donnees statiques)")

        self.timeout = 30
        self._cache = {}
        self._cache_ttl = 3600  # 1 heure (base ; peut etre multiplie par adaptive_ttl)
        self._bulk_cache = {}  # Cache memoire pour lectures rapides
        self._bulk_cache_ts = {}
        self._bulk_cache_ttl = 21600  # 6 heures en memoire

        # Repertoire local pour bulk datasets (telecharges mensuellement)
        self._bulk_dir = os.path.join(os.path.dirname(__file__), 'bulk_data')
        os.makedirs(self._bulk_dir, exist_ok=True)

    @property
    def _effective_ttl(self) -> int:
        """TTL adaptatif basé sur le budget restant."""
        if _QUOTA_AVAILABLE and _quota_tracker:
            return int(self._cache_ttl * _quota_tracker.adaptive_ttl_multiplier('opensanctions'))
        return self._cache_ttl

    def _make_request(self, endpoint: str, method: str = 'GET',
                      params: Dict = None, json_data: Dict = None) -> Optional[Dict]:
        """
        Effectue une requete a l'API OpenSanctions.

        Vérifie le budget quota avant chaque appel réseau (non-bloquant).
        Enregistre la consommation après chaque succès.
        """
        # ── Vérification quota (non-bloquante) ────────────────────────────────
        if _QUOTA_AVAILABLE and _quota_tracker and not self.offline_mode:
            if not _quota_tracker.can_request('opensanctions'):
                logger.warning(
                    '[OpenSanctions] Budget mensuel épuisé — requête bloquée, '
                    'basculement sur données offline/cache. '
                    'TTL actuel ×%.1f',
                    _quota_tracker.adaptive_ttl_multiplier('opensanctions')
                )
                return None

        url = f"{self.BASE_URL}{endpoint}"

        try:
            logger.debug(f"[OpenSanctions] {method} {endpoint}")

            if method == 'GET':
                response = self.session.get(url, params=params, timeout=self.timeout)
            else:
                response = self.session.post(url, params=params, json=json_data, timeout=self.timeout)

            response.raise_for_status()
            data = response.json()

            # ── Enregistrer la consommation ────────────────────────────────────
            if _QUOTA_AVAILABLE and _quota_tracker:
                _quota_tracker.record_request('opensanctions')

            return data

        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 402:
                # Free tier dépassé côté serveur — mettre à jour quota local
                logger.warning('[OpenSanctions] 402 Payment Required — quota serveur épuisé')
                if _QUOTA_AVAILABLE and _quota_tracker:
                    # Marquer le budget comme saturé en forçant le compteur
                    _quota_tracker.record_request('opensanctions', cost=999)
            elif e.response.status_code == 429:
                logger.warning('[OpenSanctions] Rate limit atteint — reessayer plus tard')
            else:
                logger.error(f'[OpenSanctions] HTTP error: {e}')
            return None
        except Exception as e:
            logger.error(f'[OpenSanctions] Erreur: {e}')
            return None

    def get_quota_status(self) -> Dict[str, Any]:
        """Retourne l'état du quota mensuel pour monitoring."""
        if _QUOTA_AVAILABLE and _quota_tracker:
            return _quota_tracker.get_status('opensanctions')
        return {
            'connector': 'opensanctions',
            'quota_tracking': False,
            'offline_mode': self.offline_mode,
        }

    @cached_connector_method(ttl_seconds=3600, cache_type='opensanctions')
    def get_catalog(self) -> Dict[str, Any]:
        """
        Recupere le catalogue des datasets disponibles
        """
        if self.offline_mode:
            datasets = [{'name': k, 'title': v} for k, v in self.DATASETS.items()]
            return {
                'success': True,
                'datasets': datasets,
                'count': len(datasets),
                'offline': True
            }

        try:
            data = self._make_request('/catalog')
            if data:
                datasets = data.get('datasets', [])
                logger.info(f"[OK] OpenSanctions: {len(datasets)} datasets disponibles")
                return {
                    'success': True,
                    'datasets': datasets,
                    'count': len(datasets)
                }
            return {'success': False, 'error': 'Pas de reponse'}
        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur catalog: {e}")
            return {'success': False, 'error': str(e)}

    @cached_connector_method(ttl_seconds=1800, cache_type='opensanctions')
    def search_entities(self, query: str, dataset: str = 'default',
                        schema: str = None, countries: List[str] = None,
                        limit: int = 50) -> Dict[str, Any]:
        """
        Recherche d'entites par texte

        Args:
            query: Terme de recherche
            dataset: Dataset a utiliser (default, sanctions, peps, crime, etc.)
            schema: Type d'entite (Person, Company, etc.)
            countries: Liste de codes pays ISO
            limit: Nombre max de resultats
        """
        if self.offline_mode:
            return {
                'success': True,
                'query': query,
                'dataset': dataset,
                'total': 0,
                'results': [],
                'offline': True,
                'message': 'Recherche non disponible en mode offline. Configurer OPENSANCTIONS_API_KEY.'
            }

        try:
            params = {
                'q': query,
                'limit': min(limit, 500)
            }

            if schema:
                params['schema'] = schema
            if countries:
                params['countries'] = ','.join(countries)

            endpoint = f'/search/{dataset}'
            data = self._make_request(endpoint, params=params)

            if data:
                results = data.get('results', [])
                logger.info(f"[OK] OpenSanctions search '{query}': {len(results)} resultats")

                # Formater les resultats
                formatted = []
                for entity in results:
                    formatted.append(self._format_entity(entity))

                return {
                    'success': True,
                    'query': query,
                    'dataset': dataset,
                    'total': data.get('total', len(results)),
                    'results': formatted,
                    'facets': data.get('facets', {})
                }

            return {'success': False, 'error': 'Pas de reponse', 'results': []}

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur search: {e}")
            return {'success': False, 'error': str(e), 'results': []}

    def match_entity(self, name: str, dataset: str = 'default',
                     schema: str = 'Person', birth_date: str = None,
                     nationality: str = None, threshold: float = 0.7) -> Dict[str, Any]:
        """
        Matching d'entite avec score de similarite
        Utile pour le screening KYC/AML

        Args:
            name: Nom de l'entite
            dataset: Dataset (default, sanctions, peps, crime)
            schema: Type (Person, Company, Organization)
            birth_date: Date de naissance (YYYY-MM-DD)
            nationality: Code pays
            threshold: Seuil de matching (0.0-1.0)
        """
        try:
            # Construire la requete de matching
            query = {
                'schema': schema,
                'properties': {
                    'name': [name]
                }
            }

            if birth_date:
                query['properties']['birthDate'] = [birth_date]
            if nationality:
                query['properties']['nationality'] = [nationality]

            endpoint = f'/match/{dataset}'
            params = {
                'threshold': threshold,
                'limit': 10
            }

            data = self._make_request(endpoint, method='POST',
                                      params=params,
                                      json_data={'queries': {'q1': query}})

            if data and 'responses' in data:
                response = data['responses'].get('q1', {})
                results = response.get('results', [])

                logger.info(f"[OK] OpenSanctions match '{name}': {len(results)} correspondances")

                # Formater les resultats
                matches = []
                for match in results:
                    matches.append({
                        'score': match.get('score', 0),
                        'entity': self._format_entity(match)
                    })

                # Determiner si c'est un hit
                is_hit = len(matches) > 0 and matches[0]['score'] >= threshold

                return {
                    'success': True,
                    'query_name': name,
                    'dataset': dataset,
                    'is_hit': is_hit,
                    'match_count': len(matches),
                    'matches': matches,
                    'threshold': threshold
                }

            return {
                'success': True,
                'query_name': name,
                'is_hit': False,
                'match_count': 0,
                'matches': []
            }

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur match: {e}")
            return {'success': False, 'error': str(e), 'is_hit': False, 'matches': []}

    def get_entity(self, entity_id: str) -> Dict[str, Any]:
        """
        Recupere les details d'une entite specifique

        Args:
            entity_id: ID unique de l'entite
        """
        try:
            data = self._make_request(f'/entities/{entity_id}')

            if data:
                formatted = self._format_entity(data)
                logger.info(f"[OK] OpenSanctions entity {entity_id}")
                return {
                    'success': True,
                    'entity': formatted,
                    'raw': data
                }

            return {'success': False, 'error': 'Entite non trouvee'}

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur get_entity: {e}")
            return {'success': False, 'error': str(e)}

    def _get_bulk_path(self, dataset_name: str) -> str:
        """Chemin du fichier bulk local pour un dataset."""
        # interpol_red_notices et crime partagent le meme fichier
        file_key = 'crime' if dataset_name == 'interpol_red_notices' else dataset_name
        return os.path.join(self._bulk_dir, f'{file_key}.jsonl')

    def _bulk_file_age_days(self, dataset_name: str) -> float:
        """Age du fichier bulk en jours, ou inf si absent."""
        path = self._get_bulk_path(dataset_name)
        if not os.path.exists(path):
            return float('inf')
        mtime = os.path.getmtime(path)
        return (datetime.now().timestamp() - mtime) / 86400

    def download_bulk_dataset(self, dataset_name: str) -> Dict[str, Any]:
        """
        Telecharge un dataset OpenSanctions complet sur disque.
        Appele mensuellement par Beat ou manuellement.
        """
        if dataset_name not in self.BULK_DATASETS:
            return {'success': False, 'error': f'Dataset inconnu: {dataset_name}'}

        url = self.BULK_DATASETS[dataset_name]
        path = self._get_bulk_path(dataset_name)
        tmp_path = path + '.tmp'

        try:
            logger.info(f"[OpenSanctions] Telechargement {dataset_name} -> {path}")
            resp = requests.get(url, timeout=300, stream=True, headers={
                'User-Agent': 'GEOPOL-Analytics/1.0',
                'Accept': 'application/json'
            })
            resp.raise_for_status()

            total_bytes = 0
            with open(tmp_path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    f.write(chunk)
                    total_bytes += len(chunk)

            # Remplacement atomique
            if os.path.exists(path):
                os.remove(path)
            os.rename(tmp_path, path)

            # Compter les entites
            count = 0
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    if line.strip():
                        count += 1

            # Invalider le cache memoire
            self._bulk_cache.pop(dataset_name, None)
            self._bulk_cache_ts.pop(dataset_name, None)

            mb = round(total_bytes / 1048576, 1)
            logger.info(f"[OK] Bulk {dataset_name}: {count} entites, {mb} Mo")
            return {'success': True, 'entities': count, 'size_mb': mb, 'path': path}

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur download {dataset_name}: {e}")
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            return {'success': False, 'error': str(e)}

    def download_all_bulk(self) -> Dict[str, Any]:
        """Telecharge le dataset bulk « crime » (Beat mensuel). Le jeu « sanctions » (targets.nested.json, 480 Mo le
        20/12/2026) n'était lu par aucun code : il est remplacé par l'instantané public quotidien (opensanctions_public)."""
        results = {}
        for ds in ['crime']:
            results[ds] = self.download_bulk_dataset(ds)
        return results

    def _fetch_bulk_dataset(self, dataset_name: str, limit: int = 500) -> List[Dict]:
        """
        Lit un dataset depuis le fichier local (rapide).
        Si le fichier n'existe pas ou est trop vieux (>35j), telecharge d'abord.
        """
        if dataset_name not in self.BULK_DATASETS:
            logger.warning(f"[OpenSanctions] Dataset bulk inconnu: {dataset_name}")
            return []

        # Cache memoire (6h)
        now = datetime.now()
        if dataset_name in self._bulk_cache:
            ts = self._bulk_cache_ts.get(dataset_name)
            if ts and (now - ts).total_seconds() < self._bulk_cache_ttl:
                return self._bulk_cache[dataset_name][:limit]

        # Auto-download si fichier absent ou > 35 jours
        if self._bulk_file_age_days(dataset_name) > 35:
            self.download_bulk_dataset(dataset_name)

        path = self._get_bulk_path(dataset_name)
        if not os.path.exists(path):
            logger.warning(f"[OpenSanctions] Fichier bulk absent: {path}")
            return []

        import json
        entities = []
        try:
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        entities.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue

            logger.info(f"[OK] Bulk {dataset_name}: {len(entities)} entites (local)")

            # Cache memoire
            self._bulk_cache[dataset_name] = entities
            self._bulk_cache_ts[dataset_name] = now

            return entities[:limit]

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur lecture {path}: {e}")
            return []

    @cached_connector_method(ttl_seconds=1800, cache_type='opensanctions')
    def get_crime_entities(self, countries: List[str] = None,
                           limit: int = 100) -> Dict[str, Any]:
        """
        Recupere les entites criminelles (mafias, cartels, trafiquants)

        Args:
            countries: Filtrer par pays (codes ISO)
            limit: Nombre max
        """
        try:
            results = []

            if not self.offline_mode:
                # Mode API
                params = {'limit': min(limit, 500)}
                if countries:
                    params['countries'] = ','.join(countries)
                data = self._make_request('/search/crime', params=params)
                if data:
                    results = data.get('results', [])

            # Fallback ou mode offline : bulk download (gratuit)
            if not results:
                raw_entities = self._fetch_bulk_dataset('crime', limit=limit * 2)
                results = raw_entities

            logger.info(f"[OK] OpenSanctions crime: {len(results)} entites")

            # Filtrer par pays si demande
            formatted = []
            by_country = defaultdict(list)

            for entity in results:
                fmt = self._format_entity(entity)

                # Filtre pays
                if countries:
                    entity_countries = [c.upper() for c in fmt.get('countries', [])]
                    if not any(c.upper() in entity_countries for c in countries):
                        continue

                formatted.append(fmt)
                for country in fmt.get('countries', []):
                    by_country[country].append(fmt)

                if len(formatted) >= limit:
                    break

            return {
                'success': True,
                'total': len(formatted),
                'entities': formatted,
                'by_country': dict(by_country),
                'dataset': 'crime',
                'source': 'bulk' if self.offline_mode else 'api'
            }

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur crime: {e}")
            return {'success': False, 'error': str(e), 'entities': []}

    @cached_connector_method(ttl_seconds=1800, cache_type='opensanctions')
    def get_interpol_red_notices(self, countries: List[str] = None,
                                 limit: int = 100) -> Dict[str, Any]:
        """
        Recupere les notices rouges Interpol (fugitifs recherches).
        Utilise le bulk download gratuit.
        """
        try:
            raw_entities = self._fetch_bulk_dataset('interpol_red_notices', limit=limit * 2)

            formatted = []
            by_country = defaultdict(list)

            for entity in raw_entities:
                fmt = self._format_entity(entity)

                if countries:
                    entity_countries = [c.upper() for c in fmt.get('countries', [])]
                    if not any(c.upper() in entity_countries for c in countries):
                        continue

                formatted.append(fmt)
                for country in fmt.get('countries', []):
                    by_country[country].append(fmt)

                if len(formatted) >= limit:
                    break

            logger.info(f"[OK] Interpol Red Notices: {len(formatted)} fugitifs")

            return {
                'success': True,
                'total': len(formatted),
                'entities': formatted,
                'by_country': dict(by_country),
                'dataset': 'interpol_red_notices',
                'source': 'bulk'
            }

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur Interpol: {e}")
            return {'success': False, 'error': str(e), 'entities': []}

    @cached_connector_method(ttl_seconds=1800, cache_type='opensanctions')
    def get_sanctions_by_country(self, country_code: str,
                                  limit: int = 100) -> Dict[str, Any]:
        """
        Recupere les entites sanctionnees pour un pays

        Args:
            country_code: Code ISO pays (RU, CN, IR, etc.)
            limit: Nombre max
        """
        if self.offline_mode:
            # Sans clé : données publiques d'OpenSanctions (instantané quotidien). Avant le lot 8 (20/12/2026) : total 0
            # et listes vides présentés comme un succès, avec une liste de régimes écrite dans le code.
            from Flask.security_governance import opensanctions_public as osp
            return {**osp.by_country(osp.load_snapshot(), country_code, limit=limit), 'offline': True}

        try:
            params = {
                'countries': country_code,
                'limit': min(limit, 500)
            }

            data = self._make_request('/search/sanctions', params=params)

            if data:
                results = data.get('results', [])
                logger.info(f"[OK] OpenSanctions {country_code}: {len(results)} sanctionnes")

                # Formater et categoriser
                persons = []
                companies = []
                others = []

                for entity in results:
                    fmt = self._format_entity(entity)
                    schema = fmt.get('schema', '')

                    if schema == 'Person':
                        persons.append(fmt)
                    elif schema in ['Company', 'Organization', 'LegalEntity']:
                        companies.append(fmt)
                    else:
                        others.append(fmt)

                return {
                    'success': True,
                    'country': country_code,
                    'total': data.get('total', len(results)),
                    'persons': persons,
                    'companies': companies,
                    'others': others,
                    'summary': {
                        'persons_count': len(persons),
                        'companies_count': len(companies),
                        'others_count': len(others)
                    }
                }

            return {'success': False, 'error': 'Pas de reponse'}

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur sanctions country: {e}")
            return {'success': False, 'error': str(e)}

    @cached_connector_method(ttl_seconds=1800, cache_type='opensanctions')
    def get_peps_by_country(self, country_code: str,
                            limit: int = 100) -> Dict[str, Any]:
        """
        Recupere les Personnes Politiquement Exposees (PEPs) pour un pays

        Args:
            country_code: Code ISO pays
            limit: Nombre max
        """
        if self.offline_mode:
            return {
                'success': True,
                'country': country_code.upper(),
                'total': 0,
                'peps': [],
                'by_position': {},
                'offline': True,
                'message': 'Données PEPs non disponibles en mode offline. Configurer OPENSANCTIONS_API_KEY.'
            }

        try:
            params = {
                'countries': country_code,
                'limit': min(limit, 500)
            }

            data = self._make_request('/search/peps', params=params)

            if data:
                results = data.get('results', [])
                logger.info(f"[OK] OpenSanctions PEPs {country_code}: {len(results)}")

                formatted = [self._format_entity(e) for e in results]

                # Categoriser par role/position
                by_position = defaultdict(list)
                for pep in formatted:
                    position = pep.get('position', 'Unknown')
                    by_position[position].append(pep)

                return {
                    'success': True,
                    'country': country_code,
                    'total': data.get('total', len(results)),
                    'peps': formatted,
                    'by_position': dict(by_position)
                }

            return {'success': False, 'error': 'Pas de reponse'}

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur PEPs: {e}")
            return {'success': False, 'error': str(e)}

    def get_sanctions_summary(self) -> Dict[str, Any]:
        """
        Resume global des sanctions disponibles
        """
        if self.offline_mode:
            # Sans clé : statistiques publiées par OpenSanctions (cibles par pays et par programme, datées). Avant le
            # lot 8 (20/12/2026) : la liste de pays écrite dans le code, datée de l'heure de l'appel.
            from Flask.security_governance import opensanctions_public as osp
            return {**osp.summary(osp.load_snapshot()), 'offline': True}

        try:
            # Recuperer le catalogue
            catalog = self.get_catalog()

            if not catalog.get('success'):
                return catalog

            # Compter par dataset
            datasets = catalog.get('datasets', [])

            summary = {
                'success': True,
                'total_datasets': len(datasets),
                'datasets': [],
                'updated_at': datetime.now().isoformat()
            }

            # Extraire les infos de chaque dataset
            for ds in datasets:
                summary['datasets'].append({
                    'name': ds.get('name'),
                    'title': ds.get('title'),
                    'entity_count': ds.get('entity_count', 0),
                    'last_change': ds.get('last_change'),
                    'coverage': ds.get('coverage', {})
                })

            # Trier par nombre d'entites
            summary['datasets'].sort(key=lambda x: x.get('entity_count', 0), reverse=True)

            logger.info(f"[OK] OpenSanctions summary: {len(datasets)} datasets")
            return summary

        except Exception as e:
            logger.error(f"[OpenSanctions] Erreur summary: {e}")
            return {'success': False, 'error': str(e)}

    def _format_entity(self, entity: Dict) -> Dict[str, Any]:
        """
        Formate une entite OpenSanctions
        """
        props = entity.get('properties', {})

        # Extraire le nom principal
        names = props.get('name', [])
        name = names[0] if names else entity.get('caption', 'Unknown')

        # Extraire les alias
        aliases = props.get('alias', [])

        # Pays
        countries = props.get('country', [])
        nationalities = props.get('nationality', [])
        all_countries = list(set(countries + nationalities))

        # Topics (sanctions, pep, crime, etc.)
        topics = entity.get('topics', [])

        # Datasets sources
        datasets = entity.get('datasets', [])

        # Position (pour PEPs)
        positions = props.get('position', [])

        formatted = {
            'id': entity.get('id'),
            'schema': entity.get('schema'),
            'name': name,
            'caption': entity.get('caption'),
            'aliases': aliases,
            'countries': all_countries,
            'topics': topics,
            'datasets': datasets,
            'position': positions[0] if positions else None,
            'birth_date': props.get('birthDate', [None])[0],
            'death_date': props.get('deathDate', [None])[0],
            'gender': props.get('gender', [None])[0],
            'address': props.get('address', []),
            'notes': props.get('notes', []),
            'sanctions_programs': props.get('program', []),
            'first_seen': entity.get('first_seen'),
            'last_seen': entity.get('last_seen'),
            'last_change': entity.get('last_change')
        }

        # Score si disponible (pour matching)
        if 'score' in entity:
            formatted['match_score'] = entity['score']

        return formatted

    def verify_api_key(self) -> Dict[str, Any]:
        """
        Verifie si la cle API est valide
        """
        try:
            # Essayer une requete simple
            data = self._make_request('/healthz')

            return {
                'success': True,
                'api_key_configured': bool(self.api_key),
                'status': 'connected',
                'message': 'API OpenSanctions accessible'
            }
        except Exception as e:
            return {
                'success': False,
                'api_key_configured': bool(self.api_key),
                'error': str(e)
            }


def get_opensanctions_connector(api_key: str = None) -> OpenSanctionsConnector:
    """Factory pour obtenir le connecteur OpenSanctions"""
    return OpenSanctionsConnector(api_key=api_key)


__all__ = ['OpenSanctionsConnector', 'get_opensanctions_connector']
