"""
Indice de stress composite : une source absente reste absente, et tous les affichages d'une même source disent la même chose
(REGLES_DU_PROJET.md « Vérité des données » 1 à 4 ; constat de la phase 2 du dashboard, § 11 de PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md).

Avant correction : sans aucune source le score publié valait 0 ; chaque composante absente était publiée à `normalized: 50.0` ;
un Fear & Greed sans valeur devenait 50 et comptait comme source disponible ; `latest_value or value` perdait un spread égal à 0.
Doublures de Redis : la logique est prouvée, pas le contenu du cache du serveur. Contrôle :
    curl -s http://127.0.0.1:5000/flux-strategiques/api/stress-index | python3 -m json.tool | head -40
"""

import json

import pytest

from Flask.fluxStrategiques.indicators.stress_index import StressIndex


class FakeRedis:
    def __init__(self, **kv):
        self.kv = {k.replace('__', ':'): json.dumps(v) for k, v in kv.items()}

    def get(self, key):
        return self.kv.get(key)


def compute(**kv):
    return StressIndex(redis_client=FakeRedis(**kv)).compute()


def test_no_source_means_no_score_and_says_so():
    r = compute()
    assert r['success'] is False
    assert r['score'] is None and r['level'] == 'UNKNOWN'
    assert r['error'] and r['data_quality']['available_sources'] == 0


def test_an_absent_component_publishes_no_normalized_value():
    r = compute(economic__fear_greed__latest={'value': 20})
    absent = [c for c in r['components'].values() if not c['available']]
    assert len(absent) == 3
    assert all(c['normalized'] is None and c['raw'] is None for c in absent)


def test_fear_greed_without_a_value_is_not_a_source():
    r = compute(economic__fear_greed__latest={'value_classification': 'Neutral'})
    assert r['components']['vix']['available'] is False
    assert r['success'] is False


def test_one_source_gives_a_score_renormalised_on_that_source():
    r = compute(economic__fear_greed__latest={'value': 20})
    assert r['success'] is True and r['score'] == 80.0           # 100 - 20, seule source : poids renormalisé
    assert r['data_quality']['available_sources'] == 1 and r['data_quality']['confidence'] == 'low'


def test_a_real_zero_is_a_measure_not_an_absence():
    r = compute(economic__fear_greed__latest={'value': 100})      # cupidité extrême : stress 0, mesuré
    assert r['success'] is True and r['score'] == 0.0 and r['level'] == 'CALM'


def test_a_spread_of_exactly_zero_is_read():
    r = compute(flux__macro__fred__risk={'data': {'T10Y2Y': {'latest_value': 0.0}}})
    comp = r['components']['yield_curve']
    assert comp['available'] is True and comp['raw'] == 0.0
    assert comp['normalized'] == pytest.approx(71.4, abs=0.05)    # (2.5 - 0) / 3.5


def test_the_crypto_fear_greed_is_labelled_as_such():
    r = compute(economic__fear_greed__latest={'value': 20})
    assert r['components']['vix']['source'] == 'fear_greed_crypto'


# ── Composante « ton GDELT » : fichiers ouverts du module Relations (décision de l'auteur, 26/10/2026) ─────────────────────

MACRO = {'avg_tone': -2.0, 'tone_source': 'gdelt_open_files:relation_daily', 'n_events': 4200, 'days_used': 7, 'by_country': {},
         'window': {'from': '2026-10-20', 'to': '2026-10-26'}, 'computed_at': '2026-10-26T08:30:00+00:00'}


def test_the_gdelt_component_reads_the_open_files_tone_with_the_unchanged_normalisation():
    r = compute(flux__macro__gdelt__risk=MACRO)
    c = r['components']['gdelt_tone']
    assert c['available'] is True and c['raw'] == -2.0 and c['normalized'] == 70.0           # (5 − (−2)) / 10 × 100
    assert c['source'] == 'gdelt_open_files' and c['n_events'] == 4200 and c['days_used'] == 7
    assert c['computed_at'] == MACRO['computed_at']
    assert r['score'] == 70.0 and r['data_quality']['available_sources'] == 1


def test_a_zero_open_files_tone_is_a_measure():
    r = compute(flux__macro__gdelt__risk=dict(MACRO, avg_tone=0.0))
    assert r['components']['gdelt_tone']['available'] is True and r['components']['gdelt_tone']['normalized'] == 50.0


def test_the_legacy_zero_tone_of_the_article_bridge_is_not_a_source():
    """Avant le pont corrigé : `avg_tone` 0.0 (ton par défaut des articles), sans `tone_source` : ignoré, pas lu comme un tone neutre."""
    r = compute(flux__macro__gdelt__risk={'avg_tone': 0.0, 'avg_risk_score': None, 'n_materials': 12})
    assert r['components']['gdelt_tone']['available'] is False and r['success'] is False


def test_the_conflict_map_is_no_longer_read_for_the_gdelt_tone():
    r = compute(map__conflicts__geojson={'features': [{'properties': {'tone': -6.0}}]})
    assert r['components']['gdelt_tone']['available'] is False


@pytest.mark.parametrize('bad', [{'tone_source': 'x'}, {'tone_source': 'x', 'avg_tone': None}, {'tone_source': 'x', 'avg_tone': 'n/a'}])
def test_an_unusable_tone_is_absent(bad):
    assert compute(flux__macro__gdelt__risk=bad)['components']['gdelt_tone']['available'] is False
