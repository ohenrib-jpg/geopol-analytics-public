"""
Test Security Context

Unit tests for SecurityContext class
"""

import unittest
from unittest.mock import Mock
from ..context import SecurityContext, create_security_context


class TestSecurityContext(unittest.TestCase):
    """Test SecurityContext class"""

    def setUp(self):
        """Set up test fixtures"""
        self.mock_app_context = Mock()
        self.mock_app_context.app = Mock()
        self.mock_app_context.db_manager = Mock()
        self.mock_app_context.get_component = Mock(return_value=None)

    def test_create_security_context(self):
        """Test creating security context"""
        context = create_security_context(self.mock_app_context)
        self.assertIsInstance(context, SecurityContext)
        self.assertEqual(context.app_context, self.mock_app_context)

    def test_get_app(self):
        """Test getting Flask app"""
        context = SecurityContext(self.mock_app_context)
        app = context.get_app()
        self.assertEqual(app, self.mock_app_context.app)

    def test_get_db_manager(self):
        """Test getting database manager"""
        context = SecurityContext(self.mock_app_context)
        db_manager = context.get_db_manager()
        self.assertEqual(db_manager, self.mock_app_context.db_manager)

    def test_get_component(self):
        """Test getting component from app context"""
        context = SecurityContext(self.mock_app_context)
        component = context.get_component('test_component')
        self.assertEqual(component, None)
        self.mock_app_context.get_component.assert_called_once_with('test_component')

    def test_initial_state(self):
        """Test initial state of security context"""
        context = SecurityContext(self.mock_app_context)
        self.assertIsNone(context.sanctions_connector)
        self.assertIsNone(context.corruption_connector)
        self.assertIsNone(context.threats_connector)
        self.assertIsNone(context.conflicts_connector)
        self.assertIsNone(context.acled_connector)
        self.assertIsNone(context.hdx_connector)
        self.assertIsNone(context.config)


if __name__ == '__main__':
    unittest.main()