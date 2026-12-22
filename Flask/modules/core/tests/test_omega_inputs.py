"""
Canal d'intrants d'OMEGA (PR B2, décisions de l'auteur du 25/10/2026) : un choc de prix des engrais ou du gaz (règle
des 2σ), un décrochement mesuré de la part russe et biélorusse chez un importateur occidental, une mesure datée à venir
pèsent sur les cultures et profitent aux producteurs d'engrais hors Russie, en couche lente.

Les prix et les directions sont des doublures construites ici (aucune valeur du serveur) ; le décrochement mensuel de
l'UE reprend la lecture réelle du 25/10/2026 (azotés, juin–août : 27,7 % → 6,3 %). Commande de contrôle dans la PR.
"""

from datetime import datetime

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og

ASSETS = {
    'WHEAT': {'class': 'commodity', 'tickers': ['ZW=F']},
    'CORN': {'class': 'commodity', 'tickers': ['ZC=F']},
    'SOYBEAN': {'class': 'commodity', 'tickers': ['ZS=F']},
    'CF': {'class': 'stock', 'tickers': ['CF']},
    'MOS': {'class': 'stock', 'tickers': ['MOS']},
}


def _agri(**z):
    """Lectures de prix au format de agri_inputs.price_reading (z = None : histoire trop courte)."""
    return {'computed_at': '2026-10-25T05:23:00Z',
            'prices': {name: {'period': '2026-09', 'value': 100.0, 'change_3m': 0.25 if v and v > 0 else -0.05,
                              'z_3m': v} for name, v in z.items()}}


EU_MONTHLY = {'computed_at': '2026-10-25T01:47:00Z', 'monthly': {'status': 'ok', 'blocs': {
    'eu': {'3102': {'latest': '2026-08', 'share_rb_3m': 0.0628, 'share_rb_3m_prev_year': 0.2771, 'delta_pts': -21.4},
           '3104': {'latest': '2026-08', 'share_rb_3m': 0.212, 'share_rb_3m_prev_year': 0.2474, 'delta_pts': -3.5},
           '3105': {'latest': '2026-08', 'share_rb_3m': None, 'share_rb_3m_prev_year': 0.31, 'delta_pts': None,
                    'delta_pts_estimated': {'low': -30.0, 'high': -5.0, 'estimate': -20.0}}}}}}


def _directions(agri=None, flows=None, measures=(), now=None):
    nodes, links, meta = og.inputs_wiring(agri, flows, now=now or datetime(2026, 10, 25), measures=list(measures))
    out = od.compute_directions({'nodes': nodes, 'links': links}, ASSETS)
    return out['assets'], meta, nodes


def test_a_two_sigma_urea_shock_raises_cereals_and_non_russian_producers():
    assets, meta, _ = _directions(_agri(urea=2.4, potash=0.5, dap=None))
    assert meta['shocks'] == [{'product': 'nitrogen', 'series': 'urea', 'z_3m': 2.4, 'delta': 0.6}]
    assert assets['WHEAT']['direction'] == 'up' and assets['WHEAT']['score'] == 0.6
    assert assets['WHEAT']['layer'] == 'slow'                       # un an au moins : couche lente
    assert assets['CORN']['score'] == 0.6
    assert assets['SOYBEAN']['score'] == 0.18                       # légumineuse : azote 0,3
    assert assets['CF']['direction'] == 'up' and assets['CF']['score'] == 0.6


def test_below_two_sigma_or_without_history_nothing_moves():
    assets, meta, nodes = _directions(_agri(urea=1.9, potash=None))
    assert meta['shocks'] == [] and all(a['direction'] is None for a in assets.values())
    assert [n['id'] for n in nodes if n['id'].startswith('input_')] == ['input_nitrogen']   # potasse sans z : rien
    assets, meta, nodes = _directions(None, None)
    assert nodes == [] and meta['prices'] == 'absent' and meta['flows'] == 'absent'


def test_a_gas_shock_reaches_cereals_through_nitrogen():
    assets, meta, _ = _directions(_agri(urea=0.4, gas_eu=3.2))
    assert meta['shocks'] == [{'product': 'gas_eu', 'series': 'gas_eu', 'z_3m': 3.2, 'delta': 0.8}]
    assert assets['WHEAT']['score'] == 0.64 and assets['WHEAT']['layer'] == 'slow'   # 0,8 × 0,8 (gaz → azote)


