"""
Sanctions Connector

Connector for sanctions data (OFAC, EU, etc.)
"""

from typing import Dict, Any, List, Optional
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class SanctionsConnector(CachedSecurityConnector):
    """
    Connector for sanctions data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint', 'api_key']

    def test_connection(self) -> bool:
        """Test connection to sanctions API"""
        try:
            # Test basic connectivity
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Sanctions connector test failed: {e}")
            return False

    def get_sanctions_list(self, country: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """
        Get sanctions list

        Args:
            country: Optional country filter
            limit: Maximum number of results

        Returns:
            Sanctions data
        """
        cache_key = f"sanctions_{country}_{limit}"

        def fetch_sanctions():
            try:
                params = {'limit': limit}
                if country:
                    params['country'] = country

                response = requests.get(
                    f"{self.config.get('api_endpoint')}/sanctions",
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
                logger.error(f"Error fetching sanctions: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_sanctions)

    def search_sanctions(self, query: str, limit: int = 50) -> Dict[str, Any]:
        """
        Search sanctions by query

        Args:
            query: Search query
            limit: Maximum number of results

        Returns:
            Search results
        """
        cache_key = f"sanctions_search_{query}_{limit}"

        def fetch_search():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/sanctions/search",
                    headers={'Authorization': f"Bearer {self.config.get('api_key')}"},
                    params={'q': query, 'limit': limit},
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
                logger.error(f"Error searching sanctions: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_search)

    def get_sanction_details(self, sanction_id: str) -> Dict[str, Any]:
        """
        Get details for a specific sanction

        Args:
            sanction_id: Sanction identifier

        Returns:
            Sanction details
        """
        cache_key = f"sanction_details_{sanction_id}"

        def fetch_details():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/sanctions/{sanction_id}",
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
                        'data': None
                    }
            except Exception as e:
                logger.error(f"Error fetching sanction details: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': None
                }

        return self.get_cached(cache_key, fetch_details)