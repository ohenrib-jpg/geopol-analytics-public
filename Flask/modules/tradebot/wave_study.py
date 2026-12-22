"""
Validation du détecteur de vague sur l'archive des prix (protocole de l'addendum 105, fixé avant tout calcul).

V1. Données : clôtures de l'archive (`prices:yfinance`) du S&P 500 (`^GSPC`) et du MSCI ACWI (`ACWI`, coté depuis le
    28/03/2008). Lecture principale : la vague des deux indices (market_wave.wave_series), jours communs jusqu'au
    31/12/2025. Lecture secondaire : le S&P 500 seul (états déclarés de l'indice), 1990-2025. Les séances de 2026 ne
    servent pas : elles sont l'échantillon de contrôle, gardé pour après.
V2. Deux variantes de confirmation, 5 séances (équilibre) et 3 (offensif), sans autre réglage.
V3. Rendements à venir de chaque indice sur h = 20 et 60 séances (clôture J+h / clôture J - 1), sur son propre
    calendrier, pour chaque jour où la vague est déclarée.
V4. Pour chaque état (haussière, baissière, aucune) : part des jours, médiane des rendements à venir, écart de cette
    médiane à la médiane de tous les jours ; intervalle à 95 % de l'écart par bootstrap circulaire par blocs de h
    séances (2000 tirages, graine 20261111), qui garde l'autocorrélation des fenêtres chevauchantes.
V5. Bascules : nombre de changements de vague déclarée par an ; part des bascules défaites en moins de 20 séances
    (va-et-vient) ; durée médiane d'une vague.
V6. Critères (fixés avant tout calcul), sur la lecture principale, h = 60 :
    a) vague haussière : écart de médiane positif, borne basse de l'intervalle > 0 (S&P 500 et ACWI) ;
       vague baissière : écart négatif, borne haute < 0 (S&P 500 et ACWI) ;
    b) moins de 4 bascules par an en moyenne ;
    c) moins de 30 % de va-et-vient.
    Un sens n'est automatisable que si a) tient pour lui, et b) et c) pour la variante retenue. Sinon, la bascule reste
    manuelle. Le passage à l'automatique reste une décision datée de l'auteur, après lecture du résultat.
V7. Vague sectorielle (addendum 106) : le même protocole sur le SOXX seul (états déclarés du fonds), de sa première
    séance archivée au 31/12/2025, rendements à venir du SOXX ; mêmes critères V6, a) sur le SOXX seul.

Commande (serveur) : python -m Flask.modules.tradebot.wave_study <fichier.json>
"""

import json
import random
import sys
from datetime import date
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple

from Flask.modules.tradebot import market_wave as mw

END = date(2025, 12, 31)
START_SP = date(1990, 1, 1)
HORIZONS = (20, 60)
DRAWS = 2000
SEED = 20261111
WHIPSAW_SESSIONS = 20
STATES = ('haussiere', 'baissiere', 'aucune')
SP_STATES = {'haussier': 'haussiere', 'baissier': 'baissiere', 'neutre': 'aucune'}


def _day(d):
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def forward_returns(closes: Sequence[Tuple[object, float]], h: int) -> Dict[date, float]:
    out = {}
    for i in range(len(closes) - h):
        out[_day(closes[i][0])] = closes[i + h][1] / closes[i][1] - 1.0
    return out


