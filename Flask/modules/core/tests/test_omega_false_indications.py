"""
Directions OMEGA : trois fausses indications relevées sur le serveur le 01/11/2026 (audit, addendum 62 ; accord de
l'auteur du 01/11/2026 pour A, B et C ; règle 8 : une indication absente vaut mieux qu'une indication fausse).

A. Une chaîne rédigée se déclenchait sur un seul mot : « Vote de l'ONU sur l'embargo américain contre Cuba » activait
   « Embargo OPEP suite à la guerre du Kippour » (dix minières à la baisse) ; « Déploiement militaire en Colombie »,
   l'escalade militaire chinoise autour de Taïwan (cinq valeurs des semi-conducteurs à la baisse).
B. Toute sanction montait le pétrole et le gaz : « Sanctions américaines contre le Rwanda » → WTI et Brent +0,334.
C. Une sanction pesait sur le marché du pays où elle était placée, souvent l'émetteur : « Sanctions britanniques contre
   des commandants soudanais » → FTSE −0,889.

Le graphe est une doublure : ces tests prouvent la logique, pas les directions réelles. Contrôle sur le serveur : la
commande des directions de l'addendum 62.
"""

from Flask.lib import omega_directions as D
from Flask.lib.omega_graph import event_can_trigger, sanction_hits_market


def _event(label, location='', etype='conflict_escalation', delta=0.9):
    return {'id': f'evt_{abs(hash(label))}', 'type': 'event', 'event_type': etype, '_etype': etype, 'delta': delta,
            'label': label, 'location': location}


def test_an_event_triggers_a_written_chain_only_where_the_chain_places_its_cause():
    cuba = _event("Vote de l'ONU sur l'embargo américain contre Cuba", 'Cuba', 'sanctions_pressure')
    assert not event_can_trigger(cuba, 'Embargo OPEP suite a la guerre du Kippour')          # avant : déclenchée
    colombia = _event('Déploiement militaire en Colombie', 'Colombie')
    assert not event_can_trigger(colombia, 'Escalade militaire chinoise autour de Taiwan')
    taiwan = _event('Manoeuvres chinoises dans le détroit de Taïwan', 'Taïwan')
    assert event_can_trigger(taiwan, 'Escalade militaire chinoise autour de Taiwan')
    assert event_can_trigger({'type': 'market', 'label': 'VIX'}, 'Embargo OPEP')                # une série : inchangé


def test_a_sanction_moves_an_energy_price_only_if_it_targets_a_producer():
    assert not sanction_hits_market(_event('Sanctions américaines contre le Rwanda'), 'Pétrole WTI')
    assert not sanction_hits_market(_event("Vote de l'Inde contre l'embargo américain"), 'Pétrole WTI')
    assert sanction_hits_market(_event('Sanctions UE contre la Russie'), 'Pétrole Brent')
    assert sanction_hits_market(_event("Nouvelles sanctions visant l'Iran"), 'Pétrole Brent')
    assert sanction_hits_market(_event('US sanctions against Russia'), 'Gaz naturel')
    assert not sanction_hits_market(_event("Nouvelles sanctions visant l'Iran"), 'Gaz naturel')   # producteurs du gaz


def test_a_sanction_does_not_move_the_market_of_the_country_where_it_is_placed():
    graph = {'nodes': [_event('Sanctions britanniques contre des commandants soudanais', 'Royaume-Uni',
                              'sanctions_pressure'),
                       _event('Grève générale à Londres', 'Royaume-Uni', 'social_unrest')], 'links': []}
    assets = {'FTSE': {'class': 'equity_index', 'country_expo': ['GB']}}
    out = D.compute_directions(graph, assets)['assets']['FTSE']['intelligence']
    paths = [x['path'] for x in out['explanation']]
    assert not any('Sanctions' in p for p in paths)                                          # avant : −0,9
    # la grève récente non plus (troubles sociaux, addendum 63 : test_omega_unrest_and_exposure.py)
