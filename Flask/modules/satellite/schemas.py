"""
Schémas de validation JSON pour l'API Satellite.

Utilise jsonschema pour valider les entrées des routes API.
"""

YOLO_DETECT_SCHEMA = {
    "type": "object",
    "required": ["bounds"],
    "properties": {
        "layer_id": {
            "type": ["string", "null"],
            "description": "ID de la couche satellite (optionnel, fallback OSM)"
        },
        "bounds": {
            "type": "string",
            "pattern": r"^-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*$",
            "description": "Bounding box au format 'lng_min,lat_min,lng_max,lat_max'"
        },
        "zoom": {
            "type": "integer",
            "minimum": 8,
            "maximum": 16,
            "default": 14,
            "description": "Niveau de zoom (8-16)"
        },
        "date": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Date YYYY-MM-DD pour les couches GIBS (optionnel, défaut = hier)"
        }
    },
    "additionalProperties": False
}

ADVANCED_ENABLE_SCHEMA = {
    "type": "object",
    "required": ["client_id", "client_secret"],
    "properties": {
        "client_id": {
            "type": "string",
            "minLength": 1,
            "description": "Client ID Copernicus Dataspace"
        },
        "client_secret": {
            "type": "string",
            "minLength": 1,
            "description": "Client secret Copernicus Dataspace"
        }
    },
    "additionalProperties": False
}

LAYER_URL_SCHEMA = {
    "type": "object",
    "properties": {
        "bbox": {
            "type": "string",
            "pattern": r"^-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*$",
            "description": "Bounding box au format 'W,S,E,N'"
        },
        "width": {
            "type": "integer",
            "minimum": 256,
            "maximum": 2048,
            "default": 512
        },
        "height": {
            "type": "integer",
            "minimum": 256,
            "maximum": 2048,
            "default": 512
        }
    },
    "additionalProperties": False
}

GIBS_DATE_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Date au format YYYY-MM-DD"
        }
    },
    "additionalProperties": False
}

INDICES_STATISTICS_SCHEMA = {
    "type": "object",
    "required": ["layer_id", "bounds"],
    "properties": {
        "layer_id": {
            "type": "string",
            "description": "ID de la couche d'indice (ex: 'gibs_aqua_ndvi', 'copernicus_s2_ndvi')"
        },
        "bounds": {
            "type": "string",
            "pattern": r"^-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*$",
            "description": "Bounding box au format 'lng_min,lat_min,lng_max,lat_max'"
        },
        "zoom": {
            "type": "integer",
            "minimum": 8,
            "maximum": 16,
            "default": 14,
            "description": "Niveau de zoom (8-16)"
        },
        "date": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Date optionnelle au format YYYY-MM-DD (pour couches avec support temporel)",
            "optional": True
        }
    },
    "additionalProperties": False
}

INDICES_REPORT_SCHEMA = {
    "type": "object",
    "required": ["layer_id", "bounds"],
    "properties": {
        "layer_id": {
            "type": "string",
            "description": "ID de la couche d'indice"
        },
        "bounds": {
            "type": "string",
            "pattern": r"^-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*$",
            "description": "Bounding box au format 'lng_min,lat_min,lng_max,lat_max'"
        },
        "zoom": {
            "type": "integer",
            "minimum": 8,
            "maximum": 16,
            "default": 14,
            "description": "Niveau de zoom (8-16)"
        },
        "date": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Date optionnelle au format YYYY-MM-DD",
            "optional": True
        },
        "format": {
            "type": "string",
            "enum": ["json", "summary"],
            "default": "json",
            "description": "Format du rapport"
        }
    },
    "additionalProperties": False
}

INDICES_COMPARE_SCHEMA = {
    "type": "object",
    "required": ["layer_id", "bounds", "date1", "date2"],
    "properties": {
        "layer_id": {
            "type": "string",
            "description": "ID de la couche d'indice"
        },
        "bounds": {
            "type": "string",
            "pattern": r"^-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*,-?\d+\.?\d*$",
            "description": "Bounding box au format 'lng_min,lat_min,lng_max,lat_max'"
        },
        "zoom": {
            "type": "integer",
            "minimum": 8,
            "maximum": 16,
            "default": 14,
            "description": "Niveau de zoom (8-16)"
        },
        "date1": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Première date de comparaison (format YYYY-MM-DD)"
        },
        "date2": {
            "type": "string",
            "pattern": r"^\d{4}-\d{2}-\d{2}$",
            "description": "Deuxième date de comparaison (format YYYY-MM-DD)"
        }
    },
    "additionalProperties": False
}

def validate_json(data, schema, allow_additional=False):
    """
    Valide des données JSON contre un schéma.

    Args:
        data: Données à valider (dict)
        schema: Schéma jsonschema
        allow_additional: Si True, autorise des propriétés supplémentaires

    Returns:
        tuple: (is_valid, errors_list)
    """
    import jsonschema

    # Créer une copie du schéma pour modifier additionalProperties si nécessaire
    validation_schema = schema.copy()
    if allow_additional:
        validation_schema["additionalProperties"] = True
    else:
        validation_schema["additionalProperties"] = False

    try:
        jsonschema.validate(instance=data, schema=validation_schema)
        return True, []
    except jsonschema.ValidationError as e:
        # Extraire le message d'erreur lisible
        error_path = ".".join(str(p) for p in e.path) if e.path else "root"
        error_msg = f"{error_path}: {e.message}"
        return False, [error_msg]
    except jsonschema.SchemaError as e:
        return False, [f"Schéma invalide: {e.message}"]


def get_validation_error_response(errors):
    """
    Crée une réponse JSON d'erreur de validation.

    Args:
        errors: Liste des messages d'erreur

    Returns:
        tuple: (response_dict, status_code)
    """
    return {
        'success': False,
        'error': 'Validation des données échouée',
        'validation_errors': errors,
        'message': 'Vérifiez le format des données envoyées.'
    }, 400