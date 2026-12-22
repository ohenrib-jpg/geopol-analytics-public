"""
Analytics Module - Agrégation et analyse de risque composite

Architecture GEOPOL Analytics:
- Agrégateur de scores multi-dimensionnels
- Prêt pour intégration RAG orchestrateur (Phase future)
"""

from .risk_aggregator import SupplyRiskAggregator, AcademicFormulaEngine

__all__ = [
    "SupplyRiskAggregator",
    "AcademicFormulaEngine"
]
