"""
ICR France et Allemagne : la source Eurostat (constat du serveur, 17/10/2026).

Le serveur publiait pour FR et DE un ICR sans aucune composante. Deux causes cumulées, vérifiées sur l'API le
17/10/2026 :
- la requête demandait plusieurs catégories sous la forme `coicop=CP00+CP01+…` : l'API ne renvoie alors aucune
  catégorie (il faut répéter le paramètre) ;
- le jeu `prc_hicp_midx` (COICOP 1999) est gelé à décembre 2025 depuis février 2026 ; le jeu courant est
  `prc_hicp_minr` (ECOICOP version 2, dimension `coicop18`, total `TOTAL`, ancien « divers » scindé en CP12 et
  CP13), qui publie directement le taux annuel (`RCH_A`).

Les données de test sont les vraies réponses d'Eurostat du 17/10/2026 (fixtures/) ; la fausse API ne fait que
reproduire leur comportement (une catégorie par paramètre répété, rien avec des « + »). Ces tests échouaient sur
l'ancien code. Contrôle réel sur le serveur : `redis-cli GET economic:icr:FR:signals` après le prochain calcul.
"""

import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
import requests

FIXTURES = Path(__file__).parent / 'fixtures'
NEW = json.loads((FIXTURES / 'eurostat_prc_hicp_minr_FR_DE_2026-09.json').read_text(encoding='utf-8'))
OLD_EMPTY = json.loads((FIXTURES / 'eurostat_prc_hicp_midx_plus_syntax_empty.json').read_text(encoding='utf-8'))


class _Resp:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload


def _eurostat(url, *a, **k):
    """Comportement observé de l'API : le jeu ECOICOP 2 ne répond qu'aux catégories passées une à une."""
    query = parse_qs(urlparse(url).query)
    if 'prc_hicp_minr' in url and len(query.get('coicop18', [])) > 1:
        return _Resp(NEW)
    return _Resp(OLD_EMPTY)


