"""
Connecteur ONU — Liste consolidée des sanctions du Conseil de Sécurité
Source: https://scsanctions.un.org/resources/xml/en/consolidated.xml
XML direct, ~2850 entités, sans authentification
"""

import requests
import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Import du circuit breaker
try:
    from .circuit_breaker import CircuitBreakerManager
    CIRCUIT_BREAKER_ENABLED = True
except ImportError:
    CIRCUIT_BREAKER_ENABLED = False
    CircuitBreakerManager = None


class UNSanctionsConnector:
    """
    Connecteur pour la liste consolidée des sanctions ONU
    ~2850 individus et entités sanctionnés par le Conseil de Sécurité
    """

    XML_URL = "https://scsanctions.un.org/resources/xml/en/consolidated.xml"

    # Mapping des préfixes de référence aux programmes ONU
    PROGRAM_PREFIXES = {
        'QDi': 'Al-Qaida (individus)',
        'QDe': 'Al-Qaida (entités)',
        'TAi': 'Taliban (individus)',
        'TAe': 'Taliban (entités)',
        'KPi': 'DPRK/Corée du Nord (individus)',
        'KPe': 'DPRK/Corée du Nord (entités)',
        'SOi': 'Somalie (individus)',
        'SOe': 'Somalie (entités)',
        'YEi': 'Yémen (individus)',
        'YEe': 'Yémen (entités)',
        'LYi': 'Libye (individus)',
        'LYe': 'Libye (entités)',
        'CFi': 'RCA (individus)',
        'CFe': 'RCA (entités)',
        'SSi': 'Soudan du Sud (individus)',
        'SSe': 'Soudan du Sud (entités)',
        'MLi': 'Mali (individus)',
        'IRi': 'Iraq (individus)',
        'IRe': 'Iraq (entités)',
    }

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/xml'
        })
        self.timeout = 30  # XML volumineux

        # Cache interne 12h (XML gros, MàJ ~quotidienne)
        self._cache = None
        self._cache_timestamp = None
        self._cache_duration = 43200  # 12 heures

        # Circuit breaker
        if CIRCUIT_BREAKER_ENABLED and CircuitBreakerManager:
            self._circuit_breaker = CircuitBreakerManager.get_breaker(
                name='un_sanctions_api',
                failure_threshold=2,
                reset_timeout=600,
                fallback_func=self._get_fallback_data
            )
        else:
            self._circuit_breaker = None

    def _is_cache_valid(self) -> bool:
        if self._cache is None or self._cache_timestamp is None:
            return False
        age = (datetime.now() - self._cache_timestamp).total_seconds()
        return age < self._cache_duration

    def _fetch_and_parse_xml(self) -> List[Dict[str, Any]]:
        """Télécharge et parse le XML consolidé ONU"""
        if self._is_cache_valid():
            logger.debug("[UN] Utilisation cache interne")
            return self._cache

        logger.info("[UN] Téléchargement liste consolidée ONU...")

        try:
            if self._circuit_breaker:
                response = self._circuit_breaker.call(
                    self._do_request
                )
            else:
                response = self._do_request()

            root = ET.fromstring(response.content)
        except Exception as e:
            logger.warning(f"[UN] Erreur fetch/parse XML: {e}")
            return []

        entries = []

        # Parser les individus
        for elem in root.iter('INDIVIDUAL'):
            parsed = self._parse_individual(elem)
            if parsed:
                entries.append(parsed)

        # Parser les entités
        for elem in root.iter('ENTITY'):
            parsed = self._parse_entity(elem)
            if parsed:
                entries.append(parsed)

        logger.info(f"[UN] {len(entries)} entrées parsées (individus + entités)")
        self._cache = entries
        self._cache_timestamp = datetime.now()
        return entries

    def _do_request(self):
        """Effectue la requête HTTP (séparé pour le circuit breaker)"""
        try:
            response = self.session.get(self.XML_URL, timeout=self.timeout)
            response.raise_for_status()
            return response
        except requests.exceptions.SSLError:
            logger.warning("[UN] Erreur SSL, tentative sans vérification")
            response = self.session.get(self.XML_URL, timeout=self.timeout, verify=False)
            response.raise_for_status()
            return response

    def _parse_individual(self, elem) -> Optional[Dict[str, Any]]:
        """Parse un élément INDIVIDUAL du XML ONU"""
        try:
            first_name = (elem.findtext('FIRST_NAME') or '').strip()
            second_name = (elem.findtext('SECOND_NAME') or '').strip()
            third_name = (elem.findtext('THIRD_NAME') or '').strip()

            name_parts = [p for p in [first_name, second_name, third_name] if p]
            nom = ' '.join(name_parts)
            if not nom:
                return None

            un_list_type = (elem.findtext('UN_LIST_TYPE') or '').strip()
            reference = (elem.findtext('REFERENCE_NUMBER') or '').strip()
            listed_on = (elem.findtext('LISTED_ON') or '').strip()
            last_updated = (elem.findtext('LAST_DAY_UPDATED') or '').strip()
            comments = (elem.findtext('COMMENTS1') or '').strip()

            # Nationalité
            nationality = ''
            nat_elem = elem.find('.//NATIONALITY/VALUE')
            if nat_elem is not None and nat_elem.text:
                nationality = nat_elem.text.strip()

            # Adresse / pays
            address_country = ''
            addr_elem = elem.find('.//INDIVIDUAL_ADDRESS/COUNTRY')
            if addr_elem is not None and addr_elem.text:
                address_country = addr_elem.text.strip()

            pays = self._normalize_country(nationality or address_country)
            programme = self._get_programme(reference, un_list_type)

            return {
                'nom': nom,
                'type': 'individu',
                'pays': pays,
                'programme': programme,
                'date_ajout': listed_on,
                'source': 'ONU',
                'raison': comments[:300] if comments else '',
                'severite': 'Élevée'
            }
        except Exception as e:
            logger.warning(f"[UN] Erreur parsing individual: {e}")
            return None

    def _parse_entity(self, elem) -> Optional[Dict[str, Any]]:
        """Parse un élément ENTITY du XML ONU"""
        try:
            first_name = (elem.findtext('FIRST_NAME') or '').strip()
            # Les entités ont parfois le nom dans FIRST_NAME uniquement
            nom = first_name
            if not nom:
                return None

            un_list_type = (elem.findtext('UN_LIST_TYPE') or '').strip()
            reference = (elem.findtext('REFERENCE_NUMBER') or '').strip()
            listed_on = (elem.findtext('LISTED_ON') or '').strip()
            comments = (elem.findtext('COMMENTS1') or '').strip()

            # Adresse / pays
            address_country = ''
            addr_elem = elem.find('.//ENTITY_ADDRESS/COUNTRY')
            if addr_elem is not None and addr_elem.text:
                address_country = addr_elem.text.strip()

            pays = self._normalize_country(address_country)
            programme = self._get_programme(reference, un_list_type)

            return {
                'nom': nom,
                'type': 'entite',
                'pays': pays,
                'programme': programme,
                'date_ajout': listed_on,
                'source': 'ONU',
                'raison': comments[:300] if comments else '',
                'severite': 'Élevée'
            }
        except Exception as e:
            logger.warning(f"[UN] Erreur parsing entity: {e}")
            return None

    def _get_programme(self, reference: str, un_list_type: str) -> str:
        """Détermine le programme ONU à partir de la référence"""
        if reference:
            for prefix, name in self.PROGRAM_PREFIXES.items():
                if reference.startswith(prefix):
                    return f"ONU — {name} ({reference})"
        if un_list_type:
            return f"ONU — {un_list_type}"
        return 'ONU — Liste consolidée'

    def _normalize_country(self, raw: str) -> str:
        """Normalise un nom de pays"""
        if not raw:
            return 'Non spécifié'
        raw_upper = raw.upper().strip()
        mapping = {
            'RUSSIAN FEDERATION': 'Russie', 'RUSSIA': 'Russie',
            'IRAN (ISLAMIC REPUBLIC OF)': 'Iran', 'IRAN': 'Iran',
            'SYRIAN ARAB REPUBLIC': 'Syrie', 'SYRIA': 'Syrie',
            'DEMOCRATIC PEOPLE\'S REPUBLIC OF KOREA': 'Corée du Nord',
            'NORTH KOREA': 'Corée du Nord', 'DPRK': 'Corée du Nord',
            'AFGHANISTAN': 'Afghanistan',
            'IRAQ': 'Irak',
            'LIBYA': 'Libye', 'LIBYAN ARAB JAMAHIRIYA': 'Libye',
            'SOMALIA': 'Somalie',
            'SUDAN': 'Soudan',
            'SOUTH SUDAN': 'Soudan du Sud',
            'YEMEN': 'Yémen',
            'CENTRAL AFRICAN REPUBLIC': 'République centrafricaine',
            'MALI': 'Mali',
            'CONGO': 'Congo',
            'DEMOCRATIC REPUBLIC OF THE CONGO': 'RD Congo',
            'ERITREA': 'Érythrée',
            'LEBANON': 'Liban',
            'SAUDI ARABIA': 'Arabie Saoudite',
            'PAKISTAN': 'Pakistan',
            'QATAR': 'Qatar',
            'TUNISIA': 'Tunisie',
            'TURKEY': 'Turquie', 'TÜRKIYE': 'Turquie',
            'UNITED ARAB EMIRATES': 'Émirats Arabes Unis',
            'EGYPT': 'Égypte',
            'ALGERIA': 'Algérie',
            'KENYA': 'Kenya',
            'NIGERIA': 'Nigeria',
            'TANZANIA': 'Tanzanie',
            'MYANMAR': 'Myanmar',
            'CUBA': 'Cuba',
            'VENEZUELA': 'Venezuela',
            'BELARUS': 'Biélorussie',
            'CHINA': 'Chine',
        }
        for key, val in mapping.items():
            if raw_upper == key:
                return val
        # Retourner capitalisé si pas dans le mapping
        return raw.strip().title() if raw.strip() else 'Non spécifié'

    def get_sanctions_list(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        """Récupère la liste des sanctions ONU"""
        try:
            entries = self._fetch_and_parse_xml()

            if country_filter:
                country_lower = country_filter.lower()
                entries = [e for e in entries if country_lower in e.get('pays', '').lower()]

            limited = entries[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'ONU — Conseil de Sécurité',
                'sanctions': limited,
                'count': len(limited),
                'total_available': len(entries)
            }
        except Exception as e:
            logger.error(f"[UN] Erreur get_sanctions_list: {e}")
            return self._fallback_response()

    def get_sanctions_by_country(self, country: str, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions par pays"""
        return self.get_sanctions_list(limit=limit, country_filter=country)

    def get_recent_sanctions(self, days: int = 90, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions récentes (basé sur LISTED_ON / LAST_DAY_UPDATED)"""
        try:
            entries = self._fetch_and_parse_xml()
            cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')
            recent = [e for e in entries if e.get('date_ajout', '') >= cutoff]
            limited = recent[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'ONU — Conseil de Sécurité',
                'sanctions': limited,
                'count': len(limited),
                'total_available': len(recent),
                'query': {'days': days, 'limit': limit}
            }
        except Exception as e:
            logger.error(f"[UN] Erreur get_recent_sanctions: {e}")
            return self._fallback_response()

    def search_entities(self, query: str, limit: int = 50) -> Dict[str, Any]:
        """Recherche par nom dans les sanctions ONU"""
        try:
            entries = self._fetch_and_parse_xml()
            query_lower = query.lower()
            matches = [e for e in entries if query_lower in e.get('nom', '').lower()]
            limited = matches[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'ONU — Conseil de Sécurité',
                'sanctions': limited,
                'count': len(limited),
                'query': query
            }
        except Exception as e:
            logger.error(f"[UN] Erreur search_entities: {e}")
            return self._fallback_response()

    def _get_fallback_data(self, *args, **kwargs):
        """Données statiques de fallback"""
        logger.warning("[UN] Utilisation des données fallback")
        return self._fallback_response()

    def _fallback_response(self) -> Dict[str, Any]:
        """Pas de donnees inventees — retourne liste vide si API indisponible"""
        logger.warning("[UN] API indisponible, retour vide")
        return {
            'success': False,
            'timestamp': datetime.now().isoformat(),
            'source': 'unavailable',
            'sanctions': [],
            'count': 0,
            'total_available': 0,
            'fallback': True,
            'error': 'ONU Sanctions API indisponible'
        }


def get_un_sanctions_connector() -> UNSanctionsConnector:
    """Factory pour obtenir le connecteur ONU sanctions"""
    return UNSanctionsConnector()


__all__ = ['UNSanctionsConnector', 'get_un_sanctions_connector']
