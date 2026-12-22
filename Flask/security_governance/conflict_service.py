"""
ConflictService - Service unifié pour les données de conflits
Remplace ACLED par UCDP (gratuit, sans authentification)
Maintient la compatibilité avec le format attendu par le frontend
"""

import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import defaultdict

logger = logging.getLogger(__name__)

# Import du connecteur UCDP
try:
    from .ucdp_connector import get_ucdp_connector, UCDPConnector
    UCDP_AVAILABLE = True
except ImportError as e:
    UCDP_AVAILABLE = False
    logger.warning(f"[ConflictService] UCDP non disponible: {e}")

# Import du MultiConflictAggregator
try:
    from .multi_conflict_aggregator import get_multi_conflict_aggregator
    MULTI_AGGREGATOR_AVAILABLE = True
except ImportError as e:
    MULTI_AGGREGATOR_AVAILABLE = False
    logger.warning(f"[ConflictService] MultiConflictAggregator non disponible: {e}")

# Import du nouveau connecteur GDELT unifié
try:
    from flask import current_app
    GDELT_STRUCTURED_AVAILABLE = True
except ImportError:
    GDELT_STRUCTURED_AVAILABLE = False

try:
    from .conflict_rss_analyzer import get_conflict_rss_analyzer
    RSS_CONFLICT_AVAILABLE = True
except ImportError:
    RSS_CONFLICT_AVAILABLE = False

try:
    # ACLED (si credentials disponibles)
    from .acled_connector import get_acled_connector
    ACLED_AVAILABLE = True
except ImportError:
    ACLED_AVAILABLE = False

# Fonction pour vider le cache UCDP
def _clear_ucdp_cache():
    """Vide le cache UCDP pour forcer un rechargement des données"""
    try:
        from .security_cache import SecurityCache
        if hasattr(SecurityCache, '_memory_cache'):
            keys_to_delete = [k for k in SecurityCache._memory_cache.keys() if 'ucdp' in k.lower()]
            for key in keys_to_delete:
                del SecurityCache._memory_cache[key]
                logger.info(f"[ConflictService] Cache UCDP vidé: {key[:50]}...")
    except Exception as e:
        logger.debug(f"[ConflictService] Pas de cache à vider: {e}")


