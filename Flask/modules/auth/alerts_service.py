"""
Flask/modules/auth/alerts_service.py
Service de gestion des alertes utilisateur personnalisées.

Types d'alertes supportés :
  - keyword_rss   : déclenche si un mot-clé apparaît dans les articles RSS récents
  - zone_conflict : déclenche si une zone géopolitique enregistre un nombre d'articles > seuil

Limite : MAX_ALERTS_PER_USER alertes actives par compte.
Délai de re-déclenchement : MIN_RETRIGGER_HOURS (évite le spam email).
"""

import html as _html
import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

MAX_ALERTS_PER_USER  = 5          # Limite max d'alertes par utilisateur
MIN_RETRIGGER_HOURS  = 24         # Délai minimum entre deux envois de la même alerte

SUPPORTED_TYPES = {
    'keyword_rss': {
        'label':       'Mot-clé dans les flux RSS',
        'description': 'Déclenchée quand un mot-clé apparaît dans les articles récents',
        'params':      {'keyword': str, 'min_articles': int},
        'defaults':    {'min_articles': 3},
    },
    'zone_conflict': {
        'label':       'Activité sur une zone géopolitique',
        'description': "Déclenchée quand une zone enregistre plus d'articles que le seuil",
        'params':      {'zone': str, 'min_articles': int},
        'defaults':    {'min_articles': 5},
    },
}


class AlertLimitReached(Exception):
    """Limite d'alertes actives par compte atteinte (création ou réactivation)."""

    def __init__(self, limit):
        super().__init__(f"Action impossible, trop d'alertes sont déjà actives (limite : {limit})")
        self.limit = limit


