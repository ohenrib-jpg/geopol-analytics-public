"""
Étude du classement relatif d'OMEGA (protocole `protocols/relative_ranking_omega.md`, fixé le 01/12/2026).

Module nouveau : ces tests prouvent la logique de l'étude sur des doublures dont le résultat se calcule à la main
(notes, horizons, fenêtres, rangs, écart net des coûts, permutation des étiquettes sur toute la période). Seul le
dernier corrige un défaut (l'affichage d'une strate sans écart) et échoue sur le code d'avant sa correction. Ils ne
disent rien des données : l'étude se lance sur l'export du serveur du 01/12/2026,
`python -m Flask.modules.tradebot.relative_ranking_study <dossier>`.
"""

import math
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import relative_ranking_study as S

COSTS = {'fees_bps': 5.0, 'slippage_bps': 10.0, 'borrow_bps_day': 2.0}
EQ = {'class': 'stock', 'layer': 'medium'}


# ── Notes, horizons, rangs ────────────────────────────────────────────────────────────────────────────────────────────

def test_the_note_is_signed_capped_and_zero_without_a_net_sense():
    assert S.note(['up', 0.4, 0.9, 'fast', 'pays']) == pytest.approx(0.4)
    assert S.note(['down', 1.7, 0.8, 'slow', 'secteur']) == -1.0          # plafonnée à 1
    assert S.note([None, 0.0, None, None, None]) == 0.0                     # regardé, sans sens net
    assert S.note([None, 0.0, None, None, None], neutral_zero=False) is None
    assert S.note(['up']) is None and S.note(None) is None                  # hors du graphe


def test_the_horizon_follows_the_distance_of_the_shock_then_the_asset_layer():
    assert S.horizon(['up', 0.5, 0.9, 'fast'], 'slow') == 3
    assert S.horizon(['down', 0.5, 0.9, 'medium'], 'fast') == 5
    assert S.horizon(['down', 0.5, 0.9, 'slow'], 'fast') == 10
    assert S.horizon([None, 0.0, None, None], 'slow') == 10                 # sans sens : couche de l'actif
    assert S.horizon([None, 0.0, None, None], None) == 5                    # à défaut : moyenne
    assert S.horizon(['up', 0.5, 0.9, 'fast'], 'slow', uniform=7) == 7


