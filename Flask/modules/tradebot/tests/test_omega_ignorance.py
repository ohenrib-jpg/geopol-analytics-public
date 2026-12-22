"""
Ignorance d'OMEGA lue par les deux moteurs (décision de l'auteur du 08/11/2026, addendum 100) : la part de l'exposition
d'OMEGA sans sens (addendum 75) réduit la taille des positions du v2 (part connue de la conviction) et la confiance du v1
(même coefficient que l'ignorance de l'Oracle). Avant : une lecture d'OMEGA, même neutre et ignorante à 99 % sur les
matériaux d'un indice (S&P 500, relevés du 08/11/2026), comptait comme une certitude.

Les publications sont des doublures : elles prouvent la logique, pas les valeurs réelles (contrôle sur le serveur : le
champ ignorance des évaluations v2 et la confiance des décisions v1 après la bascule).
"""

import json

import pytest

from Flask.modules.tradebot import engine_v2 as e
from Flask.modules.tradebot import v2_inputs


class _Redis:
    def __init__(self, kv):
        self.kv = kv

    def get(self, key):
        return self.kv.get(key)


def _published(**entry):
    return _Redis({'omega:directions': json.dumps({'computed_at': '2026-11-08T05:10:26', 'orientation': {'value': 0.8},
                                                   'assets': {'SP500': entry}})})


def test_the_compact_reading_carries_the_ignorance_omega_publishes():
    reading = v2_inputs.omega_directions_reading(_published(
        direction='down', score=-1.568, coherence=1.0, layer='fast', ignorance=0.0,
        intelligence={'direction': None, 'score': -0.023, 'coherence': 1.0, 'layer': 'slow', 'ignorance': 0.991}))
    assert reading['assets']['SP500'] == [None, -0.023, 1.0, 'slow', None, 0.991]      # sans explication : nature absente
    # Publication antérieure au champ : la forme à cinq éléments, rien d'inventé
    old = v2_inputs.omega_directions_reading(_published(direction='down', score=-1.0, coherence=1.0, layer='fast'))
    assert old['assets']['SP500'] == ['down', -1.0, 1.0, 'fast', None]


def test_the_engine_reads_omega_ignorance_or_keeps_the_old_rule_for_archives():
    assert e.omega_value([None, -0.023, 1.0, 'slow', 'autre', 0.991])['ignorance'] == 0.991
    assert e.omega_value(['down', -2.3, 1.0, 'fast', 'pays', None])['ignorance'] == 0.0   # aucune exposition
    assert 'ignorance' not in e.omega_value(['down', -2.3, 1.0, 'fast', 'pays'])          # archive


TABLES = [{'key': 'technical', 'layer': 'tactical', 'value': 0.6, 'weight': 1.0},
          {'key': 'risk_regime', 'layer': 'strategic', 'value': 0.5, 'weight': 1.0},
          {'key': 'real_rates', 'layer': 'structural', 'value': 0.4, 'weight': 1.0}]


def _omega(ignorance=None):
    c = {'key': 'omega', 'layer': 'omega', 'value': 0.0, 'weight': e.OMEGA_WEIGHT}
    if ignorance is not None:
        c['ignorance'] = ignorance
    return c


def test_a_neutral_omega_ignorant_at_99_percent_is_no_longer_counted_as_known():
    cs = TABLES + [_omega(0.991)]
    assert e.ignorance(e.conviction(cs, 'neutral'), cs) == pytest.approx(e.OMEGA_WEIGHT * 0.991, abs=1e-4)
    assert e.knowledge_scale(e.conviction(cs, 'neutral'), cs) == pytest.approx(1 - e.OMEGA_WEIGHT * 0.991, abs=1e-4)
    archived = TABLES + [_omega()]                                                   # lecture archivée : connue
    assert e.ignorance(e.conviction(archived, 'neutral'), archived) == 0.0


def test_the_omega_contribution_carries_the_ignorance_to_the_size():
    inputs = {'omega': e.omega_value(['down', -2.41, 1.0, 'fast', 'pays', 0.212])}
    om = next(c for c in e.compute_contributions('NVDA', {'class': 'strategic_stock'}, inputs) if c['key'] == 'omega')
    assert om['ignorance'] == 0.212


def _decide(monkeypatch, omega):
    from Flask.modules.tradebot.algo_decider import AlgoDecider
    monkeypatch.setattr(AlgoDecider, '_get_adaptive_thresholds', lambda self: {'min_algo_confidence': 0.0})
    monkeypatch.setattr(AlgoDecider, '_apply_oracle_precision_adjustment', lambda self, c, comp: c)
    monkeypatch.setattr(AlgoDecider, '_apply_watch_decay', lambda self, a, c, rc: c)
    clarity = {'direction': 'calm', 'stddev': 5, 'low_count': 5, 'high_count': 0, 'total': 5}
    return AlgoDecider()._make_algo_decision(
        'NVDA', 30.0, -2.0, {}, clarity, {'direction': 'stable', 'ignorance': 0.1},
        {'stable': True}, {'signal': 'neutral'}, {'horizon': 'semaines'}, {}, {}, omega=omega)


def test_v1_loses_confidence_with_omega_ignorance_at_the_oracle_coefficient(monkeypatch):
    base = {'available': True, 'direction': 'down', 'score': -2.41, 'coherence': 1.0}
    known = _decide(monkeypatch, dict(base, ignorance=None))           # aucune exposition sans sens
    blind = _decide(monkeypatch, dict(base, ignorance=0.674))
    assert known.action == blind.action == 'SELL'
    assert known.confidence - blind.confidence == pytest.approx(0.2 * 0.674, abs=1e-3)
    assert _decide(monkeypatch, base).confidence == known.confidence  # publication sans le champ : pas de malus


def test_almonty_has_no_production_country_until_its_mines_publish_their_output():
    from pathlib import Path
    from Flask.lib import fund_holdings as F
    fixture = Path(__file__).parents[3] / 'modules' / 'core' / 'tests' / 'fixtures' / 'vaneck_remx_holdings_2026-11-05.xlsx'
    if not fixture.exists():
        pytest.skip("fichier d'émetteur (VanEck) non redistribuable, absent du dépôt public")
    positions = F.basket(F.parse_vaneck(fixture.read_bytes()))['positions']
    almonty = [p for p in positions if p[0] == 'TUNGSTEN' and p[3] == pytest.approx(0.0323)]
    assert almonty and all(country is None for _m, _r, country, _w in almonty)      # avant : le Canada, son siège
