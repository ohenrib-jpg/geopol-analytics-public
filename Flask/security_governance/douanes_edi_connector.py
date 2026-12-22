"""
Connecteur Sanctions Françaises (anciennement Douanes EDI)
Agrège les données de sanctions depuis:
- EU Financial Sanctions Database (FSD) - source principale (France applique les sanctions UE)
- OFAC SDN List - source complémentaire (sanctions US)
- Données statiques de fallback

Note: L'API api.douane.gouv.fr n'est pas disponible publiquement.
Ce connecteur utilise les sources officielles gratuites à la place.
"""

import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method, SecurityCache
    CACHE_ENABLED = True
except ImportError as e:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func

# Import des connecteurs source
try:
    from .eu_sanctions_connector import EUSanctionsConnector
    EU_AVAILABLE = True
except ImportError:
    EU_AVAILABLE = False
    logger.warning("[SANCTIONS FR] Connecteur EU non disponible")

try:
    from .ofac_sdn_connector import OFACSDNConnector
    OFAC_AVAILABLE = True
except ImportError:
    OFAC_AVAILABLE = False
    logger.warning("[SANCTIONS FR] Connecteur OFAC non disponible")


class DouanesEDIConnector:
    """
    Connecteur agrégateur de sanctions internationales.
    Rétrocompatible avec l'ancien connecteur Douanes EDI.
    Source principale : EU FSD (la France applique les sanctions européennes).
    Source secondaire : OFAC SDN.
    Fallback : données statiques.
    """

    def __init__(self, timeout: int = None, max_retries: int = None, api_key: str = None):
        # Initialiser les sous-connecteurs
        self.eu_connector = EUSanctionsConnector(timeout=timeout, max_retries=max_retries) if EU_AVAILABLE else None
        self.ofac_connector = OFACSDNConnector(timeout=timeout, max_retries=max_retries) if OFAC_AVAILABLE else None

        self.data_cache = None
        self.cache_timestamp = None
        self.cache_duration = 3600  # 1 heure

        sources = []
        if self.eu_connector:
            sources.append("EU FSD")
        if self.ofac_connector:
            sources.append("OFAC SDN")
        if not sources:
            sources.append("statique uniquement")
        logger.info(f"[SANCTIONS FR] Initialisé avec sources: {', '.join(sources)}")

    def _is_cache_valid(self) -> bool:
        if self.data_cache is None or self.cache_timestamp is None:
            return False
        elapsed = datetime.now() - self.cache_timestamp
        return elapsed.total_seconds() < self.cache_duration

    @cached_connector_method('douanes_edi')
    def get_sanctions_list(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        """
        Récupère la liste consolidée des sanctions (EU + OFAC).
        Interface rétrocompatible avec l'ancien connecteur.
        """
        try:
            if self._is_cache_valid():
                return self._filter_and_limit(self.data_cache, limit, country_filter)

            all_sanctions = []
            sources_used = []

            # Source 1: EU FSD (principale pour la France)
            if self.eu_connector:
                try:
                    eu_result = self.eu_connector.get_sanctions_list(limit=500)
                    if eu_result.get('success') and eu_result.get('sanctions'):
                        eu_sanctions = eu_result['sanctions']
                        # Normaliser le format
                        for s in eu_sanctions:
                            s.setdefault('source', 'EU FSD')
                        all_sanctions.extend(eu_sanctions)
                        sources_used.append(f"EU FSD ({len(eu_sanctions)})")
                        logger.info(f"[SANCTIONS FR] {len(eu_sanctions)} sanctions EU chargées")
                except Exception as e:
                    logger.warning(f"[SANCTIONS FR] Erreur EU: {e}")

            # Source 2: OFAC SDN (complémentaire)
            if self.ofac_connector:
                try:
                    ofac_result = self.ofac_connector.get_sdn_list(limit=200)
                    if ofac_result.get('success') and ofac_result.get('sdn_entries'):
                        ofac_entries = ofac_result['sdn_entries']
                        # Convertir au format sanctions standard
                        for entry in ofac_entries:
                            all_sanctions.append({
                                'nom': entry.get('name', 'Unknown'),
                                'type': 'individu' if entry.get('type') == 'Individu' else 'entite',
                                'pays': entry.get('countries', ''),
                                'programme': entry.get('program', 'OFAC SDN'),
                                'date_ajout': entry.get('timestamp', ''),
                                'source': 'OFAC SDN',
                                'raison': entry.get('remarks', ''),
                                'severite': entry.get('severity', 'Moyenne')
                            })
                        sources_used.append(f"OFAC SDN ({len(ofac_entries)})")
                        logger.info(f"[SANCTIONS FR] {len(ofac_entries)} sanctions OFAC chargées")
                except Exception as e:
                    logger.warning(f"[SANCTIONS FR] Erreur OFAC: {e}")

            # Fallback statique si aucune source n'a fonctionné
            if not all_sanctions:
                logger.info("[SANCTIONS FR] Aucune source API, utilisation données statiques")
                all_sanctions = self._get_static_sanctions()
                sources_used.append("statique (fallback)")

            self.data_cache = all_sanctions
            self.cache_timestamp = datetime.now()

            result = self._filter_and_limit(all_sanctions, limit, country_filter)
            result['sources_used'] = sources_used
            return result

        except Exception as e:
            logger.error(f"[SANCTIONS FR] Erreur: {e}")
            return self._get_static_fallback(limit, country_filter)

    def _get_static_sanctions(self) -> List[Dict[str, Any]]:
        """Referentiel statique (FALLBACK) — regimes de sanctions publiquement connus.
        Utilise si EU FSD et OFAC SDN indisponibles. donnees_reelles=False."""
        return [
            {
                'nom': 'Russie', 'type': 'pays', 'pays': 'Russie',
                'programme': 'Sanctions économiques UE/US',
                'date_ajout': '2022-02-24', 'source': 'Référentiel statique',
                'severite': 'Élevée', 'raison': 'Agression contre Ukraine',
                'donnees_reelles': False
            },
            {
                'nom': 'Corée du Nord', 'type': 'pays', 'pays': 'Corée du Nord',
                'programme': 'Embargo ONU/UE/US',
                'date_ajout': '2006-10-09', 'source': 'Référentiel statique',
                'severite': 'Élevée', 'raison': 'Prolifération nucléaire',
                'donnees_reelles': False
            },
            {
                'nom': 'Iran', 'type': 'pays', 'pays': 'Iran',
                'programme': 'Sanctions nucléaires UE/US',
                'date_ajout': '2010-06-09', 'source': 'Référentiel statique',
                'severite': 'Élevée', 'raison': 'Programme nucléaire',
                'donnees_reelles': False
            },
            {
                'nom': 'Syrie', 'type': 'pays', 'pays': 'Syrie',
                'programme': 'Sanctions UE',
                'date_ajout': '2011-05-09', 'source': 'Référentiel statique',
                'severite': 'Élevée', 'raison': 'Violations droits humains',
                'donnees_reelles': False
            },
            {
                'nom': 'Venezuela', 'type': 'pays', 'pays': 'Venezuela',
                'programme': 'Sanctions UE/US',
                'date_ajout': '2017-11-13', 'source': 'Référentiel statique',
                'severite': 'Moyenne', 'raison': 'Atteintes à la démocratie',
                'donnees_reelles': False
            },
            {
                'nom': 'Biélorussie', 'type': 'pays', 'pays': 'Biélorussie',
                'programme': 'Sanctions UE/US',
                'date_ajout': '2020-10-02', 'source': 'Référentiel statique',
                'severite': 'Moyenne', 'raison': 'Violations droits humains',
                'donnees_reelles': False
            },
            {
                'nom': 'Myanmar', 'type': 'pays', 'pays': 'Myanmar',
                'programme': 'Sanctions UE/US',
                'date_ajout': '2021-02-01', 'source': 'Référentiel statique',
                'severite': 'Élevée', 'raison': 'Coup d\'état militaire',
                'donnees_reelles': False
            },
            {
                'nom': 'Mali', 'type': 'pays', 'pays': 'Mali',
                'programme': 'Sanctions UE',
                'date_ajout': '2022-01-09', 'source': 'Référentiel statique',
                'severite': 'Moyenne', 'raison': 'Entraves à la transition',
                'donnees_reelles': False
            }
        ]

    def _filter_and_limit(self, data: List[Dict[str, Any]], limit: int, country_filter: Optional[str]) -> Dict[str, Any]:
        filtered = data
        if country_filter:
            country_lower = country_filter.lower()
            filtered = [
                d for d in filtered
                if country_lower in d.get('pays', '').lower() or
                   country_lower in d.get('nom', '').lower()
            ]
        limited = filtered[:limit] if limit else filtered
        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'Sanctions France (EU+OFAC)',
            'sanctions': limited,
            'count': len(limited),
            'total_available': len(filtered),
            'country_filter': country_filter,
            'limit_applied': limit
        }

    def _get_static_fallback(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        static_data = self._get_static_sanctions()
        result = self._filter_and_limit(static_data, limit, country_filter)
        result['static_data'] = True
        result['warning'] = "Données statiques - sources API indisponibles"
        return result

    @cached_connector_method('douanes_edi')
    def get_sanctions_by_country(self, country: str, limit: int = 50) -> Dict[str, Any]:
        try:
            result = self.get_sanctions_list(limit=500)
            if not result.get('success', False):
                return result
            country_lower = country.lower()
            country_entries = [
                entry for entry in result.get('sanctions', [])
                if country_lower in entry.get('pays', '').lower()
            ][:limit]
            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'Sanctions France (EU+OFAC)',
                'country': country,
                'sanctions': country_entries,
                'count': len(country_entries)
            }
        except Exception as e:
            logger.error(f"[SANCTIONS FR] Erreur par pays: {e}")
            return {'success': False, 'error': str(e), 'timestamp': datetime.now().isoformat()}

    @cached_connector_method('douanes_edi')
    def get_recent_sanctions(self, days: int = 30, limit: int = 50) -> Dict[str, Any]:
        try:
            result = self.get_sanctions_list(limit=limit * 2)
            if not result.get('success', False):
                return result
            sanctions = result.get('sanctions', [])[:limit]
            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'Sanctions France (EU+OFAC)',
                'recent_sanctions': sanctions,
                'count': len(sanctions),
                'query': {'days': days, 'limit': limit}
            }
        except Exception as e:
            logger.error(f"[SANCTIONS FR] Erreur récentes: {e}")
            return {'success': False, 'error': str(e), 'timestamp': datetime.now().isoformat()}


# Instance globale pour rétrocompatibilité
douanes_edi_connector = DouanesEDIConnector()
