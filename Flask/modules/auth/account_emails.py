"""
Flask/modules/auth/account_emails.py
Textes des e-mails de sécurité du compte (réinitialisation, confirmation et changement d'adresse, mot de passe modifié).

Français et anglais ; toute autre langue reçoit l'anglais (la langue de l'interface est choisie dans le navigateur, le
serveur ne la connaît que par le champ `lang` de la demande). Tout ce qui vient de l'utilisateur est échappé.
"""

import html as _html
from typing import Optional, Tuple

DURATIONS = {'reset': ('1 heure', '1 hour'), 'verify': ('48 heures', '48 hours'), 'change': ('24 heures', '24 hours')}


def normalize_lang(lang) -> str:
    """'fr' pour le français (ou langue absente : l'interface d'origine), sinon 'en'."""
    code = str(lang or 'fr').strip().lower()[:2]
    return 'fr' if code in ('fr', '') else 'en'


def mask_email(email: str) -> str:
    """j***@exemple.fr : l'ancienne adresse reçoit l'avis de changement sans voir la nouvelle en clair."""
    local, _, domain = str(email).partition('@')
    return (local[:1] + '***' if local else '***') + ('@' + domain if domain else '')


def _wrap(title: str, paragraphs, link: Optional[str], button: Optional[str], footer: str) -> str:
    esc = _html.escape
    body = ''.join(f'<p style="font-size:14px;line-height:1.6;">{p}</p>' for p in paragraphs)
    cta = (f'<p style="margin:22px 0;"><a href="{esc(link, quote=True)}" style="background:#0f766e;color:#fff;text-decoration:none;'
           f'padding:11px 20px;border-radius:6px;font-weight:600;">{esc(button)}</a></p>'
           f'<p style="font-size:11px;color:#8a8aa0;word-break:break-all;">{esc(link)}</p>') if link else ''
    return ('<html><body style="font-family:sans-serif;background:#111;color:#ddd;padding:20px;">'
            '<div style="max-width:560px;margin:auto;background:#1a1a2e;border:1px solid #333;border-radius:8px;padding:24px;">'
            f'<h2 style="color:#64b5f6;margin-top:0;">{esc(title)}</h2>{body}{cta}'
            f'<hr style="border-color:#333;margin:22px 0;"><p style="font-size:11px;color:#777;">{footer}</p>'
            '</div></body></html>')


