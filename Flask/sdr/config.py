"""
Flask/sdr/config.py
Configuration du module SDR (Software Defined Radio)
"""

import os
from pathlib import Path


def get_sdr_db_path() -> str:
    """
    Retourne le chemin vers la base de données SDR dédiée

    Returns:
        Chemin absolu vers sdr.db
    """
    # Déterminer le chemin du projet
    current_file = Path(__file__)
    project_root = current_file.parent.parent.parent  # Remonter à partir de Flask/sdr/config.py
    instance_dir = project_root / 'instance'
    instance_dir.mkdir(exist_ok=True)

    return str(instance_dir / 'sdr.db')


def get_sdr_config() -> dict:
    """
    Retourne la configuration SDR complète

    Returns:
        Dictionnaire de configuration
    """
    return {
        'database_path': get_sdr_db_path(),
        'module_enabled': True,
        'auto_refresh': True,  # Rafraîchissement automatique des données SDR
        'monitoring_enabled': True,  # Monitoring actif
        'rtlsdr_enabled': True,  # RTL-SDR support
        'kiwisdr_enabled': True,  # KiwiSDR support
        'weak_indicators_enabled': True,  # Détection d'indicateurs faibles
        'default_refresh_interval': 300,  # 5 minutes
        'max_keep_days': 30,  # Garder les données pendant 30 jours
        'cleanup_schedule': '0 2 * * *',  # Nettoyage quotidien à 2h
    }


def get_sdr_routes_prefix() -> str:
    """
    Retourne le préfixe des routes SDR dans l'application Flask

    Returns:
        Préfixe des routes
    """
    return '/sdr'


def get_sdr_api_prefix() -> str:
    """
    Retourne le préfixe des API SDR

    Returns:
        Préfixe API
    """
    return '/api/v1/sdr'


if __name__ == "__main__":
    config = get_sdr_config()
    print("Configuration SDR:")
    for key, value in config.items():
        print(f"  {key}: {value}")
