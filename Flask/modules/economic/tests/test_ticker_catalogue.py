"""
Catalogue des tickers de la SEC (recherche de l'Investo-Meter et de l'Explorateur ; porte des recherches vers le
Trade-Bot) : mis à jour, daté, et relu sans redémarrage (constat de l'auteur du 28/11/2026, addendum 121).

Constat : le fichier company_tickers.json avait été déposé une fois à la main dans FINANCES/ ; rien ne le mettait à jour
et chaque processus le gardait en mémoire jusqu'à son redémarrage. Anthropic (ANT, ISIN US03703U1079), cotée au Nasdaq
après ce dépôt, n'était pas trouvable, donc ni inscriptible comme recherche ni candidate pour le Trade-Bot.

La SEC est remplacée ici par une doublure (`fetch`) : ces tests prouvent la logique (date, relecture, échecs déclarés),
pas le contenu du fichier de la SEC. Contrôle des vraies valeurs sur le serveur : commande de l'addendum 121
(`refresh_catalogue()` puis `get_ticker_info('ANT')`, avec SEC_USER_AGENT déclaré dans .env).
"""

import json
import os
import types
from datetime import datetime, timezone

import pytest
from flask import Flask

from Flask.modules.economic.services import ticker_catalogue as tc

T1 = datetime(2026, 11, 28, 5, 23, tzinfo=timezone.utc)
T2 = datetime(2026, 11, 29, 5, 23, tzinfo=timezone.utc)
BASE = [('NVDA', 'NVIDIA CORP'), ('AAPL', 'Apple Inc.'), ('MSFT', 'MICROSOFT CORP')]
WITH_ANT = BASE + [('ANT', 'Anthropic, PBC')]


def _sec_json(entries):
    return {str(i): {'cik_str': 1000 + i, 'ticker': t, 'title': name} for i, (t, name) in enumerate(entries)}


def _write(path, entries, bump=0):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(_sec_json(entries), f)
    if bump:
        st = os.stat(path)
        os.utime(path, (st.st_atime + bump, st.st_mtime + bump))


def _sec(entries, status=200, calls=None):
    def fetch(url, headers):
        if calls is not None:
            calls.append((url, headers))
        return status, json.dumps(_sec_json(entries)).encode()
    return fetch


@pytest.fixture
def catalogue(tmp_path, monkeypatch):
    path = tmp_path / 'company_tickers.json'
    monkeypatch.setattr(tc, 'SEC_FILE', str(path))
    monkeypatch.setattr(tc, 'META_FILE', str(tmp_path / 'company_tickers.meta.json'), raising=False)
    monkeypatch.setattr(tc, '_catalogue', None)
    monkeypatch.setattr(tc, '_catalogue_list', None)
    monkeypatch.setattr(tc, '_loaded_sig', None, raising=False)
    _write(path, BASE)
    return path


def test_a_listing_added_to_the_file_is_found_without_restarting_the_process(catalogue):
    assert tc.search('ANT') == [] and tc.get_ticker_info('ANT') is None     # catalogue chargé en mémoire
    _write(catalogue, WITH_ANT, bump=10)                                    # fichier remplacé par la mise à jour
    assert tc.search('ANT')[0]['ticker'] == 'ANT'
    assert tc.get_ticker_info('ANT')['name'] == 'Anthropic, PBC'


def test_without_a_declared_user_agent_the_sec_is_not_called(catalogue, monkeypatch):
    monkeypatch.delenv('SEC_USER_AGENT', raising=False)
    before = catalogue.read_bytes()
    calls = []
    result = tc.refresh_catalogue(fetch=_sec(WITH_ANT, calls=calls), now=T1)
    assert result['success'] is False and 'SEC_USER_AGENT' in result['reason']
    assert calls == [] and catalogue.read_bytes() == before
    info = tc.catalogue_info()
    assert info['downloaded_at'] is None
    assert info['last_attempt'] == {'at': T1.isoformat(), 'success': False, 'reason': result['reason']}


def test_a_download_brings_the_new_listings_and_dates_the_catalogue(catalogue, monkeypatch):
    monkeypatch.setenv('SEC_USER_AGENT', 'Test agent test@example.org')
    assert tc.get_ticker_info('ANT') is None
    calls = []
    result = tc.refresh_catalogue(fetch=_sec(WITH_ANT, calls=calls), now=T1)
    assert result['success'] is True
    assert result['added'] == ['ANT'] and result['added_count'] == 1 and result['removed_count'] == 0
    assert calls == [(tc.SEC_URL, {'User-Agent': 'Test agent test@example.org', 'Accept': 'application/json'})]
    assert tc.get_ticker_info('ANT')['name'] == 'Anthropic, PBC'
    info = tc.catalogue_info()
    assert info['downloaded_at'] == T1.isoformat() and info['count'] == 4
    assert info['last_attempt'] == {'at': T1.isoformat(), 'success': True}


