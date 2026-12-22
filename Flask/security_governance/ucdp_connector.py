"""
Connecteur UCDP (Uppsala Conflict Data Program) - Données de conflits armés
Source: https://ucdp.uu.se/
API: https://ucdpapi.uu.se/
Données disponibles: Conflits armés, victimes, acteurs, localisations
Alternative open source à ACLED, maintenue par Université d'Uppsala
"""
import requests
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import json
import csv
from io import StringIO

logger = logging.getLogger(__name__)

# Import du cache intelligent
try:
    from .security_cache import cached_connector_method
    CACHE_ENABLED = True
    logger.debug(f"[UCDP] Cache intelligent activé: CACHE_ENABLED={CACHE_ENABLED}")
except ImportError as e:
    CACHE_ENABLED = False
    cached_connector_method = lambda source: lambda func: func  # Décorateur factice
    logger.warning(f"[UCDP] Cache intelligent désactivé: {e}")


class UCDPConnector:
    """
    Connecteur pour l'API UCDP (Uppsala Conflict Data Program)
    Données de conflits armés avec victimes géolocalisées
    """

    # API UCDP endpoints (public API)
    # Documentation: https://ucdp.uu.se/apidocs/
    # Note: L'API UCDP utilise maintenant des versions différentes par endpoint
    BASE_URL = "https://ucdpapi.pcr.uu.se/api"

    # Versions par dataset (mises à jour août 2026)
    # GED (Georeferenced Event Dataset): version 26.1
    # UCDP/PRIO Armed Conflict Dataset: version 26.1
    # Candidate GED (données préliminaires mensuelles): version 26.0.7
    # IMPORTANT: UCDP requiert un token d'acces depuis 2026 (header x-ucdp-access-token)
    GED_VERSION = "26.1"
    ACD_VERSION = "26.1"
    CANDIDATE_VERSION = "26.0.7"

    # Endpoints principaux avec versions correctes
    ENDPOINTS = {
        'conflicts': f"/ucdpprioconflict/{ACD_VERSION}",
        'events': f"/gedevents/{GED_VERSION}",
        'dyadic': f"/dyadic/{ACD_VERSION}",
        'nonstate': f"/nonstate/{ACD_VERSION}",
        'onesided': f"/onesided/{ACD_VERSION}",
        'battledeaths': f"/battledeaths/{ACD_VERSION}",
        'candidate': f"/gedevents/{CANDIDATE_VERSION}"
    }

    # Configuration de timeout et retry
    DEFAULT_TIMEOUT = 15   # Augmenté : UCDP peut être lent
    MAX_RETRIES = 2
    RETRY_DELAY = 1  # secondes

    # Types de conflits UCDP
    CONFLICT_TYPES = {
        1: 'Extra-state conflict',
        2: 'Interstate conflict',
        3: 'Internal conflict',
        4: 'Internationalized internal conflict'
    }

    def __init__(self, timeout: int = None, max_retries: int = None):
        """
        Args:
            timeout: Timeout en secondes pour les requêtes (défaut: 30)
            max_retries: Nombre maximum de tentatives (défaut: 3)
        """
        import os
        self.session = requests.Session()
        # L'API UCDP v24+ requiert un access token (inscription gratuite sur ucdp.uu.se/apidocs/)
        self._access_token = os.getenv('UCDP_ACCESS_TOKEN')
        headers = {
            'User-Agent': 'GEOPOL-Analytics/1.0 (+https://github.com/geopol)',
            'Accept': 'application/json'
        }
        if self._access_token:
            headers['x-ucdp-access-token'] = self._access_token
            logger.info("[UCDP] Token d'accès configuré")
        else:
            logger.warning("[UCDP] Pas de UCDP_ACCESS_TOKEN — API désactivée, utilisation du fallback statique")
        self.session.headers.update(headers)
        self.timeout = timeout or self.DEFAULT_TIMEOUT
        self.max_retries = max_retries or self.MAX_RETRIES
        self.circuit_breaker = {'failures': 0, 'last_failure': None, 'open': False}
        # Cache géré par security_cache.py (cache intelligent externe)
        # self.data_cache = {}  # Ancien cache interne non utilisé

    def _check_circuit_breaker(self) -> bool:
        """
        Vérifie si le circuit breaker est ouvert
        Returns:
            True si la requête peut continuer, False si circuit ouvert
        """
        if not self.circuit_breaker['open']:
            return True

        # Circuit ouvert: vérifier si on peut réessayer (après 60 secondes)
        if self.circuit_breaker['last_failure']:
            elapsed = (datetime.now() - self.circuit_breaker['last_failure']).total_seconds()
            if elapsed > 60:  # Réessayer après 1 minute
                logger.info("[UCDP] Circuit breaker: tentative de récupération")
                self.circuit_breaker['open'] = False
                self.circuit_breaker['failures'] = 0
                return True

        logger.warning("[UCDP] Circuit breaker ouvert - requête bloquée")
        return False

    def _record_failure(self):
        """Enregistre un échec pour le circuit breaker"""
        self.circuit_breaker['failures'] += 1
        self.circuit_breaker['last_failure'] = datetime.now()

        # Ouvrir le circuit après 3 échecs consécutifs
        if self.circuit_breaker['failures'] >= 3:
            self.circuit_breaker['open'] = True
            logger.error("[UCDP] Circuit breaker ouvert après 3 échecs")

    def _record_success(self):
        """Enregistre un succès - réinitialise le circuit breaker"""
        if self.circuit_breaker['failures'] > 0:
            logger.info("[UCDP] Circuit breaker: récupération réussie")
        self.circuit_breaker['failures'] = 0
        self.circuit_breaker['open'] = False

    def _make_request(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Effectue une requête à l'API UCDP avec gestion d'erreurs, retry et circuit breaker
        """
        # Vérifier le circuit breaker
        if not self._check_circuit_breaker():
            return {
                'success': False,
                'error': 'Circuit breaker ouvert - service temporairement indisponible'
            }

        # Construire l'URL - BASE_URL inclut déjà /api
        url = f"{self.BASE_URL}{endpoint}"

        # Nettoyer les paramètres (UCDP n'accepte pas certains formats)
        if params:
            # UCDP utilise des formats de date différents selon l'endpoint
            clean_params = {}
            for key, value in params.items():
                if value is not None:
                    clean_params[key] = value
            params = clean_params
        last_error = None

        # Retry logic
        for attempt in range(self.max_retries):
            try:
                logger.info(f"[UCDP] Requête {endpoint} (tentative {attempt + 1}/{self.max_retries})")
                response = self.session.get(url, params=params, timeout=self.timeout)
                response.raise_for_status()

                data = response.json()
                self._record_success()
                return {'success': True, 'data': data}

            except requests.exceptions.Timeout as e:
                last_error = f"Timeout après {self.timeout}s: {e}"
                logger.warning(f"[UCDP] Timeout {endpoint} (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except requests.exceptions.ConnectionError as e:
                last_error = f"Erreur de connexion: {e}"
                logger.warning(f"[UCDP] Erreur connexion {endpoint} (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except requests.exceptions.HTTPError as e:
                # Ne pas retry sur 4xx (erreur client)
                if response.status_code < 500:
                    last_error = f"Erreur HTTP {response.status_code}: {e}"
                    logger.error(f"[UCDP] Erreur HTTP {response.status_code} - pas de retry")
                    break
                last_error = f"Erreur serveur {response.status_code}: {e}"
                logger.warning(f"[UCDP] Erreur serveur {endpoint} (tentative {attempt + 1})")
                if attempt < self.max_retries - 1:
                    import time
                    time.sleep(self.RETRY_DELAY)
                continue

            except json.JSONDecodeError as e:
                last_error = f"Réponse JSON invalide: {e}"
                logger.error(f"[UCDP] Erreur JSON {endpoint}: {e}")
                break  # Ne pas retry sur erreur JSON

            except Exception as e:
                last_error = f"Erreur inattendue: {e}"
                logger.error(f"[UCDP] Erreur inattendue {endpoint}: {e}")
                break

        # Toutes les tentatives ont échoué
        self._record_failure()
        logger.error(f"[UCDP] Échec après {self.max_retries} tentatives: {last_error}")
        return {'success': False, 'error': last_error}

    def get_candidate_events(self, limit: int = 50) -> Dict[str, Any]:
        """
        Récupère les événements préliminaires depuis l'endpoint candidate UCDP.
        Données plus récentes (non confirmées) — latence 1-3 mois.
        """
        try:
            params = {'pagesize': min(limit, 100)}
            logger.info("[UCDP] Requête endpoint candidate/gedevents")
            result = self._make_request(self.ENDPOINTS['candidate'], params)

            if not result['success']:
                logger.warning(f"[UCDP] Candidate endpoint indisponible: {result.get('error')}")
                return {'success': False, 'events': [], 'error': result.get('error')}

            raw_data = result.get('data', {})
            # Support des deux formats de clés (ancien TotalPages, nouveau totalPages)
            total_pages = raw_data.get('TotalPages') or raw_data.get('totalPages', 0)
            total_count = raw_data.get('TotalCount') or raw_data.get('totalCount', 0)
            events_raw = raw_data.get('Result', raw_data.get('result', []))

            if not events_raw and total_pages > 1:
                # Données sur la dernière page
                last_params = {'pagesize': min(limit, 100), 'page': total_pages - 1}
                last_result = self._make_request(self.ENDPOINTS['candidate'], last_params)
                if last_result.get('success'):
                    last_raw = last_result.get('data', {})
                    events_raw = last_raw.get('Result', last_raw.get('result', []))

            formatted = self._format_events(events_raw[:limit])
            logger.info(f"[UCDP] Candidate: {len(formatted)} événements préliminaires")
            return {
                'success': True,
                'source': 'UCDP Candidate',
                'total_events': len(formatted),
                'total_available': total_count,
                'events': formatted,
                'statistics': self._calculate_conflict_stats(formatted),
            }
        except Exception as e:
            logger.error(f"[UCDP] Erreur get_candidate_events: {e}")
            return {'success': False, 'events': [], 'error': str(e)}

    @cached_connector_method('ucdp')
    def get_recent_conflicts(self, days: int = 30, limit: int = 50) -> Dict[str, Any]:
        """
        Récupère les conflits récents.
        Avec token → API JSON. Sans token → CSV Candidate public → fallback statique.
        """
        if not self._access_token:
            logger.info("[UCDP] Pas de token → tentative CSV Candidate public")
            csv_result = self._get_candidate_csv_data(limit=limit)
            if csv_result.get('success') and csv_result.get('total_events', 0) > 0:
                return csv_result
            logger.warning("[UCDP] CSV Candidate échoué → fallback statique")
            return self._get_fallback_data()

        try:
            # Essai 1 : endpoint candidate (données préliminaires, plus récentes)
            candidate = self.get_candidate_events(limit=limit)
            if candidate.get('success') and candidate.get('total_events', 0) > 0:
                logger.info(f"[UCDP] Candidate OK: {candidate['total_events']} événements")
                candidate['query'] = {'days': days, 'limit': limit}
                return candidate

            # Essai 2 : GED historique (dernières pages = données les plus récentes du dataset)
            logger.info(f"[UCDP] Fallback GED historique (limit={limit})")
            params = {'pagesize': min(limit, 100)}
            result = self._make_request(self.ENDPOINTS['events'], params)

            if not result['success']:
                logger.warning("[UCDP] API indisponible, tentative CSV public...")
                return self._get_public_csv_data(days, limit)

            raw_data = result.get('data', {})
            # Support des deux formats de clés (TotalPages / totalPages)
            total_pages = raw_data.get('TotalPages') or raw_data.get('totalPages', 0)
            total_count = raw_data.get('TotalCount') or raw_data.get('totalCount', 0)

            if total_pages == 0:
                logger.warning("[UCDP] Aucune donnée disponible")
                return self._get_fallback_data()

            # Récupérer les dernières pages (données les plus récentes dans le dataset)
            pages_to_fetch = min(3, total_pages)
            all_events = []

            for page_offset in range(pages_to_fetch):
                page_num = total_pages - page_offset - 1
                if page_num < 0:
                    break

                page_result = self._make_request(
                    self.ENDPOINTS['events'],
                    {'pagesize': min(limit, 100), 'page': page_num}
                )
                if page_result.get('success'):
                    page_data = page_result.get('data', {})
                    events = page_data.get('Result', page_data.get('result', []))
                    if events:
                        all_events.extend(events)
                        logger.info(f"[UCDP] Page {page_num}: {len(events)} événements")

                if len(all_events) >= limit:
                    break

            all_events = all_events[:limit]
            formatted_events = self._format_events(all_events)

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'UCDP GED API',
                'total_events': len(formatted_events),
                'total_available': total_count,
                'events': formatted_events,
                'statistics': self._calculate_conflict_stats(formatted_events),
                'query': {'days': days, 'limit': limit}
            }

        except Exception as e:
            logger.error(f"[UCDP] Erreur get_recent_conflicts: {e}")
            return self._get_fallback_data()

    def _get_fallback_data(self) -> Dict[str, Any]:
        """Pas de donnees inventees — retourne liste vide si API indisponible"""
        logger.warning("[UCDP] API indisponible, retour vide (configurer UCDP_ACCESS_TOKEN)")
        return {
            'success': False,
            'timestamp': datetime.now().isoformat(),
            'source': 'unavailable',
            'total_events': 0,
            'events': [],
            'statistics': {'total_fatalities': 0, 'by_country': {}, 'by_type': {}},
            'top_countries': [],
            'error': 'UCDP API indisponible. Configurez UCDP_ACCESS_TOKEN dans .env (inscription gratuite sur ucdp.uu.se/apidocs/)'
        }

    @cached_connector_method('ucdp')
    def get_conflict_summary(self, year: int = None) -> Dict[str, Any]:
        """
        Récupère un résumé des conflits pour une année
        """
        if year is None:
            year = datetime.now().year - 1  # Dernière année complète

        try:
            params = {'year': year}
            result = self._make_request(self.ENDPOINTS['conflicts'], params)

            if not result['success']:
                return {
                    'success': False,
                    'error': result['error'],
                    'timestamp': datetime.now().isoformat()
                }

            conflicts = result['data'].get('conflicts', [])

            summary = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'UCDP Conflict API',
                'year': year,
                'total_conflicts': len(conflicts),
                'conflicts_by_type': self._count_conflicts_by_type(conflicts),
                'conflicts_by_region': self._count_conflicts_by_region(conflicts),
                'total_fatalities': sum(c.get('best_fatality_estimate', 0) for c in conflicts),
                'active_conflicts': [c for c in conflicts if c.get('ongoing', False)]
            }

            return summary

        except Exception as e:
            logger.error(f"[UCDP] Erreur get_conflict_summary: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            }

    def _format_events(self, events: List[Dict]) -> List[Dict[str, Any]]:
        """Formate les événements UCDP au format GEOPOL"""
        formatted = []

        for event in events:
            try:
                # Informations de base
                event_id = event.get('id', '')
                date_start = event.get('date_start', '')
                date_end = event.get('date_end', '')

                # Localisation
                location = event.get('location', '')
                country = event.get('country', '')
                latitude = event.get('latitude')
                longitude = event.get('longitude')

                # Type et acteurs
                event_type = event.get('type_of_violence', '')
                actor1 = event.get('actor1', '')
                actor2 = event.get('actor2', '')

                # Victimes
                fatalities = event.get('best_fatality_estimate', 0)

                # Source
                source = event.get('source', 'UCDP')

                # Sécuriser date_start : peut être None, int ou str
                if isinstance(date_start, str) and len(date_start) >= 10:
                    date_fmt = date_start[:10]
                elif date_start:
                    date_fmt = str(date_start)[:10]
                else:
                    date_fmt = 'Unknown'

                formatted.append({
                    'id': str(event_id) if event_id else '',
                    'date': date_fmt,
                    'country': str(country) if country else 'Unknown',
                    'location': str(location) if location else '',
                    'latitude': float(latitude) if latitude is not None else None,
                    'longitude': float(longitude) if longitude is not None else None,
                    'event_type': self._translate_event_type(event_type),
                    'actors': f"{actor1} vs {actor2}" if actor1 and actor2 else actor1 or actor2 or 'Unknown',
                    'fatalities': int(fatalities) if fatalities else 0,
                    'source': str(source) if source else 'UCDP',
                    'ucdp_data': True,
                    'timestamp': datetime.now().isoformat()
                })

            except Exception as e:
                logger.warning(f"[UCDP] Erreur format événement: {e}")
                continue

        return formatted

    def _translate_event_type(self, event_type_code: str) -> str:
        """Traduit le type d'événement UCDP"""
        type_mapping = {
            '1': 'State-based conflict',
            '2': 'Non-state conflict',
            '3': 'One-sided violence'
        }
        return type_mapping.get(event_type_code, event_type_code)

    def _calculate_conflict_stats(self, events: List[Dict]) -> Dict[str, Any]:
        """Calcule les statistiques sur les conflits"""
        if not events:
            return {'total': 0, 'by_country': {}, 'by_type': {}, 'total_fatalities': 0}

        by_country = {}
        by_type = {}
        total_fatalities = 0

        for event in events:
            country = event.get('country', 'Unknown')
            event_type = event.get('event_type', 'Unknown')
            fatalities = event.get('fatalities', 0)

            by_country[country] = by_country.get(country, 0) + 1
            by_type[event_type] = by_type.get(event_type, 0) + 1
            total_fatalities += fatalities

        return {
            'total': len(events),
            'by_country': dict(sorted(by_country.items(), key=lambda x: x[1], reverse=True)[:10]),
            'by_type': by_type,
            'total_fatalities': total_fatalities,
            'avg_fatalities': round(total_fatalities / len(events), 2) if events else 0
        }

    def _count_conflicts_by_type(self, conflicts: List[Dict]) -> Dict[str, int]:
        """Compte les conflits par type"""
        counts = {}
        for conflict in conflicts:
            conflict_type = conflict.get('type_of_conflict', 0)
            type_name = self.CONFLICT_TYPES.get(conflict_type, f'Type {conflict_type}')
            counts[type_name] = counts.get(type_name, 0) + 1
        return counts

    def _count_conflicts_by_region(self, conflicts: List[Dict]) -> Dict[str, int]:
        """Compte les conflits par région"""
        region_mapping = {
            'Africa': ['Sub-Saharan Africa', 'North Africa'],
            'Asia': ['South Asia', 'Southeast Asia', 'East Asia', 'Central Asia'],
            'Middle East': ['Middle East'],
            'Europe': ['Europe'],
            'Americas': ['North America', 'South America', 'Central America']
        }

        counts = {region: 0 for region in region_mapping.keys()}

        for conflict in conflicts:
            region_name = conflict.get('region', '')
            for region, subregions in region_mapping.items():
                if region_name in subregions:
                    counts[region] += 1
                    break
            else:
                counts['Other'] = counts.get('Other', 0) + 1

        return counts

    def _get_candidate_csv_data(self, limit: int = 100) -> Dict[str, Any]:
        """
        Télécharge le Candidate Events CSV public (mis à jour mensuellement).
        Ne nécessite PAS de token. Données préliminaires couvrant les événements récents.
        """
        # Le CSV Candidate est mis à jour ~mensuellement, ~500 Ko-2 Mo
        # URL construite dynamiquement depuis CANDIDATE_VERSION (evite 404 lors de mise a jour)
        csv_version = self.CANDIDATE_VERSION.replace('.', '_')
        csv_url = f"https://ucdp.uu.se/downloads/candidateged/GEDEvent_v{csv_version}.csv"
        try:
            logger.info(f"[UCDP CSV-CANDIDATE] Téléchargement {csv_url}")
            response = requests.get(csv_url, timeout=30, headers={
                'User-Agent': 'GEOPOL-Analytics/1.0'
            })
            response.raise_for_status()

            csv_data = StringIO(response.text)
            reader = csv.DictReader(csv_data)

            events = []
            for row in reader:
                try:
                    events.append({
                        'id': row.get('id', row.get('event_id', f'ced_{len(events)}')),
                        'event_type': row.get('type_of_violence', 'Unknown'),
                        'country': row.get('country', 'Unknown'),
                        'location': row.get('adm_1', row.get('where_description', '')),
                        'date': row.get('date_start', row.get('date', '')),
                        'fatalities': int(row.get('best', row.get('deaths_b', 0)) or 0),
                        'latitude': float(row.get('latitude', 0) or 0),
                        'longitude': float(row.get('longitude', 0) or 0),
                        'source': 'UCDP Candidate Events',
                        'actors': f"{row.get('side_a', '')} vs {row.get('side_b', '')}".strip(' vs'),
                        'description': row.get('source_headline', row.get('source_article', '')),
                        'timestamp': datetime.now().isoformat()
                    })
                except Exception:
                    continue

            if not events:
                return {'success': False, 'error': 'CSV vide ou format inattendu'}

            # Trier par date décroissante et limiter
            events.sort(key=lambda e: e.get('date', ''), reverse=True)
            events = events[:limit]

            # Compter les pays uniques comme proxy de "conflits actifs"
            active_countries = set(e['country'] for e in events if e.get('fatalities', 0) > 0)

            stats = self._calculate_conflict_stats(events)
            logger.info(f"[UCDP CSV-CANDIDATE] OK: {len(events)} événements, {len(active_countries)} pays actifs")

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'UCDP Candidate Events CSV (public, mensuel)',
                'total_events': len(events),
                'events': events,
                'statistics': stats,
                'active_countries': len(active_countries),
                'top_countries': [{'country': k, 'count': v}
                                  for k, v in sorted(stats['by_country'].items(),
                                                     key=lambda x: x[1], reverse=True)[:10]],
            }
        except requests.exceptions.Timeout:
            logger.warning("[UCDP CSV-CANDIDATE] Timeout 30s")
            return {'success': False, 'error': 'Timeout téléchargement CSV Candidate'}
        except Exception as e:
            logger.warning(f"[UCDP CSV-CANDIDATE] Erreur: {e}")
            return {'success': False, 'error': str(e)}

    def _get_public_csv_data(self, days: int, limit: int) -> Dict[str, Any]:
        """
        Tente de récupérer des données depuis les CSV publics UCDP
        Dernier recours si API indisponible
        """
        try:
            # URL construite dynamiquement depuis CANDIDATE_VERSION
            csv_version = self.CANDIDATE_VERSION.replace('.', '_')
            csv_url = f"https://ucdp.uu.se/downloads/candidateged/GEDEvent_v{csv_version}.csv"

            logger.info(f"[UCDP CSV] Téléchargement {csv_url}")
            response = requests.get(csv_url, timeout=5)
            response.raise_for_status()

            # Lire CSV
            csv_data = StringIO(response.text)
            reader = csv.DictReader(csv_data)

            events = []
            for row in reader:
                try:
                    event_date = row.get('date_start', '')
                    if not event_date:
                        continue

                    # Filtrer par date (approximatif)
                    event_year = int(event_date[:4]) if len(event_date) >= 4 else 0
                    current_year = datetime.now().year

                    if current_year - event_year <= 1:  # Dernière année
                        events.append(row)

                    if len(events) >= limit:
                        break

                except Exception as e:
                    logger.warning(f"[UCDP CSV] Erreur ligne: {e}")
                    continue

            formatted_events = self._format_events(events)

            return {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'UCDP Public CSV (GED)',
                'total_events': len(events),
                'events': formatted_events,
                'statistics': self._calculate_conflict_stats(formatted_events),
                'query': {'days': days, 'limit': limit},
                'note': 'Données CSV publiques (dernière année disponible)'
            }

        except Exception as e:
            logger.error(f"[UCDP CSV] Erreur: {e}")
            return {
                'success': False,
                'error': str(e),
                'timestamp': datetime.now().isoformat(),
                'message': 'API UCDP et CSV public indisponibles'
            }


def get_ucdp_connector() -> UCDPConnector:
    """Factory pour obtenir le connecteur UCDP"""
    return UCDPConnector()


__all__ = ['UCDPConnector', 'get_ucdp_connector']