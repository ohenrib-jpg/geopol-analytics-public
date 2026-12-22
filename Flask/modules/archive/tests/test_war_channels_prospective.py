"""
Test prospectif des grandes guerres (`war_channels_prospective.py`, protocole fixé le 15/11/2026) sur des lignes de
registre et des séries SYNTHÉTIQUES : les doublures prouvent les critères, le découpage en épisodes, la datation des
entrées en guerre mesurées et le refus de lire avant 10 chocs écoulés, jamais un résultat. L'état réel se lit sur le
serveur : `python -m Flask.modules.archive.war_channels_prospective`. Module nouveau : aucun ancien comportement à faire
échouer.
"""

import os
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.archive import conflict_channels_study as cc
from Flask.modules.archive import war_channels_prospective as w


def _row(population='ouverture', instant='2027-03-02 10:00', attacker='RU', target='UA', criterion='frappes',
         strait='', tz=''):
    return dict(zip(w.REGISTER_FIELDS, (population, instant, tz, attacker, target, criterion, strait, '',
                                        'Reuters, 02/03/2027', '2027-03-03')))


@pytest.mark.parametrize('row, reason', [
    (_row(population='guerre'), 'population inconnue'),
    (_row(criterion='energie'), 'critère inconnu'),
    (_row(attacker=''), 'attaquant non établi'),
    (_row(instant='2026-11-10 08:00'), 'antérieur au protocole'),
    (_row(attacker='TR', target='SY'), 'ni État doté'),
    (_row(population='approvisionnement', attacker='SD', target='SS', criterion='energie'), 'hors des grands'),
    (_row(population='approvisionnement', attacker='YE', target='', criterion='flux'), 'sans détroit'),
    (_row(population='approvisionnement', attacker='YE', target='', criterion='flux', strait='Gibraltar'), 'hors des'),
])
def test_a_row_outside_the_criteria_is_set_aside_with_its_reason_never_counted(row, reason):
    shock, why = w.check_row(row)
    assert shock is None and reason in why


def test_an_attack_on_supply_counts_by_its_target_not_by_its_dead():
    """Remarque de l'auteur du 15/11/2026 : l'infrastructure compte, pas les morts. Une frappe sans mort sur un
    terminal gazier du Qatar, ou une saisie de navire à Ormuz, est un choc ; parties : l'attaquant et la cible."""
    gas, why = w.check_row(_row(population='approvisionnement', attacker='IR', target='QA', criterion='energie'))
    ship, _ = w.check_row(_row(population='approvisionnement', attacker='IR', target='', criterion='flux',
                               strait='Hormuz'))
    assert why is None and gas.parties == ('IR', 'QA') and ship.group == 'approvisionnement'


def test_an_unknown_hour_takes_midnight_of_the_local_day():
    shock, _ = w.check_row(_row(instant='2027-03-02', tz='Asia/Tehran'))
    assert shock.instant == datetime(2027, 3, 1, 20, 30, tzinfo=timezone.utc)


def test_one_shock_per_attack_and_per_episode_each_direction_apart():
    rows = [_row(instant='2027-03-02 10:00'), _row(instant='2027-03-02 22:00'),      # même attaque
            _row(instant='2027-04-20 10:00'),                                         # même épisode (49 jours)
            _row(instant='2027-03-05 10:00', attacker='UA', target='RU'),             # l'autre sens
            _row(instant='2027-09-01 10:00')]                                         # 134 jours après le dernier acte
    kept, rejected = w.register_shocks(rows)
    assert [(s.parties, s.day) for s in kept] == [(('RU', 'UA'), '2027-03-02'), (('UA', 'RU'), '2027-03-05'),
                                                   (('RU', 'UA'), '2027-09-01')]
    assert sorted(r['raison'][:9] for r in rejected) == ['même atta', 'même épis']


def test_the_criteria_would_have_kept_the_fifteen_wars_of_c2b(monkeypatch):
    """Contrôle rétrospectif des critères, hors protocole (avant le début du test) : les 15 guerres de C2b les
    remplissent, Abqaiq et la mer Rouge comme attaques sur l'approvisionnement, le 28/02/2026 comme un seul choc."""
    monkeypatch.setattr(w, 'START', datetime(2000, 1, 1, tzinfo=timezone.utc))
    rows = [_row('ouverture', '2003-03-20 03:16', 'US GB', 'IQ', 'invasion'),
            _row('ouverture', '2008-08-08', 'RU', 'GE', 'invasion', tz='Asia/Tbilisi'),
            _row('ouverture', '2014-02-27', 'RU', 'UA', 'invasion', tz='Europe/Simferopol'),
            _row('approvisionnement', '2019-09-14 01:00', 'YE', 'SA', 'energie'),
            _row('ouverture', '2020-01-03', 'US', 'IR', 'dirigeant', tz='Asia/Baghdad'),
            _row('ouverture', '2022-02-24 02:55', 'RU', 'UA', 'invasion'),
            _row('ouverture', '2023-10-07 03:30', 'PS', 'IL', 'attaque_territoriale'),
            _row('approvisionnement', '2023-11-19', 'YE', '', 'flux', 'Suez', 'Asia/Aden'),
            _row('ouverture', '2024-01-11 23:30', 'US GB', 'YE', 'frappes'),
            _row('ouverture', '2024-04-13 19:30', 'IR', 'IL', 'frappes'),
            _row('ouverture', '2024-10-01 16:30', 'IR', 'IL', 'frappes'),
            _row('ouverture', '2024-10-26', 'IL', 'IR', 'frappes', tz='Asia/Tehran'),
            _row('ouverture', '2025-06-13', 'IL', 'IR', 'frappes', tz='Asia/Tehran'),
            _row('ouverture', '2025-06-22', 'US', 'IR', 'frappes', tz='Asia/Tehran'),
            _row('ouverture', '2026-02-28 06:10', 'US IL', 'IR', 'frappes')]
    kept, rejected = w.register_shocks(rows)
    assert len(kept) == 15 and not rejected