def test_all_input_shocks_are_one_source_per_asset():
    """Urée et potasse en choc : pour le soja, la plus forte des deux preuves, pas leur somme."""
    assets, _, _ = _directions(_agri(urea=4.0, potash=4.0))
    assert assets['SOYBEAN']['score'] == 1.0 and len(assets['SOYBEAN']['explanation']) == 1
    assert assets['MOS']['score'] == 1.0                            # potasse et phosphate : une seule source


def test_a_measured_western_drop_from_russia_favours_other_producers():
    assets, meta, nodes = _directions(None, EU_MONTHLY)
    assert meta['shifts'] == [{'product': 'nitrogen', 'bloc': 'eu', 'delta_pts': -21.4, 'delta': 0.535}]
    assert assets['CF']['direction'] == 'up' and assets['CF']['score'] == 0.535
    assert assets['WHEAT']['direction'] is None                     # la Russie redirige : pas de choc sur les cultures
    assert not any(n['id'] == 'input_supply_phosphate' for n in nodes)   # une estimation ne déclenche rien
    assert not any(n['id'] == 'input_supply_potash' for n in nodes)      # −3,5 pts : sous le seuil de 10


def test_a_dated_measure_counts_only_in_the_coming_weeks():
    m = {'id': 'test', 'date': '2026-12-01', 'label': 'palier', 'products': ['nitrogen'], 'weight': 0.6}
    assets, meta, _ = _directions(None, None, [m], now=datetime(2026, 10, 25))
    assert meta['measures'] == [{'id': 'test', 'product': 'nitrogen', 'days': 37}]
    assert assets['CF']['score'] == 0.6
    assets, meta, _ = _directions(None, None, [m], now=datetime(2026, 12, 2))
    assert meta['measures'] == [] and assets['CF']['direction'] is None
    unweighted = {k: v for k, v in m.items() if k != 'weight'}
    assets, meta, _ = _directions(None, None, [unweighted], now=datetime(2026, 10, 25))
    assert meta['measures'] == [] and assets['CF']['direction'] is None   # pas de poids par défaut
    shipped = og.scheduled_measures()                     # barème du règlement (UE) 2025/1227, art. 1(2)
    assert [(x['date'], x['weight']) for x in shipped] == [('2025-07-01', 0.6), ('2026-07-01', 0.6),
                                                           ('2027-07-01', 0.6), ('2028-07-01', 1.0)]
    _, meta, _ = _directions(None, None, shipped, now=datetime(2026, 10, 25))
    assert meta['measures'] == []                         # aucun palier dans les 60 jours
    assets, meta, _ = _directions(None, None, shipped, now=datetime(2027, 5, 15))
    active = {(m['id'], m['product']) for m in meta['measures']}
    assert active == {('ue_2025_1227_p3', 'nitrogen'), ('ue_2025_1227_p3', 'phosphate')}   # palier du 1er juillet 2027
    assert assets['CF']['score'] == 0.6 and assets['WHEAT']['direction'] is None   # producteurs, pas les cultures


def test_input_nodes_follow_the_freshness_of_their_source():
    assert og.node_source_key('input_supply_nitrogen') == 'economic:agri_inputs:bloc_flows'
    assert og.node_source_key('input_nitrogen') == 'economic:agri_inputs:signals'


def test_inputs_and_conflicts_stay_two_separate_sources():
    hot = {'id': 'hotspot_UA', 'type': 'event', 'layer': 'fond', 'delta': 0.96, 'location': 'Ukraine'}
    nodes, links, _ = og.inputs_wiring(_agri(urea=2.4), None)
    assert od._source_of({n['id']: n for n in nodes + [hot]}, 'input_nitrogen') == od.FOND_INPUTS_SOURCE
    assert od._source_of({'hotspot_UA': hot}, 'hotspot_UA') == od.FOND_SOURCE


# ── Actes de l'UE : règle de signe par origine et rendez-vous (décisions de l'auteur du 25/10/2026) ────────────────

