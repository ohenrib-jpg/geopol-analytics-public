"""
Détecteur d'événements, addendum 132 :
- les formes manquantes des verbes faibles du conflit (« kill », « kills », « killing », « attacked », « tué ») se lisent,
  toujours avec un acteur armé ;
- « Congolese », « congolais » désignent deux pays (RD Congo, Congo) : un autre lieu de l'article ou l'émetteur tranche,
  sinon aucun pays (règle 8). La table écrite les donnait à la RD Congo, alors que les gentilés de Wikidata les classent
  partagés ;
- une affaire judiciaire n'est pas un acte armé (garde judiciaire, décision de l'auteur du 01/12/2026) ; « kill switch »
  n'est pas une mise à mort ;
- « Congo » seul : un autre lieu, puis l'émetteur, puis l'usage de la langue (anglais : RD Congo ; français : Congo ;
  décision de l'auteur du 01/12/2026). La langue mesurée est une doublure (`emitter.language`) : langdetect, présent sur le
  serveur, ne l'est pas ici.

Titres posés à la main, ou relevés par la mesure du serveur du 01/12/2026 (commande de l'addendum 132).
"""

import pytest

from Flask.lib import omega_zones as z
from Flask.lib import personalities
from Flask.lib.omega_zones import _norm
from Flask.tasks import event_detector_tasks as ed


@pytest.fixture(autouse=True)
def no_registry():
    personalities.set_entries([])                  # aucune personnalité : le lieu ne vient que des noms de lieux
    yield
    personalities.set_entries(None)


def _conflict(title, lang='en'):
    return ed._hits('conflict_escalation', _norm(title), lang)


@pytest.mark.parametrize('title, lang, words', [
    ('Militants attacked a village in northern Burkina Faso', 'en', {'attacked', 'militants'}),
    ('Rebels kill 12 in raid on village', 'en', {'kill', 'rebels'}),
    ('Army killing civilians, witnesses say', 'en', {'army', 'killing'}),
    ('Un soldat tué lors d\'une embuscade', 'fr', {'soldat', 'tue'}),
])
def test_the_missing_forms_of_the_weak_verbs_are_read_with_an_armed_actor(title, lang, words):
    assert set(_conflict(title, lang)) == words


@pytest.mark.parametrize('title', [
    'Police killed a suspect after a car chase',           # aucun acteur armé
    'Killing time at the airport: travellers stranded',
])
def test_a_weak_verb_without_an_armed_actor_is_not_a_conflict(title):
    assert _conflict(title) == []


@pytest.mark.parametrize('title, place', [
    ('Congolese president signs mining deal with US firm', 'Global'),                # avant : RD Congo
    ('Les Congolais manifestent contre la vie chère', 'Global'),                     # avant : RD Congo
    ('Congolese opposition leader arrested', 'Global'),                              # avant : RD Congo
    ('Congolese president signs mining deal in Kinshasa', 'RD Congo'),               # Kinshasa tranche
    ('Le président congolais en visite à Brazzaville', 'Congo'),                     # Brazzaville tranche
])
def test_the_demonym_of_the_two_congos_needs_another_place(title, place):
    assert z.locate(title, '') == place


@pytest.mark.parametrize('title, summary, lang', [
    # relevés de la mesure du 01/12/2026 : des conflits nés des verbes ajoutés, dans des affaires judiciaires
    ('Judge delays firing squad execution of US military base mass shooter',
     'Nidal Hasan, a former army psychiatrist, was sentenced to death for killing 13 people at Fort Hood', 'en'),
    ('US postpones execution of Fort Hood shooter Nidal Hasan',
     'A federal judge halted the execution of the former army major convicted of killing 13', 'en'),
    ("Syria jails soldiers for 2 years over volunteer medic's killing", '', 'en'),
    ('Israel to seek death penalty for Palestinian in first case under new law', 'accused of killing soldiers', 'en'),
    ("« Pas une décision susceptible d'être attaquée » : le rapporteur public se prononce contre la demande",
     'le militant demande la suspension', 'fr'),
    ("'Back Doors, Kill Switches': Chief Warns On Chinese Parts In Indian Defence Equipment", 'military buyers', 'en'),
])
def test_a_court_case_or_a_kill_switch_is_not_an_armed_act(title, summary, lang):
    assert ed._hits('conflict_escalation', _norm(f'{title} {summary}'), lang) == []


@pytest.mark.parametrize('title, words', [
    ("Yemen's Houthis say they attacked Saudi Arabia's Jeddah port", {'attacked', 'houthis'}),
    ('Court hears testimony as airstrikes continue in Darfur', {'airstrikes'}),     # un terme fort garde le conflit
])
def test_an_armed_act_is_still_read(title, words):
    assert set(_conflict(title)) == words


@pytest.mark.parametrize('lang, title, summary, place', [
    ('en', "Islamic State group-affiliated rebels kill at least 22 in Congo's eastern region", '', 'RD Congo'),  # avant : Congo
    ('en', 'Africa: Can the Inter-Congolese Dialogue Address Wazalendo-Linked Violence?',
     'Wazalendo fighters in eastern Congo clash with M23', 'RD Congo'),                     # mesure : Congo à tort
    ('fr', 'Le Congo organise sa présidentielle en mars', '', 'Congo'),
    (None, 'Congo: floods kill dozens', '', 'Global'),                                     # langue incertaine : aucun pays
    ('en', 'Republic of Congo holds election', '', 'Congo'),
    ('en', 'Fighting in eastern Congo near Goma', '', 'Goma'),                             # un autre lieu tranche
])
def test_congo_alone_follows_the_place_then_the_usage_of_the_language(monkeypatch, lang, title, summary, place):
    from Flask.lib import emitter
    monkeypatch.setattr(emitter, 'language', lambda text: lang)
    assert z.locate(title, summary) == place

