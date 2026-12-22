"""
Actes de l'UE lus par Cellar : les trois textes sont les vraies versions XHTML du Journal officiel servies par Cellar
le 25/10/2026 (fixtures compressées) ; aucune valeur attendue n'est produite par le code testé. Le barème du règlement
2025/1227 est comparé à la lecture humaine de l'échéancier (`scheduled_measures.json`). Doublures : un faux Cellar
(échec, page vide) et un faux Redis. Sur le serveur : `redis-cli GET economic:eu_acts:index`.
"""

import gzip
import json
import os
from datetime import datetime

from Flask.lib.omega_graph import scheduled_measures
from Flask.modules.economic import eu_acts as ea

_F = os.path.join(os.path.dirname(__file__), 'fixtures')


def _act(celex):
    with gzip.open(os.path.join(_F, f'cellar_{celex}.xhtml.gz'), 'rt', encoding='utf-8') as f:
        return f.read()


R1227, R1455, R1384 = _act('32025R1227'), _act('32026R1455'), _act('32026R1384')


def test_celex_numbers():
    assert ea.celex_for('2026/1455') == '32026R1455' and ea.celex_for('2019/159') == '32019R0159'
    assert ea.celex_for('règlement 2026') is None


def test_the_fertiliser_schedule_read_automatically_matches_the_human_reading():
    x = ea.extract(R1227)
    assert x['success'] and x['number'] == '2025/1227' and x['act_date'] == '2025-06-17'
    assert x['oj_date'] == '2025-06-20' and x['countries_mentioned'] == ['BY', 'RU']
    steps = {(d['cn'][:4], d['from'], d['specific_eur_t']) for d in x['duties']}
    human = {('3102' if p == 'nitrogen' else '3105', m['date'], None) for m in scheduled_measures()
             for p in m['products']}
    assert {(cn, start) for cn, start, _ in steps} == {(cn, start) for cn, start, _ in human}
    assert sorted(eur for cn, _, eur in steps if cn == '3102') == [40, 60, 80, 315]
    assert sorted(eur for cn, _, eur in steps if cn == '3105') == [45, 70, 95, 430]      # pas 430 pour les azotés
    assert all(d['ad_valorem_pct'] == 6.5 for d in x['duties'])
    assert [d['date'] for d in x['application']] == ['2025-07-20']          # annexe I (droit de 50 %), art. 4
    assert x['annex_chapters']['II'] == ['31'] and 'engrais' in x['channel_topics']


def test_the_us_regulation_gives_its_dates_rendezvous_and_scope():
    x = ea.extract(R1455)
    assert x['number'] == '2026/1455' and x['countries_mentioned'] == ['US']
    assert {(d['date'], d['role']) for d in x['application'] if d['article'] == '8'} == {
        ('2026-07-01', 'début'), ('2029-12-31', 'fin')}
    rdv = {(d['date'], d['article']) for d in x['rendezvous']}
    assert {('2026-12-01', '3'), ('2026-12-31', '3'), ('2027-01-02', '7')} <= rdv   # rapport, test acier, bilans
    assert x['duties'][0]['ad_valorem_pct'] == 0.0 and x['duties'][0]['article'] == '1'
    assert {'27', '31', '72', '87'} <= set(x['annex_chapters']['I'])
    assert x['channel_topics'] == ['engrais', 'énergie', 'agriculture']
    assert 'acier et aluminium' in x['out_of_channel_topics']
    assert not any(d['date'] < '2026-01-01' for d in x['rendezvous'])       # considérants (2025) exclus


def test_the_steel_regulation_is_out_of_the_channel_and_dated():
    x = ea.extract(R1384)
    assert x['number'] == '2026/1384' and x['annex_chapters'] == {'I': ['72', '73'], 'II': ['72', '73']}
    assert x['channel_topics'] == [] and x['out_of_channel_topics'] == ['acier et aluminium']
    assert x['duties'] == [d for d in x['duties'] if d['ad_valorem_pct'] == 50.0]   # droit hors contingent
    starts = {d['date'] for d in x['application'] if d['article'] == '14'}
    assert {'2026-07-01', '2026-10-01', '2027-10-01'} <= starts              # « melt and pour » au 1er octobre
    assert ('2026-08-31', '4') in {(d['date'], d['article']) for d in x['rendezvous']}


