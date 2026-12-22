"""
Points chauds du graphe OMEGA (décision de l'auteur, 23/10/2026) : le fond mesuré des conflits.

Constat du serveur (23/10/2026) : la guerre entre les États-Unis et l'Iran, ouverte depuis février selon les titres,
n'apparaissait plus au graphe. Une guerre ancienne ne fait plus de « sursaut » de presse ; sa fraîcheur décroît (O2) et
la lassitude médiatique la masque. Or elle reste active tant que son activité mesurée ne retombe pas. Le fond vient de
l'indice de conflit par pays (investo:conflict_index : morts ACLED, plancher UCDP, agitation) ; il nourrit les canaux
structurels (défense, corridors, matériaux des producteurs), jamais les marchés d'actions du pays.

Les tests échouent sur l'ancien code : hotspot_nodes n'y existe pas, et un nœud de fond y orientait l'indice actions du
pays (marqué « avant »). Index et graphes sont des doublures : ils prouvent la logique, pas les données du serveur
(commande de contrôle dans la PR).
"""

from datetime import datetime

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og

NOW = datetime(2026, 10, 23, 3, 0)
NAMES = {'IR': 'Iran', 'YE': 'Yémen', 'FR': 'France', 'UA': 'Ukraine'}
_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _index(computed_at='2026-10-22T04:50:00Z', **countries):
    return {'computed_at': computed_at, 'reference_month': '2026-09', 'countries': countries}


def test_an_armed_conflict_is_a_background_node_and_unrest_alone_below_the_threshold_is_not():
    index = _index(IR={'score': 60.0, 'lethal': 57.7, 'floor': 60.0, 'fatalities_12m': 8000},
                   YE={'score': 41.2, 'lethal': 41.2, 'floor': 28.3},
                   FR={'score': 20.6, 'lethal': 15.6, 'unrest': 20.6, 'floor': 0.0},
                   UA={'score': None})
    nodes, meta = og.hotspot_nodes(index, NAMES, now=NOW)
    by_id = {n['id']: n for n in nodes}
    assert set(by_id) == {'hotspot_IR', 'hotspot_YE'}                  # la France sous le seuil, l'Ukraine sans score
    ir = by_id['hotspot_IR']
    assert ir['layer'] == 'fond' and ir['_etype'] == 'conflict_escalation' and ir['value'] == 0.6
    assert ir['location'] == 'Iran' and ir['zone'] == 'GULF'
    assert ir['provenance']['source'] == 'investo:conflict_index' and ir['provenance']['fatalities_12m'] == 8000
    assert meta == {'status': 'mesure', 'computed_at': '2026-10-22T04:50:00Z', 'reference_month': '2026-09',
                    'count': 2, 'excluded': [], 'outdated': []}


def test_a_stale_or_absent_index_makes_no_node_and_says_so():
    assert og.hotspot_nodes(None, NAMES, now=NOW) == ([], {'status': 'absent'})
    nodes, meta = og.hotspot_nodes(_index('2026-10-18T04:50:00Z', IR={'score': 60.0, 'floor': 60.0}), NAMES, now=NOW)
    assert nodes == [] and meta['status'] == 'perime' and meta['age_days'] > 3
    assert og.hotspot_nodes({'computed_at': 'hier', 'countries': {}}, NAMES, now=NOW)[1]['status'] == 'absent'


# Depuis l'addendum 79, un point chaud pousse par son escalade (écart de ses morts à sa normale), plus par son niveau :
# les tests qui portent sur la propagation d'un point chaud lui donnent une escalade mesurée (ESC)
ESC = {'z': 2.7, 'month': '2026-09', 'fatalities': 900, 'baseline_median': 300}


def test_a_war_the_press_no_longer_covers_still_lifts_defence_demand():
    nodes, _ = og.hotspot_nodes(_index(IR={'score': 60.0, 'lethal': 57.7, 'floor': 60.0, 'escalation': ESC}), NAMES,
                                now=NOW)
    new_nodes, links = og.conflict_demand_wiring(nodes)
    assert [l['source'] for l in links] == ['hotspot_IR', 'niveau_hotspot_IR']   # l'escalade, et le niveau (défense)
    out = od.compute_directions({'nodes': nodes + new_nodes, 'links': links},
                                {'GD': {'class': 'stock', 'sector': 'defense'}}, regime=_REGIME, refuge={})
    gd = out['assets']['GD']['intelligence']
    assert gd['direction'] == 'up' and gd['layer'] == 'slow'           # le fond est une couche lente