def test_spearman_uses_average_ranks_for_ties():
    # rangs x [1, 2,5, 2,5, 4], y [1, 3, 2, 4] : covariance 4,5 ; variances 4,5 et 5
    assert S.spearman([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(4.5 / math.sqrt(4.5 * 5))
    assert S.spearman([1, 1, 1], [1, 2, 3]) is None                         # une série constante


# ── Fenêtres ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _oscillating(n_past=61, after=(0.0, 0.01, 0.02, 0.03), start=date(2026, 8, 3)):
    """61 clôtures dont les rendements logarithmiques alternent +0,01 / −0,01 (σ robuste = 1,4826 × 0,01), puis un
    chemin choisi après l'entrée (log-rendements cumulés depuis l'entrée)."""
    prices, p = [], 100.0
    for i in range(n_past):
        prices.append(p)
        p = p * math.exp(0.01 if i % 2 == 0 else -0.01)
    entry_price = prices[-1]
    prices += [entry_price * math.exp(x) for x in after[1:]]
    return [(start + timedelta(days=i), v) for i, v in enumerate(prices)]


def test_the_window_enters_after_the_day_and_scales_by_its_own_volatility():
    closes = _oscillating()
    day = closes[59][0]                                                     # entrée : la clôture suivante (indice 60)
    w = S.window(closes, day, 3)
    assert w['entry'] == closes[60][0] and w['exit'] == closes[63][0]
    assert w['simple'] == pytest.approx(math.exp(0.03) - 1)
    assert w['std'] == pytest.approx(0.03 / (1.4826 * 0.01 * math.sqrt(3)))
    assert S.window(closes, day, 4) is None                                 # sortie au-delà de l'archive
    assert S.window(closes, closes[30][0], 3) is None                       # moins de 40 rendements avant l'entrée


# ── Coupes ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_one_reading_per_day_the_first_fresh_scan_carrying_the_intelligence_direction():
    def row(h, d=2, full=True, status=None):
        directions = {'assets': {'A': ['up', 0.5, 1, 'fast']}}
        if full:
            directions['assets_full'] = {'A': ['down', 0.5, 1, 'fast']}
        readings = {'omega_directions': directions}
        if status:
            readings['omega_status'] = status
        return {'observed_at': datetime(2026, 11, d, h, tzinfo=timezone.utc).isoformat(), 'readings': readings}
    rows = [row(0, full=False),                 # avant la v2.3 : « assets » est la direction complète
            row(1, status='stale'),             # publication périmée
            row(2), row(9),                     # premier scan retenu : 02:00
            row(23, d=1)]                       # autre jour (UTC)
    daily = S.daily_readings(rows, lambda directions, at: 'ok')
    assert sorted(daily) == [date(2026, 11, 1), date(2026, 11, 2)]
    assert daily[date(2026, 11, 2)]['assets']['A'][0] == 'up'


def test_a_section_keeps_registered_stocks_and_drops_volatility_and_other_domains():
    closes = _oscillating(after=(0.0, 0.01, 0.02, 0.03, 0.04, 0.05))
    day = closes[59][0]
    tracked = {'A': EQ, 'B': EQ, '^VIX': {'class': 'equity_index'}, 'GOLD': {'class': 'commodity_future'}}
    entries = {'A': ['up', 0.5, 1, 'medium'], 'B': ['down', 0.3, 1, 'medium'], 'C': ['up', 0.9, 1, 'fast'],
               '^VIX': ['up', 0.9, 1, 'fast'], 'GOLD': ['up', 0.9, 1, 'fast']}
    s = S.section(day, entries, tracked, {'A': closes, '^VIX': closes}, 'actions')
    assert s['notes'] == {'A': 0.5, 'B': -0.3}         # C hors du registre (règle 8), VIX et l'or écartés
    assert [a for a, _, _ in s['pairs']] == ['A']       # B noté sans clôtures : dans les notes, pas dans les paires
    assert s['pairs'][0][2]['h'] == 5


# ── IC, écart net, critère ────────────────────────────────────────────────────────────────────────────────────────────

def _pairs(notes, simples, h=5):
    return [(f'A{i:02d}', n, {'simple': r, 'std': r, 'h': h}) for i, (n, r) in enumerate(zip(notes, simples))]


def test_a_perfect_ranking_gives_an_ic_of_one_and_the_spread_net_of_costs():
    notes = [i / 10 for i in range(12)]
    simples = [-0.06 + 0.01 * i for i in range(12)]          # même ordre que les notes
    pairs = _pairs(notes, simples)
    assert S.ic(pairs) == pytest.approx(1.0)
    sp = S.spread(pairs, COSTS)
    # tiers haut : rangs 9 à 12 (rendements 0,03 à 0,05) ; tiers bas : rangs 1 à 4 (−0,06 à −0,03)
    gross = (0.02 + 0.03 + 0.04 + 0.05) / 4 - (-0.06 - 0.05 - 0.04 - 0.03) / 4
    net = gross - 2 * 2 * (5 + 10) / 1e4 - 2 / 1e4 * 5 * 7 / 5
    assert (sp['top'], sp['bottom']) == (4, 4)
    assert sp['gross'] == pytest.approx(gross) and sp['net'] == pytest.approx(net)


def test_a_section_too_small_or_without_distinct_notes_does_not_count():
    assert S.ic(_pairs([0.1 * i for i in range(9)], [0.01 * i for i in range(9)])) is None      # 9 actifs
    assert S.ic(_pairs([0.0] * 12, [0.01 * i for i in range(12)])) is None                     # une seule note
    assert S.spread(_pairs([0.0] * 12, [0.01 * i for i in range(12)]), COSTS) is None


def _sections(notes_by_asset, std_by_asset, days=30):
    out = []
    for d in range(days):
        day = date(2026, 10, 22) + timedelta(days=d)
        pairs = [(a, notes_by_asset[a], {'simple': std_by_asset[a] / 100, 'std': std_by_asset[a], 'h': 5})
                 for a in notes_by_asset]
        out.append({'day': day, 'notes': dict(notes_by_asset), 'pairs': pairs})
    return out


def test_a_persistent_ranking_counts_as_twelve_assets_not_as_thirty_days_of_evidence():
    # Notes et rendements propres à chaque actif, les mêmes 30 jours de suite, modérément liés (IC 0,3 chaque jour).
    # Trente jours d'une même note ne sont pas trente preuves : la permutation des étiquettes, la même sur toute la
    # période, juge douze actifs. Un tirage indépendant par jour donnerait un p minuscule.
    assets = [f'A{i:02d}' for i in range(12)]
    notes = {a: i / 10 for i, a in enumerate(assets)}
    order = [6, 0, 9, 2, 1, 11, 4, 3, 10, 5, 8, 7]                        # rangs des rendements : IC 0,329
    std = {a: float(order[i]) for i, a in enumerate(assets)}
    sections = _sections(notes, std)
    observed, n = S.mean_ic(sections)
    assert n == 30 and observed == pytest.approx(0.3287, abs=1e-4)
    assert S.permutation_p(sections, observed, draws=2000) > 0.05


def test_a_perfect_persistent_ranking_is_rarely_reached_by_relabeling():
    assets = [f'A{i:02d}' for i in range(12)]
    notes = {a: i / 10 for i, a in enumerate(assets)}
    std = {a: float(i) for i, a in enumerate(assets)}
    sections = _sections(notes, std)
    observed, _ = S.mean_ic(sections)
    assert observed == pytest.approx(1.0)
    assert S.permutation_p(sections, observed, draws=2000) < 0.01        # une permutation sur 12! atteint 1


def test_the_criterion_needs_both_the_test_and_a_positive_net_spread():
    assert S.verdict({'p_value': 0.01, 'net': 0.002}) == 'critère atteint'
    assert S.verdict({'p_value': 0.01, 'net': -0.001}) == 'critère non atteint'
    assert S.verdict({'p_value': 0.2, 'net': 0.01}) == 'critère non atteint'
    assert S.verdict({'p_value': None, 'net': None}) == 'aucune coupe utilisable'


def test_the_study_runs_end_to_end_on_doubles():
    rng_after = {}
    tracked, closes, entries = {}, {}, {}
    for i in range(12):
        a = f'S{i:02d}'
        tracked[a] = EQ
        drift = 0.002 * (i - 6)                                            # les mieux notés montent
        rng_after[a] = tuple(drift * k for k in range(12))
        closes[a] = _oscillating(after=rng_after[a])
        entries[a] = ['up' if i >= 6 else 'down', abs(i - 6) / 6 + 0.05, 1, 'medium', 'pays']
    day = closes['S00'][59][0]
    daily = {day: {'assets': entries, 'assets_full': entries}}
    result = S.study(daily, tracked, closes, COSTS, draws=200)
    p = result['principal']
    assert p['sections'] == 1 and p['mean_ic'] == pytest.approx(1.0)
    assert p['verdict'] in ('critère atteint', 'critère non atteint')
    assert result['strata']['pays']['sections'] == 1
    assert 'Verdict' in S.report(result)


def test_a_ranking_with_an_empty_third_has_an_ic_but_no_spread_and_is_still_reported():
    # Premier lancement sur l'export (01/12/2026) : une strate avait un IC sans écart et l'affichage plantait avant de
    # rien imprimer. Onze notes 0 et une note 1 : rangs moyens 6 et 12, aucun actif dans le tiers bas (rang <= 4)
    pairs = _pairs([0.0] * 11 + [1.0], [0.01 * i for i in range(12)])
    assert S.ic(pairs) is not None and S.spread(pairs, COSTS) is None
    sections = [{'day': date(2026, 11, 2), 'notes': {a: n for a, n, _ in pairs}, 'pairs': pairs}]
    r = S.evaluate(sections, COSTS, draws=0)
    assert r['gross'] is None and r['mean_ic'] is not None
    text = S.report({'protocol': 'p', 'days_read': 1, 'principal': dict(r, verdict=S.verdict(r)), 'variants': {},
                     'strata': {'pays': r}})
    assert 'aucun tiers complet' in text


def test_the_sector_split_separates_ranking_between_and_within_sectors():
    # Contrôle de l'addendum 135. Cinq secteurs de quatre actifs : la note est la même dans un secteur et classe les
    # secteurs comme leurs rendements moyens (IC entre secteurs 1) ; à l'intérieur, une seule note par secteur : pas
    # d'IC
    pairs, sector = [], {}
    for k in range(5):
        for j in range(4):
            a = f'S{k}{j}'
            sector[a] = f'secteur{k}'
            pairs.append((a, float(k), {'simple': 0.0, 'std': float(k) + 0.1 * j, 'h': 5}))
    split = S.sector_split([{'day': date(2026, 11, 2), 'notes': {}, 'pairs': pairs}], sector.get)
    assert split['between'] == pytest.approx(1.0) and split['within'] is None
    # Notes qui départagent à l'intérieur des secteurs dans le sens des rendements, et rien entre secteurs
    pairs = [(a, float(j), dict(w, std=float(j) - float(k))) for (a, _, w), (k, j) in
             zip(pairs, [(k, j) for k in range(5) for j in range(4)])]
    split = S.sector_split([{'day': date(2026, 11, 2), 'notes': {}, 'pairs': pairs}], sector.get)
    assert split['within'] == pytest.approx(1.0)