def test_a_failed_or_empty_reading_is_said():
    def down(url):
        raise ConnectionError('503')
    ext, xhtml = ea.fetch_act('32026R1455', down, now=datetime(2026, 10, 25))
    assert ext['success'] is False and '503' in ext['error'] and xhtml is None
    ext, _ = ea.fetch_act('32026R1455', lambda url: ('<html><body>Maintenance</body></html>', url))
    assert ext['success'] is False and 'structure' in ext['error']
    assert ea.read_and_store('pas un numéro', down, None)['success'] is False
    assert ea.summary_line({'success': False, 'error': 'Cellar : 503'}) == 'lecture Cellar en échec : Cellar : 503'


def test_an_act_is_stored_with_its_provenance(tmp_path):
    ext = ea.read_and_store('2026/1455', lambda url: (R1455, 'cellar://manifestation'), str(tmp_path),
                            now=datetime(2026, 10, 25))
    assert ext['success'] and ext['celex'] == '32026R1455' and ext['manifestation'] == 'cellar://manifestation'
    with gzip.open(ext['stored'], 'rt', encoding='utf-8') as f:
        assert f.read() == R1455
    prov = json.load(open(tmp_path / 'SOURCES' / 'UE_Actes' / 'PROVENANCE.json', encoding='utf-8'))
    assert prov['category'] == 'ue_actes' and 'Cellar' in prov['source']
    assert json.load(open(tmp_path / 'SOURCES' / 'UE_Actes' / '2026' / '32026R1455.json'))['number'] == '2026/1455'


class _Redis:
    def __init__(self):
        self.store = {}

    def get(self, k):
        return self.store.get(k)

    def setex(self, k, ttl, v):
        self.store[k] = v


def test_the_watch_reads_each_cited_act_once(monkeypatch, tmp_path):
    from Flask.tasks import trade_measures_tasks as t
    calls = []

    def cellar(url):
        calls.append(url)
        return R1455, url

    monkeypatch.setattr(t, '_fetch_act', cellar)
    monkeypatch.setattr(t, '_base_dir', lambda: str(tmp_path))
    rc = _Redis()
    item = {'regulations': ['2026/1455']}
    t.read_acts(rc, [item])
    assert len(calls) == 1 and item['acts'][0].startswith('2026/1455 : application 2026-07-01')
    t.read_acts(rc, [{'regulations': ['2026/1455']}])
    assert len(calls) == 1                                                    # déjà lu : index
    assert json.loads(rc.store[ea.REDIS_KEY])['2026/1455']['class'] == ea.EXTRACT_CLASS


def test_acts_cited_before_the_first_reading_or_only_in_the_schedule_are_read(monkeypatch, tmp_path):
    """Défaut constaté sur le serveur le 25/10/2026 (index vide après déploiement) : seuls les actes des annonces
    nouvelles étaient lus ; ceux des annonces déjà vues (2026/1455) et ceux de l'échéancier, jamais cités par numéro
    dans l'annonce (2025/1227), ne l'étaient jamais."""
    from Flask.tasks import trade_measures_tasks as t
    calls = []
    acts = {'32026R1455': R1455, '32025R1227': R1227}
    monkeypatch.setattr(t, '_fetch_act', lambda url: (calls.append(url) or acts[url.rsplit('/', 1)[1]], url))
    monkeypatch.setattr(t, '_base_dir', lambda: str(tmp_path))
    payload = {'new': [], 'items': [{'candidate': True, 'known': False, 'regulations': ['2026/1455']},
                                    {'candidate': False, 'known': False, 'regulations': ['2025/2650']}]}
    rc = _Redis()
    t.read_acts(rc, t.acts_to_read(payload, scheduled_measures()))
    index = json.loads(rc.store[ea.REDIS_KEY])
    assert set(index) == {'2026/1455', '2025/1227'} and all(e['success'] for e in index.values())
    assert len(calls) == 2                                                   # l'annonce non candidate n'est pas lue
