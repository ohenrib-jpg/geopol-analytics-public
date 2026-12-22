"""
Pays déclaré des flux RSS (décision de l'auteur du 29/10/2026) : un code pays ISO par flux, celui de son édition, ou vide
tant qu'il n'est pas renseigné (pays absent). Il sert d'émetteur pour départager un homonyme que l'article laisse ambigu,
avant l'extension du domaine. La base est une doublure : elle prouve la logique de l'API et de l'émetteur, pas les pays
réellement déclarés sur le serveur (`python -m Flask.lib.feed_countries --summary`).
"""

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.lib import country_press as cp
from Flask.lib import emitter
from Flask import routes_feeds as rf

ADMIN = {'X-Test-User': 'admin'}


class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id, self.is_superadmin = uid, superadmin


class _BlocsCur:
    """Curseur PostgreSQL des tables de blocs (Flask/lib/blocs.py) : référence initiale, flux institutionnels."""

    def __init__(self, conn):
        self.conn, self.rows = conn, []

    def execute(self, sql, params=None):
        from Flask.lib import blocs
        sql = ' '.join(sql.split())
        if sql.startswith('SELECT code'):
            self.rows = [(c, lab, kind, rank) for c, lab, kind, rank, _s in blocs.SEED_BLOCS]
        elif sql.startswith('SELECT bloc'):
            self.rows = [(b, cc, s, u) for b, cc, s, u, _src in blocs.SEED_MEMBERS]
        elif sql.startswith('SELECT feed_url'):
            self.rows = sorted(self.conn.db.feed_blocs.items())
        elif sql.startswith('INSERT INTO feed_blocs'):
            self.conn.pending.append(('set', params[0], params[1]))
        elif sql.startswith('DELETE FROM feed_blocs'):
            self.conn.pending.append(('del', params[0], None))

    def fetchall(self):
        return self.rows


class _BlocsConn:
    def __init__(self, db):
        self.db, self.pending = db, []

    def cursor(self):
        return _BlocsCur(self)

    def commit(self):
        for op, url, bloc in self.pending:
            if op == 'set':
                self.db.feed_blocs[url] = bloc
            else:
                self.db.feed_blocs.pop(url, None)
        self.pending = []

    def rollback(self):
        self.pending = []

    def close(self):
        pass


class FakeDb:
    def __init__(self):
        self.feeds = [{'id': 1, 'url': 'https://www.nytimes.com/rss', 'name': 'NYT', 'category': 'general',
                       'quality': 'high', 'language': 'en', 'country': None, 'enabled': True, 'is_default': False}]
        self.feed_blocs = {}

    def get_connection(self):
        return _BlocsConn(self)

    def delete_rss_feed(self, feed_id):
        before = len(self.feeds)
        self.feeds = [f for f in self.feeds if f['id'] != feed_id]
        return len(self.feeds) < before

    def get_rss_feeds(self, enabled_only=False):
        return [dict(f) for f in self.feeds if f['enabled'] or not enabled_only]

    def add_rss_feed(self, url, name, category='general', quality='medium', language='fr', is_default=False,
                     country=None):
        if any(f['url'] == url for f in self.feeds):
            return None
        fid = len(self.feeds) + 1
        self.feeds.append({'id': fid, 'url': url, 'name': name, 'category': category, 'quality': quality,
                           'language': language, 'country': country, 'enabled': True, 'is_default': is_default})
        return fid

    def update_rss_feed(self, feed_id, **kw):
        for f in self.feeds:
            if f['id'] == feed_id:
                f.update(kw)
                return True
        return False


@pytest.fixture
def db():
    return FakeDb()


@pytest.fixture
def client(db):
    from Flask.routes_feeds import create_feeds_blueprint
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)

    @lm.request_loader
    def load(req):
        who = req.headers.get('X-Test-User')
        return _User(who, superadmin=(who == 'admin')) if who else None
    app.register_blueprint(create_feeds_blueprint(db))
    return app.test_client()


@pytest.mark.parametrize('raw, expected', [
    ('fr', ('FR', None)), (' GB ', ('GB', None)), ('', (None, None)), (None, (None, None)),
])
def test_a_country_is_an_iso_code_or_nothing(raw, expected):
    assert rf.feed_country({'country': raw}) == expected


@pytest.mark.parametrize('raw', ['France', 'F', 'F1', 'INT'])
def test_anything_else_is_refused(raw):
    value, error = rf.feed_country({'country': raw})
    assert value is None and 'ISO' in error


