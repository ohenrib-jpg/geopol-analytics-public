"""
Connecteur OFAC Consolidated (Specially Designated Nationals + listes sectorielles)
Source: https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/
Fichier CSV public mis à jour régulièrement — inclut SDN, SSI, et autres programmes
Aucune authentification requise (redirections S3 signées automatiques)

Format du fichier CSV:
- Name, Type, Program, List, Score, etc.
"""

import requests
import csv
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from io import StringIO
import pandas as pd

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method, SecurityCache
    CACHE_ENABLED = True
    logger.debug(f"[OFAC] Cache intelligent activé: CACHE_ENABLED={CACHE_ENABLED}")
except ImportError as e:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func  # Décorateur factice
    logger.warning(f"[OFAC] Cache intelligent désactivé: {e}")

# Import du circuit breaker
try:
    from .circuit_breaker import CircuitBreakerManager, with_circuit_breaker
    CIRCUIT_BREAKER_ENABLED = True
    logger.debug(f"[OFAC] Circuit breaker activé")
except ImportError as e:
    CIRCUIT_BREAKER_ENABLED = False
    CircuitBreakerManager = None
    with_circuit_breaker = lambda *args, **kwargs: lambda func: func
    logger.warning(f"[OFAC] Circuit breaker désactivé: {e}")


