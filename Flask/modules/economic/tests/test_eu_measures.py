"""
Mesures datées tirées des actes de l'UE (décisions de l'auteur du 25/10/2026 : charge inversée à 48 heures, poids =
variation en équivalent ad valorem / 25 points, sans prix mesuré pas de poids, règle de signe par origine, rendez-vous
sans direction, journal des décisions).

Les actes sont les vrais XHTML de Cellar (fixtures). Les prix de l'urée et du DAP et le change EUR/USD sont des
doublures construites ici : elles prouvent la règle, pas les poids réels, que donne sur le serveur
`redis-cli GET economic:eu_measures:active`. Les poids attendus sont calculés à la main dans les commentaires.
"""

import gzip
import json
import os
from datetime import datetime, timedelta

import pytest
from flask import Flask
from flask_login import LoginManager, UserMixin

from Flask.lib.omega_graph import scheduled_measures
from Flask.modules.economic import eu_acts as ea
from Flask.modules.economic import eu_measures as em

_F = os.path.join(os.path.dirname(__file__), 'fixtures')
NOW = datetime(2026, 10, 25, 4, 0)
PRICES = {'urea': {'value': 400.0, 'period': '2026-09'}, 'dap': {'value': 650.0, 'period': '2026-09'}}
FX = {'usd_per_eur': 1.08, 'date': '2026-10-24'}


def _ext(celex, ref):
    with gzip.open(os.path.join(_F, f'cellar_{celex}.xhtml.gz'), 'rt', encoding='utf-8') as f:
        x = ea.extract(f.read())
    x.update(celex=celex, url=f'https://publications.europa.eu/resource/celex/{celex}', reference=ref)
    return x


INDEX = {'2025/1227': _ext('32025R1227', '2025/1227'), '2026/1455': _ext('32026R1455', '2026/1455')}


def _build(schedule=(), journal=(), state=None, now=NOW, prices=PRICES, fx=FX):
    return em.build(INDEX, prices, fx, list(schedule), list(journal), state or {}, now=now)


def test_the_weight_is_the_duty_change_in_ad_valorem_points_over_25():
    out, _ = _build()
    by_id = {m['id']: m for m in out['pending']}
    first = by_id['eu_32025R1227_1_3102_2025-07-01_nitrogen']
    # 400 $/t ÷ 1,08 = 370,37 €/t ; 40 €/t = 10,80 points ; 10,80 / 25 = 0,432
    assert (first['delta_pts'], first['weight'], first['direction']) == (10.8, 0.432, 'hausse')
    assert first['origins'] == ['BY', 'RU'] and first['price']['eur_t'] == 370.37
    second = by_id['eu_32025R1227_1_3102_2026-07-01_nitrogen']
    assert (second['delta_eur_t'], second['delta_pts'], second['weight']) == (20.0, 5.4, 0.216)   # 60 − 40 €/t
    last = by_id['eu_32025R1227_1_3102_2028-07-01_nitrogen']
    assert (last['delta_eur_t'], last['weight']) == (235.0, 1.0)                   # 315 − 80 = 235 €/t : 63 points
    compound = by_id['eu_32025R1227_1_3105_2025-07-01_phosphate']
    assert compound['price']['series'] == 'dap' and compound['weight'] == 0.299    # 45 / (650 / 1,08) = 7,48 pts


def test_without_a_measured_price_or_rate_there_is_no_weight():
    out, _ = _build(prices={'urea': PRICES['urea']})
    unweighted = {m['id']: m for m in out['unweighted']}
    assert unweighted['eu_32025R1227_1_3105_2025-07-01_phosphate']['weight_reason'] == 'prix phosphate non mesuré'
    assert unweighted['eu_32025R1227_1_3105_2025-07-01_phosphate']['weight'] is None
    out, _ = _build(fx=None)
    assert out['pending'] == [] and {m['weight_reason'] for m in out['unweighted']} == {'change EUR/USD non mesuré'}


def test_a_measure_enters_by_itself_after_48_hours_of_review():
    out, state = _build()
    assert out['measures'] == [] and len(out['pending']) == 8
    assert out['pending'][0]['review_until'] == (NOW + timedelta(hours=48)).isoformat()
    out, state = _build(state=state, now=NOW + timedelta(hours=47))
    assert out['measures'] == []                                                    # détection gardée : 47 h
    out, _ = _build(state=state, now=NOW + timedelta(hours=48))
    assert len(out['measures']) == 8 and {m['status'] for m in out['measures']} == {em.CLASS_ENTERED}


def test_the_authors_schedule_prevails_and_the_gap_is_logged():
    out, _ = _build(schedule=scheduled_measures())
    assert out['measures'] == out['pending'] == [] and len(out['superseded']) == 8
    gaps = {c['id'].split('_', 3)[3]: (c['auto'], c['human']) for c in out['comparisons']}
    assert gaps['3102_2026-07-01_nitrogen'] == (0.216, 0.6) and gaps['3102_2028-07-01_nitrogen'] == (1.0, 1.0)
    assert out['journal']['comparisons'] == 8 and out['journal']['mean_abs_gap'] is not None


