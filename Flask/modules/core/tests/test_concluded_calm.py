"""
Un apaisement conclu (cessez-le-feu, trêve ou accord de paix conclus, sanctions levées) ne nourrit aucune histoire
d'escalade, de pression ou de crise ; un mot d'apaisement sans acte conclu ne change rien (décisions de l'auteur du
14/11/2026, addendum 111).

Les titres de `REAL` sont ceux relevés le 14/11/2026 sur le serveur (30 jours d'histoires de conflit, de sanctions et de
crise diplomatique) : la règle doit garder le sens qu'un lecteur leur donne. Les tests de `test_a_concluded_calm_*`
échouent sur l'ancien code (l'article formait une histoire de conflit ou de sanctions).
"""

import pytest

from Flask.tasks import event_detector_tasks as det

REAL = [
    # (titre relevé sur le serveur, apaisement conclu ?)
    ('US War on Iran, Day 231: 1,500+ Killed in Gaza Since “Ceasefire”', False),           # violences
    ('Gaza Family Reunion: Finding each other after the ‘ceasefire’', False),
    ('Israeli forces committed war crimes, genocide even after Gaza ceasefire: UN Commission', False),
    ('Opinion | U.K. Labour’s Ceasefire in the War on Gas', False),                         # métaphore, opinion
    ('Iranian president blames United States for failure of interim peace deal', False),    # échec
    ('Iran war live: Tehran presses 7-day Hormuz plan; Trump denies peace talks', False),    # démenti
    ("'Tone shifted completely': Iran reacts to US letter proposing peace talks led by JD Vance", False),
    ('Oil prices decline after draft of Iran peace agreement circulates', False),            # projet
    ('More bombing, a nuclear strike or a peace deal: Three scenarios for the war in Iran after the midterms', False),
    ('Brent crude dips below $90 for first time since August on Iran war de-escalation hopes', False),
    ('Trump defends Russian sanctions relief, lashes out at Zelenskyy', False),
    ("Putin says peace talks must focus on security for Russia, Ukraine & 'all of Europe'", False),
    ('Russia ready for talks on plans for final Ukraine deal, not truce: Vladimir Putin', False),
    ('Melania Trump brokers ceasefire in Russian-occupied Ukraine city, White House says', True),
    ('Melania Trump secures Oleshky ceasefire between Russia and Ukraine, White House says', True),
    # Mesure de précision du serveur (14/11/2026, 30 jours, 17 titres retirés par la première version de la règle)
    ('Russia and Ukraine agree to local ceasefire in Oleshky amid deepening humanitarian crisis', True),
    ('What to know about the Melania Trump-brokered ceasefire in Russian-occupied Oleshky', True),
    ("Melania Trump 'secures Ukraine war ceasefire over one city' - starts in days", True),
    ('Melania Trump claims to have secured ceasefire for single Ukrainian town in surprising peace breakthrough', True),
    ('Melania Trump says she brokered truce in war-torn Ukrainian city', True),
    ('Melania Trump-Brokered Truce Begins In Ukrainian Town Of Oleshky', True),
    ('Guerre en Ukraine : la trêve humanitaire obtenue par Melania Trump à Olechky, ville occupée par les forces russes', True),
    ('Ukraine : la "trêve Melania" obtenue à Olechky tient pour la deuxième journée consécutive', True),
    ('Ukraine : la trêve humanitaire à Olechky tient pour la deuxième journée consécutive', True),
    ("Appels sur l'actualité - Guerre en Ukraine : comment Melania Trump a obtenu un cessez-le-feu à Kherson?", True),
    ('Russian diesel exports double after Trump lifts sanctions, but US gets none', True),
    ("Russia's diesel exports surge 100% after Trump lifts sanctions; not a single shipment reaches US - The Times of India",
     False),                                                                # « not » : écarté, perte acceptée (règle 8)
    ('US not lifting sanctions on Russian Direct Investment Fund for now — Trump', False),       # négation
    ('Trump Considers Lifting Sanctions on Putin’s ‘Slush Fund’', False),                         # intention
    ('US looking at lifting sanctions against RDIF — media', False),                              # intention
]


@pytest.mark.parametrize('title,calm', REAL)
def test_only_a_concluded_act_is_a_calm(title, calm):
    assert det.concluded_calm(title) is calm


def _stories(title):
    return [(s['type'], s['location']) for s in det._story_buckets([{'id': 1, 'title': title, 'summary': '',
                                                                       'source_name': 'https://www.example.fr/rss'}])]


@pytest.mark.parametrize('title,old', [
    ('Ukraine and Russia agree ceasefire, troops to pull back from the front', ('conflict_escalation', 'Ukraine')),
    ('Les États-Unis lèvent les sanctions contre la Syrie', ('sanctions_pressure', 'Syrie')),
])
def test_a_concluded_calm_feeds_no_escalation_story(title, old):
    assert old not in _stories(title)                                       # avant : l'histoire d'escalade


def test_violence_since_a_ceasefire_still_feeds_the_conflict():
    assert ('conflict_escalation', 'Gaza') in _stories('Israeli airstrikes kill 40 in Gaza despite ceasefire')


def test_the_validator_is_told_that_a_concluded_calm_is_not_an_escalation():
    assert 'apaisement conclu' in det._VALIDATION_PROMPT
