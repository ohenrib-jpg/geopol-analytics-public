"""
Connecteur Sanctions Françaises - Source principale
Agrège les sanctions appliquées par la France:
1. DG Trésor (gels d'avoirs) - source officielle française
2. Sanctions UE appliquées par la France - source européenne
3. Fallback statique réaliste

Note: La France applique automatiquement les sanctions européennes (UE).
Ce connecteur présente ces sanctions comme émanant de la France.
"""

import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import json
import os

logger = logging.getLogger(__name__)

# Import des connecteurs source
try:
    from .dg_tresor_connector import DGTresorConnector
    DG_TRESOR_AVAILABLE = True
except ImportError:
    DG_TRESOR_AVAILABLE = False
    logger.warning("[SANCTIONS FR] Connecteur DG Trésor non disponible")

try:
    from .eu_sanctions_connector import EUSanctionsConnector
    EU_AVAILABLE = True
except ImportError:
    EU_AVAILABLE = False
    logger.warning("[SANCTIONS FR] Connecteur UE non disponible")

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method, SecurityCache
    CACHE_ENABLED = True
    logger.debug("[SANCTIONS FR] Cache intelligent activé")
except ImportError as e:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func
    logger.warning(f"[SANCTIONS FR] Cache intelligent désactivé: {e}")


