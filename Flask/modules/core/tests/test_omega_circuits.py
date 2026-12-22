"""
Circuits OMEGA : promotion des correlations, rattachement des chaines causales au
graphe, chaines actuelles nees d'une analogie historique (III-3), plafonds leves.
"""

import json
from datetime import datetime, timedelta

import pytest

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
from Flask.lib import omega_engine, omega_graph, omega_resonance


@pytest.fixture
def arch(tmp_path, monkeypatch):
    """Base Archiviste temporaire, semee comme en production."""
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    seed_all_chains(db)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    return db


def _chain(db, chain_id):
    rows = db.search_causal_chains(chain_id=chain_id, include_expired=True, limit=1)
    return rows[0] if rows else None


# ── Rattachement par le texte ────────────────────────────────────────────────

def test_generic_words_no_longer_link_unrelated_nodes():
    nodes = [
        {'id': 'media_15', 'type': 'media', 'value': 0.7,
         'label': "Côte D'Ivoire · Journée Mondiale Du Cœur",
         'blurb': "Cluster narratif: Côte D'Ivoire, Journée Mondiale Du Cœur, Institut De Cardiologie."},
        {'id': 'eco_tankan_mfg', 'type': 'market', 'value': 0.5, 'label': 'TANKAN Mfg +22',
         'blurb': 'Enquete trimestrielle BOJ — indicateur leader sentiment entreprises japonaises.'},
        {'id': 'media_ormuz', 'type': 'media', 'value': 0.6, 'label': "Détroit d'Ormuz",
         'blurb': "Tensions Iran : trafic petrolier dans le detroit d'Ormuz."},
    ]
    m = omega_graph._NodeMatcher(nodes)
    assert m.best('Quadruplement prix petrole → stagflation mondiale → recession') is None
    assert m.best('Pandemie mondiale → confinements → arret economie reelle') is None
    assert m.best('Surévaluation massive des entreprises tech sans profits') is None
    assert m.best('Tension militaire detroit Ormuz (Iran/US/Israel)') == 'media_ormuz'
    # Mots-cles de la chaine : un mot-cle suffit, une expression doit etre entiere
    cluster = [{'id': 'media_cmr', 'type': 'media', 'value': 0.6, 'label': 'Cameroon',
                'blurb': 'Environmental And Trade Policies In The Congo Basin'},
               {'id': 'carry_node', 'type': 'finance', 'value': 0.4, 'label': 'Carry Pressure',
                'blurb': 'Carry trade : pression sur le yen'}]
    m2 = omega_graph._NodeMatcher(cluster)
    assert m2.best('Hausse brutale du yen', keywords=['carry trade']) == 'carry_node'
    assert m2.best('Levier financier', keywords=['carry trade', 'margin call']) == 'carry_node'
    assert omega_graph._NodeMatcher(cluster[:1]).best('Levier', keywords=['carry trade']) is None


def test_taiwan_chain_reaches_the_semiconductor_sector():
    """Escalade a Taiwan → rupture semi-conducteurs → secteur suivi par Flux Strategiques."""
    sector = {'id': 'sector_semiconductors', 'type': 'demand', 'value': 0.4,
              'label': 'Semiconductors',
              'blurb': f"Secteur {omega_graph._SECTOR_LABELS_FR['semiconductors']} (semiconductors) : "
                       "dépend de 3 matériaux critiques (GALLIUM, GERMANIUM, TERBIUM)."}
    m = omega_graph._NodeMatcher([sector])
    assert m.best('Rupture chaine semi-conducteurs → crash tech mondial',
                  keywords=['Taiwan', 'Chine', 'semi-conducteur', 'TSMC']) == 'sector_semiconductors'
    assert 'semiconducteur' in omega_graph._match_tokens('semi-conducteurs')


def test_series_resolver_ignores_chain_nodes_and_identifiers():
    nodes = [{'id': 'causal_crisis_oil_1973', 'type': 'causal', 'label': 'Embargo OPEP',
              'blurb': 'petrole'},
             {'id': 'causal_x', 'type': 'causal', 'label': 'gold_price'}]
    ids = {n['id'] for n in nodes}
    resolve = omega_graph._make_series_resolver(nodes, ids, {})
    assert resolve('oil_brent') == 'res_oil_brent'
    assert resolve('gold_price') == 'res_gold_price'
    fresh = [nodes[0], {'id': 'mkt_brent', 'type': 'market', 'label': 'Brent Crude'}]
    resolve = omega_graph._make_series_resolver(fresh, {n['id'] for n in fresh}, {})
    assert resolve('oil_brent') == 'mkt_brent'


# ── Promotion des correlations stables ──────────────────────────────────────

class _Rc:
    def incr(self, key):
        return 5

    def expire(self, *a):
        pass

    def scan(self, cursor, match=None, count=None):
        return 0, []

    def delete(self, *a):
        pass