def test_the_register_exists_with_its_columns_and_a_missing_register_is_an_error(tmp_path):
    assert w.read_register() == []                           # vide le 15/11/2026 : aucun choc depuis le début
    with open(w.REGISTER_PATH, encoding='utf-8') as fh:
        assert fh.readline().strip().split(';') == list(w.REGISTER_FIELDS)
    with pytest.raises(FileNotFoundError):
        w.read_register(os.path.join(str(tmp_path), 'absent.csv'))


# ── W2c ───────────────────────────────────────────────────────────────────

def _monthly(deaths_by_month):
    return {k: {'events': 1, 'fatalities': v} for k, v in deaths_by_month.items()}


def _quiet_year(until=(2026, 11)):
    out, (y, m) = {}, (2025, 10)
    while (y, m) <= until:
        out[(y, m)] = 10
        y, m = (y + (m == 12), m % 12 + 1)
    return out


def test_a_measured_entry_into_war_is_dated_by_the_first_conflict_story_not_by_the_measure():
    deaths = _quiet_year((2026, 12))
    deaths[(2027, 1)] = 1200                                   # le seuil franchi en janvier
    t0 = datetime(2027, 1, 9, 6, 0, tzinfo=timezone.utc)
    stories = [('XX', datetime(2026, 11, 20, tzinfo=timezone.utc)),         # histoire ancienne, puis 28 jours de silence
               ('XX', t0), ('XX', t0 + timedelta(days=1))]
    out = w.measured_war_entries({'XX': _monthly(deaths)}, {'XX': (2027, 1)}, stories)
    assert [(e['month'], e['instant'], e['status']) for e in out] == [('2027-01', t0, 'datée')]
    assert w.entry_shocks(out)[0].parties == ('XX',)


def test_an_entry_without_a_story_after_silence_is_published_undatable_and_kept_out():
    deaths = _quiet_year((2026, 12))
    deaths[(2027, 1)] = 1200
    # la presse couvre le pays sans interruption depuis octobre : aucun choc ne se détache en décembre ni en janvier
    stories = [('XX', datetime(2026, 10, 1, tzinfo=timezone.utc) + timedelta(days=5 * i)) for i in range(25)]
    out = w.measured_war_entries({'XX': _monthly(deaths)}, {'XX': (2027, 1)}, stories)
    assert out[0]['instant'] is None and out[0]['status'].startswith('non datable')
    assert w.entry_shocks(out) == []


def test_no_entry_is_read_without_complete_months_or_a_series_covering_thirteen_months():
    deaths = _quiet_year((2026, 12))
    deaths[(2027, 1)] = 1200
    short = {k: v for k, v in deaths.items() if k >= (2026, 6)}
    stories = [('XX', datetime(2027, 1, 9, tzinfo=timezone.utc))]
    assert w.measured_war_entries({'XX': _monthly(deaths)}, {'XX': None}, stories) == []          # complétude inconnue
    assert w.measured_war_entries({'XX': _monthly(deaths)}, {'XX': (2026, 12)}, stories) == []    # janvier incomplet
    assert w.measured_war_entries({'XX': _monthly(short)}, {'XX': (2027, 1)}, stories) == []      # série trop courte


def test_a_country_already_at_war_does_not_enter_again():
    deaths = {k: 200 for k in _quiet_year((2027, 1))}           # 2 400 morts par an depuis le début
    out = w.measured_war_entries({'XX': _monthly(deaths)}, {'XX': (2027, 1)},
                                 [('XX', datetime(2027, 1, 9, tzinfo=timezone.utc))])
    assert out == []


# ── Lecture ───────────────────────────────────────────────────────────────

def _days(start, end):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def _series(days, jumps=(), size=0.04):
    out, level = [], 100.0
    for d in days:
        if d in jumps:
            level *= 1 + size
        out.append((d, level))
    return out


