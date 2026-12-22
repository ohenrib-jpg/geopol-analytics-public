"""
Mesures datées des actes de l'UE : lecture et décisions de l'auteur (super-administrateur seulement).

GET  /economic/api/eu-measures                 publication courante (actives, en relecture, rejetées, rendez-vous)
POST /economic/api/eu-measures/<id>/decision   {"action": "confirm"|"correct"|"reject", "reason": "...",
                                                 "weight": 0..1 pour une correction}
Une décision est ajoutée au journal (SOURCES/UE_Actes/decisions.jsonl) et la publication est recalculée.
"""

import json
import logging
from datetime import datetime, timezone

from flask import Blueprint, jsonify, request
from flask_login import current_user

from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_eu_measures_blueprint(ctx=None) -> Blueprint:
    bp = Blueprint('api_eu_measures', __name__, url_prefix='/economic/api/eu-measures')

    def _publication():
        from Flask.modules.economic import eu_measures as em
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
        raw = rc.get(em.REDIS_KEY) if rc is not None else None
        try:
            return json.loads(raw) if raw else None
        except (TypeError, ValueError):
            return None

    @bp.route('', methods=['GET'])
    @superadmin_required
    def current():
        data = _publication()
        if data is None:
            return jsonify(success=False, error='publication absente (tâche geopol.economic.eu_measures_refresh)'), 404
        return jsonify(success=True, **data)

    @bp.route('/<measure_id>/decision', methods=['POST'])
    @superadmin_required
    def decision(measure_id):
        from Flask.tasks import eu_measures_tasks as t
        data = _publication() or {}
        known = {m['id'] for k in ('measures', 'pending', 'rejected') for m in data.get(k) or []}
        if measure_id not in known:
            return jsonify(success=False, error='mesure inconnue de la publication courante'), 404
        author = str(getattr(current_user, 'email', None) or getattr(current_user, 'id', 'superadmin'))
        record, error = t.decide(measure_id, request.get_json(silent=True) or {}, author)
        if error:
            return jsonify(success=False, error=error), 400
        try:
            from Flask.utils.redis_cache import redis_conn
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            t.refresh(redis_conn(), t.store_dir(), t.eurusd(now), now)
        except Exception as e:                           # la décision est consignée ; la publication suivra
            logger.warning('[EU_MEASURES] recalcul après décision : %s', e)
        return jsonify(success=True, decision=record)

    return bp