@pytest.mark.parametrize('fetch, reason', [
    (lambda url, headers: (403, b'<html>Request Rate Threshold Exceeded</html>'), 'HTTP 403'),
    (lambda url, headers: (200, b'<html>maintenance</html>'), 'fichier illisible'),
    (lambda url, headers: (200, b'[]'), 'fichier illisible'),
    (lambda url, headers: (200, b'{}'), 'fichier sans ticker'),
    (lambda url, headers: (_ for _ in ()).throw(ConnectionError('refused')), 'réseau'),
])
def test_a_failed_download_keeps_the_catalogue_and_says_so(catalogue, fetch, reason):
    assert tc.refresh_catalogue(user_agent='agent', fetch=_sec(WITH_ANT), now=T1)['success'] is True
    kept = catalogue.read_bytes()
    result = tc.refresh_catalogue(user_agent='agent', fetch=fetch, now=T2)
    assert result['success'] is False and result['reason'].startswith(reason)
    assert catalogue.read_bytes() == kept and tc.get_ticker_info('ANT') is not None
    info = tc.catalogue_info()
    assert info['downloaded_at'] == T1.isoformat()                          # date du dernier téléchargement réussi
    assert info['last_attempt']['at'] == T2.isoformat() and info['last_attempt']['success'] is False


def test_a_truncated_download_does_not_replace_the_catalogue(catalogue):
    big = [(f'T{i:03d}', f'Company {i}') for i in range(100)]
    _write(catalogue, big, bump=10)
    result = tc.refresh_catalogue(user_agent='agent', fetch=_sec(big[:80] + [('ANT', 'Anthropic, PBC')]), now=T1)
    assert result['success'] is False and '81 tickers contre 100' in result['reason']
    assert tc.get_ticker_info('ANT') is None and tc.catalogue_size() == 100
    # Une perte d'au plus un dixième (radiations) est acceptée
    assert tc.refresh_catalogue(user_agent='agent', fetch=_sec(big[:90]), now=T2)['removed_count'] == 10


def test_the_search_route_publishes_the_date_of_the_catalogue(catalogue):
    from Flask.modules.economic.routes_tickers import create_tickers_blueprint
    assert tc.refresh_catalogue(user_agent='agent', fetch=_sec(WITH_ANT), now=T1)['success'] is True
    app = Flask(__name__)
    app.register_blueprint(create_tickers_blueprint(types.SimpleNamespace()))
    data = app.test_client().get('/economic/api/tickers/search?q=ANT').get_json()   # ticker exact : Yahoo pas appelé
    assert [r['ticker'] for r in data['results']] == ['ANT']
    assert data['catalogue']['downloaded_at'] == T1.isoformat()
    assert data['catalogue']['source'] == 'https://www.sec.gov/files/company_tickers.json'


def test_the_catalogue_is_refreshed_every_day():
    from Flask.celery_app import celery_app
    import Flask.tasks.ticker_tasks  # noqa: F401  (enregistre la tâche)
    entry = celery_app.conf.beat_schedule['refresh-sec-catalogue']
    assert entry['task'] == 'Flask.tasks.ticker_tasks.refresh_sec_catalogue'
    assert entry['task'] in celery_app.tasks
    cron = entry['schedule']
    assert len(cron.hour) == 1 and len(cron.day_of_week) == 7


# ── Relevé du serveur du 29/11/2026 : « 0 nouveau, 0 retiré » alors qu'ANT venait d'entrer (addendum 121, suite) ─────


def test_an_entry_without_a_name_does_not_empty_the_catalogue(catalogue):
    raw = _sec_json(BASE)
    raw['9'] = {'cik_str': 9, 'ticker': 'ZZZ'}                               # entrée sans « title »
    catalogue.write_text(json.dumps(raw))
    assert tc.catalogue_size() == 4
    assert tc.get_ticker_info('ZZZ')['name'] is None and tc.search('NVIDIA')[0]['ticker'] == 'NVDA'


@pytest.mark.parametrize('in_place, reason', [
    ('{"0": ["pas une entrée"]}', 'catalogue en place illisible'),
    (None, 'pas de catalogue en place'),
])
def test_without_a_readable_catalogue_in_place_the_changes_are_unknown_not_zero(catalogue, in_place, reason):
    if in_place is None:
        catalogue.unlink()
    else:
        catalogue.write_text(in_place)
    result = tc.refresh_catalogue(user_agent='agent', fetch=_sec(WITH_ANT), now=T1)
    assert result['success'] is True and tc.get_ticker_info('ANT') is not None
    assert result['added_count'] is None and result['added'] is None and result['removed_count'] is None
    assert result['uncompared'].startswith(reason)
    meta = json.loads(open(tc.META_FILE, encoding='utf-8').read())
    assert meta['added_count'] is None and meta['removed_count'] is None and meta['uncompared'].startswith(reason)
