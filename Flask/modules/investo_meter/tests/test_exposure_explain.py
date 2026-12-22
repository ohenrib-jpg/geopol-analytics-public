"""Investo-mètre (20/12/2026) : pays d'exposition d'une fiche, leur provenance et l'explication du score.

Constat de l'auteur sur la fiche réelle `HONA` (Honeywell Aerospace Inc., défense), confirmé par l'API du site le
20/12/2026 : score 57,2 affiché sans explication, seul pays « États-Unis 24,5 » (le risque du pays, pas sa contribution).
57,2 est la case États-Unis × défense de la carte : 82 (référence structurelle) × (0,6 + 0,4 × 24,5/100) × 1,00 (OMEGA).

Les tests échouent sur l'ancien code (pas de provenance, pas de décomposition ; score mixte non documenté calculé sur les
pays des détenteurs). Faux Redis : il prouve la logique ; contrôle réel : la fiche HONA du site après déploiement.
"""

import json

import pytest

from Flask.modules.investo_meter.service import InvestoMeterService


class _Redis:
    def __init__(self, store=None):
        self.store = dict(store or {})

    def get(self, key):
        return json.dumps(self.store[key]) if key in self.store else None

    def setex(self, key, ttl, value):
        self.store[key] = json.loads(value) if isinstance(value, str) else value
        self.ttl = getattr(self, 'ttl', {})
        self.ttl[key] = ttl


# Données de la forme réelle de HONA (API du site, 20/12/2026)
SC_HONA = {'nodes': [
    {'id': 'HONA', 'name': 'Honeywell Aerospace Inc.', 'country': '', 'source': 'registry'},
    {'id': 'Q898208', 'name': 'Honeywell', 'country': 'US', 'source': 'wikidata'},
    {'id': 'Q743004', 'name': 'aircraft engine', 'country': '', 'source': 'wikidata'},
    {'id': 'Q1', 'name': 'Filiale tchèque (exemple)', 'country': 'CZ', 'source': 'wikidata'}],
    'edges': [{'relation': 'parent', 'source': 'Q898208', 'target': 'HONA'},
              {'relation': 'product', 'source': 'HONA', 'target': 'Q743004'},
              {'relation': 'subsidiary', 'source': 'HONA', 'target': 'Q1'}]}
HEATMAP = {'US': {'defense': 57.2}, 'CZ': {'defense': 40.0}, 'NO': {'defense': 30.0},
           '_omega': {'factor': 1.0, 'risk_level': 'STABLE'}, '_enriched': True}
COUNTRIES = [{'code': 'US', 'risk': 24.5, 'risk_source': 'live'}]


def _svc(store, registry=None):
    svc = InvestoMeterService.__new__(InvestoMeterService)
    svc._redis = _Redis(store)
    svc._touch_tickers = lambda t: None
    svc._load_registry_assets = lambda: registry or []
    svc.get_asset_press = lambda tk, name: {}
    svc._fetch_price_history = lambda tk: []
    svc._get_yfinance = lambda: None
    return svc


def _board(geo=57.2, expo=('US',)):
    return [{'ticker': 'HONA', 'name': 'Honeywell Aerospace Inc.', 'sector': 'defense', 'cls': 'stock',
             'expo': list(expo), 'geoScore': geo, 'price': 171.37, 'ccy': 'USD'}]


def test_the_exposure_score_is_explained_country_by_country():
    store = {'investo:assets:all': _board(), 'investo:heatmap': HEATMAP, 'investo:countries': COUNTRIES,
             'investo:supplychain:HONA': SC_HONA,
             'ticker:profile:HONA': {'holders': [{'Holder': 'Vanguard Group Inc'}, {'Holder': 'Norges Bank'}]}}
    a = _svc(store).get_asset_detail('HONA')
    ec = {e['code']: e for e in a['exposed_countries']}
    us = ec['US']
    assert us['counted'] is True and us['sector_score'] == 57.2
    assert us['sources'] == ['siège social (registre)', 'maison mère (Wikidata)',
                             'détenteur institutionnel (pays du gérant)']
    assert us['cell'] == {'base': 82, 'risk_factor': 0.698, 'omega_factor': 1.0, 'static': False}
    # Avant : ces pays n'avaient ni provenance ni statut. La filiale compte (décision de l'auteur du 20/12/2026),
    # le pays du gérant non
    assert ec['CZ']['counted'] is True and ec['CZ']['sources'] == ['filiale (Wikidata) : Filiale tchèque (exemple)']
    assert ec['NO']['counted'] is False and ec['NO']['sources'] == ['détenteur institutionnel (pays du gérant)']
    assert a['geoScore'] == 48.6                                   # (57,2 + 40,0) / 2
    assert a['geo_explain']['counted'] == ['US', 'CZ'] and a['geo_explain']['sector_label'] == 'Défense & Aéro'


