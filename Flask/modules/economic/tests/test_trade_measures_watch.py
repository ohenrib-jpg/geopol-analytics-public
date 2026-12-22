"""
Veille Access2Markets : les deux pages lues sont de vrais extraits du site (25/10/2026, fixtures). Les doublures (pages
modifiées, faux Redis, faux Telegram) prouvent la logique, pas le site réel : sur le serveur,
`redis-cli GET economic:trade_measures:watch` montre la dernière lecture.
"""

import json
import os
from datetime import datetime

import pytest

from Flask.lib.omega_graph import scheduled_measures
from Flask.modules.economic import trade_measures_watch as tw

_F = os.path.join(os.path.dirname(__file__), 'fixtures')
P1 = open(os.path.join(_F, 'access2markets_news_p1_2026-10-25.html'), encoding='utf-8').read()
P2 = open(os.path.join(_F, 'access2markets_news_p2_2026-10-25.html'), encoding='utf-8').read()
NOW = datetime(2026, 10, 25, 5, 13)
FERTILISERS = ('https://trade.ec.europa.eu/access-to-markets/fr/news/'
               'lue-augmente-les-droits-de-douane-sur-les-importations-russes-et-bielorusses-de-produits-agricoles')
ARMENIA = ('https://trade.ec.europa.eu/access-to-markets/fr/news/'
           'lue-liberalise-temporairement-les-echanges-de-certains-produits-originaires-darmenie')
# Annonce construite pour le test (absente du site) : une nouvelle mesure sur les engrais, insérée en tête de page
NEW_ITEM = ('<li class="ecl-list-item"><a href="https://example.test/news/engrais-2027" class="ecl-link">'
            '<span class="ecl-meta__item"> 03 novembre 2026 </span>'
            '<h3 class="ecl-list-item__title ecl-heading">Droits antidumping sur l’urée originaire de Russie</h3>'
            '<p class="ecl-list-item__detail ecl-paragraphq">Le règlement d’exécution (UE) 2026/3001 institue un '
            'droit sur l’urée à partir du 1er décembre 2026.</p></a></li>')


def _pages(p1=P1, p2=P2):
    pages = {tw.BASE_URL: p1, f'{tw.BASE_URL}?page=2': p2}
    return pages.__getitem__


def test_the_real_listing_is_read_with_dates_titles_and_links():
    items = tw.parse_listing(P1)
    assert len(items) == 10 and len(tw.parse_listing(P2)) == 10
    assert items[0]['url'] == ARMENIA and items[0]['date'] == '2026-10-09'
    assert items[1]['date'] == '2026-08-11'                                     # « août » : accent lu
    assert tw.classify(items[1])['regulations'] == ['2026/1455']               # (UE) en majuscules dans le texte
    assert tw.parse_date('vers la fin 2026') is None and tw.parse_date('31 février 2026') is None


def test_the_fertiliser_announcement_already_in_the_schedule_is_known():
    watch = tw.build_watch(_pages(), scheduled_measures(), now=NOW)
    item = next(c for c in watch['items'] if c['url'] == FERTILISERS)
    assert item['candidate'] and item['priority'] == 'intrants' and item['origins'] == ['russie', 'biélorussie']
    assert item['known'] and FERTILISERS not in watch['candidates']
    unrelated = next(c for c in watch['items'] if 'Bulgarie' in c['title'])
    assert not unrelated['candidate'] and unrelated['priority'] is None


def test_a_regulation_already_in_the_schedule_marks_its_announcement_known():
    measures = [{'id': 'us', 'regulation': '2026/1455'}]
    watch = tw.build_watch(_pages(), measures, now=NOW)
    us = next(c for c in watch['items'] if '2026/1455' in c['regulations'])
    assert us['known'] and us['url'] not in watch['candidates']


def test_the_first_reading_records_the_history_and_signals_only_the_last_month():
    watch = tw.build_watch(_pages(), scheduled_measures(), now=NOW)
    assert watch['success'] and watch['bootstrap'] and len(watch['seen']) == 20
    assert [c['url'] for c in watch['new']] == [ARMENIA]                         # 9 octobre, seul du dernier mois


def test_a_new_announcement_is_signalled_once_with_inputs_first():
    first = tw.build_watch(_pages(), scheduled_measures(), now=NOW)
    p1 = P1.replace('<ul class="ecl-listing">', '<ul class="ecl-listing">' + NEW_ITEM, 1)
    second = tw.build_watch(_pages(p1), scheduled_measures(), previous=first, now=datetime(2026, 11, 4))
    assert not second['bootstrap'] and [c['url'] for c in second['new']] == ['https://example.test/news/engrais-2027']
    new = second['new'][0]
    assert new['priority'] == 'intrants' and new['regulations'] == ['2026/3001'] and new['date'] == '2026-11-03'
    text = tw.notice_text(second['new'] + [dict(new, title='Autre mesure', priority='mesure', url='x')])
    assert text.index('urée') < text.index('Autre mesure')                       # intrants d'abord
    third = tw.build_watch(_pages(p1), scheduled_measures(), previous=second, now=datetime(2026, 11, 5))
    assert third['new'] == []                                                    # déjà signalée


def test_an_unreachable_site_is_a_failure_that_keeps_the_dated_previous_list():
    first = tw.build_watch(_pages(), scheduled_measures(), now=NOW)

    def down(url):
        raise ConnectionError('503 Service Unavailable')

    failed = tw.build_watch(down, scheduled_measures(), previous=first, now=datetime(2026, 10, 26))
    assert failed['success'] is False and '503' in failed['error']
    assert failed['items'] == first['items'] and failed['items_as_of'] == first['computed_at'] and failed['new'] == []


def test_a_changed_page_structure_is_said_not_read_as_nothing_new():
    failed = tw.build_watch(_pages('<html>nouvelle mise en page</html>', '<html></html>'), [], now=NOW)
    assert failed['success'] is False and 'structure' in failed['error']
    partial = tw.build_watch(_pages(P1, '<html></html>'), [], now=NOW)
    assert partial['success'] and partial['partial'] and 'page 2' in partial['errors'][0]


class _Redis:
    def __init__(self, value=None):
        self.store = {} if value is None else {tw.REDIS_KEY: value}

    def get(self, k):
        return self.store.get(k)

    def setex(self, k, ttl, v):
        self.store[k] = v


class _FrozenClock(datetime):
    """Horloge de la tâche fixée au jour des pages (la tâche ne passe pas `now` à `build_watch`)."""
    @classmethod
    def utcnow(cls):
        return NOW


@pytest.mark.parametrize('sent', [True, False])
def test_an_announcement_not_sent_is_signalled_again_next_time(monkeypatch, sent):
    from Flask.tasks import trade_measures_tasks as t
    # Sans cette horloge, le test dépendait de la date du jour : à la première lecture, seules les annonces des
    # BOOTSTRAP_DAYS derniers jours sont signalées, et l'annonce arménienne (09/10/2026) en est sortie le 08/11/2026.
    monkeypatch.setattr(tw, 'datetime', _FrozenClock)
    rc = _Redis()
    monkeypatch.setattr(t, 'redis_conn', lambda: rc)
    monkeypatch.setattr(t, '_fetch', _pages())
    monkeypatch.setattr(t, '_notify', lambda text: (sent, None if sent else 'Telegram non configuré'))
    out = t.watch_trade_measures()
    stored = json.loads(rc.store[tw.REDIS_KEY])
    assert out['success'] and out['notified']['sent'] is sent
    assert (ARMENIA in stored['seen']) is sent