def test_a_hotspot_moves_the_producer_commodity_not_the_country_equity_market():
    graph = {'nodes': [{'id': 'hotspot_IR', 'type': 'event', 'label': 'Point chaud : Iran', 'location': 'Iran',
                        'value': 0.6, 'delta': 0.6, 'layer': 'fond', '_etype': 'conflict_escalation', 'zone': 'GULF',
                        'territory_war': True}],
             'links': []}
    out = od.compute_directions(graph, {'IRX': {'class': 'equity_index', 'country_expo': ['IR']},
                                        'BRENT': {'class': 'commodity', 'country_expo': ['IR']}},
                                regime=_REGIME, refuge={})
    assert out['assets']['IRX']['intelligence']['direction'] is None   # avant : « down », niveau connu des marchés
    brent = out['assets']['BRENT']['intelligence']
    assert brent['direction'] == 'up' and brent['layer'] == 'slow'     # avant : couche rapide


def test_the_oracle_story_still_moves_the_equity_market():
    # Depuis le 12/11/2026 (addendum 108), une histoire de conflit n'atteint les actions de son pays que s'il est en guerre
    # mesurée : le point chaud de l'Iran l'établit (lui-même n'atteint pas les actions, test précédent)
    graph = {'nodes': [{'id': 'evt_1', 'type': 'event', 'label': 'Frappes sur Téhéran', 'location': 'Iran',
                        'value': 0.6, 'delta': 0.9, '_etype': 'conflict_escalation', 'zone': 'GULF'},
                       {'id': 'hotspot_IR', 'type': 'event', 'label': 'Point chaud : Iran', 'location': 'Iran',
                        'value': 0.6, 'delta': 0.6, 'layer': 'fond', '_etype': 'conflict_escalation', 'zone': 'GULF',
                        'territory_war': True}], 'links': []}
    out = od.compute_directions(graph, {'IRX': {'class': 'equity_index', 'country_expo': ['IR']}},
                                regime=_REGIME, refuge={})
    assert out['assets']['IRX']['intelligence']['direction'] == 'down'  # le choc passe par les histoires


# ── Correctif du 24/10/2026 (décisions a, b, c de l'auteur) ───────────────────────────────────────────────────────────
# Relevé du serveur après le déploiement de #126 (indice réel, 76 pays) : trente points chauds donnaient trente sources
# à la demande de défense (force 10,45 contre 0,45 pour une histoire), et le Brésil (79,5) et le Mexique (76,7), sans
# conflit codé par l'UCDP, faisaient monter le minerai de fer et l'argent. Ces tests échouent sur le code de #126.

_DEFENCE = {'GD': {'class': 'stock', 'sector': 'defense'}}


def _world(n):
    codes = ['UA', 'SD', 'MM', 'ET', 'PK', 'IR', 'SO', 'YE', 'ML', 'CD', 'BF', 'SS', 'HT', 'SY', 'CO', 'NE', 'AF', 'RU',
             'IL', 'IN', 'MZ', 'IQ', 'PH', 'ID', 'NG', 'TR', 'KE', 'CM', 'TH', 'CF'][:n]
    return _index(**{cc: {'score': 90.0 - i, 'lethal': 90.0 - i, 'floor': 60.0, 'escalation': ESC}
                     for i, cc in enumerate(codes)})


def test_thirty_wars_weigh_as_one_background_on_defence():
    nodes, meta = og.hotspot_nodes(_world(30), now=NOW)
    assert meta['count'] == 30
    new_nodes, links = og.conflict_demand_wiring(nodes)
    gd = od.compute_directions({'nodes': nodes + new_nodes, 'links': links}, _DEFENCE, regime=_REGIME,
                               refuge={})['assets']['GD']['intelligence']
    assert gd['direction'] == 'up' and gd['score'] == 0.45              # avant : 11,325 (trente sources)
    assert len(gd['explanation']) == 1


def test_a_story_still_counts_beside_the_background():
    nodes, _ = og.hotspot_nodes(_world(30), now=NOW)
    story = {'id': 'evt_1', 'type': 'event', 'label': 'Frappes sur Téhéran', 'location': 'Iran', 'value': 0.6,
             'delta': 0.9, '_etype': 'conflict_escalation', 'zone': 'GULF'}
    new_nodes, links = og.conflict_demand_wiring(nodes + [story])
    gd = od.compute_directions({'nodes': nodes + [story] + new_nodes, 'links': links}, _DEFENCE, regime=_REGIME,
                               refuge={})['assets']['GD']['intelligence']
    # Le fond (0,45, son point chaud le plus fort, hors du Golfe) et le choc (0,45, Golfe) : deux théâtres, combinés en
    # « ou bruité » depuis O3 (11/11/2026) : 1 - 0,55² ; avant, la somme 0,9
    assert gd['score'] == 0.698 and gd['layer'] == 'fast'