def test_the_feeds_api_records_and_clears_the_country(client, db):
    r = client.post('/api/feeds', json={'url': 'https://civil.ge/feed', 'name': 'Civil Georgia', 'country': 'ge'},
                    headers=ADMIN)
    assert r.status_code == 201 and db.feeds[-1]['country'] == 'GE'                 # avant : pays ignoré
    r = client.post('/api/feeds', json={'url': 'https://x.example/rss', 'name': 'X', 'country': 'France'},
                    headers=ADMIN)
    assert r.status_code == 400 and len(db.feeds) == 2                              # rien n'est ajouté
    assert client.put('/api/feeds/1', json={'country': 'US'}, headers=ADMIN).status_code == 200
    assert db.feeds[0]['country'] == 'US'
    assert client.put('/api/feeds/1', json={'country': ''}, headers=ADMIN).status_code == 200
    assert db.feeds[0]['country'] is None                                           # vide : non renseigné
    assert client.put('/api/feeds/1', json={'country': 'USA'}, headers=ADMIN).status_code == 400
    body = client.post('/api/feeds/bulk', json={'feeds': [
        {'url': 'https://a.example/rss', 'name': 'A', 'country': 'qa'},
        {'url': 'https://b.example/rss', 'name': 'B', 'country': 'Qatar'}]}, headers=ADMIN).get_json()
    assert body['added'] == 1 and 'b.example' in body['errors'][0] and db.feeds[-1]['country'] == 'QA'
    csv = client.get('/api/feeds/export.csv').get_data(as_text=True).splitlines()
    assert csv[0].endswith(',country') and csv[-1].endswith(',QA')


# ── L'émetteur lit d'abord le pays déclaré ───────────────────────────────────────────────────────────────────────────

GEORGIA = ('Georgia: opposition rallies as parliament votes', 'Thousands gathered outside parliament on Monday evening '
           'as lawmakers debated the bill.')


@pytest.fixture
def declared(monkeypatch):
    loads = []
    table = {}

    def load():
        loads.append(1)
        return dict(table) if table is not None else None
    monkeypatch.setattr(emitter, '_load_declared', load)
    monkeypatch.setattr(emitter, '_declared', {'at': 0.0, 'map': None})
    monkeypatch.setattr(emitter, '_detect', lambda text: [('en', 0.99)])          # doublure de langdetect
    return table, loads


def test_a_declared_country_settles_what_a_generic_domain_cannot(declared):
    table, loads = declared
    table['https://www.ajc.com/news/rss'] = 'US'
    assert cp.countries_in(*GEORGIA, source='https://www.ajc.com/news/rss/') == ['US']    # avant : []
    assert cp.countries_in(*GEORGIA, source='https://rss.nytimes.com/x.xml') == []        # non renseigné : absent
    assert len(loads) == 1                                                           # relu au plus toutes les 10 min


def test_the_declared_country_comes_before_the_domain(declared):
    table, _ = declared
    table['https://civil.ge/feed'] = 'GB'                                           # édition déclarée ailleurs
    assert emitter.emitter_country('https://civil.ge/feed') == 'GB'
    assert cp.countries_in(*GEORGIA, source='https://civil.ge/feed') == []           # GB n'est pas candidat
    table['https://civil.ge/feed'] = 'EU1'                                          # valeur illisible : ignorée
    emitter._declared['map'] = None
    assert emitter.emitter_country('https://civil.ge/feed') == 'GE'                  # retour à l'extension


def test_an_unreadable_base_falls_back_to_the_domain(monkeypatch):
    monkeypatch.setattr(emitter, '_load_declared', lambda: None)
    monkeypatch.setattr(emitter, '_declared', {'at': 0.0, 'map': None})
    assert emitter.declared_country('https://civil.ge/feed') is None
    assert emitter.emitter_country('https://civil.ge/feed') == 'GE'


# ── Liste proposée à valider, application de la liste validée ────────────────────────────────────────────────────────

from Flask.lib import feed_countries as fc  # noqa: E402

