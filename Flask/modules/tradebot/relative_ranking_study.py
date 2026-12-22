"""
Trade-Bot — étude du classement relatif d'OMEGA (point 1 de la revue du Trade-Bot, décision de l'auteur du 01/12/2026).

Protocole : `protocols/relative_ranking_omega.md`, fixé le 01/12/2026 avant tout calcul (avec sa correction du même
jour : la direction « intelligence » n'est archivée séparément que dans les scans qui portent `assets_full`, depuis le
22/10).
Les constantes ci-dessous le portent ; les changer, c'est écrire un nouveau protocole, daté.

Question : dans le domaine des actions, les actifs auxquels OMEGA donne la note la plus basse font-ils ensuite moins
bien que ceux auxquels il donne la note la plus haute, plus que le hasard ne le permet ?

- Note : + force (hausse), − force (baisse), plafonnée à 1 ; 0 pour une appréciation sans sens ; actif hors du graphe :
  absent.
- Une coupe par jour : le premier scan du jour (UTC) dont la publication est fraîche et qui porte `assets_full`.
- Fenêtre : entrée à la clôture de la première séance qui suit le jour, sortie h séances plus tard ; h suit la couche de
  l'appréciation (rapide 3, moyenne 5, lente 10), ou la couche de l'actif pour une appréciation sans sens. Rendement
  rapporté à la volatilité : log(sortie / entrée) / (σ·√h), σ robuste des 60 séances avant l'entrée (au moins 40).
- IC d'une coupe : corrélation de rang de Spearman entre note et rendement rapporté ; statistique : IC moyen.
- Écart : tiers le mieux noté acheté, tiers le moins bien noté vendu, net des coûts du modèle c1.
- Test : permutation des étiquettes d'actifs, la même pour toute la période (5 000 tirages, graine 20261201) ; critère :
  p < 0,05 et écart net moyen positif.

Module pur (aucune lecture de Redis ni de PostgreSQL) ; `load_export` lit l'export du serveur du 01/12/2026 (branche
`dev/donnees-revue-tradebot`). Commande, sans rien écrire hors de la sortie :

    python -m Flask.modules.tradebot.relative_ranking_study <dossier de l'export> [--json fichier]
"""

import argparse
import csv
import gzip
import json
import math
import os
import random
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import omega_bulletin as B
from .engine_v2 import VOLATILITY_ASSETS
from .inertia import closes_from_rows, robust_sigma

PROTOCOL = 'Flask/modules/tradebot/protocols/relative_ranking_omega.md'
LAYER_SESSIONS = {'fast': 3, 'medium': 5, 'slow': 10}
DEFAULT_LAYER = 'medium'
MIN_ASSETS = 10
SIGMA_WINDOW, SIGMA_MIN = 60, 40
PERMUTATIONS, SEED = 5000, 20261201
ALPHA = 0.05
CALENDAR_PER_SESSION = 7.0 / 5.0
PRINCIPAL_DOMAIN = 'actions'
INTELLIGENCE, COMPLETE = 'assets', 'assets_full'
BPS = 10_000.0
_UTC = timezone.utc


# ── Notes et horizons ─────────────────────────────────────────────────────────────────────────────────────────────────

def _directed(entry) -> bool:
    return isinstance(entry, (list, tuple)) and len(entry) >= 2 and entry[0] in ('up', 'down')


def note(entry, neutral_zero: bool = True) -> Optional[float]:
    """Note signée d'une appréciation compacte [sens, force, cohérence, couche, nature, ignorance] ; None : absente."""
    if not isinstance(entry, (list, tuple)) or len(entry) < 2:
        return None                                     # actif hors du graphe
    if not _directed(entry):
        return 0.0 if neutral_zero else None            # OMEGA a regardé l'actif sans y voir de sens net
    try:
        strength = abs(float(entry[1]))
    except (TypeError, ValueError):
        return None
    return (1.0 if entry[0] == 'up' else -1.0) * min(1.0, strength)


