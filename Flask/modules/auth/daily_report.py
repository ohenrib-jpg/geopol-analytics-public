"""
Flask/modules/auth/daily_report.py
Rapport quotidien par e-mail : le rapport « Économique et stratégique » du tableau de bord, envoyé tel quel.

Avant (audit alertes, 7 octobre 2026) : la tâche Celery (et le fil d'exécution équivalent) fabriquait un rapport PROPRE
à l'envoi (appel à l'IA distante, articles des 24 h) et n'a jamais pu partir : clé de configuration en minuscules,
`sub.get('email')` sur des chaînes. Les cases « Recevoir les rapports automatiques » n'ont donc rien produit.

Maintenant : aucune génération à l'envoi. Les rapports de /dashboard sont déjà produits par Celery (beat
`ia-report-eco-strategique`, 07 h 30 / 11 h 30 / 15 h 30 / 19 h 30 UTC en anglais, et `…-fr` à 8 h / 12 h / 16 h / 20 h) et
rangés dans `instance/reports/latest_economique-strategique[_fr].json`. L'e-mail envoie le dernier, UNE seule lecture pour
tous les abonnés : le coût ne dépend pas de leur nombre.

  - version française si elle est récente, sinon anglaise ; un rapport plus vieux que 30 h n'est PAS envoyé
    (mieux vaut ne rien envoyer qu'un rapport périmé présenté comme du jour) ;
  - une seule fois par jour (verrou fourni par l'appelant : Redis en tâche Celery) ;
  - les graphiques du rapport (images PNG codées dans la page) deviennent des images intégrées à l'e-mail ;
  - le PDF du rapport (préparé par le worker de génération, cache `instance/reports/pdf/`) est joint à l'e-mail quand il existe ;
  - le rapport est un document « papier » autonome (report_theme) : sa feuille de style est mise en ligne (les clients de
    messagerie ignorent var() et souvent <style>) et le logo du site est joint à l'e-mail. Un rapport enregistré avant ce
    format (fond sombre) garde l'ancien cadre sombre : il resterait illisible sur un cadre clair.
"""

import base64
import html as _html
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from Flask.utils import mailer

logger = logging.getLogger(__name__)

DOMAIN = 'economique-strategique'
MAX_AGE_HOURS = 30
BASE_URL = mailer.public_base_url()

# status renvoyés par send_daily_report
SENT, NO_SUBSCRIBERS, NO_REPORT, ALREADY_SENT, NO_SMTP, FAILED = (
    'sent', 'no_subscribers', 'no_report', 'already_sent', 'no_smtp', 'failed')


def reports_dir() -> Path:
    """Même dossier que le tableau de bord (route /api/ia/last-report) et la tâche des instantanés."""
    env = os.environ.get('REPORTS_DIR')
    return Path(env) if env else Path(__file__).resolve().parents[3] / 'instance' / 'reports'


def _read(path: Path) -> Optional[dict]:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _age_hours(data: dict, path: Path, now: datetime) -> float:
    """Âge du rapport : `generated_at` (heure locale du worker, sans fuseau) ; à défaut, la date du fichier."""
    raw = str(data.get('generated_at') or '')
    try:
        generated = datetime.fromisoformat(raw.replace('Z', '+00:00')).replace(tzinfo=None)
    except ValueError:
        try:
            generated = datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            return float('inf')
    return (now - generated).total_seconds() / 3600.0


def pick_report(directory=None, now: Optional[datetime] = None, max_age_hours: float = MAX_AGE_HOURS) -> Optional[dict]:
    """Dernier rapport utilisable : français récent, sinon anglais récent, sinon None (jamais un rapport périmé)."""
    directory = Path(directory) if directory else reports_dir()
    now = now or datetime.now()
    for lang, name in (('fr', f'latest_{DOMAIN}_fr.json'), ('en', f'latest_{DOMAIN}.json')):
        path = directory / name
        data = _read(path)
        if not data:
            continue
        body = data.get('html_content') or data.get('html') or ''
        age = _age_hours(data, path, now)
        if body and age <= max_age_hours:
            return {'html': body, 'lang': lang, 'generated_at': str(data.get('generated_at') or ''),
                    'model': str(data.get('model') or ''), 'age_hours': round(age, 1),
                    'archive_id': data.get('archive_id')}
    return None