def test_organised_crime_without_an_ucdp_conflict_is_not_a_hotspot():
    index = _index(BR={'score': 79.5, 'lethal': 79.5, 'floor': 0.0, 'unrest': 6.0},
                   MX={'score': 76.7, 'lethal': 76.7, 'floor': 0.0}, HT={'score': 70.6, 'lethal': 70.6, 'floor': 60.0})
    nodes, meta = og.hotspot_nodes(index, now=NOW)
    assert [n['id'] for n in nodes] == ['hotspot_HT']                   # Haïti : l'UCDP code la guerre des gangs
    assert meta['excluded'] == ['BR', 'MX']                              # avant : trois points chauds


def test_unrest_alone_is_never_a_hotspot_and_does_not_weigh():
    index = _index(FR={'score': 45.0, 'lethal': 15.6, 'floor': 0.0, 'unrest': 45.0},
                   IQ={'score': 54.5, 'lethal': 50.6, 'floor': 28.3, 'unrest': 54.5})
    nodes, meta = og.hotspot_nodes(index, now=NOW)
    assert [n['id'] for n in nodes] == ['hotspot_IQ'] and meta['excluded'] == ['FR']
    assert nodes[0]['value'] == 0.506                                    # avant : 0,545 (l'agitation pesait)


def test_a_territory_at_war_counts_through_the_state_party_of_its_theatre():
    # UCDP/PRIO 26.1 : Israël contre le Hamas et le Hezbollah, lieu codé 666 (Israël) ; ni plancher ni lieu propre
    # pour la Palestine et le Liban
    index = _index(IL={'score': 60.0, 'lethal': 10.0, 'floor': 60.0}, PS={'score': 67.6, 'lethal': 67.6, 'floor': 0.0},
                   SY={'score': 67.0, 'lethal': 67.0, 'floor': 28.3}, LB={'score': 69.9, 'lethal': 69.9, 'floor': 0.0})
    nodes, _ = og.hotspot_nodes(index, now=NOW)
    armed = {n['id'][8:]: n['provenance']['armed'] for n in nodes}
    assert armed == {'IL': 'partie', 'PS': 'theatre:ISRAEL_PALESTINE', 'SY': 'partie', 'LB': 'theatre:LEVANT'}
    alone, _ = og.hotspot_nodes(_index(LB={'score': 69.9, 'lethal': 69.9, 'floor': 0.0}), now=NOW)
    assert alone == []                                                   # sans État partie dans son théâtre


# ── Canal direct « offre du producteur » (décisions de l'auteur, 24/10/2026) ──────────────────────────────────────────
# Relevé du serveur après #127 : « SOYBEAN : Point chaud : États-Unis » (l'UCDP compte les États-Unis parties au conflit
# du Yémen) et blé +4,12 poussé par les troubles sociaux en France. Seule une guerre sur le territoire menace l'offre ;
# une manifestation ne coupe pas une récolte. Ces tests échouent sur le code de #127.

_SUPPLY = {'SOYBEAN': {'class': 'commodity', 'country_expo': ['US']},
           'WHEAT': {'class': 'commodity', 'country_expo': ['UA', 'FR']},
           'CAC': {'class': 'equity_index', 'country_expo': ['FR']}}


def _supply_directions(nodes):
    new_nodes, links = og.conflict_demand_wiring(nodes)
    out = od.compute_directions({'nodes': nodes + new_nodes, 'links': links}, dict(_SUPPLY, **_DEFENCE),
                                regime=_REGIME, refuge={})
    return {a: v['intelligence'] for a, v in out['assets'].items()}


def test_a_war_waged_abroad_does_not_threaten_the_producer_supply():
    index = _index(US={'score': 31.0, 'lethal': 31.0, 'floor': 28.3, 'escalation': ESC},
                   UA={'score': 95.7, 'lethal': 95.7, 'floor': 60.0, 'escalation': ESC})
    nodes, _ = og.hotspot_nodes(index, NAMES, now=NOW)
    flags = {n['id']: n['territory_war'] for n in nodes}
    assert flags == {'hotspot_US': False, 'hotspot_UA': True}
    seen = _supply_directions(nodes)
    assert seen['SOYBEAN']['direction'] is None                        # avant : « up » (frappes au Yémen)
    assert seen['WHEAT']['direction'] == 'up' and seen['WHEAT']['layer'] == 'slow'   # guerre sur le sol ukrainien
    assert seen['GD']['direction'] == 'up'                              # la demande de défense reste


def test_short_social_unrest_neither_cuts_a_harvest_nor_moves_the_country_market():
    # Décision de l'auteur du 01/11/2026 (addendum 63) : effets marginaux tant que les troubles ne durent pas ; la règle
    # du 24/10/2026 (« pèse sur le marché du pays ») est remplacée
    unrest = {'id': 'evt_fr', 'type': 'event', 'label': 'Social Unrest', 'location': 'France', 'value': 0.8,
              'delta': 0.9, '_etype': 'social_unrest', 'zone': 'FR', 'age_days': 3}
    seen = _supply_directions([unrest])
    assert seen['WHEAT']['direction'] is None                          # avant le 24/10 : « up »
    assert seen['CAC']['direction'] is None                             # du 24/10 au 01/11 : « down »


