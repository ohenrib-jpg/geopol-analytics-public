"""
GDELT Structured Connector - Articles via Doc API

Remplace les 3 implementations fragmentees (GlobalIncidentConnector,
GDELTConflictConnector, GDELTConnector fluxStrategiques) par un
connecteur unique heritant de ConnectorBase.

IMPORTANT: L'Events API (/api/v2/events/events) semble depreciee (404).
On utilise donc la Doc API (/api/v2/doc/doc) qui retourne des articles
de news avec metadonnees (tone, date, URL, etc.). C'est suffisant pour
le calcul de risque geopolitique base sur le ton des articles.

Differences avec anciens connecteurs :
- Doc API (api.gdeltproject.org/api/v2/doc/doc) avec mode=artlist
- Retourne des articles, pas des evenements structures CAMEO
- Necessite adaptation du parsing (pas de coords, pas de CAMEO)
- Toujours fonctionnelle (rate limit respecte)

API: https://api.gdeltproject.org/api/v2/doc/doc
Auth: aucune (API publique)
"""

import requests
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from collections import defaultdict

from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class GDELTStructuredConnector(ConnectorBase):
    """Connecteur GDELT unifie - Doc API (fonctionnelle)"""

    CONNECTOR_NAME = 'gdelt'
    BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
    REQUIRED_CONFIG = []
    TIMEOUT_DEFAULT = 25

    # Requete unifiee security (conflits, terrorisme, violence)
    # GDELT Doc API exige que les termes OR soient entourés de ()
    UNIFIED_SECURITY_QUERY = (
        '("armed conflict" OR "military attack" OR "rebel forces" OR '
        '"terrorist attack" OR "air strike" OR "civil war" OR '
        '"fighting broke out" OR "casualties reported" OR '
        '"bombing" OR "shelling" OR "offensive" OR "clashes")'
    )

    # Requetes par categorie (parentheses requises par GDELT pour OR)
    CONFLICT_QUERIES = {
        'armed_conflict': '("armed conflict" OR "civil war" OR "battle" OR "combat" OR "warfare")',
        'terrorism': '(terrorism OR "terrorist attack" OR "suicide attack" OR bombing OR jihad)',
        'violence': '("massacre" OR "atrocity" OR "violence against civilians" OR "war crime")',
        'protests': '(protest OR riot OR demonstration OR strike OR unrest)',
    }

    # Mapping CAMEO event codes vers categories UCDP-like
    CAMEO_TO_UCDP = {
        '10': 'Protests',        # Protest
        '11': 'Protests',        # Peaceful protest
        '12': 'Protests',        # Violent protest
        '13': 'Protests',        # Protest with demands
        '14': 'Protests',        # Demonstration
        '17': 'Other conflict',  # Arrest
        '18': 'Other conflict',  # Detain
        '19': 'Other conflict',  # Attack
        '20': 'Explosions/Remote violence',   # Use unconventional mass violence
        '21': 'Battles',         # Use small arms
        '22': 'Battles',         # Use artillery/tanks
        '23': 'Battles',         # Use air strike
        '25': 'Battles',         # Militia paramilitary
        '26': 'Battles',         # Non-state actor
        '30': 'Other conflict',  # Use cooperative measures
        '40': 'Explosions/Remote violence',   # Use explosives
        '70': 'Other conflict',  # Political violation
    }

    # Mapping CAMEO root codes vers categories
    CAMEO_ROOT_TO_UCDP = {
        '06': 'Violence against civilians',  # Coerce
        '07': 'Violence against civilians',  # Assault
        '08': 'Battles',                     # Fight
        '09': 'Explosions/Remote violence',  # Use explosives
        '10': 'Protests',                    # Demonstrate
        '11': 'Other conflict',              # Engage in political violence
    }

    # Mapping codes pays FIPS/ISO vers noms (etendu)
    COUNTRY_CODE_MAP = {
        'AF': 'Afghanistan', 'AL': 'Albania', 'DZ': 'Algeria', 'AO': 'Angola',
        'AR': 'Argentina', 'AM': 'Armenia', 'AU': 'Australia', 'AT': 'Austria',
        'AZ': 'Azerbaijan', 'BH': 'Bahrain', 'BD': 'Bangladesh', 'BY': 'Belarus',
        'BE': 'Belgium', 'BO': 'Bolivia', 'BA': 'Bosnia-Herzegovina', 'BW': 'Botswana',
        'BR': 'Brazil', 'BN': 'Brunei', 'BG': 'Bulgaria', 'BF': 'Burkina Faso',
        'BI': 'Burundi', 'KH': 'Cambodia', 'CM': 'Cameroon', 'CA': 'Canada',
        'CF': 'Central African Republic', 'TD': 'Chad', 'CL': 'Chile', 'CN': 'China',
        'CO': 'Colombia', 'CR': 'Costa Rica', 'HR': 'Croatia', 'CU': 'Cuba',
        'CY': 'Cyprus', 'CZ': 'Czech Republic', 'CD': 'DR Congo', 'DK': 'Denmark',
        'DO': 'Dominican Republic', 'EC': 'Ecuador', 'EG': 'Egypt', 'SV': 'El Salvador',
        'EE': 'Estonia', 'ET': 'Ethiopia', 'FI': 'Finland', 'FR': 'France',
        'GE': 'Georgia', 'DE': 'Germany', 'GH': 'Ghana', 'GR': 'Greece',
        'GT': 'Guatemala', 'GN': 'Guinea', 'HT': 'Haiti', 'HN': 'Honduras',
        'HU': 'Hungary', 'IS': 'Iceland', 'IN': 'India', 'ID': 'Indonesia',
        'IR': 'Iran', 'IQ': 'Iraq', 'IE': 'Ireland', 'IL': 'Israel',
        'IT': 'Italy', 'JM': 'Jamaica', 'JP': 'Japan', 'JO': 'Jordan',
        'KZ': 'Kazakhstan', 'KE': 'Kenya', 'KW': 'Kuwait', 'KG': 'Kyrgyzstan',
        'LA': 'Laos', 'LV': 'Latvia', 'LB': 'Lebanon', 'LY': 'Libya',
        'LT': 'Lithuania', 'LU': 'Luxembourg', 'MG': 'Madagascar', 'MW': 'Malawi',
        'MY': 'Malaysia', 'ML': 'Mali', 'MT': 'Malta', 'MR': 'Mauritania',
        'MX': 'Mexico', 'MD': 'Moldova', 'MN': 'Mongolia', 'ME': 'Montenegro',
        'MA': 'Morocco', 'MZ': 'Mozambique', 'MM': 'Myanmar', 'NA': 'Namibia',
        'NP': 'Nepal', 'NL': 'Netherlands', 'NZ': 'New Zealand', 'NI': 'Nicaragua',
        'NE': 'Niger', 'NG': 'Nigeria', 'KP': 'North Korea', 'MK': 'North Macedonia',
        'NO': 'Norway', 'OM': 'Oman', 'PK': 'Pakistan', 'PS': 'Palestine',
        'PA': 'Panama', 'PG': 'Papua New Guinea', 'PY': 'Paraguay', 'PE': 'Peru',
        'PH': 'Philippines', 'PL': 'Poland', 'PT': 'Portugal', 'QA': 'Qatar',
        'RO': 'Romania', 'RU': 'Russia', 'RW': 'Rwanda', 'SA': 'Saudi Arabia',
        'SN': 'Senegal', 'RS': 'Serbia', 'SL': 'Sierra Leone', 'SK': 'Slovakia',
        'SI': 'Slovenia', 'SO': 'Somalia', 'ZA': 'South Africa', 'KR': 'South Korea',
        'SS': 'South Sudan', 'ES': 'Spain', 'LK': 'Sri Lanka', 'SD': 'Sudan',
        'SE': 'Sweden', 'CH': 'Switzerland', 'SY': 'Syria', 'TW': 'Taiwan',
        'TJ': 'Tajikistan', 'TZ': 'Tanzania', 'TH': 'Thailand', 'TL': 'Timor-Leste',
        'TG': 'Togo', 'TT': 'Trinidad and Tobago', 'TN': 'Tunisia', 'TR': 'Turkey',
        'TM': 'Turkmenistan', 'UG': 'Uganda', 'UA': 'Ukraine', 'AE': 'United Arab Emirates',
        'GB': 'United Kingdom', 'US': 'United States', 'UY': 'Uruguay', 'UZ': 'Uzbekistan',
        'VE': 'Venezuela', 'VN': 'Vietnam', 'YE': 'Yemen', 'ZM': 'Zambia',
        'ZW': 'Zimbabwe',
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        super().__init__(config, **kwargs)
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'GEOPOL-GEODET/2.0'})
        self.enabled = True
        # Cache in-memory 30 min — évite les 429 quand plusieurs modules appellent GDELT
        # {days: {'data': result_dict, 'ts': float}}
        self._conflict_cache: Dict[int, Dict] = {}
        self._conflict_cache_ttl = 1800  # 30 min
        # Cache cross-process — injecté depuis init/services.py
        self._db_manager = None   # PostgresDatabaseManager ou DatabaseManager (prioritaire)
        self._db_path: Optional[str] = None  # fallback SQLite legacy
        self.logger.info("[GDELT] Connecteur Doc API initialise")

    def test_connection(self) -> bool:
        try:
            result = self.get_conflict_events(days=1, limit=1)
            return result.get('success', False)
        except Exception:
            return False

    def health_check(self) -> Dict[str, Any]:
        """Health check léger — ne fait PAS de requête API (préserve le rate limit GDELT)"""
        return {
            'status': 'ok' if self.enabled else 'disabled',
            'connector': 'GDELTStructuredConnector',
            'api_mode': 'doc_artlist',
            'note': 'Lightweight check — no API call to preserve rate limit',
            'timestamp': datetime.now().isoformat(),
        }

    # ======================================================================
    # Methodes publiques - format compatible avec GDELTConflictConnector
    # ======================================================================

    def _read_from_db(self, days: int, max_age_seconds: int = 2100) -> Optional[Dict[str, Any]]:
        """Lit le cache GDELT depuis DB (PostgreSQL ou SQLite fallback)."""
        import json
        # Priorité : db_manager (PostgreSQL/SQLite via PgConnection)
        if self._db_manager:
            try:
                conn = self._db_manager.get_connection()
                row = conn.execute(
                    "SELECT events_json, fetched_at FROM gdelt_cache WHERE query_days=?", (days,)
                ).fetchone()
                conn.close()
                if not row:
                    return None
                fetched_at_val = row['fetched_at']
                if isinstance(fetched_at_val, str):
                    fetched_at = datetime.fromisoformat(fetched_at_val)
                else:
                    fetched_at = fetched_at_val  # datetime PostgreSQL
                age = (datetime.utcnow() - fetched_at.replace(tzinfo=None)).total_seconds()
                if age > max_age_seconds:
                    return None
                return json.loads(row['events_json'])
            except Exception as e:
                self.logger.debug(f"[GDELT] DB read error (manager): {e}")
                return None
        # Fallback SQLite direct
        import sqlite3, os
        if not self._db_path or not os.path.exists(self._db_path):
            return None
        try:
            conn = sqlite3.connect(self._db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT events_json, fetched_at FROM gdelt_cache WHERE query_days=?", (days,)
            ).fetchone()
            conn.close()
            if not row:
                return None
            fetched_at = datetime.fromisoformat(row['fetched_at'])
            if (datetime.utcnow() - fetched_at).total_seconds() > max_age_seconds:
                return None
            return json.loads(row['events_json'])
        except Exception as e:
            self.logger.debug(f"[GDELT] DB read error: {e}")
            return None

    def _write_to_db(self, days: int, result: Dict[str, Any]) -> None:
        """Écrit le résultat dans DB (PostgreSQL ou SQLite fallback)."""
        import json
        if self._db_manager:
            try:
                conn = self._db_manager.get_connection()
                conn.execute(
                    "INSERT OR REPLACE INTO gdelt_cache (query_days, events_json, events_count, fetched_at) "
                    "VALUES (?, ?, ?, ?)",
                    (days, json.dumps(result, default=str),
                     result.get('events_count', 0), datetime.utcnow())
                )
                conn.commit()
                conn.close()
                self.logger.debug(f"[GDELT] DB écrit (manager): days={days}, {result.get('events_count', 0)} events")
            except Exception as e:
                self.logger.warning(f"[GDELT] DB write error (manager): {e}")
            return
        # Fallback SQLite
        import sqlite3
        if not self._db_path:
            return
        try:
            conn = sqlite3.connect(self._db_path, timeout=5)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS gdelt_cache (
                    query_days INTEGER PRIMARY KEY,
                    events_json TEXT NOT NULL,
                    events_count INTEGER DEFAULT 0,
                    fetched_at TEXT
                )
            """)
            conn.execute(
                "INSERT OR REPLACE INTO gdelt_cache (query_days, events_json, events_count, fetched_at) "
                "VALUES (?, ?, ?, ?)",
                (days, json.dumps(result, default=str), result.get('events_count', 0), datetime.utcnow().isoformat())
            )
            conn.commit()
            conn.close()
            self.logger.debug(f"[GDELT] DB écrit: days={days}")
        except Exception as e:
            self.logger.warning(f"[GDELT] DB write error: {e}")

    def get_conflict_events(self, days: int = 7, limit: int = 100, force: bool = False) -> Dict[str, Any]:
        """
        Recupere les evenements de conflit via GDELT Doc API.

        Priorité : in-memory cache → DB cache (cross-process) → API fetch.
        Le cache DB est alimenté par la tâche Celery update_gdelt_conflicts (*/30 min),
        ce qui évite que les workers gunicorn appellent l'API GDELT directement.

        Args:
            days: Nombre de jours a couvrir
            limit: Nombre max d'evenements
            force: Forcer le fetch API (bypass caches) — utilisé par la tâche Celery

        Returns:
            Dict avec events, events_count, by_country, by_type, etc.
        """
        # --- 1. Cache in-memory (30 min) — fast path intra-process ---
        if not force:
            cached = self._conflict_cache.get(days)
            if cached and (time.time() - cached['ts']) < self._conflict_cache_ttl:
                data = cached['data']
                events = data.get('events', [])[:limit]
                self.logger.debug(f"[GDELT] Cache in-memory hit (days={days}) — {len(events)} events")
                return {**data, 'events': events, 'events_count': len(events), 'from_cache': True}

            # --- 2. Cache DB (cross-process) — alimenté par Celery, TTL 35 min ---
            db_result = self._read_from_db(days)
            if db_result:
                self._conflict_cache[days] = {'data': db_result, 'ts': time.time()}
                events = db_result.get('events', [])[:limit]
                self.logger.debug(f"[GDELT] Cache DB hit (days={days}) — {len(events)} events")
                return {**db_result, 'events': events, 'events_count': len(events), 'from_db_cache': True}

        cached = self._conflict_cache.get(days)  # stale fallback ref

        try:
            # _fetch_events retourne deja des articles de conflit filtres
            conflict_articles = self._fetch_events(
                query=self.UNIFIED_SECURITY_QUERY,
                days=days,
                limit=limit
            )

            if not conflict_articles:
                self.logger.warning(f"[GDELT] 0 conflict events for query, days={days}")
                # Retourner cache stale si disponible (e.g. après 429)
                if cached:
                    self.logger.info("[GDELT] Retour cache stale (fetch vide)")
                    data = cached['data']
                    events = data.get('events', [])[:limit]
                    return {**data, 'events': events, 'events_count': len(events), 'from_cache': True, 'stale': True}
                return {
                    'success': True,
                    'events_count': 0,
                    'events': [],
                    'period_days': days,
                    'by_country': {},
                    'by_type': {},
                    'timestamp': datetime.now().isoformat(),
                    'source': 'GDELT Doc API'
                }

            # Formater en UCDP-like pour compatibilite
            formatted = []
            for art in conflict_articles[:limit]:
                # Utiliser le pays extrait du titre (précis) plutôt que sourcecountry (pays de la source)
                country = art.get('_conflict_country') or self._resolve_country(art)
                event_type = self._classify_category(art)
                lat, lon = self._get_country_coords(country)

                formatted.append({
                    'id': f"gdelt_doc_{hash(art.get('sourceurl', '')) % 1000000}",
                    'title': art.get('title', ''),
                    'date': art.get('sqldate', ''),
                    'country': country,
                    'event_type': event_type,
                    'latitude': lat,
                    'longitude': lon,
                    'tone': art.get('avgtone'),
                    'source_url': art.get('sourceurl', ''),
                    'source': 'GDELT',
                    'language': art.get('language', 'en'),
                })

            # Stats
            by_country = defaultdict(int)
            by_type = defaultdict(int)
            for ev in formatted:
                by_country[ev.get('country', 'Unknown')] += 1
                by_type[ev.get('event_type', 'Unknown')] += 1

            self.logger.info(f"[OK] GDELT Conflict events: {len(formatted)} events (Doc API)")

            result = {
                'success': True,
                'events_count': len(formatted),
                'events': formatted,
                'period_days': days,
                'by_country': dict(by_country),
                'by_type': dict(by_type),
                'timestamp': datetime.now().isoformat(),
                'source': 'GDELT Doc API'
            }
            # Mettre en cache in-memory 30 min
            self._conflict_cache[days] = {'data': result, 'ts': time.time()}
            # Écrire dans DB pour cache cross-process (workers gunicorn lisent depuis DB)
            self._write_to_db(days, result)
            return result

        except RuntimeError:
            raise
        except Exception as e:
            self.logger.error(f"[GDELT] Conflict events error: {e}", exc_info=True)
            # Retourner cache stale si disponible
            if cached:
                data = cached['data']
                events = data.get('events', [])[:limit]
                return {**data, 'events': events, 'events_count': len(events), 'from_cache': True, 'stale': True}
            return {
                'success': False,
                'error': str(e),
                'events': []
            }

    def get_security_summary(self, days: int = 7) -> Dict[str, Any]:
        """
        Resume de securite global (compatible GlobalIncidentConnector).

        Retourne le meme format que GlobalIncidentConnector.get_security_summary()
        pour compatibilite avec security_governance/__init__.py.

        Args:
            days: Nombre de jours

        Returns:
            Dict avec incidents, total, by_type, etc.
        """
        if not self.enabled:
            self.logger.debug("[GDELT] Connecteur desactive, retour resume vide")
            return {
                'success': True,
                'incidents': [],
                'total': 0,
                'by_type': {},
                'by_country': {},
                'period_days': days,
                'timestamp': datetime.now().isoformat(),
                'source': 'GDELT (disabled)'
            }

        try:
            events = self._fetch_events(
                query=self.UNIFIED_SECURITY_QUERY,
                days=days,
                limit=250
            )

            # Classifier par categorie
            incidents = []
            by_category = defaultdict(int)
            by_country = defaultdict(int)

            for idx, ev in enumerate(events):
                category = self._classify_category(ev)
                country = self._resolve_country(ev)

                by_category[category] += 1
                by_country[country] += 1

                # Generer un ID unique (Doc API n'a pas globaleventid)
                event_id = f"gdelt_doc_{hash(ev.get('sourceurl', '')) % 1000000}_{idx}"

                incidents.append({
                    'id': event_id,
                    'title': ev.get('title', ''),
                    'url': ev.get('sourceurl', ''),
                    'source': 'GDELT',
                    'date': ev.get('sqldate', ''),
                    'language': ev.get('language', 'en'),
                    'countries': [country] if country != 'Unknown' else [],
                    'tone': ev.get('avgtone'),
                    'category': category,
                    'image': '',
                })

            incidents.sort(key=lambda x: x.get('date', ''), reverse=True)

            return {
                'success': True,
                'incidents_count': len(incidents),
                'incidents': incidents,
                'period_days': days,
                'by_category': dict(by_category),
                'by_country': dict(
                    sorted(by_country.items(), key=lambda x: x[1], reverse=True)[:20]
                ),
                'timestamp': datetime.now().isoformat(),
                'source': 'GDELT Doc API'
            }

        except Exception as e:
            self.logger.error(f"[GDELT] Security summary error: {e}")
            return {
                'success': False,
                'error': str(e),
                'incidents': []
            }

    # ======================================================================
    # Methodes pour Flux Strategiques (compatibilite GDELTConnector)
    # ======================================================================

    def get_geopolitical_risk(self, material_code: str, days: int = 7) -> Dict[str, Any]:
        """
        Score de risque geopolitique pour un materiau donne.

        Score composite (coefficients inchangés) : volume (2 points par article, plafond 50) + |ton moyen| × 3 (plafond 30)
        + concentration géographique × 20 (plafond 20). Chaque composante n'existe que si son entrée est mesurée :
          - volume   : nombre d'articles renvoyés par l'API (une mesure, 0 compris) ;
          - ton      : moyenne des articles qui PORTENT un ton (`mode=artlist` n'en porte pas : composante absente) ;
          - géo      : part du pays le plus cité parmi les articles dont le pays est RÉSOLU (« Unknown » n'est pas un pays).
        Le score est absent (None) tant qu'une composante manque : il ne se complète ni par 0 ni par une moyenne, et un
        échec de requête est un échec (`success: False`), pas un score de 0.

        Returns:
            Dict : success, material, risk_score (None si absent), components, missing, events_count, avg_tone, countries,
            details, period_days, timestamp (+ error / reason).
        """
        now = datetime.now().isoformat()
        if not self.enabled:
            self.logger.debug("[GDELT] Connecteur desactive")
            return {'success': False, 'error': 'connecteur désactivé', 'material': material_code, 'risk_score': None,
                    'period_days': days, 'timestamp': now, 'source': 'GDELT (disabled)'}
        material_queries = {
            'NEODYMIUM': '(neodymium OR "rare earth" magnet) AND (supply OR mining OR export)',
            'LITHIUM': '(lithium OR "lithium battery") AND (supply OR mining OR export OR production)',
            'COBALT': '(cobalt OR "cobalt mine") AND (supply OR mining OR DRC OR Congo)',
            # GDELT n'accepte les parenthèses qu'autour d'un OU (« Parentheses may only be used around OR'd
            # statements », 6 471 fois en 30 jours, A18 ; reproduit le 20/12/2026) : un terme seul s'écrit sans
            'TUNGSTEN': 'tungsten AND (supply OR mining OR export OR China)',
            'GALLIUM': 'gallium AND (supply OR semiconductor OR export)',
            'GERMANIUM': 'germanium AND (supply OR semiconductor OR export)',
            'GRAPHITE': 'graphite AND (battery OR supply OR mining)',
            'TITANIUM': 'titanium AND (supply OR aerospace OR mining)',
        }

        query = material_queries.get(
            material_code.upper(),
            f'{material_code.lower()} AND (supply OR mining OR export)'
        )

        try:
            # filter_conflict=False : les articles supply chain n'ont pas de "pays de conflit"
            # dans leur titre — le filtre conflits éliminait tous les résultats matériaux
            articles, error = self._fetch_articles(query=query, days=days, limit=100, filter_conflict=False)
            if error:
                return {'success': False, 'error': error, 'material': material_code, 'risk_score': None,
                        'period_days': days, 'timestamp': now}

            return self._risk_composite(material_code, articles, days, now, self._producer_tone(material_code))

        except Exception as e:
            self.logger.error(f"[GDELT] Geopolitical risk error for {material_code}: {e}")
            return {
                'success': False,
                'error': str(e),
                'material': material_code,
                'risk_score': None,
            }

    # Fournisseur du ton des pays producteurs : `fluxStrategiques.producer_tone.material_producer_tone` par défaut ;
    # remplaçable (tests, autre source de ton). Rend un dict avec `avg_tone` (None si absent) ou None.
    producer_tone_provider = None

    def _producer_tone(self, material_code: str):
        provider = self.producer_tone_provider
        if provider is None:
            try:
                from Flask.fluxStrategiques.producer_tone import material_producer_tone as provider
            except ImportError:
                return None
        try:
            return provider(material_code)
        except Exception as exc:
            self.logger.warning(f"[GDELT] Ton des pays producteurs de {material_code} indisponible : {exc}")
            return None

    def _risk_composite(self, material_code: str, articles: List[Dict], days: int, now: str,
                        producer_tone: Optional[Dict] = None) -> Dict[str, Any]:
        """Composantes mesurées d'un lot d'articles (voir `get_geopolitical_risk`) ; le score n'existe que si toutes le sont."""
        n = len(articles)
        country_mentions = defaultdict(int)
        details = []
        for art in articles:
            country = self._resolve_country(art)
            if country != 'Unknown':
                country_mentions[country] += 1
            tone = art.get('avgtone')
            details.append({
                'title': art.get('title', ''),
                'date': art.get('sqldate', ''),
                'country': country,
                'tone': tone,
                'source_url': art.get('sourceurl', ''),
            })

        components = {'volume': {'value': min(50, n * 2), 'max': 50, 'n': n}, 'tone': None, 'geo': None}
        # Ton du matériau = ton des pays producteurs pondéré par leur part de production (`fluxStrategiques/producer_tone.py`).
        # Le ton des articles (`details[].tone`) n'entre pas dans le score : `mode=artlist` n'en porte pas.
        avg_tone = None
        tone_reason = None
        if isinstance(producer_tone, dict) and producer_tone.get('avg_tone') is not None:
            avg_tone = producer_tone['avg_tone']
            components['tone'] = {'value': max(0, min(30, abs(avg_tone) * 3)), 'max': 30, 'n': len(producer_tone.get('producers') or {}),
                                  'source': 'producers', 'coverage': producer_tone.get('coverage')}
        elif isinstance(producer_tone, dict):
            tone_reason = producer_tone.get('reason')
        resolved = sum(country_mentions.values())
        if resolved:
            components['geo'] = {'value': int(max(country_mentions.values()) / resolved * 20), 'max': 20, 'n': resolved}

        missing = [k for k in ('tone', 'geo') if components[k] is None]
        risk_score = None
        reason = None
        if n == 0:
            reason = 'aucun article'
        elif missing:
            reason = 'composantes absentes : ' + ', '.join(missing) + (f' (ton : {tone_reason})' if tone_reason and 'tone' in missing else '')
        else:
            risk_score = min(100, sum(c['value'] for c in components.values()))
        return {
            'success': True,
            'material': material_code,
            'risk_score': risk_score,
            'risk_class': 'computed' if risk_score is not None else 'absent',
            'components': components,
            'missing': missing,
            'reason': reason,
            'countries': sorted(country_mentions.items(), key=lambda x: x[1], reverse=True)[:10],
            'events_count': n,
            'avg_tone': round(avg_tone, 2) if avg_tone is not None else None,
            'tone_source': 'producer_countries' if avg_tone is not None else None,
            'producer_tone': producer_tone if isinstance(producer_tone, dict) else None,
            'period_days': days,
            'details': details[:20],
            'timestamp': now,
        }

    def get_supply_chain_alerts(self, material_code: str) -> Dict[str, Any]:
        """
        Alerts de supply chain pour un materiau.

        Args:
            material_code: Code materiau

        Returns:
            Dict avec alerts list
        """
        risk = self.get_geopolitical_risk(material_code, days=7)
        alerts = []

        if risk.get('success') and risk.get('events_count', 0) > 0:
            for detail in risk.get('details', []):
                tone = detail.get('tone')
                if tone is None:
                    severity = None          # ton absent : aucune gravité n'est inventée
                elif tone < -5:
                    severity = 'CRITICAL'
                elif tone < -2:
                    severity = 'HIGH'
                else:
                    severity = 'MEDIUM'

                alerts.append({
                    'material': material_code,
                    'severity': severity,
                    'title': detail.get('title', ''),
                    'date': detail.get('date', ''),
                    'country': detail.get('country', ''),
                    'tone': tone,
                    'source_url': detail.get('source_url', ''),
                    'source': 'GDELT',
                })

        result = {
            'success': bool(risk.get('success')),
            'material': material_code,
            'alerts': alerts,
            'risk_score': risk.get('risk_score'),
            'timestamp': datetime.now().isoformat(),
        }
        if not result['success']:
            result['error'] = risk.get('error') or 'GDELT indisponible'
        return result

    def search_material_news(
        self, material_code: str, days: int = 30, max_results: int = 50
    ) -> Optional[Dict[str, Any]]:
        # Method for searching material news via GDELT Doc API
        # Returns same format as old GDELTConnector.search_material_news()
        risk = self.get_geopolitical_risk(material_code, days=days)

        if not risk.get('success'):
            return None

        details = risk.get('details', [])
        if not details:
            return None

        # Construire la liste d'articles a partir des details risque
        articles = []
        for d in details[:max_results]:
            articles.append({
                'title': d.get('title', ''),
                'seendate': d.get('date', ''),
                'url': d.get('source_url', ''),
                'domain': '',
                'language': 'english',
                'sourcecountry': d.get('country', ''),
            })

        # Metriques simplifiees
        metrics = {
            'tone_avg': risk.get('avg_tone'),          # absent (None) quand les articles ne portent pas de ton
            'total_events': risk.get('events_count', 0),
            'countries': [c for c, _ in (risk.get('countries', [])[:10])],
        }

        return {
            'material': material_code,
            'total_articles': len(articles),
            'articles': articles[:10],
            'metrics': metrics,
            'timeframe': {
                'days': days,
                'start': (datetime.now() - timedelta(days=days)).isoformat(),
                'end': datetime.now().isoformat(),
            }
        }

    # ======================================================================
    # Methodes privees - fetch Events API + parsing
    # ======================================================================

    def _fetch_events(
        self, query: str, days: int = 7, limit: int = 250, filter_conflict: bool = True
    ) -> List[Dict]:
        """Articles seuls : un échec renvoie [] (comportement historique des appelants qui n'ont pas besoin de la cause)."""
        return self._fetch_articles(query, days, limit, filter_conflict)[0]

    def _fetch_articles(
        self, query: str, days: int = 7, limit: int = 250, filter_conflict: bool = True
    ) -> tuple:
        """(articles, erreur). `erreur` vaut None quand l'API a répondu (même une liste vide) : un échec n'est pas « aucun article »."""
        # Fetch GDELT articles via Doc API (mode=artlist)
        # filter_conflict=True : filtre par pays de conflit (pour surveillance guerres/terrorisme)
        # filter_conflict=False : retourne tous les articles (pour supply chain / risque matériaux)
        if not self.enabled:
            self.logger.debug("[GDELT] Connecteur desactive, _fetch_articles retourne []")
            return [], 'connecteur désactivé'

        # Vérification non-bloquante du rate limit — ne pas dormir si épuisé
        # (le cache 30 min de signals_routes protège contre les appels répétés)
        if self.rate_limiter:
            status = self.rate_limiter.get_status(self.CONNECTOR_NAME)
            if not status.get('available', True):
                self.logger.info(
                    f"[GDELT] Rate limit atteint, reset dans {status.get('reset_in', 0):.0f}s — retour vide"
                )
                return [], 'limite de débit atteinte'
            self.rate_limiter.acquire(self.CONNECTOR_NAME)

        # Doc API utilise mode=artlist, maxrecords, format, query
        # On peut ajouter timespan pour limiter (ex: 6h, 24h, 3d)
        # Pour simplifier, on utilise le nombre de joursconverti en heures max
        params = {
            'query': query,
            'mode': 'artlist',
            'maxrecords': min(limit, 250),  # Doc API limite a 250
            'format': 'json',
            'sort': 'datedesc',
        }

        # Optionnel: ajouter timespan si days petit (ex: days=1  24h)
        # Mais timespan n'accepte que certaines valeurs (1h,3h,6h,12h,24h,2d,3d,5d,7d,10d,15d,30d)
        # Si days est dans la liste autorisee, on l'utilise, sinon on ommet (recupere plus ancien)
        timespan_map = {
            1: '24h', 2: '2d', 3: '3d', 5: '5d', 7: '7d',
            10: '10d', 15: '15d', 30: '30d'
        }
        if days in timespan_map:
            params['timespan'] = timespan_map[days]

        # Un seul essai — le cache route (30 min) protège contre le rate-limiting
        for attempt in range(1):
            try:
                response = self.session.get(
                    self.BASE_URL,
                    params=params,
                    timeout=self.TIMEOUT_DEFAULT
                )

                if response.status_code == 429:
                    self.logger.warning("[GDELT] Rate-limit 429 — retour vide (cache route protège)")
                    return [], 'HTTP 429 (limite de débit)'

                if not response.ok:
                    self.logger.warning(
                        f"[GDELT] HTTP {response.status_code} - {response.text[:200]}"
                    )
                    return [], f'HTTP {response.status_code}'

                response.encoding = 'utf-8'
                try:
                    data = response.json()
                except ValueError:
                    self.logger.warning(f"[GDELT] Réponse non-JSON: {response.text[:300]}")
                    return [], 'réponse non JSON'
                articles = data.get('articles', [])

                # Parser chaque article en format normalise (compatible Events API fields)
                parsed_articles = [self._parse_article(art) for art in articles]

                # NOTE: tonechart supprimé (2026-05-23) — doublait chaque appel API. `mode=artlist` ne porte pas de ton :
                # `avgtone` reste None (absent), jamais 0.0 (« neutre ») — un ton absent n'est pas un ton nul.

                if filter_conflict:
                    # Filtrer par pays de conflit extrait du titre — élimine faux positifs
                    # (sports, politique, finance) tout en gardant les articles non-anglais
                    conflict_articles = []
                    for art in parsed_articles:
                        country = self._extract_conflict_country(
                            art.get('title', ''),
                            art.get('sourcecountry', '')
                        )
                        if country != 'Unknown':
                            art['_conflict_country'] = country
                            conflict_articles.append(art)

                    self.logger.debug(
                        f"[GDELT] {len(conflict_articles)}/{len(parsed_articles)} articles "
                        f"avec pays conflit identifié pour query={query[:60]}"
                    )
                    return conflict_articles, None
                else:
                    # Mode supply chain : pas de filtre pays conflit
                    for art in parsed_articles:
                        art['_conflict_country'] = self._resolve_country(art)
                    self.logger.debug(
                        f"[GDELT] {len(parsed_articles)} articles supply chain "
                        f"pour query={query[:60]}"
                    )
                    return parsed_articles, None

            except requests.exceptions.Timeout:
                self.logger.warning(f"[GDELT] Timeout (attempt {attempt+1}/3)")
                if attempt < 2:
                    time.sleep(2 ** attempt)
                continue
            except Exception as e:
                self.logger.warning(f"[GDELT] Fetch error: {e}")
                return [], f'erreur de requête : {e}'

        return [], 'délai dépassé'

    def _fetch_tone_map(self, query: str, days: int = 7) -> tuple:
        """Appel GDELT Doc API mode=tonechart pour obtenir le tone par URL.
        Retourne (url_to_tone: dict, avg_tone: float)."""
        params = {
            'query': query,
            'mode': 'tonechart',
            'format': 'json',
        }
        timespan_map = {
            1: '24h', 2: '2d', 3: '3d', 5: '5d', 7: '7d',
            10: '10d', 15: '15d', 30: '30d'
        }
        if days in timespan_map:
            params['timespan'] = timespan_map[days]

        try:
            resp = self.session.get(self.BASE_URL, params=params, timeout=15)
            if not resp.ok:
                return {}, 0.0
            data = resp.json()
            bins = data.get('tonechart', [])
            url_to_tone = {}
            total_weighted = 0.0
            total_count = 0
            for b in bins:
                tone_val = b.get('bin', 0)
                count = b.get('count', 0)
                total_weighted += tone_val * count
                total_count += count
                for art in b.get('toparts', []):
                    url = art.get('url', '')
                    if url:
                        url_to_tone[url] = tone_val
            avg = total_weighted / total_count if total_count > 0 else 0.0
            self.logger.debug("[GDELT] Tonechart: %d URLs mappées, avg_tone=%.2f", len(url_to_tone), avg)
            return url_to_tone, avg
        except Exception as e:
            self.logger.debug("[GDELT] Tonechart fetch error: %s", e)
            return {}, 0.0

    def _parse_article(self, raw: Dict) -> Dict:
        """Parse un article GDELT Doc API en format normalise (compatible Events API fields)"""
        # Doc API fields: seendate, url, domain, src, tone, sourcecountry, title, etc.
        seendate = raw.get('seendate', '')
        # Convertir seendate (YYYYMMDDHHMMSS) en sqldate (YYYY-MM-DD)
        sqldate = ''
        if seendate and len(seendate) >= 8:
            try:
                # seendate: 20240319120000
                date_part = seendate[:8]
                sqldate = f"{date_part[:4]}-{date_part[4:6]}-{date_part[6:8]}"
            except:
                sqldate = seendate

        # Tone : absent de `mode=artlist` ; None (absent) et non 0.0 (« neutre ») quand il manque ou n'est pas un nombre
        tone = None
        try:
            if raw.get('tone') is not None:
                tone = float(raw['tone'])
        except (ValueError, TypeError):
            tone = None

        return {
            # Compatibilite avec Events API fields
            'sqldate': sqldate,
            'avgtone': tone,
            'title': raw.get('title', ''),
            'sourceurl': raw.get('url', ''),
            'sourcecountry': raw.get('sourcecountry', ''),
            'domain': raw.get('domain', ''),
            'language': raw.get('language', 'en'),
            # Champs optionnels
            'seendate': seendate,
            'numarticles': 1,
        }

    def _parse_event(self, raw: Dict) -> Dict:
        """Parse un evenement GDELT brut en dict normalise (Events API - legacy)"""
        return {
            'globaleventid': raw.get('globaleventid', ''),
            'sqldate': raw.get('sqldate', '')[:10] if raw.get('sqldate') else '',
            'monthyear': raw.get('monthyear', ''),
            'fractiondate': raw.get('fractiondate', 0),
            # Tone
            'avgtone': float(raw.get('avgtone', 0)) if raw.get('avgtone') else 0,
            'goldsteinscale': float(raw.get('goldsteinscale', 0)) if raw.get('goldsteinscale') else 0,
            # Actor 1
            'actor1name': raw.get('actor1name', ''),
            'actor1countrycode': raw.get('actor1countrycode', ''),
            'actor1type1code': raw.get('actor1type1code', ''),
            # Actor 2
            'actor2name': raw.get('actor2name', ''),
            'actor2countrycode': raw.get('actor2countrycode', ''),
            'actor2type1code': raw.get('actor2type1code', ''),
            # Event
            'eventcode': raw.get('eventcode', ''),
            'eventbasecode': raw.get('eventbasecode', ''),
            'eventrootcode': raw.get('eventrootcode', ''),
            # Geo
            'geo_lat': float(raw.get('geo_lat', 0)) if raw.get('geo_lat') else 0,
            'geo_long': float(raw.get('geo_long', 0)) if raw.get('geo_long') else 0,
            'geo_fullname': raw.get('geo_fullname', ''),
            'geo_countrycode': raw.get('geo_countrycode', ''),
            # Source
            'sourceurl': raw.get('sourceurl', ''),
            'title': raw.get('title', ''),
            'numarticles': int(raw.get('numarticles', 1)) if raw.get('numarticles') else 1,
        }

    def _format_event(self, ev: Dict) -> Optional[Dict]:
        """Formate un evenement parse en UCDP-like (format compatibilite signals_routes)"""
        try:
            country = self._resolve_country(ev)
            event_type = self._map_to_ucdp(ev)

            # Coordinees : d'abord Event API, fallback pays
            lat = ev.get('geo_lat', 0)
            lon = ev.get('geo_long', 0)
            if lat == 0 and lon == 0:
                coords = self._get_country_coords(country)
                lat, lon = coords

            # Fatalites : estimees depuis Goldstein scale (correlation approximate)
            goldstein = ev.get('goldsteinscale', 0)
            if goldstein <= -7:
                fatalities = 50
            elif goldstein <= -5:
                fatalities = 20
            elif goldstein <= -3:
                fatalities = 5
            else:
                fatalities = 0

            # Acteurs
            actors = []
            if ev.get('actor1name'):
                actors.append(ev['actor1name'])
            if ev.get('actor2name'):
                actors.append(ev['actor2name'])

            # Confiance : base 0.6, +0.1 par geo data, +0.1 par multi-source
            confidence = 0.6
            if lat != 0 or lon != 0:
                confidence += 0.1
            if ev.get('numarticles', 1) > 1:
                confidence += 0.1

            return {
                'id': f"gdelt_{ev.get('globaleventid', '')}",
                'event_type': event_type,
                'category': event_type.lower(),
                'country': country,
                'location': ev.get('geo_fullname', country),
                'latitude': round(lat, 4),
                'longitude': round(lon, 4),
                'date': ev.get('sqldate', ''),
                'fatalities': fatalities,
                'actors': ', '.join(actors[:2]) if actors else 'Unknown',
                'tone': ev.get('avgtone'),
                'source': 'GDELT',
                'url': ev.get('sourceurl', ''),
                'title': ev.get('title', ''),
                'confidence': round(min(1.0, confidence), 2),
            }
        except Exception as e:
            self.logger.debug(f"[GDELT] Format error: {e}")
            return None

    def _classify_category(self, ev: Dict) -> str:
        """Classifie un evenement par categorie (pour security summary)"""
        title_upper = ev.get('title', '').upper()
        root_code = ev.get('eventrootcode', '')

        if root_code in ('09', '19'):
            return 'conflict'
        if any(w in title_upper for w in ['TERROR', 'BOMB', 'JIHAD', 'ISIS']):
            return 'terrorism'
        if any(w in title_upper for w in ['HACK', 'CYBER', 'RANSOMWARE']):
            return 'cyber'
        if any(w in title_upper for w in ['PROTEST', 'RIOT', 'DEMONSTRATION']):
            return 'protest'
        return 'conflict'

    def _map_to_ucdp(self, ev: Dict) -> str:
        """Mappe un evenement GDELT vers type UCDP-like"""
        root_code = ev.get('eventrootcode', '')

        if root_code in self.CAMEO_ROOT_TO_UCDP:
            return self.CAMEO_ROOT_TO_UCDP[root_code]

        title_upper = ev.get('title', '').upper()
        if any(w in title_upper for w in ['BATTLE', 'COMBAT', 'WAR']):
            return 'Battles'
        if any(w in title_upper for w in ['TERROR', 'ATTACK', 'BOMB', 'EXPLOSION']):
            return 'Explosions/Remote violence'
        if any(w in title_upper for w in ['CIVILIAN', 'MASSACRE', 'ATROCITY']):
            return 'Violence against civilians'
        if any(w in title_upper for w in ['PROTEST', 'RIOT']):
            return 'Protests'
        return 'Other conflict'

    # Sourcecountry → conflit couvert (articles régionaux en langue locale)
    # Un article en arabe d'Égypte couvre Gaza, un article russe couvre Ukraine, etc.
    _SOURCE_TO_CONFLICT: Dict[str, str] = {
        # Moyen-Orient
        'EG': 'Palestine',   'JO': 'Palestine',  'PS': 'Palestine',
        'LB': 'Lebanon',     'IL': 'Israel',
        'SA': 'Yemen',       'YE': 'Yemen',
        'IQ': 'Iraq',        'SY': 'Syria',       'IR': 'Iran',
        'KW': 'Iraq',        'QA': 'Palestine',   'AE': 'Yemen',
        # Europe de l'Est
        'UA': 'Ukraine',     'RU': 'Russia',      'BY': 'Ukraine',
        'PL': 'Ukraine',     'CY': 'Ukraine',
        # Afrique
        'SD': 'Sudan',       'ET': 'Ethiopia',    'SO': 'Somalia',
        'ML': 'Mali',        'BF': 'Burkina Faso', 'NE': 'Niger',
        'NG': 'Nigeria',     'CD': 'DR Congo',    'SS': 'South Sudan',
        'MZ': 'Mozambique',  'LY': 'Libya',       'TD': 'Sudan',
        'KE': 'Somalia',     'DJ': 'Somalia',
        # Asie
        'MM': 'Myanmar',     'AF': 'Afghanistan', 'PK': 'Afghanistan',
        'HT': 'Haiti',       'KP': 'North Korea', 'TW': 'Taiwan',
    }

    # Mots-clés pays en conflit dans les titres (fallback pour presse internationale)
    _CONFLICT_COUNTRY_KW: Dict[str, str] = {
        # Anglais / translitérations
        'ukraine': 'Ukraine', 'kyiv': 'Ukraine', 'kharkiv': 'Ukraine',
        'zaporizhzhia': 'Ukraine', 'kherson': 'Ukraine', 'mariupol': 'Ukraine',
        'russia': 'Russia', 'moscow': 'Russia', 'kremlin': 'Russia',
        'gaza': 'Palestine', 'west bank': 'Palestine', 'rafah': 'Palestine',
        'hamas': 'Palestine', 'jenin': 'Palestine',
        'israel': 'Israel', 'tel aviv': 'Israel', 'idf': 'Israel',
        'sudan': 'Sudan', 'khartoum': 'Sudan', 'darfur': 'Sudan',
        'myanmar': 'Myanmar', 'burma': 'Myanmar', 'rangoon': 'Myanmar',
        'syria': 'Syria', 'damascus': 'Syria', 'aleppo': 'Syria',
        'yemen': 'Yemen', 'houthi': 'Yemen', 'sanaa': 'Yemen', 'hodeidah': 'Yemen',
        'iraq': 'Iraq', 'baghdad': 'Iraq', 'mosul': 'Iraq', 'basra': 'Iraq',
        'afghanistan': 'Afghanistan', 'kabul': 'Afghanistan', 'taliban': 'Afghanistan',
        'mali': 'Mali', 'bamako': 'Mali', 'wagner': 'Mali',
        'burkina faso': 'Burkina Faso', 'ouagadougou': 'Burkina Faso',
        'niger': 'Niger', 'niamey': 'Niger',
        'nigeria': 'Nigeria', 'abuja': 'Nigeria', 'boko haram': 'Nigeria',
        'somalia': 'Somalia', 'mogadishu': 'Somalia', 'al-shabaab': 'Somalia',
        'al shabaab': 'Somalia',
        'ethiopia': 'Ethiopia', 'addis ababa': 'Ethiopia', 'tigray': 'Ethiopia',
        'dr congo': 'DR Congo', 'drc': 'DR Congo', 'kinshasa': 'DR Congo',
        'm23': 'DR Congo', 'eastern congo': 'DR Congo',
        'south sudan': 'South Sudan', 'juba': 'South Sudan',
        'mozambique': 'Mozambique', 'cabo delgado': 'Mozambique',
        'haiti': 'Haiti', 'port-au-prince': 'Haiti',
        'libya': 'Libya', 'tripoli': 'Libya', 'benghazi': 'Libya',
        'iran': 'Iran', 'tehran': 'Iran', 'irgc': 'Iran',
        'lebanon': 'Lebanon', 'beirut': 'Lebanon', 'hezbollah': 'Lebanon',
        'taiwan': 'Taiwan', 'taipei': 'Taiwan',
        'north korea': 'North Korea', 'pyongyang': 'North Korea', 'dprk': 'North Korea',
        'pakistan': 'Pakistan', 'islamabad': 'Pakistan',
        'kashmir': 'India',
        # Français
        'soudan': 'Sudan', 'syrie': 'Syria', 'liban': 'Lebanon',
        'ukraine': 'Ukraine', 'yémen': 'Yemen', 'yemen': 'Yemen',
        'libye': 'Libya', 'éthiopie': 'Ethiopia', 'ethiopie': 'Ethiopia',
        'somalie': 'Somalia', 'nigeria': 'Nigeria',
        # Espagnol
        'siria': 'Syria', 'líbano': 'Lebanon', 'rusia': 'Russia',
    }

    def _extract_conflict_country(self, title: str, sourcecountry: str = '') -> str:
        """Extrait le pays en conflit depuis sourcecountry (priorité) puis le titre.
        - sourcecountry : articles régionaux en langue locale (arabe, russe, etc.)
        - titre : fallback pour presse internationale (US, UK, FR)
        Retourne 'Unknown' si aucun pays de conflit identifié.
        """
        # Priorité 1 : sourcecountry dans une zone de conflit connue
        if sourcecountry:
            mapped = self._SOURCE_TO_CONFLICT.get(sourcecountry.upper())
            if mapped:
                return mapped

        # Priorité 2 : mots-clés pays dans le titre (presse internationale)
        title_lower = title.lower()
        for keyword, country in self._CONFLICT_COUNTRY_KW.items():
            if keyword in title_lower:
                return country

        return 'Unknown'

    def _resolve_country(self, ev: Dict) -> str:
        """Resout le nom du pays depuis les champs Events API ou Doc API"""
        # Priorite 1 : geo_countrycode (le plus precis) - Events API
        code = ev.get('geo_countrycode', '')
        if code:
            name = self.COUNTRY_CODE_MAP.get(code.upper(), '')
            if name:
                return name

        # Priorite 1bis : sourcecountry (Doc API) - specifie dans sourcecountry
        code = ev.get('sourcecountry', '')
        if code:
            name = self.COUNTRY_CODE_MAP.get(code.upper(), '')
            if name:
                return name

        # Priorite 2 : actor1countrycode / actor2countrycode - Events API
        for key in ('actor1countrycode', 'actor2countrycode'):
            code = ev.get(key, '')
            if code:
                name = self.COUNTRY_CODE_MAP.get(code.upper(), '')
                if name:
                    return name

        # Priorite 3 : extraire de geo_fullname (format "City, Country")
        fullname = ev.get('geo_fullname', '')
        if fullname and ',' in fullname:
            return fullname.split(',')[-1].strip()

        return 'Unknown'

    def _get_country_coords(self, country: str) -> tuple:
        # Coordonnees approximatives par pays (fallback)
        coords = {
            'Afghanistan': (34.53, 69.17), 'Algeria': (36.75, 3.04),
            'Bangladesh': (23.81, 90.41), 'Burkina Faso': (12.37, -1.52),
            'Burundi': (-3.37, 29.92), 'Cameroon': (7.37, 12.35),
            'Central African Republic': (6.61, 20.94), 'Chad': (15.45, 18.73),
            'Colombia': (4.71, -74.07), 'DR Congo': (-4.44, 15.27),
            'Egypt': (30.04, 31.24), 'Ethiopia': (9.02, 38.75),
            'India': (28.61, 77.21), 'Iran': (35.69, 51.39),
            'Iraq': (33.31, 44.36), 'Israel': (31.77, 35.23),
            'Japan': (35.68, 139.69), 'Kenya': (-1.29, 36.82),
            'Lebanon': (33.89, 35.50), 'Libya': (32.90, 13.18),
            'Mali': (17.57, -3.99), 'Mexico': (19.43, -99.13),
            'Mozambique': (-15.80, 32.60), 'Myanmar': (19.76, 96.08),
            'Nigeria': (9.06, 7.49), 'North Korea': (39.02, 125.75),
            'Pakistan': (33.69, 73.04), 'Palestine': (31.95, 35.21),
            'Philippines': (14.60, 120.98), 'Russia': (55.76, 37.62),
            'Saudi Arabia': (24.71, 46.67), 'Somalia': (5.15, 46.20),
            'South Africa': (-25.75, 28.23), 'South Sudan': (4.86, 31.58),
            'Spain': (40.42, -3.70), 'Sri Lanka': (6.93, 79.85),
            'Sudan': (15.50, 32.56), 'Syria': (33.51, 36.31),
            'Taiwan': (25.03, 121.57), 'Tanzania': (-6.79, 37.28),
            'Thailand': (13.76, 100.50), 'Tunisia': (36.81, 10.18),
            'Turkey': (39.93, 32.86), 'Ukraine': (50.45, 30.52),
            'United Kingdom': (51.51, -0.13), 'United States': (38.91, -77.04),
            'Yemen': (15.35, 44.21),
        }
        return coords.get(country, (0.0, 0.0))
