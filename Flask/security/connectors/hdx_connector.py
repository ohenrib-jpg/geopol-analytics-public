"""
HDX Connector

Connector for UN OCHA HDX humanitarian data
"""

from typing import Dict, Any, List
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class HDXConnector(CachedSecurityConnector):
    """
    Connector for HDX humanitarian data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint']

    def test_connection(self) -> bool:
        """Test connection to HDX API"""
        try:
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"HDX connector test failed: {e}")
            return False

    def get_summary(self) -> Dict[str, Any]:
        """
        Get HDX data summary

        Returns:
            Summary data
        """
        cache_key = "hdx_summary"

        def fetch_summary():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/summary",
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
                logger.error(f"Error fetching HDX summary: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': {}
                }

        return self.get_cached(cache_key, fetch_summary)

    def get_conflict_events(self, days: int = 30, limit: int = 100) -> Dict[str, Any]:
        """
        Get conflict events

        Args:
            days: Number of days to look back
            limit: Maximum number of results

        Returns:
            Conflict events data
        """
        cache_key = f"hdx_conflict_events_{days}_{limit}"

        def fetch_events():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/conflict-events",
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
                logger.error(f"Error fetching HDX conflict events: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_events)