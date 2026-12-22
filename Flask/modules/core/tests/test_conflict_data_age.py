"""
Indice de conflit : une donnée reprise porte sa date, et cesse de pousser au-delà de 45 jours (audit, addendum 78).

Relevé du serveur du 05/11/2026 : depuis le 2 ou 3 novembre, HDX répond au serveur 202, corps vide,
`x-amzn-waf-action: challenge` (contrôle anti-robot), sur le téléchargement des fichiers ACLED. L'indice reprenait
alors la valeur de la veille pour les 76 pays, sans limite d'âge, avec un `computed_at` du jour ; le cache disque du
connecteur (vraies données ACLED du 2 novembre) était ignoré au-delà de 24 h.

Connecteur, indice et graphe reçoivent des doublures : elles prouvent la logique, pas l'état du serveur.
"""

import gzip
import json
import os
import time
from datetime import datetime, timedelta

from Flask.lib import omega_graph as og
from Flask.modules.investo_meter import conflict_index as ci

NAMES = {'NG': 'Nigéria', 'IR': 'Iran'}
NOW = datetime(2026, 11, 5, 4, 0)


def test_a_refused_download_falls_back_on_the_dated_disk_cache(tmp_path, monkeypatch):
    from Flask.security_governance.acled_hdx_connector import ACLEDHDXConnector
    hdx = ACLEDHDXConnector(cache_dir=str(tmp_path))
    rows = [{'Year': 2026, 'Month': 'October', 'Events': 40, 'Fatalities': 281}]
    path = hdx._disk_cache_path('Nigeria')
    with gzip.open(path, 'wt', encoding='utf-8') as f:
        json.dump(rows, f)
    three_days_ago = time.time() - 3 * 86400
    os.utime(path, (three_days_ago, three_days_ago))

    def refused(country, kind):
        raise ValueError('File is not a zip file')                     # 202 du contrôle anti-robot
    monkeypatch.setattr(hdx, '_download_country', refused)
    assert hdx.get_monthly_totals('Nigeria') == {(2026, 10): {'events': 40, 'fatalities': 281}}   # avant : l'échec
    assert hdx.data_as_of('Nigeria') == datetime.utcfromtimestamp(three_days_ago).isoformat()


class DatedACLED:
    def __init__(self, data, as_of):
        self.data, self.as_of = data, as_of

    def get_monthly_totals(self, name, kind):
        if name not in self.data:
            raise ValueError(f'pas de données pour {name}')
        return self.data[name][kind]

    def data_as_of(self, name, kind):
        return self.as_of


class NoSession:
    def get(self, url, timeout=None):
        raise ConnectionError('hors ligne')


def _series():
    months = ci.months_back((2026, 10), 30)
    return {'Nigeria': {'political_violence': {k: {'events': 30, 'fatalities': 300} for k in months},
                        'demonstration': {k: {'events': 5, 'fatalities': 0} for k in months}}}


def test_each_country_of_the_index_carries_the_date_of_its_data():
    cached = '2026-11-02T05:02:00'
    first = ci.build_index(['NG'], DatedACLED(_series(), cached), NoSession(), now=NOW)
    assert first['countries']['NG']['data_as_of'] == cached            # avant : aucune date
    assert first['sources']['acled']['status'] == 'cache' and first['sources']['acled']['cached'] == ['NG']
    second = ci.build_index(['NG'], DatedACLED({}, None), NoSession(), now=NOW + timedelta(days=1), previous=first)
    assert second['countries']['NG']['stale'] and second['countries']['NG']['data_as_of'] == cached   # reprise datée


def _index(**countries):
    return {'computed_at': '2026-11-05T03:50:00Z', 'reference_month': '2026-10', 'countries': countries}


def test_old_or_undated_reused_data_makes_no_hotspot():
    level = {'score': 52.0, 'lethal': 52.0, 'floor': 28.3}
    nodes, meta = og.hotspot_nodes(_index(NG=dict(level, stale=True),                       # reprise sans date
                                          IR=dict(level, stale=True, data_as_of='2026-09-01T05:00:00')),
                                   NAMES, now=NOW)
    assert nodes == [] and sorted(meta['outdated']) == ['IR', 'NG']    # avant : deux points chauds
    nodes, _ = og.hotspot_nodes(_index(NG=dict(level, stale=True, data_as_of='2026-11-02T05:02:00')), NAMES, now=NOW)
    assert [n['id'] for n in nodes] == ['hotspot_NG']                  # trois jours : encore valable
