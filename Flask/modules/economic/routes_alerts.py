"""
Flask/modules/economic/routes_alerts.py
Blueprint des alertes économiques — des alertes DE COMPTE.

Décision (audit /map, alertes) : les alertes économiques étaient ouvertes à tous, sans propriétaire, et
leur e-mail partait vers une adresse administrateur unique. Elles suivent désormais la règle du site « ne pas
être inscrit ne tronque pas les données, être inscrit ajoute des fonctions » :

  - lire (liste, déclenchements, catalogue) : ouvert à tous ; un visiteur ne voit que les alertes PARTAGÉES
    (celles d'avant les comptes, user_id NULL), un compte voit les partagées + les siennes ;
  - créer / modifier / supprimer / activer : réservé aux comptes, sur SES alertes (les partagées : super-admin) ;
  - e-mail : plus aucun réglage ici. Il dépend uniquement de la préférence du compte « Recevoir les alertes par
    email » (menu du compte → MES ALERTES), commune aux alertes de mots-clés/zones et aux alertes économiques.
"""

import logging
from flask import Blueprint, jsonify, request
from flask_login import current_user

from Flask.context import AppContext
from Flask.economic import alert_pipeline as pipeline
from Flask.economic.models.alert import EconomicAlert
from Flask.utils.access import is_authenticated, is_superadmin, login_required_json

logger = logging.getLogger(__name__)

_UNAVAILABLE = {"success": False, "error": "Service AlertService non disponible"}


def _viewer():
    """(id du compte ou None, super-admin ?)"""
    if not is_authenticated():
        return None, False
    return current_user.id, is_superadmin()


def _owner(alert, viewer_id):
    if alert.user_id is None:
        return 'shared'
    return 'me' if alert.user_id == viewer_id else 'other'


def _can_edit(alert, viewer_id, admin):
    if admin:
        return True
    return alert.user_id is not None and alert.user_id == viewer_id


def _present(alert, viewer_id, admin):
    """Dictionnaire public d'une alerte : jamais l'identifiant du propriétaire, seulement son rapport au lecteur."""
    data = alert.to_dict()
    data.pop('user_id', None)
    data['owner'] = _owner(alert, viewer_id)
    data['can_edit'] = _can_edit(alert, viewer_id, admin)
    return data


