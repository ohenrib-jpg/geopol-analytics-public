"""
Flask/modules/relations/bilateral_shift.py
Détecteur de bascule bilatérale : un couple de pays dont les échanges (fichiers GDELT, agrégats journaliers) s'écartent
nettement de leur propre historique de 60 jours, CORROBORÉ par une autre famille de sources indépendante de GDELT.

Ce que le détecteur dit, et ne dit pas
- Il dit : « écart marqué à l'historique, corroboré → bascule POSSIBLE ». Il ne dit jamais « accord conclu », « rupture
  consommée » : un pic d'événements n'est pas un acte. Il n'existe pas de source structurée pour les accords en
  négociation (accord de défense Iran-Pakistan-Arabie saoudite, par exemple) : on détecte des rafales et on corrobore.
- Un écart GDELT SEUL n'est pas publié comme événement : GDELT reflète la presse indexée, et ses quatre mesures
  ci-dessous (volume, coopération, rupture, ton) viennent de la même source, donc ne se corroborent pas entre elles. Ces
  écarts isolés restent en « candidats » (clé Redis `relations:candidates:latest`) pour contrôle et réglage.

Mesures, sur un couple NON dirigé (les deux sens additionnés) :
- `volume`      : nombre d'événements (fenêtre de 7 jours) — neutre ;
- `cooperation` : signatures d'accords, coopération économique ou militaire, partage de renseignement, intentions de
                  coopérer (codes 057, 061, 062, 064, 031) — assouplit ;
- `rupture`     : réduction des relations, sanctions, arrêt de négociations, expulsions (codes 161, 163, 164, 166, 172)
                  — durcit ;
- `tone`        : échelle de Goldstein moyenne sur 7 jours — assouplit si elle monte, durcit si elle baisse.

Méthode : écart robuste (médiane et MAD, pas moyenne et écart-type : l'historique contient lui-même des rafales) de la
fenêtre courante aux fenêtres glissantes des 60 jours précédents. Ce que l'essai sur 90 jours réels a imposé (une première
version sur trois jours produisait une quarantaine d'écarts par jour, inexploitable) :
- fenêtre de 7 jours, pas 3 : les échanges ont un creux de week-end très marqué (CA–US : 78 événements un samedi, 264 un
  jeudi) ; une fenêtre de 7 jours contient toujours la même composition de jours ;
- écart mesuré sur le LOGARITHME du comptage : les volumes de presse sont à queue lourde (un pic multiplie par 3, pas
  par 1,3), et un plancher de dispersion évite qu'un historique presque vide fasse de cinq événements une « rafale » ;
- persistance : l'écart doit se voir sur au moins 3 des 5 derniers jours, pas sur un seul jour de forte couverture (un
  même fait repris par vingt journaux fait vingt événements le même jour) ;
- un jour mal couvert par les fichiers GDELT n'est ni un zéro ni un jour calme : il est exclu, et une fenêtre qui en
  contient un n'est pas évaluée ;
- seuil z ≥ 3,5, comme pour les anomalies de marché.

Familles de corroboration (indépendantes de GDELT) :
- `measures`   : mesures d'État du couple dans les 21 jours (couches commerce et sanctions) ;
- `advisories` : changements d'avis aux voyageurs entre les deux pays dans les 21 jours.
À venir : décisions de l'ONU (lot 6b-4), détentions de dette (chantier dette), anomalies de marché, conflits datés. Un
niveau de conflit mensuel (ACLED) n'est pas un changement : il peut servir de contexte, pas de corroboration.
"""

import logging
import math
import statistics
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Set, Tuple

from Flask.modules.relations.model import LAYER_DIPLOMACY, RelationEvent

logger = logging.getLogger(__name__)

SOURCE = 'gdelt_shift'
KEY_CANDIDATES = 'relations:candidates:latest'
TTL_CANDIDATES = 3 * 86400

