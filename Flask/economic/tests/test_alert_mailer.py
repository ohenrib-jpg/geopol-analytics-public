"""
E-mail des alertes économiques : il part au COMPTE propriétaire, selon « Recevoir les alertes par email »
(MES ALERTES). Plus de destinataire administrateur unique, plus de réglage e-mail dans le module économique.
"""

import types

import pytest

pytest.importorskip('celery')          # auth_tasks importe l'application Celery

from Flask.economic.models.alert import EconomicAlert          # noqa: E402
import Flask.tasks.auth_tasks as auth_tasks                    # noqa: E402


class _Prefs:
    def __init__(self, subscribed):
        self.subscribed = subscribed

    def get_mail_prefs(self, user_id):
        return {'sub_alerts': user_id in self.subscribed, 'sub_weekly': False}


class _Users:
    def get_by_id(self, user_id):
        if user_id == 404:
            return None
        # le compte 7 n'a pas confirmé son adresse (lot 4d) ; les autres, si
        return types.SimpleNamespace(email=f'user{user_id}@example.org', email_verified=user_id != 7)


def _app(subscribed=(1,)):
    return types.SimpleNamespace(config={'alerts_service': _Prefs(set(subscribed)), 'user_manager': _Users()})


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(auth_tasks, '_send_economic_alert_email',
                        lambda svc, to, alert, value: out.append((to, alert.name, value)) or True)
    return out


def _alert(**kw):
    return EconomicAlert(id=1, name='Or', indicator_id='gold', indicator_type='commodity', condition='>',
                         threshold=4000.0, threshold_type='absolute', **kw)


def test_subscribed_owner_receives_the_mail_at_the_account_address(sent):
    notify = auth_tasks._economic_alert_mailer(_app(), email_svc=object())
    assert notify(_alert(user_id=1), 4600.0, None, 10) is True
    assert sent == [('user1@example.org', 'Or', 4600.0)]


def test_owner_who_did_not_subscribe_receives_nothing(sent):
    notify = auth_tasks._economic_alert_mailer(_app(subscribed=()), email_svc=object())
    assert notify(_alert(user_id=1), 4600.0, None, 10) is False and sent == []


def test_an_unconfirmed_address_receives_nothing(sent):
    """Créer un compte avec l'adresse d'un tiers ne doit pas lui faire envoyer d'e-mails d'alerte."""
    notify = auth_tasks._economic_alert_mailer(_app(subscribed=(7,)), email_svc=object())
    assert notify(_alert(user_id=7), 4600.0, None, 10) is False and sent == []


def test_shared_legacy_alert_never_sends_mail(sent):
    notify = auth_tasks._economic_alert_mailer(_app(), email_svc=object())
    assert notify(_alert(user_id=None), 4600.0, None, 10) is False and sent == []


def test_no_mail_without_smtp_service_or_user(sent):
    assert auth_tasks._economic_alert_mailer(_app(), email_svc=None)(_alert(user_id=1), 1.0, None, 1) is False
    assert auth_tasks._economic_alert_mailer(_app(subscribed=(404,)), email_svc=object())(_alert(user_id=404), 1.0, None, 1) is False
    assert sent == []


def test_mail_body_escapes_the_user_chosen_alert_name(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port): pass
        def starttls(self): pass
        def login(self, user, pw): pass
        def sendmail(self, frm, to, msg): captured['msg'] = msg
        def quit(self): pass

    import smtplib
    monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
    svc = types.SimpleNamespace(email='geopol@example.org', password='x', smtp_server='smtp.example.org', smtp_port=587)
    alert = _alert(user_id=1)
    alert.name = '<script>alert(1)</script>'
    assert auth_tasks._send_economic_alert_email(svc, 'user1@example.org', alert, 4600.0) is True
    import email
    msg = email.message_from_string(captured['msg'])
    html = msg.get_payload()[0].get_payload(decode=True).decode('utf-8')
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert '/account' in html and 'MES ALERTES' not in html       # chemin pour se désabonner : la page Mon compte
