"""
Ton d'un matériau = ton des pays producteurs pondéré par leur part de production (définition de l'auteur, 26/10/2026 : « un pays en
guerre diminue ses exportations, ou modifie ses flux d'exportations »).

Les parts sont celles de `dependency_chains` (en pourcentage, producteurs principaux seulement) ; le ton par pays est la sortie de
`relations.tone.open_files_tone`. Doublures : elles prouvent la logique, pas les agrégats de la base du serveur.
"""
import pytest

from Flask.fluxStrategiques import producer_tone as pt
from Flask.fluxStrategiques.producer_tone import MIN_COVERAGE, producer_tone


def tones(**by_country):
    return {'success': True, 'avg_tone': -2.0, 'source': 'gdelt_open_files:relation_daily',
            'by_country': {c: {'avg_tone': t, 'n_events': 100} for c, t in by_country.items()}}


def test_the_tone_is_the_share_weighted_mean_of_the_producers():
    out = producer_tone('LITHIUM', tones(AU=-1.0, CL=-3.0, CN=-5.0, AR=-2.0), shares={'AU': 47, 'CL': 25, 'CN': 15, 'AR': 10})
    expected = (47 * -1.0 + 25 * -3.0 + 15 * -5.0 + 10 * -2.0) / 97
    assert out['avg_tone'] == pytest.approx(expected, abs=1e-4)
    assert out['coverage'] == 1.0 and out['missing'] == []
    assert out['producers']['AU'] == {'share': 47, 'avg_tone': -1.0, 'n_events': 100}


def test_a_producer_without_a_measured_tone_does_not_weigh_and_is_named():
    out = producer_tone('COBALT', tones(CD=-4.0, AU=-1.0), shares={'CD': 70, 'AU': 4, 'PH': 4, 'RU': 4})     # PH, RU hors du périmètre
    assert out['avg_tone'] == pytest.approx((70 * -4.0 + 4 * -1.0) / 74, abs=1e-4)                       # renormalisé sur les producteurs mesurés
    assert out['missing'] == ['PH', 'RU'] and out['coverage'] == pytest.approx(74 / 82, abs=1e-3)


def test_below_the_minimum_coverage_the_tone_is_absent_with_its_reason():
    out = producer_tone('NEODYMIUM', tones(MM=-3.0), shares={'CN': 68, 'US': 12, 'AU': 6, 'MM': 5})          # 5 / 91 de la production
    assert out['avg_tone'] is None and out['coverage'] < MIN_COVERAGE and 'minimum' in out['reason']


def test_a_zero_tone_is_a_measure():
    out = producer_tone('GALLIUM', tones(CN=0.0), shares={'CN': 94, 'JP': 3, 'KR': 2})
    assert out['avg_tone'] == 0.0


def test_a_material_without_sourced_shares_has_no_tone():
    out = producer_tone('XYZ', tones(CN=-1.0), shares={})
    assert out['avg_tone'] is None and 'part de production' in out['reason']


@pytest.mark.parametrize('bad', [None, {}, {'success': False, 'error': 'base inaccessible'},
                                 {'success': True, 'avg_tone': None, 'reason': 'aucun jour valide dans la fenêtre'}])
def test_an_absent_or_failed_country_tone_gives_no_material_tone(bad):
    out = producer_tone('LITHIUM', bad, shares={'AU': 47})
    assert out['avg_tone'] is None and out['reason']


def test_the_real_shares_of_the_catalogue_are_used_by_default():
    out = producer_tone('GALLIUM', tones(CN=-2.0, JP=-1.0, KR=-1.0))
    assert out['producers'].keys() == {'CN', 'JP', 'KR'}


def test_the_country_tone_is_read_once_per_ten_minutes(monkeypatch):
    calls = []
    import Flask.modules.relations.tone as tone_module
    monkeypatch.setattr(tone_module, 'open_files_tone', lambda store: calls.append(1) or tones(CN=-2.0, JP=-1.0, KR=-1.0))
    import Flask.modules.relations.daily_store as ds
    monkeypatch.setattr(ds, 'PgDailyStore', lambda: object())
    monkeypatch.setitem(pt._cache, 'data', None)
    pt.material_producer_tone('GALLIUM', now=1000.0)
    pt.material_producer_tone('GALLIUM', now=1100.0)
    pt.material_producer_tone('GALLIUM', now=1000.0 + pt.CACHE_SECONDS + 1)
    assert len(calls) == 2


def test_a_failed_read_is_cached_briefly_and_reported(monkeypatch):
    import Flask.modules.relations.daily_store as ds

    def boom():
        raise RuntimeError('base inaccessible')
    monkeypatch.setattr(ds, 'PgDailyStore', boom)
    monkeypatch.setitem(pt._cache, 'data', None)
    out = pt.material_producer_tone('GALLIUM', now=5000.0)
    assert out['avg_tone'] is None and 'base inaccessible' in out['reason']
    assert pt._cache['ttl'] == pt.FAILURE_CACHE_SECONDS