ASSETS_ORIGINS = dict(ASSETS, NTR={'class': 'stock', 'tickers': ['NTR']}, ICL={'class': 'stock', 'tickers': ['ICL']})


def _eu_measure(direction, origins, weight=0.5, product='nitrogen', date='2026-11-20'):
    """Mesure publiée par eu_measures (doublure construite : forme de economic:eu_measures:active)."""
    return {'id': f"eu_test_{direction}_{'_'.join(origins)}_{product}", 'act': '2026/9999', 'article': '1',
            'product': product, 'date': date, 'weight': weight, 'direction': direction, 'origins': origins,
            'delta_pts': 12.5 if direction == 'hausse' else -12.5, 'status': 'entrée, non relue', 'source': 'cellar'}


def _eu_directions(measures=(), rendezvous=()):
    nodes, links, meta = og.inputs_wiring(None, None, now=datetime(2026, 10, 25), measures=[],
                                          eu={'measures': list(measures), 'rendezvous': list(rendezvous)})
    out = od.compute_directions({'nodes': nodes, 'links': links, 'meta': {'inputs': meta}}, ASSETS_ORIGINS)
    return out['assets'], meta, nodes


def test_a_duty_raised_on_russia_favours_all_tracked_producers():
    assets, meta, _ = _eu_directions([_eu_measure('hausse', ['BY', 'RU'])])
    assert meta['measures'][0]['direction'] == 'hausse'
    assert assets['CF']['score'] == 0.5 and assets['NTR']['score'] == 0.5          # hors Russie : tous
    assert assets['WHEAT']['direction'] is None                                   # producteurs, pas les cultures


def test_a_duty_cut_for_the_us_favours_us_producers_only():
    assets, _, nodes = _eu_directions([_eu_measure('baisse', ['US'])])
    assert any(n['id'] == 'sector_fertilizers_nitrogen_from_US' for n in nodes)
    assert assets['CF']['direction'] == 'up' and assets['CF']['score'] == 0.5      # CF Industries : États-Unis
    assert assets['NTR']['direction'] is None                                    # Nutrien : Canada


def test_a_duty_raised_on_the_us_favours_producers_elsewhere():
    assets, _, _ = _eu_directions([_eu_measure('hausse', ['US'])])
    assert assets['NTR']['score'] == 0.5 and assets['CF']['direction'] is None


def test_a_measure_without_origin_or_weight_gives_no_direction():
    assets, meta, _ = _eu_directions([_eu_measure('hausse', []), _eu_measure('baisse', ['US'], weight=None)])
    assert meta['measures'] == [] and all(a['direction'] is None for a in assets.values())


def test_a_rendezvous_is_visible_without_direction():
    rdv = {'id': 'rdv_32026R1455_3_2026-12-01', 'date': '2026-12-01', 'act': '2026/1455', 'article': '3',
           'role': 'échéance', 'text': 'By 1 December 2026, the Commission shall report…',
           'products': ['nitrogen', 'phosphate', 'potash'], 'crops': ['wheat', 'maize'], 'source': 'cellar'}
    assets, meta, nodes = _eu_directions(rendezvous=[rdv, dict(rdv, id='rdv_loin', date='2027-06-30')])
    node = next(n for n in nodes if n['id'] == 'rdv_32026R1455_3_2026-12-01')
    assert node['delta'] == 0.0 and node['layer'] == 'fond'                       # aucune variation : pas un moteur
    assert [r['id'] for r in meta['rendezvous']] == ['rdv_32026R1455_3_2026-12-01']   # au-delà de 60 jours : rien
    assert all(a['direction'] is None for a in assets.values())
    assert assets['WHEAT']['rendezvous'][0]['date'] == '2026-12-01'               # dans le dossier de l'actif
    assert assets['CF']['rendezvous'][0]['act'] == '2026/1455'
    assert assets['SOYBEAN']['rendezvous'] == []                                  # le soja n'est pas dans les cultures
    assert og.node_source_key('rdv_32026R1455_3_2026-12-01') == 'economic:eu_measures:active'
    assert og.node_source_key('measure_eu_test') == 'economic:eu_measures:active'
