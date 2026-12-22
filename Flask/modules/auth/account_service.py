"""
Flask/modules/auth/account_service.py
Gestion du compte par son titulaire : changer le mot de passe, exporter ses données, supprimer son compte.

Ce que la page /privacy promettait (« suppression via l'interface », « portabilité ») n'existait nulle part (audit alertes,
7 octobre 2026). Ce service est la seule porte d'entrée : les routes (`routes.py`) ne font que le limiter en débit, vérifier
la session et traduire le résultat en JSON.

Suppression du compte :
  1. données sans clé étrangère, au mieux (un échec est signalé dans `warnings`, jamais passé sous silence) :
     alertes économiques et leurs déclenchements, préférences Investo-Meter (Redis), journal des corrections
     d'apprentissage, compteurs de quotas ;
  2. puis le compte ET ses tables liées (alertes de mots-clés / zones, préférences d'e-mail, profils de carte) en UNE
     seule transaction (`UserManager.delete`) : tout ou rien, un échec laisse le compte intact et la personne peut réessayer.
Le compte super-admin ne peut pas être supprimé par cette voie (verrouillage de l'administration).
"""

import logging
from datetime import datetime
from typing import Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 200            # borne haute : le hachage d'une chaîne énorme est un moyen de saturer le serveur
EXPORT_FORMAT_VERSION = 1

INVESTO_KEYS = ('watchlist', 'portfolio', 'settings')


def _error(error: str, status: int, code: str) -> Dict:
    return {'ok': False, 'error': error, 'status': status, 'code': code}