FEEDS = [{'id': 1, 'name': 'NYT', 'url': 'https://rss.nytimes.com/w.xml', 'enabled': True, 'country': None},
         {'id': 2, 'name': 'Civil Georgia', 'url': 'https://civil.ge/feed', 'enabled': True, 'country': None},
         {'id': 3, 'name': 'Le Monde', 'url': 'https://www.lemonde.fr/rss/une.xml', 'enabled': True, 'country': 'FR'},
         {'id': 4, 'name': 'Al Jazeera', 'url': 'https://www.aljazeera.com/xml/rss/all.xml', 'enabled': True,
          'country': None},
         {'id': 5, 'name': 'BBC Mundo', 'url': 'https://feeds.bbci.co.uk/mundo/rss.xml', 'enabled': True,
          'country': 'ES'}]


def test_the_proposal_declares_nothing_and_puts_the_heaviest_doubtful_feeds_first():
    rows = fc.propose(FEEDS, {'https://www.aljazeera.com/xml/rss/all.xml': 900, 'https://rss.nytimes.com/w.xml': 40})
    # le pays déclaré qui contredit l'extension du domaine d'abord : le tri initial du Politico-Meter était fautif
    assert [(r['id'], r['base']) for r in rows] == [(5, 'conflit'), (3, 'déclaré'), (2, 'extension'),
                                                    (4, 'à vérifier'), (1, 'à vérifier')]
    assert rows[0]['pays_declare'] == 'ES' and rows[0]['pays_propose'] == 'GB'
    assert rows[2]['pays_propose'] == 'GE' and rows[3]['pays_propose'] == ''          # .com : rien de proposé
    assert all(r['pays_valide'] == '' for r in rows)                                 # à remplir par l'auteur


def test_only_the_validated_column_is_applied_and_errors_block_everything():
    rows = fc.propose(FEEDS, {})
    for r in rows:
        r['pays_valide'] = {2: 'ge', 4: 'QA'}.get(r['id'], '')
    parsed = fc.read_validated(fc.to_csv(rows))
    assert sorted(parsed['changes']) == [(2, 'GE'), (4, 'QA')] and parsed['errors'] == []
    rows[0]['pays_valide'] = 'France'
    assert 'France' in fc.read_validated(fc.to_csv(rows))['errors'][0]


class _Cur:
    def __init__(self, conn):
        self.conn, self.rows = conn, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        if sql.startswith('SELECT feed_url'):
            self.rows = [{'feed_url': u, 'bloc': b} for u, b in self.conn.feed_blocs.items()]
        elif sql.startswith('SELECT'):
            self.rows = [dict(f) for f in self.conn.feeds]
        elif 'feed_blocs' in sql or sql.lstrip().startswith(('CREATE', 'INSERT INTO blocs', 'INSERT INTO bloc_')):
            if 'feed_blocs' in sql and not sql.lstrip().startswith('CREATE'):
                self.conn.pending.append(('bloc', params))
        else:
            self.conn.pending.append(params)

    def fetchall(self):
        return self.rows


class _Conn:
    def __init__(self):
        self.feeds = [dict(f) for f in FEEDS]
        self.feed_blocs = {}
        self.pending, self.committed = [], False

    def cursor(self):
        return _Cur(self)

    def commit(self):
        self.committed = True
        for item in self.pending:
            if item[0] == 'bloc':
                params = item[1]
                if len(params) == 2:
                    self.feed_blocs[params[0]] = params[1]
                else:
                    self.feed_blocs.pop(params[0], None)
                continue
            code, fid = item
            next(f for f in self.feeds if f['id'] == fid)['country'] = code
        self.pending = []

    def rollback(self):
        self.pending = []


def test_apply_simulates_unless_told_to_commit():
    conn = _Conn()
    dry = fc.apply(conn, [(2, 'GE'), (3, 'FR'), (99, 'US')])
    assert [c['id'] for c in dry['changes']] == [2] and dry['unknown_ids'] == [99]  # FR déjà déclaré : inchangé
    assert not conn.committed and conn.feeds[1]['country'] is None
    fc.apply(conn, [(2, 'GE')], commit=True)
    assert conn.committed and conn.feeds[1]['country'] == 'GE'


# ── Un bloc n'est pas un pays ; relais et hébergeurs ne disent pas l'éditeur ─────────────────────────────────────────

