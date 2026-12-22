"""
Conflicts Connector

Connector for conflict data
"""

from typing import Dict, Any, List
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class ConflictsConnector(CachedSecurityConnector):
    """
    Connector for conflict data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint']

    def test_connection(self) -> bool:
        """Test connection to conflicts API"""
        try:
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Conflicts connector test failed: {e}")
            return False

    def get_conflicts(self, region: str = 'global', limit: int = 100) -> Dict[str, Any]:
        """
        Get conflict data

        Args:
            region: Geographic region filter
            limit: Maximum number of results

        Returns:
            Conflicts data
        """
        cache_key = f"conflicts_{region}_{limit}"

        def fetch_conflicts():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/conflicts",
                    params={'region': region, 'limit': limit},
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
                logger.error(f"Error fetching conflicts: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_conflicts)

    def get_conflict_regions(self) -> Dict[str, Any]:
        """
        Get regions with active conflicts

        Returns:
            Conflict regions data
        """
        cache_key = "conflict_regions"

        def fetch_regions():
            try:
                response = requests.get(
                    f"{self.config.get('api_endpoint')}/conflicts/regions",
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
                logger.error(f"Error fetching conflict regions: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_regions)