class UserAccountService:
    def __init__(self, user_manager, alerts_service, profiles_service,
                 economic_alert_service: Optional[Callable] = None,
                 db_manager_getter: Optional[Callable] = None,
                 redis_getter: Optional[Callable] = None):
        """`economic_alert_service`, `db_manager_getter` et `redis_getter` sont des FONCTIONS sans argument, évaluées à
        l'usage (l'application les pose après le module d'authentification)."""
        self.users = user_manager
        self.alerts = alerts_service
        self.profiles = profiles_service
        self._economic = economic_alert_service or (lambda: None)
        self._db_manager = db_manager_getter or (lambda: None)
        self._redis = redis_getter or _default_redis

    # ── Mot de passe ──────────────────────────────────────────

    def change_password(self, user, current_password, new_password) -> Dict:
        if not isinstance(current_password, str) or not isinstance(new_password, str):
            return _error('Mot de passe actuel et nouveau mot de passe requis', 400, 'BAD_REQUEST')
        current_password, new_password = current_password.strip(), new_password.strip()
        if not current_password or not new_password:
            return _error('Mot de passe actuel et nouveau mot de passe requis', 400, 'BAD_REQUEST')
        if not user.check_password(current_password):
            return _error('Mot de passe actuel incorrect', 403, 'WRONG_PASSWORD')
        if len(new_password) < MIN_PASSWORD_LEN:
            return _error(f'Nouveau mot de passe trop court ({MIN_PASSWORD_LEN} caractères min.)', 400, 'PASSWORD_TOO_SHORT')
        if len(new_password) > MAX_PASSWORD_LEN:
            return _error(f'Nouveau mot de passe trop long ({MAX_PASSWORD_LEN} caractères max.)', 400, 'PASSWORD_TOO_LONG')
        if new_password == current_password:
            return _error("Le nouveau mot de passe doit être différent de l'actuel", 400, 'PASSWORD_UNCHANGED')
        if not self.users.set_password(user.id, new_password):
            return _error('Erreur base de données', 500, 'DB_ERROR')
        logger.info(f"[AUTH] Mot de passe modifié : compte {user.id}")
        return {'ok': True}

    # ── Export des données (portabilité) ──────────────────────

    def export_data(self, user) -> Dict:
        """Toutes les données personnelles du compte, en un document JSON. Jamais le hachage du mot de passe."""
        data: Dict = {
            'format_version': EXPORT_FORMAT_VERSION,
            'exported_at': datetime.utcnow().isoformat() + 'Z',
            'account': {
                'id': user.id, 'email': user.email, 'created_at': user.created_at,
                'is_active': bool(user.is_active), 'email_verified': bool(getattr(user, 'email_verified', False)),
            },
            'email_preferences': self.alerts.get_mail_prefs(user.id),
            'keyword_and_zone_alerts': self.alerts.get_user_alerts(user.id),
            'map_profiles': self.profiles.list_profiles(user.id),
            'economic_alerts': [],
            'investo_meter': {},
            'warnings': [],
        }
        economic = self._economic()
        if economic is not None:
            try:
                data['economic_alerts'] = economic.export_user_alerts(user.id)
            except Exception as e:
                logger.error(f"[AUTH] export alertes économiques {user.id}: {e}")
                data['warnings'].append('economic_alerts_unavailable')
        r = self._redis()
        if r is not None:
            import json
            for key in INVESTO_KEYS:
                try:
                    raw = r.get(f'investo:user:{user.id}:{key}')
                    if raw:
                        data['investo_meter'][key] = json.loads(raw)
                except Exception as e:
                    logger.error(f"[AUTH] export Investo {key} {user.id}: {e}")
                    data['warnings'].append(f'investo_{key}_unavailable')
        return data

    # ── Suppression du compte ─────────────────────────────────

    def delete_account(self, user, password) -> Dict:
        if getattr(user, 'is_superadmin', False):
            return _error("Le compte super-admin ne peut pas être supprimé depuis l'interface", 403, 'SUPERADMIN_PROTECTED')
        if not isinstance(password, str) or not password.strip():
            return _error('Mot de passe requis pour supprimer le compte', 400, 'PASSWORD_REQUIRED')
        if not user.check_password(password.strip()):
            return _error('Mot de passe incorrect', 403, 'WRONG_PASSWORD')

        deleted: Dict = {}
        warnings: List[str] = []

        # 1. Données sans clé étrangère, au mieux : chaque échec est SIGNALÉ (`warnings`), jamais passé sous silence
        economic = self._economic()
        if economic is not None:
            try:
                deleted['economic_alerts'] = economic.delete_user_alerts(user.id)
            except Exception as e:
                logger.error(f"[AUTH] suppression compte {user.id} : alertes économiques : {e}")
                warnings.append('economic_alerts_not_deleted')
        warnings.extend(self._delete_redis_traces(user.id, deleted))
        warnings.extend(self._delete_learning_log(user.id, deleted))

        # 2. Le compte et ses tables liées (alertes, préférences d'e-mail, profils de carte) en UNE transaction : tout ou rien
        counts = self.users.delete(user.id)
        if counts is None:
            logger.error(f"[AUTH] suppression compte {user.id} : transaction annulée")
            return _error("La suppression a échoué (base de données) : votre compte est conservé, réessayez", 500, 'DB_ERROR')
        deleted.update(counts)
        logger.info(f"[AUTH] Compte supprimé : id={user.id} ({sum(v for v in deleted.values() if isinstance(v, int))} lignes)")
        return {'ok': True, 'deleted': deleted, 'warnings': warnings}

    def _delete_redis_traces(self, user_id: int, deleted: Dict) -> List[str]:
        r = self._redis()
        if r is None:
            return []
        keys = [f'investo:user:{user_id}:{k}' for k in INVESTO_KEYS]
        try:
            from Flask.utils.access import QUOTAS
            keys += [f'ratelimit:quota_{tier}:{user_id}' for tier in QUOTAS]
        except Exception:
            pass
        keys += [f'ratelimit:{bucket}:{user_id}' for bucket in ('auth_password', 'auth_export', 'auth_delete')]
        try:
            deleted['redis_keys'] = int(r.delete(*keys) or 0)
            return []
        except Exception as e:
            logger.error(f"[AUTH] suppression compte {user_id} : Redis : {e}")
            return ['redis_not_deleted']

    def _delete_learning_log(self, user_id: int, deleted: Dict) -> List[str]:
        """Journal des corrections de sentiment (apprentissage continu) : lignes rattachées au compte."""
        db = self._db_manager()
        if db is None:
            return []
        try:
            conn = db.get_connection()
            try:
                cur = conn.execute("DELETE FROM sentiment_corrections_log WHERE user_id = ?", (user_id,))
                deleted['sentiment_corrections_log'] = max(cur.rowcount, 0)
                conn.commit()
            finally:
                conn.close()
            return []
        except Exception as e:
            # Table absente (jamais créée) : rien à supprimer, ce n'est pas un échec
            if 'no such table' in str(e).lower() or 'does not exist' in str(e).lower():
                return []
            logger.error(f"[AUTH] suppression compte {user_id} : journal d'apprentissage : {e}")
            return ['learning_log_not_deleted']


def _default_redis():
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        return None
