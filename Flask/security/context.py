"""
Security Module Context

Centralized context for security module dependencies and configuration
"""

from dataclasses import dataclass
from typing import Optional, Any, Dict


@dataclass
class SecurityContext:
    """
    Security module context containing all dependencies

    Args:
        app_context: Main AppContext instance
    """

    app_context: Any
    """Main application context"""

    # Security connectors
    sanctions_connector: Optional[Any] = None
    """Sanctions data connector"""

    corruption_connector: Optional[Any] = None
    """Corruption data connector"""

    threats_connector: Optional[Any] = None
    """Threat intelligence connector"""

    conflicts_connector: Optional[Any] = None
    """Conflict data connector"""

    acled_connector: Optional[Any] = None
    """ACLED conflict data connector"""

    hdx_connector: Optional[Any] = None
    """HDX humanitarian data connector"""

    # Configuration
    config: Optional[Dict] = None
    """Security module specific configuration"""

    def get_app(self) -> Any:
        """Get Flask app instance"""
        return self.app_context.app

    def get_db_manager(self) -> Any:
        """Get database manager"""
        return self.app_context.db_manager

    def get_component(self, component_name: str) -> Optional[Any]:
        """Get component from app context"""
        return self.app_context.get_component(component_name)


def create_security_context(app_context: Any) -> SecurityContext:
    """
    Create security context from app context

    Args:
        app_context: Main AppContext instance

    Returns:
        Initialized SecurityContext
    """
    return SecurityContext(app_context=app_context)