class OFACSDNConnector:
    """
    Connecteur pour la liste SDN d'OFAC (US Treasury)
    Récupère les sanctions américaines
    """

    # URLs OFAC SDN — nouveau service (migration Treasury 2026)
    # Redirige vers S3 signé automatiquement, pas d'auth requise
    _OFAC_BASE = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports"
    SDN_CSV_URL = f"{_OFAC_BASE}/SDN.CSV"
    CONSOLIDATED_LIST_URL = f"{_OFAC_BASE}/CONS_PRIM.CSV"

    # Colonnes du fichier SDN.CSV (format officiel OFAC)
    SDN_COLUMNS = [
        'ent_num', 'sdn_name', 'sdn_type', 'program', 'title',
        'call_sign', 'vess_type', 'tonnage', 'grt', 'vess_flag',
        'vess_owner', 'remarks'
    ]

    # Mapping programme OFAC → pays cible
    PROGRAM_COUNTRY_MAP = {
        'CUBA': 'Cuba', 'IRAN': 'Iran', 'SYRIA': 'Syrie', 'RUSSIA': 'Russie',
        'UKRAINE': 'Ukraine', 'BELARUS': 'Biélorussie', 'VENEZUELA': 'Venezuela',
        'NORTH KOREA': 'Corée du Nord', 'DPRK': 'Corée du Nord',
        'IRAQ': 'Irak', 'LIBYA': 'Libye', 'LEBANON': 'Liban',
        'SOMALIA': 'Somalie', 'SUDAN': 'Soudan', 'SOUTH SUDAN': 'Soudan du Sud',
        'YEMEN': 'Yémen', 'ZIMBABWE': 'Zimbabwe', 'NICARAGUA': 'Nicaragua',
        'MALI': 'Mali', 'HAITI': 'Haïti', 'BURMA': 'Myanmar',
        'MYANMAR': 'Myanmar', 'ETHIOPIA': 'Éthiopie', 'BALKANS': 'Balkans',
        'CONGO': 'RD Congo', 'CHINA': 'Chine', 'HONG KONG': 'Hong Kong',
    }

    # Labels descriptifs pour les programmes OFAC
    PROGRAM_LABELS = {
        'SDGT': 'Terrorisme international (SDGT)',
        'FTO': 'Organisation terroriste étrangère (FTO)',
        'SDNT': 'Narcotrafic (SDNT)',
        'SDNTK': 'Narcotrafic – Kingpin (SDNTK)',
        'CYBER2': 'Cybermenaces (CYBER2)',
        'NPWMD': 'Prolifération ADM (NPWMD)',
        'IFSR': 'Sanctions financières Iran (IFSR)',
        'IRGC': 'Corps des Gardiens de la Révolution (IRGC)',
        'HRIT': 'Droits humains – Technologie (HRIT)',
        'GLOMAG': 'Magnitsky mondial (GLOMAG)',
        'ELECTION': 'Ingérence électorale',
        'CAATSA': 'CAATSA (Russie/Iran/Corée du Nord)',
        'CMIC': 'Complexe militaro-industriel chinois (CMIC)',
    }

    # Configuration de timeout et retry
    DEFAULT_TIMEOUT = 60  # Nouveau service OFAC redirige vers S3 — CSV ~5MB
    MAX_RETRIES = 2
    RETRY_DELAY = 1  # secondes entre retries

    def __init__(self, timeout: int = None, max_retries: int = None):
        """
        Args:
            timeout: Timeout en secondes pour les requêtes (défaut: 60)
            max_retries: Nombre maximum de tentatives (défaut: 3)
        """
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://github.com/geopol)',
            'Accept': 'text/csv,application/json'
        })
        self.timeout = timeout or self.DEFAULT_TIMEOUT
        self.max_retries = max_retries or self.MAX_RETRIES

        # Circuit breaker avancé
        if CIRCUIT_BREAKER_ENABLED and CircuitBreakerManager:
            self.circuit_breaker = CircuitBreakerManager.get_breaker(
                name='ofac_sdn_api',
                failure_threshold=2,  # Seuil bas pour OFAC (source sensible)
                reset_timeout=900,    # 15 minutes avant réessai
                fallback_func=self._get_fallback_data
            )
        else:
            self.circuit_breaker = None

        self.data_cache = None
        self.cache_timestamp = None
        self.cache_duration = 3600  # 1 heure

    def _check_circuit_breaker(self) -> bool:
        """Vérifie si le circuit breaker est disponible"""
        if not self.circuit_breaker:
            return True  # Pas de circuit breaker = toujours disponible

        return self.circuit_breaker.is_available()

    def _get_fallback_data(self, *args, **kwargs) -> Dict[str, Any]:
        """Données de fallback quand circuit breaker ouvert"""
        logger.warning("[OFAC] Circuit breaker ouvert - utilisation données fallback")
        return {
            'success': False,
            'error': 'OFAC service temporarily unavailable - circuit breaker open',
            'timestamp': datetime.now().isoformat(),
            'sdn_entries': [],
            'fallback': True,
            'circuit_state': 'open'
        }

    def _make_request(self, url: str) -> Dict[str, Any]:
        """
        Effectue une requête avec gestion d'erreurs, retry et circuit breaker
        """
        # Si circuit breaker disponible, l'utiliser
        if self.circuit_breaker:
            return self.circuit_breaker.call(self._execute_request_with_retry, url)

        # Sinon, exécuter directement
        return self._execute_request_with_retry(url)

    def _execute_request_with_retry(self, url: str) -> Dict[str, Any]:
        """Exécute une requête avec retry logic (appelé par circuit breaker)"""
        last_error = None

        # Retry logic
        for attempt in range(self.max_retries):
            try:
                logger.info(f"[OFAC] Requête {url} (tentative {attempt + 1}/{self.max_retries})")
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()

                logger.info(f"[OFAC] Succès requête {url}")
                return {'success': True, 'text': response.text}

            except requests.exceptions.Timeout as e:
                last_error = f"Timeout après {self.timeout}s: {e}"
                logger.warning(f"[OFAC] Timeout (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except requests.exceptions.ConnectionError as e:
                last_error = f"Erreur de connexion: {e}"
                logger.warning(f"[OFAC] Erreur connexion (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except requests.exceptions.HTTPError as e:
                # Ne pas retry sur 4xx (erreur client)
                if response.status_code < 500:
                    last_error = f"Erreur HTTP {response.status_code}: {e}"
                    logger.error(f"[OFAC] Erreur HTTP {response.status_code} - pas de retry")
                    break
                last_error = f"Erreur serveur {response.status_code}: {e}"
                logger.warning(f"[OFAC] Erreur serveur (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except Exception as e:
                last_error = f"Erreur inattendue: {e}"
                logger.error(f"[OFAC] Erreur inattendue: {e}")
                break

        # Toutes les tentatives ont échoué
        logger.error(f"[OFAC] Échec après {self.max_retries} tentatives: {last_error}")
        return {'success': False, 'error': last_error}

    @cached_connector_method('ofac_sdn')
    def get_sdn_list(self, limit: int = 100, program_filter: Optional[str] = None) -> Dict[str, Any]:
        """
        Récupère la liste SDN
        Args:
            limit: Nombre max d'entrées
            program_filter: Filtrer par programme (ex: 'UKRAINE-EO14024')
        Returns:
            Dict avec résultats
        """
        try:
            # Vérifier cache (cache interne en plus du cache intelligent)
            if self._is_cache_valid():
                logger.info("[CACHE] Utilisation cache SDN interne")
                return self._filter_and_limit(self.data_cache, limit, program_filter)

            logger.info("[OFAC] Téléchargement liste Consolidated (SDN+SSI+autres)...")

            # Utiliser la liste Consolidated (SDN + SSI + autres programmes OFAC)
            result = self._make_request(self.CONSOLIDATED_LIST_URL)

            if not result.get('success'):
                return {
                    'success': False,
                    'error': result.get('error', 'Unknown error'),
                    'timestamp': datetime.now().isoformat(),
                    'sdn_entries': []
                }

            # Lire CSV avec pandas pour gérer les problèmes d'encodage
            csv_data = StringIO(result['text'])

            # Le fichier SDN.csv d'OFAC n'a PAS d'en-tête
            # Format: colonnes fixes définies dans SDN_COLUMNS
            try:
                # Essayer d'abord sans en-tête avec les colonnes définies
                df = pd.read_csv(
                    csv_data,
                    delimiter=',',
                    quotechar='"',
                    encoding='utf-8',
                    names=self.SDN_COLUMNS,
                    header=None,
                    on_bad_lines='skip'
                )
            except Exception as e1:
                logger.warning(f"[OFAC] Parsing UTF-8 échoué: {e1}, essai latin-1...")
                csv_data.seek(0)
                try:
                    df = pd.read_csv(
                        csv_data,
                        delimiter=',',
                        quotechar='"',
                        encoding='latin-1',
                        names=self.SDN_COLUMNS,
                        header=None,
                        on_bad_lines='skip'
                    )
                except Exception as e2:
                    logger.warning(f"[OFAC] Parsing latin-1 échoué: {e2}, essai avec en-tête auto...")
                    csv_data.seek(0)
                    # Dernier recours: laisser pandas détecter
                    df = pd.read_csv(csv_data, encoding='latin-1', on_bad_lines='skip')

            logger.info(f"[OK] Liste Consolidated chargée: {len(df)} entrées, colonnes: {list(df.columns)[:5]}...")

            # Formater les données
            sdn_entries = self._format_sdn_entries(df)

            # Mettre en cache
            self.data_cache = sdn_entries
            self.cache_timestamp = datetime.now()

            return self._filter_and_limit(sdn_entries, limit, program_filter)

        except requests.exceptions.RequestException as e:
            logger.error(f"[ERROR] Erreur téléchargement SDN: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat(),
                'sdn_entries': []
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur traitement SDN: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat(),
                'sdn_entries': []
            }

    @cached_connector_method('ofac_sdn')
    def get_recent_sanctions(self, days: int = 30, limit: int = 50) -> Dict[str, Any]:
        """
        Récupère les sanctions récentes (si date disponible)
        Note: Le fichier SDN ne contient pas de date d'ajout, donc on retourne toutes
        """
        try:
            result = self.get_sdn_list(limit=limit * 2)

            if not result.get('success', False):
                return result

            # Dans le cas où on n'a pas de date, on retourne les premières entrées
            sdn_entries = result.get('sdn_entries', [])[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'OFAC Consolidated',
                'recent_sanctions': sdn_entries,
                'count': len(sdn_entries),
                'query': {
                    'days': days,
                    'limit': limit
                }
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur récent sanctions: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    @cached_connector_method('ofac_sdn')
    def get_sanctions_by_country(self, country: str, limit: int = 50) -> Dict[str, Any]:
        """
        Récupère les sanctions par pays
        """
        try:
            result = self.get_sdn_list(limit=500)  # Plus pour filtrer

            if not result.get('success', False):
                return result

            country_lower = country.lower()
            country_entries = [
                entry for entry in result.get('sdn_entries', [])
                if country_lower in entry.get('addresses', '').lower() or
                   country_lower in entry.get('countries', '').lower()
            ][:limit]

            logger.info(f"[OK] {len(country_entries)} sanctions OFAC pour {country}")

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'OFAC Consolidated',
                'country': country,
                'sanctions': country_entries,
                'count': len(country_entries)
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur sanctions par pays: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    @cached_connector_method('ofac_sdn')
    def get_program_summary(self) -> Dict[str, Any]:
        """
        Récupère un résumé par programme
        """
        try:
            result = self.get_sdn_list(limit=1000)

            if not result.get('success', False):
                return result

            programs = {}
            for entry in result.get('sdn_entries', []):
                program = entry.get('program', 'UNKNOWN')
                if program not in programs:
                    programs[program] = {
                        'count': 0,
                        'types': set(),
                        'countries': set()
                    }

                programs[program]['count'] += 1
                programs[program]['types'].add(entry.get('type', 'Unknown'))

                # Extraire pays des adresses
                addresses = entry.get('addresses', '')
                if addresses:
                    for keyword, label in self.COUNTRY_MAP.items():
                        if keyword in addresses.upper():
                            programs[program]['countries'].add(label)

            # Formater pour JSON
            program_summary = []
            for program_name, data in programs.items():
                program_summary.append({
                    'program': program_name,
                    'count': data['count'],
                    'types': list(data['types'])[:5],
                    'countries': list(data['countries'])[:5]
                })

            # Trier par count décroissant
            program_summary.sort(key=lambda x: x['count'], reverse=True)

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'OFAC Consolidated',
                'programs': program_summary[:10],  # Top 10
                'total_programs': len(programs),
                'total_entries': len(result.get('sdn_entries', []))
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur programme summary: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    def _format_sdn_entries(self, df: pd.DataFrame) -> List[Dict[str, Any]]:
        """Formate les entrées SDN au format GEOPOL"""
        entries = []

        # Mapping des colonnes possibles (format OFAC vs format générique)
        column_mapping = {
            'name': ['sdn_name', 'Name', 'name', 0],  # Index 0 si pas de nom de colonne
            'type': ['sdn_type', 'Type', 'type', 2],
            'program': ['program', 'Program', 3],
            'remarks': ['remarks', 'Remarks', 11],
            'title': ['title', 'Title', 4]
        }

        def get_value(row, field):
            """Récupère une valeur en essayant différentes colonnes"""
            for col in column_mapping.get(field, [field]):
                if isinstance(col, int):
                    # Index numérique
                    try:
                        val = row.iloc[col] if col < len(row) else None
                        if pd.notna(val):
                            return str(val).strip()
                    except:
                        continue
                elif col in row.index:
                    val = row.get(col)
                    if pd.notna(val):
                        return str(val).strip()
            return ''

        for _, row in df.iterrows():
            try:
                # Extraire données basiques avec mapping flexible
                name = get_value(row, 'name')
                entry_type = get_value(row, 'type')
                program = get_value(row, 'program')
                remarks = get_value(row, 'remarks')

                # Ignorer les lignes sans nom
                if not name or name == 'nan':
                    continue

                # Nettoyer les remarks vides ("-0-" = convention OFAC pour vide)
                if remarks in ('-0-', ''):
                    remarks = ''

                # Déterminer le type via sdn_type du CSV OFAC
                entry_type_lower = entry_type.lower().strip()
                if entry_type_lower == 'individual' or entry_type_lower == '-0-individual':
                    target_type = 'individu'
                elif entry_type_lower in ('', '-0-', 'entity'):
                    target_type = 'entite'
                elif 'vessel' in entry_type_lower:
                    target_type = 'navire'
                elif 'aircraft' in entry_type_lower:
                    target_type = 'aéronef'
                else:
                    target_type = 'entite'

                # Extraire pays depuis le programme OFAC
                # Le programme contient souvent le pays (ex: "CUBA", "IRAN] [SDGT]")
                country = self._extract_country_from_program(program)
                # Compléter avec les remarks si pas trouvé
                if not country:
                    countries_from_remarks = self._extract_countries_from_address(remarks)
                    country = countries_from_remarks[0] if countries_from_remarks else ''

                # Construire un label programme lisible
                program_label = self._format_program_label(program)

                # Détecter la liste d'origine depuis le programme
                list_type = 'SDN'
                if program:
                    prog_upper = program.upper()
                    if 'SSI' in prog_upper:
                        list_type = 'SSI'
                    elif 'NS-' in prog_upper:
                        list_type = 'Non-SDN'
                    elif 'CAPTA' in prog_upper:
                        list_type = 'CAPTA'

                entry = {
                    'name': name,
                    'type': target_type,
                    'program': program_label,
                    'program_raw': program,
                    'list': list_type,
                    'addresses': remarks,
                    'remarks': remarks,
                    'countries': country,
                    'source': 'OFAC Consolidated',
                    'severity': self._determine_severity(program),
                    'timestamp': datetime.now().isoformat(),
                    'raw_type': entry_type
                }
                entries.append(entry)

            except Exception as e:
                logger.warning(f"[WARN] Erreur format SDN: {e}")
                continue

        return entries

    def _extract_country_from_program(self, program: str) -> str:
        """Extrait le pays cible depuis le nom de programme OFAC.
        Ex: 'CUBA' → 'Cuba', 'IRAN] [SDGT] [IRGC' → 'Iran', 'SDGT' → ''"""
        if not program:
            return ''
        program_upper = program.upper()
        # Chercher un pays connu dans les segments du programme
        # Les programmes multi sont séparés par '] ['
        segments = [s.strip().strip('[]').strip() for s in program_upper.replace('] [', '|').split('|')]
        for segment in segments:
            # Vérifier aussi les programmes contenant un tiret (ex: UKRAINE-EO14024)
            base = segment.split('-')[0].strip()
            if base in self.PROGRAM_COUNTRY_MAP:
                return self.PROGRAM_COUNTRY_MAP[base]
        return ''

    def _format_program_label(self, program: str) -> str:
        """Convertit un programme OFAC brut en label lisible.
        Ex: 'CUBA' → 'Sanctions CUBA', 'SDGT' → 'Terrorisme international (SDGT)'"""
        if not program:
            return 'Sanctions OFAC'
        segments = [s.strip().strip('[]').strip() for s in program.upper().replace('] [', '|').split('|')]
        labels = []
        for seg in segments:
            base = seg.split('-')[0].strip()
            if base in self.PROGRAM_LABELS:
                labels.append(self.PROGRAM_LABELS[base])
            elif base in self.PROGRAM_COUNTRY_MAP:
                labels.append(f'Sanctions {self.PROGRAM_COUNTRY_MAP[base]}')
            else:
                labels.append(seg)
        return ' / '.join(labels) if labels else program

    # Mapping pays anglais → français pour extraction depuis les remarques OFAC
    COUNTRY_MAP = {
        'RUSSIA': 'Russie', 'CHINA': 'Chine', 'IRAN': 'Iran',
        'NORTH KOREA': 'Corée du Nord', 'SYRIA': 'Syrie',
        'VENEZUELA': 'Venezuela', 'CUBA': 'Cuba', 'SUDAN': 'Soudan',
        'SOUTH SUDAN': 'Soudan du Sud', 'BELARUS': 'Biélorussie',
        'MYANMAR': 'Myanmar', 'BURMA': 'Myanmar',
        'AFGHANISTAN': 'Afghanistan', 'YEMEN': 'Yémen',
        'LIBYA': 'Libye', 'SOMALIA': 'Somalie', 'IRAQ': 'Irak',
        'LEBANON': 'Liban', 'TURKEY': 'Turquie', 'UKRAINE': 'Ukraine',
        'PAKISTAN': 'Pakistan', 'NIGERIA': 'Nigeria',
        'MALI': 'Mali', 'ETHIOPIA': 'Éthiopie',
        'ERITREA': 'Érythrée', 'CONGO': 'RD Congo',
        'HAITI': 'Haïti', 'NICARAGUA': 'Nicaragua',
        'HONG KONG': 'Hong Kong', 'SERBIA': 'Serbie',
        'BOSNIA': 'Bosnie', 'ZIMBABWE': 'Zimbabwe',
        'TUNISIA': 'Tunisie', 'ALGERIA': 'Algérie',
        'UNITED ARAB EMIRATES': 'Émirats arabes unis',
        'SAUDI ARABIA': 'Arabie saoudite',
    }

    def _extract_countries_from_address(self, addresses: str) -> List[str]:
        """Extrait les noms de pays des adresses et remarques"""
        if not addresses:
            return []

        found_countries = []
        addresses_upper = addresses.upper()

        for keyword, label in self.COUNTRY_MAP.items():
            if keyword in addresses_upper:
                found_countries.append(label)

        return list(set(found_countries))[:3]

    def _determine_severity(self, program: str) -> str:
        """Détermine la sévérité basée sur le programme"""
        if not program:
            return 'Medium'

        program_upper = program.upper()

        # Programmes critiques
        critical_programs = ['CYBER2', 'NPWMD', 'IFSR', 'FTO', 'SDGT']
        # Programmes élevés
        high_programs = ['UKRAINE', 'RUSSIA', 'IRAN', 'SYRIA', 'NORTH KOREA']

        if any(critical in program_upper for critical in critical_programs):
            return 'Critical'
        elif any(high in program_upper for high in high_programs):
            return 'High'
        else:
            return 'Medium'

    def _is_cache_valid(self) -> bool:
        """Vérifie si le cache est valide"""
        if self.data_cache is None or self.cache_timestamp is None:
            return False

        age = (datetime.now() - self.cache_timestamp).total_seconds()
        return age < self.cache_duration

    def _filter_and_limit(self, entries: List[Dict], limit: int, program_filter: Optional[str]) -> Dict[str, Any]:
        """Filtre et limite les entrées"""
        if program_filter:
            filtered = [e for e in entries if program_filter.upper() in e.get('program', '').upper()]
        else:
            filtered = entries

        limited = filtered[:limit]

        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'OFAC Consolidated',
            'sdn_entries': limited,
            'count': len(limited),
            'total_available': len(entries),
            'program_filter': program_filter
        }


    def get_circuit_breaker_stats(self) -> Optional[Dict[str, Any]]:
        """Retourne les statistiques du circuit breaker"""
        if self.circuit_breaker:
            return self.circuit_breaker.get_stats()
        return None

    def reset_circuit_breaker(self):
        """Réinitialise le circuit breaker"""
        if self.circuit_breaker:
            self.circuit_breaker.reset()
            logger.info("[OFAC] Circuit breaker réinitialisé")


def get_ofac_sdn_connector() -> OFACSDNConnector:
    """Factory pour obtenir le connecteur OFAC SDN"""
    return OFACSDNConnector()


def get_circuit_breaker_stats() -> Dict[str, Any]:
    """Retourne les statistiques de tous les circuit breakers"""
    try:
        if CIRCUIT_BREAKER_ENABLED and CircuitBreakerManager:
            return CircuitBreakerManager.get_all_stats()
    except Exception as e:
        logger.error(f"Erreur récupération stats circuit breaker: {e}")

    return {}


__all__ = ['OFACSDNConnector', 'get_ofac_sdn_connector', 'get_circuit_breaker_stats']