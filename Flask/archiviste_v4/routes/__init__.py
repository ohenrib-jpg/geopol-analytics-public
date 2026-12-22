"""
Flask routes for Archiviste v4 API

- api_routes.py: Routes principales (analyse résiliente, enrichissement, stats)
"""

from .api_routes import create_archiviste_routes

__all__ = ['create_archiviste_routes']
