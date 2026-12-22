import pytest
import asyncio
from unittest.mock import patch, MagicMock, AsyncMock
from Flask.archiviste_v4.app_integration import ArchivisteV4Service


def test_coroutine_resolution_no_residual():
    """Teste que la méthode sync ne retourne pas de coroutine résiduelle"""
    # Créer un mock pour l'archiviste
    mock_archivist = MagicMock()
    
    # Simuler une réponse valide
    mock_result = {
        'success': True,
        'period': {'key': '1970-1980'},
        'theme': 1,
        'articles_analyzed': 10
    }
    
    # Mock la méthode async pour retourner directement le résultat
    mock_archivist.resilient_period_analysis = AsyncMock(return_value=mock_result)
    
    # Créer le service avec le mock
    service = ArchivisteV4Service.__new__(ArchivisteV4Service)
    service.db_manager = None
    service.sentiment_analyzer = None
    service.resilient_db = MagicMock()
    service.research_engine = MagicMock()
    service.archivist = mock_archivist
    
    # Mock le cache pour ne pas interférer
    mock_cache = MagicMock()
    mock_cache.get.return_value = None  # Pas de cache hit
    mock_cache.set = MagicMock()  # Mock la méthode set
    service.cache = mock_cache
    service.archive_clients = []
    service.rag_indexer = None
    
    # Tester la méthode sync
    result = service.analyze_period_resilient(
        period_key='1970-1980',
        theme_id=1,
        theme_name='Test',
        keywords=['test']
    )
    
    # Vérifier que le résultat est bien un dictionnaire et pas une coroutine
    assert isinstance(result, dict)
    assert not asyncio.iscoroutine(result)
    assert result['success'] is True


def test_coroutine_resolution_with_valid_period():
    """Teste la résolution avec une période valide"""
    service = ArchivisteV4Service.__new__(ArchivisteV4Service)
    service.db_manager = None
    service.sentiment_analyzer = None
    service.resilient_db = MagicMock()
    service.research_engine = MagicMock()
    service.archivist = MagicMock()
    
    # Mock le cache pour ne pas interférer
    mock_cache = MagicMock()
    mock_cache.get.return_value = None  # Pas de cache hit
    mock_cache.set = MagicMock()  # Mock la méthode set
    service.cache = mock_cache
    service.archive_clients = []
    service.rag_indexer = None
    
    # Mock la méthode async
    mock_result = {
        'success': True,
        'period': {'key': '1970-1980'},
        'theme': 1,
        'articles_analyzed': 5
    }
    service.archivist.resilient_period_analysis = AsyncMock(return_value=mock_result)
    
    # Tester avec une période valide
    result = service.analyze_period_resilient(
        period_key='1970-1980',
        theme_id=1,
        theme_name='Test',
        keywords=['test']
    )
    
    assert isinstance(result, dict)
    assert not asyncio.iscoroutine(result)
    assert result['success'] is True


def test_coroutine_resolution_invalid_period():
    """Teste la gestion d'une période invalide"""
    service = ArchivisteV4Service.__new__(ArchivisteV4Service)
    service.db_manager = None
    service.sentiment_analyzer = None
    service.resilient_db = MagicMock()
    service.research_engine = MagicMock()
    service.archivist = MagicMock()
    
    # Mock le cache pour ne pas interférer
    mock_cache = MagicMock()
    mock_cache.get.return_value = None  # Pas de cache hit
    mock_cache.set = MagicMock()  # Mock la méthode set
    service.cache = mock_cache
    service.archive_clients = []
    service.rag_indexer = None
    
    # Tester avec une période invalide
    result = service.analyze_period_resilient(
        period_key='invalid_period',
        theme_id=1,
        theme_name='Test',
        keywords=['test']
    )
    
    assert isinstance(result, dict)
    assert not asyncio.iscoroutine(result)
    assert result['success'] is False
    assert 'Période inconnue' in result['error']


def test_async_method_direct_call():
    """Teste l'appel direct de la méthode async"""
    service = ArchivisteV4Service.__new__(ArchivisteV4Service)
    service.db_manager = None
    service.sentiment_analyzer = None
    service.resilient_db = MagicMock()
    service.research_engine = MagicMock()
    service.archivist = MagicMock()
    
    # Mock le cache pour ne pas interférer
    mock_cache = MagicMock()
    mock_cache.get.return_value = None  # Pas de cache hit
    mock_cache.set = MagicMock()  # Mock la méthode set
    service.cache = mock_cache
    service.archive_clients = []
    service.rag_indexer = None
    
    # Mock la méthode async
    mock_result = {
        'success': True,
        'period': {'key': '1970-1980'},
        'theme': 1
    }
    service.archivist.resilient_period_analysis = AsyncMock(return_value=mock_result)
    
    # Tester la méthode async directement
    async def run_test():
        result = await service.analyze_period_resilient_async(
            period_key='1970-1980',
            theme_id=1,
            theme_name='Test',
            keywords=['test']
        )
        return result
    
    result = asyncio.run(run_test())
    
    assert isinstance(result, dict)
    assert result['success'] is True
