"""
Security Module Integration

Integration with AppContext and main application
"""

from typing import Any
from . import init_security_module, get_security_context


def init_security(app_context: Any):
    """
    Initialize security module with AppContext

    Args:
        app_context: AppContext instance

    Returns:
        Security blueprint ready to be registered
    """
    # Initialize security module
    security_bp = init_security_module(app_context)

    # Store security context in app context
    security_context = get_security_context()
    if security_context:
        app_context.security_governance_module = security_context

    return security_bp


def register_security_routes(app: Any, app_context: Any):
    """
    Register security routes on Flask app

    Args:
        app: Flask application instance
        app_context: AppContext instance
    """
    # Initialize and register security module
    security_bp = init_security(app_context)
    app.register_blueprint(security_bp)

    # Register HDX routes (legacy compatibility)
    try:
        from .hdx_routes import init_hdx_routes
        init_hdx_routes(app)
    except ImportError:
        # HDX routes not available, continue without them
        pass


def get_security_module_info() -> dict:
    """
    Get security module information

    Returns:
        Dictionary with module information
    """
    return {
        'name': 'security',
        'version': '1.0.0',
        'description': 'Security and Governance Module',
        'features': [
            'Sanctions monitoring',
            'Corruption tracking',
            'Threat intelligence',
            'Conflict data analysis',
            'ACLED integration',
            'HDX humanitarian data'
        ]
    }