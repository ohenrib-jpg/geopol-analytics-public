"""
Blocs transnationaux datés et Politico-Meter (décisions de l'auteur du 29/10/2026) : le flux porte le pays de son édition,
l'appartenance à un bloc est un fait du pays, datée ; pour le Politico-Meter, le bloc européen est l'UE à 27.

Un flux institutionnel (CERT-EU, ONU) porte le bloc de son institution et aucun pays (décision du 29/10/2026) : il est
national pour les personnalités de ce bloc seulement.

Constat du serveur (liste des conflits du 29/10) : 72 flux portaient le code EU à la place de leur pays (ksta.de, la BBC,
le Corriere...), parce que la presse « nationale » des personnalités européennes du Politico-Meter s'écrivait dans la
même colonne ; remplacer EU par DE leur aurait retiré toute presse nationale. La base et le service sont des doublures.
"""

from datetime import date

import pytest

from Flask.lib import blocs
from Flask.modules.politico_meter.service import PoliticoMeterService as S

ROWS = blocs.seed()['members']
EU_TODAY = blocs.members_on(ROWS, 'EU', date(2026, 10, 29))


def test_the_european_union_has_27_members_and_dates_its_memberships():
    assert len(EU_TODAY) == 27 and 'GB' not in EU_TODAY and {'DE', 'FR', 'HR', 'BG'} <= EU_TODAY
    assert 'GB' in blocs.members_on(ROWS, 'EU', date(2020, 1, 31))              # membre jusqu'au 31/01/2020
    assert 'GB' not in blocs.members_on(ROWS, 'EU', date(2020, 2, 1))
    assert 'HR' not in blocs.members_on(ROWS, 'EU', date(2013, 6, 30))
    # Addendum 89 : les alliances sont versées aussi ; l'appartenance à l'UE reste ce que ce test vérifie
    assert 'EU' in blocs.blocs_of(ROWS, 'de') and 'EU' not in blocs.blocs_of(ROWS, 'NO')
    assert blocs.blocs_of(ROWS, 'NO') == ['NATO', 'NORDEFCO']
    assert blocs.is_bloc('eu') and not blocs.is_bloc('DE')


def test_an_unreadable_base_gives_the_reference_and_says_so():
    class Broken:
        def cursor(self):
            raise RuntimeError('relation "blocs" does not exist')

        def rollback(self):
            pass
    ref = blocs.load(Broken())
    assert ref['origin'] == 'référence' and len(blocs.members_on(ref['members'], 'EU')) == 27


BLOC_MAP = {'EU': EU_TODAY, 'UN': set()}
FEED_BLOCS = {'https://cert.europa.eu/publications/security-advisories-rss': 'EU',
              'https://news.un.org/feed/subscribe/fr/news/topic/peace-and-security/feed/rss.xml': 'UN'}
FEEDS = {'https://feed.ksta.de/feed/rss/index.rss': 'DE', 'https://www.independent.co.uk/rss': 'GB',
         'https://old.example/rss': 'EU', 'https://www.lemonde.fr/rss/une.xml': 'FR'}


@pytest.mark.parametrize('url, person, expected', [
    ('https://feed.ksta.de/feed/rss/index.rss', 'EU', 'nat'),                  # avant : int
    ('https://www.independent.co.uk/rss', 'EU', 'int'),                         # hors de l'UE à 27
    ('https://old.example/rss', 'EU', 'nat'),                                   # étiquette EU encore en place
    ('https://www.lemonde.fr/rss/une.xml', 'FR', 'nat'),
    ('https://feed.ksta.de/feed/rss/index.rss', 'FR', 'int'),                  # un pays n'est pas un bloc
    ('https://unknown.example/rss', 'EU', 'int'),                               # pays non déclaré
])
def test_a_feed_is_national_for_its_country_and_for_the_blocs_it_belongs_to(url, person, expected):
    assert S._determine_scope_rss(None, url, person, FEEDS, BLOC_MAP) == expected


class _Cur:
    def __init__(self, rows):
        self.rows, self.writes = rows, []

    def execute(self, sql, params=None):
        if not sql.strip().startswith('SELECT'):
            self.writes.append((sql, params))

    def fetchall(self):
        return self.rows


class _Db:
    def __init__(self, rows):
        self.cur = _Cur(rows)
        self.connections = 0

    def get_connection(self):
        db = self
        db.connections += 1

        class Conn:
            def cursor(self):
                return db.cur

            def commit(self):
                pass

            def rollback(self):
                pass

            def close(self):
                pass
        return Conn()


def _service(rows, monkeypatch):
    svc = S.__new__(S)
    svc.db_manager = _Db(rows)
    monkeypatch.setattr(svc, '_bloc_ref', lambda: (BLOC_MAP, FEED_BLOCS))
    return svc


CERT_EU = 'https://cert.europa.eu/publications/security-advisories-rss'


@pytest.mark.parametrize('url, person, expected', [
    (CERT_EU + '/', 'EU', 'nat'),                                               # avant : int (aucun pays)
    (CERT_EU, 'FR', 'int'),                                                     # l'institution n'est pas française
    ('https://news.un.org/feed/subscribe/fr/news/topic/peace-and-security/feed/rss.xml', 'FR', 'int'),
])
def test_an_institutional_feed_is_national_for_its_bloc_only(url, person, expected):
    assert S._determine_scope_rss(None, url, person, FEEDS, BLOC_MAP, FEED_BLOCS) == expected


def test_the_un_bloc_lists_no_members_and_says_its_list_is_absent():
    assert blocs.is_bloc('UN') and blocs.members_on(ROWS, 'UN') == set()
    assert not blocs.members_known(ROWS, 'UN') and blocs.members_known(ROWS, 'EU')   # vide ≠ absent


def test_the_europe_tab_derives_its_national_press_and_never_writes_the_bloc(monkeypatch):
    rows = [(1, 'ksta', 'https://feed.ksta.de/feed/rss/index.rss', 'general', 'de', 'DE', True),
            (2, 'Independent', 'https://www.independent.co.uk/rss', 'general', 'en', 'GB', True),
            (3, 'CERT-EU', CERT_EU, 'cyber', 'en', None, True)]
    svc = _service(rows, monkeypatch)
    feeds = {f['id']: f for f in svc.get_rss_feeds('EU')}
    assert feeds[1]['is_nat'] and not feeds[2]['is_nat'] and feeds[1]['derived']     # avant : aucun flux national
    assert feeds[3]['is_nat'] and feeds[3]['bloc'] == 'EU'                          # institution de l'UE
    with pytest.raises(ValueError, match='bloc'):
        svc.set_feeds_country_bulk([1, 2], 'EU')                                # avant : EU écrit dans les flux
    assert svc.db_manager.cur.writes == []
    assert svc.set_feeds_country_bulk([2], 'GB') == 1                           # un pays s'enregistre toujours
