"""
Corruption Connector

Connector for corruption data (Transparency International, World Bank, etc.)
"""

from typing import Dict, Any, List, Optional
from .base_connector import CachedSecurityConnector
import logging
import requests

logger = logging.getLogger(__name__)


class CorruptionConnector(CachedSecurityConnector):
    """
    Connector for corruption data

    Args:
        context: SecurityContext instance
    """

    def get_required_config(self) -> List[str]:
        return ['api_endpoint']

    def test_connection(self) -> bool:
        """Test connection to corruption API"""
        try:
            response = requests.get(
                f"{self.config.get('api_endpoint')}/health",
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Corruption connector test failed: {e}")
            return False

    def get_corruption_data(self, country: Optional[str] = None, year: Optional[str] = None) -> Dict[str, Any]:
        """
        Get corruption data

        Args:
            country: Optional country filter
            year: Optional year filter

        Returns:
            Corruption data
        """
        cache_key = f"corruption_{country}_{year}"

        def fetch_corruption():
            try:
                params = {}
                if country:
                    params['country'] = country
                if year:
                    params['year'] = year

                response = requests.get(
                    f"{self.config.get('api_endpoint')}/corruption",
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
                logger.error(f"Error fetching corruption data: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': []
                }

        return self.get_cached(cache_key, fetch_corruption)

    def get_corruption_indicators(self, country: Optional[str] = None, source: str = 'all') -> Dict[str, Any]:
        """
        Get corruption indicators

        Args:
            country: Optional country filter
            source: Data source (all, transparency, worldbank, etc.)

        Returns:
            Corruption indicators
        """
        cache_key = f"corruption_indicators_{country}_{source}"

        def fetch_indicators():
            try:
                params = {'source': source}
                if country:
                    params['country'] = country

                response = requests.get(
                    f"{self.config.get('api_endpoint')}/corruption/indicators",
                    params=params,
                    timeout=10
                )

                if response.status_code == 200:
                    return {
                        'success': True,
                        'data': response.json(),
                        'source': source
                    }
                else:
                    return {
                        'success': False,
                        'error': f"API error: {response.status_code}",
                        'data': {}
                    }
            except Exception as e:
                logger.error(f"Error fetching corruption indicators: {e}")
                return {
                    'success': False,
                    'error': str(e),
                    'data': {}
                }

        return self.get_cached(cache_key, fetch_indicators)