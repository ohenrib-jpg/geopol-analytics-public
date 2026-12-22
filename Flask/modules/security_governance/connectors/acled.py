"""
ACLED Connector

Connector for ACLED conflict data
"""

from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase
import logging
import requests

logger = logging.getLogger(__name__)


class ACLEDConnector(ConnectorBase):
    """
    Connector for ACLED conflict data

    Configuration requise (dans .env) :
    - ACLED_EMAIL : Email d'inscription ACLED
    - ACLED_PASSWORD : Mot de passe ACLED
    Ou :
    - ACLED_API_KEY : Clé API ACLED (si disponible)
    """

    CONNECTOR_NAME = 'acled'
    # Note: api.acleddata.com a été supprimé. URL actuel confirmé :
    BASE_URL = 'https://acleddata.com'
    REQUIRED_CONFIG = []  # Lecture automatique depuis .env
    TIMEOUT_DEFAULT = 15

    OAUTH_URL = 'https://acleddata.com/oauth/token'
    READ_URL  = 'https://acleddata.com/api/acled/read'

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Initialise le connecteur ACLED (OAuth2 — email + password → Bearer token).
        Authentification : POST /oauth/token avec username/password/grant_type/client_id.
        """
        import os

        config = config or {}
        self.email = config.get('email') or os.getenv('ACLED_EMAIL')
        self.password = config.get('password') or os.getenv('ACLED_PASSWORD')
        self.api_endpoint = self.READ_URL

        config['api_endpoint'] = self.api_endpoint
        super().__init__(config, **kwargs)

        self.session = requests.Session()
        self.session.headers.update({'User-Agent': 'GEOPOL-Analytics/1.0', 'Accept': 'application/json'})

        # Cache token OAuth
        self._oauth_token: Optional[str] = None
        self._token_expiry: Optional[float] = None

        if self.email and self.password:
            self.logger.info(f"[ACLED] OAuth configuré — email: {self.email[:15]}...")
        else:
            self.logger.warning("[ACLED] Credentials ACLED_EMAIL / ACLED_PASSWORD manquants")

    def _get_bearer_token(self) -> Optional[str]:
        """Obtient ou renouvelle le token OAuth ACLED (valable 24h)."""
        import time as _time
        if self._oauth_token and self._token_expiry and _time.time() < self._token_expiry:
            return self._oauth_token
        if not self.email or not self.password:
            return None
        try:
            resp = requests.post(
                self.OAUTH_URL,
                data={'username': self.email, 'password': self.password,
                      'grant_type': 'password', 'client_id': 'acled'},
                headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
                timeout=20
            )
            resp.raise_for_status()
            data = resp.json()
            self._oauth_token = data['access_token']
            self._token_expiry = _time.time() + data.get('expires_in', 86400) - 300
            self.logger.info("[ACLED] Token OAuth obtenu")
            return self._oauth_token
        except Exception as e:
            self.logger.error(f"[ACLED] Erreur token OAuth: {e}")
            return None

    def _get_auth_params(self) -> Dict[str, str]:
        """Rétro-compatibilité — non utilisé dans la nouvelle implémentation OAuth."""
        return {}

    def test_connection(self) -> bool:
        """Test connection to ACLED API"""
        try:
            # ACLED utilise une authentification par paramètres GET, pas headers
            token = self._get_bearer_token()
            if not token:
                self.logger.error("[ACLED] Impossible d'obtenir le token OAuth")
                return False

            self._apply_rate_limit()
            response = self.session.get(
                self.READ_URL,
                params={'limit': 1},
                headers={'Authorization': f'Bearer {token}'},
                timeout=self.TIMEOUT_DEFAULT
            )

            if response.status_code == 200:
                self.logger.info("[ACLED] Connexion OK")
                return True
            else:
                self.logger.error(f"[ACLED] Erreur {response.status_code}: {response.text[:200]}")
                return False

        except Exception as e:
            self.logger.error(f"[ACLED] Test connexion échoué: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Return health status of ACLED connector"""
        return {
            'status': 'healthy' if self.test_connection() else 'unhealthy',
            'service': 'ACLED',
            'endpoint': self.config.get('api_endpoint')
        }

    def get_acled_summary(self, country: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """
        Get ACLED data summary

        Args:
            country: Code pays ISO (ex: 'FR', 'US') ou None pour tous
            limit: Nombre max d'événements

        Returns:
            Summary data
        """
        cache_key = f"acled_summary_{country}_{limit}"

        # Check cache first
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[ACLED] Cache hit: {cache_key}")
            return cached

        try:
            token = self._get_bearer_token()
            if not token:
                return {'success': False, 'error': 'OAuth token unavailable', 'error_type': 'auth', 'data': {}}

            self._apply_rate_limit()
            self._log_request('GET', '/acled/read', {'country': country, 'limit': limit})

            params = {'limit': limit}
            if country:
                params['country'] = country

            response = self.session.get(
                self.READ_URL, params=params,
                headers={'Authorization': f'Bearer {token}'},
                timeout=self.TIMEOUT_DEFAULT
            )

            if response.status_code == 200:
                data = response.json()
                result = {'success': True, 'data': data.get('data', []), 'count': data.get('count', 0)}
                self._set_cache(cache_key, result, ttl=3600)
                return result
            else:
                error_msg = f"API error: {response.status_code} — {response.text[:100]}"
                self.logger.error(f"[ACLED] {error_msg}")
                return {'success': False, 'error': error_msg, 'error_type': 'api', 'data': {}}
        except Exception as e:
            return self._handle_error(e, "get_acled_summary")

    def get_acled_events(self, days: int = 30, limit: int = 100, country: Optional[str] = None) -> Dict[str, Any]:
        """
        Get ACLED events

        Args:
            days: Number of days to look back
            limit: Maximum number of results
            country: Code pays ISO (optionnel)

        Returns:
            ACLED events data
        """
        from datetime import datetime, timedelta

        cache_key = f"acled_events_{days}_{limit}_{country}"

        # Check cache first
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[ACLED] Cache hit: {cache_key}")
            return cached

        try:
            auth_params = self._get_auth_params()
            token = self._get_bearer_token()
            if not token:
                return {'success': False, 'error': 'OAuth token unavailable', 'error_type': 'auth', 'data': []}

            self._apply_rate_limit()
            self._log_request('GET', '/acled/read', {'days': days, 'limit': limit, 'country': country})

            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)
            params = {
                'limit': limit,
                'event_date': f"{start_date.strftime('%Y-%m-%d')}|{end_date.strftime('%Y-%m-%d')}",
                'event_date_where': 'BETWEEN'
            }
            if country:
                params['country'] = country

            response = self.session.get(
                self.READ_URL, params=params,
                headers={'Authorization': f'Bearer {token}'},
                timeout=self.TIMEOUT_DEFAULT
            )

            if response.status_code == 200:
                data = response.json()
                events = data.get('data', [])
                result = {'success': True, 'data': events, 'count': len(events)}
                self._set_cache(cache_key, result, ttl=1800)
                return result
            else:
                error_msg = f"API error: {response.status_code} — {response.text[:100]}"
                self.logger.error(f"[ACLED] {error_msg}")
                return {'success': False, 'error': error_msg, 'error_type': 'api', 'data': []}
        except Exception as e:
            return self._handle_error(e, f"get_acled_events(days={days}, limit={limit})")