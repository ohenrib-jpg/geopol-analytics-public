"""
Classes de régime V-Dem (`Flask/lib/regimes.py`) sur un extrait du vrai fichier d'Our World in Data (téléchargé le
11/11/2026 : douze pays, 1995-2025). Les classes attendues sont lues dans le fichier, écrites à la main. Sur le serveur :
`python -c "from Flask.lib import regimes; r = regimes.fetch(); print(r['success'], r.get('last_year'))"`.
"""

import os

from Flask.lib import regimes

FIXTURE = os.path.join(os.path.dirname(__file__), 'fixtures', 'owid_political_regime_2026-11-11.csv')
TEXT = open(FIXTURE, encoding='utf-8').read()


def test_the_published_file_gives_the_class_of_each_country_and_year():
    out = regimes.fetch(lambda url: TEXT)
    assert out['success'] and out['last_year'] == 2025
    classes = out['classes']
    assert classes[('IN', 2016)] == 'démocratie électorale' and classes[('IN', 2017)] == 'autocratie électorale'
    assert classes[('TR', 2012)] == 'démocratie électorale' and classes[('TR', 2013)] == 'autocratie électorale'
    assert classes[('TW', 1995)] == 'autocratie fermée' and classes[('TW', 2000)] == 'démocratie libérale'
    assert classes[('HK', 2020)] == 'autocratie fermée' and classes[('KZ', 2022)] == 'autocratie électorale'


def test_a_year_not_yet_published_stays_absent_and_says_why():
    classes = regimes.parse(TEXT)
    assert regimes.class_of(classes, 'FR', 2026) == (None, 'année 2026 non publiée (dernière : 2025)')
    assert regimes.class_of(classes, 'FR', 2025)[0] == 'démocratie libérale'
    found, why = regimes.class_of(classes, 'PK', 2019)          # Pakistan : hors de l'extrait
    assert found is None and 'pays absent' in why


def test_a_failing_source_says_so():
    def broken(url):
        raise OSError('403')
    out = regimes.fetch(broken)
    assert out['success'] is False and '403' in out['error']
    assert regimes.fetch(lambda url: 'entity,code,year,regime_row_owid\n')['success'] is False