def _promote(monkeypatch, correlations):
    monkeypatch.setattr(omega_resonance, 'redis_get', lambda key: correlations)
    monkeypatch.setattr(omega_resonance, 'redis_conn', lambda: _Rc())
    return omega_resonance.promote_stable_correlations()


def test_synchronous_correlation_is_a_pair_not_a_self_loop(arch, monkeypatch):
    res = _promote(monkeypatch, [{'series_a': 'gold_price', 'series_b': 't10y2y_spread',
                                  'rho': -0.94, 'lag_days': 0, 'leader': None}])
    assert res['promoted'] == 1
    chain = arch.search_causal_chains(mechanism='omega_resonance:gold_price:t10y2y_spread')[0]
    assert (chain['cause'], chain['effect']) == ('gold_price', 't10y2y_spread')
    ex = chain['historical_examples'][0]
    assert (ex['relation'], ex['direction'], ex['lag_days']) == ('co_movement', 'negative', 0)


def test_lagged_correlation_keeps_its_leader(arch, monkeypatch):
    _promote(monkeypatch, [{'series_a': 'fear_and_greed', 'series_b': 'copper',
                            'rho': -0.83, 'lag_days': -2, 'leader': 'copper'}])
    chain = arch.search_causal_chains(mechanism='omega_resonance:fear_and_greed:copper')[0]
    assert (chain['cause'], chain['effect']) == ('copper', 'fear_and_greed')
    ex = chain['historical_examples'][0]
    assert (ex['relation'], ex['lag_days']) == ('precedes', 2)


def test_existing_self_loops_are_repaired(arch):
    arch.save_causal_chain({
        'chain_id': 'old_loop', 'cause': 'oil_brent', 'effect': 'oil_brent',
        'mechanism': 'omega_resonance:oil_brent:dgs10', 'confidence': 0.6,
        'source_type': 'discovered', 'historical_examples': [{'rho': 0.75, 'lag_days': 0}]})
    assert arch.repair_self_loop_chains() == 1
    chain = _chain(arch, 'old_loop')
    assert (chain['cause'], chain['effect']) == ('oil_brent', 'dgs10')
    assert chain['historical_examples'][0]['relation'] == 'co_movement'
    assert arch.repair_self_loop_chains() == 0


# ── III-3 : precedent reconnu → chaine actuelle par analogie ────────────────

def _validation(severity='high', reliability=0.85):
    return {'details': [{
        'metric': 'brent', 'severity': severity, 'status': 'precedent_found',
        'variation': {'label': 'Brent Crude', 'pct_change': 6.2, 'type': 'numeric'},
        'local_documents': 3, 'external_results': 0, 'external_sources': [],
        'analogue': {'chain_id': 'crisis_oil_1973', 'cause': 'Embargo OPEP',
                       'effect': 'Quadruplement prix petrole → stagflation',
                       'mechanism': 'E', 'source_type': 'historical', 'reliability': reliability,
                       'keywords': ['OPEP', 'petrole'], 'asset_classes': ['commodity']},
    }]}


def test_precedent_becomes_a_current_chain_expiring_after_two_weeks(arch):
    now = datetime(2026, 10, 1, 20, 0)
    rec = omega_engine.record_analogy_chains(_validation(), db=arch, now=now)
    assert len(rec) == 1
    chain = _chain(arch, rec[0]['chain_id'])
    assert chain['source_type'] == 'analogy'
    assert chain['confidence'] == pytest.approx(0.85 * 0.8)          # fiabilite x severite
    assert chain['effect'].startswith('Quadruplement prix petrole')
    assert 'Brent Crude' in chain['cause'] and '+6.2' in chain['cause']
    ex = chain['historical_examples'][0]
    assert ex['analogue_chain_id'] == 'crisis_oil_1973' and ex['year'] == '1973'
    assert ex['description'].startswith('Analogie avec')
    assert datetime.fromisoformat(chain['expires_at']) == now + timedelta(days=14)


def test_reconfirmation_extends_and_absence_expires(arch):
    first = datetime(2026, 10, 1)
    cid = omega_engine.record_analogy_chains(_validation(), db=arch, now=first)[0]['chain_id']
    omega_engine.record_analogy_chains(_validation('critical'), db=arch, now=first + timedelta(days=10))
    chain = _chain(arch, cid)
    assert datetime.fromisoformat(chain['expires_at']) == first + timedelta(days=24)
    assert chain['confidence'] == pytest.approx(0.85)
    # Toujours actives aujourd'hui (horloge reelle) : seule une date passee expire
    arch._get_connection().execute(
        "UPDATE causal_chains SET expires_at = ? WHERE chain_id = ?",
        ((datetime.now() - timedelta(days=1)).isoformat(), cid))
    arch._get_connection().commit()
    assert not arch.search_causal_chains(chain_id=cid)
    assert arch.search_causal_chains(chain_id=cid, include_expired=True)


