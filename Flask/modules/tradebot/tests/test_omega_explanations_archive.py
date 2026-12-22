"""
Explications d'OMEGA archivées à chaque scan (décision de l'auteur du 15/11/2026, addendum 110) : avant, la lecture
archivée (`tradebot_v2_observations.readings.omega_directions`) ne gardait que sens, force, cohérence, couche et nature
de la source principale ; la part d'une source dans une direction passée ne se relisait pas (histoires « Global »).
Les tests de la clé `explanations` échouent sur l'ancien code (clé absente). Ce que lisent les moteurs ne change pas.
Publications : doublures (elles prouvent la forme, pas le contenu des explications du serveur).
"""

import json

from Flask.modules.tradebot import engine_v2 as e
from Flask.modules.tradebot import v2_inputs


class _Redis:
    def __init__(self, kv):
        self.kv = kv

    def get(self, key):
        return self.kv.get(key)


INTEL = {'direction': 'up', 'score': 0.42, 'coherence': 1.0, 'layer': 'medium', 'ignorance': 0.1,
         'explanation': [{'contribution': 0.3, 'path': 'Demande de défense : Démission du président du Paraguay → '
                                                       'Défense'},
                         {'contribution': 0.12, 'path': 'Pays : Combats au Soudan → Soudan → Défense'}],
         'components': [{'key': 'Global', 'value': 0.3}, {'key': 'SD', 'value': 0.12}], 'driver': 'Global'}


def _published(entry):
    return _Redis({'omega:directions': json.dumps({'computed_at': '2026-11-15T05:10:26', 'orientation': {'value': 0.0},
                                                   'assets': {'ITA': entry}})})


def test_the_paths_components_and_driver_of_the_direction_the_engine_reads_are_archived():
    full = dict(INTEL, explanation=INTEL['explanation'] + [{'contribution': -0.2, 'path': 'Orientation du marché'}])
    reading = v2_inputs.omega_directions_reading(_published(dict(full, intelligence=INTEL)))
    ex = reading['explanations']['ITA']
    assert ex['paths'][0] == [0.3, 'Demande de défense : Démission du président du Paraguay → Défense']
    assert ex['components'] == [['Global', 0.3], ['SD', 0.12]] and ex['driver'] == 'Global'
    assert ex['paths_full'][-1] == [-0.2, 'Orientation du marché']            # la direction complète diffère


def test_a_publication_without_an_intelligence_part_keeps_one_set_of_paths():
    ex = v2_inputs.omega_directions_reading(_published(INTEL))['explanations']['ITA']
    assert len(ex['paths']) == 2 and 'paths_full' not in ex


def test_what_the_engines_read_is_unchanged():
    reading = v2_inputs.omega_directions_reading(_published(dict(INTEL, intelligence=INTEL)))
    assert reading['assets']['ITA'] == ['up', 0.42, 1.0, 'medium', 'autre', 0.1]
    assert e.omega_value(reading['assets']['ITA'])['value'] == 0.42
