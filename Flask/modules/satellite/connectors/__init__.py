# Flask/modules/satellite/connectors/__init__.py
from .open_meteo import OpenMeteoConnector

__all__ = [
    'OpenMeteoConnector'
]