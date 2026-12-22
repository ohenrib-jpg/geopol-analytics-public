"""
Flask/init/__init__.py
Package d'initialisation pour la nouvelle architecture AppContext
"""

from .database_migrations import MigrationManager, create_migration_manager
from .migrations_catalog import register_all_migrations
from .core import init_core
from .database import init_database
from .analyzers import init_analyzers
from .services import init_services

__all__ = [
    'MigrationManager',
    'create_migration_manager',
    'register_all_migrations',
    'init_core',
    'init_database',
    'init_analyzers',
    'init_services',
]