def test_decisions_confirm_correct_or_reject_with_a_reason():
    first = 'eu_32025R1227_1_3102_2025-07-01_nitrogen'
    second = 'eu_32025R1227_1_3102_2026-07-01_nitrogen'
    journal = [{'id': first, 'action': 'correct', 'weight': 0.6, 'reason': 'stockage observé en juin 2025'},
               {'id': second, 'action': 'reject', 'reason': 'test'}]
    out, _ = _build(journal=journal)
    corrected = next(m for m in out['measures'] if m['id'] == first)
    assert (corrected['weight'], corrected['auto_weight'], corrected['status']) == (0.6, 0.432, 'corrigée')
    assert [m['id'] for m in out['rejected']] == [second]
    assert {(c['id'], c['auto'], c['human']) for c in out['comparisons']} == {(first, 0.432, 0.6), (second, 0.216, 0.0)}
    assert em.validate_decision({'action': 'reject'})[1] == 'raison obligatoire (elle est consignée)'
    assert em.validate_decision({'action': 'correct', 'reason': 'x', 'weight': 1.5})[1] is not None
    assert em.validate_decision({'action': 'approve', 'reason': 'x'})[1] is not None


def test_rendezvous_are_dated_without_direction():
    out, _ = _build()
    rdv = {(r['date'], r['act'], r['article']) for r in out['rendezvous']}
    assert {('2026-12-01', '2026/1455', '3'), ('2026-12-31', '2026/1455', '3'), ('2027-01-02', '2026/1455', '7')} <= rdv
    r = next(r for r in out['rendezvous'] if r['date'] == '2026-12-31')
    assert set(r['products']) == {'nitrogen', 'phosphate', 'potash'} and 'wheat' in r['crops']
    assert all('weight' not in r and 'direction' not in r for r in out['rendezvous'])
    assert not any(r['date'] < '2026-10-25' for r in out['rendezvous'])            # passés : rien


# ── Route super-administrateur ─────────────────────────────────────────────────────────────────────────────────────

class _User(UserMixin):
    def __init__(self, uid, superadmin=False):
        self.id, self.is_superadmin, self.email = uid, superadmin, f'u{uid}@test'


class _Redis:
    def __init__(self):
        self.store = {}

    def get(self, k):
        return self.store.get(k)

    def setex(self, k, ttl, v):
        self.store[k] = v


@pytest.fixture
def client(monkeypatch, tmp_path):
    from Flask.modules.economic.routes_eu_measures import create_eu_measures_blueprint
    from Flask.tasks import eu_measures_tasks as t
    rc = _Redis()
    rc.store[ea.REDIS_KEY] = json.dumps({'2025/1227': ea.index_entry(INDEX['2025/1227'])})
    rc.store['economic:agri_inputs:signals'] = json.dumps({'prices': PRICES})
    monkeypatch.setattr('Flask.utils.redis_cache.redis_conn', lambda: rc)
    monkeypatch.setattr(t, 'store_dir', lambda: str(tmp_path))
    monkeypatch.setattr(t, 'eurusd', lambda now: FX)
    monkeypatch.setattr('Flask.lib.omega_graph.scheduled_measures', lambda path=None: [])
    t.refresh(rc, str(tmp_path), FX, NOW)
    app = Flask(__name__)
    app.secret_key = 'test'
    lm = LoginManager(app)
    lm.request_loader(lambda req: {'user': _User(1), 'admin': _User(2, True)}.get(req.headers.get('X-Test-User')))
    app.register_blueprint(create_eu_measures_blueprint())
    return app.test_client(), rc, tmp_path


def test_only_the_superadmin_reads_and_decides(client):
    c, rc, folder = client
    assert c.get('/economic/api/eu-measures').status_code == 401
    assert c.get('/economic/api/eu-measures', headers={'X-Test-User': 'user'}).status_code == 403
    ok = c.get('/economic/api/eu-measures', headers={'X-Test-User': 'admin'})
    assert ok.status_code == 200 and len(ok.get_json()['pending']) == 8
    mid = 'eu_32025R1227_1_3102_2025-07-01_nitrogen'
    url = f'/economic/api/eu-measures/{mid}/decision'
    assert c.post(url, json={'action': 'reject', 'reason': 'x'},
                  headers={'X-Test-User': 'user'}).status_code == 403
    assert c.post(url, json={'action': 'reject'}, headers={'X-Test-User': 'admin'}).status_code == 400
    assert c.post('/economic/api/eu-measures/inconnue/decision', json={'action': 'reject', 'reason': 'x'},
                  headers={'X-Test-User': 'admin'}).status_code == 404
    done = c.post(url, json={'action': 'correct', 'weight': 0.6, 'reason': 'stockage de juin 2025'},
                  headers={'X-Test-User': 'admin'})
    assert done.status_code == 200 and done.get_json()['decision']['by'] == 'u2@test'
    line = json.loads(open(folder / 'decisions.jsonl', encoding='utf-8').read().splitlines()[0])
    assert (line['id'], line['action'], line['weight']) == (mid, 'correct', 0.6)
    published = json.loads(rc.store[em.REDIS_KEY])
    assert next(m for m in published['measures'] if m['id'] == mid)['status'] == 'corrigée'