def horizon(entry, asset_layer: Optional[str], uniform: Optional[int] = None) -> int:
    """Horizon en séances : uniforme s'il est donné, sinon la couche de l'appréciation, sinon celle de l'actif."""
    if uniform:
        return int(uniform)
    layer = entry[3] if _directed(entry) and len(entry) > 3 else None
    if layer not in LAYER_SESSIONS:
        layer = asset_layer if asset_layer in LAYER_SESSIONS else DEFAULT_LAYER
    return LAYER_SESSIONS[layer]


def kind_of(entry) -> Optional[str]:
    return entry[4] if _directed(entry) and len(entry) > 4 else None


# ── Rangs ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def ranks(values: Sequence[float]) -> List[float]:
    """Rangs moyens (1 à n) : les égalités reçoivent la moyenne de leurs rangs."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            out[order[k]] = r
        i = j + 1
    return out


def spearman(x: Sequence[float], y: Sequence[float]) -> Optional[float]:
    """Corrélation de rang de Spearman (corrélation de Pearson des rangs moyens) ; None si une série est constante."""
    if len(x) != len(y) or len(x) < 2:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


# ── Fenêtres ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def window(closes: Sequence[Tuple[date, float]], day: date, h: int) -> Optional[dict]:
    """Fenêtre d'un actif pour une coupe du jour `day` : entrée à la première clôture après ce jour, sortie h séances
    plus tard ; rendement simple, rendement rapporté à la volatilité. None : fenêtre hors de l'archive ou σ
    incalculable."""
    days = [d for d, _ in closes]
    entry = bisect_right(days, day)
    exit_ = entry + h
    if entry < 1 or exit_ >= len(closes):
        return None
    past = [p for _, p in closes[max(0, entry - SIGMA_WINDOW):entry + 1]]
    if len(past) - 1 < SIGMA_MIN:
        return None
    rets = [math.log(past[i] / past[i - 1]) for i in range(1, len(past))]
    sigma = robust_sigma(rets)
    p0, p1 = closes[entry][1], closes[exit_][1]
    if not sigma or sigma <= 0 or p0 <= 0 or p1 <= 0:
        return None
    return {'entry': days[entry], 'exit': days[exit_], 'h': h, 'simple': p1 / p0 - 1.0,
            'std': math.log(p1 / p0) / (sigma * math.sqrt(h))}


# ── Coupes ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def daily_readings(rows: Iterable[dict], status_of) -> Dict[date, dict]:
    """Premier scan du jour (UTC) dont la publication est fraîche et qui porte `assets_full` :
    {jour : omega_directions}.

    rows : {'observed_at', 'readings'} de l'archive ; status_of(directions, at) : état de la publication
    (v2_inputs.omega_status) quand le scan ne l'a pas archivé."""
    out = {}
    for row in rows:
        at = _dt(row.get('observed_at'))
        readings = row.get('readings')
        readings = json.loads(readings) if isinstance(readings, str) else (readings or {})
        directions = readings.get('omega_directions')
        if at is None or not isinstance(directions, dict) or COMPLETE not in directions:
            continue
        day = at.astimezone(_UTC).date()
        if day in out:
            continue
        state = readings.get('omega_status') or status_of(directions, at)
        if state == 'ok':
            out[day] = directions
    return out