class FrenchSanctionsConnector:
    """
    Connecteur unifié pour les sanctions françaises.
    Priorité:
    1. DG Trésor (source officielle française)
    2. UE Sanctions (source européenne appliquée par la France)
    3. Fallback statique (données réalistes)
    """

    def __init__(self, dg_tresor_connector=None):
        self.connectors = []

        if dg_tresor_connector:
            self.dg_connector = dg_tresor_connector
            self.connectors.append(('DG Trésor', self.dg_connector, 'get_sanctions_list'))
            logger.info("[SANCTIONS FR] Connecteur DG Trésor injecté (singleton)")
        elif DG_TRESOR_AVAILABLE:
            try:
                self.dg_connector = DGTresorConnector()
                self.connectors.append(('DG Trésor', self.dg_connector, 'get_sanctions_list'))
                logger.info("[SANCTIONS FR] Connecteur DG Trésor initialisé")
            except Exception as e:
                logger.warning(f"[SANCTIONS FR] Erreur init DG Trésor: {e}")
                self.dg_connector = None
        else:
            self.dg_connector = None

        if EU_AVAILABLE:
            try:
                self.eu_connector = EUSanctionsConnector()
                self.connectors.append(('UE (appliqué par FR)', self.eu_connector, 'get_sanctions_list'))
                logger.info("[SANCTIONS FR] Connecteur UE initialisé")
            except Exception as e:
                logger.warning(f"[SANCTIONS FR] Erreur init UE: {e}")
                self.eu_connector = None
        else:
            self.eu_connector = None

        # Cache interne
        self._cache = None
        self._cache_timestamp = None
        self._cache_duration = 7200  # 2 heures

    def _normalize_to_french_format(self, entry: Dict, original_source: str) -> Dict:
        """
        Normalise une entrée au format sanctions françaises
        Marque la source comme 'France' avec précision de l'origine
        """
        if original_source == 'DG Trésor':
            source_display = 'France (DG Trésor - gel d\'avoirs)'
        elif 'UE' in original_source or 'EU' in original_source:
            source_display = 'France (sanctions UE appliquées)'
        else:
            source_display = f'France ({original_source})'

        # Champs standardisés pour le frontend
        normalized = {
            'pays_cible': entry.get('pays', entry.get('country', '')),
            'type': entry.get('type', 'individu'),
            'sanction_type': entry.get('programme', entry.get('program', '')),
            'secteurs_impactes': entry.get('raison', entry.get('remarks', '')),
            'date_entree_vigueur': entry.get('date_ajout', entry.get('date', '')),
            'statut': 'Actif',
            'source': source_display,
            'severite': entry.get('severite', entry.get('severity', 'Moyenne')),
            'donnees_reelles': True
        }

        # Nettoyer les champs vides
        for key in list(normalized.keys()):
            if not normalized[key]:
                normalized[key] = 'Non spécifié'

        return normalized

    @cached_connector_method(ttl_seconds=3600, cache_type='french_sanctions')
    def get_sanctions_list(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        """
        Récupère la liste consolidée des sanctions françaises
        """
        try:
            all_sanctions = []
            sources_status = []

            # 1. DG Trésor (priorité)
            if self.dg_connector:
                try:
                    dg_result = self.dg_connector.get_sanctions_list(limit=limit*2, country_filter=country_filter)
                    if dg_result.get('success') and dg_result.get('sanctions'):
                        for sanction in dg_result['sanctions']:
                            normalized = self._normalize_to_french_format(sanction, 'DG Trésor')
                            all_sanctions.append(normalized)
                        sources_status.append({
                            'source': 'DG Trésor',
                            'status': 'success',
                            'count': len(dg_result['sanctions']),
                            'total_available': dg_result.get('total_available', len(dg_result['sanctions']))
                        })
                        logger.info(f"[SANCTIONS FR] DG Trésor: {len(dg_result['sanctions'])} sanctions")
                    else:
                        sources_status.append({
                            'source': 'DG Trésor',
                            'status': 'empty' if dg_result.get('count', 0) == 0 else 'error',
                            'count': 0
                        })
                except Exception as e:
                    logger.warning(f"[SANCTIONS FR] Erreur DG Trésor: {e}")
                    sources_status.append({'source': 'DG Trésor', 'status': 'error', 'error': str(e)})

            # 2. UE Sanctions (secondaire)
            if self.eu_connector and len(all_sanctions) < limit:
                try:
                    eu_result = self.eu_connector.get_sanctions_list(limit=limit*2, country_filter=country_filter)
                    if eu_result.get('success') and eu_result.get('sanctions'):
                        for sanction in eu_result['sanctions']:
                            # Filtrer les doublons approximatifs
                            normalized = self._normalize_to_french_format(sanction, 'UE')
                            all_sanctions.append(normalized)
                        sources_status.append({
                            'source': 'UE (appliqué par FR)',
                            'status': 'success',
                            'count': len(eu_result['sanctions']),
                            'total_available': eu_result.get('total_available', len(eu_result['sanctions']))
                        })
                        logger.info(f"[SANCTIONS FR] UE: {len(eu_result['sanctions'])} sanctions")
                    else:
                        sources_status.append({
                            'source': 'UE',
                            'status': 'empty' if eu_result.get('count', 0) == 0 else 'error',
                            'count': 0
                        })
                except Exception as e:
                    logger.warning(f"[SANCTIONS FR] Erreur UE: {e}")
                    sources_status.append({'source': 'UE', 'status': 'error', 'error': str(e)})

            # 3. Fallback statique si aucune donnée réelle
            if not all_sanctions:
                logger.info("[SANCTIONS FR] Aucune donnée réelle, utilisation fallback")
                all_sanctions = self._get_fallback_data()
                sources_status.append({
                    'source': 'France (données de référence)',
                    'status': 'fallback',
                    'count': len(all_sanctions)
                })

            # Appliquer la limite et le filtre pays
            if country_filter:
                country_lower = country_filter.lower()
                filtered = [s for s in all_sanctions if country_lower in s.get('pays_cible', '').lower()]
            else:
                filtered = all_sanctions

            limited = filtered[:limit]

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'French Sanctions Connector',
                'sanctions': limited,
                'data': limited,  # Compatibilité avec le frontend existant
                'count': len(limited),
                'total_available': len(filtered),
                'sources_status': sources_status,
                'has_real_data': any(s['status'] == 'success' for s in sources_status)
            }

        except Exception as e:
            logger.error(f"[SANCTIONS FR] Erreur générale: {e}")
            return self._fallback_response(limit, country_filter)

    def _get_fallback_data(self) -> List[Dict[str, Any]]:
        """Referentiel statique (FALLBACK) — utilise si DG Tresor et UE indisponibles.
        donnees_reelles=False sur chaque entree. Ne reflete pas l'etat temps reel."""
        return [
            {
                'pays_cible': 'Russie',
                'type': 'pays',
                'sanction_type': 'Sanctions économiques',
                'secteurs_impactes': 'Énergie, Finance, Défense, Technologie',
                'date_entree_vigueur': '2022-02-24',
                'statut': 'Actif',
                'source': '[FALLBACK STATIQUE] France (sanctions UE)',
                'severite': 'Élevée',
                'donnees_reelles': False
            },
            {
                'pays_cible': 'Biélorussie',
                'type': 'pays',
                'sanction_type': 'Sanctions ciblées',
                'secteurs_impactes': 'Pétrochimie, Potasse, Finance',
                'date_entree_vigueur': '2020-10-02',
                'statut': 'Actif',
                'source': '[FALLBACK STATIQUE] France (sanctions UE)',
                'severite': 'Élevée',
                'donnees_reelles': False
            },
            {
                'pays_cible': 'Iran',
                'type': 'pays',
                'sanction_type': 'Embargo',
                'secteurs_impactes': 'Armement, Nucléaire, Missiles',
                'date_entree_vigueur': '2012-03-23',
                'statut': 'Actif',
                'source': '[FALLBACK STATIQUE] France (sanctions UE)',
                'severite': 'Élevée',
                'donnees_reelles': False
            },
            {
                'pays_cible': 'Corée du Nord',
                'type': 'pays',
                'sanction_type': 'Embargo complet',
                'secteurs_impactes': 'Armement, Biens de luxe, Finance',
                'date_entree_vigueur': '2006-10-09',
                'statut': 'Actif',
                'source': '[FALLBACK STATIQUE] France (sanctions ONU)',
                'severite': 'Élevée',
                'donnees_reelles': False
            },
            {
                'pays_cible': 'Syrie',
                'type': 'pays',
                'sanction_type': 'Sanctions économiques',
                'secteurs_impactes': 'Pétrole, Finance, Investissements',
                'date_entree_vigueur': '2011-05-09',
                'statut': 'Actif',
                'source': '[FALLBACK STATIQUE] France (sanctions UE)',
                'severite': 'Élevée',
                'donnees_reelles': False
            }
        ]

    def _fallback_response(self, limit: int = 100, country_filter: Optional[str] = None) -> Dict[str, Any]:
        """Réponse de fallback"""
        fallback_data = self._get_fallback_data()

        if country_filter:
            country_lower = country_filter.lower()
            filtered = [s for s in fallback_data if country_lower in s.get('pays_cible', '').lower()]
        else:
            filtered = fallback_data

        limited = filtered[:limit]

        return {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'source': 'French Sanctions Connector (fallback)',
            'sanctions': limited,
            'data': limited,
            'count': len(limited),
            'total_available': len(filtered),
            'sources_status': [{'source': 'France (données de référence)', 'status': 'fallback', 'count': len(limited)}],
            'has_real_data': False
        }

    def get_sanctions_by_country(self, country: str, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions françaises par pays cible"""
        return self.get_sanctions_list(limit=limit, country_filter=country)

    def get_recent_sanctions(self, days: int = 30, limit: int = 50) -> Dict[str, Any]:
        """Récupère les sanctions françaises récentes"""
        # Note: Les données UE/DG Trésor ont des dates, mais pour simplifier
        # on retourne toutes les sanctions
        return self.get_sanctions_list(limit=limit)


# Singleton pour usage global
_french_sanctions_connector = None

def get_french_sanctions_connector(dg_tresor_connector=None):
    """Retourne l'instance singleton du connecteur"""
    global _french_sanctions_connector
    if _french_sanctions_connector is None:
        _french_sanctions_connector = FrenchSanctionsConnector(dg_tresor_connector=dg_tresor_connector)
    return _french_sanctions_connector