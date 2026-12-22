"""
Flask/utils/mailer.py
Envoi d'e-mails : UN seul endroit pour le SMTP (audit alertes, 7 octobre 2026).

Avant : cinq fonctions refaisaient chacune leur `smtplib` (alertes de compte, alertes économiques, rapport en tâche,
rapport en fil d'exécution, formulaire de contact), avec trois copies mortes. Une seule règle d'erreur, un seul journal.

Les paramètres viennent de l'environnement du processus qui envoie (EMAIL_HOST, EMAIL_PORT, EMAIL_ADDRESS,
EMAIL_PASSWORD) : pour une tâche planifiée, c'est celui du WORKER CELERY, pas celui de gunicorn.

    cfg = mail_config()                        # None si EMAIL_ADDRESS / EMAIL_PASSWORD manquent (et le dit dans le journal)
    send_mail(cfg, 'a@b.fr', 'Sujet', html='<p>…</p>')                 → True / False
    sent, failed = send_many(cfg, [Message(to, subject, html=…), …])   → une seule connexion SMTP
"""

import logging
import os
import re
import smtplib
from email import encoders
from email.mime.application import MIMEApplication
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, NamedTuple, Optional, Tuple

logger = logging.getLogger(__name__)


class MailConfig(NamedTuple):
    host: str
    port: int
    address: str
    password: str


class Message(NamedTuple):
    to: str
    subject: str
    html: Optional[str] = None
    text: Optional[str] = None
    reply_to: Optional[str] = None
    images: Tuple = ()          # ((content_id, octets, 'png'), …) : images intégrées, référencées par src="cid:…"
    attachments: Tuple = ()     # ((nom_de_fichier, octets, 'application/pdf'), …) : pièces jointes


def mail_config(env=None) -> Optional[MailConfig]:
    """Paramètres SMTP de l'environnement ; None (avec le motif dans le journal) s'il en manque."""
    env = os.environ if env is None else env
    address = (env.get('EMAIL_ADDRESS') or '').strip()
    password = env.get('EMAIL_PASSWORD') or ''
    if not address or not password:
        logger.warning("[MAIL] EMAIL_ADDRESS / EMAIL_PASSWORD absents de l'environnement de CE processus : aucun e-mail ne partira")
        return None
    try:
        port = int(env.get('EMAIL_PORT') or 587)
    except (TypeError, ValueError):
        port = 587
    return MailConfig((env.get('EMAIL_HOST') or 'smtp.gmail.com').strip(), port, address, password)


def public_base_url() -> str:
    """Adresse publique du site (PUBLIC_BASE_URL), sans « / » final : pour les liens des e-mails, qui n'ont pas de requête."""
    return (os.environ.get('PUBLIC_BASE_URL') or 'https://geopolanalytics.fr').rstrip('/')


def account_url() -> str:
    """Page « Mon compte » : c'est là que se règlent les alertes et l'abonnement (pied de TOUS les e-mails)."""
    return public_base_url() + '/account'


def config_from_service(svc) -> Optional[MailConfig]:
    """Adapte l'ancien objet `EmailService` (email, password, smtp_server, smtp_port) ; None s'il est inutilisable."""
    if not svc:
        return None
    try:
        if not (svc.email and svc.password):
            return None
        return MailConfig(svc.smtp_server, int(svc.smtp_port), svc.email, svc.password)
    except (AttributeError, TypeError, ValueError):
        return None


def _header(value) -> str:
    """Valeur d'en-tête sans saut de ligne : un nom ou une adresse venus d'un formulaire ne peut pas injecter d'autres en-têtes."""
    return re.sub(r'[\r\n]+', ' ', str(value))


def _build(cfg: MailConfig, m: Message) -> MIMEMultipart:
    alt = MIMEMultipart('alternative')
    if m.text:
        alt.attach(MIMEText(m.text, 'plain', 'utf-8'))
    if m.html:
        alt.attach(MIMEText(m.html, 'html', 'utf-8'))
    if m.images:
        msg = MIMEMultipart('related')           # le HTML + ses images intégrées (affichées sans « charger les images »)
        msg.attach(alt)
        for cid, data, subtype in m.images:
            img = MIMEImage(data, _subtype=subtype)
            img.add_header('Content-ID', f'<{cid}>')
            img.add_header('Content-Disposition', 'inline', filename=f'{cid}.{subtype}')
            msg.attach(img)
    else:
        msg = alt
    if m.attachments:
        mixed = MIMEMultipart('mixed')           # le message (texte, HTML, images intégrées) + ses pièces jointes
        mixed.attach(msg)
        for filename, data, mimetype in m.attachments:
            main, _, sub = (mimetype or 'application/octet-stream').partition('/')
            part = MIMEApplication(data, _subtype=sub or 'octet-stream') if main == 'application' else MIMEBase(main, sub or 'octet-stream')
            if main != 'application':
                part.set_payload(data)
                encoders.encode_base64(part)
            part.add_header('Content-Disposition', 'attachment', filename=_header(filename))
            mixed.attach(part)
        msg = mixed
    msg['From'] = cfg.address
    msg['To'] = _header(m.to)
    msg['Subject'] = _header(m.subject)
    if m.reply_to:
        msg['Reply-To'] = _header(m.reply_to)
    return msg


def _connect(cfg: MailConfig):
    server = smtplib.SMTP(cfg.host, cfg.port)
    server.starttls()
    server.login(cfg.address, cfg.password)
    return server


def send_many(cfg: Optional[MailConfig], messages: List[Message]) -> Tuple[int, List[Tuple[str, str]]]:
    """Envoie les messages sur UNE connexion (reconnexion si le serveur la coupe). Renvoie (envoyés, [(destinataire, erreur)])."""
    if not messages:
        return 0, []
    if cfg is None:
        return 0, [(m.to, 'smtp_non_configure') for m in messages]
    sent, failed = 0, []
    server = None
    try:
        server = _connect(cfg)
    except Exception as e:
        logger.error(f"[MAIL] connexion SMTP impossible ({cfg.host}:{cfg.port}) : {e}")
        return 0, [(m.to, f'connexion: {e}') for m in messages]
    try:
        for m in messages:
            if not m.to:
                failed.append((m.to, 'destinataire_vide'))
                continue
            for attempt in (1, 2):
                try:
                    server.sendmail(cfg.address, m.to, _build(cfg, m).as_string())
                    sent += 1
                    break
                except smtplib.SMTPServerDisconnected as e:
                    if attempt == 2:
                        failed.append((m.to, str(e)))
                        logger.error(f"[MAIL] envoi → {m.to} : {e}")
                        break
                    try:
                        server = _connect(cfg)
                    except Exception as e2:
                        failed.append((m.to, f'reconnexion: {e2}'))
                        logger.error(f"[MAIL] reconnexion SMTP impossible : {e2}")
                        break
                except Exception as e:
                    failed.append((m.to, str(e)))
                    logger.error(f"[MAIL] envoi → {m.to} : {e}")
                    break
    finally:
        try:
            server.quit()
        except Exception:
            pass
    return sent, failed


def send_mail(cfg: Optional[MailConfig], to: str, subject: str, html: Optional[str] = None,
              text: Optional[str] = None, reply_to: Optional[str] = None) -> bool:
    """Un seul message. True si parti."""
    sent, _ = send_many(cfg, [Message(to, subject, html, text, reply_to)])
    return sent == 1
