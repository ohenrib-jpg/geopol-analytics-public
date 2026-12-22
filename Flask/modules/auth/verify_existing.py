"""
Flask/modules/auth/verify_existing.py
Envoi UNIQUE du lien de confirmation aux comptes existants (lot 4d, 7 octobre 2026).

Depuis le lot 4d, une adresse non confirmée ne reçoit ni alerte ni rapport quotidien (sinon un compte créé avec l'adresse d'un
tiers pourrait lui faire envoyer des e-mails). Les comptes créés AVANT ce lot n'ont jamais confirmé leur adresse : sans ce
message, leurs abonnés cesseraient de recevoir leurs envois sans comprendre pourquoi.

    cd /var/www/geopol && .venv/bin/python -m Flask.modules.auth.verify_existing            # liste, n'envoie RIEN
    cd /var/www/geopol && .venv/bin/python -m Flask.modules.auth.verify_existing --send     # envoie (abonnés seulement)
    ...                                              --send --all                          # envoie à TOUS les comptes non confirmés

Par défaut seuls les comptes qui ont au moins un abonnement e-mail actif (alertes ou rapport quotidien) sont concernés.
Les variables viennent du fichier `.env` de l'application, chargé EXACTEMENT comme le fait le site au démarrage
(`Flask/app_factory.py` : python-dotenv, sans écraser l'environnement) : rien à charger à la main dans le shell.
L'envoi est refusé si FLASK_SECRET_KEY reste introuvable : les jetons signés ici ne seraient pas reconnus par le serveur web
(qui, sans clé définie, en tire une au hasard à chaque démarrage).
"""

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Dict, List

from . import account_emails, tokens

logger = logging.getLogger(__name__)


def pending_accounts(user_manager, only_subscribed: bool = True) -> List[Dict]:
    """Comptes actifs dont l'adresse n'est pas confirmée (et, par défaut, abonnés à au moins un envoi par e-mail)."""
    sql = ("SELECT u.id, u.email FROM users u WHERE u.is_active = 1 AND COALESCE(u.email_verified, 0) = 0")
    if only_subscribed:
        sql += (" AND EXISTS (SELECT 1 FROM mailing_subscriptions ms WHERE ms.user_id = u.id "
                "AND (ms.sub_alerts = 1 OR ms.sub_weekly = 1))")
    sql += " ORDER BY u.id"
    conn = user_manager._connect()
    try:
        rows = conn.execute(sql).fetchall()
    finally:
        conn.close()
    return [{'id': r['id'], 'email': r['email']} for r in rows]


def run(user_manager, secret, base_url: str, cfg, send: bool = False, only_subscribed: bool = True, lang: str = 'fr') -> Dict:
    """Liste (send=False) ou envoie (send=True) le lien de confirmation. Renvoie {'pending', 'sent', 'failed', 'sent_to'}."""
    from Flask.utils import mailer
    accounts = pending_accounts(user_manager, only_subscribed)
    out = {'pending': len(accounts), 'sent': 0, 'failed': [], 'dry_run': not send, 'emails': [a['email'] for a in accounts]}
    if not send or not accounts:
        return out
    messages = []
    for a in accounts:
        token = tokens.sign(secret, 'verify-email', {'u': a['id'], 'e': a['email'].lower()})
        link = f"{base_url.rstrip('/')}/confirm-email?token={token}"
        subject, html, text = account_emails.render('verify', lang, link=link)
        messages.append(mailer.Message(a['email'], subject, html=html, text=text))
    sent, failed = mailer.send_many(cfg, messages)
    out['sent'], out['failed'] = sent, failed
    return out


def _load_env() -> None:
    """Charge `<racine du projet>/.env` sans écraser l'environnement : même règle que Flask/app_factory.py (c'est de là que le
    site tient FLASK_SECRET_KEY, EMAIL_ADDRESS…, qui n'apparaissent donc PAS dans l'environnement initial du processus gunicorn)."""
    path = Path(__file__).resolve().parents[3] / '.env'
    if path.is_file():
        try:
            from dotenv import load_dotenv
            load_dotenv(str(path), override=False)
        except ImportError:
            pass


def _load_app():
    from Flask.tasks.scheduled_tasks import _get_app         # même application que celle des workers
    return _get_app()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Envoie une fois le lien de confirmation d'adresse aux comptes existants.")
    ap.add_argument('--send', action='store_true', help="envoie réellement les e-mails (sans cette option : liste seulement)")
    ap.add_argument('--all', action='store_true', help="tous les comptes non confirmés, pas seulement les abonnés à un envoi par e-mail")
    ap.add_argument('--lang', default='fr', help="langue des messages (fr ou en)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    _load_env()

    if args.send and not os.getenv('FLASK_SECRET_KEY'):
        print("REFUSÉ : FLASK_SECRET_KEY est introuvable (ni dans l'environnement, ni dans le fichier .env de l'application). "
              "Sans clé définie, le site en tire une au hasard à chaque démarrage : les liens signés ici ne seraient pas reconnus. "
              "Ajoutez FLASK_SECRET_KEY=<64 caractères hexadécimaux> au .env, redémarrez gunicorn ET les workers Celery, puis relancez.")
        return 2

    from Flask.utils import mailer
    app = _load_app()
    with app.app_context():
        um = app.config['user_manager']
        cfg = mailer.mail_config() if args.send else None
        if args.send and cfg is None:
            print("REFUSÉ : EMAIL_ADDRESS / EMAIL_PASSWORD absents de l'environnement de ce processus.")
            return 2
        result = run(um, app.secret_key, mailer.public_base_url(), cfg, send=args.send, only_subscribed=not args.all, lang=args.lang)
    print(f"{result['pending']} compte(s) actif(s) sans adresse confirmée"
          + ('' if args.all else ' et abonné(s) à au moins un envoi par e-mail') + '.')
    if result['dry_run']:
        for e in result['emails']:
            print('  -', account_emails.mask_email(e))
        print("Rien n'a été envoyé. Pour envoyer : relancer avec --send.")
        return 0
    print(f"{result['sent']} message(s) envoyé(s), {len(result['failed'])} échec(s).")
    for to, err in result['failed']:
        print('  échec :', account_emails.mask_email(to), '-', err)
    return 0 if not result['failed'] else 1


if __name__ == '__main__':
    sys.exit(main())
