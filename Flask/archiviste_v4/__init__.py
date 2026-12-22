"""
Archiviste v5.0 - Moteur d'analyse temporelle cross-module

Architecture:
- MultiSourceResilientArchivist: Orchestrateur multi-sources
- ResilientResearchEngine: Mémoire intelligente progressive
- TemporalQueryEngine: Bridge cross-module (RSS + RAG + archives)
- Sources: Archive.org, Chronicling America, Europeana, Wikidata, DBpedia, GDELT
- Analyse: XLM-RoBERTa sentiment (réutilise le pipeline existant)
"""

__version__ = '5.0.0'
__author__ = 'GEOPOL Analytics'

# Exports principaux - UNIQUEMENT ce qui est nécessaire et existe
from .app_integration import create_archiviste_v4_blueprint, ArchivisteV4Service

__all__ = [
    'create_archiviste_v4_blueprint',
    'ArchivisteV4Service'
]


