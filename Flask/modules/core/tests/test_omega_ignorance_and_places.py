"""
OMEGA : l'inconnu n'est pas une contradiction ; un détroit est un lieu (audit, addenda 74 et 75).

Traçage du pétrole du 03/11/2026 (attaque annoncée contre l'Iran, Houthis, attaques de navires dans le détroit
d'Hormuz) : l'Oracle détectait les événements, OMEGA rassemblait pour le Brent +0,986 de preuves, toutes à la hausse, et
ne publiait aucun sens.
- La cohérence divisait par toute l'exposition, chemins de sens inconnu compris (Brent : environ 3,1) : 0,32 < 0,5.
  L'auteur : « l'inconnue n'est pas forcément une contradiction, c'est une information (Dempster-Shafer) ».
- La règle de l'addendum 62 (#184) n'acceptait qu'un pays commun entre l'événement et la cause d'une chaîne : « Hormuz »
  ne nomme aucun pays, les attaques du détroit ne pouvaient plus déclencher la chaîne d'Ormuz.

Entrées synthétiques : elles prouvent la logique, pas les directions réelles (simulation sur le graphe du serveur,
addendum 75).
"""

import pytest

from Flask.lib import omega_directions as D
from Flask.lib.omega_graph import event_can_trigger

NAMES = {'IR': 'Iran', 'US': 'États-Unis', 'IL': 'Israël', 'CU': 'Cuba', 'YE': 'Yémen', 'SA': 'Arabie Saoudite',
         'TW': 'Taïwan', 'CN': 'Chine', 'CO': 'Colombie', 'MX': 'Mexique'}


def test_unanimous_evidence_keeps_its_direction_whatever_the_unknown():
    brent = [(0.834, 'Pays NG : Point chaud : Nigéria', 1), (0.152, 'Cours : Refus de sanctions contre la Russie', 1)]
    out = D._judge(brent, 3.1)
    assert out['direction'] == 'up'                                     # avant : aucun sens (cohérence 0,32)
    assert out['coherence'] == 1.0
    assert out['ignorance'] == pytest.approx((3.1 - 0.986) / 3.1, abs=1e-3)


def test_only_a_contrary_proof_contradicts():
    split = [(0.50, 'Pays IR : escalade', 1), (-0.45, 'Orientation du marché', 0)]
    out = D._judge(split, 0.95)
    assert out['direction'] is None and out['coherence'] == pytest.approx(0.053, abs=1e-3)


def _event(location, label):
    return {'type': 'event', 'location': location, 'label': label}


def test_a_strait_event_triggers_the_chain_of_its_strait():
    hormuz = _event('Hormuz', "Attaques de navires dans le détroit d'Hormuz")
    assert event_can_trigger(hormuz, 'Tension militaire detroit Ormuz (Iran/US/Israel)', NAMES)      # avant : non
    houthis = _event('Houthis', 'Frappes de missiles des Houthis')
    assert event_can_trigger(houthis, 'Attaques en mer Rouge, hausse du fret', NAMES)


def test_a_common_word_still_triggers_nothing():
    cuba = _event('Cuba', "Vote de l'ONU sur l'embargo américain contre Cuba")
    assert not event_can_trigger(cuba, 'Embargo OPEP suite a la guerre du Kippour', NAMES)
    colombia = _event('Colombie', 'Déploiement militaire en Colombie')
    assert not event_can_trigger(colombia, 'Escalade militaire chinoise autour de Taiwan', NAMES)


def test_only_precise_places_count():
    from Flask.lib.omega_zones import theatres_in
    assert theatres_in('Golfe du Mexique', NAMES) == set()            # « Golfe » seul n'est pas le golfe Persique
    assert theatres_in('Israël', NAMES) == set()                       # un pays se compare comme un pays
    assert theatres_in('Tensions au Moyen-Orient', NAMES) == set()     # région large : aucun lieu précis
    assert theatres_in("détroit d'Ormuz", NAMES) == {'GULF'}