def create_alerts_blueprint(ctx: AppContext):
    """Crée le blueprint des alertes économiques."""

    bp = Blueprint('economic_alerts', __name__, url_prefix='/economic/api/alerts')

    alert_service = getattr(ctx, 'alert_service', None)

    def _internal_error(where, exc):
        logger.error(f"[ALERTS] Erreur {where}: {exc}")
        return jsonify({"success": False, "error": "Erreur interne"}), 500

    def _editable_or_error(alert_id):
        """(alerte, None) si le lecteur peut la modifier, sinon (None, réponse d'erreur)."""
        viewer_id, admin = _viewer()
        alert = alert_service.get_alert(alert_id)
        # Une alerte d'un autre compte n'existe pas pour ce lecteur
        if not alert or (_owner(alert, viewer_id) == 'other' and not admin):
            return None, (jsonify({"success": False, "error": "Alerte introuvable"}), 404)
        if not _can_edit(alert, viewer_id, admin):
            return None, (jsonify({"success": False, "code": "SHARED_ALERT",
                                   "error": "Alerte partagée : seul le super-admin peut la modifier"}), 403)
        return alert, None

    @bp.route('/indicators', methods=['GET'])
    def list_indicators():
        """Catalogue des indicateurs surveillables : exactement ce que la tâche de vérification sait lire."""
        return jsonify({
            "success": True,
            "data": pipeline.INDICATORS,
            "types": pipeline.TYPE_LABELS,
            "conditions": list(pipeline.OFFERED_CONDITIONS),
            "max_per_user": pipeline.MAX_ECONOMIC_ALERTS_PER_USER,
        })

    @bp.route('/stats', methods=['GET'])
    def get_stats():
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            viewer_id, admin = _viewer()
            visible = alert_service.get_visible_alerts(viewer_id, admin)
            triggered = alert_service.get_recent_triggered_alerts(hours=24, viewer_id=viewer_id, all_users=admin)

            by_type = {}
            for a in visible:
                by_type[a.indicator_type] = by_type.get(a.indicator_type, 0) + 1

            return jsonify({
                "success": True,
                "stats": {
                    "total_alerts": len(visible),
                    "active_alerts": len([a for a in visible if a.active]),
                    "triggered_last_24h": len(triggered),
                    "by_indicator_type": by_type
                }
            })
        except Exception as e:
            return _internal_error('stats', e)

    @bp.route('', methods=['GET'])
    def list_alerts():
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            viewer_id, admin = _viewer()
            only_mine = request.args.get('mine', 'false').lower() in ('1', 'true')
            alerts = alert_service.get_visible_alerts(viewer_id, admin, only_mine=only_mine)
            if request.args.get('active_only', 'false').lower() == 'true':
                alerts = [a for a in alerts if a.active]
            return jsonify({
                "success": True,
                "data": [_present(a, viewer_id, admin) for a in alerts],
                "max_per_user": pipeline.MAX_ECONOMIC_ALERTS_PER_USER,
            })
        except Exception as e:
            return _internal_error('liste', e)

    @bp.route('/<int:alert_id>', methods=['GET'])
    def get_alert(alert_id):
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            viewer_id, admin = _viewer()
            alert = alert_service.get_alert(alert_id)
            if not alert or (_owner(alert, viewer_id) == 'other' and not admin):
                return jsonify({"success": False, "error": "Alerte introuvable"}), 404
            return jsonify({"success": True, "data": _present(alert, viewer_id, admin)})
        except Exception as e:
            return _internal_error(f'get {alert_id}', e)

    @bp.route('', methods=['POST'])
    @login_required_json
    def create_alert():
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            ok, res = pipeline.validate_alert_payload(request.get_json(silent=True))
            if not ok:
                return jsonify({"success": False, "error": res}), 400
            viewer_id, admin = _viewer()
            if alert_service.count_user_alerts(viewer_id) >= pipeline.MAX_ECONOMIC_ALERTS_PER_USER:
                return jsonify({"success": False, "code": "LIMIT",
                                "error": f"Trop d'alertes économiques (limite : {pipeline.MAX_ECONOMIC_ALERTS_PER_USER}) "
                                         "— supprimez-en une"}), 409
            data = request.get_json(silent=True) or {}
            alert = EconomicAlert(
                user_id=viewer_id,                         # propriétaire = le compte connecté
                email_notification=True,                   # héritage : l'e-mail suit la préférence du compte
                dashboard_notification=bool(data.get('dashboard_notification', True)),
                **res,
            )
            alert.id = alert_service.create_alert(alert)
            return jsonify({"success": True, "data": _present(alert, viewer_id, admin)}), 201
        except Exception as e:
            return _internal_error('création', e)

    @bp.route('/<int:alert_id>', methods=['PUT'])
    @login_required_json
    def update_alert(alert_id):
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            existing, error = _editable_or_error(alert_id)
            if error:
                return error
            incoming = request.get_json(silent=True)
            if not incoming:
                return jsonify({"success": False, "error": "Corps JSON manquant"}), 400
            merged = {
                'name': existing.name, 'description': existing.description, 'indicator_id': existing.indicator_id,
                'condition': existing.condition, 'threshold': existing.threshold, 'active': existing.active,
            }
            merged.update({k: incoming[k] for k in merged if k in incoming})
            ok, res = pipeline.validate_alert_payload(merged)
            if not ok:
                return jsonify({"success": False, "error": res}), 400
            updated = EconomicAlert(
                id=alert_id,
                user_id=existing.user_id,                  # le propriétaire ne change jamais (avant : remis à NULL)
                email_notification=existing.email_notification,
                dashboard_notification=bool(incoming.get('dashboard_notification', existing.dashboard_notification)),
                **res,
            )
            if not alert_service.update_alert(alert_id, updated):
                return jsonify({"success": False, "error": "Mise à jour échouée"}), 500
            viewer_id, admin = _viewer()
            return jsonify({"success": True, "data": _present(alert_service.get_alert(alert_id), viewer_id, admin)})
        except Exception as e:
            return _internal_error(f'mise à jour {alert_id}', e)

    @bp.route('/<int:alert_id>', methods=['DELETE'])
    @login_required_json
    def delete_alert(alert_id):
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            _, error = _editable_or_error(alert_id)
            if error:
                return error
            if not alert_service.delete_alert(alert_id):
                return jsonify({"success": False, "error": "Suppression échouée ou alerte introuvable"}), 404
            return jsonify({"success": True})
        except Exception as e:
            return _internal_error(f'suppression {alert_id}', e)

    @bp.route('/<int:alert_id>/toggle', methods=['POST'])
    @login_required_json
    def toggle_alert(alert_id):
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            _, error = _editable_or_error(alert_id)
            if error:
                return error
            active = bool((request.get_json(silent=True) or {}).get('active', True))
            if not alert_service.toggle_alert(alert_id, active):
                return jsonify({"success": False, "error": "Toggle échoué ou alerte introuvable"}), 404
            return jsonify({"success": True})
        except Exception as e:
            return _internal_error(f'toggle {alert_id}', e)

    @bp.route('/triggered', methods=['GET'])
    def get_triggered():
        if not alert_service:
            return jsonify(_UNAVAILABLE), 503
        try:
            hours = max(1, min(int(request.args.get('hours', 24)), 24 * 90))
            viewer_id, admin = _viewer()
            triggered = alert_service.get_recent_triggered_alerts(hours=hours, viewer_id=viewer_id, all_users=admin)
            return jsonify({
                "success": True,
                "data": [t.to_dict() for t in triggered]
            })
        except ValueError:
            return jsonify({"success": False, "error": "Paramètre hours invalide"}), 400
        except Exception as e:
            return _internal_error('triggered', e)

    return bp
