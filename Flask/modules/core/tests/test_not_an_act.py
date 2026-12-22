"""
Accidents et complots (décisions de l'auteur du 23/11/2026, addendum 114) : un conflit lu seulement par un terme faible et
un acteur armé n'en est pas un quand l'article rapporte un accident ou un projet d'attaque ; un appareil abattu ou
intercepté n'est pas un accident ; un terme fort garde le conflit.

Titres et débuts de corps marqués « réel » : relevé du serveur du 23/11/2026 (30 jours) ; les autres sont construits.
Les tests marqués « avant » échouent sur l'ancien code (l'article y était un conflit).
"""

import pytest

from Flask.lib.omega_zones import _norm
from Flask.tasks import event_detector_tasks as ed


def _conflict(title, body='', lang='en'):
    return ed._hits('conflict_escalation', _norm(f'{title} {body}'), lang)


@pytest.mark.parametrize('title, body', [
    ('Two Indonesian army soldiers killed in helicopter crash',
     'Two Indonesian Army soldiers were killed after an Mi-17V5 helicopter crashed in the waters off Sungai Perlu '
     'Village,'),
    ('19 Killed As Russian Military Transport Plane Crashes In Siberia',
     'According to local reports, no one aboard the plane survived.'),
    ('4 killed,11 injured in Italian helicopter crash during EU peacekeeping operation in Bosnia',
     "Two Italian Army personnel and two Red Cross volunteers were killed after a helicopter carrying 15 people crashed "
     "in Bosnia's Brcko district"),
])
def test_a_military_accident_is_not_a_conflict(title, body):                     # réel ; avant : conflit
    assert _conflict(title, body) == []


@pytest.mark.parametrize('title, body', [
    ('US charges 3 men with plotting terror attacks, including planned assault on UK airbase',
     'U.S. authorities have charged three men with plotting a campaign of nearly 20 attacks targeting Jewish '
     'communities in Europe and the U.S., along with a British military base.'),
    ("Russia's FSB Thwarted Series of Terrorist Attacks Planned by Ukraine Using Bombs",
     'MOSCOW (Sputnik) - The Russian Federal Security Service (FSB) said on Monday that it had thwarted a series of '
     'terrorist attacks planned by the Ukrainian special services'),
])
def test_a_plot_foiled_or_charged_is_not_a_conflict(title, body):               # réel ; avant : conflit
    assert _conflict(title, body) == []


def test_a_french_plot_is_not_a_conflict():
    title = "\"Projet d'attentat\" sur la base anglaise de Fairford : Washington inculpe trois \"agents iraniens\""
    body = ("Les États-Unis ont annoncé mardi l'inculpation de trois \"agents iraniens\", dont un responsable présumé "
            "des Brigades du Hezbollah, déjà incarcéré aux États-Unis, accusé d'avoir préparé en septembre une attaque")
    assert _conflict(title, body, 'fr') == []                                     # réel ; avant : conflit


def test_an_aircraft_shot_down_or_intercepted_is_not_an_accident():
    body = 'The missile crashed in a field after it was intercepted by Ukrainian air defence, the army said.'  # construit
    assert _conflict('Upgraded Russian cruise missile crashes in Ukraine', body) == ['army', 'missile']


def test_a_strong_term_keeps_the_conflict_whatever_the_markers():
    assert _conflict('Israeli airstrikes kill 12 in Gaza after a crash of talks') == ['airstrikes']   # construit
    assert _conflict('Airstrike foils plot as army hits militants') == ['airstrike']


def test_an_armed_attack_without_marker_stays_a_conflict():
    assert _conflict('Rebels attack village, 20 killed, the army said') == ['army', 'attack', 'killed', 'rebels']
