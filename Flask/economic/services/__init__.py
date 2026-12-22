"""Services du module economique"""

# Services principaux
from .international_service import InternationalService
from .international_service_enhanced import InternationalServiceEnhanced
from .market_service import MarketService
from .commodity_service import CommodityService
from .crypto_service import CryptoService
from .alert_service import AlertService

# Export des services pour compatibilité arrière
__all__ = [
    'InternationalService',
    'InternationalServiceEnhanced',  # Nouveau service amélioré
    'MarketService',
    'CommodityService',
    'CryptoService',
    'AlertService'
]
