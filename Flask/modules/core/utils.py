"""
Module Core - Utilitaires

Fonctions utilitaires pour le module core.
Ces fonctions sont conçues pour être réutilisables et testables en isolation.
"""

import os
import json
from typing import Dict, Any, Optional


def validate_config(config: Dict[str, Any], required_keys: list) -> bool:
    """Valide qu'une configuration contient toutes les clés requises.

    Args:
        config: Dictionnaire de configuration
        required_keys: Liste des clés requises

    Returns:
        bool: True si la configuration est valide

    Raises:
        ValueError: Si des clés requises sont manquantes
    """
    missing_keys = [key for key in required_keys if key not in config]
    if missing_keys:
        raise ValueError(f"Clés de configuration manquantes: {', '.join(missing_keys)}")
    return True


def load_json_config(file_path: str) -> Dict[str, Any]:
    """Charge un fichier de configuration JSON.

    Args:
        file_path: Chemin vers le fichier JSON

    Returns:
        dict: Configuration chargée

    Raises:
        FileNotFoundError: Si le fichier n'existe pas
        json.JSONDecodeError: Si le JSON est invalide
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def ensure_directory_exists(directory: str) -> bool:
    """S'assure qu'un répertoire existe, le crée si nécessaire.

    Args:
        directory: Chemin du répertoire

    Returns:
        bool: True si le répertoire existe (après création si nécessaire)
    """
    if not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)
    return os.path.exists(directory)


def get_file_list(directory: str, extension: Optional[str] = None) -> list:
    """Liste les fichiers dans un répertoire.

    Args:
        directory: Répertoire à scanner
        extension: Extension de fichier optionnelle pour filtrer

    Returns:
        list: Liste des fichiers (noms complets)
    """
    if not os.path.exists(directory):
        return []

    files = []
    for item in os.listdir(directory):
        item_path = os.path.join(directory, item)
        if os.path.isfile(item_path):
            if extension is None or item.endswith(extension):
                files.append(item)

    return files


def format_bytes(size_bytes: int) -> str:
    """Formate une taille en octets dans un format lisible.

    Args:
        size_bytes: Taille en octets

    Returns:
        str: Taille formatée (ex: "1.2 MB")
    """
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"