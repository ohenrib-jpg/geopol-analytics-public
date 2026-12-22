"""
Test Sanctions Connector

Unit tests for SanctionsConnector class
"""

import unittest
from unittest.mock import Mock, patch
from ..connectors.sanctions_connector import SanctionsConnector


class TestSanctionsConnector(unittest.TestCase):
    """Test SanctionsConnector class"""

    def setUp(self):
        """Set up test fixtures"""
        self.mock_context = Mock()
        self.mock_context.config = {
            'api_endpoint': 'https://api.example.com',
            'api_key': 'test_key'
        }
        self.connector = SanctionsConnector(self.mock_context)

    def test_initialization(self):
        """Test connector initialization"""
        self.assertEqual(self.connector.context, self.mock_context)
        self.assertEqual(self.connector.config, self.mock_context.config)

    def test_required_config(self):
        """Test required configuration"""
        required = self.connector.get_required_config()
        self.assertIn('api_endpoint', required)
        self.assertIn('api_key', required)

    @patch('requests.get')
    def test_test_connection_success(self, mock_get):
        """Test successful connection test"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        result = self.connector.test_connection()
        self.assertTrue(result)

    @patch('requests.get')
    def test_test_connection_failure(self, mock_get):
        """Test failed connection test"""
        mock_get.side_effect = Exception('Connection error')

        result = self.connector.test_connection()
        self.assertFalse(result)

    @patch('requests.get')
    def test_get_sanctions_list_success(self, mock_get):
        """Test successful sanctions list retrieval"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = [{'id': 1, 'name': 'Test Sanction'}]
        mock_get.return_value = mock_response

        result = self.connector.get_sanctions_list()
        self.assertTrue(result['success'])
        self.assertEqual(len(result['data']), 1)
        self.assertEqual(result['count'], 1)

    @patch('requests.get')
    def test_get_sanctions_list_failure(self, mock_get):
        """Test failed sanctions list retrieval"""
        mock_get.side_effect = Exception('API error')

        result = self.connector.get_sanctions_list()
        self.assertFalse(result['success'])
        self.assertIn('API error', result['error'])

    @patch('requests.get')
    def test_search_sanctions_success(self, mock_get):
        """Test successful sanctions search"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = [{'id': 1, 'name': 'Search Result'}]
        mock_get.return_value = mock_response

        result = self.connector.search_sanctions('test')
        self.assertTrue(result['success'])
        self.assertEqual(len(result['data']), 1)

    @patch('requests.get')
    def test_get_sanction_details_success(self, mock_get):
        """Test successful sanction details retrieval"""
        mock_response = Mock()
        mock_response.status_code = 200
        mock_response.json.return_value = {'id': 1, 'details': 'Test Details'}
        mock_get.return_value = mock_response

        result = self.connector.get_sanction_details('1')
        self.assertTrue(result['success'])
        self.assertEqual(result['data']['id'], 1)


if __name__ == '__main__':
    unittest.main()