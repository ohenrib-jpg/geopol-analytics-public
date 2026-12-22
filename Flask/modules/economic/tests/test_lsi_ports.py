"""
Composante « ports » de l'indice de stress logistique (LSI), et retrait de la composante « ports » de l'Oracle quand
le LSI les compte (décision Q26 de l'auteur, 11/12/2026 ; protocole `Flask/modules/economic/protocols/lsi_ports.md`,
commité avant le code).

Sur l'ancien code, le LSI n'a pas de composante des ports et l'Oracle compte les ports deux fois : chaque test de
correction y échoue. Doublures : un balayage des ports à la forme de `port:occupancy:all`, le catalogue en mémoire de
l'Oracle. Elles prouvent la règle, pas les valeurs réelles : sur le serveur, la composante se lit dans
`economic:logistics_stress:signals` (commande au § 8.6 de l'audit satellite).
"""

import json

import pytest

from Flask.lib import data_catalog as catalog
from Flask.modules.economic.logistics_stress_index import LogisticsStressIndex as LSI
from Flask.modules.satellite.port_engine import METHOD
from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS
from Flask.oracle import components as C

CAP = {p['code']: p['capacity_teu'] for p in STRATEGIC_PORTS}
REGION = {p['code']: p['region'] for p in STRATEGIC_PORTS}
OLD_WEIGHTS = {'bdi_anomaly': 0.16, 'tanker_spread': 0.16, 'hhi_concentration': 0.11, 'trade_dependency': 0.11,
               'fx_volatility': 0.08, 'ais_chokepoints': 0.09, 'commodity_volatility': 0.09, 'energy_corridor': 0.09,
               'rss_maritime': 0.11}


def port(code, deviation, basis=METHOD, method='sar', occupancy=60.0):
    baseline = None if occupancy is None or deviation is None else occupancy - deviation
    return {'code': code, 'occupancy': occupancy, 'method': method, 'basis': basis,
            'variation': None if deviation is None else {'points': deviation, 'baseline': baseline, 'n': 4}}


# asie : CNSHA, SGSIN, KRPUS ; europe : NLRTM, DEHAM ; ameriques : USLAX ; mena : ILHFA (capacité non sourcée)
DEVIATIONS = {'CNSHA': 18.0, 'SGSIN': -8.0, 'KRPUS': 2.0, 'NLRTM': -27.0, 'DEHAM': 5.0, 'USLAX': 0.0}


def scan(deviations=DEVIATIONS, **extra):
    ports = {c: port(c, d) for c, d in deviations.items()}
    ports.update(extra)
    return {'ports': ports, 'activity_index': {'global_index': 60.0}}


def expected_score(deviations):
    w = sum(CAP[c] for c in deviations)
    return min(100.0, 4.0 * sum(CAP[c] * abs(d) for c, d in deviations.items()) / w)


# ── La composante ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_component_is_the_capacity_weighted_mean_of_absolute_deviations():
    score, signals, detail = LSI()._score_ports(scan())
    assert score == pytest.approx(expected_score(DEVIATIONS))
    assert detail['n'] == 6 and detail['regions'] == ['ameriques', 'asie', 'europe']
    assert detail['mean_abs_deviation'] == pytest.approx(score / 4, abs=0.01)


def test_a_port_that_empties_weighs_like_one_that_fills():
    up = {c: (10.0 if i % 2 else -10.0) for i, c in enumerate(DEVIATIONS)}
    assert LSI()._score_ports(scan(up))[0] == pytest.approx(40.0)    # 10 points d'écart moyen, dans les deux sens


def test_a_port_far_from_its_normal_is_signalled_with_its_direction():
    _, signals, _ = LSI()._score_ports(scan())
    kinds = {s['detail'].split()[0]: (s['type'], s['severity']) for s in signals}
    assert kinds == {'CNSHA': ('PORT_CONGESTION', 'medium'), 'NLRTM': ('PORT_SLACK', 'high')}


def test_only_radar_measures_of_the_current_method_with_a_sourced_capacity_enter():
    extra = {'GRPIR': port('GRPIR', 40.0, basis='postes_reels'),           # masques non contrôlés
             'MAPTM': port('MAPTM', 40.0, method=None, occupancy=None),    # sans valeur
             'BRSSZ': port('BRSSZ', None),                                 # pas encore d'écart
             'ILHFA': port('ILHFA', 40.0)}                                 # capacité non sourcée
    score, _, detail = LSI()._score_ports(scan(**extra))
    assert score == pytest.approx(expected_score(DEVIATIONS)) and detail['n'] == 6


