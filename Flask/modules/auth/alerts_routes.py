"""
Flask/modules/auth/alerts_routes.py
Routes API pour la gestion des alertes utilisateur personnalisées.

Endpoints (tous protégés par @require_registered) :
  GET    /auth/alerts           -> liste des alertes de l'utilisateur connecté
  POST   /auth/alerts           -> créer une alerte
  DELETE /auth/alerts/<id>      -> supprimer une alerte
  PATCH  /auth/alerts/<id>/toggle -> activer/désactiver
  GET    /auth/alerts/types     -> types d'alertes supportés
  GET|PATCH /auth/alerts/mail-prefs -> préférences d'e-mail du compte
"""

import logging
from flask import Blueprint, jsonify, request
from flask_login import current_user

from .decorators import require_registered
from .alerts_service import UserAlertsService, MAX_ALERTS_PER_USER, AlertLimitReached

logger = logging.getLogger(__name__)


def create_alerts_blueprint(alerts_service: UserAlertsService) -> Blueprint:
    bp = Blueprint('user_alerts', __name__, url_prefix='/auth/alerts')

    # ── GET /auth/alerts ─────────────────────────────────────
    @bp.route('', methods=['GET'])
    @require_registered
    def list_alerts():
        alerts = alerts_service.get_user_alerts(current_user.id)
        # `count` = alertes ACTIVES (la limite ne compte que celles-là : le badge « n / 5 actives » comptait toutes les alertes)
        active = sum(1 for a in alerts if a.get('is_active'))
        return jsonify({
            'ok':     True,
            'alerts': alerts,
            'count':  active,
            'total':  len(alerts),
            'max':    MAX_ALERTS_PER_USER,
        })

    # ── GET /auth/alerts/types ────────────────────────────────
    @bp.route('/types', methods=['GET'])
    @require_registered
    def list_types():
        return jsonify({
            'ok':    True,
            'types': alerts_service.get_supported_types(),
        })

    # ── POST /auth/alerts ─────────────────────────────────────
    @bp.route('', methods=['POST'])
    @require_registered
    def create_alert():
        data = request.get_json(silent=True) or {}
        atype  = (data.get('type') or '').strip()
        params = data.get('params') or {}

        if not atype:
            return jsonify({'ok': False, 'error': "Champ 'type' requis"}), 400
        if not isinstance(params, dict):
            return jsonify({'ok': False, 'error': "Champ 'params' doit être un objet"}), 400

        result = alerts_service.create_alert(current_user.id, atype, params)
        if not result['ok']:
            # Limite atteinte → 409 ; autre erreur → 400
            status = 409 if 'trop d' in result['error'] else 400
            return jsonify(result), status
        return jsonify(result), 201

    # ── DELETE /auth/alerts/<id> ──────────────────────────────
    @bp.route('/<int:alert_id>', methods=['DELETE'])
    @require_registered
    def delete_alert(alert_id):
        ok = alerts_service.delete_alert(alert_id, current_user.id)
        if not ok:
            return jsonify({'ok': False, 'error': 'Alerte introuvable'}), 404
        return jsonify({'ok': True})

    # ── PATCH /auth/alerts/<id>/toggle ────────────────────────
    @bp.route('/<int:alert_id>/toggle', methods=['PATCH'])
    @require_registered
    def toggle_alert(alert_id):
        try:
            new_state = alerts_service.toggle_alert(alert_id, current_user.id)
        except AlertLimitReached as e:
            return jsonify({'ok': False, 'error': str(e), 'code': 'LIMIT'}), 409
        if new_state is None:
            return jsonify({'ok': False, 'error': 'Alerte introuvable'}), 404
        return jsonify({'ok': True, 'is_active': new_state})

    # ── GET /auth/alerts/mail-prefs ──────────────────────────────────
    @bp.route('/mail-prefs', methods=['GET'])
    @require_registered
    def get_mail_prefs():
        prefs = alerts_service.get_mail_prefs(current_user.id)
        return jsonify({'ok': True, 'prefs': prefs})

    # ── PATCH /auth/alerts/mail-prefs ────────────────────────────────
    @bp.route('/mail-prefs', methods=['PATCH'])
    @require_registered
    def update_mail_prefs():
        data       = request.get_json(silent=True) or {}
        sub_alerts = bool(data.get('sub_alerts', False))
        sub_weekly = bool(data.get('sub_weekly', False))
        ok = alerts_service.update_mail_prefs(current_user.id, sub_alerts, sub_weekly)
        if not ok:
            return jsonify({'ok': False, 'error': 'Erreur base de données'}), 500
        return jsonify({'ok': True, 'prefs': {'sub_alerts': sub_alerts, 'sub_weekly': sub_weekly}})

    return bp
