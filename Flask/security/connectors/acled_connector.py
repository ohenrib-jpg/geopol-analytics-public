"""
ACLED Connector

Connector for ACLED conflict data
"""

from typing import Dict, Any, List
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class ACLEDConnector(CachedSecurityConnector):
    """
    Connector for ACLED conflict data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint', 'api_key']

    def test_connection(self) -> bool:
        """Test connection to ACLED API"""
        try:
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"ACLED connector test failed: {e}")
            return False

    def get_acled_summary(self) -> Dict[str, Any]:
        """
        Get ACLED data summary

        Returns:
            Summary data
        """
        cache_key = "acled_summary"

        def fetch_summary():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/summary",
                    headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                    timeout=10
                )

                if response.status_code == 200:
                    return {
                        'success': True,
                        'data': response.json()
                    }
                else:
                    return {
                        'success': False,
                        'error': f"API error: {response.status_code}",
                        'data': {}
                    }
            except Exception as e:
                logger.error(f"Error fetching ACLED summary: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': {}
                }

        return self.get_cached(cache_key, fetch_summary)

    def get_acled_events(self, days: int = 30, limit: int = 100) -> Dict[str, Any]:
        """
        Get ACLED events

        Args:
            days: Number of days to look back
            limit: Maximum number of results

        Returns:
            ACLED events data
        """
        cache_key = f"acled_events_{days}_{limit}"

        def fetch_events():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/events",
                    headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                    params={'days': days, 'limit': limit},
                    timeout=10
                )

                if response.status_code == 200:
                    return {
                        'success': True,
                        'data': response.json(),
                        'count': len(response.json())
                    }
                else:
                    return {
                        'success': False,
                        'error': f"API error: {response.status_code}",
                        'data': []
                    }
            except Exception as e:
                logger.error(f"Error fetching ACLED events: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_events)