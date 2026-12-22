"""
FluxStrategiques - Module d'analyse de risque d'approvisionnement en matières stratégiques
Version: 1.0.0
Architecture: GEOPOL Analytics - Indépendant

Module standalone pour l'évaluation du risque géopolitique d'approvisionnement
en matières premières critiques (terres rares, semi-conducteurs, etc.)
"""

__version__ = "1.0.0"
__author__ = "GEOPOL Analytics"
__module_name__ = "fluxStrategiques"

from .materials.rare_earths import RARE_EARTHS_CATALOG
from .materials.semiconductors import SEMICONDUCTORS_CATALOG

__all__ = [
    "RARE_EARTHS_CATALOG",
    "SEMICONDUCTORS_CATALOG",
]
