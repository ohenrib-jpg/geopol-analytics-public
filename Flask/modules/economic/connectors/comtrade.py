"""
Connecteur pour UN Comtrade API
Source officielle des données de commerce international (Nations Unies)

API Documentation: https://comtradeapi.un.org/
Inscription gratuite: https://comtradeapi.un.org/

Avantages vs Eurostat:
- Couverture mondiale (tous les pays)
- Données très détaillées (codes HS à 6 chiffres)
- API stable et bien documentée
- Gratuit avec subscription (500 req/heure)
"""

import logging
import json
import pathlib
import re
import requests
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import time
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)

# Table officielle des reporters COMTRADE (audit du 14/10/2026, A06), copiée de
# https://comtradeapi.un.org/files/v1/app/reference/Reporters.json : un pays inconnu est refusé explicitement au lieu
# d'être envoyé tel quel à l'API (400, cache négatif, puis « pas de données » silencieux).
_REPORTERS_FILE = pathlib.Path(__file__).with_name('comtrade_reporters.json')
_REPORTER_INDEX: Optional[Dict[str, str]] = None


def _reporter_index() -> Dict[str, str]:
    """Code numérique, ISO2 et ISO3 → code numérique COMTRADE (str), lu une fois par processus."""
    global _REPORTER_INDEX
    if _REPORTER_INDEX is None:
        index: Dict[str, str] = {}
        try:
            for rep in json.loads(_REPORTERS_FILE.read_text(encoding='utf-8'))['reporters']:
                code = str(rep['code'])
                index[code] = code
                for alias in (rep.get('iso2'), rep.get('iso3')):
                    if alias and alias.strip():
                        index[alias.strip().upper()] = code
        except (OSError, ValueError, KeyError) as e:
            logger.error("[COMTRADE] Table des reporters illisible (%s) : seuls les alias explicites sont reconnus", e)
        _REPORTER_INDEX = index
    return _REPORTER_INDEX


