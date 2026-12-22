"""
Utilitaire pour sanitiser les reponses JSON (NaN/Inf safe)
Evite que jsonify() serialise float('nan') en 'NaN' (JSON invalide RFC 8259)
"""
import json
import math


def sanitize_for_json(obj):
    """
    Recursivement remplacer NaN/Inf par 0 dans une structure dict/list.
    """
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return 0
        return obj
    elif isinstance(obj, dict):
        return {k: sanitize_for_json(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [sanitize_for_json(item) for item in obj]
    return obj


def add_json_sanitizer(bp):
    """
    Attache un hook after_request a un Blueprint pour sanitiser
    toutes les reponses JSON (remplacer NaN/Inf par 0).

    Args:
        bp: Flask Blueprint a decorer

    Returns:
        Le meme Blueprint avec le hook attache
    """
    # Guard: ne pas appliquer 2x, et ne pas toucher un bp deja registered
    if getattr(bp, '_json_sanitizer_applied', False):
        return bp
    if getattr(bp, '_got_registered_once', False):
        return bp
    bp._json_sanitizer_applied = True

    @bp.after_request
    def _sanitize(response):
        ct = response.content_type or ''
        if 'application/json' in ct:
            try:
                data = json.loads(response.get_data(as_text=True))
                sanitized = sanitize_for_json(data)
                response.set_data(json.dumps(sanitized))
            except (json.JSONDecodeError, ValueError, TypeError):
                # Si le contenu n'est pas du JSON valide, on ne touche pas
                pass
        return response
    return bp
