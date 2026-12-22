"""
L'émetteur départage un homonyme que l'article laisse ambigu (décision de l'auteur du 28/10/2026) : pays de l'extension
du domaine et langue mesurée, qui doivent concorder ; sinon le lieu reste absent (« il est préférable de renvoyer un lieu
absent que de renvoyer une fausse indication »). Le contenu de l'article décide toujours d'abord.

`langdetect` n'est pas dans l'environnement de la CI : la langue y est donnée par une doublure, qui prouve la logique.
Le dernier test lit le vrai détecteur là où il est installé (serveur) et se saute ailleurs.
"""

import pytest

from Flask.lib import country_press as cp
from Flask.lib import emitter
from Flask.lib import omega_zones as oz
from Flask.tasks import event_detector_tasks as det

GEORGIA = ('Georgia: opposition rallies as parliament votes', 'Thousands gathered outside parliament on Monday evening '
           'as lawmakers debated the bill.')
TRIPOLI = ('Tripoli : nuit de combats entre factions', 'Les affrontements ont repris dans la soirée près du port, selon '
           'des témoins.')


@pytest.fixture
def lang(monkeypatch):
    """Doublure de langdetect : la langue mesurée est celle qu'on lui donne."""
    seen = {}

    def detect(text):
        return seen.get('found')
    monkeypatch.setattr(emitter, '_detect', detect)

    def set_lang(code, prob=0.99):
        seen['found'] = None if code is None else [(code, prob)]
    return set_lang


@pytest.mark.parametrize('url, expected', [
    ('https://civil.ge/feed', 'GE'), ('https://www.bbc.co.uk/news/world/rss.xml', 'GB'),
    ('https://g1.globo.com.br/rss/g1/', 'BR'), ('https://www.lorientlejour.com.lb/rss', 'LB'),
    ('https://rss.nytimes.com/services/xml/rss/nyt/World.xml', None),             # domaine générique
    ('https://bit.ly/abc', None), ('https://news.example.io/feed', None),          # extensions détournées
    ('', None), (None, None),
])
def test_the_country_of_a_domain_is_its_national_extension(url, expected):
    assert emitter.tld_country(url) == expected


def test_a_local_feed_settles_a_name_the_article_leaves_ambiguous(lang):
    lang('en')
    assert cp.countries_in(*GEORGIA, source='https://civil.ge/feed') == ['GE']       # avant : []
    lang('fr')
    assert cp.countries_in(*TRIPOLI, source='https://www.lorientlejour.com.lb/rss') == ['LB']   # avant : Libye
    assert det._match_articles([{'id': 1, 'title': 'Georgia election: final results contested', 'summary': GEORGIA[1],
                                 'source_name': 'https://civil.ge/feed'}])[0]['location'] == 'Georgia'


def test_without_two_concordant_indices_the_place_stays_absent(lang):
    lang('en')
    assert cp.countries_in(*GEORGIA, source='https://rss.nytimes.com/x.xml') == []   # .com : rien
    assert cp.countries_in(*GEORGIA, source='https://www.bbc.co.uk/rss') == []       # le Royaume-Uni n'est pas candidat
    lang(None)
    assert cp.countries_in(*GEORGIA, source='https://civil.ge/feed') == []           # langue non mesurée
    lang('en', prob=0.80)
    assert cp.countries_in(*GEORGIA, source='https://civil.ge/feed') == []           # langue incertaine
    lang('ru')
    assert cp.countries_in(*GEORGIA, source='https://civil.ge/feed') == []           # langue qui contredit l'émetteur
    lang('ar')
    assert cp.countries_in(*TRIPOLI) == ['LY']                                       # sans émetteur : sens par défaut


def test_the_article_always_comes_before_the_emitter(lang):
    lang('en')
    assert cp.countries_in('Georgia: Atlanta voters line up', '', source='https://civil.ge/feed') == ['US']
    assert oz.locate('Grève à Marseille', '', source='https://civil.ge/feed') == 'France'


def test_a_short_title_gives_no_language(lang):
    lang('en')
    assert emitter.language('Brazil votes') is None                                  # moins de 40 caractères


def test_the_real_detector_needs_the_summary():
    """Sur le serveur (langdetect installé) : un titre seul sort italien à 0,86 (essai du 28/10/2026), donc aucune
    langue ; avec son résumé, anglais."""
    pytest.importorskip('langdetect')
    assert emitter.language('Brazil votes today: Lula, Bolsonaro deliver final push') is None
    assert emitter.language('Brazil votes today: Lula, Bolsonaro deliver final push to their campaigns. Voters across '
                            'the country head to the polls on Sunday in a runoff.') == 'en'
