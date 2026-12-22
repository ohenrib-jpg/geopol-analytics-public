"""
Expéditeur unique et rapport quotidien commun (audit alertes, 7 octobre 2026).

Avant : le rapport automatique (`sub_weekly`) ne pouvait pas partir (clé `report_generator` en minuscules alors que l'app
pose `REPORT_GENERATOR`, `sub.get('email')` sur des chaînes) et chaque envoi aurait appelé l'IA ; cinq fonctions refaisaient
leur propre `smtplib`. Maintenant : un seul expéditeur (Flask/utils/mailer.py) et l'envoi du dernier rapport « Économique et
stratégique » du tableau de bord, lu une fois pour tous les abonnés.
"""

import base64
import email
import json
import os
import pathlib
import smtplib
from datetime import datetime, timedelta

import pytest

from Flask.modules.auth import daily_report as dr
from Flask.utils import mailer

REPO = pathlib.Path(__file__).resolve().parents[4]
NOW = datetime(2026, 10, 7, 8, 30)
CFG = mailer.MailConfig('smtp.example.org', 587, 'geopol@example.org', 'pw')
PNG = base64.b64encode(b'\x89PNG\r\n\x1a\nfake').decode()


# ── Expéditeur ──────────────────────────────────────────────────────────────

class FakeSMTP:
    instances = []

    def __init__(self, host, port):
        self.host, self.port, self.sent, self.quit_called = host, port, [], False
        self.fail_for = set()
        self.disconnect_next = False
        FakeSMTP.instances.append(self)

    def starttls(self): pass
    def login(self, user, pw): self.user = user

    def sendmail(self, frm, to, raw):
        if self.disconnect_next:
            self.disconnect_next = False
            raise smtplib.SMTPServerDisconnected('connexion coupée')
        if to in self.fail_for:
            raise smtplib.SMTPRecipientsRefused({to: (550, b'refus')})
        self.sent.append((frm, to, raw))

    def quit(self): self.quit_called = True


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(smtplib, 'SMTP', FakeSMTP)
    return FakeSMTP


def test_mail_config_reads_the_environment_and_says_when_it_is_missing(caplog):
    assert mailer.mail_config({}) is None
    assert 'EMAIL_ADDRESS' in caplog.text                              # le motif est dans le journal du worker
    cfg = mailer.mail_config({'EMAIL_ADDRESS': 'a@b.fr', 'EMAIL_PASSWORD': 'x'})
    assert (cfg.host, cfg.port) == ('smtp.gmail.com', 587)
    assert mailer.mail_config({'EMAIL_ADDRESS': 'a@b.fr', 'EMAIL_PASSWORD': 'x', 'EMAIL_PORT': 'abc'}).port == 587
    assert mailer.mail_config({'EMAIL_ADDRESS': 'a@b.fr', 'EMAIL_PASSWORD': 'x', 'EMAIL_HOST': 'h', 'EMAIL_PORT': '2525'}) \
        == mailer.MailConfig('h', 2525, 'a@b.fr', 'x')


def test_many_messages_share_one_connection_and_one_failure_does_not_stop_the_others(smtp):
    def fail_second(cfg):
        pass
    msgs = [mailer.Message(f'u{i}@x.fr', 'S', html='<p>x</p>') for i in range(5)]
    srv_hook = {}
    orig = FakeSMTP.__init__

    def init(self, h, p):
        orig(self, h, p)
        self.fail_for = {'u2@x.fr'}
    FakeSMTP.__init__ = init
    try:
        sent, failed = mailer.send_many(CFG, msgs)
    finally:
        FakeSMTP.__init__ = orig
    assert sent == 4 and [f[0] for f in failed] == ['u2@x.fr']
    assert len(FakeSMTP.instances) == 1 and FakeSMTP.instances[0].quit_called      # UNE connexion pour 5 messages


def test_a_dropped_connection_is_reopened_once(smtp):
    sent, failed = None, None
    orig = FakeSMTP.__init__

    def init(self, h, p):
        orig(self, h, p)
        self.disconnect_next = len(FakeSMTP.instances) == 1                       # la 1re connexion se coupe au 1er envoi
    FakeSMTP.__init__ = init
    try:
        sent, failed = mailer.send_many(CFG, [mailer.Message('a@x.fr', 'S', text='t'), mailer.Message('b@x.fr', 'S', text='t')])
    finally:
        FakeSMTP.__init__ = orig
    assert sent == 2 and failed == [] and len(FakeSMTP.instances) == 2


