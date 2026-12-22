"""
Compteur de la page d'accueil : « Pays et territoires » (ONU, ISO 3166), États et territoires comme le compteur
« Territoires » de la page démographique (décision déjà tranchée ; relevé de l'auteur du 06/11/2026 : « 239 Pays
couverts », des territoires comptés comme des pays ; et 161, chiffre fixe, quand les avis manquaient). La page lit
d'abord l'instantané Celery (/api/snapshot/homepage), puis /api/system-stats : les deux comptent de la même façon. Avis
en doublure : le compte réel se lit sur le serveur (`curl -s localhost:5000/api/system-stats`, champ `countries`,
après expiration du cache).
"""

import json
from pathlib import Path

from Flask.modules.core import routes

ROOT = Path(__file__).resolve().parents[4]


def test_states_and_territories_are_counted_and_absence_is_not_a_plausible_number():
    assert routes.territories_covered({'FR': {}, 'PR': {}, 'GU': {}, 'HK': {}}) == 4
    assert routes.territories_covered(None) is None and routes.territories_covered({}) is None   # avant : 161
    assert routes.territories_covered(['FR']) is None


class FakeRedis:
    """Doublure de Redis : avis aux voyageurs en clé, aucune autre statistique."""
    def __init__(self, advisories):
        self.data = {'travel:advisories:latest': json.dumps(advisories) if advisories is not None else None}

    def get(self, key):
        return self.data.get(key)

    def llen(self, key):
        return 0

    def setex(self, key, ttl, value):
        self.data[key] = value


def test_the_homepage_snapshot_counts_like_the_api():
    from Flask.tasks.snapshot_tasks import _get_system_stats
    stats = _get_system_stats(FakeRedis({'FR': {}, 'PR': {}, 'GU': {}, 'HK': {}}), None)
    assert stats['countries'] == routes.territories_covered({'FR': {}, 'PR': {}, 'GU': {}, 'HK': {}}) == 4
    assert _get_system_stats(FakeRedis(None), None)['countries'] is None   # avant : 161


def test_the_label_says_territories_in_every_language():
    for lang in ('fr', 'en', 'es', 'ru', 'zh'):
        i18n = json.loads((ROOT / 'static' / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))
        label = i18n['index']['ss_countries']
        assert 'souverain' in i18n['index']['ss_countries_title'] or lang != 'fr'   # définition de l'auteur (infobulle)
        assert label.lower() not in ('pays couverts', 'countries covered', 'países cubiertos', 'охваченные страны',
                                     '覆盖国家')                          # avant : « Pays couverts »
    assert 'Pays et territoires' in (ROOT / 'templates' / 'index.html').read_text(encoding='utf-8')