def test_a_bloc_code_is_not_a_feed_country(client, db, declared):
    r = client.put('/api/feeds/1', json={'country': 'EU'}, headers=ADMIN)
    assert r.status_code == 400 and 'bloc' in r.get_json()['error']               # avant : EU accepté
    rows = fc.propose([{'id': 9, 'name': 'ksta', 'url': 'https://feed.ksta.de/feed/rss/index.rss', 'enabled': True,
                        'country': 'EU'}], {})
    assert rows[0]['base'] == 'conflit' and rows[0]['pays_declare'] == 'EU' and rows[0]['pays_propose'] == 'DE'
    rows[0]['pays_valide'] = 'EU'
    assert 'bloc' in fc.read_validated(fc.to_csv(rows))['errors'][0]
    table, _ = declared
    table['https://feed.ksta.de/feed/rss/index.rss'] = 'EU'
    assert emitter.emitter_country('https://feed.ksta.de/feed/rss/index.rss') == 'DE'   # EU ignoré : l'extension


@pytest.mark.parametrize('url, expected', [
    ('https://morss.it/https://www.conseil-etat.fr/pages/rss/avis-rss', 'FR'),   # avant : IT (le relais)
    ('https://wtf.roflcopter.fr/rss-bridge/?', None),                            # avant : FR (le pont)
    ('https://feeds.audiomeans.fr/feed/f3a5147a.xml', None),                     # avant : FR (l'hébergeur)
    ('https://mamot.fr/@affordance.rss', None),                                  # avant : FR (l'instance)
    ('https://news.google.com/rss/search?q=https://x.fr', None),                 # une recherche n'est pas un relais
])
def test_relays_and_hosts_do_not_name_the_publisher(url, expected):
    assert emitter.tld_country(url) == expected


# ── Un pays est un code de la norme ISO 3166-1, pas deux lettres quelconques ─────────────────────────────────────────

@pytest.mark.parametrize('code', ['BU', 'KA', 'TU', 'KO', 'UC', 'RC'])
def test_two_letters_outside_iso_are_not_a_country(code, client, declared):
    """Relevé du 29/10/2026 : ces codes figuraient dans la liste validée (burkina24, Aswat 24, turkishnavy.net...)."""
    assert client.put('/api/feeds/1', json={'country': code}, headers=ADMIN).status_code == 400   # avant : 200
    rows = fc.propose(FEEDS[:1], {})
    rows[0]['pays_valide'] = code
    assert 'ISO 3166-1' in fc.read_validated(fc.to_csv(rows))['errors'][0]
    table, _ = declared
    table['https://bursadummy.blogspot.com/feeds'] = code
    assert emitter.declared_country('https://bursadummy.blogspot.com/feeds') is None


def test_the_iso_list_is_the_one_the_system_already_keeps():
    assert rf.feed_country({'country': 'xk'}) == ('XK', None)                    # Kosovo : dans la liste des avis
    assert rf.feed_country({'country': 'VA'}) == ('VA', None)                    # Saint-Siège (Vatican News)


# ── Flux institutionnels : le bloc de l'institution, pas de pays (décision de l'auteur du 29/10/2026) ──────────────────

UN_FEED = 'https://news.un.org/feed/subscribe/fr/news/topic/peace-and-security/feed/rss.xml'


def test_an_institutional_feed_carries_its_bloc_and_no_country(client, db):
    codes = {b['code'] for b in client.get('/api/feeds/blocs').get_json()['blocs']}
    assert {'EU', 'UN'} <= codes                                                    # avant : route absente (404)
    r = client.post('/api/feeds', json={'url': UN_FEED, 'name': 'ONU Info', 'bloc': 'un'}, headers=ADMIN)
    assert r.status_code == 201 and db.feeds[-1]['country'] is None
    assert db.feed_blocs == {UN_FEED: 'UN'}                                         # avant : bloc ignoré
    listed = {f['url']: f for f in client.get('/api/feeds').get_json()['feeds']}
    assert listed[UN_FEED]['bloc'] == 'UN' and listed['https://www.nytimes.com/rss']['bloc'] is None


def test_a_bloc_and_a_country_together_are_refused(client, db):
    r = client.post('/api/feeds', json={'url': UN_FEED, 'name': 'ONU', 'bloc': 'UN', 'country': 'US'},
                    headers=ADMIN)
    assert r.status_code == 400 and 'pas de pays' in r.get_json()['error'] and len(db.feeds) == 1
    r = client.put('/api/feeds/1', json={'bloc': 'ASEAN'}, headers=ADMIN)
    assert r.status_code == 400 and 'ASEAN' in r.get_json()['error'] and db.feed_blocs == {}


