"""
Importance d'une histoire de l'Oracle (`event_detector_tasks._classify_importance`) : ses mots se lisent en mots entiers,
accents et casse ignorés, comme les motifs du détecteur (addendum 132).

L'importance fixe la demi-vie de l'histoire (ponctuel 2 jours, structurel 10, systémique 30 : `oracle_db.upsert_event`),
donc la durée pendant laquelle OMEGA la compte. Avant, la recherche se faisait en sous-chaîne : « war » était dans
« warn », « toward » et « award » (systémique), « coup » dans « beaucoup » et « coupe » (structurel). « coup » seul est
aussi un mot courant en français (coup dur, coup d'envoi) : le classement reprend les formes des motifs de la crise
politique (coup d'État, putsch, military coup, coup attempt).

Les libellés sont posés à la main ; le texte réel des libellés de l'Oracle n'est pas exercé ici.
"""

import pytest

from Flask.tasks import event_detector_tasks as ed


def _importance(label, keywords=('protest',), articles=2):
    return ed._classify_importance({'keywords': list(keywords), 'label': label, 'article_count': articles,
                                    'type': 'social_unrest'})[0]


@pytest.mark.parametrize('label', [
    'Protesters warn government ahead of awards ceremony',      # « war » dans « warn » et « awards » : systémique avant
    'March toward the parliament draws thousands',              # « war » dans « toward »
    'Beaucoup de manifestants à Paris contre la réforme',       # « coup » dans « beaucoup » : structurel avant
    'Coupe du monde : grève des supporters au stade',           # « coup » dans « coupe »
    'Un coup dur pour le gouvernement, la rue gronde',          # « coup » seul, mot courant
])
def test_a_word_inside_another_word_does_not_raise_the_importance(label):
    assert _importance(label) == 'ponctuel'


@pytest.mark.parametrize('label, level', [
    ('Military coup in Niger, soldiers seize the presidency', 'structurel'),
    ("Coup d'État au Gabon : l'armée prend le pouvoir", 'structurel'),
    ('Putsch manqué à Ouagadougou', 'structurel'),
    ('Guerre au Soudan : les combats reprennent', 'systemique'),
    ('War in Sudan: fighting resumes in Darfur', 'systemique'),
    ('Ceasefire agreement signed in Doha', 'structurel'),
])
def test_the_words_of_the_lists_still_count(label, level):
    assert _importance(label) == level


@pytest.mark.parametrize('label, keywords', [
    # mesure du 01/12/2026 : les histoires « élection » portent le mot-clé « elections » ; lues en mots entiers sans
    # pluriel, cinq passaient de structurel à ponctuel (« Élections législatives en Iran »)
    ('Élections législatives en Iran', ['elections']),
    ('Elections in Argentina', ['elections']),
    ('Two referendums called in Italy', ['referendum']),
])
def test_a_plural_subject_counts_like_its_singular(label, keywords):
    assert _importance(label, keywords) == 'structurel'


def test_the_number_of_articles_still_counts():
    assert _importance('Rassemblement devant la mairie', articles=15) == 'systemique'
    assert _importance('Rassemblement devant la mairie', articles=6) == 'structurel'
