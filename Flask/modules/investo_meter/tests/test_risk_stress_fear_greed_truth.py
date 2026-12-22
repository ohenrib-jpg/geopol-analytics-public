"""
Risque pays : les composantes « Stress Index » et « Fear & Greed » ne s'inventent pas une valeur quand leur source manque
(REGLES_DU_PROJET.md « Vérité des données » 1 et 3 ; décision du 26/10/2026 : on corrige la source, et chaque affichage d'une même source
dit la même chose).

Avant correction : `stress_data.get('score') or stress_data.get('value', 50)` : un Stress Index sans source (score publié 0) ou
sans valeur devenait 50 et entrait dans le composite (poids 5 %) ; `fg.get('score') or fg.get('value', 50)` : un Fear & Greed
sans valeur devenait 50, et un score réel de 0 était écrasé par `value`. Désormais la composante est absente (et le composite
se renormalise sur les autres), un zéro mesuré reste un zéro. Doublures de Redis : la logique est prouvée, pas le cache du
serveur.
"""

import pytest

from Flask.modules.investo_meter.tests.test_service import make_service, put


def rows_for(svc, code='IL'):
    put(svc, 'sec:local_conflicts:7_1', {'features': [{'properties': {'location': 'Jerusalem', 'tension_score': 80}}]})
    assessment = svc._country_risk_assessment(code)
    return assessment, {r['id']: r for r in assessment['formula']['components']}


def base_score():
    svc = make_service()
    return rows_for(svc)[0]['score']


def test_a_stress_index_without_source_is_not_a_component():
    svc = make_service()
    put(svc, 'stress:index', {'success': False, 'score': None, 'level': 'UNKNOWN', 'data_quality': {'available_sources': 0}})
    assessment, rows = rows_for(svc)
    assert rows['stress']['status'] == 'missing'
    assert assessment['score'] == base_score()                       # le composite est celui des autres composantes


def test_an_old_cached_stress_index_with_no_source_is_not_a_component_either():
    svc = make_service()
    put(svc, 'stress:index', {'success': True, 'score': 0, 'level': 'CALM', 'data_quality': {'available_sources': 0}})
    _, rows = rows_for(svc)
    assert rows['stress']['status'] == 'missing'


def test_a_stress_index_without_a_score_is_not_a_component():
    svc = make_service()
    put(svc, 'stress:index', {'success': True, 'level': 'LOW'})
    _, rows = rows_for(svc)
    assert rows['stress']['status'] == 'missing'


def test_a_measured_zero_stress_is_a_component_with_value_zero():
    svc = make_service()
    put(svc, 'stress:index', {'success': True, 'score': 0.0, 'data_quality': {'available_sources': 3}})
    _, rows = rows_for(svc)
    assert rows['stress']['status'] == 'measured' and rows['stress']['value'] == 0.0


def test_a_fear_greed_without_a_value_is_not_a_component():
    svc = make_service()
    put(svc, 'economic:market_fear_greed:latest', {'classification': 'Neutral'})
    _, rows = rows_for(svc)
    assert rows['fear_greed']['status'] == 'missing'


def test_a_fear_greed_score_of_zero_is_not_overwritten_by_another_field():
    svc = make_service()
    put(svc, 'economic:market_fear_greed:latest', {'score': 0.0, 'value': 20})       # peur extrême mesurée : risque 100
    _, rows = rows_for(svc)
    assert rows['fear_greed']['status'] == 'measured' and rows['fear_greed']['value'] == 100.0