def section(day: date, entries: Dict[str, list], tracked: Dict[str, dict], closes: Dict[str, list], domain: str,
            neutral_zero: bool = True, uniform: Optional[int] = None, kind: Optional[str] = None) -> dict:
    """Coupe d'un jour dans un domaine : {'notes': {actif: note}, 'pairs': [(actif, note, fenêtre)]}.

    notes : tous les actifs du domaine notés ce jour (pour la permutation) ; pairs : ceux qui ont aussi une fenêtre."""
    notes, pairs = {}, []
    for asset, entry in entries.items():
        cfg = tracked.get(asset)
        if cfg is None or asset in VOLATILITY_ASSETS or B.domain_of(cfg) != domain:
            continue                                    # domaine non établi (règle 8), ou indice de volatilité
        if kind is not None and kind_of(entry) != kind:
            continue
        n = note(entry, neutral_zero)
        if n is None:
            continue
        notes[asset] = n
        series = closes.get(asset)
        if not series:
            continue
        w = window(series, day, horizon(entry, cfg.get('layer'), uniform))
        if w is not None:
            pairs.append((asset, n, w))
    return {'day': day, 'notes': notes, 'pairs': pairs}


def usable(pairs: Sequence[Tuple[str, float, dict]]) -> bool:
    return len(pairs) >= MIN_ASSETS and len({n for _, n, _ in pairs}) >= 2


def ic(pairs: Sequence[Tuple[str, float, dict]]) -> Optional[float]:
    if not usable(pairs):
        return None
    return spearman([n for _, n, _ in pairs], [w['std'] for _, _, w in pairs])


def spread(pairs: Sequence[Tuple[str, float, dict]], costs: dict) -> Optional[dict]:
    """Tiers le mieux noté acheté, tiers le moins bien noté vendu (rangs moyens) : écart brut et net des coûts c1."""
    if not usable(pairs):
        return None
    r = ranks([n for _, n, _ in pairs])
    n = len(pairs)
    top = [w for (_, _, w), k in zip(pairs, r) if k > 2.0 * n / 3.0]
    bottom = [w for (_, _, w), k in zip(pairs, r) if k <= n / 3.0]
    if not top or not bottom:
        return None
    gross = sum(w['simple'] for w in top) / len(top) - sum(w['simple'] for w in bottom) / len(bottom)
    leg = 2.0 * (float(costs.get('fees_bps', 0)) + float(costs.get('slippage_bps', 0))) / BPS   # aller et retour
    days = sum(w['h'] for w in bottom) / len(bottom) * CALENDAR_PER_SESSION
    borrow = float(costs.get('borrow_bps_day', 0)) / BPS * days
    return {'gross': gross, 'net': gross - 2.0 * leg - borrow, 'top': len(top), 'bottom': len(bottom)}


# ── Test ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def mean_ic(sections: Sequence[dict]) -> Tuple[Optional[float], int]:
    vals = [v for v in (ic(s['pairs']) for s in sections) if v is not None]
    return (sum(vals) / len(vals) if vals else None), len(vals)


def permutation_p(sections: Sequence[dict], observed: Optional[float], draws: int = PERMUTATIONS,
                  seed: int = SEED) -> Optional[float]:
    """Part des tirages dont l'IC moyen atteint l'observé. Un tirage permute les étiquettes des actifs du domaine, la
    même permutation pour toutes les coupes : la note de l'actif A devient, chaque jour, celle de l'actif B."""
    if observed is None:
        return None
    universe = sorted({a for s in sections for a, _, _ in s['pairs']} | {a for s in sections for a in s['notes']})
    rng = random.Random(seed)
    hits = 0
    for _ in range(draws):
        shuffled = universe[:]
        rng.shuffle(shuffled)
        mapping = dict(zip(universe, shuffled))
        vals = []
        for s in sections:
            pairs = [(a, s['notes'][mapping[a]], w) for a, _, w in s['pairs'] if mapping[a] in s['notes']]
            v = ic(pairs)
            if v is not None:
                vals.append(v)
        if vals and sum(vals) / len(vals) >= observed - 1e-12:
            hits += 1
    return hits / draws


