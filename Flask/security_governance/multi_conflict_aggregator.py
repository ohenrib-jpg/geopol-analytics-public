"""
MultiConflictAggregator - Agrégation intelligente multi-sources pour les conflits
Intègre UCDP, GDELT, RSS, ACLED avec pondérations et déduplication
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict
import concurrent.futures
import time

logger = logging.getLogger(__name__)


class MultiConflictAggregator:
    """
    Agrégateur multi-sources pour les données de conflits
    Sources avec pondérations configurables:
    - UCDP (0.6): données structurées fiables
    - GDELT conflict events (0.2): fraîcheur horaire
    - RSS Conflict analysis (0.15): analyse textuelle
    - ACLED (0.05): si credentials disponibles
    """

    # Pondérations par défaut des sources
    DEFAULT_WEIGHTS = {
        'ucdp': 0.50,      # Uppsala Conflict Data Program
        'gdelt': 0.20,     # GDELT conflict events
        'rss': 0.15,       # RSS conflict analysis
        'acled': 0.15      # ACLED HDX (promu: gratuit, fiable, hebdomadaire)
    }

    # TTL de cache par source (en secondes)
    CACHE_TTL = {
        'ucdp': 3600,      # 1 heure
        'gdelt': 1800,     # 30 minutes
        'rss': 21600,      # 6 heures (analyse lourde)
        'acled': 3600      # 1 heure
    }

    # Rayon de déduplication géographique (en km)
    DEDUP_GEO_RADIUS_KM = 50
    # Fenêtre temporelle de déduplication (en heures)
    DEDUP_TIME_WINDOW_HOURS = 24

    def __init__(self, ucdp_connector=None, gdelt_connector=None,
                 conflict_rss_analyzer=None, acled_connector=None,
                 weights: Optional[Dict[str, float]] = None):
        """
        Initialise l'agrégateur avec les connecteurs disponibles

        Args:
            ucdp_connector: Connecteur UCDP
            gdelt_connector: Connecteur GDELT (GDELTStructuredConnector)
            conflict_rss_analyzer: Analyseur RSS conflits
            acled_connector: Connecteur ACLED
            weights: Pondérations personnalisées (somme doit être 1.0)
        """
        self.ucdp = ucdp_connector
        self.gdelt = gdelt_connector
        self.rss = conflict_rss_analyzer
        self.acled = acled_connector

        # Vérifier les pondérations
        if weights:
            total = sum(weights.values())
            if abs(total - 1.0) > 0.01:
                logger.warning(f"Pondérations {weights} ne somment pas à 1.0 (={total}), normalisation")
                weights = {k: v/total for k, v in weights.items()}
            self.weights = weights
        else:
            self.weights = self.DEFAULT_WEIGHTS.copy()

        # Ajuster les pondérations basées sur la disponibilité des sources
        self._adjust_weights_for_availability()

        logger.info(f"[OK] MultiConflictAggregator initialisé avec poids: {self.weights}")

    def _adjust_weights_for_availability(self):
        """Ajuste les pondérations en fonction de la disponibilité des sources"""
        available_sources = {}

        if self.ucdp:
            available_sources['ucdp'] = self.weights.get('ucdp', 0)
        if self.gdelt:
            available_sources['gdelt'] = self.weights.get('gdelt', 0)
        if self.rss:
            available_sources['rss'] = self.weights.get('rss', 0)
        if self.acled:
            available_sources['acled'] = self.weights.get('acled', 0)

        # Si aucune source disponible
        if not available_sources:
            logger.error("Aucune source disponible pour MultiConflictAggregator")
            return

        # Redistribuer les poids des sources disponibles
        total_available = sum(available_sources.values())
        if total_available == 0:
            # Distribution égale si tous poids à 0
            for source in available_sources:
                available_sources[source] = 1.0 / len(available_sources)
        else:
            # Normaliser pour sommer à 1.0
            for source in available_sources:
                available_sources[source] /= total_available

        self.weights = available_sources
        logger.info(f"[ADJUST] Poids ajustés: {self.weights}")

    def fetch_all_sources(self, days: int = 7, timeout_per_source: int = 30) -> Dict[str, Any]:
        """
        Récupère les données de toutes les sources en parallèle

        Args:
            days: Nombre de jours à couvrir
            timeout_per_source: Timeout par source (secondes)

        Returns:
            Données agrégées avec métadonnées de provenance
        """
        start_time = time.time()
        source_results = {}

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = {}

            # UCDP
            if self.ucdp:
                futures['ucdp'] = executor.submit(
                    self._fetch_ucdp_data, days, timeout_per_source
                )

            # GDELT Conflict
            if self.gdelt:
                futures['gdelt'] = executor.submit(
                    self._fetch_gdelt_data, days, timeout_per_source
                )

            # RSS Conflict
            if self.rss:
                futures['rss'] = executor.submit(
                    self._fetch_rss_data, days, timeout_per_source
                )

            # ACLED
            if self.acled:
                futures['acled'] = executor.submit(
                    self._fetch_acled_data, days, timeout_per_source
                )

            # Collecter les résultats
            for source, future in futures.items():
                try:
                    result = future.result(timeout=timeout_per_source + 5)
                    source_results[source] = result
                    logger.info(f"[SOURCE] {source}: {result.get('status', 'unknown')}")
                except concurrent.futures.TimeoutError:
                    logger.warning(f"[TIMEOUT] Source {source} timeout après {timeout_per_source}s")
                    source_results[source] = {
                        'status': 'timeout',
                        'error': f'Timeout après {timeout_per_source} secondes'
                    }
                except Exception as e:
                    logger.error(f"[ERROR] Source {source} erreur: {e}")
                    source_results[source] = {
                        'status': 'error',
                        'error': str(e)
                    }

        # Traiter les résultats
        processed_results = self._process_source_results(source_results, days)
        processing_time = time.time() - start_time

        return {
            'success': True,
            'processing_time_seconds': processing_time,
            'period_days': days,
            'sources_used': list(source_results.keys()),
            'source_results': source_results,
            'aggregated_data': processed_results,
            'weights_used': self.weights,
            'timestamp': datetime.now().isoformat()
        }

    def _fetch_ucdp_data(self, days: int, timeout: int) -> Dict[str, Any]:
        """Récupère les données UCDP directement via le connecteur (PAS via ConflictService pour éviter boucle infinie)"""
        try:
            # IMPORTANT: NE PAS appeler get_conflict_service() ici !
            # ConflictService.get_recent_events() rappelle self.aggregator.fetch_all_sources()
            # ce qui provoquerait une récursion infinie de threads.
            if not self.ucdp:
                return {'status': 'unavailable', 'error': 'UCDP connector not available'}

            result = self.ucdp.get_recent_conflicts(days=days, limit=500)

            if not result.get('success'):
                return {'status': 'error', 'error': result.get('error', 'UCDP fetch failed'), 'source': 'UCDP'}

            raw_events = result.get('events', [])

            return {
                'status': 'success',
                'events_count': len(raw_events),
                'events': raw_events,
                'source': 'UCDP',
                'freshness': 'daily'
            }

        except Exception as e:
            logger.error(f"[UCDP] Erreur: {e}")
            return {'status': 'error', 'error': str(e), 'source': 'UCDP'}

    def _fetch_gdelt_data(self, days: int, timeout: int) -> Dict[str, Any]:
        """Récupère les données GDELT Conflict"""
        try:
            if not self.gdelt:
                return {'status': 'unavailable', 'error': 'GDELT connector not available'}

            result = self.gdelt.get_conflict_events(days=days, limit=200)

            if result.get('success'):
                return {
                    'status': 'success',
                    'events_count': result.get('events_count', 0),
                    'events': result.get('events', []),
                    'source': 'GDELT Conflict',
                    'freshness': 'hourly'
                }
            else:
                return {
                    'status': 'error',
                    'error': result.get('error', 'Unknown error'),
                    'source': 'GDELT Conflict'
                }

        except Exception as e:
            logger.error(f"[GDELT] Erreur: {e}")
            return {'status': 'error', 'error': str(e), 'source': 'GDELT Conflict'}

    def _fetch_rss_data(self, days: int, timeout: int) -> Dict[str, Any]:
        """Récupère les données RSS Conflict"""
        try:
            if not self.rss:
                return {'status': 'unavailable', 'error': 'RSS analyzer not available'}

            result = self.rss.extract_conflict_events(days=days, min_confidence=0.7)

            if result.get('success'):
                # Convertir le format RSS au format événement standard
                events = self._convert_rss_to_events(result)
                return {
                    'status': 'success',
                    'events_count': len(events),
                    'events': events,
                    'source': 'RSS Conflict Analysis',
                    'freshness': '6h',
                    'analysis_metadata': {
                        'conflict_articles_count': result.get('conflict_articles_count', 0),
                        'avg_confidence': result.get('severity_metrics', {}).get('avg_confidence', 0)
                    }
                }
            else:
                return {
                    'status': 'error',
                    'error': result.get('error', 'Unknown error'),
                    'source': 'RSS Conflict Analysis'
                }

        except Exception as e:
            logger.error(f"[RSS] Erreur: {e}")
            return {'status': 'error', 'error': str(e), 'source': 'RSS Conflict Analysis'}

    def _fetch_acled_data(self, days: int, timeout: int) -> Dict[str, Any]:
        """Récupère les données ACLED via HDX (gratuit, sans authentification)"""
        try:
            if not self.acled:
                return {'status': 'unavailable', 'error': 'ACLED connector not available'}

            # ACLED HDX n'a pas besoin de credentials
            months = max(1, days // 30 + 1)
            if hasattr(self.acled, 'get_recent_conflicts'):
                result = self.acled.get_recent_conflicts(months=months)
            elif hasattr(self.acled, 'get_conflicts'):
                # Fallback ACLEDConnector (API directe) — interface différente
                events = self.acled.get_conflicts(days=days, limit=100)
                result = {'success': bool(events), 'total_events': len(events or []),
                          'events_sample': events or [], 'top_countries': []}
            else:
                return {'status': 'error', 'error': 'ACLED connector incompatible', 'source': 'ACLED'}

            if not result.get('success'):
                return {'status': 'error', 'error': result.get('error', 'ACLED fetch failed'), 'source': 'ACLED'}

            # Convertir le format HDX au format événement standard
            events = self._convert_hdx_to_events(result)

            return {
                'status': 'success',
                'events_count': len(events),
                'events': events,
                'source': 'ACLED HDX',
                'freshness': 'weekly',
                'total_events_raw': result.get('total_events', 0),
                'total_fatalities_raw': result.get('total_fatalities', 0)
            }

        except Exception as e:
            logger.error(f"[ACLED] Erreur: {e}")
            return {'status': 'error', 'error': str(e), 'source': 'ACLED'}

    def _convert_hdx_to_events(self, hdx_result: Dict) -> List[Dict]:
        """Convertit le format HDX ACLED au format événement standard du MultiConflictAggregator"""
        events = []
        events_sample = hdx_result.get('events_sample', [])

        for sample in events_sample:
            event = {
                'id': sample.get('id', f"hdx_{hash(sample.get('country', '') + sample.get('location', ''))}"),
                'event_type': sample.get('event_type', 'Political Violence'),
                'country': sample.get('country', 'Unknown'),
                'location': sample.get('location', 'Unknown'),
                'latitude': sample.get('latitude'),
                'longitude': sample.get('longitude'),
                'date': sample.get('date', datetime.now().strftime('%Y-%m-%d')),
                'fatalities': sample.get('fatalities', 0),
                'actors': 'Various',
                'source': 'ACLED HDX',
                'confidence': 0.85,  # ACLED est une source fiable
                'description': sample.get('description', ''),
                'categories': ['armed_conflict']
            }
            events.append(event)

        # Si pas d'events_sample, utiliser les données agrégées par pays
        if not events_sample:
            by_country = hdx_result.get('by_country', {})
            top_countries = hdx_result.get('top_countries', [])
            for country_data in top_countries:
                country = country_data.get('country', 'Unknown')
                event = {
                    'id': f"hdx_agg_{country.replace(' ', '_').lower()}",
                    'event_type': 'Political Violence',
                    'country': country,
                    'location': country,
                    'latitude': None,
                    'longitude': None,
                    'date': datetime.now().strftime('%Y-%m-%d'),
                    'fatalities': country_data.get('fatalities', 0),
                    'actors': 'Various',
                    'source': 'ACLED HDX',
                    'confidence': 0.85,
                    'description': f"{country_data.get('count', 0)} events in {country}",
                    'categories': ['armed_conflict']
                }
                events.append(event)

        return events

    def _convert_rss_to_events(self, rss_result: Dict) -> List[Dict]:
        """Convertit le format RSS Conflict au format événement standard"""
        events = []
        sample_articles = rss_result.get('sample_articles', [])

        for article in sample_articles:
            event = {
                'id': f"rss_{article.get('title', '')[:20].replace(' ', '_')}",
                'event_type': article.get('event_type', 'Unknown'),
                'country': article.get('country', 'Unknown'),
                'location': article.get('country', 'Unknown'),  # RSS n'a pas de localisation précise
                'latitude': None,
                'longitude': None,
                'date': datetime.now().strftime('%Y-%m-%d'),
                'fatalities': 0,  # RSS ne peut pas estimer les victimes
                'actors': 'Unknown',
                'source': 'RSS Analysis',
                'confidence': article.get('confidence', 0.5),
                'categories': article.get('categories', []),
                'title': article.get('title', '')
            }
            events.append(event)

        return events

    def _process_source_results(self, source_results: Dict[str, Dict], days: int) -> Dict[str, Any]:
        """
        Traite et fusionne les résultats de toutes les sources

        Args:
            source_results: Résultats par source
            days: Période en jours

        Returns:
            Données agrégées et fusionnées
        """
        # Collecter tous les événements de toutes les sources
        all_events = []
        source_metadata = {}

        for source, result in source_results.items():
            if result.get('status') == 'success':
                events = result.get('events', [])
                for event in events:
                    # Ajouter des métadonnées de source
                    event['_source'] = source
                    event['_source_weight'] = self.weights.get(source, 0)
                    event['_freshness'] = result.get('freshness', 'unknown')
                    all_events.append(event)

                source_metadata[source] = {
                    'events_count': len(events),
                    'weight': self.weights.get(source, 0),
                    'freshness': result.get('freshness', 'unknown')
                }
            else:
                source_metadata[source] = {
                    'status': result.get('status'),
                    'error': result.get('error'),
                    'weight': self.weights.get(source, 0)
                }

        # Déduplication et fusion
        if all_events:
            deduped_events = self._deduplicate_and_merge_events(all_events)
        else:
            deduped_events = []

        # Statistiques agrégées
        stats = self._calculate_aggregate_statistics(deduped_events, days)

        return {
            'events': deduped_events,
            'total_events': len(deduped_events),
            'by_source': source_metadata,
            'statistics': stats,
            'deduplication_applied': len(all_events) - len(deduped_events) if all_events else 0
        }

    def _deduplicate_and_merge_events(self, events: List[Dict]) -> List[Dict]:
        """
        Déduplique et fusionne les événements similaires

        Args:
            events: Liste d'événements de différentes sources

        Returns:
            Liste dédupliquée
        """
        if not events:
            return []

        # Grouper les événements par proximité géographique et temporelle
        groups = []
        used_indices = set()

        for i, event1 in enumerate(events):
            if i in used_indices:
                continue

            group = [i]
            used_indices.add(i)

            for j, event2 in enumerate(events[i+1:], start=i+1):
                if j in used_indices:
                    continue

                if self._are_events_similar(event1, event2):
                    group.append(j)
                    used_indices.add(j)

            groups.append(group)

        # Fusionner les événements de chaque groupe
        merged_events = []
        for group_indices in groups:
            if len(group_indices) == 1:
                # Pas de fusion nécessaire
                merged_events.append(events[group_indices[0]])
            else:
                # Fusionner les événements similaires
                group_events = [events[idx] for idx in group_indices]
                merged = self._merge_similar_events(group_events)
                merged_events.append(merged)

        return merged_events

    def _are_events_similar(self, event1: Dict, event2: Dict) -> bool:
        """
        Détermine si deux événements sont similaires (potentiellement le même)

        Critères:
        1. Proximité géographique (rayon de 50km)
        2. Proximité temporelle (±24h)
        3. Similarité sémantique (types d'événements, pays)
        """
        # Vérifier le pays
        country1 = event1.get('country', '').lower()
        country2 = event2.get('country', '').lower()
        if country1 != country2 and country1 not in country2 and country2 not in country1:
            return False

        # Vérifier les coordonnées si disponibles
        lat1, lon1 = event1.get('latitude'), event1.get('longitude')
        lat2, lon2 = event2.get('latitude'), event2.get('longitude')

        if lat1 and lon1 and lat2 and lon2:
            distance = self._calculate_distance(lat1, lon1, lat2, lon2)
            if distance > self.DEDUP_GEO_RADIUS_KM:
                return False

        # Vérifier la date
        date1 = event1.get('date', '')
        date2 = event2.get('date', '')

        if date1 and date2:
            try:
                dt1 = datetime.fromisoformat(date1.replace('Z', '+00:00'))
                dt2 = datetime.fromisoformat(date2.replace('Z', '+00:00'))
                time_diff = abs((dt1 - dt2).total_seconds()) / 3600  # heures

                if time_diff > self.DEDUP_TIME_WINDOW_HOURS:
                    return False
            except (ValueError, TypeError):
                # Si parsing échoue, ignorer la vérification temporelle
                pass

        # Vérifier le type d'événement (peut être int pour UCDP type_of_violence)
        type1 = str(event1.get('event_type', '')).lower()
        type2 = str(event2.get('event_type', '')).lower()

        type_similarity = self._calculate_type_similarity(type1, type2)
        if type_similarity < 0.5:
            return False

        return True

    def _calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calcule la distance en km entre deux points (formule Haversine simplifiée)"""
        from math import radians, cos, sin, asin, sqrt

        # Convertir degrés en radians
        lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])

        # Différences
        dlat = lat2 - lat1
        dlon = lon2 - lon1

        # Formule Haversine
        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        c = 2 * asin(min(1, sqrt(a)))

        # Rayon de la Terre en km
        r = 6371
        return c * r

    def _calculate_type_similarity(self, type1: str, type2: str) -> float:
        """Calcule la similarité entre deux types d'événements"""
        if not type1 or not type2:
            return 0.5

        if type1 == type2:
            return 1.0

        # Groupes de types similaires
        type_groups = {
            'battles': ['battles', 'combat', 'armed conflict', 'war'],
            'violence_civilians': ['violence against civilians', 'atrocity', 'massacre', 'war crime'],
            'explosions': ['explosions/remote violence', 'terrorism', 'bombing', 'airstrike'],
            'protests': ['protests', 'riots', 'civil unrest']
        }

        # Trouver les groupes
        group1 = None
        group2 = None

        for group_name, types in type_groups.items():
            if any(t in type1 for t in types):
                group1 = group_name
            if any(t in type2 for t in types):
                group2 = group_name

        if group1 == group2:
            return 0.8
        elif group1 and group2:
            return 0.3
        else:
            return 0.5

    def _merge_similar_events(self, events: List[Dict]) -> Dict:
        """
        Fusionne plusieurs événements similaires en un seul

        Args:
            events: Liste d'événements similaires

        Returns:
            Événement fusionné
        """
        if not events:
            return {}

        # Prendre le premier événement comme base
        merged = events[0].copy()

        # Liste des sources
        sources = [e.get('_source', 'unknown') for e in events]
        merged['_sources'] = list(set(sources))

        # Calculer la confiance moyenne pondérée
        weights = [self.weights.get(source, 0.1) for source in sources]
        confidences = [e.get('confidence', 0.5) for e in events]

        _wsum = sum(weights)
        weighted_confidence = sum(w * c for w, c in zip(weights, confidences)) / _wsum if _wsum > 0 else 0.5
        merged['confidence'] = min(1.0, weighted_confidence * 1.1)  # Bonus pour corroboration

        # Nombre de sources corroborantes
        merged['_corroboration_count'] = len(events)

        # Types d'événements (prendre le plus fréquent)
        event_types = [e.get('event_type', 'Unknown') for e in events]
        from collections import Counter
        most_common_type = Counter(event_types).most_common(1)[0][0]
        merged['event_type'] = most_common_type

        # Estimer les victimes (maximum des estimations)
        fatalities = [e.get('fatalities', 0) for e in events]
        merged['fatalities'] = max(fatalities) if fatalities else 0

        # Moyenne des coordonnées si disponibles
        lats = [e.get('latitude') for e in events if e.get('latitude')]
        lons = [e.get('longitude') for e in events if e.get('longitude')]

        if lats and lons:
            merged['latitude'] = sum(lats) / len(lats)
            merged['longitude'] = sum(lons) / len(lons)

        return merged

    def _calculate_aggregate_statistics(self, events: List[Dict], days: int) -> Dict[str, Any]:
        """Calcule les statistiques agrégées sur les événements"""
        if not events:
            return {
                'total_events': 0,
                'estimated_fatalities': 0,
                'countries_affected': 0,
                'event_types': {},
                'threat_level': 'low'
            }

        # Compter par pays
        by_country = defaultdict(int)
        by_type = defaultdict(int)
        total_fatalities = 0

        for event in events:
            country = event.get('country', 'Unknown')
            event_type = event.get('event_type', 'Unknown')
            fatalities = event.get('fatalities', 0)

            by_country[country] += 1
            by_type[event_type] += 1
            total_fatalities += fatalities

        # Pays les plus affectés
        top_countries = sorted(by_country.items(), key=lambda x: x[1], reverse=True)[:10]

        # Niveau de menace basé sur le nombre d'événements
        threat_level = 'low'
        event_count = len(events)
        if event_count > 100:
            threat_level = 'critical'
        elif event_count > 50:
            threat_level = 'high'
        elif event_count > 20:
            threat_level = 'medium'

        return {
            'total_events': event_count,
            'estimated_fatalities': total_fatalities,
            'countries_affected': len(by_country),
            'by_country': dict(by_country),
            'by_type': dict(by_type),
            'top_countries': [{'country': c, 'count': n} for c, n in top_countries],
            'threat_level': threat_level,
            'avg_confidence': sum(e.get('confidence', 0.5) for e in events) / len(events) if events else 0,
            'avg_corroboration': sum(e.get('_corroboration_count', 1) for e in events) / len(events) if events else 1
        }

    def get_aggregated_summary(self, days: int = 7) -> Dict[str, Any]:
        """
        Retourne un résumé agrégé au format compatible ConflictService

        Args:
            days: Nombre de jours

        Returns:
            Résumé au format attendu par le frontend
        """
        aggregated = self.fetch_all_sources(days=days)

        if not aggregated.get('success'):
            return {
                'success': False,
                'error': aggregated.get('error', 'Unknown error'),
                'period_days': days
            }

        aggregated_data = aggregated.get('aggregated_data', {})
        stats = aggregated_data.get('statistics', {})

        # Formater au format ConflictService
        return {
            'success': True,
            'period_days': days,
            'total_events': stats.get('total_events', 0),
            'total_fatalities': stats.get('estimated_fatalities', 0),
            'by_type': [
                {'type': event_type, 'count': count}
                for event_type, count in stats.get('by_type', {}).items()
            ],
            'top_countries': stats.get('top_countries', []),
            'updated_at': datetime.now().isoformat(),
            'source': 'MultiConflictAggregator',
            '_meta': {
                'sources_used': aggregated.get('sources_used', []),
                'weights': aggregated.get('weights_used', {}),
                'processing_time': aggregated.get('processing_time_seconds', 0),
                'deduplication_count': aggregated_data.get('deduplication_applied', 0)
            }
        }

    def get_availability_report(self) -> Dict[str, Any]:
        """
        Retourne un rapport de disponibilité des sources

        Returns:
            Statut de chaque source avec métriques
        """
        report = {
            'timestamp': datetime.now().isoformat(),
            'sources': {}
        }

        # Tester chaque source
        sources_to_test = [
            ('ucdp', self.ucdp, self._test_ucdp_availability),
            ('gdelt', self.gdelt, self._test_gdelt_availability),
            ('rss', self.rss, self._test_rss_availability),
            ('acled', self.acled, self._test_acled_availability)
        ]

        for source_name, connector, test_func in sources_to_test:
            if connector:
                try:
                    status = test_func()
                    report['sources'][source_name] = {
                        'available': True,
                        'weight': self.weights.get(source_name, 0),
                        **status
                    }
                except Exception as e:
                    report['sources'][source_name] = {
                        'available': False,
                        'error': str(e),
                        'weight': self.weights.get(source_name, 0)
                    }
            else:
                report['sources'][source_name] = {
                    'available': False,
                    'error': 'Connector not configured',
                    'weight': self.weights.get(source_name, 0)
                }

        # Calculer la disponibilité globale
        available_count = sum(1 for s in report['sources'].values() if s.get('available'))
        total_count = len(report['sources'])
        report['overall_availability'] = available_count / total_count if total_count > 0 else 0

        return report

    def _test_ucdp_availability(self) -> Dict[str, Any]:
        """Teste la disponibilité d'UCDP (directement via connecteur, pas via ConflictService)"""
        try:
            return {
                'status': 'available' if self.ucdp else 'unavailable',
                'test_time': datetime.now().isoformat()
            }
        except Exception as e:
            return {'status': 'error', 'error': str(e)}

    def _test_gdelt_availability(self) -> Dict[str, Any]:
        """Teste la disponibilité de GDELT"""
        try:
            # Tester avec une requête simple
            result = self.gdelt.get_conflict_events(days=1, limit=5)
            return {
                'status': 'available' if result.get('success') else 'unavailable',
                'test_time': datetime.now().isoformat(),
                'response_time': result.get('_response_time', 0)
            }
        except Exception as e:
            return {'status': 'error', 'error': str(e)}

    def _test_rss_availability(self) -> Dict[str, Any]:
        """Teste la disponibilité du RSS analyzer"""
        try:
            # Vérifier si la DB est accessible
            if hasattr(self.rss, 'db_manager') and self.rss.db_manager:
                # Test simple
                articles_by_country = self.rss._get_recent_articles_by_country(1)
                return {
                    'status': 'available',
                    'articles_found': sum(len(a) for a in articles_by_country.values()),
                    'test_time': datetime.now().isoformat()
                }
            return {'status': 'unavailable', 'error': 'DB manager not available'}
        except Exception as e:
            return {'status': 'error', 'error': str(e)}

    def _test_acled_availability(self) -> Dict[str, Any]:
        """Teste la disponibilité d'ACLED HDX"""
        try:
            result = self.acled.get_recent_conflicts(months=1)
            return {
                'status': 'available' if result.get('success') else 'unavailable',
                'test_time': datetime.now().isoformat(),
                'total_events': result.get('total_events', 0)
            }
        except Exception as e:
            return {'status': 'error', 'error': str(e)}


# Factory function
def get_multi_conflict_aggregator(
    ucdp_connector=None,
    gdelt_connector=None,
    conflict_rss_analyzer=None,
    acled_connector=None,
    weights=None
) -> MultiConflictAggregator:
    """Retourne une instance de MultiConflictAggregator"""
    return MultiConflictAggregator(
        ucdp_connector=ucdp_connector,
        gdelt_connector=gdelt_connector,
        conflict_rss_analyzer=conflict_rss_analyzer,
        acled_connector=acled_connector,
        weights=weights
    )


# Export
__all__ = ['MultiConflictAggregator', 'get_multi_conflict_aggregator']