BASELINE_DAYS = 60           # nombre de fenêtres glissantes de l'historique de référence (hors fenêtre courante)
MIN_BASELINE_POINTS = 30     # fenêtres complètes exigées dans l'historique
Z_MIN = 3.5
ONSET_LOOKBACK = 14          # jours examinés pour dater le début d'un écart
PERSIST_DAYS, PERSIST_MIN = 5, 3   # l'écart doit se voir sur au moins 3 des 5 derniers jours
CORROBORATION_DAYS = 21
MAX_DATA_AGE_DAYS = 3        # au-delà, les données sont trop anciennes pour conclure
MIN_VOLUME_MEDIAN = 14       # médiane hebdomadaire sous laquelle un couple n'est pas évalué (~2 événements par jour)

COOPERATION_CODES = ('c031', 'c057', 'c061', 'c062', 'c064')
RUPTURE_CODES = ('c161', 'c163', 'c164', 'c166', 'c172')

# métrique -> réglages. `sigma_floor` : dispersion minimale en logarithme (0,3 ≈ ±35 % de variation ordinaire) ;
# `min_ratio` : la fenêtre doit valoir au moins ce multiple de la médiane de l'historique ; `min_abs` : plancher absolu.
METRICS = {
    'volume': {'window': 7, 'min_abs': 30, 'min_ratio': 2.0, 'sigma_floor': 0.30, 'direction': 'neutral'},
    'cooperation': {'window': 7, 'min_abs': 8, 'min_ratio': 2.0, 'sigma_floor': 0.50, 'direction': 'ease'},
    'rupture': {'window': 7, 'min_abs': 8, 'min_ratio': 2.0, 'sigma_floor': 0.50, 'direction': 'tighten'},
    'tone': {'window': 7, 'min_events': 30, 'min_delta': 1.0, 'sigma_floor': 0.3},
}

LABELS = {
    'volume': "volume d'échanges inhabituel",
    'cooperation': 'accords et coopération en hausse (signatures, coopération militaire ou économique, renseignement)',
    'rupture': 'ruptures et sanctions en hausse (relations réduites, sanctions, négociations arrêtées, expulsions)',
    'tone_ease': 'ton des échanges en nette amélioration',
    'tone_tighten': 'ton des échanges en nette dégradation',
}
FAMILY_LABELS = {'measures': "mesures d'État", 'advisories': 'avis aux voyageurs'}


# ---------------------------------------------------------------------------------------------------------------
# Séries
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Day:
    n: int = 0
    gold: float = 0.0
    codes: Counter = field(default_factory=Counter)


def unordered(a: str, b: str) -> Tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def build_series(rows: Iterable[dict]) -> Dict[Tuple[str, str], Dict[date, Day]]:
    """Lignes journalières dirigées -> séries de couples NON dirigés (deux sens additionnés)."""
    out: Dict[Tuple[str, str], Dict[date, Day]] = {}
    for r in rows:
        day = date.fromisoformat(r['day']) if isinstance(r['day'], str) else r['day']
        d = out.setdefault(unordered(r['actor'], r['target']), {}).setdefault(day, Day())
        d.n += r['n_events']
        d.gold += r['gold_sum']
        d.codes.update(r.get('codes') or {})
    return out


def _value(metric: str, d: Optional[Day]) -> float:
    if d is None:
        return 0.0
    if metric == 'volume':
        return float(d.n)
    codes = COOPERATION_CODES if metric == 'cooperation' else RUPTURE_CODES
    return float(sum(d.codes.get(c, 0) for c in codes))


def _window_days(end: date, size: int) -> List[date]:
    return [end - timedelta(days=i) for i in range(size)]


def robust_center(values: List[float]) -> Tuple[float, float]:
    """Médiane et MAD mis à l'échelle de l'écart-type d'une loi normale."""
    med = statistics.median(values)
    return med, 1.4826 * statistics.median([abs(v - med) for v in values])


