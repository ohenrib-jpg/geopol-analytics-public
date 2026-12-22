import os
from unittest.mock import patch
import pytest
from Flask.archiviste_v4.core.resilient_archivist import MultiSourceResilientArchivist
from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
from Flask.archiviste_v4.core.research_engine import ResilientResearchEngine


def test_api_key_validation(monkeypatch):
    """Vérifie que les sources sont désactivées avec clés manquantes"""
    # Désactiver les clés API
    monkeypatch.setenv("GOOGLE_CUSTOM_SEARCH_API_KEY", "")
    monkeypatch.setenv("GOOGLE_CUSTOM_SEARCH_CX", "")

    # Initialiser Archivist
    db = ArchivisteDatabaseV4()
    engine = ResilientResearchEngine(db)
    archivist = MultiSourceResilientArchivist(db, engine)

    # Vérifier que Google Custom Search n'est pas activé
    assert 'google_custom_search' not in archivist.sources


def test_valid_api_keys(monkeypatch):
    """Vérifie que les sources sont activées avec clés valides"""
    # Simuler des clés valides
    # Clé d'API Google (préfixe AIza ; un secret OAuth GOCSPX- est refusé)
    monkeypatch.setenv("GOOGLE_CUSTOM_SEARCH_API_KEY", "AIzaValidKey")
    monkeypatch.setenv("GOOGLE_CUSTOM_SEARCH_CX", "valid_cx")

    db = ArchivisteDatabaseV4()
    engine = ResilientResearchEngine(db)
    archivist = MultiSourceResilientArchivist(db, engine)

    assert 'google_custom_search' in archivist.sources