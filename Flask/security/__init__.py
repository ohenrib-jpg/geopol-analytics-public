"""
Security Module - Modular Structure

This module provides security and governance functionality including:
- Sanctions monitoring
- Corruption tracking
- Threat intelligence
- Conflict data analysis
- Security headers and middleware
"""

from flask import Blueprint
from typing import Optional, Any
from .context import SecurityContext, create_security_context

# Main security blueprint
security_bp = Blueprint('security', __name__, url_prefix='/security')

# Security context instance
security_context: Optional[SecurityContext] = None


def init_security_module(app_context: Any) -> Blueprint:
    """
    Initialize the security module with AppContext

    Args:
        app_context: AppContext instance containing all dependencies

    Returns:
        Configured security blueprint
    """
    global security_context

    # Create security context
    security_context = create_security_context(app_context)

    # Import and register route modules
    from .routes_sanctions import register_sanctions_routes
    from .routes_corruption import register_corruption_routes
    from .routes_threats import register_threats_routes
    from .routes_conflicts import register_conflicts_routes
    from .routes_api import register_api_routes

    # Register all route modules
    register_sanctions_routes(security_bp, security_context)
    register_corruption_routes(security_bp, security_context)
    register_threats_routes(security_bp, security_context)
    register_conflicts_routes(security_bp, security_context)
    register_api_routes(security_bp, security_context)

    # Initialize connectors
    from .connectors import init_security_connectors
    init_security_connectors(security_context)

    return security_bp


def get_security_context() -> Optional[SecurityContext]:
    """Get the initialized security context"""
    return security_context


__all__ = ['security_bp', 'init_security_module', 'get_security_context']