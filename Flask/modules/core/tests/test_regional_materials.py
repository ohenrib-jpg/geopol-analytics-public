"""
Matériaux par région : une route coupée frappe l'approvisionnement de sa région de destination, les autres par le prix
mondial ; les actions lisent leurs matériaux par leur rôle ; un indice ne lit ni secteur ni matériau (addendum 83).

Relevé des directions OMEGA du 05/11/2026 (23:37 UTC) : l'escalade du Yémen, par le corridor Chine → Europe (route de
Suez), baissait le Nasdaq de -1,52 par le gallium, à pleine force, alors que la route dessert l'Europe. Décision de
l'auteur du 06/11/2026 : un nœud par région et par matériau (effet direct sur la région de destination, au prorata de sa
dépendance aux importations ; effet indirect sur les autres par le prix mondial, coefficient 0,5) ; les sociétés de la
table des acteurs reliées à leurs matériaux par leur rôle ; les indices sans canal sectoriel tant que leurs pondérations
ne sont pas sourcées.

Les tables (scores régionaux, acteurs, producteurs, corridors) sont les vraies tables du dépôt ; le graphe et
l'événement sont des doublures : ils prouvent la logique, pas les directions du serveur (commande dans la PR).
"""

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.lib import omega_zones as oz
from Flask.lib.omega_knowledge import PRODUCERS
from Flask.modules.economic.logistics_stress_index import TRADE_CORRIDORS

REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _flux(material):
    return {'id': f'flux_{material}_EU27', 'type': 'logistics', 'label': f'{material} (AMERICAS · ASIAPAC · EU27)',
            'value': 0.9, 'delta': 0.0, 'location': 'EU27', 'regions': ['AMERICAS', 'ASIAPAC', 'EU27']}


YEMEN = {'id': 'evt_ye', 'type': 'event', 'label': 'Attaques houthies en mer Rouge', 'location': 'Yémen',
         'delta': 0.8, 'value': 0.6, '_etype': 'conflict_escalation', 'zone': oz.zone_of('Yémen')}


def _graph(material, sector=None):
    nodes = [dict(YEMEN), _flux(material)]
    if sector:
        nodes.append({'id': sector, 'type': 'demand', 'label': sector, 'delta': 0.0})
    new_nodes, links = og.corridor_wiring(nodes, TRADE_CORRIDORS, PRODUCERS)
    if sector:
        links.append({'source': f'flux_{material}_EU27', 'target': sector, 'type': 'feeds', 'weight': 0.9})
    return {'nodes': nodes + new_nodes, 'links': links}


def _intel(graph, assets):
    out = od.compute_directions(graph, assets, regime=REGIME, refuge={})['assets']
    return {k: v['intelligence'] for k, v in out.items()}


# ── Le graphe ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_cut_route_reaches_the_supply_of_its_destination_by_its_import_dependence():
    graph = _graph('GALLIUM')
    by_type = {}
    for link in graph['links']:
        by_type.setdefault(link['type'], []).append(link)
    supply = next(lk for lk in by_type['regional_supply'] if lk['source'] == 'corridor_cn_eu')
    # part de la Chine 0,80 (USGS) × dépendance de l'UE-27 aux importations de gallium 97 % (scores régionaux)
    assert supply['target'] == 'appro_EU27_flux_GALLIUM_EU27' and supply['weight'] == 0.78   # avant : vers le mondial
    price = next(lk for lk in by_type['regional_price'] if lk['source'] == 'appro_EU27_flux_GALLIUM_EU27')
    assert price['target'] == 'flux_GALLIUM_EU27' and price['weight'] == og.GLOBAL_PRICE_COEF == 0.5
    region = next(n for n in graph['nodes'] if n['id'] == 'appro_EU27_flux_GALLIUM_EU27')
    assert region['value'] is None and region['supply_region'] == 'EU27'   # pas de niveau inventé