# ---------------------------------------------------------------------------------------------------------------
# Détection
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Shift:
    pair: Tuple[str, str]
    metric: str
    direction: str                 # 'tighten' | 'ease' | 'neutral'
    as_of: date
    onset: date
    z: float
    value: float                   # somme dans la fenêtre (comptages) ou moyenne de Goldstein (ton)
    baseline: float                # médiane de l'historique
    sigma: float
    window: int
    events_in_window: int
    families: Dict[str, List[dict]] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return LABELS['tone_' + self.direction] if self.metric == 'tone' else LABELS[self.metric]


def _count_hit(series: Dict[date, Day], valid: Set[date], metric: str, end: date) -> Optional[dict]:
    """Évalue une mesure de comptage (volume, coopération, rupture) pour la fenêtre se terminant à `end`."""
    cfg = METRICS[metric]
    size = cfg['window']
    win = _window_days(end, size)
    if any(d not in valid for d in win):
        return None
    daily = {d: _value(metric, series.get(d)) for d in win}
    current = sum(daily.values())
    base_end = end - timedelta(days=size)
    history, hist_days = [], []
    for i in range(BASELINE_DAYS):
        days = _window_days(base_end - timedelta(days=i), size)
        if all(d in valid for d in days):
            history.append(sum(_value(metric, series.get(d)) for d in days))
            if i == 0 or i % size == 0:                      # jours distincts de l'historique, pour la médiane quotidienne
                hist_days.extend(_value(metric, series.get(d)) for d in days)
    if len(history) < MIN_BASELINE_POINTS:
        return None
    logs = [math.log1p(v) for v in history]
    med_log, mad_log = robust_center(logs)
    sigma = max(mad_log, cfg['sigma_floor'])
    z = (math.log1p(current) - med_log) / sigma
    med = statistics.median(history)
    daily_med = statistics.median(hist_days) if hist_days else 0.0
    threshold = max(1.0, 1.5 * daily_med)
    recent = [_value(metric, series.get(end - timedelta(days=i))) for i in range(PERSIST_DAYS)]
    persistent = sum(1 for v in recent if v >= threshold) >= PERSIST_MIN
    hit = z >= Z_MIN and current >= cfg['min_ratio'] * max(med, 1.0) and current >= cfg['min_abs'] and persistent
    return {'hit': hit, 'z': z, 'value': current, 'baseline': med, 'sigma': sigma}


def _tone_hit(series: Dict[date, Day], valid: Set[date], end: date) -> Optional[dict]:
    """Ton : moyenne de Goldstein sur 7 jours contre les moyennes glissantes des 60 jours précédents."""
    cfg = METRICS['tone']
    size = cfg['window']

    def mean_and_n(e):
        days = _window_days(e, size)
        if any(d not in valid for d in days):
            return None
        n = sum(series[d].n for d in days if d in series)
        if n < cfg['min_events']:
            return None
        return sum(series[d].gold for d in days if d in series) / n, n

    cur = mean_and_n(end)
    if cur is None:
        return None
    base_end = end - timedelta(days=size)
    history = [m[0] for m in (mean_and_n(base_end - timedelta(days=i)) for i in range(BASELINE_DAYS)) if m]
    if len(history) < MIN_BASELINE_POINTS:
        return None
    med, mad = robust_center(history)
    sigma = max(mad, cfg['sigma_floor'])
    z = (cur[0] - med) / sigma
    # persistance : la moyenne des trois derniers jours va dans le même sens que celle des sept jours
    last3 = [series[d] for d in _window_days(end, 3) if d in series and series[d].n]
    n3 = sum(d.n for d in last3)
    same_way = bool(n3) and ((sum(d.gold for d in last3) / n3 - med) * (cur[0] - med) > 0)
    hit = abs(z) >= Z_MIN and abs(cur[0] - med) >= cfg['min_delta'] and same_way
    return {'hit': hit, 'z': z, 'value': cur[0], 'baseline': med, 'sigma': sigma, 'events': cur[1]}