def evaluate(sections: Sequence[dict], costs: dict, draws: int = PERMUTATIONS) -> dict:
    m, n = mean_ic(sections)
    spreads = [x for x in (spread(s['pairs'], costs) for s in sections) if x is not None]
    out = {'sections': n, 'assets': len({a for s in sections for a, _, _ in s['pairs']}),
           'mean_ic': None if m is None else round(m, 4),
           'gross': round(sum(x['gross'] for x in spreads) / len(spreads), 6) if spreads else None,
           'net': round(sum(x['net'] for x in spreads) / len(spreads), 6) if spreads else None,
           'first': min((s['day'] for s in sections if ic(s['pairs']) is not None), default=None),
           'last': max((s['day'] for s in sections if ic(s['pairs']) is not None), default=None)}
    out['p_value'] = permutation_p(sections, m, draws) if draws else None
    return out


def verdict(result: dict) -> str:
    if result.get('p_value') is None or result.get('net') is None:
        return 'aucune coupe utilisable'
    if result['p_value'] < ALPHA and result['net'] > 0:
        return 'critère atteint'
    return 'critère non atteint'


# ── Lecture de l'export ───────────────────────────────────────────────────────────────────────────────────────────────

def _dt(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=_UTC)
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=_UTC)


def _iter_csv(path: str):
    csv.field_size_limit(1 << 30)
    with gzip.open(path, 'rt', encoding='utf-8', newline='') as fh:
        yield from csv.DictReader(fh)


def load_export(folder: str, extra: Sequence[str] = ()) -> dict:
    """Export du serveur : registre, symboles, clôtures ajustées et scans de l'archive des observations. extra : symboles
    hors registre dont on veut aussi les clôtures, sous leur propre nom (ACWI pour le livre « secteurs »)."""
    from .inertia_runner import asset_symbol
    with gzip.open(os.path.join(folder, 'redis_et_registre.json.gz'), 'rt', encoding='utf-8') as fh:
        snap = json.load(fh)
    tracked = snap.get('_tracked_assets') or {}
    base = (json.loads(snap.get('tradebot:inertia:base') or '{}') or {}).get('assets') or {}
    symbols = {a: (base.get(a) or {}).get('symbol') or asset_symbol(cfg) for a, cfg in tracked.items()}
    for sym in extra:
        symbols.setdefault(sym, sym)
    wanted = defaultdict(list)
    for a, s in symbols.items():
        if s:
            wanted[s].append(a)
    rows = defaultdict(list)
    for r in _iter_csv(os.path.join(folder, 'series_archive_prices.csv.gz')):
        if r['key'] in wanted:
            rows[r['key']].append({'ts': _dt(r['ts']), 'value': json.loads(r['value'])})
    closes = {}
    for sym, assets in wanted.items():
        series = closes_from_rows(rows.get(sym, []))
        for a in assets:
            closes[a] = series
    observations = ({'observed_at': r['observed_at'], 'readings': r['readings']}
                    for r in _iter_csv(os.path.join(folder, 'tradebot_v2_observations.csv.gz')))
    return {'tracked': tracked, 'closes': closes, 'observations': observations}


# ── Étude ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def study(daily: Dict[date, dict], tracked: dict, closes: dict, costs: dict, draws: int = PERMUTATIONS) -> dict:
    """Lecture principale (critère), puis variantes et strates (descriptives)."""
    def run(field=INTELLIGENCE, domain=PRINCIPAL_DOMAIN, neutral_zero=True, uniform=None, kind=None, n=draws):
        sections = [section(day, d.get(field) or {}, tracked, closes, domain, neutral_zero, uniform, kind)
                    for day, d in sorted(daily.items())]
        return evaluate(sections, costs, n)

    principal = run()
    principal['verdict'] = verdict(principal)
    variants = {
        'horizon uniforme 3 séances': run(uniform=3, n=1000),
        'horizon uniforme 5 séances': run(uniform=5, n=1000),
        'horizon uniforme 10 séances': run(uniform=10, n=1000),
        'sans les notes 0 (actifs dotés d\'un sens)': run(neutral_zero=False, n=1000),
        'direction complète (sens du v1)': run(field=COMPLETE, n=1000),
        'matières premières': run(domain='matières premières', n=1000),
    }
    kinds = sorted({kind_of(e) for d in daily.values() for e in (d.get(INTELLIGENCE) or {}).values()} - {None})
    strata = {k: run(kind=k, n=0) for k in kinds}
    return {'protocol': PROTOCOL, 'principal': principal, 'variants': variants, 'strata': strata,
            'days_read': len(daily)}