def test_without_a_regional_score_or_region_the_corridor_still_reaches_the_world_material():
    # Non-régression : passe sur l'ancien code comme sur le nouveau (le lien mondial reste là où rien ne le remplace)
    graph = _graph('GRAPHITE')                         # graphite : absent des scores régionaux
    assert any(lk['type'] == 'corridor_supply' and lk['target'] == 'flux_GRAPHITE_EU27' for lk in graph['links'])
    assert not any(n['id'].startswith('appro_') for n in graph['nodes'])
    # Asie-Pacifique : pas de score régional exact ; le corridor Moyen-Orient → Asie garde le lien mondial
    assert getattr(og, 'REGIONAL_SCORE_REGIONS', {}).get('ASIAPAC') is None


# ── Les actifs ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_an_index_no_longer_takes_the_full_hit_of_a_route_to_another_region():
    graph = _graph('GALLIUM', sector='sector_semiconductors')
    nasdaq = {'NASDAQ': {'class': 'equity_index', 'sector': 'semi', 'country_expo': ['US']}}
    assert _intel(graph, nasdaq)['NASDAQ']['direction'] is None           # avant : « down » par le gallium


def test_the_destination_region_is_hit_directly_the_others_through_the_world_price():
    graph = _graph('GALLIUM', sector='sector_semiconductors')
    assets = {'EU_SEMI': {'class': 'stock', 'sector': 'semi', 'country_expo': ['DE']},
              'US_SEMI': {'class': 'stock', 'sector': 'semi', 'country_expo': ['US']}}
    out = _intel(graph, assets)
    assert out['EU_SEMI']['direction'] == out['US_SEMI']['direction'] == 'down'
    eu, us = out['EU_SEMI']['score'], out['US_SEMI']['score']
    assert round(us / eu, 2) == 0.5                                     # avant : 1,0, la même force des deux côtés


def test_listed_actors_read_their_material_by_their_role():
    graph = _graph('NEODYMIUM')
    assets = {t: {'class': 'stock', 'tickers': [t]} for t in ('VWS.CO', 'TSLA', 'MP', '600111.SS')}
    out = _intel(graph, assets)
    assert out['VWS.CO']['direction'] == 'down'                       # Vestas (DK) : utilisateur final, UE-27
    assert out['TSLA']['direction'] == 'down'                         # Tesla (US) : le prix mondial
    assert abs(out['VWS.CO']['score']) > abs(out['TSLA']['score'])
    assert out['MP']['direction'] == 'up'                             # MP Materials (US) : producteur alternatif
    # China Northern Rare Earth : producteur du pays d'origine de la route coupée, sens indéterminé → absent
    assert out['600111.SS']['direction'] is None


def test_defence_still_ignores_the_input_cost_of_a_conflict():
    # Non-régression (addendum 82) : les nouvelles lectures directes des matériaux gardent le filtre de la défense
    graph = _graph('GERMANIUM', sector='sector_defense')     # Thales : utilisateur final du germanium
    thales = {'class': 'stock', 'sector': 'defense', 'tickers': ['HO.PA'], 'country_expo': ['FR']}
    out = _intel(graph, {'GD': {'class': 'stock', 'sector': 'defense', 'country_expo': ['US']}, 'HO.PA': thales})
    assert out['GD']['direction'] is None and out['HO.PA']['direction'] is None


def test_a_producer_whose_plant_is_in_the_disrupted_origin_is_no_alternative():
    # AXT Inc. : siège aux États-Unis dans la table des acteurs, gallium raffiné par sa filiale chinoise (Tongmei),
    # sous licence d'exportation de Pékin. Une route coupée depuis la Chine ne lui donne aucun sens connu.
    graph = _graph('GALLIUM')
    out = _intel(graph, {'AXTI': {'class': 'stock', 'tickers': ['AXTI']}})
    assert out['AXTI']['direction'] is None                           # avant (version initiale de la PR) : « up »
