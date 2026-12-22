"""Une dépendance commerciale sans source reste absente, et le journal le dit (audit fonctionnel du 17/12/2026, lot 3).

Journal du serveur (A18) : « Eurostat indisponible, utilisation estimations par défaut », 9 218 fois en 30 jours. Le
code rend pourtant `ABSENT` depuis l'audit des données (F5) : le message annonçait une estimation qui n'existe plus.

Doublure : un client Eurostat qui répond en échec, comme le serveur (404 sur le jeu Comext). Pas de COMTRADE.
"""
import logging

from Flask.fluxStrategiques.indicators.trade_dependency import TradeDependencyIndicator


class _EurostatEnEchec:
    def get_trade_by_cn(self, cn_code, region, year):
        return {'success': False, 'error': 'HTTP 404'}


def test_no_source_gives_an_absent_dependency_and_an_honest_log(caplog):
    caplog.set_level(logging.WARNING)
    ind = TradeDependencyIndicator(eurostat_client=_EurostatEnEchec(), comtrade_client=None)
    out = ind.analyze_material('LITHIUM', region_code='EU27', cn_code='283691')
    assert out['data_source'] == 'ABSENT'
    assert out['dependency_ratio'] is None and out['risk_score'] is None
    text = ' '.join(r.getMessage() for r in caplog.records)
    assert 'estimations par défaut' not in text
    assert 'Eurostat sans donnée pour LITHIUM' in text and 'dépendance non mesurée' in text
