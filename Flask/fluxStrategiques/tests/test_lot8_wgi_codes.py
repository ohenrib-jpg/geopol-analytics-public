"""Lot 8 de l'audit fonctionnel (20/12/2026) : la gouvernance (WGI) n'est demandée que pour des codes pays.

Constat de la commande T8 sur le serveur : 1 245 erreurs « The provided parameter value is not valid » en 3 jours, toutes
pour le « pays » `other`, part résiduelle des parts de production de référence (chaînes de dépendance) que l'agrégateur
ajoutait à la liste des pays. Depuis l'environnement de développement, l'API répond pour les 38 codes des catalogues.
Doublures : client Banque mondiale et collecteur. Contrôle sur le serveur : le message disparaît du journal (L8, § 6).
"""


class _WB:
    def __init__(self):
        self.asked = []

    def fetch_indicators(self, country_code, indicators=None):
        self.asked.append(country_code)
        return [{'indicator': {'id': 'GOV_WGI_CC.EST'}, 'value': 0.5}]


def test_a_residual_share_is_not_a_country():
    from Flask.fluxStrategiques.data_collector import is_country_code
    assert [c for c in ['CN', 'MA', 'other', 'COD', 'cn', '', None] if is_country_code(c)] == ['CN', 'MA', 'COD']


def test_the_collector_asks_the_world_bank_only_for_country_codes(monkeypatch):
    from Flask.fluxStrategiques.data_collector import FluxStrategiquesDataCollector
    c = FluxStrategiquesDataCollector.__new__(FluxStrategiquesDataCollector)
    wb = _WB()
    c.wb_client = wb
    c.logger = __import__('logging').getLogger('t')
    c._call_api = lambda api_name, func, args=(), kwargs=None, cache_key=None: func(*args, **(kwargs or {}))
    c._wgi_cache_store = lambda *a: None
    c._wgi_cache_load = lambda *a: None
    c._wgi_cpi_fallback = lambda *a: None
    out = c.get_wgi_governance_scores(['CN', 'other'])
    # Avant : « other » était demandé à la Banque mondiale, six fois (une par indicateur)
    assert wb.asked == ['CN'] and set(out) == {'CN'}


def test_the_aggregator_adds_reference_countries_but_not_the_residual_share(monkeypatch):
    from Flask.fluxStrategiques.analytics import risk_aggregator as ra
    seen = {}

    class Collector:
        def get_comprehensive_data(self, code, info, region):
            seen['producers'] = info['main_producers']
            raise RuntimeError('arrêt du test')

    agg = ra.SupplyRiskAggregator.__new__(ra.SupplyRiskAggregator)
    agg.data_collector = Collector()
    agg.logger = __import__('logging').getLogger('t')
    monkeypatch.setattr(agg, '_get_production_shares', lambda code, info: {'CN': 0.55, 'MA': 0.15, 'other': 0.30},
                        raising=False)
    try:
        agg.analyze_material_risk(next(iter(ra.STRATEGIC_MATERIALS)))
    except Exception:
        pass
    assert 'other' not in seen['producers'] and {'CN', 'MA'} <= set(seen['producers'])