def test_no_config_or_unreachable_server_reports_every_recipient_as_failed(monkeypatch):
    assert mailer.send_many(None, [mailer.Message('a@x.fr', 'S')]) == (0, [('a@x.fr', 'smtp_non_configure')])
    assert mailer.send_mail(None, 'a@x.fr', 'S', html='x') is False

    def boom(h, p):
        raise OSError('réseau')
    monkeypatch.setattr(smtplib, 'SMTP', boom)
    sent, failed = mailer.send_many(CFG, [mailer.Message('a@x.fr', 'S'), mailer.Message('b@x.fr', 'S')])
    assert sent == 0 and len(failed) == 2 and 'réseau' in failed[0][1]


def test_a_visitor_supplied_name_cannot_inject_mail_headers(smtp):
    mailer.send_mail(CFG, 'admin@x.fr', 'Contact — Bob\nBcc: espion@evil.example', text='t', reply_to='b@x.fr\r\nBcc: x@evil.example')
    raw = FakeSMTP.instances[0].sent[0][2]
    msg = email.message_from_string(raw)
    assert msg['Bcc'] is None and 'Bcc' not in dict(msg.items())
    from email.header import decode_header, make_header
    subject = str(make_header(decode_header(msg['Subject'])))                          # l'en-tête est codé (« — » non ASCII)
    assert subject.startswith('Contact') and '\n' not in subject and 'Bcc:' in subject   # le texte reste, mais comme TEXTE du sujet
    assert msg['Reply-To'].startswith('b@x.fr') and '\n' not in msg['Reply-To']


def test_inline_images_are_attached_with_a_content_id(smtp):
    mailer.send_mail(CFG, 'a@x.fr', 'S', html='<img src="cid:g1@geopol">') if False else None
    mailer.send_many(CFG, [mailer.Message('a@x.fr', 'S', html='<img src="cid:g1@geopol">', images=(('g1@geopol', b'\x89PNGdata', 'png'),))])
    msg = email.message_from_string(FakeSMTP.instances[0].sent[0][2])
    assert msg.get_content_type() == 'multipart/related'
    parts = msg.get_payload()
    assert parts[0].get_content_type() == 'multipart/alternative'
    assert parts[1].get_content_type() == 'image/png' and parts[1]['Content-ID'] == '<g1@geopol>'


def test_old_email_service_objects_are_still_accepted():
    import types
    svc = types.SimpleNamespace(email='a@b.fr', password='x', smtp_server='h', smtp_port='2525')
    assert mailer.config_from_service(svc) == mailer.MailConfig('h', 2525, 'a@b.fr', 'x')
    assert mailer.config_from_service(None) is None
    assert mailer.config_from_service(types.SimpleNamespace(email='', password='x', smtp_server='h', smtp_port=1)) is None
    assert mailer.config_from_service(object()) is None


# ── Choix du rapport ────────────────────────────────────────────────────────

def _write(directory, name, html='<p>Rapport</p>', age_hours=2.0, **extra):
    data = {'html_content': html, 'generated_at': (NOW - timedelta(hours=age_hours)).isoformat(), 'model': 'm', 'lang': 'x'}
    data.update(extra)
    (directory / name).write_text(json.dumps(data), encoding='utf-8')


def test_the_french_report_is_preferred_when_recent(tmp_path):
    _write(tmp_path, 'latest_economique-strategique.json', '<p>EN</p>', age_hours=1)
    _write(tmp_path, 'latest_economique-strategique_fr.json', '<p>FR</p>', age_hours=5)
    r = dr.pick_report(tmp_path, NOW)
    assert r['lang'] == 'fr' and r['html'] == '<p>FR</p>' and r['age_hours'] == 5.0


def test_a_stale_french_report_falls_back_to_the_recent_english_one(tmp_path):
    _write(tmp_path, 'latest_economique-strategique.json', '<p>EN</p>', age_hours=3)
    _write(tmp_path, 'latest_economique-strategique_fr.json', '<p>FR</p>', age_hours=40)
    assert dr.pick_report(tmp_path, NOW)['lang'] == 'en'