def test_a_conflict_story_still_carries_a_supply_risk():
    story = {'id': 'evt_ua', 'type': 'event', 'label': 'Frappes sur les silos d\'Odessa', 'location': 'Ukraine',
             'value': 0.6, 'delta': 0.9, '_etype': 'conflict_escalation', 'zone': 'UKRAINE_WAR'}
    assert og.carries_supply_risk(story)
    war, _ = og.hotspot_nodes(_index(UA={'score': 95.7, 'lethal': 95.7, 'floor': 60.0}), NAMES, now=NOW)
    assert _supply_directions([story] + war)['WHEAT']['direction'] == 'up'    # guerre mesurée sur le sol ukrainien


# ── Correctif du 25/10/2026 : les directions lisent le graphe publié, sans ses champs internes ──────────────────────
# Relevé du serveur après #128 (24/10, 22:40) : « WHEAT up 3.42 : Pays FR : Social Unrest ». build_omega_graph retire
# _etype avant la publication ; publish_directions calcule sur ce graphe nettoyé, où le type de l'événement manquait.
# Le test précédent gardait _etype sur ses nœuds : il ne représentait pas le chemin réel. Échoue sur le code de #128.

def test_published_unrest_still_carries_no_supply_risk():
    published = {'id': 'evt_fr', 'type': 'event', 'label': 'Social Unrest', 'location': 'France', 'value': 0.8,
                 'delta': 0.9, 'event_type': 'social_unrest', 'zone': 'FR', 'age_days': 3}   # sans _etype, comme publié
    assert not og.carries_supply_risk(published)
    seen = _supply_directions([published])
    assert seen['WHEAT']['direction'] is None and seen['CAC']['direction'] is None     # avant le 24/10 : blé « up »
    durable = dict(published, age_days=20)
    assert og.carries_supply_risk(durable)                              # durables : les flux (addendum 63)
    assert _supply_directions([durable])['CAC']['direction'] is None


def test_oracle_and_hotspot_nodes_publish_their_type():
    import inspect
    nodes, _ = og.hotspot_nodes(_index(UA={'score': 95.7, 'lethal': 95.7, 'floor': 60.0}), NAMES, now=NOW)
    assert nodes[0]['event_type'] == 'conflict_escalation'
    assert "'event_type': etype" in inspect.getsource(og.build_omega_graph)     # nœuds de l'Oracle



# ── Décision de l'auteur (25/10/2026) : le canal d'offre d'une histoire exige une guerre mesurée sur le territoire ─────
# Relevé du serveur après #129 : blé « up » par « Pays FR : Conflict Escalation » (fusillade de Trappes, attentat isolé)
# et « Pays IN : Conflict Escalation ». Un attentat isolé ne coupe pas une récolte ; s'il est lié à un État producteur et
# qu'une rupture diplomatique suit, l'effet passe par les relations entre États. Échoue sur le code de #129.

def _story(cc_place, label='Fusillade', zone=None):
    return {'id': f'evt_{cc_place}', 'type': 'event', 'label': label, 'location': cc_place, 'value': 0.6,
            'delta': 0.9, 'event_type': 'conflict_escalation', 'zone': zone}


def test_an_isolated_attack_does_not_cut_a_harvest():
    war, _ = og.hotspot_nodes(_index(UA={'score': 95.7, 'lethal': 95.7, 'floor': 60.0},
                                     FR={'score': 20.0, 'lethal': 15.6, 'floor': 0.0}), NAMES, now=NOW)
    seen = _supply_directions([_story('France', 'Fusillade près de Paris')] + war)
    assert [c['path'] for c in seen['WHEAT']['explanation'] if 'Paris' in c['path']] == []   # avant : contribution
    # Avant le 12/11/2026, le choc atteignait le marché du pays ; depuis la piste (c) (addendum 108), une histoire de conflit
    # n'atteint les actions d'un pays qu'en guerre mesurée : la France ne l'est pas
    assert seen['CAC']['direction'] is None


def test_without_a_conflict_index_only_the_type_rule_applies():
    story = _story('Ukraine', "Frappes sur les silos d'Odessa", 'UKRAINE_WAR')
    assert og.war_territories([story]) is None                       # aucun point chaud : intensité non mesurée
    assert _supply_directions([story])['WHEAT']['direction'] == 'up'   # règle de type seule, comme avant les points chauds
    hot, _ = og.hotspot_nodes(_index(IR={'score': 76.8, 'lethal': 76.8, 'floor': 60.0}), NAMES, now=NOW)
    assert og.war_territories(hot) == {'IR'}
    assert _supply_directions([story] + hot)['WHEAT']['direction'] is None   # indice mesuré, Ukraine absente : rien