def render(kind: str, lang=None, link: Optional[str] = None, new_email: Optional[str] = None) -> Tuple[str, str, str]:
    """(objet, html, texte) de l'e-mail `kind` : reset | verify | change | changed_notice | password_changed."""
    fr = normalize_lang(lang) == 'fr'
    esc = _html.escape
    idx = 0 if fr else 1
    footer = ("GEOPOL Analytics — message automatique, merci de ne pas y répondre. Contact : contact@geopolanalytics.fr"
              if fr else "GEOPOL Analytics — automatic message, please do not reply. Contact: contact@geopolanalytics.fr")

    if kind == 'reset':
        dur = DURATIONS['reset'][idx]
        subject = 'GEOPOL — Réinitialisation de votre mot de passe' if fr else 'GEOPOL — Reset your password'
        paras = (["Vous (ou quelqu'un d'autre) avez demandé la réinitialisation du mot de passe de votre compte GEOPOL Analytics.",
                  f"Ce lien est valable <strong>{dur}</strong> et ne peut servir qu'<strong>une seule fois</strong>.",
                  "Si vous n'êtes pas à l'origine de cette demande, ignorez ce message : votre mot de passe reste inchangé."]
                 if fr else
                 ["You (or someone else) asked to reset the password of your GEOPOL Analytics account.",
                  f"This link is valid for <strong>{dur}</strong> and can be used <strong>once</strong>.",
                  "If you did not make this request, ignore this message: your password stays unchanged."])
        button = 'Choisir un nouveau mot de passe' if fr else 'Choose a new password'
        text = (f"{'Réinitialisation du mot de passe' if fr else 'Password reset'} — {link}\n"
                + (f"Valable {dur}, usage unique. Si vous n'avez rien demandé, ignorez ce message." if fr
                   else f"Valid for {dur}, single use. If you did not ask for this, ignore this message."))
        return subject, _wrap(subject.split('— ', 1)[1], paras, link, button, footer), text

    if kind == 'verify':
        dur = DURATIONS['verify'][idx]
        subject = 'GEOPOL — Confirmez votre adresse e-mail' if fr else 'GEOPOL — Confirm your e-mail address'
        paras = (["Confirmez votre adresse pour recevoir vos alertes et le rapport quotidien de veille. Sans cette confirmation, "
                  "aucun e-mail d'alerte ne vous est envoyé.",
                  f"Ce lien est valable <strong>{dur}</strong>. Si vous n'avez pas créé de compte GEOPOL Analytics, ignorez ce message."]
                 if fr else
                 ["Confirm your address to receive your alerts and the daily watch report. Without this confirmation, "
                  "no alert e-mail is sent to you.",
                  f"This link is valid for <strong>{dur}</strong>. If you did not create a GEOPOL Analytics account, ignore this message."])
        button = 'Confirmer mon adresse' if fr else 'Confirm my address'
        text = (f"{'Confirmez votre adresse' if fr else 'Confirm your address'} : {link}\n"
                + (f"Valable {dur}." if fr else f"Valid for {dur}."))
        return subject, _wrap(subject.split('— ', 1)[1], paras, link, button, footer), text

    if kind == 'change':
        dur = DURATIONS['change'][idx]
        subject = 'GEOPOL — Confirmez votre nouvelle adresse e-mail' if fr else 'GEOPOL — Confirm your new e-mail address'
        paras = (["Vous avez demandé que cette adresse devienne celle de votre compte GEOPOL Analytics. Confirmez-la pour valider le changement.",
                  f"Ce lien est valable <strong>{dur}</strong>. Si vous n'êtes pas à l'origine de cette demande, ignorez ce message : rien ne change."]
                 if fr else
                 ["You asked for this address to become the one on your GEOPOL Analytics account. Confirm it to validate the change.",
                  f"This link is valid for <strong>{dur}</strong>. If you did not make this request, ignore this message: nothing changes."])
        button = 'Confirmer cette adresse' if fr else 'Confirm this address'
        text = (f"{'Confirmez la nouvelle adresse' if fr else 'Confirm the new address'} : {link}")
        return subject, _wrap(subject.split('— ', 1)[1], paras, link, button, footer), text

    if kind == 'changed_notice':
        masked = esc(mask_email(new_email or ''))
        subject = "GEOPOL — L'adresse de votre compte a été modifiée" if fr else 'GEOPOL — Your account e-mail address was changed'
        paras = ([f"L'adresse e-mail de votre compte GEOPOL Analytics vient d'être remplacée par <strong>{masked}</strong>.",
                  "Si vous n'êtes pas à l'origine de ce changement, écrivez-nous sans attendre : contact@geopolanalytics.fr."]
                 if fr else
                 [f"The e-mail address of your GEOPOL Analytics account was just replaced by <strong>{masked}</strong>.",
                  "If you did not make this change, write to us right away: contact@geopolanalytics.fr."])
        text = (f"L'adresse de votre compte est maintenant {mask_email(new_email or '')}. Pas vous ? contact@geopolanalytics.fr" if fr
                else f"Your account address is now {mask_email(new_email or '')}. Not you? contact@geopolanalytics.fr")
        return subject, _wrap(subject.split('— ', 1)[1], paras, None, None, footer), text

    if kind == 'password_changed':
        subject = 'GEOPOL — Votre mot de passe a été modifié' if fr else 'GEOPOL — Your password was changed'
        paras = (["Le mot de passe de votre compte GEOPOL Analytics vient d'être modifié ; les autres appareils ont été déconnectés.",
                  "Si vous n'êtes pas à l'origine de ce changement, réinitialisez votre mot de passe immédiatement (lien « Mot de passe oublié » "
                  "de la fenêtre de connexion) et écrivez-nous : contact@geopolanalytics.fr."]
                 if fr else
                 ["The password of your GEOPOL Analytics account was just changed; other devices have been signed out.",
                  "If you did not make this change, reset your password immediately (“Forgot password” link in the sign-in window) "
                  "and write to us: contact@geopolanalytics.fr."])
        text = ("Votre mot de passe vient d'être modifié. Pas vous ? Réinitialisez-le et écrivez à contact@geopolanalytics.fr." if fr
                else "Your password was just changed. Not you? Reset it and write to contact@geopolanalytics.fr.")
        return subject, _wrap(subject.split('— ', 1)[1], paras, None, None, footer), text

    raise ValueError(f'e-mail inconnu : {kind!r}')