def _quantile(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def state_effects(days: Sequence[Tuple[date, Optional[str]]], fwd: Dict[date, float], h: int,
                  draws: int = DRAWS, seed: int = SEED) -> Dict[str, dict]:
    """Par état : part des jours, médiane, écart à la médiane de tous les jours et son intervalle (blocs de h)."""
    series = [(state, fwd[d]) for d, state in days if state is not None and d in fwd]
    n = len(series)
    if n < 2 * h:
        return {s: {'n': 0, 'reason': f'{n} jour(s) mesuré(s)'} for s in STATES}
    rng = random.Random(seed)
    boot = {s: [] for s in STATES}
    for _ in range(draws):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(series[(start + k) % n] for k in range(h))
        sample = sample[:n]
        overall = median(r for _s, r in sample)
        for s in STATES:
            rs = [r for st, r in sample if st == s]
            if rs:
                boot[s].append(median(rs) - overall)
    overall = median(r for _s, r in series)
    out = {}
    for s in STATES:
        rs = [r for st, r in series if st == s]
        if not rs:
            out[s] = {'n': 0, 'share': 0.0}
            continue
        diff = median(rs) - overall
        out[s] = {'n': len(rs), 'share': round(len(rs) / n, 4), 'median': round(median(rs), 5),
                  'all_median': round(overall, 5), 'diff': round(diff, 5),
                  'ci95': [round(_quantile(boot[s], 0.025), 5), round(_quantile(boot[s], 0.975), 5)]
                  if boot[s] else None}
    return out


def switches(days: Sequence[Tuple[date, Optional[str]]]) -> dict:
    """Bascules de l'état déclaré : par an, part défaite en moins de WHIPSAW_SESSIONS séances, durée médiane."""
    known = [(d, s) for d, s in days if s is not None]
    if len(known) < 2:
        return {'per_year': None, 'whipsaw_share': None, 'median_duration': None, 'count': 0}
    changes = [i for i in range(1, len(known)) if known[i][1] != known[i - 1][1]]
    years = (known[-1][0] - known[0][0]).days / 365.25
    whipsaws = sum(1 for a, b in zip(changes, changes[1:]) if b - a < WHIPSAW_SESSIONS
                   and known[b][1] == known[a - 1][1])
    bounds = [0] + changes + [len(known)]
    durations = [b - a for a, b in zip(bounds, bounds[1:])]
    return {'count': len(changes), 'per_year': round(len(changes) / years, 3) if years > 0 else None,
            'whipsaw_share': round(whipsaws / len(changes), 4) if changes else None,
            'median_duration': median(durations)}


def verdict(principal: dict) -> dict:
    """Critères V6 sur la lecture principale à h = 60, pour une variante de confirmation."""
    effects = principal['effects']
    sw = principal['switches']
    out = {}
    for s, sign in (('haussiere', 1), ('baissiere', -1)):
        ok = True
        for idx in mw.INDICES:
            e = effects[idx]['60'].get(s) or {}
            ci = e.get('ci95')
            if not ci or e.get('diff') is None:
                ok = False
            elif sign > 0 and not (e['diff'] > 0 and ci[0] > 0):
                ok = False
            elif sign < 0 and not (e['diff'] < 0 and ci[1] < 0):
                ok = False
        out[s] = ok
    out['switches_ok'] = sw['per_year'] is not None and sw['per_year'] < 4
    out['whipsaw_ok'] = sw['whipsaw_share'] is not None and sw['whipsaw_share'] < 0.30
    out['automatable'] = [s for s in ('haussiere', 'baissiere')
                          if out[s] and out['switches_ok'] and out['whipsaw_ok']]
    return out


def sector_verdict(reading: dict) -> dict:
    """Critères V6 appliqués à une vague sectorielle (V7), sur son fonds seul, h = 60."""
    effects, sw = reading['effects']['60'], reading['switches']
    out = {}
    for s, sign in (('haussiere', 1), ('baissiere', -1)):
        e = effects.get(s) or {}
        ci = e.get('ci95')
        out[s] = bool(ci and e.get('diff') is not None and (
            (sign > 0 and e['diff'] > 0 and ci[0] > 0) or (sign < 0 and e['diff'] < 0 and ci[1] < 0)))
    out['switches_ok'] = sw['per_year'] is not None and sw['per_year'] < 4
    out['whipsaw_ok'] = sw['whipsaw_share'] is not None and sw['whipsaw_share'] < 0.30
    out['automatable'] = [s for s in ('haussiere', 'baissiere')
                          if out[s] and out['switches_ok'] and out['whipsaw_ok']]
    return out


def sector_reading(closes: Sequence[Tuple[object, float]], confirm: int) -> dict:
    """V7 : états déclarés du fonds seul, effets et bascules."""
    declared = [(_day(d), mw.SINGLE_STATES.get(s) if s else None)
                for d, s in mw.declared_states(mw.raw_states(closes), confirm)]
    reading = {'effects': {str(h): state_effects(declared, forward_returns(closes, h), h) for h in HORIZONS},
               'switches': switches(declared)}
    reading['verdict'] = sector_verdict(reading)
    return reading


def run(store) -> dict:
    closes = {idx: [(d, c) for d, c in store.closes(mw.SOURCE, idx) if _day(d) <= END] for idx in mw.INDICES}
    funds = {sector: [(d, c) for d, c in store.closes(mw.SOURCE, fund) if _day(d) <= END]
             for sector, fund in mw.SECTOR_FUNDS.items()}
    report = {'protocol': 'addendum 105', 'end': END.isoformat(),
              'sessions': {idx: len(c) for idx, c in closes.items()},
              'first': {idx: str(c[0][0]) if c else None for idx, c in closes.items()}, 'variants': {}}
    for variant, confirm in (('equilibre', mw.CONFIRM['equilibre']), ('offensif', mw.CONFIRM['offensif'])):
        series = mw.wave_series(closes, confirm)
        wave = [(_day(d), s) for d, s in series['wave']]
        effects = {idx: {str(h): state_effects(wave, forward_returns(closes[idx], h), h) for h in HORIZONS}
                   for idx in mw.INDICES}
        principal = {'effects': effects, 'switches': switches(wave)}
        sp = [(_day(d), SP_STATES.get(s) if s else None) for d, s in series['indices']['^GSPC']
              if _day(d) >= START_SP]
        secondary = {'effects': {str(h): state_effects(sp, forward_returns(closes['^GSPC'], h), h) for h in HORIZONS},
                     'switches': switches(sp)}
        report['variants'][variant] = {'confirm': confirm, 'principal': principal, 'sp500_alone': secondary,
                                       'verdict': verdict(principal),
                                       'sectors': {sector: sector_reading(c, confirm) for sector, c in funds.items()}}
    return report


def summary(report: dict) -> str:
    lines = [f"Séances : {report['sessions']} (premières : {report['first']}), jusqu'au {report['end']}"]
    for variant, r in report['variants'].items():
        sw, v = r['principal']['switches'], r['verdict']
        lines.append(f"\n== Confirmation {r['confirm']} séances ({variant}) : {sw['count']} bascules, {sw['per_year']}/an, "
                     f"va-et-vient {sw['whipsaw_share']}, durée médiane {sw['median_duration']} séances")
        for idx in mw.INDICES:
            for h in HORIZONS:
                cells = r['principal']['effects'][idx][str(h)]
                lines.append(f"  {idx} h={h} : " + ' ; '.join(
                    f"{s} n={c.get('n')} écart={c.get('diff')} IC={c.get('ci95')}" for s, c in cells.items()))
        lines.append(f"  Verdict : haussière {v['haussiere']}, baissière {v['baissiere']}, bascules {v['switches_ok']}, "
                     f"va-et-vient {v['whipsaw_ok']} -> automatisable : {v['automatable'] or 'aucun sens'}")
        for sector, s in (r.get('sectors') or {}).items():
            ssw, sv = s['switches'], s['verdict']
            lines.append(f"  Secteur {sector} ({mw.SECTOR_FUNDS[sector]}) : {ssw['count']} bascules, {ssw['per_year']}/an, "
                         f"va-et-vient {ssw['whipsaw_share']} ; h=60 : " + ' ; '.join(
                             f"{st} n={c.get('n')} écart={c.get('diff')} IC={c.get('ci95')}"
                             for st, c in s['effects']['60'].items())
                         + f" -> automatisable : {sv['automatable'] or 'aucun sens'}")
    return '\n'.join(lines)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage : python -m Flask.modules.tradebot.wave_study <fichier.json>')
    from Flask.modules.archive.store import PgArchiveStore
    result = run(PgArchiveStore())
    with open(sys.argv[1], 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=1, default=str)
    print(summary(result))