_STATIC_IMG = re.compile(r'<img\b([^>]*?)\bsrc=(["\'])(/static/[^"\']+\.(?:png|jpe?g|gif))\2([^>]*)>', re.I)
_DATA_IMG = re.compile(r'<img\b([^>]*?)\bsrc=(["\'])data:image/(png|jpeg|jpg|gif);base64,([^"\']*)\2([^>]*)>', re.I)
_SCRIPT = re.compile(r'<script\b[\s\S]*?</script>', re.I)


def _static_file(path: str) -> Optional[Path]:
    root = Path(__file__).resolve().parents[3] / 'static'
    candidate = (root / path[len('/static/'):]).resolve()
    return candidate if root in candidate.parents and candidate.is_file() else None


def prepare_html(report_html: str) -> Tuple[str, Tuple]:
    """Adapte le HTML du rapport à un e-mail : scripts retirés ; feuille de style mise en ligne (documents au format
    `gp-report`) ; images PNG intégrées (src="cid:…") au lieu de data: ; images du site (/static/…) jointes."""
    html = _SCRIPT.sub('', report_html or '')
    if 'class="gp-report"' in html:
        from Flask.services import report_theme
        html = report_theme.inline_for_email(html)               # chemins /static/… laissés relatifs : joints plus bas
    images: List[Tuple[str, bytes, str]] = []

    def repl(m):
        subtype = 'jpeg' if m.group(3).lower() in ('jpg', 'jpeg') else m.group(3).lower()
        try:
            data = base64.b64decode(re.sub(r'\s+', '', m.group(4)), validate=True)
        except (ValueError, TypeError):
            return ''                                              # image illisible : on la retire plutôt que d'envoyer du bruit
        cid = f'rapport{len(images) + 1}@geopol'
        images.append((cid, data, subtype))
        return f'<img{m.group(1)}src="cid:{cid}"{m.group(5)}>'

    html = _DATA_IMG.sub(repl, html)

    def static_repl(m):
        path = m.group(3)
        file = _static_file(path)
        if file is None:
            return m.group(0)
        subtype = 'jpeg' if file.suffix.lower() in ('.jpg', '.jpeg') else file.suffix.lower().lstrip('.')
        cid = f'rapport{len(images) + 1}@geopol'
        images.append((cid, file.read_bytes(), subtype))
        return f'<img{m.group(1)}src="cid:{cid}"{m.group(4)}>'

    html = _STATIC_IMG.sub(static_repl, html)
    # image du site introuvable sur le disque : adresse absolue plutôt qu'un lien cassé
    html = re.sub(r'(<img\b[^>]*?\bsrc=["\'])(/static/)', lambda m: m.group(1) + BASE_URL.rstrip('/') + m.group(2), html)
    return html, tuple(images)


def render(report: dict, today: Optional[datetime] = None) -> Tuple[str, str, str, Tuple]:
    """(sujet, html, texte, images) de l'e-mail pour ce rapport."""
    today = today or datetime.now()
    date_str = today.strftime('%d/%m/%Y')
    modern = 'class="gp-report"' in (report['html'] or '')
    body, images = prepare_html(report['html'])
    note = '' if report['lang'] == 'fr' else ' <em>(version anglaise : la version française n\'est pas à jour)</em>'
    meta = _html.escape(f"Généré le {report['generated_at'][:16].replace('T', ' ')}"
                        + (f" · modèle {report['model']}" if report['model'] else ''))
    if modern:
        frame, card, title_color, link_color, muted = ('background:#eef2f7;color:#14213d', 'background:#ffffff;border:1px solid #d9e0ea;border-radius:8px',
                                                       '#0b1f4d', '#0a57b0', '#5f6c7d')
        heading = ''                                                 # la couverture du rapport porte déjà le titre
    else:
        frame, card, title_color, link_color, muted = ('background:#111;color:#ddd', 'background:#1a1a2e;border:1px solid #333;border-radius:8px',
                                                       '#64b5f6', '#64b5f6', '#888')
        heading = f'<h2 style="color:{title_color};margin-top:0;">📊 Rapport Économique &amp; Stratégique — {date_str}</h2>'
    html = (
        f'<html><body style="font-family:sans-serif;{frame};padding:20px;">'
        f'<div style="max-width:{"920px" if modern else "800px"};margin:auto;{card};padding:{"8px" if modern else "24px"};">'
        f'{heading}'
        f'<p style="color:{muted};font-size:12px;margin:{"6px 12px" if modern else "-8px 0 0"};">{meta}{note}</p>'
        + body +
        f'<hr style="border:0;border-top:1px solid {"#d9e0ea" if modern else "#333"};margin:24px 12px;">'
        f'<p style="font-size:12px;margin:6px 12px;"><a style="color:{link_color};" href="{BASE_URL}/dashboard">Voir le tableau de bord en ligne</a></p>'
        f'<p style="font-size:11px;color:{muted};margin:6px 12px;">Vous recevez ce rapport quotidien car vous avez coché « Recevoir le rapport '
        'quotidien » sur votre compte GEOPOL Analytics (le même rapport est envoyé à tous les abonnés). '
        f'Pour ne plus le recevoir : décochez cette option sur <a style="color:{link_color};" href="{mailer.account_url()}">votre page Mon compte</a>.</p>'
        '</div></body></html>')
    text = (f"GEOPOL — Rapport Économique & Stratégique du {date_str}\n\n"
            f"Ce rapport est en HTML : ouvrez-le dans un client e-mail qui affiche le HTML, ou en ligne : {BASE_URL}/dashboard\n\n"
            f"Pour ne plus le recevoir : décochez « Recevoir le rapport quotidien » sur votre page Mon compte : {mailer.account_url()}")
    subject = f"GEOPOL — Rapport Économique & Stratégique du {date_str}"
    return subject, html, text, images


