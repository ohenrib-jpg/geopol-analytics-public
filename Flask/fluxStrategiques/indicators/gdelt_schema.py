"""
Validation de schéma JSON pour les réponses GDELT

Utilise jsonschema pour valider que les données reçues de GDELT
correspondent au format attendu, détectant ainsi les changements d'API.

Installation: pip install jsonschema
"""

import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Import conditionnel de jsonschema
try:
    from jsonschema import validate, ValidationError
    JSONSCHEMA_AVAILABLE = True
except ImportError:
    JSONSCHEMA_AVAILABLE = False
    logger.warning("[Schema] jsonschema non disponible - validation désactivée")

# Import exceptions GDELT (depuis circuit_breakers qui est toujours disponible)
try:
    from .circuit_breakers import GDELTError
    GDELT_ERROR_AVAILABLE = True
except ImportError:
    GDELT_ERROR_AVAILABLE = False
    GDELTError = Exception  # Fallback


# =============================================================================
# SCHÉMAS GDELT
# =============================================================================

# Schéma pour une article (doc/doc mode)
ARTICLE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "url": {"type": "string"},
        "domain": {"type": "string"},
        "seendate": {"type": "string"},
        "tone": {"type": "number"},
        "sourcecountry": {"type": "string"},
        "language": {"type": "string"},
        "themes": {"type": "array", "items": {"type": "string"}}
    },
    "required": ["title", "url", "seendate"]
}

# Schéma pour la réponse articles (doc/doc mode)
ARTICLES_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "articles": {
            "type": "array",
            "items": ARTICLE_SCHEMA
        },
        "totalcount": {"type": "integer"}  # Optionnel
    },
    "required": ["articles"]
}

# Schéma pour timeline (timelinevolraw mode)
TIMELINE_POINT_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string"},
        "volume": {"type": "number"}
    },
    "required": ["date", "volume"]
}

TIMELINE_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "timeline": {
            "type": "array",
            "items": TIMELINE_POINT_SCHEMA
        }
    },
    "required": ["timeline"]
}

# Schéma pour GK (GKG) - plus complexe
GKG_RECORD_SCHEMA = {
    "type": "object",
    "properties": {
        "GKGRECORDID": {"type": "string"},
        "DATE": {"type": "integer"},
        "SourceCommonName": {"type": "string"},
        "SourceURL": {"type": "string"},
        "Themes": {"type": "array", "items": {"type": "string"}},
        "Locations": {"type": "array"},
        "Persons": {"type": "array", "items": {"type": "string"}},
        "Organizations": {"type": "array", "items": {"type": "string"}},
        "V2Tone": {"type": "array"}
    },
    "required": ["GKGRECORDID", "DATE"]
}

GKG_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "geocurrency": {"type": "object"},
        "gkg": {
            "type": "array",
            "items": GKG_RECORD_SCHEMA
        }
    }
}


# =============================================================================
# VALIDATEURS
# =============================================================================

class GDELTSchemaValidationError(GDELTError):
    """Erreur de validation de schéma GDELT"""
    pass


def validate_articles_response(data: Dict[str, Any]) -> bool:
    """
    Valide une réponse de type articles (doc/doc)

    Args:
        data: Données JSON de la réponse GDELT

    Returns:
        True si valide

    Raises:
        GDELTSchemaValidationError: Si la validation échoue
    """
    if not JSONSCHEMA_AVAILABLE:
        logger.debug("[Schema] Validation désactivée (jsonschema non disponible)")
        return True

    try:
        validate(instance=data, schema=ARTICLES_RESPONSE_SCHEMA)
        return True
    except ValidationError as e:
        raise GDELTSchemaValidationError(
            f"Schema articles invalide: {e.message} "
            f"(chemin: {'/'.join(str(p) for p in e.path)})"
        )


def validate_timeline_response(data: Dict[str, Any]) -> bool:
    """
    Valide une réponse de type timeline (timelinevolraw)

    Args:
        data: Données JSON de la réponse GDELT

    Returns:
        True si valide
    """
    if not JSONSCHEMA_AVAILABLE:
        return True

    try:
        validate(instance=data, schema=TIMELINE_RESPONSE_SCHEMA)
        return True
    except ValidationError as e:
        raise GDELTSchemaValidationError(
            f"Schema timeline invalide: {e.message}"
        )


def validate_gkg_response(data: Dict[str, Any]) -> bool:
    """
    Valide une réponse de type GKG

    Args:
        data: Données JSON de la réponse GDELT

    Returns:
        True si valide
    """
    if not JSONSCHEMA_AVAILABLE:
        return True

    try:
        validate(instance=data, schema=GKG_RESPONSE_SCHEMA)
        return True
    except ValidationError as e:
        raise GDELTSchemaValidationError(
            f"Schema GKG invalide: {e.message}"
        )


def validate_gdelt_response(data: Dict[str, Any], response_type: str = 'articles') -> bool:
    """
    Valide une réponse GDELT selon le type attendu

    Args:
        data: Données JSON de la réponse
        response_type: Type de réponse ('articles', 'timeline', 'gkg')

    Returns:
        True si valide

    Raises:
        GDELTSchemaValidationError: Si validation échoue
        ValueError: Si type de réponse inconnu
    """
    validators = {
        'articles': validate_articles_response,
        'timeline': validate_timeline_response,
        'gkg': validate_gkg_response
    }

    validator = validators.get(response_type)
    if not validator:
        raise ValueError(f"Type de réponse GDELT inconnu: {response_type}")

    return validator(data)


def get_schema_info() -> Dict[str, Any]:
    """
    Retourne des informations sur les schémas disponibles

    Returns:
        Dict avec descriptions des schémas
    """
    return {
        'jsonschema_available': JSONSCHEMA_AVAILABLE,
        'schemas': {
            'articles': {
                'description': 'Réponse doc/doc avec liste d\'articles',
                'required_fields': ['articles'],
                'article_fields': ['title', 'url', 'seendate', 'tone', 'sourcecountry']
            },
            'timeline': {
                'description': 'Réponse timelinevolraw avec volumes temporels',
                'required_fields': ['timeline'],
                'point_fields': ['date', 'volume']
            },
            'gkg': {
                'description': 'Réponse GKG (Global Knowledge Graph)',
                'required_fields': ['geocurrency', 'gkg'],
                'record_fields': ['GKGRECORDID', 'DATE', 'SourceCommonName']
            }
        }
    }