def test_a_bloc_clears_the_country_and_a_country_clears_the_bloc(client, db):
    url = db.feeds[0]['url']
    db.feeds[0]['country'] = 'US'
    assert client.put('/api/feeds/1', json={'bloc': 'EU'}, headers=ADMIN).status_code == 200
    assert db.feeds[0]['country'] is None and db.feed_blocs == {url: 'EU'}
    assert client.put('/api/feeds/1', json={'country': 'FR'}, headers=ADMIN).status_code == 200
    assert db.feeds[0]['country'] == 'FR' and db.feed_blocs == {}                   # jamais les deux ensemble
    client.put('/api/feeds/1', json={'bloc': 'EU'}, headers=ADMIN)
    assert client.put('/api/feeds/1', json={'url': url + '/v2'}, headers=ADMIN).status_code == 200
    assert db.feed_blocs == {url + '/v2': 'EU'}                                     # l'association suit l'adresse
    assert client.delete('/api/feeds/1', headers=ADMIN).status_code == 200
    assert db.feed_blocs == {}                                                      # et le flux supprimé


def test_the_csv_bloc_column_writes_the_bloc_and_clears_the_country():
    rows = fc.propose(FEEDS, {})
    for r in rows:
        r['bloc_valide'] = {1: 'un'}.get(r['id'], '')
        r['pays_valide'] = {2: 'GE'}.get(r['id'], '')
    parsed = fc.read_validated(fc.to_csv(rows), bloc_codes={'EU', 'UN'})
    assert parsed['blocs'] == [(1, 'UN')] and sorted(parsed['changes']) == [(1, None), (2, 'GE')]
    for r in rows:
        r['pays_valide'] = {1: 'US'}.get(r['id'], '')
    assert 'pas de pays' in fc.read_validated(fc.to_csv(rows))['errors'][0]
    rows = fc.propose(FEEDS, {})
    rows[0]['bloc_valide'] = 'OTAN'
    assert 'OTAN' in fc.read_validated(fc.to_csv(rows), bloc_codes={'EU', 'UN'})['errors'][0]


def test_apply_writes_the_bloc_only_on_commit_and_a_country_removes_it():
    conn = _Conn()
    conn.feeds[2]['country'] = 'FR'
    dry = fc.apply(conn, [(1, None)], blocs=[(1, 'UN')])
    assert dry['changes'] == [{'id': 1, 'nom': 'NYT', 'bloc_avant': None, 'bloc_apres': 'UN'}]
    assert conn.feed_blocs == {} and not conn.committed                             # simulation : rien d'écrit
    fc.apply(conn, [(1, None)], commit=True, blocs=[(1, 'UN')])
    assert conn.feed_blocs == {'https://rss.nytimes.com/w.xml': 'UN'}
    done = fc.apply(conn, [(1, 'US')], commit=True)['changes']
    assert {'id': 1, 'nom': 'NYT', 'bloc_avant': 'UN', 'bloc_apres': None} in done
    assert conn.feed_blocs == {} and conn.feeds[0]['country'] == 'US'


def test_a_dash_clears_a_country_or_a_bloc_that_an_empty_cell_leaves_in_place():
    """Relevé du 31/10/2026 : après l'application de la liste, 7 flux gardaient EU ou INT (r/BBCNEWS, audioboom...),
    parce qu'une cellule vide ne change rien et qu'aucune valeur ne savait effacer."""
    rows = fc.propose(FEEDS, {})
    for r in rows:
        r['pays_valide'] = {3: '-', 2: ''}.get(r['id'], '')
    parsed = fc.read_validated(fc.to_csv(rows))
    assert parsed['errors'] == [] and parsed['changes'] == [(3, None)]                  # avant : erreur ISO
    conn = _Conn()
    conn.feed_blocs['https://civil.ge/feed'] = 'UN'
    fc.apply(conn, parsed['changes'], commit=True)
    assert conn.feeds[2]['country'] is None and conn.feeds[1]['country'] is None          # vide : inchangé
    for r in rows:
        r['pays_valide'], r['bloc_valide'] = '', {2: '-'}.get(r['id'], '')
    parsed = fc.read_validated(fc.to_csv(rows))
    assert parsed['errors'] == [] and parsed['blocs'] == [(2, None)]
    fc.apply(conn, [], commit=True, blocs=parsed['blocs'])
    assert conn.feed_blocs == {}                                                        # bloc retiré
