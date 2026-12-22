"""
Validation manuelle des chaines causales (bouton du graphe OMEGA) : le retour
d'experience est enregistre, renvoye a l'interface, et survit a la reecriture des
chaines (re-ensemencement, analogie reconfirmee a chaque balayage).
"""

from datetime import datetime

import pytest
from flask import Flask

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
from Flask.lib import omega_engine


@pytest.fixture
def arch(tmp_path, monkeypatch):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    seed_all_chains(db)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    return db


@pytest.fixture
def client(arch):
    from Flask.archiviste_v4.routes.api_routes import create_archiviste_routes
    app = Flask(__name__)
    app.register_blueprint(create_archiviste_routes(None), url_prefix='/archiviste-v4/api')
    return app.test_client()


def test_feedback_survives_reseeding(arch):
    base = arch.get_causal_chain('crisis_oil_1973')['confidence']
    assert arch.validate_causal_chain('crisis_oil_1973', True)
    assert arch.validate_causal_chain('crisis_oil_1973', True)
    validated_at = arch.get_causal_chain('crisis_oil_1973')['last_validated']
    seed_all_chains(arch)
    chain = arch.get_causal_chain('crisis_oil_1973')
    assert (chain['validation_count'], chain['invalidation_count']) == (2, 0)
    assert chain['confidence'] == pytest.approx(min(0.99, base + 0.04))
    assert chain['last_validated'] == validated_at        # une reecriture n'est pas une validation


def test_invalidated_analogy_stays_invalidated_when_reconfirmed(arch):
    validation = {'details': [{
        'metric': 'brent', 'severity': 'high', 'status': 'precedent_found',
        'variation': {'label': 'Brent Crude', 'pct_change': 6.2, 'type': 'numeric'},
        'analogue': {'chain_id': 'crisis_oil_1973', 'cause': 'Embargo OPEP',
                     'effect': 'Quadruplement prix petrole', 'mechanism': 'E',
                     'source_type': 'historical', 'reliability': 0.85},
    }]}
    cid = omega_engine.record_analogy_chains(validation, db=arch, now=datetime(2026, 10, 1))[0]['chain_id']
    arch.validate_causal_chain(cid, False)
    arch.validate_causal_chain(cid, False)
    omega_engine.record_analogy_chains(validation, db=arch, now=datetime(2026, 10, 2))
    chain = arch.get_causal_chain(cid)
    assert chain['invalidation_count'] == 2
    assert chain['confidence'] == pytest.approx(0.85 * 0.8 - 0.06)   # et non 0,68 a nouveau


def test_route_returns_the_recorded_counts(client):
    resp = client.post('/archiviste-v4/api/causal-chains/validate',
                       json={'chain_id': 'crisis_oil_1973', 'validated': True})
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['success'] and body['chain']['validation_count'] == 1
    assert isinstance(body['chain']['confidence'], float)
    resp = client.post('/archiviste-v4/api/causal-chains/validate',
                       json={'chain_id': 'crisis_oil_1973', 'validated': 'false'})
    assert resp.get_json()['chain']['invalidation_count'] == 1     # « false » n'est pas une validation


def test_route_explains_refusals(client):
    unknown = client.post('/archiviste-v4/api/causal-chains/validate',
                          json={'chain_id': 'disparue', 'validated': True})
    assert unknown.status_code == 404 and 'inconnue' in unknown.get_json()['error']
    bad = client.post('/archiviste-v4/api/causal-chains/validate',
                      json={'chain_id': 'crisis_oil_1973', 'validated': 'peut-etre'})
    assert bad.status_code == 400
    empty = client.post('/archiviste-v4/api/causal-chains/validate', data='x',
                        content_type='text/plain')
    assert empty.status_code == 400


def test_expired_analogy_details_stay_readable(arch, client):
    arch._get_connection().execute(
        "UPDATE causal_chains SET expires_at = '2000-01-01' WHERE chain_id = 'crisis_oil_1973'")
    arch._get_connection().commit()
    assert client.get('/archiviste-v4/api/causal-chains?chain_id=crisis_oil_1973').get_json()['total'] == 0
    resp = client.get('/archiviste-v4/api/causal-chains?chain_id=crisis_oil_1973&include_expired=1')
    assert resp.get_json()['total'] == 1


def test_graph_nodes_carry_their_validation_counts(arch, monkeypatch):
    import Flask.utils.redis_cache as rcache
    from Flask.lib import omega_graph
    monkeypatch.setattr(rcache, 'redis_get', lambda key: None)
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: None)
    arch.validate_causal_chain('crisis_oil_1973', True)
    graph = omega_graph.build_omega_graph()
    node = next(n for n in graph['nodes'] if n['id'] == 'causal_crisis_oil_1973')
    assert (node['validation_count'], node['invalidation_count']) == (1, 0)