def test_nothing_is_sent_from_a_stale_missing_or_unreadable_report(tmp_path):
    assert dr.pick_report(tmp_path, NOW) is None                                     # dossier vide
    _write(tmp_path, 'latest_economique-strategique.json', age_hours=31)
    _write(tmp_path, 'latest_economique-strategique_fr.json', age_hours=48)
    assert dr.pick_report(tmp_path, NOW) is None                                     # périmés : jamais présentés comme du jour
    (tmp_path / 'latest_economique-strategique_fr.json').write_text('{pas du json', encoding='utf-8')
    _write(tmp_path, 'latest_economique-strategique.json', html='', age_hours=1)
    assert dr.pick_report(tmp_path, NOW) is None                                     # illisible ; vide


def test_a_report_without_a_valid_date_uses_the_file_date(tmp_path):
    _write(tmp_path, 'latest_economique-strategique.json', generated_at='n importe quoi')
    p = tmp_path / 'latest_economique-strategique.json'
    os.utime(p, (NOW.timestamp(), NOW.timestamp()))
    assert dr.pick_report(tmp_path, NOW + timedelta(hours=1))['age_hours'] == 1.0
    os.utime(p, (NOW.timestamp() - 100 * 3600, NOW.timestamp() - 100 * 3600))
    assert dr.pick_report(tmp_path, NOW) is None


# ── Mise en forme ───────────────────────────────────────────────────────────

def test_report_html_is_made_email_safe_scripts_removed_images_embedded():
    html = (f'<h2>T</h2><script type="application/ld+json">{{"x":1}}</script>'
            f'<img alt="a" src="data:image/png;base64,{PNG}" style="width:100%">'
            f'<img src="https://exemple.org/logo.png">'
            f'<img src="data:image/png;base64,@@@pas du base64@@@">')
    out, images = dr.prepare_html(html)
    assert '<script' not in out and 'ld+json' not in out
    assert len(images) == 1 and images[0][2] == 'png' and images[0][1].startswith(b'\x89PNG')
    assert f'src="cid:{images[0][0]}"' in out and 'data:image' not in out
    assert 'https://exemple.org/logo.png' in out                                     # une image distante reste telle quelle
    assert 'style="width:100%"' in out and 'alt="a"' in out                          # ses attributs aussi


def test_render_has_a_dated_subject_a_link_and_the_way_to_unsubscribe():
    report = {'html': '<p>Corps</p>', 'lang': 'fr', 'generated_at': '2026-10-07T07:31:02', 'model': '<b>x</b>', 'age_hours': 1.0}
    subject, html, text, images = dr.render(report, NOW)
    assert subject == 'GEOPOL — Rapport Économique & Stratégique du 07/10/2026'
    assert '<p>Corps</p>' in html and '/dashboard' in html and '/account' in html     # le pied renvoie vers la page Mon compte
    assert '&lt;b&gt;x&lt;/b&gt;' in html and '<b>x</b>' not in html                 # métadonnées échappées
    assert 'version anglaise' not in html and '/account' in text and 'MES ALERTES' not in html + text
    en = dr.render({**report, 'lang': 'en'}, NOW)[1]
    assert 'version anglaise' in en


# ── Envoi ───────────────────────────────────────────────────────────────────

class Recorder:
    def __init__(self, sent=None):
        self.calls, self._sent = [], sent

    def __call__(self, cfg, messages):
        self.calls.append(messages)
        return (len(messages) if self._sent is None else self._sent), []


@pytest.fixture
def reports(tmp_path):
    _write(tmp_path, 'latest_economique-strategique_fr.json', age_hours=1)
    return tmp_path


def test_one_report_one_connection_for_all_subscribers_whatever_their_number(reports):
    rec = Recorder()
    subs = [f'u{i}@x.fr' for i in range(40)] + ['u3@x.fr', '', 'pas-une-adresse']
    out = dr.send_daily_report(subs, CFG, directory=reports, now=NOW, send_many=rec)
    assert out['status'] == dr.SENT and out['sent'] == 40 and out['subscribers'] == 40     # doublons et valeurs vides écartés
    assert len(rec.calls) == 1 and len(rec.calls[0]) == 40                                  # UNE seule remise, pas une génération par abonné
    assert {m.subject for m in rec.calls[0]} == {rec.calls[0][0].subject}                   # le même rapport pour tous


