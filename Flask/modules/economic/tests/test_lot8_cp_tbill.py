"""Lot 8 B de l'audit fonctionnel (20/12/2026) : successeur du TED (DCPF3M − DTB3).

Défaut : TEDRATE est arrêté depuis le 21/01/2022 ; le détecteur de divergence ne le lisait qu'à moins de 30 jours (composante
toujours absente), la théorie des jeux sans contrôle d'âge (0,09, valeur de 2022, lue comme courante).

Doublures : caches FRED et données de calage synthétiques. Elles prouvent la logique (même jour, âge, protocole de calage,
pas de score sans seuils), pas les valeurs réelles : celles-ci viennent de la commande T8 (§ 2 et 3, fichier
/tmp/T8_ted_calage.csv) et, après déploiement, de `redis-cli GET economic:bonds:signals` (champ `cp_tbill_spread`).
"""

from datetime import date, timedelta


from Flask.modules.economic import credit_spread as cs

TODAY = date(2026, 12, 20)


def _series(pairs):
    return {'observations': [{'date': d, 'value': v} for d, v in pairs]}


def test_the_spread_uses_two_observations_of_the_same_day():
    risk = {'success': True, 'data': {
        'DCPF3M': _series([('2026-12-18', 4.10), ('2026-12-17', 4.12)]),
        'DTB3': _series([('2026-12-17', 3.90), ('2026-12-16', 3.91)]),     # pas encore publié le 18
    }}
    p = cs.cp_tbill_point(risk, TODAY)
    assert p == {'value': 0.22, 'date': '2026-12-17', 'age_days': 3, 'source': 'FRED (DCPF3M − DTB3)',
                 'components': {'DCPF3M': 4.12, 'DTB3': 3.90}}


def test_a_stale_or_missing_spread_is_absent():
    old = {'data': {'DCPF3M': _series([('2026-12-10', 4.1)]), 'DTB3': _series([('2026-12-10', 3.9)])}}
    assert cs.cp_tbill_point(old, TODAY) is None                     # 10 jours
    assert cs.cp_tbill_point({'data': {'DCPF3M': _series([('2026-12-18', 4.1)])}}, TODAY) is None
    assert cs.cp_tbill_point(None, TODAY) is None


def test_without_calibrated_thresholds_the_spread_scores_nothing():
    assert cs.CP_TBILL_THRESHOLDS is None or isinstance(cs.CP_TBILL_THRESHOLDS, dict)
    assert cs.stress_points(0.9, thresholds={}) is None
    assert cs.stress_points(None, thresholds={0.5: 0.3, 1.0: 0.6, 2.0: 1.2}) is None
    assert [cs.stress_points(v, thresholds={0.5: 0.3, 1.0: 0.6, 2.0: 1.2}) for v in (0.2, 0.4, 0.7, 1.5)] == [0, 1, 3, 6]


def test_the_calibration_matches_exceedance_frequencies_over_2008_2021():
    # 1 000 jours ouvrés synthétiques : TED = i/1000*3 ; écart CP − T-bill = moitié du TED (relation exacte)
    start = date(2010, 1, 4)
    rows = []
    for i in range(1000):
        d = (start + timedelta(days=i)).isoformat()
        ted = i / 1000 * 3
        rows.append((d, ted, 1.0 + ted / 2, 1.0))
    rows.append(('2023-01-03', 9.0, 9.0, 0.0))                       # hors période : ignoré
    out = cs.calibrate(rows)
    assert out['success'] and out['days'] == 1000 and out['correlation'] == 1.0
    assert out['thresholds'] == {0.5: 0.25, 1.0: 0.5, 2.0: 1.0}
    assert out['agreement'] == {0.5: 1.0, 1.0: 1.0, 2.0: 1.0}


def test_too_few_common_days_refuses_to_calibrate():
    out = cs.calibrate([('2010-01-04', 0.3, 1.2, 1.0)])
    assert out['success'] is False


def test_the_divergence_detector_counts_the_spread_only_once_calibrated(monkeypatch):
    from Flask.modules.economic.bond_equity_divergence import BondEquityDivergenceInterpreter
    cp = {'value': 1.5, 'date': '2026-12-17', 'source': cs.SOURCE}
    data = {'bonds': {}, 'equities': {}, 'cp_tbill_spread': cp}
    monkeypatch.setattr(cs, 'CP_TBILL_THRESHOLDS', None)
    out = BondEquityDivergenceInterpreter().detect(data)
    assert out['components']['sovereign']['score'] is None            # rien de mesuré qui compte
    monkeypatch.setattr(cs, 'CP_TBILL_THRESHOLDS', {0.5: 0.3, 1.0: 0.6, 2.0: 1.2})
    out = BondEquityDivergenceInterpreter().detect(data)
    assert out['components']['sovereign']['score'] == 6
    assert any('seuil calé sur TED > 2.0' in s.get('detail', '') for s in out['signals'])


def test_game_theory_no_longer_reads_the_2022_ted_value(monkeypatch):
    from Flask.modules.game_theory.economic_coupling import EconomicCouplingEngine
    caches = {'comtrade:bilateral:US:CN': {'level': 0.5},
              'flux:macro:fred:risk': {'data': {'TEDRATE': {'latest_value': 0.09, 'latest_date': '2022-01-21'}}}}
    an = EconomicCouplingEngine()
    an._redis_get = lambda k: caches.get(k)
    data = an._fetch_trade_data('US', 'CN')
    # Avant : data['tedrate'] = 0.09, lu comme la valeur courante
    assert 'tedrate' not in data and 'cp_tbill_spread' not in data and 'credit_stress' not in data


def test_the_calibrated_thresholds_read_observed_spreads():
    # Écarts DCPF3M − DTB3 relevés par T8 (20/12/2026) : 17/12/2026, pic de mars 2023 (SVB), pics d'octobre 2008 et de mars 2020
    assert cs.CP_TBILL_THRESHOLDS == {0.5: 0.35, 1.0: 0.86, 2.0: 1.90}
    assert [cs.stress_points(v) for v in (0.03, 0.41, 2.57, 3.73)] == [0, 1, 6, 6]
