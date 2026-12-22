"""
ESI : les profils OWID dont il dépend doivent durer jusqu'au téléchargement suivant (constat du serveur, 17/10/2026).

`fetch_owid` tourne le lundi ; il écrivait `energy:owid:g7ru` pour 25 h, si bien que `compute_esi` (quotidien) ne
trouvait plus rien du mardi au dimanche : l'ESI n'existait qu'un jour sur sept. Les profils sont annuels (millésime
OWID publié dans chaque profil) : les garder une semaine ne fabrique rien. Ce test échouait sur l'ancien code ; la
doublure prouve la logique, pas les données du serveur (contrôle : `redis-cli TTL energy:owid:g7ru`).
"""

from Flask.modules.economic.connectors import owid_energy
from Flask.tasks import energy_tasks

WEEK = 7 * 86400


class _Connector:
    def __init__(self, timeout=None):
        pass

    def fetch_all(self):
        return {'FRA': [{'year': 2024, 'primary_energy_consumption': 2500.0}]}

    def extract_g7ru_profiles(self, all_data):
        return {'FR': {'year': 2024}}


class _Lock:
    def set(self, *a, **k):
        return True

    def delete(self, *a):
        return True


def test_the_weekly_owid_profiles_outlive_the_week(monkeypatch):
    monkeypatch.setattr(owid_energy, 'OWIDEnergyConnector', _Connector)
    monkeypatch.setattr(energy_tasks, 'redis_conn', lambda: _Lock())
    ttls = {}
    monkeypatch.setattr(energy_tasks, 'redis_set', lambda key, value, ttl=None: ttls.__setitem__(key, ttl))
    assert energy_tasks.fetch_owid_energy()['success'] is True
    assert ttls['energy:owid:g7ru'] > WEEK and ttls['energy:owid:g7ru_full'] > WEEK     # avant : 90 000 s (25 h)