def report(result: dict) -> str:
    def line(label, r):
        if r.get('mean_ic') is None:
            return f"  {label:46s} aucune coupe utilisable ({r['sections']} coupe)"
        p = '' if r.get('p_value') is None else f"  p {r['p_value']:.4f}"
        # Un tiers peut rester vide quand les notes sont très groupées (onze 0 et un 1) : IC sans écart
        gap = ('écart : aucun tiers complet' if r.get('gross') is None else
               f"écart brut {r['gross'] * 100:+.2f} %  net {r['net'] * 100:+.2f} %")
        return (f"  {label:46s} coupes {r['sections']:3d}  actifs {r['assets']:3d}  IC moyen {r['mean_ic']:+.4f}{p}  "
                f"{gap}")
    p = result['principal']
    L = [f"Classement relatif d'OMEGA — protocole {result['protocol']}",
         f"Jours lus (premier scan frais portant assets_full) : {result['days_read']} ; coupes du {p['first']} au "
         f"{p['last']}", '',
         'Lecture principale (direction « intelligence », actions, horizons alignés, notes 0 comprises) :',
         line('principale', p), f"  Verdict : {p['verdict']} (p < {ALPHA} et écart net > 0)", '',
         'Variantes (descriptives, sans critère ; p sur 1 000 tirages) :']
    L += [line(k, v) for k, v in result['variants'].items()]
    L += ['', 'Strates par nature de la source principale (descriptives, sans test) :']
    L += [line(k, v) for k, v in result['strata'].items()]
    return '\n'.join(L)


# ── Contrôles faits après le résultat (addendum 135 : descriptifs, sans valeur de test) ───────────────────────────────

def _mean(values) -> Optional[float]:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def sector_split(sections: Sequence[dict], sector_of) -> dict:
    """IC à l'intérieur des secteurs (secteurs d'au moins 4 paires et deux notes distinctes, pondéré par leur
    taille) et IC entre secteurs (notes et rendements moyens de chaque secteur, au moins 5 secteurs), moyennés sur les
    coupes."""
    within, between = [], []
    for s in sections:
        groups = defaultdict(list)
        for a, n, w in s['pairs']:
            groups[sector_of(a)].append((n, w['std']))
        vals = [(spearman([n for n, _ in g], [y for _, y in g]), len(g)) for g in groups.values()
                if len(g) >= 4 and len({n for n, _ in g}) >= 2]
        vals = [(v, k) for v, k in vals if v is not None]
        if vals:
            within.append(sum(v * k for v, k in vals) / sum(k for _, k in vals))
        means = [(sum(n for n, _ in g) / len(g), sum(y for _, y in g) / len(g)) for g in groups.values()]
        if len(means) >= 5:
            between.append(spearman([m for m, _ in means], [y for _, y in means]))
    return {'within': _mean(within), 'within_sections': len(within),
            'between': _mean(between), 'between_sections': len([b for b in between if b is not None])}