def test_holder_countries_alone_give_no_exposure_score():
    # Tableau sans pays (classification en attente) : avant, la fiche calculait une formule mixte non documentée
    # (carte 0,4 + risque 0,4 + sanctions) sur le pays du gérant (Norges Bank → NO)
    store = {'investo:assets:all': _board(geo=None, expo=()), 'investo:heatmap': HEATMAP, 'investo:countries': COUNTRIES,
             'ticker:profile:HONA': {'holders': [{'Holder': 'Norges Bank'}]}}
    svc = _svc(store)
    a = svc.get_asset_detail('HONA')
    assert a['geoScore'] is None
    assert [(e['code'], e['counted']) for e in a['exposed_countries']] == [('NO', False)]
    assert svc._redis.ttl['investo:asset:HONA'] == 120          # pays en cours de classification : cache court


def test_the_registry_country_is_used_before_the_board_is_recomputed():
    store = {'investo:assets:all': _board(geo=None, expo=()), 'investo:heatmap': HEATMAP, 'investo:countries': COUNTRIES}
    registry = [{'ticker': 'HONA', 'name': 'Honeywell Aerospace Inc.', 'sector': 'defense', 'cls': 'stock',
                 'expo': ['US']}]
    a = _svc(store, registry).get_asset_detail('HONA')
    # Avant : aucun pays jusqu'au recalcul horaire du tableau, puis 30 min de cache de la fiche
    assert a['expo'] == ['US'] and a['geoScore'] == 57.2


@pytest.mark.parametrize('risk_source,expected', [('fallback', None)])
def test_an_unmeasured_country_risk_has_no_risk_factor(risk_source, expected):
    heat = {'US': {'defense': 82, '_static': True}, '_omega': {'factor': 1.0}}
    store = {'investo:assets:all': _board(), 'investo:heatmap': heat,
             'investo:countries': [{'code': 'US', 'risk': 30, 'risk_source': risk_source}]}
    a = _svc(store).get_asset_detail('HONA')
    us = a['exposed_countries'][0]
    assert us['cell']['risk_factor'] is expected and us['cell']['static'] is True and a['geoScore'] == 82.0


WIKI_HONA = [{'relation': 'parent', 'country': 'US', 'name': 'Honeywell', 'wikidata_id': 'Q898208'},
             {'relation': 'subsidiary', 'country': 'CZ', 'name': 'Honeywell spol. s r.o.', 'wikidata_id': 'Q2'},
             {'relation': 'subsidiary', 'country': 'CZ', 'name': 'Honeywell Brno', 'wikidata_id': 'Q3'},
             {'relation': 'subsidiary', 'country': '', 'name': 'Sans pays', 'wikidata_id': 'Q4'}]


def test_subsidiaries_from_wikidata_count_once_per_country_on_the_page_and_on_the_board():
    store = {'investo:heatmap': HEATMAP, 'investo:countries': COUNTRIES, 'investo:wikidata:HONA': WIKI_HONA}
    registry = [{'ticker': 'HONA', 'name': 'Honeywell Aerospace Inc.', 'sector': 'defense', 'cls': 'stock',
                 'expo': ['US']}]
    svc = _svc(dict(store), registry)
    board = svc.get_assets(force=True)
    # Avant : seul le siège comptait (57,2)
    assert board[0]['geoScore'] == 48.6 and board[0]['expo'] == ['US']
    page = _svc(dict(store, **{'investo:assets:all': board}), registry).get_asset_detail('HONA')
    cz = next(e for e in page['exposed_countries'] if e['code'] == 'CZ')
    assert cz['counted'] and cz['sources'] == ['filiale (Wikidata) : Honeywell spol. s r.o., Honeywell Brno']
    assert page['geoScore'] == board[0]['geoScore']               # un seul calcul, fiche et tableau


def test_a_subsidiary_seen_only_in_the_supply_chain_graph_counts_alike_on_the_board_and_on_the_page():
    # Cache des relations Wikidata expiré (24 h), graphe de la chaîne encore en cache (1 h) : mêmes pays comptés
    store = {'investo:heatmap': HEATMAP, 'investo:countries': COUNTRIES, 'investo:supplychain:HONA': SC_HONA}
    registry = [{'ticker': 'HONA', 'name': 'Honeywell Aerospace Inc.', 'sector': 'defense', 'cls': 'stock',
                 'expo': ['US']}]
    board = _svc(dict(store), registry).get_assets(force=True)
    page = _svc(dict(store, **{'investo:assets:all': board}), registry).get_asset_detail('HONA')
    assert board[0]['geoScore'] == page['geoScore'] == 48.6
    assert page['geo_explain']['counted'] == ['US', 'CZ']


def test_a_subsidiary_in_gabon_has_a_country():
    # « Total Gabon » (filiale de TotalEnergies) restait sans pays : Q1000 manquait à la table écrite à la main
    assert InvestoMeterService.QID_TO_ISO2['Q1000'] == 'GA'
    assert InvestoMeterService.QID_TO_ISO2['Q55'] == 'NL'          # la table écrite à la main reste prioritaire