def evaluate(series: Dict[date, Day], valid: Set[date], metric: str, end: date) -> Optional[dict]:
    return _tone_hit(series, valid, end) if metric == 'tone' else _count_hit(series, valid, metric, end)


def _eligible(series: Dict[date, Day], valid: Set[date], end: date) -> bool:
    """Un couple n'est évalué que si son volume ordinaire le permet (médiane hebdomadaire ≥ 14 événements)."""
    size = METRICS['volume']['window']
    sums = []
    for i in range(BASELINE_DAYS):
        days = _window_days(end - timedelta(days=size + i), size)
        if all(d in valid for d in days):
            sums.append(sum(series[d].n for d in days if d in series))
    return len(sums) >= MIN_BASELINE_POINTS and statistics.median(sums) >= MIN_VOLUME_MEDIAN


def detect(rows: Iterable[dict], valid_days: Set[date], as_of: date) -> List[Shift]:
    """Écarts marqués à la date `as_of` (dernier jour complet), tous couples évaluables, sans corroboration."""
    return detect_series(build_series(rows), valid_days, as_of)


def detect_series(all_series: Dict[Tuple[str, str], Dict[date, Day]], valid_days: Set[date], as_of: date) -> List[Shift]:
    """Même détection sur des séries déjà construites (`build_series`) : le rétro-essai l'appelle pour chaque jour sans
    reconstruire les séries à chaque fois."""
    shifts: List[Shift] = []
    for pair, series in all_series.items():
        if not _eligible(series, valid_days, as_of):
            continue
        for metric, cfg in METRICS.items():
            res = evaluate(series, valid_days, metric, as_of)
            if not res or not res['hit']:
                continue
            direction = cfg.get('direction') or ('ease' if res['z'] > 0 else 'tighten')
            onset = as_of
            for back in range(1, ONSET_LOOKBACK + 1):                       # dater le début : jours consécutifs en écart
                prev = evaluate(series, valid_days, metric, as_of - timedelta(days=back))
                if not prev or not prev['hit'] or (metric == 'tone' and (prev['z'] > 0) != (res['z'] > 0)):
                    break
                onset = as_of - timedelta(days=back)
            window = cfg['window']
            events = int(res.get('events') or sum(series[d].n for d in _window_days(as_of, window) if d in series))
            shifts.append(Shift(pair=pair, metric=metric, direction=direction, as_of=as_of, onset=onset, z=res['z'],
                                value=res['value'], baseline=res['baseline'], sigma=res['sigma'], window=window,
                                events_in_window=events))
    shifts.sort(key=lambda s: (-abs(s.z), s.pair, s.metric))
    return shifts


# ---------------------------------------------------------------------------------------------------------------
# Corroboration
# ---------------------------------------------------------------------------------------------------------------

def _relevant(shift: Shift, event: dict) -> bool:
    """Un événement corrobore un écart de même sens ; un écart neutre (volume) est corroboré par toute mesure notable."""
    if shift.direction == 'neutral':
        return event.get('stance') in ('tighten', 'ease') or int(event.get('severity') or 1) >= 3
    return event.get('stance') == shift.direction


def corroborate(shift: Shift, events_store, days: int = CORROBORATION_DAYS) -> Dict[str, List[dict]]:
    """Familles (hors GDELT) qui confirment l'écart : {famille: [événements]}."""
    since = shift.as_of - timedelta(days=days)
    a, b = shift.pair
    found: Dict[str, List[dict]] = {}
    for actor, target in ((a, b), (b, a)):
        for family, layers in (('measures', ['trade', 'sanction']), ('advisories', ['travel'])):
            rows = events_store.query(actor=actor, target=target, layers=layers, since=since, until=shift.as_of,
                                      limit=50)
            for r in rows:
                if r.get('source') in (SOURCE,) or not _relevant(shift, r):
                    continue
                found.setdefault(family, []).append({'id': r['id'], 'date': r['event_date'], 'actor': r['actor'],
                                                     'target': r['target'], 'title': r['title'],
                                                     'stance': r['stance'], 'severity': r['severity']})
    return found