def test_too_few_ports_give_no_component_and_say_why():
    five = {c: d for c, d in list(DEVIATIONS.items())[:5]}                 # 5 ports, trois régions
    score, signals, detail = LSI()._score_ports(scan(five))
    assert score is None and signals == [] and 'il en faut 6' in detail['reason']


def test_one_region_is_not_enough():
    """Aucune région ne compte six ports suivis : la règle des deux régions se vérifie avec un minimum de cinq."""
    class FiveSuffice(LSI):
        PORTS_MIN = 5
    asia = {'CNSHA': 3.0, 'SGSIN': 3.0, 'KRPUS': 3.0, 'CNNGB': 3.0, 'TWKHH': 3.0}
    score, _, detail = FiveSuffice()._score_ports(scan(asia))
    assert score is None and detail['regions'] == ['asie'] and 'dans 2 régions' in detail['reason']
    assert FiveSuffice()._score_ports(scan({**asia, 'NLRTM': 3.0}))[0] == pytest.approx(12.0)


def test_no_scan_gives_no_component():
    assert LSI()._score_ports(None)[0] is None
    assert LSI()._score_ports({'ports': 'illisible'})[2]['reason'] == 'aucun balayage des ports en cache'


# ── Le LSI ────────────────────────────────────────────────────────────────────────────────────────────────────────

BASE = {'fx': {'USDCNY': {'current': 7.2, 'avg_1y': 7.0, 'avg_30d': 7.1, 'volatility_30d': 12}},
        'commodities_vol': {'avg_volatility_30d': 30.0},
        'energy_esi': {'DE': {'score': 60}, 'JP': {'score': 70}}}


def test_the_weights_keep_their_proportions_and_sum_to_one():
    w = LSI().detect(BASE)['weights']
    assert w['ports_congestion'] == pytest.approx(0.15) and sum(w.values()) == pytest.approx(1.0)
    for k, old in OLD_WEIGHTS.items():
        assert w[k] == pytest.approx(old * 0.85)


def test_while_the_ports_are_absent_the_lsi_does_not_move():
    """Le LSI est la moyenne pondérée des composantes présentes : sans les ports, il vaut ce qu'il valait avec les neuf
    poids d'avant (proportions inchangées)."""
    out = LSI().detect(BASE)
    comps = {k: v for k, v in out['components'].items() if v is not None}
    old = sum(OLD_WEIGHTS[k] * v for k, v in comps.items()) / sum(OLD_WEIGHTS[k] for k in comps)
    assert out['components']['ports_congestion'] is None and 'reason' in out['ports']
    assert out['score'] == pytest.approx(round(old, 1))
    with_few = LSI().detect({**BASE, 'ports': scan({'CNSHA': 30.0})})
    assert with_few['score'] == out['score']


def test_the_ports_enter_the_lsi_with_their_weight_and_signals():
    out = LSI().detect({**BASE, 'ports': scan()})
    ports = out['components']['ports_congestion']
    assert ports == pytest.approx(round(expected_score(DEVIATIONS), 1))
    comps = {k: v for k, v in out['components'].items() if v is not None}
    w = out['weights']
    assert out['score'] == pytest.approx(round(sum(w[k] * v for k, v in comps.items()) / sum(w[k] for k in comps), 1))
    assert {s['type'] for s in out['signals']} >= {'PORT_CONGESTION', 'PORT_SLACK'}
    assert out['ports']['n'] == 6


# ── L'Oracle : les ports ne sont pas comptés deux fois ───────────────────────────────────────────────────────────

class BookRedis:
    def __init__(self, h):
        self.h = h

    def hgetall(self, key):
        return dict(self.h)


def oracle(lsi_components):
    book = BookRedis({'ports': json.dumps({'mean': 50.0, 'var': 25.0, 'n': 40, 'basis': None}),
                      'lsi': json.dumps({'mean': 30.0, 'var': 25.0, 'n': 40})})
    store = {'port:occupancy:all': {'ports': {}, 'activity_index': {'global_index': 62.5, 'method': None}},
             C.LSI_KEY: {'score': 40.0, 'components': lsi_components}}
    return C.collect(book, read=catalog.store_reader(store))['supply']


def test_the_oracle_drops_its_ports_component_once_the_lsi_counts_the_ports():
    before = oracle({'ports_congestion': None, 'bdi_anomaly': 20.0})
    assert before['components']['ports']['status'] == 'measured' and before['components']['ports']['value'] is not None
    after = oracle({'ports_congestion': 31.5, 'bdi_anomaly': 20.0})
    ports = after['components']['ports']
    assert ports['status'] == 'in_lsi' and ports['value'] is None and ports['raw'] == 62.5   # lue, pas comptée
    assert after['components']['lsi']['status'] == 'measured'
    assert after['coverage'] < before['coverage'] and 'port:occupancy:all' not in after['sources']