class ComtradeConnector(ConnectorBase):
    """
    Connecteur pour UN Comtrade API
    Récupère les données de commerce international
    """

    CONNECTOR_NAME = 'comtrade'
    BASE_URL = "https://comtradeapi.un.org/data/v1/get"
    REQUIRED_CONFIG = ['api_keys']  # Liste de clés API
    TIMEOUT_DEFAULT = 30

    # Limites API (gratuit)
    MAX_REQUESTS_PER_HOUR = 500
    REQUEST_DELAY = 1.0  # 1 seconde entre requêtes

    # Alias hors table officielle ; codes numériques, ISO2 et ISO3 se résolvent par comtrade_reporters.json
    COUNTRY_CODES = {
        'EU27': '97',   # European Union (reporter 97 de la table officielle)
        'UK': '826',    # United Kingdom (ISO2 officiel : GB)
        'TW': '490',    # « Other Asia, nes » : Taïwan dans COMTRADE
        'USA': '842', 'CHINA': '156', 'JAPAN': '392',
    }

    # Régions agrégées par get_trade_by_cn (principaux pays, commerce intra-régional compris)
    REGION_GROUPS = {
        'EU27': (['251', '276', '380', '724', '528', '616'], 'Principaux pays EU27'),       # FR, DE, IT, ES, NL, PL
        'AMERICAS': (['842', '124', '76', '484'], 'Principaux pays Amériques'),             # US, CA, BR, MX
        'ASIAPAC': (['156', '392', '410', '36', '699'], 'Principaux pays Asie-Pacifique'),  # CN, JP, KR, AU, IN
    }

    # Produits stratégiques de la balance « tous produits » et des alertes commerciales
    STRATEGIC_PRODUCTS = {
        '280530': 'Terres rares',
        '280519': 'Lithium',
        '854231': 'Circuits intégrés',
        '270900': 'Pétrole',
    }

    # Cache des séries (Redis + base) : données annuelles, révisées lentement
    SERIES_TTL_S = 7 * 86400

    # Mapping codes CN vers codes HS (Harmonized System)
    # Note: CN codes européens ~ HS codes internationaux à 6 chiffres
    CN_TO_HS_MAPPING = {
        '2805': '280530',  # Terres rares (Nd, Dy, Tb, Eu, La, Ce, Pr)
        '280530': '280530',
        '8112': '811292',  # Métaux stratégiques (Ga, Ge, In, Te)
        '811292': '811292',
        '811299': '811299',
        '280480': '280480',  # Arsenic
        '280490': '280490',  # Selenium
        '280519': '280519',  # Lithium
        '2804': '280461',  # Silicium
        '280461': '280461',
        '8542': '854231',  # Circuits intégrés
        '854231': '854231'
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None,
                 redis_client=None, db_manager=None, **kwargs):
        """
        Initialise le connecteur Comtrade

        Args:
            config: Dict avec api_keys (liste de clés API)
            redis_client: Client Redis partagé pour circuit breaker persistant et cache des réponses
            db_manager: base économique (PostgreSQL en production) pour le cache durable des séries
        """
        self._db_manager = db_manager
        # Préparer la config AVANT d'appeler super().__init__()
        config = config or {}

        # Gestion des clés API - Lire depuis config ou .env
        api_keys = config.get('api_keys', [])

        # Si pas de clés dans config, lire depuis l'environnement
        if not api_keys:
            import os
            primary_key = os.getenv('COMTRADE_API_KEY')
            secondary_key = os.getenv('COMTRADE_SECONDARY_KEY')

            api_keys = []
            if primary_key:
                api_keys.append(primary_key)
            if secondary_key:
                api_keys.append(secondary_key)

        # Convertir en liste si string unique
        if isinstance(api_keys, str):
            api_keys = [api_keys]

        # Mettre à jour config avec les clés API
        config['api_keys'] = api_keys
        self.api_keys = api_keys

        # Initialiser la classe parente avec config mise à jour
        super().__init__(config, **kwargs)

        # Redis client pour circuit breaker + garde fraîcheur persistants
        self._rc = redis_client

        # Configuration de la rotation des clés
        self.current_key_index = 0
        self.max_retries = 3
        self.backoff_factor = 2  # backoff exponentiel

        # Session HTTP
        self.session = requests.Session()

        # Headers initiaux
        headers = {
            'User-Agent': 'Geopol-Analytics/2.0',
            'Accept': 'application/json'
        }

        # Ajouter la première clé API aux headers
        if self.api_keys:
            headers['Ocp-Apim-Subscription-Key'] = self.api_keys[0]
            self.logger.info(f"[COMTRADE] Initialisé avec {len(self.api_keys)} clé(s) API")
        else:
            self.logger.warning("[COMTRADE] Initialisé sans clé API (accès public limité)")

        self.session.headers.update(headers)

        # Monitoring des quotas
        self.request_count = {i: 0 for i in range(len(self.api_keys))} if self.api_keys else {}
        self._session_start = datetime.now()
        self.last_request_time = datetime.now()
        self.quota_warnings = []  # Pour stocker les avertissements de quota
        self.total_requests = 0

    # ── Circuit breaker Redis (persistant entre restarts) ──────────────

    def _is_quota_blocked(self) -> bool:
        """Vérifie si le circuit breaker quota est actif (Redis-backed)."""
        if self._rc:
            try:
                return self._rc.exists('comtrade:circuit:blocked') == 1
            except Exception:
                pass
        return False

    def _activate_circuit_breaker(self, seconds: int = 3600):
        """Active le circuit breaker pour `seconds` secondes (Redis TTL)."""
        if self._rc:
            try:
                self._rc.setex('comtrade:circuit:blocked', seconds, '1')
                self.logger.warning(
                    f"[COMTRADE] Circuit breaker Redis activé — bloqué {seconds // 60}min"
                )
            except Exception as e:
                self.logger.warning(f"[COMTRADE] Redis circuit breaker write failed: {e}")

    def _deactivate_circuit_breaker(self):
        """Désactive le circuit breaker (rotation de clé réussie)."""
        if self._rc:
            try:
                self._rc.delete('comtrade:circuit:blocked')
            except Exception:
                pass

    def _quota_allows(self) -> bool:
        """Gouverneur de quotas partagé (100 appels/h, Redis, tous processus) : consulté avant chaque appel HTTP."""
        try:
            from Flask.modules.tradebot.quota_governor import may_call
        except Exception:                      # module indisponible : le gouverneur lui-même est ouvert par défaut
            return True
        return may_call('comtrade')

    @classmethod
    def reporter_code(cls, region: Optional[str]) -> Optional[str]:
        """Code numérique COMTRADE d'un pays (code numérique, ISO2, ISO3 ou alias), ou None s'il est inconnu."""
        key = str(region or '').strip().upper()
        if not key:
            return None
        return cls.COUNTRY_CODES.get(key) or _reporter_index().get(key)

    # ── Cache des réponses : Redis (le cache centralisé n'est pas branché en production) ──

    def _get_cached(self, key: str) -> Optional[Any]:
        if self._rc:
            try:
                raw = self._rc.get(f'comtrade:cache:{key}')
                if raw:
                    return json.loads(raw.decode('utf-8') if isinstance(raw, bytes) else raw)
            except (TypeError, ValueError) as e:
                self.logger.debug(f"[COMTRADE] Cache illisible {key}: {e}")
            except Exception as e:
                self.logger.debug(f"[COMTRADE] Lecture cache Redis {key}: {e}")
        return super()._get_cached(key)

    def _set_cache(self, key: str, value: Any, ttl: int = 3600):
        """ttl en secondes."""
        if self._rc:
            try:
                self._rc.setex(f'comtrade:cache:{key}', int(ttl), json.dumps(value, default=str))
            except Exception as e:
                self.logger.debug(f"[COMTRADE] Écriture cache Redis {key}: {e}")
        super()._set_cache(key, value, ttl=ttl)

    # ── Cache durable en base (7 jours) : survit à un vidage de Redis sans re-consommer le quota ──

    _DB_READY = False

    def _db_conn(self):
        conn = self._db_manager.get_connection()
        if not ComtradeConnector._DB_READY:
            conn.execute("CREATE TABLE IF NOT EXISTS comtrade_cache ("
                         "cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, fetched_at TEXT NOT NULL)")
            conn.commit()
            ComtradeConnector._DB_READY = True
        return conn

    def db_cache_get(self, key: str, max_age_s: int) -> Optional[Any]:
        """Valeur gardée en base pour `key` si elle a moins de `max_age_s` secondes, sinon None."""
        if not self._db_manager:
            return None
        try:
            conn = self._db_conn()
            try:
                row = conn.execute("SELECT payload, fetched_at FROM comtrade_cache WHERE cache_key = ?",
                                   (key,)).fetchone()
            finally:
                conn.close()
            if not row:
                return None
            fetched_at = datetime.fromisoformat(str(row[1]))
            if fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - fetched_at).total_seconds() > max_age_s:
                return None
            return json.loads(row[0])
        except Exception as e:
            self.logger.debug(f"[COMTRADE] Lecture cache base {key}: {e}")
            return None

    def db_cache_put(self, key: str, value: Any) -> None:
        if not self._db_manager:
            return
        try:
            conn = self._db_conn()
            try:
                conn.execute("INSERT INTO comtrade_cache (cache_key, payload, fetched_at) VALUES (?, ?, ?) "
                             "ON CONFLICT (cache_key) DO UPDATE SET payload = excluded.payload, "
                             "fetched_at = excluded.fetched_at",
                             (key, json.dumps(value, default=str), datetime.now(timezone.utc).isoformat()))
                conn.commit()
            finally:
                conn.close()
        except Exception as e:
            self.logger.warning(f"[COMTRADE] Écriture cache base {key}: {e}")

    # ── Garde de fraîcheur (ne pas ré-appeler si données récentes) ───

    def _get_last_collection_ts(self, reporter: str, hs_code: str) -> Optional[float]:
        """Retourne le timestamp de la dernière collecte réussie pour ce couple."""
        if not self._rc:
            return None
        try:
            val = self._rc.get(f'comtrade:last_ok:{reporter}:{hs_code}')
            return float(val) if val else None
        except Exception:
            return None

    def _set_last_collection_ts(self, reporter: str, hs_code: str):
        """Enregistre le timestamp de collecte réussie (TTL 48h)."""
        if not self._rc:
            return
        try:
            self._rc.setex(
                f'comtrade:last_ok:{reporter}:{hs_code}',
                172800,  # 48h
                str(time.time())
            )
        except Exception:
            pass

    def _should_skip_collection(self, reporter: str, hs_code: str,
                                 min_interval_hours: int = 24) -> bool:
        """
        Retourne True si la dernière collecte réussie date de moins de
        `min_interval_hours` heures. Données COMTRADE = mensuelles/annuelles,
        pas besoin de re-collecter toutes les heures.
        """
        last_ts = self._get_last_collection_ts(reporter, hs_code)
        if last_ts is None:
            return False  # Jamais collecté → on y va
        age_hours = (time.time() - last_ts) / 3600
        if age_hours < min_interval_hours:
            self.logger.debug(
                f"[COMTRADE] Skip {reporter}/HS{hs_code} — collecté il y a {age_hours:.1f}h "
                f"(seuil {min_interval_hours}h)"
            )
            return True
        return False

    def _increment_request_count(self):
        """Incrémente le compteur de requêtes pour la clé actuelle et le total"""
        self.total_requests += 1
        if self.api_keys:
            current_key = self.current_key_index
            self.request_count[current_key] = self.request_count.get(current_key, 0) + 1
            self.last_request_time = datetime.now()

            # Log périodique (toutes les 10 requêtes)
            if self.total_requests % 10 == 0:
                self._log_quota_status()

    def _log_quota_status(self):
        """Log l'état des quotas pour monitoring"""
        if not self.api_keys:
            return

        now = datetime.now()
        time_since_start = (now - self._session_start).total_seconds()
        requests_per_hour = self.total_requests / (time_since_start / 3600) if time_since_start > 1 else 0

        status_msg = f"[QUOTA] COMTRADE - Total: {self.total_requests} req, "
        status_msg += f"Récent: {requests_per_hour:.1f} req/h, "
        status_msg += f"Clé actuelle: {self.current_key_index} ({self.request_count.get(self.current_key_index, 0)} req)"

        if len(self.api_keys) > 1:
            status_msg += f", Clés disponibles: {len(self.api_keys)}"

        # Avertissement si approche de la limite (450/500)
        if requests_per_hour > 400:
            warning = f"⚠️  Quota COMTRADE élevé: {requests_per_hour:.0f} req/h (limite: 500)"
            self.logger.warning(warning)
            self.quota_warnings.append((now.isoformat(), warning))

        self.logger.info(status_msg)

    def _get_cache_key(self, reporter_code: str, hs_code: str, year: int,
                       flow_code: str = 'M', partner_code: str = '0') -> str:
        """Génère une clé de cache unique pour les paramètres COMTRADE"""
        key_parts = [
            'comtrade',
            f'reporter_{reporter_code}',
            f'hs_{hs_code}',
            f'year_{year}',
            f'flow_{flow_code}',
            f'partner_{partner_code}'
        ]
        return '_'.join(key_parts)

    def _get_cache_ttl_hours(self, year: int) -> int:
        """
        Détermine le TTL du cache en fonction de l'année des données.
        Stratégie agressive: données historiques = TTL long, année courante = TTL moyen.
        """
        current_year = datetime.now().year

        if year < current_year - 1:
            # Données historiques (plus de 2 ans): cache très long (30 jours)
            return 30 * 24  # 30 jours
        elif year < current_year:
            # Année précédente: cache long (7 jours)
            return 7 * 24  # 7 jours
        else:
            # Année en cours: cache moyen (3 jours) - données peuvent être mises à jour
            return 3 * 24  # 3 jours

    def get_quota_stats(self) -> Dict[str, Any]:
        """
        Retourne les statistiques des quotas et de l'utilisation des clés API

        Returns:
            Dict avec statistiques détaillées
        """
        now = datetime.now()
        time_since_last = (now - self.last_request_time).total_seconds()

        # Calculer le taux horaire
        requests_per_hour = 0
        if time_since_last > 0:
            requests_per_hour = self.total_requests / (time_since_last / 3600)

        # Préparer les stats par clé
        key_stats = {}
        if self.api_keys:
            for i, key in enumerate(self.api_keys):
                key_stats[f'key_{i}'] = {
                    'requests': self.request_count.get(i, 0),
                    'is_current': i == self.current_key_index,
                    'key_preview': f"{key[:8]}..." if key else "None"
                }

        return {
            'total_requests': self.total_requests,
            'requests_per_hour': round(requests_per_hour, 2),
            'current_key_index': self.current_key_index,
            'available_keys': len(self.api_keys) if self.api_keys else 0,
            'key_statistics': key_stats,
            'last_request_time': self.last_request_time.isoformat(),
            'quota_warnings_count': len(self.quota_warnings),
            'quota_warnings': self.quota_warnings[-5:] if self.quota_warnings else [],  # 5 derniers
            'quota_limit': 500,  # COMTRADE free tier
            'quota_usage_percent': round(min(requests_per_hour / 500 * 100, 100), 2) if requests_per_hour > 0 else 0
        }

    def rotate_key(self):
        """Passe à la clé API suivante dans la liste"""
        if len(self.api_keys) <= 1:
            return False

        # Logger les statistiques avant rotation
        if self.api_keys:
            old_key = (self.current_key_index - 1) % len(self.api_keys) if self.current_key_index > 0 else len(self.api_keys) - 1
            old_count = self.request_count.get(old_key, 0)
            self.logger.info(f"[ROTATE] Rotation clé COMTRADE: Clé {old_key} → {self.current_key_index} "
                           f"(req: {old_count})")

        self.current_key_index = (self.current_key_index + 1) % len(self.api_keys)
        self.session.headers.update({'Ocp-Apim-Subscription-Key': self.api_keys[self.current_key_index]})

        # Log des quotas après rotation
        self._log_quota_status()

        return True

    def normalize_cn_to_hs(self, cn_code: str) -> str:
        """
        Normalise un code CN (Combined Nomenclature) vers un code HS à 6 chiffres.

        Règles:
        1. Si le code est dans le mapping explicite, utiliser ce mapping
        2. Si le code a 8 chiffres, prendre les 6 premiers (correspondance CN -> HS)
        3. Si le code a 6 chiffres, considérer que c'est déjà un code HS
        4. Sinon, retourner le code tel quel (peut nécessiter un mapping supplémentaire)
        """
        # Vérifier le mapping explicite
        if cn_code in self.CN_TO_HS_MAPPING:
            return self.CN_TO_HS_MAPPING[cn_code]

        # Normalisation automatique basée sur la longueur
        if len(cn_code) == 8:
            # Code CN 8 chiffres: les 6 premiers sont le code HS
            hs_code = cn_code[:6]
            self.logger.debug(f"Normalisation CN {cn_code} -> HS {hs_code} (8→6 chiffres)")
            return hs_code
        elif len(cn_code) == 6:
            # Déjà un code HS probable
            return cn_code
        else:
            # Autres longueurs: retourner tel quel (mapping peut être nécessaire)
            self.logger.warning(f"Code CN {cn_code} de longueur {len(cn_code)} non standard - mapping HS peut être nécessaire")
            return cn_code

    def get_trade_data(self,
                       reporter_code: str,
                       hs_code: str,
                       year: int = 2023,
                       flow_code: str = 'M',  # M=imports, X=exports
                       partner_code: str = '0',
                       use_cache: bool = True) -> Optional[Dict[str, Any]]:
        """
        Récupère les données de commerce depuis Comtrade avec retries et rotation de clés

        Args:
            reporter_code: Code numérique pays reporter (ex: '842' pour USA, '251' pour France)
            hs_code: Code HS à 6 chiffres (ex: '280530')
            year: Année (2000-2023)
            flow_code: 'M' (imports), 'X' (exports), ou 'all'
            partner_code: Code numérique pays partenaire ou '0' pour monde entier
            use_cache: Si True, utilise le cache (recommandé pour réduire les appels API)

        Returns:
            Dict de données (success True ; no_record True si COMTRADE n'a aucune ligne) ou échec explicite
            (success False, error_type) — jamais None ni zéros inventés.
        """
        if self._is_quota_blocked():
            self.logger.debug("[COMTRADE] Quota bloqué (circuit breaker Redis)")
            return {'success': False, 'error_type': 'rate_limit', 'error': 'Quota bloqué (circuit breaker)'}

        cache_key = self._get_cache_key(reporter_code, hs_code, year, flow_code, partner_code)
        # Garde de fraîcheur : données annuelles, un couple collecté depuis moins de 24 h se relit dans le cache
        if use_cache or self._should_skip_collection(reporter_code, hs_code, min_interval_hours=24):
            cached = self._get_cached(cache_key)
            if cached:
                self.logger.debug(f"[CACHE] Hit: {cache_key}")
                return cached

        # Cache négatif : ne pas retenter un combo qui a renvoyé 400
        neg_key = f"comtrade:neg:{reporter_code}:{hs_code}:{year}"
        if self._rc:
            try:
                if self._rc.exists(neg_key):
                    self.logger.debug(f"[COMTRADE] Cache négatif actif pour {reporter_code}:{hs_code}:{year}")
                    return {'success': False, 'error_type': 'bad_request',
                            'error': f'Requête refusée par COMTRADE (400) pour {reporter_code}/HS{hs_code}/{year}'}
            except Exception:
                pass

        params = {
            'period': str(year),
            'reporterCode': reporter_code,
            'cmdCode': hs_code,
            'flowCode': flow_code,
            'partnerCode': partner_code,
            'motCode': '0',        # 0 = tous modes de transport
            'customsCode': 'C00',  # C00 = toutes procédures douanières
            'partner2Code': '0',
        }
        data, failure = self._request(params, f"{reporter_code} - HS {hs_code} ({year})")
        if failure:
            if failure.get('error_type') == 'bad_request' and self._rc:
                try:
                    self._rc.setex(neg_key, 86400, '400')       # 24 h : retrier ne sert à rien
                except Exception:
                    pass
            return failure

        parsed_data = self._parse_response(data, reporter_code, hs_code, year)
        if parsed_data and parsed_data.get('success'):
            self._set_cache(cache_key, parsed_data, ttl=self._get_cache_ttl_hours(year) * 3600)
            self._set_last_collection_ts(reporter_code, hs_code)
        return parsed_data

    def _request(self, params: Dict[str, str], label: str, freq: str = 'A'):
        """Un appel HTTP COMTRADE : coupe-circuit, gouverneur de quotas, délai, reprises sur 5xx et délai dépassé.

        Returns:
            (json, None) si l'API a répondu 200, sinon (None, échec explicite avec error_type).
        """
        url = f"{self.BASE_URL}/C/{freq}/HS"  # C=Commodities, A=Annual ou M=Monthly, HS=Harmonized System
        for retry in range(self.max_retries):
            if self._is_quota_blocked():
                return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Quota bloqué (circuit breaker)'}
            if not self._quota_allows():
                return None, {'success': False, 'error_type': 'quota',
                              'error': 'Budget COMTRADE du gouverneur de quotas épuisé : appel reporté'}
            try:
                self.logger.info(f"[DATA] Comtrade (retry {retry + 1}/{self.max_retries}): {label}")
                time.sleep(self.REQUEST_DELAY)
                self._increment_request_count()
                response = self.session.get(url, params=params, timeout=self.TIMEOUT_DEFAULT)
            except requests.Timeout:
                self.logger.error(f"[ERROR] Comtrade: Timeout (retry {retry + 1}/{self.max_retries})")
                time.sleep(self.backoff_factor ** retry)
                continue
            except Exception as e:
                self.logger.error(f"[ERROR] Comtrade error (retry {retry + 1}/{self.max_retries}): {e}")
                time.sleep(self.backoff_factor ** retry)
                continue

            status = response.status_code
            if status == 200:
                try:
                    return response.json(), None
                except ValueError:
                    return None, {'success': False, 'error_type': 'api', 'error': f'Réponse COMTRADE illisible ({label})'}
            if status == 401:
                self.logger.error("[ERROR] Comtrade: authentification requise (clé API invalide)")
                return None, {'success': False, 'error_type': 'auth', 'error': 'Authentification requise (clé API invalide)'}
            if status == 403:
                error_msg = response.text[:200] if response.text else ''
                self.logger.warning(f"[WARN] Comtrade 403: {error_msg}")
                if 'quota' in error_msg.lower():
                    # Temps de reconstitution annoncé par l'API, sinon 1 h
                    m = re.search(r'replenished in (\d+):(\d+):(\d+)', error_msg)
                    seconds = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + 30) if m else 3600
                    self._activate_circuit_breaker(seconds)
                    self.logger.warning(f"[COMTRADE] Quota epuise — circuit breaker {seconds // 60}min")
                    return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Quota epuise (403)'}
                return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Acces interdit (403)'}
            if status == 429:
                self._activate_circuit_breaker(3600)
                self.logger.warning("[COMTRADE] Rate limit 429 — circuit breaker 60min")
                return None, {'success': False, 'error_type': 'rate_limit', 'error': 'Rate limit (429)'}
            if status == 400:
                self.logger.warning(f"[WARN] Comtrade: Bad Request 400 ({label})")
                return None, {'success': False, 'error_type': 'bad_request', 'error': f'Bad Request 400 ({label})'}
            # 5xx et autres : nouvel essai après attente
            self.logger.warning(f"[WARN] Comtrade: Status {status}")
            time.sleep(self.backoff_factor ** retry)

        self.logger.error(f"[ERROR] Comtrade: échec après {self.max_retries} tentatives ({label})")
        return None, {'success': False, 'error_type': 'api',
                      'error': f'Échec après {self.max_retries} tentatives ({label})'}

    def _parse_response(self, data: Dict, reporter_code: str, hs_code: str, year: int) -> Optional[Dict[str, Any]]:
        """Parse la réponse Comtrade"""
        try:
            # Réponse 200 sans aucune ligne : commerce nul, confidentiel, ou année pas encore déclarée. Ce n'est pas
            # une panne ; c'est marqué no_record pour que l'appelant ne le confonde pas avec une valeur mesurée.
            if 'data' not in data or not data['data']:
                self.logger.debug(f"[comtrade] Aucune ligne pour {reporter_code}/HS {hs_code} ({year})")
                return {
                    'success': True, 'no_record': True, 'hs_code': hs_code, 'reporter': reporter_code,
                    'year': year, 'imports': 0.0, 'exports': 0.0, 'trade_balance': 0.0, 'import_sources': {},
                    'dependency_ratio': None, 'unit': 'Millions USD', 'source': f'UN Comtrade ({year})',
                    'note': 'Aucune ligne déclarée à COMTRADE pour ce flux',
                }

            # Agréger les données
            total_imports = 0
            total_exports = 0
            import_sources = {}

            for record in data['data']:
                flow = record.get('flowCode', '')
                value = record.get('primaryValue', 0) or 0  # Valeur en USD
                partner = record.get('partnerCode', 'unknown')

                if flow == 'M':  # Imports
                    total_imports += value
                    # partnerCode arrive en entier : 0 (« Monde ») passait le filtre et devenait l'unique
                    # fournisseur, d'où une concentration HHI fabriquée à 1
                    if str(partner) not in ('0', 'all', 'W00'):
                        import_sources[partner] = import_sources.get(partner, 0) + value

                elif flow == 'X':  # Exports
                    total_exports += value

            # Convertir USD en tonnes (approximation si nécessaire)
            # Pour les matériaux stratégiques, on peut estimer le poids
            # Ici on garde les valeurs en USD pour cohérence

            total_trade = total_imports + total_exports
            dependency_ratio = (total_imports / total_trade * 100) if total_trade > 0 else 0

            # Vérifier fraîcheur des données
            data_date = f"{year}-12-31"
            freshness = self._check_freshness(data_date)

            result = {
                'success': True,
                'hs_code': hs_code,
                'reporter': reporter_code,
                'year': year,
                'imports': round(total_imports / 1000000, 2),  # Millions USD
                'exports': round(total_exports / 1000000, 2),  # Millions USD
                'trade_balance': round((total_exports - total_imports) / 1000000, 2),
                'import_sources': {k: round(v / 1000000, 2) for k, v in import_sources.items()},
                'dependency_ratio': round(dependency_ratio, 2),
                'unit': 'Millions USD',
                'source': f'UN Comtrade ({year})',
                'note': f'Données officielles Nations Unies - Commerce international {year}',
                'data_source': {
                    'type': 'real_api',
                    'api': 'UN Comtrade',
                    'dataset': f'HS{hs_code}',
                    'confidence': 'high',
                    'last_update': data_date,
                    'freshness': freshness
                }
            }

            self.logger.info(f"[OK] Comtrade {reporter_code} HS{hs_code}: Imports=${total_imports/1e6:.1f}M, Exports=${total_exports/1e6:.1f}M")

            return result

        except Exception as e:
            return self._handle_error(e, f"_parse_response({hs_code})")

    def _check_freshness(self, last_update_str: str) -> Dict[str, Any]:
        """Vérifie la fraîcheur des données (même logique qu'Eurostat)"""
        try:
            last_update = datetime.strptime(last_update_str, '%Y-%m-%d')
            now = datetime.now()
            age_days = (now - last_update).days

            MAX_AGE = 730  # 2 ans pour données annuelles
            WARN_AGE = 365  # 1 an

            if age_days > MAX_AGE:
                return {
                    'fresh': False,
                    'age_days': age_days,
                    'status': 'too_old',
                    'message': f'Données trop anciennes ({age_days} jours)'
                }
            elif age_days > WARN_AGE:
                return {
                    'fresh': True,
                    'age_days': age_days,
                    'status': 'warning',
                    'message': f'Données de {last_update.year} (à actualiser)'
                }
            else:
                return {
                    'fresh': True,
                    'age_days': age_days,
                    'status': 'ok',
                    'message': f'Données récentes ({last_update.year})'
                }
        except Exception as e:
            self.logger.error(f"Erreur vérification fraîcheur: {e}")
            return {
                'fresh': False,
                'age_days': 999,
                'status': 'error',
                'message': 'Erreur vérification'
            }

    @staticmethod
    def _measured(data) -> bool:
        """Réponse exploitable de get_trade_data (une panne est un dict success False, jamais des zéros)."""
        return isinstance(data, dict) and data.get('success') is True

    @classmethod
    def _flows_measured(cls, imports_data, exports_data):
        """(importations mesurées, exportations mesurées). Aucune ligne dans les deux sens = année non déclarée (ou
        produit absent) : rien n'est mesuré. Aucune ligne dans un seul sens alors que l'autre est déclaré = zéro."""
        got_m, got_x = cls._measured(imports_data), cls._measured(exports_data)
        if got_m and got_x and imports_data.get('no_record') and exports_data.get('no_record'):
            return False, False
        if got_m and imports_data.get('no_record') and not got_x:
            got_m = False
        if got_x and exports_data.get('no_record') and not got_m:
            got_x = False
        return got_m, got_x

    @staticmethod
    def _failure_of(*responses) -> Dict[str, Any]:
        for r in responses:
            if isinstance(r, dict) and r.get('success') is False:
                return r
        return {}

    def get_trade_by_cn(self, cn_code: str, region: str = 'EU27', year: int = 2023) -> Optional[Dict[str, Any]]:
        """
        Récupère les données de commerce pour un code CN (compatible avec Eurostat)

        Args:
            cn_code: Code CN à 2-8 chiffres
            region: région agrégée (EU27, AMERICAS, ASIAPAC) ou pays (code numérique, ISO2, ISO3)
            year: Année

        Returns:
            Dict avec imports/exports. Un flux en panne vaut None (partial True, missing_flows), jamais 0 ; si aucun
            flux n'est mesuré : success False, unavailable True.
        """
        hs_code = self.normalize_cn_to_hs(cn_code)
        region_up = str(region or '').upper()
        if region_up in self.REGION_GROUPS:
            members, label = self.REGION_GROUPS[region_up]
            return self._get_region_aggregate(hs_code, year, region_up, members, label)

        reporter = self.reporter_code(region)
        if not reporter:
            return {'success': False, 'error_type': 'unknown_reporter', 'region': region,
                    'error': f"Pays inconnu de la table officielle COMTRADE : {region}"}

        imports_data = self.get_trade_data(reporter, hs_code, year, flow_code='M')
        exports_data = self.get_trade_data(reporter, hs_code, year, flow_code='X')
        got_m, got_x = self._flows_measured(imports_data, exports_data)
        if not got_m and not got_x:
            failure = self._failure_of(imports_data, exports_data)
            return {'success': False, 'unavailable': True, 'region': region, 'hs_code': hs_code, 'year': year,
                    'error_type': failure.get('error_type', 'no_record'),
                    'error': failure.get('error') or f"Aucune ligne COMTRADE pour HS {hs_code} ({region}, {year})"}

        imports = imports_data.get('imports') if got_m else None
        exports = exports_data.get('exports') if got_x else None
        both = got_m and got_x
        total_trade = (imports or 0) + (exports or 0)
        data_date = f"{year}-12-31"
        return {
            'success': True,
            'partial': not both,
            'missing_flows': [f for f, ok in (('imports', got_m), ('exports', got_x)) if not ok],
            'no_record_flows': [f for f, ok, d in (('imports', got_m, imports_data), ('exports', got_x, exports_data))
                                if ok and d.get('no_record')],
            'cn_code': cn_code,
            'hs_code': hs_code,
            'region': region,
            'year': year,
            'imports': imports,
            'exports': exports,
            'trade_balance': round(exports - imports, 2) if both else None,
            'import_sources': imports_data.get('import_sources', {}) if got_m else {},
            'dependency_ratio': round(imports / total_trade * 100, 2) if both and total_trade > 0 else None,
            'unit': 'Millions USD',
            'source': f'UN Comtrade ({year})',
            'note': f'Données officielles Nations Unies - Commerce international {year}',
            'data_source': {
                'type': 'real_api',
                'api': 'UN Comtrade',
                'dataset': f'HS{hs_code}',
                'confidence': 'high' if both else 'partial',
                'last_update': data_date,
                'freshness': self._check_freshness(data_date)
            }
        }

    def _get_region_aggregate(self, hs_code: str, year: int,
                              region: str, country_codes: list,
                              label: str = '') -> Dict[str, Any]:
        """Agrège les principaux pays d'une région. Un pays en panne est exclu et nommé (coverage), jamais compté
        à zéro ; la balance n'est calculée que si les deux flux couvrent les mêmes pays."""
        self.logger.info(f"[DATA] Agrégation {region} pour HS {hs_code} ({label})")

        imports_by, exports_by, sources = {}, {}, {}
        for country in country_codes:
            m = self.get_trade_data(country, hs_code, year, flow_code='M')
            x = self.get_trade_data(country, hs_code, year, flow_code='X')
            got_m, got_x = self._flows_measured(m, x)
            if got_m:
                imports_by[country] = m.get('imports') or 0
                for partner, value in (m.get('import_sources') or {}).items():
                    sources[partner] = sources.get(partner, 0) + (value or 0)
            if got_x:
                exports_by[country] = x.get('exports') or 0

        coverage = {'requested': list(country_codes), 'imports': sorted(imports_by), 'exports': sorted(exports_by),
                    'missing': [c for c in country_codes if c not in imports_by or c not in exports_by]}
        if not imports_by and not exports_by:
            self.logger.debug(f"[comtrade] Aucun pays mesuré {region} pour HS {hs_code} ({year})")
            return {'success': False, 'unavailable': True, 'region': region, 'hs_code': hs_code, 'year': year,
                    'coverage': coverage,
                    'error': f"Aucun pays de {region} mesuré par COMTRADE pour HS {hs_code} ({year})"}

        total_imports = round(sum(imports_by.values()), 2) if imports_by else None
        total_exports = round(sum(exports_by.values()), 2) if exports_by else None
        same_scope = set(imports_by) == set(exports_by)
        total_trade = (total_imports or 0) + (total_exports or 0)
        data_date = f"{year}-12-31"
        return {
            'success': True,
            'partial': bool(coverage['missing']),
            'coverage': coverage,
            'hs_code': hs_code,
            'region': region,
            'year': year,
            'imports': total_imports,
            'exports': total_exports,
            'trade_balance': round(total_exports - total_imports, 2) if same_scope else None,
            'import_sources': sources,
            'dependency_ratio': round(total_imports / total_trade * 100, 2) if same_scope and total_trade > 0 else None,
            'unit': 'Millions USD',
            'source': f'UN Comtrade ({year}) - Agrégation {region}',
            'note': f'{label}: {", ".join(country_codes)}',
            'data_source': {
                'type': 'real_api',
                'api': f'UN Comtrade ({region} aggregated)',
                'dataset': f'HS{hs_code}',
                'confidence': 'partial' if coverage['missing'] else 'high',
                'last_update': data_date,
                'freshness': self._check_freshness(data_date)
            }
        }

    def get_trade_balance(self, country: str, product_code: str, year: str) -> Dict[str, Any]:
        """
        Récupère les données de balance commerciale pour un pays et produit donné

        Args:
            country: Code pays (EU27, US, CN, JP, etc.)
            product_code: Code produit HS ou 'all' pour les produits stratégiques
            year: Année

        Returns:
            Dict avec données de balance commerciale ; 'all' publie la couverture et échoue (unavailable) quand aucun
            produit n'est mesuré, au lieu d'un « succès » vide.
        """
        try:
            if product_code == 'all':
                results, missing = {}, []
                for hs_code, name in self.STRATEGIC_PRODUCTS.items():
                    data = self.get_trade_by_cn(hs_code, country, int(year))
                    if data and data.get('success'):
                        results[hs_code] = {
                            'name': name,
                            'imports': data.get('imports'),
                            'exports': data.get('exports'),
                            'balance': data.get('trade_balance'),
                            'dependency_ratio': data.get('dependency_ratio'),
                            'partial': bool(data.get('partial')),
                            'unit': 'Millions USD'
                        }
                    else:
                        results[hs_code] = None
                        missing.append(hs_code)

                coverage = {'requested': len(self.STRATEGIC_PRODUCTS),
                            'measured': len(self.STRATEGIC_PRODUCTS) - len(missing), 'missing': missing}
                if not coverage['measured']:
                    return {'success': False, 'unavailable': True, 'country': country, 'year': year,
                            'coverage': coverage,
                            'error': f"COMTRADE n'a fourni aucun des produits stratégiques ({country}, {year})"}
                return {
                    'success': True,
                    'country': country,
                    'year': year,
                    'products': results,
                    'coverage': coverage,
                    'partial': bool(missing),
                    'source': 'UN Comtrade',
                    'note': 'Données agrégées pour produits stratégiques'
                }
            else:
                # Produit spécifique
                data = self.get_trade_by_cn(product_code, country, int(year))
                if data and data.get('success'):
                    return {
                        'success': True,
                        'country': country,
                        'year': year,
                        'partial': bool(data.get('partial')),
                        'product': {
                            'hs_code': product_code,
                            'name': data.get('name', f'HS {product_code}'),
                            'imports': data.get('imports'),
                            'exports': data.get('exports'),
                            'balance': data.get('trade_balance'),
                            'dependency_ratio': data.get('dependency_ratio'),
                            'unit': 'Millions USD'
                        },
                        'source': 'UN Comtrade'
                    }
                return {'success': False, 'unavailable': bool((data or {}).get('unavailable', True)),
                        'country': country, 'year': year,
                        'error': (data or {}).get('error') or f"Données non disponibles pour {product_code}"}

        except Exception as e:
            return self._handle_error(e, f"get_trade_balance({country}, {product_code})")

    def get_annual_series(self, reporters: List[str], hs_codes: List[str], years: List[int],
                          flows=('M', 'X')) -> Dict[str, Any]:
        """Séries annuelles de plusieurs pays, produits, années et flux en UN seul appel (paramètres multi-valeurs de
        l'API), au lieu d'une boucle séquentielle année par année. Mise en cache 7 jours (Redis et base).

        Returns:
            {'success': True, 'values': {reporter: {hs: {flow: {année: {'value_usd', 'net_wgt_kg'}}}}}, ...}. Une
            combinaison absente n'est pas mesurée : jamais remplacée par zéro. Échec explicite sinon.
        """
        codes = []
        for rep in reporters:
            code = self.reporter_code(rep)
            if not code:
                return {'success': False, 'error_type': 'unknown_reporter',
                        'error': f"Pays inconnu de la table officielle COMTRADE : {rep}"}
            codes.append(code)
        hs_list = [str(h) for h in hs_codes]
        year_list = sorted({int(y) for y in years})
        flow_list = list(flows)
        key = (f"series:{','.join(codes)}:{','.join(hs_list)}:"
               f"{','.join(str(y) for y in year_list)}:{','.join(flow_list)}")

        cached = self._get_cached(key)
        if not cached:
            cached = self.db_cache_get(key, self.SERIES_TTL_S)
            if cached:
                self._set_cache(key, cached, ttl=self.SERIES_TTL_S)
        if cached:
            return dict(cached, cached=True)

        params = {
            'period': ','.join(str(y) for y in year_list),
            'reporterCode': ','.join(codes),
            'cmdCode': ','.join(hs_list),
            'flowCode': ','.join(flow_list),
            'partnerCode': '0',
            'motCode': '0',
            'customsCode': 'C00',
            'partner2Code': '0',
        }
        data, failure = self._request(params, f"séries {','.join(codes)} HS {','.join(hs_list)} "
                                              f"{year_list[0]}-{year_list[-1]}")
        if failure:
            return failure

        values: Dict[str, Any] = {}
        for record in (data or {}).get('data') or []:
            rep = str(record.get('reporterCode'))
            hs = str(record.get('cmdCode'))
            flow = record.get('flowCode')
            year = str(record.get('refYear') or record.get('period') or '')[:4]
            if rep not in codes or hs not in hs_list or flow not in flow_list or not year.isdigit():
                continue
            try:
                value = float(record.get('primaryValue'))
            except (TypeError, ValueError):
                continue                                     # valeur absente : non mesurée, pas zéro
            try:
                weight = float(record.get('netWgt'))
                weight = weight if weight > 0 else None      # 0 ou vide : poids non déclaré
            except (TypeError, ValueError):
                weight = None
            cell = values.setdefault(rep, {}).setdefault(hs, {}).setdefault(flow, {})
            if year in cell:                                 # lignes multiples : somme ; poids seulement s'il est partout
                prev = cell[year]
                weight = (prev['net_wgt_kg'] + weight) if prev['net_wgt_kg'] is not None and weight is not None \
                    else None
                value += prev['value_usd']
            cell[year] = {'value_usd': value, 'net_wgt_kg': weight}

        result = {'success': True, 'values': values, 'reporters': codes, 'hs_codes': hs_list,
                  'years': year_list, 'flows': flow_list, 'source': 'UN Comtrade',
                  'fetched_at': datetime.now(timezone.utc).isoformat()}
        self._set_cache(key, result, ttl=self.SERIES_TTL_S)
        self.db_cache_put(key, result)
        return dict(result, cached=False)

    PARTNER_MAX_RECORDS = 50000   # au-delà, la réponse serait tronquée sans le dire : l'appel échoue explicitement

    def get_partner_series(self, reporters: List[str], hs_codes: List[str], years: List[int],
                           flow: str = 'M', freq: str = 'A') -> Dict[str, Any]:
        """Comme get_annual_series, mais ventilé par partenaire (tous les partenaires et la ligne « Monde », code 0)
        en UN appel. freq 'A' : `years` sont des années ; freq 'M' : des mois 'AAAAMM' (douze au plus par appel).
        Mise en cache 7 jours (Redis et base).

        Returns:
            {'success': True, 'values': {reporter: {hs: {période: {partenaire: {'value_usd', 'net_wgt_kg',
            'wgt_estimated'}}}}}, ...} ; période = 'AAAA' ou 'AAAAMM'. Un partenaire absent de la ventilation
            d'une période déclarée n'a rien vendu au pays déclarant (zéro mesuré) ; une période sans ligne n'est pas
            déclarée (absente). Échec explicite sinon, y compris une réponse qui atteint le plafond de lignes
            (tronquée).
        """
        codes = []
        for rep in reporters:
            code = self.reporter_code(rep)
            if not code:
                return {'success': False, 'error_type': 'unknown_reporter',
                        'error': f"Pays inconnu de la table officielle COMTRADE : {rep}"}
            codes.append(code)
        hs_list = [str(h) for h in hs_codes]
        year_list = sorted({int(y) for y in years})
        key = (f"partners:{','.join(codes)}:{','.join(hs_list)}:"
               f"{','.join(str(y) for y in year_list)}:{flow}" + ('' if freq == 'A' else f":{freq}"))

        cached = self._get_cached(key)
        if not cached:
            cached = self.db_cache_get(key, self.SERIES_TTL_S)
            if cached:
                self._set_cache(key, cached, ttl=self.SERIES_TTL_S)
        if cached:
            return dict(cached, cached=True)

        params = {
            'period': ','.join(str(y) for y in year_list),
            'reporterCode': ','.join(codes),
            'cmdCode': ','.join(hs_list),
            'flowCode': flow,
            'motCode': '0',
            'customsCode': 'C00',
            'partner2Code': '0',
            'maxRecords': str(self.PARTNER_MAX_RECORDS),
        }
        data, failure = self._request(params, f"partenaires {','.join(codes)} HS {','.join(hs_list)} "
                                              f"{year_list[0]}-{year_list[-1]}", freq)
        if failure:
            return failure
        records = (data or {}).get('data') or []
        if len(records) >= self.PARTNER_MAX_RECORDS:
            return {'success': False, 'error_type': 'truncated',
                    'error': f'Réponse COMTRADE tronquée ({len(records)} lignes) : requête à découper'}

        values: Dict[str, Any] = {}
        for record in records:
            rep = str(record.get('reporterCode'))
            hs = str(record.get('cmdCode'))
            if freq == 'A':
                year = str(record.get('refYear') or record.get('period') or '')[:4]
            else:
                year = str(record.get('period') or '')[:6]
            if rep not in codes or hs not in hs_list or record.get('flowCode') != flow or not year.isdigit():
                continue
            try:
                value = float(record.get('primaryValue'))
            except (TypeError, ValueError):
                continue                                     # valeur absente : non mesurée, pas zéro
            try:
                weight = float(record.get('netWgt'))
                weight = weight if weight > 0 else None      # 0 ou vide : poids non déclaré
            except (TypeError, ValueError):
                weight = None
            partner = str(record.get('partnerCode'))
            cell = values.setdefault(rep, {}).setdefault(hs, {}).setdefault(year, {})
            if partner in cell:                              # lignes multiples : somme ; poids seulement s'il est partout
                prev = cell[partner]
                weight = (prev['net_wgt_kg'] + weight) if prev['net_wgt_kg'] is not None and weight is not None \
                    else None
                value += prev['value_usd']
            cell[partner] = {'value_usd': value, 'net_wgt_kg': weight,
                             'wgt_estimated': bool(record.get('isNetWgtEstimated'))}

        result = {'success': True, 'values': values, 'reporters': codes, 'hs_codes': hs_list,
                  'years': year_list, 'flow': flow, 'freq': freq, 'records': len(records), 'source': 'UN Comtrade',
                  'fetched_at': datetime.now(timezone.utc).isoformat()}
        self._set_cache(key, result, ttl=self.SERIES_TTL_S)
        self.db_cache_put(key, result)
        return dict(result, cached=False)

    def test_connection(self) -> bool:
        """Teste la connexion à l'API Comtrade"""
        try:
            self.logger.info("Test connexion UN Comtrade...")

            # Test simple: récupérer données USA, lithium, 2022
            result = self.get_trade_data('842', '280519', 2022, 'M')

            if result and result.get('success'):
                self.logger.info("[OK] Connexion Comtrade OK")
                return True
            else:
                error_msg = "Connexion Comtrade échouée"
                self.logger.error(f"[ERROR] {error_msg}")
                return False

        except Exception as e:
            return self._handle_error(e, "test_connection")

    def health_check(self) -> Dict[str, Any]:
        """Vérification de santé du connecteur Comtrade"""
        try:
            # Vérifier la connexion
            connection_ok = self.test_connection()

            # Vérifier la configuration
            config_ok = bool(self.api_keys) if self.REQUIRED_CONFIG else True

            # Statistiques de quota
            quota_stats = self.get_quota_stats()

            return {
                'status': 'healthy' if connection_ok and config_ok else 'degraded',
                'service': 'UN Comtrade',
                'connection': 'ok' if connection_ok else 'failed',
                'config': 'ok' if config_ok else 'missing_api_keys',
                'quota_stats': quota_stats,
                'timestamp': datetime.now().isoformat(),
                'details': {
                    'api_keys_available': len(self.api_keys) if self.api_keys else 0,
                    'total_requests': self.total_requests,
                    'current_key_index': self.current_key_index
                }
            }
        except Exception as e:
            return self._handle_error(e, "health_check")