# ---------------------------------------------------------------------------------------------------------------
# Événements
# ---------------------------------------------------------------------------------------------------------------

def _fr(x: float, digits: int = 1) -> str:
    return f'{x:.{digits}f}'.replace('.', ',')


def shift_summary(s: Shift) -> str:
    a, b = s.pair
    if s.metric == 'tone':
        measure = (f"Échelle de Goldstein moyenne sur {s.window} jours (jusqu'au {s.as_of.isoformat()}) : {_fr(s.value)} "
                   f"contre une médiane de {_fr(s.baseline)} sur l'historique (écart robuste z = {_fr(s.z)}).")
    else:
        measure = (f"Sur {s.window} jours (jusqu'au {s.as_of.isoformat()}) : {int(s.value)} contre une médiane de "
                   f"{_fr(s.baseline, 0)} par fenêtre de {s.window} jours sur l'historique (écart robuste, en logarithme, "
                   f"z = {_fr(s.z)}).")
    corro = ', '.join(f"{FAMILY_LABELS[f]} ({len(v)})" for f, v in sorted(s.families.items()))
    return (f"{a}–{b} : {s.label}. {measure} Corroboré par : {corro}. Lecture : bascule POSSIBLE, à confirmer ; un pic "
            f"d'événements dans la presse n'est pas un acte signé. Source : GDELT (presse indexée).")


def to_events(s: Shift) -> List[RelationEvent]:
    """Un événement par sens du couple (la bascule est symétrique ; le second porte `mirror`)."""
    severity = 3 if len(s.families) >= 2 or abs(s.z) >= 6 else 2
    a, b = s.pair
    out = []
    for actor, target, mirror in ((a, b, False), (b, a, True)):
        out.append(RelationEvent(
            source=SOURCE, source_id=f'{a}-{b}:{s.metric}:{s.direction}:{s.onset.isoformat()}',
            layer=LAYER_DIPLOMACY, kind='bilateral_shift', actor=actor, target=target, event_date=s.as_of,
            stance=s.direction, severity=severity, title=f'{a}–{b} : {s.label}', summary=shift_summary(s),
            payload={'pair': [a, b], 'symmetric': True, 'mirror': mirror, 'metric': s.metric, 'window_days': s.window,
                     'onset': s.onset.isoformat(), 'as_of': s.as_of.isoformat(), 'z': round(s.z, 2),
                     'value': round(s.value, 2), 'baseline_median': round(s.baseline, 2), 'sigma': round(s.sigma, 2),
                     'events_in_window': s.events_in_window, 'families': sorted(s.families),
                     'corroboration': s.families, 'baseline_days': BASELINE_DAYS, 'reading': 'bascule possible'}))
    return out


def last_valid_day(valid_days: Set[date], today: date) -> Optional[date]:
    """Dernier jour complet et bien couvert (jamais aujourd'hui, partiel), ou None si trop ancien."""
    past = [d for d in valid_days if d < today]
    if not past:
        return None
    last = max(past)
    return last if (today - last).days <= MAX_DATA_AGE_DAYS else None


def candidate_dict(s: Shift) -> dict:
    return {'pair': list(s.pair), 'metric': s.metric, 'direction': s.direction, 'as_of': s.as_of.isoformat(),
            'onset': s.onset.isoformat(), 'z': round(s.z, 2), 'value': round(s.value, 2),
            'baseline': round(s.baseline, 2), 'events_in_window': s.events_in_window,
            'families': sorted(s.families), 'corroborated': bool(s.families)}
