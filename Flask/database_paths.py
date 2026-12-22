"""
Flask/database_paths.py
Centralisation des chemins de bases de données

Ce module fournit des fonctions pour obtenir des chemins absolus portables
vers toutes les bases de données du projet.
"""

from pathlib import Path
from typing import Dict, Optional

def get_project_root() -> Path:
    """
    Retourne le répertoire racine du projet (GEO/)

    Returns:
        Path: Chemin absolu vers GEO/
    """
    # Ce fichier est dans Flask/, donc parent = GEO/
    return Path(__file__).parent.parent


def get_instance_dir() -> Path:
    """
    Retourne le répertoire instance

    Returns:
        Path: Chemin absolu vers instance/
    """
    instance_dir = get_project_root() / 'instance'
    instance_dir.mkdir(exist_ok=True)
    return instance_dir


def get_database_path(db_name: str) -> str:
    """
    Retourne le chemin absolu vers une base de données

    Args:
        db_name: Nom de la base (ex: 'rss_analyzer.db', 'geopol.db')

    Returns:
        str: Chemin absolu vers la base
    """
    return str(get_instance_dir() / db_name)


def get_all_database_paths() -> Dict[str, str]:
    """
    Retourne tous les chemins de bases de données canoniques

    Returns:
        Dict mapping nom logique -> chemin absolu
    """
    return {
        'rss_analyzer': get_database_path('rss_analyzer.db'),
        'geopol': get_database_path('geopol.db'),
        'archiviste_v4': get_database_path('archiviste_v4.db'),
        'archiviste': get_database_path('archiviste.db'),
        'economic_indicators': get_database_path('economic_indicators.db'),
        'eurostat_cache': str(get_instance_dir() / 'cache' / 'eurostat' / 'eurostat_cache.db'),
    }


def get_rag_doc_count() -> Optional[int]:
    """
    Total des vecteurs RAG depuis les fichiers compteur par domaine
    (instance/rag_indexes/idx_*.count), écrits par FaissIndex.save().

    Fiable : indépendant de l'état mémoire du worker (contrairement à
    `sum(idx.size)` qui ne reflète que les index chargés). Retourne None
    si aucun fichier .count n'existe (fallback sur la clé Redis).

    Returns:
        Optional[int]: total des vecteurs, ou None si aucun .count
    """
    idx_dir = get_instance_dir() / 'rag_indexes'
    try:
        files = sorted(idx_dir.glob('idx_*.count'))
    except OSError:
        return None
    if not files:
        return None
    total = 0
    for f in files:
        try:
            total += int(f.read_text().strip() or 0)
        except (OSError, ValueError):
            pass
    return total


# Constantes pour usage direct
RSS_ANALYZER_DB = get_database_path('rss_analyzer.db')
GEOPOL_DB = get_database_path('geopol.db')
ARCHIVISTE_V4_DB = get_database_path('archiviste_v4.db')
