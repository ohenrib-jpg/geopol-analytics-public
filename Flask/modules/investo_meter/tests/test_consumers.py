"""
Consommateurs des caches Investo (Trade-Bot, OMEGA, route /api/assets) :
ils doivent lire les champs que le service ecrit reellement.
"""

import json
import types

import pytest


def _env(value):
    return types.SimpleNamespace(value=value)


# ------------------------------------------------------------------ Trade-Bot

def test_heatmap_summary_ranks_countries_and_sectors():
    from Flask.modules.tradebot.context_builder import _summarize_investo_heatmap
    hm = {
        'IL': {'energy': 40, 'defense': 88, 'semi': 45},
        'FR': {'energy': 38, 'defense': 71, 'semi': 28, '_static': True},
        'TW': {'energy': 30, 'defense': 50, 'semi': 85},
        '_enriched': True,
        '_omega': {'risk_level': 'HIGH', 'factor': 1.05},
        '_deltas': {'IL': {'defense': 6.2}, 'TW': {'semi': -3.1}},
    }
    s = _summarize_investo_heatmap(hm)
    assert s['most_exposed_countries'][0]['country'] == 'IL'
    assert s['most_exposed_countries'][0]['top_sector'] == 'defense'
    assert list(s['sector_exposure'])[0] == 'defense'
    assert s['risk_level'] == 'HIGH' and s['live_weighted'] is True
    assert s['recent_moves'][0] == {'country': 'IL', 'sector': 'defense', 'delta': 6.2}
    assert 0 < s['global_score'] < 100
    assert _summarize_investo_heatmap({}) == {}
    assert _summarize_investo_heatmap({'_enriched': False}) == {}


def test_facteur_z_delta_reads_avg_z_history(monkeypatch):
    from Flask.modules.tradebot import context_builder as cb
    fz = [{'id': 'energy', 'z': 1.0}, {'id': 'semi', 'z': -0.5}, {'id': 'metals', 'z': None}]
    # derniere entree = mesure courante (0.75) → comparee a l'avant-derniere
    hist = [{'avg_z': 0.4, 'ts': 'a'}, {'avg_z': 0.5, 'ts': 'b'}, {'avg_z': 0.75, 'ts': 'c'}]

    def fake_batch(rc, keys, now=None):
        out = {}
        for name in keys:
            if name == 'facteur_z':
                out[name] = _env(fz)
            elif name == 'facteur_z_history':
                out[name] = _env(hist)
            else:
                out[name] = _env(None)
        return out

    monkeypatch.setattr(cb, 'batch_read_contracted', fake_batch)
    res = cb.ContextBuilder()._build_corroboration(rc=None)
    assert res['facteur_z']['value'] == pytest.approx(0.75)
    assert res['facteur_z']['delta'] == pytest.approx(0.25)
    assert res['facteur_z']['available'] is True


class _KV:
    def __init__(self, data):
        self.data = data

    def get(self, key):
        v = self.data.get(key)
        return json.dumps(v) if v is not None else None


def test_reports_digest_reads_content_and_generated(tmp_path):
    from Flask.modules.tradebot.decision_framework import DecisionFramework
    rc = _KV({
        'investo:reports:history': [
            {'id': 'r2', 'generated': '2026-09-28T10:00:00', 'topic': 'sector',
             'content': '## Semi\n**Tension** sur Taiwan'},
            {'id': 'r1', 'generated': '2026-09-27T10:00:00', 'content': 'ancien'},
        ],
        'investo:insight:daily': {'generated': '2026-09-28T06:00:00', 'model': 'm',
                                  'text': 'Insight du jour'},
    })
    df = DecisionFramework.__new__(DecisionFramework)
    res = df._build_reports_digest(rc, reports_dir=str(tmp_path))
    rep = res['investo_report']
    assert rep['available'] and 'Tension' in rep['digest'] and 'ancien' not in rep['digest']
    assert rep['generated_at'] == '2026-09-28T10:00:00'
    assert res['investo_insight']['text'] == 'Insight du jour'

    rc.data['investo:insight:daily'] = {'model': 'fallback', 'text': 'Briefing IA en cours'}
    res = df._build_reports_digest(rc, reports_dir=str(tmp_path))
    assert 'investo_insight' not in res


# ------------------------------------------------------------------ /api/assets

def test_assets_route_filters_sector_in_memory():
    from flask import Flask
    from Flask.modules.investo_meter.routes import create_investo_meter_blueprint

    class Svc:
        def _redis_read(self, key):
            if key == 'investo:assets:all':
                return [{'ticker': 'NVDA', 'sector': 'semi'}, {'ticker': 'XOM', 'sector': 'energy'}]
            return None

    app = Flask(__name__)
    app.register_blueprint(create_investo_meter_blueprint(types.SimpleNamespace(), Svc()))
    c = app.test_client()
    assert c.get('/investo-meter/api/assets').get_json()['count'] == 2
    semi = c.get('/investo-meter/api/assets?sector=semi').get_json()
    assert [a['ticker'] for a in semi['assets']] == ['NVDA']
    assert c.get('/investo-meter/api/assets?sector=nope').status_code == 404
