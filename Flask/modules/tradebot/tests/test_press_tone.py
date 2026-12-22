"""
Ton de presse par actif (décision de l'auteur du 31/10/2026) : A, écart au ton de l'actualité ordinaire ; puis B, écart à
l'histoire propre de l'actif, en écarts-types. Ce qui compte est l'évolution du narratif d'un actif, pas son sens absolu.

Constat du 31/10/2026 : les 18 494 articles des 3 derniers jours avaient un sentiment moyen de −0,145 (49 % négatifs).
Le v2 prenait 2 × le sentiment brut d'un actif, le v1 la part brute d'articles négatifs (environ 62 sur 100 pour un actif
ordinaire) : la presse géopolitique, négative par nature, poussait les deux moteurs à la vente.

La base d'articles et Redis sont des doublures : elles prouvent la logique, pas les tons réels. Contrôle sur le serveur :
    .venv/bin/python -c "from dotenv import load_dotenv; load_dotenv(); from Flask.utils.redis_cache import redis_conn; \
r = redis_conn(); print(r.hlen('tradebot:press_tone:stats'))"
"""

import json

import pytest

from Flask.modules.tradebot import signal_aggregator as SA
from Flask.modules.tradebot.config import TRIGGER_CONFIG


class FakeRedis:
    def __init__(self, book=None):
        self.h = {k: json.dumps(v) for k, v in (book or {}).items()}

    def hgetall(self, key):
        return dict(self.h)

    def pipeline(self):
        rc = self

        class Pipe:
            def hset(self, key, field, value):
                rc.h[field] = value

            def expire(self, *a):
                pass

            def execute(self):
                pass
        return Pipe()


def _agg(monkeypatch, rows, baseline):
    def query(sql, params):
        if 'AVG(sentiment_score)' in sql:
            return [(baseline, 100)] if baseline is not None else [(None, 0)]
        return rows
    monkeypatch.setattr(SA.SignalAggregator, '_query_articles', staticmethod(query))
    return SA.SignalAggregator.__new__(SA.SignalAggregator)


def test_the_tone_of_an_asset_is_measured_against_the_ordinary_tone_of_the_press(monkeypatch):
    m = 'roberta_multilingual'
    rows = [('Bitcoin slides', '', -0.2, 'negative', m), ('Bitcoin steady', '', 0.0, 'neutral', m),
            ('Bitcoin ETF', '', None, 'neutral', m), ('Bitcoin waits', '', 0.0, 'neutral', 'deferred')]
    agg = _agg(monkeypatch, rows, -0.145)
    out = agg._batch_rss_sentiment({'BTC': {}})['BTC']
    assert out['avg_sentiment'] == -0.1 and out['baseline_sentiment'] == -0.145   # le neutre par défaut ne compte pas
    assert out['total'] == 4 and out['unanalysed'] == 1                        # mais l'article compte dans le volume
    assert out['relative_sentiment'] == pytest.approx(0.045)                    # moins négatif que l'actualité
    unscored = _agg(monkeypatch, [('Bitcoin ETF', '', None, 'neutral', 'roberta_multilingual')], -0.145)._batch_rss_sentiment({'BTC': {}})
    assert unscored['BTC']['avg_sentiment'] is None                            # avant : 0.0
    assert unscored['BTC']['relative_sentiment'] is None


def test_the_tone_is_read_against_the_asset_own_history_after_its_warm_up():
    agg = SA.SignalAggregator.__new__(SA.SignalAggregator)
    warm = TRIGGER_CONFIG['warmup_scans']
    rc = FakeRedis({'BTC': {'mean': 0.0, 'var': 0.0025, 'n': 1000}, 'ETH': {'mean': 0.0, 'var': 0.0025, 'n': warm - 1}})
    rss = {'BTC': {'total': 12, 'relative_sentiment': 0.1}, 'ETH': {'total': 12, 'relative_sentiment': 0.1},
           'SOL': {'total': 2, 'relative_sentiment': 0.3}}
    agg._press_tone(rss, rc, persist=False)
    assert rss['BTC']['tone_z'] == pytest.approx(2.0, abs=0.01)                # « mauvais » devenu « bof »
    assert rss['ETH']['tone_z'] is None                                        # échauffement : absent
    assert rss['SOL']['tone_z'] is None                                        # trop peu d'articles
    assert json.loads(rc.h['BTC'])['n'] == 1000                                # un scan d'affichage n'apprend rien
    agg._press_tone(rss, rc, persist=True)
    assert json.loads(rc.h['BTC'])['n'] == 1001 and 'SOL' not in rc.h


def test_the_v1_press_stress_is_centred_on_the_asset_usual_tone():
    agg = SA.SignalAggregator.__new__(SA.SignalAggregator)
    ordinary = {'_rss_sentiment': {'X': {'total': 20, 'negative': 10, 'positive': 5, 'avg_sentiment': -0.15,
                                         'tone_z': None}}}
    assert agg._geo_rss_sentiment(ordinary, 'X') is None                       # avant : environ 62, en échauffement
    usual = {'_rss_sentiment': {'X': {'total': 8, 'tone_z': 0.0}}}
    assert agg._geo_rss_sentiment(usual, 'X') == 50.0
    worse = {'_rss_sentiment': {'X': {'total': 8, 'tone_z': -2.0}}}
    better = {'_rss_sentiment': {'X': {'total': 8, 'tone_z': 2.0}}}
    assert agg._geo_rss_sentiment(worse, 'X') == 80.0 and agg._geo_rss_sentiment(better, 'X') == 20.0
