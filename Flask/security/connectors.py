"""
Security Connectors

Data connectors for various security and governance data sources
"""

import logging
from typing import Optional, Any
from .context import SecurityContext

logger = logging.getLogger(__name__)


def init_security_connectors(context: SecurityContext):
    """
    Initialize all security connectors

    Args:
        context: SecurityContext instance
    """
    try:
        # Initialize sanctions connector
        from .connectors.sanctions_connector import SanctionsConnector
        context.sanctions_connector = SanctionsConnector(context)
        logger.info("[SECURITY] Sanctions connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing sanctions connector: {e}")
        context.sanctions_connector = None

    try:
        # Initialize corruption connector
        from .connectors.corruption_connector import CorruptionConnector
        context.corruption_connector = CorruptionConnector(context)
        logger.info("[SECURITY] Corruption connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing corruption connector: {e}")
        context.corruption_connector = None

    try:
        # Initialize threats connector
        from .connectors.threats_connector import ThreatsConnector
        context.threats_connector = ThreatsConnector(context)
        logger.info("[SECURITY] Threats connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing threats connector: {e}")
        context.threats_connector = None

    try:
        # Initialize conflicts connector
        from .connectors.conflicts_connector import ConflictsConnector
        context.conflicts_connector = ConflictsConnector(context)
        logger.info("[SECURITY] Conflicts connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing conflicts connector: {e}")
        context.conflicts_connector = None

    try:
        # Initialize ACLED connector
        from .connectors.acled_connector import ACLEDConnector
        context.acled_connector = ACLEDConnector(context)
        logger.info("[SECURITY] ACLED connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing ACLED connector: {e}")
        context.acled_connector = None

    try:
        # Initialize HDX connector
        from .connectors.hdx_connector import HDXConnector
        context.hdx_connector = HDXConnector(context)
        logger.info("[SECURITY] HDX connector initialized")

    except Exception as e:
        logger.error(f"[SECURITY] Error initializing HDX connector: {e}")
        context.hdx_connector = None


def get_sanctions_connector(context: SecurityContext) -> Optional[Any]:
    """Get sanctions connector"""
    return context.sanctions_connector


def get_corruption_connector(context: SecurityContext) -> Optional[Any]:
    """Get corruption connector"""
    return context.corruption_connector


def get_threats_connector(context: SecurityContext) -> Optional[Any]:
    """Get threats connector"""
    return context.threats_connector


def get_conflicts_connector(context: SecurityContext) -> Optional[Any]:
    """Get conflicts connector"""
    return context.conflicts_connector


def get_acled_connector(context: SecurityContext) -> Optional[Any]:
    """Get ACLED connector"""
    return context.acled_connector


def get_hdx_connector(context: SecurityContext) -> Optional[Any]:
    """Get HDX connector"""
    return context.hdx_connector