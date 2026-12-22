"""
Niveau OMEGA : le sens des mouvements compte partout (audit du 31/10/2026, addendum 57).

La règle O0 (22/10/2026) ne faisait fonder le niveau que sur les mouvements vers le risque, mais deux amplificateurs
l'ignoraient encore : les signaux d'anticipation (corrélations retardées) et le boost de l'Archiviste. Une chute du VIX
pouvait ainsi monter le niveau. La branche « 5 signaux d'anticipation et plus » n'était jamais atteinte, et la lecture
du cache des précédents externes échouait en silence (dépaquetage de triplets en couples).

Les corrélations, le régime et l'Archiviste sont des doublures : elles prouvent la logique, pas les niveaux réels.
Contrôle sur le serveur : `redis-cli GET omega:risk_level:last` et le champ `archiviste` de `omega:latest`.
"""

import pytest

from Flask.lib import omega_engine as O


def _change(key, sev, pct, polarity='risk'):
    return {'key': key, 'label': key, 'severity': sev, 'pct_change': pct, 'abs_change': 0, 'polarity': polarity}


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(O, '_get_market_regime', lambda: {'regime': 'unknown'})


def _correlations(pairs):
    return {(a, b): {'rho': rho, 'lag_days': 2, 'p_value': 0.01} for a, b, rho in pairs}


def test_five_anticipation_signals_reach_the_critical_branch(monkeypatch, quiet):
    followers = ['conflict_events', 'conflict_fatalities', 'thermal_world_24h', 'weak_signals', 'news_count']
    monkeypatch.setattr(O, '_get_correlation_context', lambda: _correlations([('vix', f, 0.8) for f in followers]))
    changes = [_change('vix', 'moderate', 8.0)]
    assert O.compute_risk_level(0, 0, 'STABLE', changes=changes) == 'HIGH'             # avant : ELEVATED


def test_a_falling_risk_metric_announces_no_risk(monkeypatch, quiet):
    followers = ['conflict_events', 'conflict_fatalities', 'thermal_world_24h']
    monkeypatch.setattr(O, '_get_correlation_context', lambda: _correlations([('vix', f, 0.8) for f in followers]))
    assert O.compute_risk_level(0, 0, 'STABLE', changes=[_change('vix', 'critical', -12.0)]) == 'STABLE'  # avant : ELEVATED
    monkeypatch.setattr(O, '_get_correlation_context', lambda: _correlations([('vix', f, -0.8) for f in followers]))
    assert O.compute_risk_level(0, 0, 'STABLE', changes=[_change('vix', 'critical', 12.0)]) == 'STABLE'  # sens opposé
    monkeypatch.setattr(O, '_get_correlation_context', lambda: _correlations([('vix', f, 0.8) for f in followers]))
    assert O.compute_risk_level(0, 0, 'STABLE', changes=[_change('vix', 'critical', 12.0)]) == 'ELEVATED'


def test_only_precedents_of_moves_toward_risk_raise_the_level(monkeypatch):
    class FakeArchive:
        def search_causal_chains(self, **kw):
            return [{'chain_id': 'c1', 'cause': 'vix', 'effect': 'krach', 'confidence': 0.8}]

    import Flask.archiviste_v4.core.database as adb
    monkeypatch.setattr(adb, 'ArchivisteDatabaseV4', lambda *a, **k: FakeArchive())
    monkeypatch.setattr(O, '_search_precedent_documents', lambda db, key: [])
    monkeypatch.setattr(O, '_find_analogue', lambda db, key: None)
    monkeypatch.setattr(O, '_chain_summary', lambda chain: {'chain_id': chain['chain_id']})
    calm = [_change('vix', 'critical', -15.0), _change('conflict_events', 'high', -40.0)]
    res = O.validate_with_archiviste(calm, 'DE-ESCALATING')
    assert res['precedents_found'] == 2 and res['archiviste_boost'] == 0                # avant : 1
    tense = [_change('vix', 'critical', 15.0), _change('conflict_events', 'high', 40.0)]
    assert O.validate_with_archiviste(tense, 'ESCALATING')['archiviste_boost'] == 1


def test_the_external_precedents_cache_is_read(monkeypatch):
    seen = []
    import Flask.utils.redis_cache as rcache
    monkeypatch.setattr(rcache, 'redis_get', lambda key: seen.append(key) or {'total_results': 3, 'sources': ['x']})

    class FakeArchive:
        def search_causal_chains(self, **kw):
            return []

    import Flask.archiviste_v4.core.database as adb
    monkeypatch.setattr(adb, 'ArchivisteDatabaseV4', lambda *a, **k: FakeArchive())
    monkeypatch.setattr(O, '_search_precedent_documents', lambda db, key: [])
    monkeypatch.setattr(O, '_find_analogue', lambda db, key: None)
    res = O.validate_with_archiviste([_change('vix', 'critical', 15.0)], 'ESCALATING')
    assert seen == [O.EXTERNAL_PRECEDENT_KEY_PREFIX + 'vix']                           # avant : jamais lu
    assert res['external_hits'] == 1 and res['details'][0]['external_results'] == 3