def controls(daily: Dict[date, dict], tracked: dict, closes: dict) -> dict:
    """Lecture principale : momentum (la note suit-elle le mouvement passé ?), secteurs (entre et à l'intérieur ; sans
    chaque secteur), moitiés de la période, composition des notes, actifs les plus souvent en tête et en queue."""
    sections = [section(day, d.get(INTELLIGENCE) or {}, tracked, closes, PRINCIPAL_DOMAIN)
                for day, d in sorted(daily.items())]
    sections = [s for s in sections if ic(s['pairs']) is not None]
    if not sections:
        return {'sections': 0}
    sector_of = lambda a: (tracked.get(a) or {}).get('sector') or 'inconnu'   # noqa: E731
    out = {'sections': len(sections), 'sectors': sector_split(sections, sector_of)}

    def past(asset, entry_day, h):
        series = closes[asset]
        i = [d for d, _ in series].index(entry_day)
        return math.log(series[i][1] / series[i - h][1]) if i - h >= 0 else None

    follow, momentum, partial = [], [], []
    for s in sections:
        rows = [(n, w['std'], past(a, w['entry'], w['h'])) for a, n, w in s['pairs']]
        rows = [r for r in rows if r[2] is not None]
        if len(rows) < MIN_ASSETS:
            continue
        notes, ys, ms = zip(*rows)
        c_nm, c_my, c_ny = spearman(notes, ms), spearman(ms, ys), spearman(notes, ys)
        if None in (c_nm, c_my, c_ny) or abs(c_nm) >= 1 or abs(c_my) >= 1:
            continue
        follow.append(c_nm)
        momentum.append(c_my)
        partial.append((c_ny - c_nm * c_my) / math.sqrt((1 - c_nm ** 2) * (1 - c_my ** 2)))
    out['momentum'] = {'note_vs_past': _mean(follow), 'past_ic': _mean(momentum), 'partial_ic': _mean(partial),
                       'sections': len(follow)}
    counts = defaultdict(int)
    for s in sections:
        for a, _, _ in s['pairs']:
            counts[sector_of(a)] += 1
    out['without_sector'] = {}
    for sec in sorted(counts, key=lambda k: -counts[k])[:8]:
        sub = [{'day': s['day'], 'notes': s['notes'], 'pairs': [p for p in s['pairs'] if sector_of(p[0]) != sec]}
               for s in sections]
        m, n = mean_ic(sub)
        out['without_sector'][sec] = {'mean_ic': m, 'sections': n}
    half = len(sections) // 2
    out['halves'] = [{'from': part[0]['day'], 'to': part[-1]['day'], 'mean_ic': mean_ic(part)[0]}
                     for part in (sections[:half], sections[half:]) if part]
    pairs = [p for s in sections for p in s['pairs']]
    out['notes'] = {'zero': sum(1 for _, n, _ in pairs if n == 0) / len(pairs),
                    'negative': sum(1 for _, n, _ in pairs if n < 0) / len(pairs)}
    low, high = defaultdict(int), defaultdict(int)
    for s in sections:
        r = ranks([n for _, n, _ in s['pairs']])
        k = len(r)
        for (a, _, _), x in zip(s['pairs'], r):
            if x <= k / 3.0:
                low[a] += 1
            elif x > 2.0 * k / 3.0:
                high[a] += 1
    out['bottom'] = sorted(low.items(), key=lambda kv: -kv[1])[:10]
    out['top'] = sorted(high.items(), key=lambda kv: -kv[1])[:10]
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.relative_ranking_study',
                                     description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', help="dossier de l'export du serveur (export_20261201)")
    parser.add_argument('--json', help='écrire aussi le résultat en JSON dans ce fichier')
    parser.add_argument('--controls', action='store_true',
                        help="ajouter les contrôles faits après le résultat (addendum 135, descriptifs)")
    args = parser.parse_args(argv)
    from .config import COST_MODEL
    from .v2_inputs import omega_status
    data = load_export(args.folder)
    daily = daily_readings(data['observations'], omega_status)
    result = study(daily, data['tracked'], data['closes'], COST_MODEL)
    print(report(result))
    if args.controls:
        result['controls'] = controls(daily, data['tracked'], data['closes'])
        print('\nContrôles faits après le résultat (descriptifs, sans valeur de test) :')
        print(json.dumps(result['controls'], ensure_ascii=False, indent=1, default=str))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    return 0


if __name__ == '__main__':
    sys.exit(main())