def pdf_attachment(report: dict, cache_dir=None) -> Tuple:
    """((nom, octets, 'application/pdf'),) si le PDF du rapport est déjà préparé (cache du worker de génération), sinon ().
    Aucun rendu à l'envoi : l'e-mail ne dépend ni de WeasyPrint ni du temps de rendu."""
    if not report.get('archive_id'):
        return ()
    try:
        from Flask.services import report_pdf
        data = report_pdf.cached(report['archive_id'], cache_dir)
        if not data:
            return ()
        name = report_pdf.filename({'domain': DOMAIN, 'lang': report['lang'], 'generated_at': report.get('generated_at')})
        return ((name, data, 'application/pdf'),)
    except Exception as e:
        logger.debug("[REPORT] pièce jointe PDF ignorée : %s", e)
        return ()


def send_daily_report(subscribers: List[str], cfg, *, directory=None, now: Optional[datetime] = None,
                      claim: Optional[Callable[[str], bool]] = None,
                      release: Optional[Callable[[str], None]] = None,
                      send_many: Callable = mailer.send_many) -> Dict:
    """Envoie le rapport du jour. `claim(date)` pose le verrou « déjà envoyé aujourd'hui » (False = déjà pris) ;
    `release(date)` le rend si rien n'a pu partir (pour qu'un nouvel essai soit possible)."""
    now = now or datetime.now()
    emails = [e for e in dict.fromkeys(str(s).strip() for s in subscribers if s) if '@' in e]   # sans doublon ni valeur vide
    if not emails:
        return {'status': NO_SUBSCRIBERS, 'sent': 0, 'subscribers': 0}
    if cfg is None:
        return {'status': NO_SMTP, 'sent': 0, 'subscribers': len(emails)}
    report = pick_report(directory, now)
    if report is None:
        logger.warning(f"[REPORT] aucun rapport « {DOMAIN} » de moins de {MAX_AGE_HOURS} h dans {directory or reports_dir()} : "
                       "rien n'est envoyé (génération Celery en panne ?)")
        return {'status': NO_REPORT, 'sent': 0, 'subscribers': len(emails)}
    day = now.strftime('%Y-%m-%d')
    if claim is not None and not claim(day):
        return {'status': ALREADY_SENT, 'sent': 0, 'subscribers': len(emails)}
    subject, html, text, images = render(report, now)
    attachments = pdf_attachment(report)
    sent, failed = send_many(cfg, [mailer.Message(e, subject, html=html, text=text, images=images, attachments=attachments)
                                   for e in emails])
    if sent == 0 and release is not None:
        release(day)
    status = SENT if sent else FAILED
    logger.info(f"[REPORT] rapport {report['lang']} du {report['generated_at'][:16]} envoyé à {sent}/{len(emails)} abonné(s)"
                + (f", {len(failed)} échec(s)" if failed else ''))
    return {'status': status, 'sent': sent, 'subscribers': len(emails), 'failed': len(failed),
            'lang': report['lang'], 'generated_at': report['generated_at']}
