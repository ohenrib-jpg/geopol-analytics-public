# -*- coding: utf-8 -*-
"""
Structured Logging Configuration - Sprint 2.8
Module FluxStrategiques

Configuration d'un logger structuré en JSON pour l'ingestion monitoring (Grafana Loki/ELK)
"""

import logging
import json
import sys
from datetime import datetime
from typing import Dict, Any, Optional
from logging.handlers import RotatingFileHandler


class JSONFormatter(logging.Formatter):
    """
    Formateur qui convertit les logs en format JSON structuré
    """

    def __init__(self, include_timestamp: bool = True):
        super().__init__()
        self.include_timestamp = include_timestamp

    def format(self, record: logging.LogRecord) -> str:
        """
        Formate un LogRecord en JSON avec champs standardisés
        """
        # Construire l'objet log de base
        log_object = {
            "timestamp": datetime.utcnow().isoformat() + "Z" if self.include_timestamp else None,
            "level": record.levelname,
            "logger": record.name,
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            "message": record.getMessage(),
        }

        # Ajouter les champs contextuels s'ils existent
        if hasattr(record, 'material_code'):
            log_object["material_code"] = record.material_code
        if hasattr(record, 'region'):
            log_object["region"] = record.region
        if hasattr(record, 'api_type'):
            log_object["api_type"] = record.api_type
        if hasattr(record, 'response_time_ms'):
            log_object["response_time_ms"] = record.response_time_ms
        if hasattr(record, 'cache_hit'):
            log_object["cache_hit"] = record.cache_hit
        if hasattr(record, 'error_type'):
            log_object["error_type"] = record.error_type
        if hasattr(record, 'data_source'):
            log_object["data_source"] = record.data_source

        # Ajouter l'exception si présente
        if record.exc_info:
            log_object["exception"] = self.formatException(record.exc_info)

        # Nettoyer les valeurs None
        log_object = {k: v for k, v in log_object.items() if v is not None}

        return json.dumps(log_object, ensure_ascii=False)


class StructuredLogger:
    """
    Wrapper pour ajouter facilement des champs contextuels aux logs
    """

    def __init__(self, name: str):
        self.logger = logging.getLogger(name)

    def _log_with_context(self, level: int, msg: str, extra: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Log avec champs contextuels supplémentaires
        """
        if extra is None:
            extra = {}
        extra.update(kwargs)
        self.logger.log(level, msg, extra=extra)

    def debug(self, msg: str, **kwargs):
        self._log_with_context(logging.DEBUG, msg, **kwargs)

    def info(self, msg: str, **kwargs):
        self._log_with_context(logging.INFO, msg, **kwargs)

    def warning(self, msg: str, **kwargs):
        self._log_with_context(logging.WARNING, msg, **kwargs)

    def error(self, msg: str, **kwargs):
        self._log_with_context(logging.ERROR, msg, **kwargs)

    def critical(self, msg: str, **kwargs):
        self._log_with_context(logging.CRITICAL, msg, **kwargs)

    def exception(self, msg: str, **kwargs):
        self.logger.exception(msg, extra=kwargs)


def configure_flux_logging(
    log_level: str = "INFO",
    json_format: bool = True,
    log_file: Optional[str] = None,
    max_bytes: int = 10_000_000,  # 10 MB
    backup_count: int = 5
) -> None:
    """
    Configure le logging structuré pour le module FluxStrategiques

    Args:
        log_level: Niveau de log (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        json_format: Si True, utilise le format JSON, sinon format lisible
        log_file: Chemin vers le fichier de log (si None, stdout uniquement)
        max_bytes: Taille max par fichier de log (rotation)
        backup_count: Nombre de fichiers de backup à conserver
    """
    # Obtenir le logger racine pour FluxStrategiques
    logger = logging.getLogger("Flask.fluxStrategiques")
    logger.setLevel(getattr(logging, log_level.upper()))

    # Éviter les handlers dupliqués
    if logger.handlers:
        return

    # Créer le formateur
    if json_format:
        formatter = JSONFormatter(include_timestamp=True)
    else:
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

    # Handler vers stdout
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setLevel(logging.DEBUG)
    stdout_handler.setFormatter(formatter)
    logger.addHandler(stdout_handler)

    # Handler vers fichier (optionnel)
    if log_file:
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    # Configurer également le logger racine de l'application pour capturer tous les logs
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        root_logger.addHandler(stdout_handler)
        root_logger.setLevel(logging.WARNING)  # Réduire le bruit des autres modules


def get_structured_logger(name: str) -> StructuredLogger:
    """
    Récupère un logger structuré prêt à l'emploi

    Args:
        name: Nom du logger (généralement __name__)

    Returns:
        StructuredLogger configuré
    """
    return StructuredLogger(name)


# Exemple d'utilisation dans les modules:
#
# from Flask.fluxStrategiques.logging_config import get_structured_logger
# logger = get_structured_logger(__name__)
#
# logger.info("Analyse matériau démarrée",
#             material_code="NEODYMIUM",
#             region="EU27",
#             api_type="world_bank",
#             response_time_ms=1250)
