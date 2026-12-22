"""
Contrôles à l'exportation : une restriction d'un pays producteur frappe l'approvisionnement de la région qu'elle vise,
les autres régions par le prix mondial ; ses producteurs ne sont pas des alternatives ; l'échéance du 27/11/2026 est un
rendez-vous daté, sans direction (décision de l'auteur du 06/11/2026, addendum 84).

Contexte vérifié dans la presse : la Chine a interdit en décembre 2024 les exportations de gallium, germanium et
antimoine vers les États-Unis, et suspendu cette interdiction le 09/11/2025 jusqu'au 27/11/2026 (Reuters). Avant ce
canal, une histoire « la Chine rétablit l'interdiction » n'atteignait aucun matériau (une sanction en Chine ne porte
pas de risque d'offre hors d'une guerre mesurée), mais montait le WTI, les États-Unis étant producteurs de pétrole.

Tables (producteurs, scores régionaux, acteurs) réelles ; histoires et graphe en doublures : elles prouvent la logique,
pas les directions du serveur.
"""

from datetime import datetime

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.lib import omega_zones as oz
from Flask.lib.omega_knowledge import PRODUCERS

NOW = datetime(2026, 11, 6, 3, 0)
REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}


def _flux(material):
    return {'id': f'flux_{material}_EU27', 'type': 'logistics', 'label': f'{material} (AMERICAS · ASIAPAC · EU27)',
            'value': 0.9, 'delta': 0.0, 'location': 'EU27', 'regions': ['AMERICAS', 'ASIAPAC', 'EU27']}


def _story(label, location='Chine', nid='evt_cn'):
    return {'id': nid, 'type': 'event', 'label': label, 'location': location, 'delta': 0.8, 'value': 0.7,
            '_etype': 'sanctions_pressure', 'zone': oz.zone_of(location)}


BAN = "La Chine rétablit l'interdiction d'exporter du gallium vers les États-Unis"


def _wiring(*args, **kwargs):
    # Absent avant l'addendum 84 : le graphe n'avait aucun lien pour ces histoires
    return getattr(og, 'export_control_wiring', lambda *a, **k: ([], [], []))(*args, **kwargs)


def _wired(story, material='GALLIUM'):
    nodes = [story, _flux(material)]
    x_nodes, x_links, _ = _wiring(nodes, PRODUCERS, now=NOW)
    return {'nodes': nodes + x_nodes, 'links': x_links}


def test_destinations_are_read_after_the_export_word_and_a_vague_west_names_nothing():
    assert oz.export_targets(BAN) == ['US']
    assert oz.export_targets('China bans gallium and germanium exports to the United States') == ['US']
    assert oz.export_targets("Pékin restreint ses exportations de germanium à destination de l'UE") == ['EU']
    assert oz.export_targets("La Chine restreint ses exportations de terres rares vers l'Occident") == []
    assert oz.export_targets('China to restrict exports of gallium') == []


def test_a_ban_reaches_the_supply_of_the_region_it_targets():
    graph = _wired(_story(BAN))
    link = next(lk for lk in graph['links'] if lk['type'] == 'export_control')
    # Chine 0,80 de la production (USGS) × dépendance des États-Unis aux importations de gallium 92 %
    assert link['target'] == 'appro_US_flux_GALLIUM_EU27' and link['weight'] == 0.74
    assert any(lk['type'] == 'regional_price' and lk['source'] == 'appro_US_flux_GALLIUM_EU27' for lk in graph['links'])


def test_without_a_destination_an_issuer_that_produces_or_a_named_material_there_is_no_link():
    # Non-régression de la règle 8 : passe aussi sur l'ancien code, qui n'avait aucun lien
    for story in (_story('La Chine restreint ses exportations de gallium'),                    # pas de destination
                  _story("Le Japon interdit d'exporter du gallium vers la Chine", location='Japon'),   # non producteur
                  _story("La Chine restreint ses exportations de terres rares vers les États-Unis")):  # aucun élément
        assert _wired(story)['links'] == []


def test_us_users_are_hit_directly_european_ones_through_the_world_price_and_the_issuer_is_no_alternative():
    graph = _wired(_story(BAN))
    graph['nodes'].append({'id': 'sector_semiconductors', 'type': 'demand', 'label': 'Semiconductors', 'delta': 0.0})
    graph['links'].append({'source': 'flux_GALLIUM_EU27', 'target': 'sector_semiconductors', 'type': 'feeds',
                           'weight': 0.9})
    assets = {t: {'class': 'stock', 'tickers': [t]} for t in ('QCOM', 'AXTI', '600111.SS')}
    assets['EU_SEMI'] = {'class': 'stock', 'sector': 'semi', 'country_expo': ['DE']}
    out = {k: v['intelligence'] for k, v in
           od.compute_directions(graph, assets, regime=REGIME, refuge={})['assets'].items()}
    assert out['QCOM']['direction'] == 'down'                        # Qualcomm (US) : avant, aucun sens
    assert out['EU_SEMI']['direction'] == 'down'                     # l'UE par le prix mondial
    assert abs(out['EU_SEMI']['score']) < abs(out['QCOM']['score'])
    assert out['AXTI']['direction'] is None                          # AXT produit en Chine : pas une alternative
    assert out['600111.SS']['direction'] is None                     # China Northern Rare Earth : l'émetteur


def test_an_export_ban_on_a_metal_is_not_an_energy_sanction():
    story = _story(BAN.replace('vers les États-Unis', 'contre les États-Unis'))
    assert og.sanction_hits_market(story, 'wti')                     # la règle des sanctions y voit un producteur
    assert og._export_of_material(story)                             # le lien vers l'énergie est écarté
    assert not og._export_of_material(_story('Sanctions américaines contre le pétrole iranien', location='États-Unis'))


def test_the_end_of_the_suspension_is_a_dated_rendezvous_without_direction():
    nodes, links, rendezvous = _wiring([_flux('GALLIUM')], PRODUCERS, now=NOW)
    assert [r['date'] for r in rendezvous] == ['2026-11-27'] and links == []
    node = next(n for n in nodes if n['id'] == rendezvous[0]['id'])
    assert node['delta'] == 0.0                                      # aucun poids, aucune direction
    graph = {'nodes': nodes + [_flux('GALLIUM')], 'links': [], 'meta': {'inputs': {'rendezvous': rendezvous}}}
    out = od.compute_directions(graph, {'QCOM': {'class': 'stock', 'tickers': ['QCOM']}}, regime=REGIME, refuge={})
    qcom = out['assets']['QCOM']
    assert qcom['rendezvous'][0]['date'] == '2026-11-27' and qcom['intelligence']['direction'] is None
    assert _wiring([], PRODUCERS, now=datetime(2026, 11, 28))[2] == []   # échue : plus publiée
