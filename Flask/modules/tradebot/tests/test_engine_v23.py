"""
Trade-Bot v2.3 (audit du 21/10/2026, décisions A1 et B1 de l'auteur du projet).

Constat sur l'archive des observations (rejeu du 14 au 21/10/2026) :
- OMEGA donnait « baisse » de force pleine à tous les actifs risqués (orientation « fuite vers les refuges » de +0,8),
  soit -0,25 sur la conviction de chacun : 68 SELL sur 81 décisions v2.2 ;
- le VIX recevait la sensibilité d'un indice actions (-1) : vendu quand le moteur lisait un stress ;
- aucun actif n'avait de momentum depuis le 16/10 (« aucune persistance mesurable » partout).
"""

import json
from datetime import date, timedelta

from Flask.modules.tradebot import engine_v2 as e, rhythm as R, v2_inputs

EQUITY = {'class': 'equity_index'}


def _inputs(**over):
    base = {'ta': None, 'change_pct': None, 'news': None, 'z': {}, 'geo_z': None, 'scenarios': {}, 'icr_tension': None,
            'lsi_score': None, 'real_rate_10y': None, 'supply_hhi': None}
    base.update(over)
    return base


def _value(contribs, key):
    return next(c['value'] for c in contribs if c['key'] == key)


def test_the_vix_moves_against_equities_in_the_tables():
    stress = {name: 2.0 for name in e.STRESS_SIGNALS}
    frag = {name: 2.0 for name in e.FRAGILITY_SIGNALS}
    vix = e.compute_contributions('^VIX', EQUITY, _inputs(z={**stress, **frag}, geo_z=2.0, icr_tension=80))
    sp = e.compute_contributions('SP500', EQUITY, _inputs(z={**stress, **frag}, geo_z=2.0, icr_tension=80))
    assert _value(vix, 'risk_regime') > 0 > _value(sp, 'risk_regime')
    assert _value(vix, 'equity_fragility') > 0 > _value(sp, 'equity_fragility')
    assert _value(vix, 'geo_exposure') > 0 > _value(sp, 'geo_exposure')
    assert not any(c['key'] == 'real_cost' for c in vix)          # pas de sens établi, plus celui des actions


def test_b1_a_non_significant_persistence_counts_with_its_confidence():
    closes = [[(date(2026, 9, 1) + timedelta(days=i)).isoformat(), 100.0] for i in range(30)]
    base = {'h_star': None, 'h_momentum': 5, 'momentum_confidence': 0.4, 'momentum': True, 'sigma': 0.01,
            'recent_closes': closes}
    m = R.momentum_input(base, 'medium', 0, 102.0, date(2026, 10, 2))
    assert m['off'] is None and m['h'] == 5 and m['confidence'] == 0.4
    full = R.momentum_input(dict(base, momentum_confidence=1.0), 'medium', 0, 102.0, date(2026, 10, 2))
    weak = _value(e.compute_contributions('GOLD', {'class': 'commodity_future'}, _inputs(rhythm=m)), 'momentum')
    strong = _value(e.compute_contributions('GOLD', {'class': 'commodity_future'}, _inputs(rhythm=full)), 'momentum')
    assert 0 < weak < strong and weak == round(0.4 * strong, 4)


def test_b1_a_base_without_momentum_horizon_keeps_the_v22_reading():
    closes = [[(date(2026, 9, 1) + timedelta(days=i)).isoformat(), 100.0] for i in range(30)]
    m = R.momentum_input({'h_star': 10, 'momentum': True, 'sigma': 0.01, 'recent_closes': closes}, 'medium', 0, 110.0,
                         date(2026, 10, 2))
    assert m['h'] == 10 and m['confidence'] == 1.0 and m['ret'] is not None


class _Redis:
    def __init__(self, kv):
        self.kv = kv

    def get(self, k):
        return self.kv.get(k)


def test_a1_the_engine_reads_only_the_intelligence_direction_of_omega():
    rc = _Redis({'omega:directions': json.dumps({
        'computed_at': '2026-10-17T22:00:00', 'orientation': {'value': 0.8, 'components': {'persistent_flight_5d': 0.8}},
        'assets': {'SP500': {'direction': 'down', 'score': -1.568, 'coherence': 1.0, 'layer': 'fast',
                             'explanation': [{'path': 'Orientation du marché (+0.80, actif risqué)'}],
                             'intelligence': {'direction': None, 'score': 0, 'coherence': 0.0, 'layer': 'fast',
                                              'explanation': []}}}})})
    reading = v2_inputs.omega_directions_reading(rc)
    assert reading['orientation_components'] == {'persistent_flight_5d': 0.8}   # l'alerte en cause est archivée
    assert reading['assets']['SP500'][0] is None                    # ce que le moteur lit : aucun sens net
    assert reading['assets_full']['SP500'][:2] == ['down', -1.568]  # ce que le bulletin note à part
    entry = e.omega_value(reading['assets']['SP500'])
    assert entry['status'] == 'neutral' and entry['value'] == 0.0