class ConflictService:
    """
    Service unifié pour les données de conflits.
    Utilise UCDP comme source principale et adapte le format au format ACLED
    attendu par le frontend.
    """

    # Mapping des types UCDP vers des types plus lisibles (style ACLED)
    # Les clés peuvent être des strings ou des entiers selon le contexte
    EVENT_TYPE_MAPPING = {
        # UCDP types
        'State-based conflict': 'Battles',
        'Non-state conflict': 'Violence against civilians',
        'One-sided violence': 'Explosions/Remote violence',
        # Types UCDP bruts (string)
        '1': 'Battles',
        '2': 'Violence against civilians',
        '3': 'Explosions/Remote violence',
        # Types UCDP bruts (entier)
        1: 'Battles',
        2: 'Violence against civilians',
        3: 'Explosions/Remote violence',
        # GDELT conflict types
        'Battles': 'Battles',
        'battles': 'Battles',
        'Explosions/Remote violence': 'Explosions/Remote violence',
        'explosions/remote violence': 'Explosions/Remote violence',
        'Explosions': 'Explosions/Remote violence',
        'explosions': 'Explosions/Remote violence',
        'Violence against civilians': 'Violence against civilians',
        'violence against civilians': 'Violence against civilians',
        'Protests': 'Protests',
        'protests': 'Protests',
        'Other conflict': 'Other conflict',
        'other conflict': 'Other conflict',
        # RSS conflict types (similaires)
        'Armed Conflict': 'Battles',
        'armed conflict': 'Battles',
        'Terrorism': 'Explosions/Remote violence',
        'terrorism': 'Explosions/Remote violence',
        'Civilian Casualties': 'Violence against civilians',
        'civilian casualties': 'Violence against civilians',
        'War Crimes': 'Violence against civilians',
        'war crimes': 'Violence against civilians',
        # Fallback
        'Unknown': 'Other conflict',
        'unknown': 'Other conflict'
    }

    def __init__(self, aggregator=None, ucdp_connector_ext=None, acled_connector_ext=None):
        """Initialise le service avec les connecteurs disponibles.

        Args:
            aggregator: MultiConflictAggregator déjà créé (évite duplication)
            ucdp_connector_ext: UCDPConnector injecté depuis le module-level
            acled_connector_ext: ACLEDConnector injecté depuis le module-level
        """
        self.ucdp = None
        self.aggregator = aggregator  # Utiliser l'instance injectée si disponible

        # Initialiser l'aggregator multi-sources si pas injecté
        if self.aggregator is None and MULTI_AGGREGATOR_AVAILABLE:
            try:
                ucdp_connector = ucdp_connector_ext
                gdelt_conflict_connector = None
                conflict_rss_analyzer = None
                acled_connector = acled_connector_ext

                if ucdp_connector is None and UCDP_AVAILABLE:
                    _clear_ucdp_cache()
                    ucdp_connector = get_ucdp_connector()
                    logger.info("[ConflictService] UCDP connecteur pour aggregator")

                # Injecter le GDELTStructuredConnector via current_app
                if GDELT_STRUCTURED_AVAILABLE:
                    try:
                        gdelt_conflict_connector = current_app.config.get('gdelt_structured_connector')
                        if gdelt_conflict_connector:
                            logger.info("[ConflictService] GDELTStructuredConnector injecté via current_app")
                    except RuntimeError:
                        gdelt_conflict_connector = None

                if acled_connector is None and ACLED_AVAILABLE:
                    acled_connector = get_acled_connector()
                    logger.info("[ConflictService] ACLED connecteur")

                self.aggregator = get_multi_conflict_aggregator(
                    ucdp_connector=ucdp_connector,
                    gdelt_connector=gdelt_conflict_connector,
                    conflict_rss_analyzer=conflict_rss_analyzer,
                    acled_connector=acled_connector
                )
                logger.info("[ConflictService] MultiConflictAggregator initialisé")

            except Exception as e:
                logger.error(f"[ConflictService] Erreur init aggregator: {e}")
                self.aggregator = None

        # Initialiser UCDP seul pour compatibilité (si aggregator non disponible)
        if self.aggregator is None and UCDP_AVAILABLE:
            try:
                _clear_ucdp_cache()
                self.ucdp = get_ucdp_connector()
                logger.info("[ConflictService] UCDP connecteur initialisé (fallback)")
            except Exception as e:
                logger.error(f"[ConflictService] Erreur init UCDP: {e}")

    def is_available(self) -> bool:
        """Vérifie si le service est disponible"""
        return self.ucdp is not None or self.aggregator is not None

    def get_security_summary(self, days: int = 7) -> Dict[str, Any]:
        """
        Retourne un résumé sécuritaire au format ACLED (compatible frontend).

        Format retourné:
        {
            'success': True,
            'period_days': days,
            'total_events': int,
            'total_fatalities': int,
            'by_type': [{'type': str, 'count': int}, ...],
            'top_countries': [{'country': str, 'count': int}, ...],
            'updated_at': ISO timestamp,
            'source': 'UCDP' (ou 'MultiConflictAggregator')
        }
        """
        # Priorité: utiliser l'aggregator multi-sources s'il est disponible
        if self.aggregator:
            try:
                logger.info(f"[ConflictService] Appel MultiConflictAggregator get_aggregated_summary(days={days})")
                result = self.aggregator.get_aggregated_summary(days=days)

                if result.get('success'):
                    logger.info(f"[ConflictService] Aggregator result: total_events={result.get('total_events')}")

                    # S'assurer que le format correspond exactement à celui attendu
                    formatted_result = {
                        'success': True,
                        'period_days': days,
                        'total_events': result.get('total_events', 0),
                        'total_fatalities': result.get('total_fatalities', 0),
                        'by_type': result.get('by_type', []),
                        'top_countries': result.get('top_countries', []),
                        'updated_at': result.get('updated_at', datetime.now().isoformat()),
                        'source': result.get('source', 'MultiConflictAggregator')
                    }

                    # Ajouter les métadonnées si présentes (pour debug)
                    if '_meta' in result:
                        formatted_result['_meta'] = result['_meta']

                    return formatted_result
                else:
                    logger.warning(f"[ConflictService] Aggregator erreur: {result.get('error')}")
                    # Fallback sur UCDP

            except Exception as e:
                logger.error(f"[ConflictService] Erreur avec aggregator: {e}")
                # Fallback sur UCDP

        # Fallback sur UCDP seul (comportement original)
        if not self.ucdp:
            return {
                'success': False,
                'total_events': 0,
                'total_fatalities': 0,
                'by_type': [],
                'message': 'Service de conflits non disponible'
            }

        try:
            # Vider le cache UCDP avant chaque appel pour avoir des données fraîches
            _clear_ucdp_cache()

            # Récupérer les données UCDP
            logger.info(f"[ConflictService] Appel UCDP get_recent_conflicts(days={days}) (fallback)")
            result = self.ucdp.get_recent_conflicts(days=days, limit=500)
            logger.info(f"[ConflictService] UCDP result: success={result.get('success')}, total_events={result.get('total_events')}")

            if not result.get('success'):
                logger.warning(f"[ConflictService] UCDP erreur: {result.get('error')}")
                return self._get_fallback_summary(days)

            events = result.get('events', [])
            stats = result.get('statistics', {})
            logger.info(f"[ConflictService] Parsed: events={len(events)}, stats.total={stats.get('total')}")

            # Transformer by_type dict en liste (format ACLED)
            by_type_dict = stats.get('by_type', {})
            by_type_list = self._dict_to_type_list(by_type_dict)

            # Transformer by_country dict en liste
            by_country_dict = stats.get('by_country', {})
            top_countries = [
                {'country': k, 'count': v}
                for k, v in sorted(by_country_dict.items(), key=lambda x: x[1], reverse=True)[:10]
            ]

            return {
                'success': True,
                'period_days': days,
                'total_events': stats.get('total', len(events)),
                'total_fatalities': stats.get('total_fatalities', 0),
                'by_type': by_type_list,
                'top_countries': top_countries,
                'updated_at': datetime.now().isoformat(),
                'source': 'UCDP',
                'events_sample': events[:10]  # Échantillon pour debug
            }

        except Exception as e:
            logger.error(f"[ConflictService] Erreur get_security_summary: {e}")
            return self._get_fallback_summary(days)

    def get_hotspots(self, days: int = 7, min_events: int = 5) -> List[Dict[str, Any]]:
        """
        Identifie les zones de forte activité (hotspots).

        Format retourné (par hotspot):
        {
            'country': str,
            'location': str,
            'event_count': int,
            'total_fatalities': int,
            'severity': 'High' | 'Medium' | 'Low',
            'lat': float,
            'lon': float
        }
        """
        events = []

        # Priorité: utiliser l'aggregator multi-sources s'il est disponible
        if self.aggregator:
            try:
                logger.info(f"[ConflictService] Appel MultiConflictAggregator fetch_all_sources(days={days}) pour hotspots")
                result = self.aggregator.fetch_all_sources(days=days)

                if result.get('success'):
                    aggregated_data = result.get('aggregated_data', {})
                    events = aggregated_data.get('events', [])
                    logger.info(f"[ConflictService] Aggregator hotspots: {len(events)} événements")
                else:
                    logger.warning(f"[ConflictService] Aggregator erreur pour hotspots: {result.get('error')}")
                    # Fallback sur UCDP

            except Exception as e:
                logger.error(f"[ConflictService] Erreur avec aggregator pour hotspots: {e}")
                # Fallback sur UCDP

        # Fallback sur UCDP seul si pas d'événements de l'aggregator
        if not events and self.ucdp:
            try:
                result = self.ucdp.get_recent_conflicts(days=days, limit=1000)

                if not result.get('success'):
                    return []

                events = result.get('events', [])
                logger.info(f"[ConflictService] UCDP hotspots: {len(events)} événements (fallback)")

            except Exception as e:
                logger.error(f"[ConflictService] Erreur UCDP pour hotspots: {e}")
                return []

        # Si toujours pas d'événements
        if not events:
            logger.warning("[ConflictService] Aucun événement disponible pour hotspots")
            return []

        try:
            # Agréger par pays/location
            hotspots_data = defaultdict(lambda: {
                'events': [],
                'fatalities': 0,
                'locations': set()
            })

            for event in events:
                country = event.get('country', 'Unknown')
                location = event.get('location', '')
                fatalities = event.get('fatalities', 0)

                hotspots_data[country]['events'].append(event)
                hotspots_data[country]['fatalities'] += fatalities
                if location:
                    hotspots_data[country]['locations'].add(location)

            # Filtrer et formater les hotspots
            hotspots = []
            for country, data in hotspots_data.items():
                event_count = len(data['events'])
                if event_count >= min_events:
                    # Calculer la sévérité
                    severity = 'High' if event_count >= 20 or data['fatalities'] >= 50 else \
                               'Medium' if event_count >= 10 or data['fatalities'] >= 20 else 'Low'

                    # Prendre les coordonnées du premier événement avec lat/lon
                    lat, lon = None, None
                    for evt in data['events']:
                        if evt.get('latitude') and evt.get('longitude'):
                            lat = evt['latitude']
                            lon = evt['longitude']
                            break

                    hotspots.append({
                        'country': country,
                        'location': ', '.join(list(data['locations'])[:3]),
                        'event_count': event_count,
                        'total_fatalities': data['fatalities'],
                        'severity': severity,
                        'lat': lat,
                        'lng': lon,
                        'count': event_count
                    })

            # Trier par nombre d'événements
            hotspots.sort(key=lambda x: x['event_count'], reverse=True)

            return hotspots[:20]  # Top 20

        except Exception as e:
            logger.error(f"[ConflictService] Erreur get_hotspots: {e}")
            return []

    def get_recent_events(self, days: int = 7, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Retourne les événements récents au format ACLED.

        Format retourné (par événement):
        {
            'id': str,
            'event_type': str,
            'country': str,
            'location': str,
            'latitude': float,
            'longitude': float,
            'date': str (YYYY-MM-DD),
            'fatalities': int,
            'actors': dict or str,
            'source': str
        }
        """
        events = []

        # Priorité: utiliser l'aggregator multi-sources s'il est disponible
        if self.aggregator:
            try:
                logger.info(f"[ConflictService] Appel MultiConflictAggregator fetch_all_sources(days={days}) pour événements récents")
                result = self.aggregator.fetch_all_sources(days=days)

                if result.get('success'):
                    aggregated_data = result.get('aggregated_data', {})
                    raw_events = aggregated_data.get('events', [])[:limit]  # Appliquer la limite
                    logger.info(f"[ConflictService] Aggregator events: {len(raw_events)} événements")

                    # Convertir au format ACLED
                    for event in raw_events:
                        # Gérer le format d'acteurs (peut être string ou dict)
                        actors = event.get('actors', 'Unknown')
                        if isinstance(actors, dict):
                            actors_dict = actors
                        elif isinstance(actors, str):
                            if ' vs ' in actors:
                                parts = actors.split(' vs ')
                                actors_dict = {
                                    'actor1': parts[0] if len(parts) > 0 else '',
                                    'actor2': parts[1] if len(parts) > 1 else ''
                                }
                            else:
                                actors_dict = {'actor1': actors, 'actor2': ''}
                        else:
                            actors_dict = {'actor1': 'Unknown', 'actor2': ''}

                        formatted = {
                            'id': event.get('id', f"agg_{hash(str(event))}"),
                            'event_type': self._map_event_type(event.get('event_type', '')),
                            'sub_event_type': event.get('event_type', ''),  # Type original
                            'country': event.get('country', ''),
                            'location': event.get('location', ''),
                            'latitude': event.get('latitude'),
                            'longitude': event.get('longitude'),
                            'date': event.get('date', '')[:10] if event.get('date') else '',
                            'fatalities': event.get('fatalities', 0),
                            'actors': actors_dict,
                            'source': event.get('source', 'Unknown'),
                            'timestamp': event.get('timestamp', datetime.now().isoformat()),
                            '_source': event.get('_source', 'unknown'),  # Métadonnées internes
                            '_confidence': event.get('confidence', 0.5)
                        }
                        events.append(formatted)

                else:
                    logger.warning(f"[ConflictService] Aggregator erreur pour événements récents: {result.get('error')}")
                    # Fallback sur UCDP

            except Exception as e:
                logger.error(f"[ConflictService] Erreur avec aggregator pour événements récents: {e}")
                # Fallback sur UCDP

        # Fallback sur UCDP seul si pas d'événements de l'aggregator
        if not events and self.ucdp:
            try:
                result = self.ucdp.get_recent_conflicts(days=days, limit=limit)

                if not result.get('success'):
                    return []

                raw_events = result.get('events', [])

                # Adapter le format au format ACLED attendu
                for event in raw_events:
                    events.append({
                        'id': f"ucdp_{event.get('id', '')}",
                        'event_type': self._map_event_type(event.get('event_type', '')),
                        'sub_event_type': event.get('event_type', ''),  # Type original
                        'country': event.get('country', ''),
                        'location': event.get('location', ''),
                        'latitude': event.get('latitude'),
                        'longitude': event.get('longitude'),
                        'date': event.get('date', '')[:10] if event.get('date') else '',
                        'fatalities': event.get('fatalities', 0),
                        'actors': {
                            'actor1': event.get('actors', '').split(' vs ')[0] if ' vs ' in str(event.get('actors', '')) else event.get('actors', ''),
                            'actor2': event.get('actors', '').split(' vs ')[1] if ' vs ' in str(event.get('actors', '')) else ''
                        },
                        'source': 'UCDP',
                        'timestamp': event.get('timestamp', datetime.now().isoformat())
                    })

                logger.info(f"[ConflictService] UCDP events: {len(events)} événements (fallback)")

            except Exception as e:
                logger.error(f"[ConflictService] Erreur UCDP pour événements récents: {e}")
                return []

        return events[:limit]  # Appliquer la limite finale

    def get_events_by_country(self, country_code: str, days: int = 30, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Retourne les événements pour un pays spécifique.
        Note: UCDP utilise des noms de pays, pas des codes ISO.
        """
        # Mapping codes ISO vers noms de pays (les plus courants)
        country_names = {
            'SYR': 'Syria', 'UKR': 'Ukraine', 'YEM': 'Yemen', 'AFG': 'Afghanistan',
            'IRQ': 'Iraq', 'SOM': 'Somalia', 'SDN': 'Sudan', 'ETH': 'Ethiopia',
            'NGA': 'Nigeria', 'MLI': 'Mali', 'BFA': 'Burkina Faso', 'NER': 'Niger',
            'COD': 'DR Congo', 'CAF': 'Central African Republic', 'MOZ': 'Mozambique',
            'MYA': 'Myanmar', 'PAK': 'Pakistan', 'IND': 'India', 'COL': 'Colombia',
            'MEX': 'Mexico', 'PHL': 'Philippines', 'THA': 'Thailand'
        }

        country_name = country_names.get(country_code.upper(), country_code)

        # Récupérer tous les événements et filtrer
        all_events = self.get_recent_events(days=days, limit=500)

        return [
            e for e in all_events
            if country_name.lower() in e.get('country', '').lower()
        ][:limit]

    def _dict_to_type_list(self, by_type_dict: Dict[str, int]) -> List[Dict[str, Any]]:
        """
        Convertit un dict {type: count} en liste [{type, count}]
        avec mapping des types UCDP vers types ACLED.
        """
        # Agréger par type mappé
        aggregated = defaultdict(int)
        for ucdp_type, count in by_type_dict.items():
            acled_type = self._map_event_type(ucdp_type)
            aggregated[acled_type] += count

        # Convertir en liste triée
        type_list = [
            {'type': t, 'count': c}
            for t, c in sorted(aggregated.items(), key=lambda x: x[1], reverse=True)
        ]

        return type_list

    def _map_event_type(self, ucdp_type: str) -> str:
        """Mappe un type UCDP vers un type ACLED-like"""
        return self.EVENT_TYPE_MAPPING.get(ucdp_type, ucdp_type)

    def _get_fallback_summary(self, days: int) -> Dict[str, Any]:
        """Fallback structurel — aucune donnee inventee, success=False, is_fallback=True."""
        return {
            'success': False,
            'is_fallback': True,
            'period_days': days,
            'total_events': 0,
            'total_fatalities': 0,
            'by_type': [],
            'top_countries': [],
            'updated_at': datetime.now().isoformat(),
            'source': 'Fallback — aucune source disponible',
            'message': 'Donnees de conflits temporairement indisponibles (UCDP, GDELT, ACLED injoignables)'
        }


# Singleton
_conflict_service = None

def get_conflict_service(aggregator=None, ucdp_connector=None, acled_connector=None) -> ConflictService:
    """Retourne l'instance singleton du ConflictService"""
    global _conflict_service
    if _conflict_service is None:
        _conflict_service = ConflictService(
            aggregator=aggregator,
            ucdp_connector_ext=ucdp_connector,
            acled_connector_ext=acled_connector
        )
    return _conflict_service


# Export pour compatibilité
__all__ = ['ConflictService', 'get_conflict_service']