def _shocks(n, start=date(2027, 3, 2), step=40):
    return [cc.Shock('ouverture', f'choc {i}', (start + timedelta(days=step * i)).isoformat(),
                     datetime.combine(start + timedelta(days=step * i), datetime.min.time(), timezone.utc)
                     + timedelta(hours=12), ('RU', 'UA'), False, False) for i in range(n)]


def test_no_reading_before_ten_elapsed_shocks_even_with_a_strong_effect():
    days = _days(date(2026, 1, 1), date(2028, 12, 29))
    shocks = _shocks(9)
    jumps = {s.instant.date() + timedelta(days=1) for s in shocks}
    prices = w.ProspectivePrices({'^VIX': _series(days, jumps), 'ITA': _series(days, jumps)})
    out = w.read(prices, shocks, historical=())
    assert {k: out['ouverture'][k] for k in ('shocks', 'elapsed', 'hypothesis', 'status')} == {
        'shocks': 9, 'elapsed': 9, 'hypothesis': ['defense', 'refuge_franc', 'volatilite'], 'status': 'en attente'}
    assert 'cells' not in out['ouverture']                                   # rien n'est calculé avant 10
    assert out['approvisionnement']['status'] == 'en attente' and out['approvisionnement']['shocks'] == 0


def test_late_inscriptions_are_counted_after_the_fifth_session():
    days = _days(date(2026, 1, 1), date(2027, 12, 31))
    prices = w.ProspectivePrices({'^VIX': _series(days)})
    rows = [_row(instant='2027-03-02 10:00'), _row(instant='2027-09-01 10:00')]
    rows[0]['inscrit_le'], rows[1]['inscrit_le'] = '2027-03-03', '2027-11-30'       # le second, en rattrapage
    shocks, _ = w.register_shocks(rows)
    out = w.read(prices, shocks, historical=(), inscribed=w.inscription_dates(rows))['ouverture']
    assert out['inscribed_after_session_5'] == 1 and out['inscription_unknown'] == 0


def test_a_shock_whose_twenty_sessions_have_not_passed_is_not_counted_as_elapsed():
    days = _days(date(2026, 1, 1), date(2027, 3, 20))
    prices = w.ProspectivePrices({'^VIX': _series(days)})
    out = w.read(prices, _shocks(1), historical=())
    assert out['ouverture']['shocks'] == 1 and out['ouverture']['elapsed'] == 0


def test_the_decisive_reading_takes_the_first_ten_and_only_the_hypothesis_channels_are_under_the_rule():
    days = _days(date(2026, 1, 1), date(2029, 6, 29))
    shocks = _shocks(12)
    jumps = {d for s in shocks for d in [s.instant.date() + timedelta(days=1)]}
    prices = w.ProspectivePrices({'^VIX': _series(days, jumps), 'GC=F': _series(days, jumps),
                               'EURCHF=X': _series(days)})
    out = w.read(prices, shocks, historical=())['ouverture']
    assert out['status'] == 'lue' and out['decisive'] == [f'choc {i}' for i in range(10)]
    assert out['later_out_of_rule'] == ['choc 10', 'choc 11']
    by = {c['channel']: c for c in out['cells']}
    assert by['volatilite']['status'] == 'soutenue' and by['volatilite']['n'] == 10
    assert by['refuge_franc']['status'] == 'non soutenue'                     # plat
    assert by['or']['status'] == 'publié, hors règle' and by['or']['null_support'] is None   # hors hypothèse
    assert out['supported'] == 1


def test_european_gas_is_a_hypothesis_channel_of_supply_attacks_only_and_is_archived():
    """Décision de l'auteur du 15/11/2026, avant toute inscription : le gaz (engrais azotés). Le TTF est sous la règle
    pour les attaques sur l'approvisionnement ; le Henry Hub est publié hors règle ; le TTF entre dans l'archive des
    prix (rattrapé en entier à son premier passage)."""
    from Flask.modules.archive import prices as archive_prices
    assert 'gaz_europe' in w.HYPOTHESIS['approvisionnement'] and 'gaz_us' not in w.HYPOTHESIS['approvisionnement']
    assert 'gaz_europe' not in w.HYPOTHESIS['ouverture']
    assert {'TTF=F', 'NG=F'} <= {a.symbol for a in archive_prices.UNIVERSE}
    shock, _ = w.check_row(_row(population='approvisionnement', attacker='IR', target='QA', criterion='energie'))
    assert {('gaz_europe', 'TTF=F', 1), ('gaz_us', 'NG=F', 1)} <= set(w.channels_of(shock))


def test_a_gas_shock_is_measured_from_the_close_of_the_new_york_day():
    days = [date(2027, 3, 1), date(2027, 3, 2), date(2027, 3, 3)]
    prices = w.ProspectivePrices({'TTF=F': _series(days)})
    late = datetime(2027, 3, 2, 22, 0, tzinfo=timezone.utc)                  # 17 h à New York : journée en cours
    assert prices.days['TTF=F'][prices.base('TTF=F', late)] == date(2027, 3, 1)