def test_analogue_is_a_documented_chain_found_in_french_texts(arch, monkeypatch):
    import Flask.utils.redis_cache as rcache
    monkeypatch.setattr(rcache, 'redis_get', lambda key: None)
    # Une correlation promue qui parle de petrole ne doit pas servir d'analogue
    arch.save_causal_chain({
        'chain_id': 'disc_oil', 'cause': 'flux_risk_global', 'effect': 'oil_brent',
        'mechanism': 'omega_resonance:flux_risk_global:oil_brent', 'confidence': 0.99,
        'source_type': 'discovered', 'keywords': ['oil_brent', 'petrole']})
    omega_engine.record_analogy_chains(_validation(), db=arch)      # une analogie existe deja
    changes = [{'key': 'brent', 'label': 'Brent Crude', 'severity': 'high',
                'pct_change': 6.2, 'abs_change': 0, 'type': 'numeric'}]
    res = omega_engine.validate_with_archiviste(changes, 'ESCALATING')
    d = res['details'][0]
    assert d['status'] == 'precedent_found'
    assert d['analogue']['chain_id'] in ('crisis_oil_1973', 'crisis_ukraine_2022', 'op_ormuz_oil')
    assert d['analogue']['source_type'] in ('historical', 'seeded')
    rec = omega_engine.record_analogy_chains(res, db=arch)
    assert rec and rec[0]['historical_examples'][0]['analogue_chain_id'] == d['analogue']['chain_id']


# ── Graphe : integration des chaines, plafonds leves ────────────────────────

def test_graph_integrates_discovered_and_analogy_chains(arch, monkeypatch):
    import Flask.utils.redis_cache as rcache
    arch.save_causal_chain({
        'chain_id': 'disc_lead', 'cause': 'copper', 'effect': 'fear_and_greed',
        'mechanism': 'omega_resonance:fear_and_greed:copper', 'confidence': 0.6,
        'source_type': 'discovered',
        'historical_examples': [{'relation': 'precedes', 'rho': -0.83, 'lag_days': 2}]})
    arch.save_causal_chain({
        'chain_id': 'disc_sync', 'cause': 'gold_price', 'effect': 't10y2y_spread',
        'mechanism': 'omega_resonance:gold_price:t10y2y_spread', 'confidence': 0.6,
        'source_type': 'discovered',
        'historical_examples': [{'relation': 'co_movement', 'rho': -0.94, 'lag_days': 0}]})
    analogy_id = omega_engine.record_analogy_chains(_validation(), db=arch)[0]['chain_id']

    store = {
        'omega:latest': {'metrics': {'brent': {'level': 'HIGH', 'pct_change': 6.2}}},
        'omega:resonance:correlations': [],
    }
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)

    g = omega_graph.build_omega_graph()
    links = g['links']

    def has(src, tgt, ltype):
        return any(l['source'] == src and l['target'] == tgt and l['type'] == ltype for l in links)

    a = f'causal_{analogy_id}'
    assert has('mkt_brent', a, 'causal_trigger')                       # variation d'aujourd'hui
    assert has(a, 'causal_crisis_oil_1973', 'causal_historical')        # heritage historique
    lead = [l for l in links if l['source'] == 'causal_disc_lead' and l['type'] == 'causal_effect']
    assert lead and lead[0]['rho'] == -0.83 and lead[0]['direction'] == 'negative'
    assert has('res_copper', 'causal_disc_lead', 'causal_trigger')
    sync = [l for l in links if l['source'] == 'causal_disc_sync']
    assert {l['type'] for l in sync} == {'resonates_with'} and len(sync) == 2
    assert not any(l['source'] == l['target'] for l in links)
    assert g['meta']['analogy_count'] == 1 and g['meta']['causal_historical_count'] == 1
    causal_nodes = [n for n in g['nodes'] if n['type'] == 'causal']
    assert len(causal_nodes) == g['meta']['causal_chain_count'] >= 29   # toutes les chaines, sans plafond
    json.dumps(g)


def test_monthly_ingestion_passes_the_database(monkeypatch, tmp_path):
    from Flask.archiviste_v4.core import document_ingester
    from Flask.tasks import scheduled_tasks
    seen = {}

    def fake_ingest(db, sources_dir):
        seen['args'] = (db, sources_dir)
        return {'ingested': 2, 'total_sections': 40}

    (tmp_path / 'SOURCES').mkdir()
    monkeypatch.setenv('GEOPOL_BASE_DIR', str(tmp_path))
    monkeypatch.setattr(document_ingester, 'ingest_sources_directory', fake_ingest)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: 'db')

    class _App:
        def app_context(self):
            import contextlib
            return contextlib.nullcontext()

    monkeypatch.setattr(scheduled_tasks, '_get_app', lambda: _App())
    res = scheduled_tasks.archiviste_ingest_local_sources.run()
    assert seen['args'][0] == 'db'
    assert (res['files_processed'], res['sections_added']) == (2, 40)