def _run(monkeypatch, store=None, fake_get=_eurostat):
    from Flask.tasks import scheduled_tasks
    from Flask.modules.economic.connectors import carburants_gouv, fao, open_prices

    class _Down:
        def __init__(self, *a, **k):
            raise RuntimeError('source indisponible dans le test')

    for module, name in ((fao, 'FAOFoodIndexConnector'), (open_prices, 'OpenPricesConnector'),
                         (carburants_gouv, 'CarburantsGouvConnector')):
        monkeypatch.setattr(module, name, _Down)
    store = dict(store or {})
    written = {}
    monkeypatch.setattr(scheduled_tasks, 'redis_conn', lambda: None)
    monkeypatch.setattr(scheduled_tasks, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(scheduled_tasks, 'redis_set', lambda key, value, ttl=None: written.__setitem__(key, value))
    monkeypatch.setattr(requests, 'get', fake_get)
    return scheduled_tasks.precompute_real_cost_index(), written


def test_france_and_germany_get_their_eurostat_categories(monkeypatch):
    ret, written = _run(monkeypatch)
    # Taux annuels de septembre 2026 publiés par Eurostat : ensemble FR 3,4 %, DE 3,3 %
    for cc, total in (('FR', 103.4), ('DE', 103.3)):
        icr = written[f'economic:icr:{cc}:signals']
        assert icr['components_available'] >= 6, cc                                  # avant : 0
        assert icr['icr_index'] is not None and icr['official_cpi'] == pytest.approx(total), cc
        assert 'ECOICOP' in icr['sources'].get('hicp', '') and '2026-09' in icr['sources']['hicp']
    assert ret['success'] is True and written['economic:icr:OECD:signals']['icr_index'] is not None


def test_the_oecd_average_uses_measured_countries_only(monkeypatch):
    def down(url, *a, **k):
        raise requests.ConnectionError('Eurostat injoignable')
    ret, written = _run(monkeypatch, fake_get=down)
    assert written['economic:icr:FR:signals']['icr_index'] is None                     # aucune composante
    oecd = written.get('economic:icr:OECD:signals')
    assert ret['success'] is True and oecd is not None                                # avant : TypeError (None)
    assert oecd['icr_index'] is None and oecd['countries'] == []


def test_a_stale_eurostat_dashboard_does_not_give_the_official_cpi(monkeypatch):
    # Cas du serveur : l'API répond 200 sans catégorie, le secours du tableau de bord prend le relais ; il lit
    # prc_hicp_manr, gelé à décembre 2025. Une inflation vieille de dix mois n'est pas l'IPC du moment.
    dashboard = {'countries': {'FR': {'indicators': {'inflation': {'value': 0.8, 'period': '2025-12'}}}}}
    ret, written = _run(monkeypatch, store={'eurostat:eu_dashboard': dashboard},
                        fake_get=lambda *a, **k: _Resp(OLD_EMPTY))
    assert written['economic:icr:FR:signals']['official_cpi'] is None                 # avant : 100,8 (déc. 2025)


def test_an_effort_rate_with_a_missing_constrained_component_is_absent():
    # Même garantie depuis le taux d'effort par quintile (17/10/2026) : un poste contraint sans prix rend le taux
    # absent, il n'est jamais compté à 100 (avant : alimentation absente comptée à 100)
    from Flask.modules.economic.household_budget import effort_by_quintile, parse_index_levels
    levels_js = json.loads((FIXTURES / 'eurostat_prc_hicp_minr_I15_FR_DE_2015-2026-09.json').read_text(encoding='utf-8'))
    levels = parse_index_levels(levels_js, 'FR')
    del levels['CP01']
    effort = effort_by_quintile('FR', levels)
    assert effort['status'] == 'unavailable' and effort['missing_prices'] == ['CP01'] and 'quintiles' not in effort


def test_insurance_and_health_cover_are_requested_and_counted():
    # ECOICOP v2 a sorti de l'ancien CP12 « divers » les assurances et services financiers. Ne lire que CP13 perdait les
    # mutuelles (premier défaut de la PR #103). Depuis la décision du 17/10/2026, la complémentaire santé (CP1212) entre
    # dans « santé » ; les autres assurances et les services financiers restent dans « divers ».
    from Flask.modules.economic.real_cost_index import eurostat_hicp_url, parse_hicp_annual
    asked = parse_qs(urlparse(eurostat_hicp_url('FR')).query)['coicop18']
    assert {'CP1212', 'CP1211', 'CP1213', 'CP1214', 'CP122', 'CP13'} <= set(asked)
    for cc in ('FR', 'DE'):
        with_insurance, _ = parse_hicp_annual(NEW, cc)
        stripped = json.loads(json.dumps(NEW))
        cats = stripped['dimension']['coicop18']['category']['index']
        drop = {cats['CP1212']}
        ids, size = stripped['id'], stripped['size']
        i_cat = ids.index('coicop18')
        stride = 1
        for d in range(i_cat + 1, len(ids)):
            stride *= size[d]
        stripped['value'] = {k: v for k, v in stripped['value'].items() if (int(k) // stride) % size[i_cat] not in drop}
        without, _ = parse_hicp_annual(stripped, cc)
        assert with_insurance['health'] != without['health'], cc                    # la mutuelle compte en santé
        assert with_insurance['misc'] == without['misc'], cc                        # et plus en divers


# ── Mois de l'estimation rapide (constat du serveur, 07/11/2026) ─────────────────────────────────────────────────────
# L'ICR France et Allemagne n'avait plus aucune composante depuis la fin octobre : la requête ne demandait que le
# dernier mois (`lastTimePeriod=1`), octobre 2026, publié en estimation rapide (`status: e`) avec le seul total ; les
# sous-indices d'un mois arrivent vers le milieu du mois suivant. Le trou se rouvre chaque mois. Données de test : vraie
# réponse d'Eurostat du 07/11/2026, trois mois, FR et DE (août et septembre complets, octobre total seul).
FLASH = json.loads((FIXTURES / 'eurostat_prc_hicp_minr_FR_DE_2026-08_to_10_flash.json').read_text(encoding='utf-8'))


def test_the_flash_month_does_not_erase_the_last_complete_month():
    from Flask.modules.economic.real_cost_index import parse_hicp_annual
    for cc in ('FR', 'DE'):
        out, month = parse_hicp_annual(FLASH, cc)
        assert month == '2026-09', cc                                    # avant : 2026-10, total seul
        assert {'food', 'housing', 'energy', 'transport', 'health'} <= set(out), cc


def test_the_request_asks_for_more_than_the_flash_month():
    from Flask.modules.economic.real_cost_index import eurostat_hicp_url
    assert int(parse_qs(urlparse(eurostat_hicp_url('FR')).query)['lastTimePeriod'][0]) >= 3


def test_the_icr_keeps_its_components_during_the_flash_fortnight(monkeypatch):
    ret, written = _run(monkeypatch, fake_get=lambda *a, **k: _Resp(FLASH))
    for cc in ('FR', 'DE'):
        icr = written[f'economic:icr:{cc}:signals']
        assert icr['components_available'] >= 6, cc                    # avant : 0
        assert '2026-09' in icr['sources']['hicp'], cc


def test_the_fao_index_is_read_where_the_fao_publishes_it():
    # L'ancienne adresse (…/Food_price_indices_data_jul14.csv) répond 404 (essai du 07/11/2026) ; la page de l'indice
    # renvoie vers la bibliothèque `wfs-library`. Le format du fichier (ligne de titre, ligne de base 2014-2016 = 100,
    # en-tête, ligne vide) est lu tel quel : 442 mois, octobre 2026 à 133,9 (essai du 07/11/2026).
    from Flask.modules.economic.connectors import fao
    assert fao.FAO_CSV_URL.endswith('/wfs-library/food_price_indices_data.csv')
    text = ('﻿FAO Food Price Index,,,,,,,,\n2014-2016=100,,,,,,,,\nDate,Food Price Index,Meat,Dairy,Cereals,Oils,'
            'Sugar,,\n,,,,,,,,\n2025-10,126.4,125.0,141.7,103.8,169.4,94.1,,\n2026-10,133.9,125.5,117.8,116.8,199.2,'
            '121.3,,\n')
    conn = fao.FAOFoodIndexConnector(config={})
    conn._get_cached = lambda *a, **k: None
    conn._set_cache = lambda *a, **k: None
    from types import SimpleNamespace
    conn.session.get = lambda *a, **k: SimpleNamespace(status_code=200, text=text)
    rows = conn._fetch_csv()
    assert [r['date_raw'] for r in rows] == ['2025-10', '2026-10'] and rows[-1]['composite'] == 133.9
