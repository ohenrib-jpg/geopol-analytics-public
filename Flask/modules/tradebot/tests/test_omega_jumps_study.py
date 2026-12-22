"""
Étude des sauts des notes d'OMEGA (protocole du moteur unique, U3, étape 1 ; définitions fixées le 06/12/2026).

Module nouveau : ces tests vérifient la logique du classement sur des publications construites à la main (doublures),
pas les données du serveur. L'étude se relance sur l'export avec
`python -m Flask.modules.tradebot.omega_jumps_study <dossier de l'export>`.
"""

from datetime import datetime, timedelta, timezone

from Flask.modules.tradebot import omega_jumps_study as J

T0 = datetime(2026, 11, 20, 8, tzinfo=timezone.utc)


def _pub(hours, assets, comps=None):
    """assets : {actif: [sens, force, cohérence]} ; comps : {actif: {clé: contribution}} (None : pas d'explications)."""
    expl = None if comps is None else {a: {'components': [[k, v] for k, v in c.items()]} for a, c in comps.items()}
    return {'at': T0 + timedelta(hours=hours), 'assets': {a: list(e) + ['fast', None] for a, e in assets.items()},
            'explanations': expl}


def test_a_sense_lost_by_the_coherence_threshold_alone_is_an_artefact_candidate():
    pubs = [_pub(0, {'LMT': ['up', 0.62, 0.52]}, {'LMT': {'theatre:GULF': 0.6, 'theatre:CO': -0.2}}),
            _pub(0.5, {'LMT': [None, 0.58, 0.48]}, {'LMT': {'theatre:GULF': 0.58, 'theatre:CO': -0.22}}),
            _pub(30, {'LMT': [None, 0.58, 0.48]}, {'LMT': {'theatre:GULF': 0.58, 'theatre:CO': -0.22}})]
    jumps = J.asset_jumps(pubs, True)
    assert [(j['asset'], j['class']) for j in jumps] == [('LMT', J.COHERENCE)]
    assert jumps[0]['before'] == 0.62 and jumps[0]['after'] == 0.0


def test_a_component_that_vanishes_and_comes_back_within_a_day_is_intermittent():
    on, off = {'NVDA': {'theatre:CN': -0.7}}, {'NVDA': {}}
    pubs = [_pub(0, {'NVDA': ['down', 0.7, 1.0]}, on), _pub(0.5, {'NVDA': [None, 0.0, 0.0]}, off),
            _pub(8, {'NVDA': ['down', 0.7, 1.0]}, on), _pub(40, {'NVDA': ['down', 0.7, 1.0]}, on)]
    jumps = J.asset_jumps(pubs, True)
    assert [(j['class'], j['key']) for j in jumps] == [(J.INTERMITTENT, 'theatre:CN'), (J.INTERMITTENT, 'theatre:CN')]


def test_a_new_path_that_lasts_a_day_is_a_durable_change_and_a_value_change_is_intensity():
    pubs = [_pub(0, {'BA': [None, 0.0, 0.0]}, {'BA': {}}),
            _pub(0.5, {'BA': ['up', 0.5, 1.0]}, {'BA': {'theatre:GULF': 0.5}}),
            _pub(12, {'BA': ['up', 0.9, 1.0]}, {'BA': {'theatre:GULF': 0.9}}),
            _pub(30, {'BA': ['up', 0.9, 1.0]}, {'BA': {'theatre:GULF': 0.9}})]
    assert [(j['class'], j['key']) for j in J.asset_jumps(pubs, True)] == [
        (J.DURABLE, 'theatre:GULF'), (J.INTENSITY, 'theatre:GULF')]


def test_a_jump_without_archived_components_or_without_a_day_of_data_is_not_classified():
    pubs = [_pub(0, {'XOM': [None, 0.0, 0.0]}), _pub(0.5, {'XOM': ['up', 0.4, 1.0]})]
    assert [j['class'] for j in J.asset_jumps(pubs)] == [J.UNCLASSIFIED]
    assert J.asset_jumps(pubs, True) == []                        # hors de la période des composantes
    late = [_pub(0, {'XOM': [None, 0.0, 0.0]}, {'XOM': {}}), _pub(0.5, {'XOM': ['up', 0.4, 1.0]}, {'XOM': {'k': 0.4}})]
    assert [j['class'] for j in J.asset_jumps(late, True)] == [J.UNCLASSIFIED]


def test_a_sector_round_trip_is_counted_and_takes_the_class_of_its_largest_member_move():
    groups = {'defense': ['LMT', 'RTX']}
    up = {'LMT': ['up', 0.95, 1.0], 'RTX': ['up', 0.95, 1.0]}
    down = {'LMT': [None, 0.0, 0.0], 'RTX': ['up', 0.2, 1.0]}
    cu = {'LMT': {'theatre:GULF': 0.95}, 'RTX': {'theatre:GULF': 0.95}}
    cd = {'LMT': {}, 'RTX': {'theatre:GULF': 0.2}}
    pubs = [_pub(0, up, cu), _pub(0.5, down, cd), _pub(10, up, cu), _pub(40, up, cu)]
    jumps = J.sector_jumps(pubs, groups, True)
    assert [(j['round_trip'], j['asset'], j['class']) for j in jumps] == [
        (True, 'LMT', J.INTERMITTENT), (False, 'LMT', J.INTERMITTENT)]
    assert jumps[0]['before'] == 0.95 and jumps[0]['after'] == 0.1


def test_each_publication_is_read_once_at_the_first_scan_that_carries_it():
    def row(computed, assets):
        return {'readings': {'omega_directions': {'computed_at': computed, 'assets': assets}}}
    rows = [row('2026-11-20T08:00:00', {'A': ['up', 0.5, 1.0]}), row('2026-11-20T08:00:00', {'A': ['down', 0.5, 1.0]}),
            row('2026-11-20T08:30:00', {'A': [None, 0.0, 0.0]}), {'readings': {}}]
    pubs = J.publications(rows)
    assert [p['assets']['A'][0] for p in pubs] == ['up', None] and pubs[0]['explanations'] is None
