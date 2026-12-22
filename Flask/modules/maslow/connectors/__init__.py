# Maslow Souverain — Connecteurs Phase 2B
from .dares_connector import DARESConnector
from .insee_melodi import INSEEMelodiConnector
from .dvf_cerema import DVFCeremaConnector

MASLOW_CONNECTORS = {
    'dares': DARESConnector,
    'insee_melodi': INSEEMelodiConnector,
    'dvf_cerema': DVFCeremaConnector,
}
