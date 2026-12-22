"""
Résumé commun à des articles de titres différents : il n'est pas le leur et reste absent (décision de l'auteur du
29/11/2026, addendum 125).

Constat : le flux de NBC Washington (`https://www.nbcwashington.com/?rss=y`, relevé du 29/11/2026, 51 articles) donnait
à chaque article la même `<description>`, celle d'un article météo ; NBC Chicago et NBC Miami de même. Ce résumé typait et
situait les articles (« Detained UMD student… ICE custody » portait celui d'un article sur GTA VI, lu Nouvelle-Zélande).
Mesure du serveur du 29/11 (14 jours) : 27 flux, 1 825 articles sur 73 320 portent un résumé partagé par trois articles
ou plus.

Doublures : la base et l'analyse thématique (RSSManager importé à plat, comme en production) ; les titres et le résumé
sont ceux du flux réel de NBC Washington du 29/11/2026. Contrôle sur le serveur : commande de l'addendum 125.
"""

import importlib
import sys
import types
from pathlib import Path

import pytest

from Flask import rss_health as h

WEATHER = ('4 things to know about the weather: Dry start to the week Sunday evening rain Mild temperatures continue '
           'Bright skies al')
NBC_TITLES = ['Loved ones remember man shot, killed in Takoma Park',
              'Storm Team4 Forecast: Dry start to Sunday with chance for evening rain',
              'Wizards fire coach Brian Keefe after 7-13 start, name Adam Caporn interim coach',
              'Person shot inside Blue Line Metro train near Benning Road station',
              'Teen dies in Virginia State Police pursuit in Fairfax County']


@pytest.fixture
def rm(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(h.__file__).parent))
    for name, attr in (('database', 'DatabaseManager'), ('theme_analyzer', 'ThemeAnalyzer')):
        mod = types.ModuleType(name)
        setattr(mod, attr, type(attr, (), {'__init__': lambda self, *a, **k: None}))
        monkeypatch.setitem(sys.modules, name, mod)
    sys.modules.pop('rss_manager', None)
    module = importlib.import_module('rss_manager')
    yield module.RSSManager(object())
    sys.modules.pop('rss_manager', None)


def _entries(pairs):
    return [types.SimpleNamespace(title=t, link=f'https://example.org/{i}', summary=s) for i, (t, s) in enumerate(pairs)]


def test_a_summary_shared_by_articles_of_different_titles_is_dropped(rm):
    articles = rm._articles_from_entries(_entries([(t, WEATHER) for t in NBC_TITLES]), 'https://www.nbcwashington.com/?rss=y')
    assert [a['title'] for a in articles] == NBC_TITLES                # les articles restent, leurs titres aussi
    assert [a['content'] for a in articles] == [''] * len(NBC_TITLES)  # le résumé d'un autre article : absent


def test_the_same_article_repeated_keeps_its_summary(rm):
    same = [('Effondrement du toit d’une école : trois blessés', 'Le toit a cédé vers 9 heures.')] * 4
    articles = rm._articles_from_entries(_entries(same), 'https://example.org/rss')
    assert [a['content'] for a in articles] == ['Le toit a cédé vers 9 heures.'] * 4


def test_two_titles_sharing_a_summary_or_distinct_summaries_are_kept(rm):
    pairs = [('Séisme : 3 morts', 'Un séisme a frappé la région.'), ('Séisme : 5 morts', 'Un séisme a frappé la région.'),
             ('Grève à la SNCF', 'Les syndicats appellent à la grève.')]
    articles = rm._articles_from_entries(_entries(pairs), 'https://example.org/rss')
    assert [a['content'] for a in articles] == [p[1] for p in pairs]  # un titre mis à jour garde son résumé