def test_each_status_is_distinct(reports, tmp_path_factory):
    rec = Recorder()
    assert dr.send_daily_report([], CFG, directory=reports, now=NOW, send_many=rec)['status'] == dr.NO_SUBSCRIBERS
    assert dr.send_daily_report(['a@x.fr'], None, directory=reports, now=NOW, send_many=rec)['status'] == dr.NO_SMTP
    empty = tmp_path_factory.mktemp('vide')
    assert dr.send_daily_report(['a@x.fr'], CFG, directory=empty, now=NOW, send_many=rec)['status'] == dr.NO_REPORT
    assert rec.calls == []                                                                   # aucun de ces cas n'a envoyé quoi que ce soit


def test_a_second_run_the_same_day_sends_nothing(reports):
    taken, rec = set(), Recorder()
    claim = lambda day: day not in taken and not taken.add(day)
    first = dr.send_daily_report(['a@x.fr'], CFG, directory=reports, now=NOW, claim=claim, send_many=rec)
    second = dr.send_daily_report(['a@x.fr'], CFG, directory=reports, now=NOW, claim=claim, send_many=rec)
    assert (first['status'], second['status']) == (dr.SENT, dr.ALREADY_SENT) and len(rec.calls) == 1


def test_the_daily_lock_is_given_back_when_nothing_could_be_sent(reports):
    taken = {'2026-10-07'}
    out = dr.send_daily_report(['a@x.fr'], CFG, directory=reports, now=NOW, claim=lambda d: True,
                               release=taken.discard, send_many=Recorder(sent=0))
    assert out['status'] == dr.FAILED and taken == set()                                     # un nouvel essai reste possible


# ── Câblage ─────────────────────────────────────────────────────────────────

def test_the_celery_task_sends_the_dashboard_report_and_no_longer_generates_one():
    src = (REPO / 'Flask' / 'tasks' / 'auth_tasks.py').read_text(encoding='utf-8')
    body = src[src.index("def daily_report"):src.index("name='geopol.auth.check_alerts'")]
    assert 'send_daily_report(' in body and 'get_report_subscribers()' in body
    for dead in ("report_generator", "generate_strategic_report", "sub.get('email'", "omega_digest", "smtplib"):
        assert dead not in body, dead
    assert 'def _fetch_articles' not in src


def test_the_beat_runs_after_the_dashboard_reports_on_a_queue_that_has_a_worker():
    src = (REPO / 'Flask' / 'celery_app.py').read_text(encoding='utf-8')
    block = src[src.index("'daily-report': {"):src.index("'check-alerts': {")]
    assert "'hour': 8, 'minute': 30" in block and "'queue': 'data'" in block
    assert "'hour': '7,11,15,19', 'minute': 30" in src and "'hour': '8,12,16,20', 'minute': 0" in src   # les rapports qu'il envoie


def test_the_thread_mode_uses_the_same_sender_and_no_other_smtp_code_remains():
    init = (REPO / 'Flask' / 'modules' / 'auth' / '__init__.py').read_text(encoding='utf-8')
    assert 'send_daily_report(' in init and 'generate_strategic_report' not in init
    for rel in ('modules/auth/__init__.py', 'modules/auth/alerts_service.py', 'tasks/auth_tasks.py', 'modules/misc_routes/__init__.py'):
        text = (REPO / 'Flask' / rel).read_text(encoding='utf-8')
        assert 'smtplib' not in text and 'MIMEText' not in text, rel                         # un seul endroit : Flask/utils/mailer.py


def test_the_report_files_are_where_the_scheduled_generation_writes_them():
    ia = (REPO / 'Flask' / 'tasks' / 'ia_tasks.py').read_text(encoding='utf-8')
    assert "reports_dir = Path(__file__).parent.parent.parent / 'instance' / 'reports'" in ia
    assert dr.reports_dir() == REPO / 'instance' / 'reports' or os.environ.get('REPORTS_DIR')
    assert f"latest_{dr.DOMAIN}" in ia.replace("latest_{domain}", f"latest_{dr.DOMAIN}")
