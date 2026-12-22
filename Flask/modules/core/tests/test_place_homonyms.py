"""
Homonymes des lieux et histoires sans lieu (décision de l'auteur du 28/10/2026 : « la situation d'homonymie peut se
reproduire » ; le contexte de l'article tranche, jamais son média ni sa langue).

Constat du serveur, rejeu du 28/10/2026 (3 145 articles en 6 heures) : une « election » à « Georgia » visait l'État
américain et était située en Géorgie ; trois des vingt places de candidats allaient à des histoires sans lieu. Les titres
des homonymes sont construits pour le test (formes courantes de la presse) ; les candidats sont ceux du rejeu.
"""

import pytest

from Flask.lib import country_press as cp
from Flask.lib import omega_zones as oz
from Flask.tasks import event_detector_tasks as det


@pytest.mark.parametrize('title, expected', [
    # une ville suivie d'un État américain désigne les États-Unis, quelle que soit la ville
    ('Odessa, Texas oil workers strike', ['US']),                                  # avant : Ukraine
    ('Moscow, Idaho trial opens', ['US']),                                         # avant : Russie
    ('Russian drones hit Odessa port', ['RU', 'UA']),
    # un nom à deux pays : les autres lieux de l'article tranchent ; sans confirmation, aucun pays
    ('Georgia Senate race tightens', []),                                          # avant : Géorgie
    ('Election in Georgia: Atlanta voters line up', ['US']),
    ('Georgia election: Georgian Dream claims win in Tbilisi', ['GE']),
    ('Tripoli clashes in northern Lebanon', ['LB']),                               # avant : Libye
    ('Tripoli militias clash near the port', ['LY']),
    # un nom composé passe avant ses parties
    ('Guinée équatoriale : élection présidentielle', ['GQ']),                      # avant : Guinée
    ('Benin City flood displaces thousands', ['NG']),                              # avant : Bénin
    ('Oil spill in the Gulf of Mexico', []),                                       # une mer, aucun pays
    # nom commun : sans majuscule, ou dans son sens commun, ce n'est pas un pays
    ('How to polish silver', []),                                                  # avant : Pologne
    ('Thanksgiving Turkey Recipes', []),                                           # avant : Turquie
    ('Chili con carne recipe', []),                                                # avant : Chili
    ('Turkey raises interest rates', ['TR']),
    ('Polish president vetoes bill', ['PL']),
    ('Chili : manifestations à Santiago', ['CL']),
    ('le gouvernement français démissionne', ['FR']),                              # gentilé français, sans majuscule
    # une langue ou une diaspora n'est pas le pays
    ('Spanish-language TV booms in Texas', ['US']),                                # avant : Espagne, États-Unis
    # un nom inconnu ne situe rien : il ne peut pas tromper
    ('Salem police arrest suspect', []),
    ('La Nouvelle-Orléans sous les eaux', []),
])
def test_the_article_itself_decides_an_ambiguous_place(title, expected):
    assert cp.countries_in(title) == expected


def test_israel_lebanon_and_syria_count_in_the_country_press():
    """Défaut de la presse des pays (#163) : ces noms sont aussi des lieux de théâtre, que `countries_named` traitait
    comme des régions ; ils n'étaient jamais comptés."""
    assert cp.countries_in('Israel strikes Lebanon') == ['IL', 'LB']              # avant : []
    assert cp.countries_in('Syrie : offensive au nord') == ['SY']
    assert oz.countries_named('Israël') == ['IL']                                  # le même nom, dans OMEGA
    assert cp.countries_in('Korea talks resume') == []                             # la péninsule : deux pays, aucun


def test_a_located_story_comes_before_a_story_without_place():
    """Rejeu du serveur du 28/10 (40 premiers candidats sur 78) : les histoires « Global » prenaient trois places."""
    rows = [('election', 'Israël', 68), ('election', 'Global', 42), ('market_shock', 'Espagne', 40),
            ('social_unrest', 'France', 27), ('election', 'Brésil', 22), ('social_unrest', 'Global', 21),
            ('conflict_escalation', 'Iran', 19), ('conflict_escalation', 'Global', 14), ('election', 'États-Unis', 7),
            ('conflict_escalation', 'Israël', 6), ('conflict_escalation', 'Soudan', 6), ('sanctions_pressure', 'Cuba', 6),
            ('conflict_escalation', 'Russie', 5), ('conflict_escalation', 'Ukraine', 5), ('election', 'Iran', 5),
            ('election', 'France', 5), ('conflict_escalation', 'Inde', 4), ('sanctions_pressure', 'Russie', 4),
            ('conflict_escalation', 'Japon', 4), ('sanctions_pressure', 'Global', 4), ('market_shock', 'Global', 4),
            ('political_crisis', 'Brésil', 4), ('conflict_escalation', 'Royaume-Uni', 3),
            ('conflict_escalation', 'États-Unis', 3), ('election', 'Royaume-Uni', 3),
            ('diplomatic_crisis', 'Turquie', 1)]
    # Plafond de 20, celui du relevé (40 depuis l'addendum 78) : la règle de priorité se vérifie à plafond atteint
    kept = det.select_candidates([{'type': t, 'location': loc, 'article_count': n} for t, loc, n in rows], limit=20)
    assert len(kept) == 20
    assert not [c for c in kept if c['location'] == 'Global']                     # avant : trois
    assert {c['type'] for c in kept} == {t for t, _, _ in rows}                    # chaque type garde sa place
    only_global = det.select_candidates([{'type': 'market_shock', 'location': 'Global', 'article_count': 9},
                                         {'type': 'election', 'location': 'Brésil', 'article_count': 2}])
    assert {c['location'] for c in only_global} == {'Global', 'Brésil'}            # sans autre histoire, elle passe
