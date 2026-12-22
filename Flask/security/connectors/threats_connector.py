"""
Threats Connector

Connector for threat intelligence data
"""

from typing import Dict, Any, List, Optional
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class ThreatsConnector(CachedSecurityConnector):
    """
    Connector for threat intelligence data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint', 'api_key']

    def test_connection(self) -> bool:
        """Test connection to threats API"""
        try:
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Threats connector test failed: {e}")
            return False

    def get_threats(self, category: Optional[str] = None, limit: int = 50) -> Dict[str, Any]:
        """
        Get threat intelligence data

        Args:
            category: Optional threat category filter
            limit: Maximum number of results

        Returns:
            Threats data
        """
        cache_key = f"threats_{category}_{limit}"

        def fetch_threats():
            try:
                params = {'limit': limit}
                if category:
                    params['category'] = category

                response = requests.get(
                    f"{self.config.get('api_endpoint')}/threats",
                    headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                    params=params,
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
                logger.error(f"Error fetching threats: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_threats)

    def get_threat_categories(self) -> Dict[str, Any]:
        """
        Get available threat categories

        Returns:
            Threat categories
        """
        cache_key = "threat_categories"

        def fetch_categories():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/threats/categories",
                    headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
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
                logger.error(f"Error fetching threat categories: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_categories)