class UserAlertsService:
    """CRUD + vérification/déclenchement des alertes utilisateur.
    PostgreSQL-aware : accepte db_manager ou db_path (SQLite fallback).
    """

    def __init__(self, db_path: str = None, db_manager=None):
        self._db_manager = db_manager
        self.db_path     = db_path
        self._is_pg = bool(db_manager and getattr(db_manager, 'db_path', 'x') is None)
        self._migrate()

    # ── Connexion ──────────────────────────────────────────────

    def _connect(self):
        if self._db_manager:
            return self._db_manager.get_connection()
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _exec(self, conn, sql, params=None):
        """Execute SQL compatible PG et SQLite. Retourne un cursor-like."""
        if self._is_pg:
            sql = sql.replace('?', '%s')
            cur = conn.cursor()
            cur.execute(sql, params)
            return cur
        return conn.execute(sql, params) if params else conn.execute(sql)

    def _fetchall_dicts(self, cur):
        """Convertit les résultats en liste de dicts (PG et SQLite)."""
        if self._is_pg:
            cols = [d[0] for d in cur.description] if cur.description else []
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        return [dict(r) for r in cur.fetchall()]

    def _fetchone_dict(self, cur):
        """Convertit un résultat en dict (PG et SQLite)."""
        row = cur.fetchone()
        if row is None:
            return None
        if self._is_pg:
            cols = [d[0] for d in cur.description]
            return dict(zip(cols, row))
        return dict(row)

    def _migrate(self):
        """Ajoute last_triggered + notified à user_alerts si absentes (migration non destructive)."""
        try:
            conn = self._connect()
            if self._is_pg:
                cur = conn.cursor()
                cur.execute("ALTER TABLE user_alerts ADD COLUMN IF NOT EXISTS last_triggered TEXT")
                cur.execute("ALTER TABLE user_alerts ADD COLUMN IF NOT EXISTS notified BOOLEAN DEFAULT FALSE")
            else:
                cols = [r[1] for r in conn.execute("PRAGMA table_info(user_alerts)").fetchall()]
                if 'last_triggered' not in cols:
                    conn.execute("ALTER TABLE user_alerts ADD COLUMN last_triggered TEXT")
                    logger.info("[ALERTS] Migration user_alerts : colonne last_triggered ajoutée")
                if 'notified' not in cols:
                    conn.execute("ALTER TABLE user_alerts ADD COLUMN notified INTEGER DEFAULT 0")
                    logger.info("[ALERTS] Migration user_alerts : colonne notified ajoutée")
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"[ALERTS] Migration: {e}")

    # ── CRUD ───────────────────────────────────────────────────

    def get_user_alerts(self, user_id: int) -> list:
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "SELECT * FROM user_alerts WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,))
            rows = self._fetchall_dicts(cur)
            conn.close()
            return [self._row_to_dict(r) for r in rows]
        except Exception as e:
            logger.error(f"[ALERTS] get_user_alerts({user_id}): {e}")
            return []

    def count_active(self, user_id: int) -> int:
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "SELECT COUNT(*) FROM user_alerts WHERE user_id = ? AND is_active = ?",
                (user_id, 1))
            n = cur.fetchone()[0]
            conn.close()
            return n
        except Exception as e:
            logger.error(f"[ALERTS] count_active({user_id}): {e}")
            return 0

    def create_alert(self, user_id: int, alert_type: str, params: dict) -> dict:
        """
        Crée une alerte.
        Retourne {'ok': True, 'alert': {...}} ou {'ok': False, 'error': '...'}
        """
        if alert_type not in SUPPORTED_TYPES:
            return {'ok': False, 'error': f"Type d'alerte inconnu : {alert_type}"}

        # Vérifier la limite
        current = self.count_active(user_id)
        if current >= MAX_ALERTS_PER_USER:
            return {
                'ok':    False,
                'error': f"Action impossible, trop d'alertes sont déjà en paramètre "
                         f"(limite : {MAX_ALERTS_PER_USER})"
            }

        # Valider les paramètres obligatoires
        spec = SUPPORTED_TYPES[alert_type]
        for key, typ in spec['params'].items():
            if key not in params and key not in spec.get('defaults', {}):
                return {'ok': False, 'error': f"Paramètre obligatoire manquant : {key}"}
            # Appliquer les valeurs par défaut
            if key not in params:
                params[key] = spec['defaults'][key]

        try:
            now = datetime.utcnow().isoformat()
            conn = self._connect()
            if self._is_pg:
                cur = conn.cursor()
                cur.execute(
                    """INSERT INTO user_alerts (user_id, type, params_json, created_at, is_active)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (user_id, alert_type, json.dumps(params), now, 1)
                )
                alert_id = cur.fetchone()[0]
            else:
                cursor = conn.execute(
                    """INSERT INTO user_alerts (user_id, type, params_json, created_at, is_active)
                       VALUES (?, ?, ?, ?, 1)""",
                    (user_id, alert_type, json.dumps(params), now)
                )
                alert_id = cursor.lastrowid
            conn.commit()
            conn.close()
            return {
                'ok': True,
                'alert': {
                    'id': alert_id, 'user_id': user_id,
                    'type': alert_type, 'params': params,
                    'created_at': now, 'is_active': True,
                    'last_triggered': None,
                }
            }
        except Exception as e:
            logger.error(f"[ALERTS] create_alert: {e}")
            return {'ok': False, 'error': 'Erreur base de données'}

    def delete_alert(self, alert_id: int, user_id: int) -> bool:
        """Supprime une alerte (vérifie l'appartenance). False si elle n'existe pas ou n'est pas à ce compte :
        avant, la réponse était toujours « ok » et le 404 de la route n'était jamais atteint."""
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "DELETE FROM user_alerts WHERE id = ? AND user_id = ?",
                (alert_id, user_id))
            deleted = cur.rowcount > 0
            conn.commit()
            conn.close()
            return deleted
        except Exception as e:
            logger.error(f"[ALERTS] delete_alert({alert_id}): {e}")
            return False

    def toggle_alert(self, alert_id: int, user_id: int) -> Optional[bool]:
        """Active/désactive une alerte. Retourne le nouvel état ou None si erreur.
        Lève AlertLimitReached si l'on réactive une alerte alors que la limite d'alertes actives est atteinte
        (avant : la limite n'était contrôlée qu'à la création, on la dépassait en réactivant)."""
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "SELECT is_active FROM user_alerts WHERE id = ? AND user_id = ?",
                (alert_id, user_id))
            row = self._fetchone_dict(cur)
            if not row:
                conn.close()
                return None
            if not row['is_active'] and self.count_active(user_id) >= MAX_ALERTS_PER_USER:
                conn.close()
                raise AlertLimitReached(MAX_ALERTS_PER_USER)
            new_state = (not row['is_active']) if self._is_pg else (0 if row['is_active'] else 1)
            self._exec(conn,
                "UPDATE user_alerts SET is_active = ? WHERE id = ? AND user_id = ?",
                (new_state, alert_id, user_id))
            conn.commit()
            conn.close()
            return bool(new_state)
        except AlertLimitReached:
            raise
        except Exception as e:
            logger.error(f"[ALERTS] toggle_alert({alert_id}): {e}")
            return None

    # ── Vérification & déclenchement ──────────────────────────

    def check_and_dispatch(self, rss_db_path: str, email_service, user_manager, rss_db_manager=None):
        """
        Vérifie toutes les alertes actives et envoie les emails si les conditions
        sont remplies. Appelé par le scheduler toutes les 30 minutes.

        Args:
            rss_db_path    : chemin vers instance/rss_analyzer.db (articles RSS)
            email_service  : instance de EmailService
            user_manager   : instance de UserManager (pour récupérer l'email)
            rss_db_manager : DatabaseManager PostgreSQL (prioritaire sur rss_db_path)
        """
        logger.info("[ALERTS] Vérification des alertes utilisateur...")
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "SELECT * FROM user_alerts WHERE is_active = ?",
                (1,))
            rows = self._fetchall_dicts(cur)
            conn.close()
        except Exception as e:
            logger.error(f"[ALERTS] check_and_dispatch lecture: {e}")
            return

        unverified = set()
        for row in rows:
            try:
                if self._check_one(row, rss_db_path, email_service, user_manager, rss_db_manager=rss_db_manager) == 'unverified':
                    unverified.add(row['user_id'])
            except Exception as e:
                logger.error(f"[ALERTS] check_one alert {row['id']}: {e}")
        if unverified:
            logger.info(f"[ALERTS] {len(unverified)} compte(s) abonné(s) sans adresse confirmée : aucun e-mail d'alerte envoyé")

    def _check_one(self, row, rss_db_path: str, email_service, user_manager, rss_db_manager=None):
        """Évalue une alerte et envoie l'email si conditions remplies."""
        alert_id   = row['id']
        user_id    = row['user_id']
        atype      = row['type']
        params     = json.loads(row['params_json'] or '{}')
        last_trig  = row['last_triggered']

        # Anti-spam : pas de re-déclenchement avant MIN_RETRIGGER_HOURS
        if last_trig:
            delta = datetime.utcnow() - datetime.fromisoformat(last_trig)
            if delta < timedelta(hours=MIN_RETRIGGER_HOURS):
                return

        # Vérifier que l'utilisateur a activé la réception des alertes
        prefs = self.get_mail_prefs(user_id)
        if not prefs.get('sub_alerts'):
            return

        # Récupérer l'email de l'utilisateur : une adresse non confirmée ne reçoit rien (sinon on pourrait envoyer des
        # e-mails à n'importe qui en créant un compte avec son adresse)
        user = user_manager.get_by_id(user_id)
        if not user:
            return
        if not user.email_verified:
            return 'unverified'

        triggered, report = self._evaluate(atype, params, rss_db_path, rss_db_manager=rss_db_manager)
        if not triggered:
            return

        # Envoyer l'email
        success = self._send_alert_email(email_service, user.email, atype, params, report)
        if success:
            conn = self._connect()
            self._exec(conn,
                "UPDATE user_alerts SET last_triggered = ?, notified = ? WHERE id = ?",
                (datetime.utcnow().isoformat(), True, alert_id))
            conn.commit()
            conn.close()
            logger.info(f"[ALERTS] Alerte #{alert_id} déclenchée → email {user.email}")

    def _evaluate(self, atype: str, params: dict, rss_db_path: str, rss_db_manager=None) -> tuple:
        """
        Retourne (triggered: bool, report: dict).
        report contient les données qui alimenteront l'email.
        """
        if atype == 'keyword_rss':
            return self._eval_keyword_rss(params, rss_db_path, rss_db_manager=rss_db_manager)
        if atype == 'zone_conflict':
            return self._eval_zone_conflict(params, rss_db_path, rss_db_manager=rss_db_manager)
        return False, {}

    def _rss_connect(self, rss_db_path: str, rss_db_manager=None):
        """Connexion RSS : PostgreSQL prioritaire, SQLite fallback.
        Retourne (conn, is_pg: bool).
        """
        if rss_db_manager:
            # PostgreSQL db_manager : db_path is None
            if getattr(rss_db_manager, 'db_path', 'x') is None:
                return rss_db_manager.get_connection(), True
            # db_manager avec db_path = SQLite db_manager — utiliser quand même
            try:
                return rss_db_manager.get_connection(), False
            except Exception:
                pass
        if rss_db_path and os.path.exists(rss_db_path):
            conn = sqlite3.connect(rss_db_path)
            conn.row_factory = sqlite3.Row
            return conn, False
        logger.warning("[ALERTS] _rss_connect: aucune source RSS disponible")
        return None, False

    def _rss_query(self, conn, is_pg: bool, search_term: str, since: str):
        """Exécute une requête articles RSS compatible PG et SQLite."""
        if is_pg:
            cur = conn.cursor()
            cur.execute(
                """SELECT title, link, pub_date, feed_url
                   FROM articles
                   WHERE (title ILIKE %s OR content ILIKE %s)
                     AND pub_date >= %s
                   ORDER BY pub_date DESC LIMIT 10""",
                (f'%{search_term}%', f'%{search_term}%', since)
            )
            cols = [d[0] for d in cur.description]
            rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        else:
            rows = conn.execute(
                """SELECT title, link, pub_date, feed_url
                   FROM articles
                   WHERE (title LIKE ? OR content LIKE ?)
                     AND pub_date >= ?
                   ORDER BY pub_date DESC LIMIT 10""",
                (f'%{search_term}%', f'%{search_term}%', since)
            ).fetchall()
            rows = [dict(r) for r in rows]
        return rows

    def _eval_keyword_rss(self, params: dict, rss_db_path: str, rss_db_manager=None) -> tuple:
        keyword     = params.get('keyword', '')
        min_articles = int(params.get('min_articles', 3))
        if not keyword:
            return False, {}
        try:
            since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
            conn, is_pg = self._rss_connect(rss_db_path, rss_db_manager)
            if conn is None:
                return False, {}
            rows = self._rss_query(conn, is_pg, keyword, since)
            conn.close()
            count = len(rows)
            if count >= min_articles:
                return True, {
                    'keyword': keyword, 'count': count,
                    'articles': rows[:5]
                }
        except Exception as e:
            logger.error(f"[ALERTS] eval_keyword_rss: {e}")
        return False, {}

    def _eval_zone_conflict(self, params: dict, rss_db_path: str, rss_db_manager=None) -> tuple:
        zone        = params.get('zone', '')
        min_articles = int(params.get('min_articles', 5))
        if not zone:
            return False, {}
        try:
            since = (datetime.utcnow() - timedelta(hours=24)).isoformat()
            conn, is_pg = self._rss_connect(rss_db_path, rss_db_manager)
            if conn is None:
                return False, {}
            rows = self._rss_query(conn, is_pg, zone, since)
            conn.close()
            count = len(rows)
            if count >= min_articles:
                return True, {
                    'zone': zone, 'count': count,
                    'articles': rows[:5]
                }
        except Exception as e:
            logger.error(f"[ALERTS] eval_zone_conflict: {e}")
        return False, {}

    # ── Email ──────────────────────────────────────────────────

    def _send_alert_email(self, email_service, to_email: str,
                          atype: str, params: dict, report: dict) -> bool:
        try:
            label = SUPPORTED_TYPES.get(atype, {}).get('label', atype)
            now_str = datetime.utcnow().strftime('%d/%m/%Y à %H:%M UTC')

            # Construire le corps HTML. Titres, liens et sources viennent de flux RSS tiers, le mot-clé / la zone de la
            # saisie de l'utilisateur : rien n'est inséré tel quel (HTML échappé, liens limités à http / https).
            esc = _html.escape
            articles_html = ''
            for a in report.get('articles', []):
                title = esc(str(a.get('title') or '—'))
                link  = str(a.get('link') or '')
                link  = esc(link, quote=True) if link.lower().startswith(('http://', 'https://')) else '#'
                src   = esc(str(a.get('feed_url') or ''))
                raw_date = a.get('pub_date', '')
                date = esc(str(raw_date)[:10]) if raw_date else ''
                articles_html += (
                    f'<li style="margin-bottom:6px;">'
                    f'<a href="{link}" style="color:#64b5f6;">{title}</a>'
                    f'<span style="color:#888;font-size:11px;"> — {src} {date}</span>'
                    f'</li>'
                )

            if atype == 'keyword_rss':
                detail = (f"Le mot-clé <strong>{esc(str(params.get('keyword', '')))}</strong> est apparu dans "
                          f"<strong>{int(report.get('count', 0))} articles</strong> au cours des dernières 24 h.")
            else:
                detail = (f"La zone <strong>{esc(str(params.get('zone', '')))}</strong> enregistre "
                          f"<strong>{int(report.get('count', 0))} articles</strong> au cours des dernières 24 h.")
            from Flask.utils.mailer import account_url
            account_link = account_url()

            body_html = f"""
<html><body style="font-family:sans-serif;background:#111;color:#ddd;padding:20px;">
  <div style="max-width:600px;margin:auto;background:#1a1a2e;border:1px solid #333;border-radius:8px;padding:24px;">
    <h2 style="color:#64b5f6;margin-top:0;">🔔 Alerte GEOPOL Analytics</h2>
    <p><strong>Type :</strong> {label}</p>
    <p>{detail}</p>
    <p style="color:#aaa;font-size:12px;">Déclenchée le {now_str}</p>
    {'<ul style="padding-left:18px;">' + articles_html + '</ul>' if articles_html else ''}
    <hr style="border-color:#333;margin:20px 0;">
    <p style="font-size:11px;color:#555;">
      Vous recevez cet email car vous avez configuré cette alerte sur votre compte GEOPOL Analytics.<br>
      Pour la désactiver ou ne plus recevoir d'e-mails : <a style="color:#64b5f6;" href="{account_link}">votre page Mon compte</a>.
    </p>
  </div>
</body></html>"""

            from Flask.utils.mailer import config_from_service, send_mail
            if not send_mail(config_from_service(email_service), to_email, f"🔔 Alerte GEOPOL : {label}", html=body_html):
                return False
            return True
        except Exception as e:
            logger.error(f"[ALERTS] send_alert_email → {to_email}: {e}")
            return False

    # ── Helpers ────────────────────────────────────────────────

    @staticmethod
    def _row_to_dict(row) -> dict:
        # row peut être un dict (PG via _fetchall_dicts) ou un sqlite3.Row
        if not isinstance(row, dict):
            row = dict(row)
        params = {}
        try:
            params = json.loads(row.get('params_json') or '{}')
        except Exception:
            pass
        return {
            'id':             row.get('id'),
            'user_id':        row.get('user_id'),
            'type':           row.get('type'),
            'type_label':     SUPPORTED_TYPES.get(row.get('type', ''), {}).get('label', row.get('type', '')),
            'params':         params,
            'created_at':     row.get('created_at'),
            'is_active':      bool(row.get('is_active')),
            'last_triggered': row.get('last_triggered'),
        }

    # ── Préférences email ──────────────────────────────────────

    def get_mail_prefs(self, user_id: int) -> dict:
        """Retourne les préférences d'email de l'utilisateur (crée la ligne si absente)."""
        try:
            conn = self._connect()
            cur = self._exec(conn,
                "SELECT * FROM mailing_subscriptions WHERE user_id = ?", (user_id,))
            row = self._fetchone_dict(cur)
            if not row:
                now = datetime.utcnow().isoformat()
                self._exec(conn,
                    "INSERT INTO mailing_subscriptions (user_id, sub_alerts, sub_weekly, updated_at) VALUES (?,0,0,?)",
                    (user_id, now))
                conn.commit()
                conn.close()
                return {'sub_alerts': False, 'sub_weekly': False}
            conn.close()
            return {'sub_alerts': bool(row['sub_alerts']), 'sub_weekly': bool(row['sub_weekly'])}
        except Exception as e:
            logger.error(f"[ALERTS] get_mail_prefs({user_id}): {e}")
            return {'sub_alerts': False, 'sub_weekly': False}

    def update_mail_prefs(self, user_id: int, sub_alerts: bool, sub_weekly: bool) -> bool:
        """Met à jour les préférences email (upsert)."""
        try:
            now = datetime.utcnow().isoformat()
            conn = self._connect()
            existing = conn.execute(
                "SELECT id FROM mailing_subscriptions WHERE user_id = ?", (user_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE mailing_subscriptions SET sub_alerts=?, sub_weekly=?, updated_at=? WHERE user_id=?",
                    (1 if sub_alerts else 0, 1 if sub_weekly else 0, now, user_id)
                )
            else:
                conn.execute(
                    "INSERT INTO mailing_subscriptions (user_id, sub_alerts, sub_weekly, updated_at) VALUES (?,?,?,?)",
                    (user_id, 1 if sub_alerts else 0, 1 if sub_weekly else 0, now)
                )
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"[ALERTS] update_mail_prefs({user_id}): {e}")
            return False

    def get_report_subscribers(self) -> list:
        """E-mails des abonnés au rapport quotidien : comptes actifs dont l'adresse est CONFIRMÉE (un compte créé avec
        l'adresse d'un tiers ne lui envoie rien)."""
        try:
            conn = self._connect()
            rows = conn.execute(
                """SELECT u.email FROM users u
                   INNER JOIN mailing_subscriptions ms ON ms.user_id = u.id
                   WHERE ms.sub_weekly = 1 AND u.is_active = 1 AND u.email_verified = 1"""
            ).fetchall()
            conn.close()
            return [r['email'] for r in rows]
        except Exception as e:
            logger.error(f"[ALERTS] get_report_subscribers: {e}")
            return []

    @staticmethod
    def get_supported_types() -> list:
        return [
            {'type': k, 'label': v['label'], 'description': v['description'],
             'params': list(v['params'].keys()), 'defaults': v.get('defaults', {})}
            for k, v in SUPPORTED_TYPES.items()
        ]
