"""
Flask/modules/weak_signals/recorders.py
Enregistreurs : chacun lit une source du système et rend des observations quotidiennes `(mesure, sujet, jour, valeur, n)`.
Aucun ne modifie sa source. Les séries déjà conservées dans l'archive (`series_archive`) sont lues LÀ, pas dans Redis : elles
remontent à plusieurs semaines, donc la référence existe dès le premier passage.

Règles communes :
- une valeur non numérique ou non finie n'est jamais enregistrée (pas de 0 par défaut) ;
- un jour = un jour UTC ; plusieurs points le même jour = leur médiane, avec leur nombre ;
- la valeur du jour en cours est marquée `partial` : elle sera réécrite au fil de la journée ;
- un jour en cours qui n'a pas encore la moitié de son volume habituel (articles analysés pour une part de presse, relevés
  pour une médiane du jour) n'est pas enregistré : c'est un trou jusqu'à ce qu'il se remplisse (addendum 130).
"""

import json
import logging
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from Flask.lib import facteur_z
from Flask.modules.archive.runner import decode, parse_ts
from Flask.modules.weak_signals import registry, stats
from Flask.modules.weak_signals.store import Birth, Observation

logger = logging.getLogger(__name__)

BACKFILL_DAYS = 120
ARCHIVE_ROW_LIMIT = 20000
# Jour en cours (addendum 130) : il ne compte qu'une fois atteinte la moitié de son volume habituel (médiane des jours
# précédents). Relevés du 30/11/2026 : six secteurs à 0 % sur les quelques articles du jour commencé (00:12 UTC) ; trois
# événements de part de thème sur quatre, et 24 événements du transit AIS sur 55, ne tenaient pas sur la journée complète.
# Un jour incomplet n'est pas une mesure : c'est un trou jusqu'à ce qu'il se remplisse.
INCOMPLETE_DAY_FRACTION = 0.5


@dataclass
class Context:
    now: datetime
    archive: object = None                          # .rows(source, key, since=, limit=) : l'archive longue durée
    redis: object = None                            # client Redis (lecture directe)
    indicator_history: Optional[Callable] = None    # get_indicator_history(indicator, days, limit)
    relations: object = None                        # .act_counts(couches, until=) : actes d'État de `relation_events`
    media: object = None                            # .day_counts(), .theme_days() : corpus de presse (media_store)

    @property
    def today(self) -> date:
        return self.now.astimezone(timezone.utc).date()


def _num(value) -> Optional[float]:
    return float(value) if stats.finite([value]) else None


def _aggregate(points: Iterable[Tuple[str, str, date, float]], today: date, source: str,
               held: Optional[Dict[str, dict]] = None) -> List[Observation]:
    """Plusieurs points (mesure, sujet, jour, valeur) -> une observation par mesure, sujet et jour (médiane, n).
    Le jour en cours d'une série n'est pas enregistré tant qu'il a moins de la moitié des relevés de ses jours habituels
    (médiane des jours précédents) : la médiane des premiers relevés n'est pas celle de la journée (addendum 130). Les
    séries ainsi retenues vont dans `held` (relevés du jour, relevés habituels)."""
    groups: Dict[Tuple[str, str, date], List[float]] = defaultdict(list)
    for metric, subj, day, value in points:
        groups[(metric, subj, day)].append(value)
    past: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    for (metric, subj, day), values in groups.items():
        if day < today:
            past[(metric, subj)].append(len(values))
    out = []
    for (metric, subj, day), values in sorted(groups.items(), key=lambda kv: kv[0][2]):
        if day >= today and past.get((metric, subj)):
            usual = statistics.median(past[(metric, subj)])
            if len(values) < INCOMPLETE_DAY_FRACTION * usual:
                if held is not None:
                    held[f'{metric} {subj}'] = {'readings': len(values), 'usual': usual}
                continue                                    # jour en cours trop peu relevé : pas encore une mesure
        quality = {'source': source}
        if day >= today:
            quality['partial'] = True
        out.append(Observation(metric, subj, day, float(statistics.median(values)), len(values), quality))
    return out


# --- séries déjà archivées ---------------------------------------------------------------------------------------------------

def _simple(metric: str, subject: str, field: str):
    return lambda p: [(metric, subject, _num(p.get(field)))]


def _breadth(p):
    return [('mkt.breadth_sp_div', 'system:us-breadth', _num(p.get('sp_div'))),
            ('mkt.breadth_ndx_div', 'system:nasdaq-breadth', _num(p.get('ndx_div')))]


def _lsi(p):
    out = [('log.lsi_score', 'system:lsi', _num(p.get('score')))]
    components = p.get('components')
    if isinstance(components, dict):
        out += [('log.lsi_component', registry.subject('system', f'lsi-{name}'), _num(v)) for name, v in components.items()]
    return out


# Un changement de méthode coupe la série (addendum 67 ; masques contrôlés, Q24 du 10/12/2026) : chaque méthode a sa
# propre mesure ; les relevés sans méthode restent sous la plus ancienne
_PORT_METRICS = {'postes_reels': 'log.port_berth_occupancy', 'postes_reels_controles': 'log.port_berths_checked'}


def _ports(p):
    metric = _PORT_METRICS.get(p.get('method'), 'log.port_activity')
    out = [(metric, 'system:ports-global', _num(p.get('global_index')))]
    regional = p.get('regional')
    if isinstance(regional, dict):
        out += [(metric, registry.subject('system', f'ports-{name}'), _num(v)) for name, v in regional.items()]
    return out


def _transit(p):
    passages = p.get('passages')
    if not isinstance(passages, dict):
        return []
    # Schéma 3 (navires marchands seuls, addendum 68) : sa propre mesure, l'ancienne garde les relevés antérieurs
    metric = 'log.ais_transit_merchant' if p.get('schema') == 3 else 'log.ais_transit'
    return [(metric, registry.subject('zone', name), _num(v)) for name, v in passages.items()]


ARCHIVE_SERIES: Tuple[Tuple[str, Callable], ...] = (
    ('economic:breadth:history', _breadth),
    ('economic:logistics_stress:history', _lsi),
    ('port:occupancy:history', _ports),
    ('lsi:transit:history', _transit),
    ('economic:cascade_index:history', _simple('mkt.cascade_index', 'system:cascade', 'score')),
    ('economic:carry_trade:history', _simple('mkt.carry_trade_index', 'system:carry-trade', 'score')),
    ('economic:correlations:history', _simple('mkt.correlation_regime', 'system:correlations', 'score')),
    ('economic:market_regime:history', _simple('mkt.regime_score', 'system:market-regime', 'composite_score')),
    ('economic:bond_equity_divergence:history', _simple('mkt.bond_equity_divergence', 'system:bond-equity', 'score')),
    ('economic:refuge_flow:history', _simple('mkt.refuge_flow_index', 'system:refuge-flow', 'score')),
    ('economic:concentration:history', _simple('mkt.concentration_index', 'system:concentration', 'score')),
)


def collect_archive(ctx: Context) -> Tuple[List[Observation], dict]:
    """Observations tirées de l'archive longue durée. Rend (observations, compte rendu par clé)."""
    since = ctx.now - timedelta(days=BACKFILL_DAYS)
    points: List[Tuple[str, str, date, float]] = []
    report: Dict[str, dict] = {}
    for key, extract in ARCHIVE_SERIES:
        info = report[key] = {'rows': 0, 'points': 0, 'skipped': 0, 'error': None}
        try:
            rows = ctx.archive.rows('redis', key, since=since, limit=ARCHIVE_ROW_LIMIT)
            for row in rows:
                info['rows'] += 1
                day = row['ts'].astimezone(timezone.utc).date()
                value = row['value'] if isinstance(row['value'], dict) else json.loads(row['value'])
                for metric, subj, number in extract(value):
                    if number is None:
                        info['skipped'] += 1
                        continue
                    points.append((metric, subj, day, number))
                    info['points'] += 1
        except Exception as exc:
            info['error'] = f'{type(exc).__name__}: {exc}'[:200]
            logger.warning('[SIGNAUX] archive %s : %s', key, exc)
    held: Dict[str, dict] = {}
    return _aggregate(points, ctx.today, 'archive', held), {'keys': report, 'today_incomplete': held}


# --- sources lues directement ------------------------------------------------------------------------------------------------

def collect_facteur_z(ctx: Context) -> Tuple[List[Observation], dict]:
    """Facteur Z global : table `indicator_timeseries` (PostgreSQL, permanente), une valeur toutes les 6 heures."""
    history = ctx.indicator_history('facteur_z', BACKFILL_DAYS, 2000) if ctx.indicator_history else []
    days: Dict[date, List[Tuple[datetime, float]]] = defaultdict(list)
    skipped = 0
    for row in history:
        stamp = parse_ts(row.get('recorded_at'), ctx.now)
        score = _num((row.get('value') or {}).get('score'))
        if stamp is None or score is None:
            skipped += 1
            continue
        days[stamp[0].date()].append((stamp[0], score))
    out = []
    for day, values in sorted(days.items()):
        last = max(values)[1]                                               # dernière valeur du jour
        quality = {'source': 'indicator_timeseries'}
        if day >= ctx.today:
            quality['partial'] = True
        out.append(Observation('soc.fz_global', 'system:media-social-gap', day, last, len(values), quality))
    return out, {'rows': len(history), 'days': len(out), 'skipped': skipped}


def collect_investo_sectors(ctx: Context) -> Tuple[List[Observation], dict]:
    """Facteur Z sectoriel signé d'Investo (réseaux moins presse). La source ne garde aucun historique : la série se constitue
    ici, une valeur par secteur et par jour (la dernière lue)."""
    raw = ctx.redis.get(facteur_z.FZ_KEY) if ctx.redis is not None else None
    if raw is None:
        return [], {'sectors': 0, 'absent': True}
    items = decode(raw)
    measured = facteur_z.sectors(items)                     # lecteur unique du Facteur Z (S3b)
    out = []
    for ident, item in measured.items():
        volumes = [v for v in (item['rss_n'], item['social_n']) if isinstance(v, (int, float))]
        out.append(Observation('soc.fz_sector', registry.subject('sector', str(ident)), ctx.today, item['z'],
                               int(min(volumes)) if volumes else 1,
                               {'source': facteur_z.FZ_KEY, 'partial': True, 'rss_n': item['rss_n'],
                                'social_n': item['social_n']}))
    skipped = (len(items) if isinstance(items, list) else 0) - len(out)
    return out, {'sectors': len(out), 'skipped': skipped, 'absent': False}


# --- nœuds OMEGA -------------------------------------------------------------------------------------------------------------

UNSTABLE_PREFIXES = ('media_',)           # identifiants par position : instables d'un balayage à l'autre


def node_is_stable(node_id: str) -> bool:
    return not str(node_id).startswith(UNSTABLE_PREFIXES)


def collect_omega_births(ctx: Context, store) -> Tuple[List[Observation], dict]:
    """Enregistre la première apparition de chaque nœud du graphe OMEGA, puis rend le nombre de nouveaux nœuds par jour.
    Le premier passage ne fait qu'AMORCER la table (tous les nœuds existants y entrent, marqués `seed`) : ils ne sont pas des
    naissances. Les jours sans naissance valent 0 à partir du jour de l'amorçage."""
    raw = ctx.redis.get('omega:network_graph') if ctx.redis is not None else None
    if raw is None:
        return [], {'graph': False, 'new': 0}
    nodes = decode(raw).get('nodes', [])
    first_pass = not store.has_births()
    known = store.known_node_ids()
    fresh = [Birth(str(n['id']), str(n.get('label') or ''), str(n.get('type') or ''), str(n.get('domain') or ''),
                   ctx.now.astimezone(timezone.utc), first_pass, node_is_stable(n['id']))
             for n in nodes if isinstance(n, dict) and n.get('id') and str(n['id']) not in known]
    added = store.insert_births(fresh)
    start = store.first_birth_day()
    if start is None:
        return [], {'graph': True, 'new': added, 'seeded': first_pass}
    window_start = max(start, ctx.today - timedelta(days=BACKFILL_DAYS))
    by_day = store.births_by_day(window_start)
    out = []
    day = window_start
    while day <= ctx.today:
        born = by_day.get(day, [])
        stable = [b for b in born if b.stable]
        types: Dict[str, int] = defaultdict(int)
        for b in stable:
            types[b.type] += 1
        quality = {'source': 'omega_node_births', 'labels': [b.label or b.node_id for b in stable][:25], 'types': dict(types),
                   'unstable': len(born) - len(stable)}
        if day >= ctx.today:
            quality['partial'] = True
        out.append(Observation('sys.omega_new_nodes', 'system:omega', day, float(len(stable)), 1, quality))
        day += timedelta(days=1)
    return out, {'graph': True, 'new': added, 'seeded': first_pass, 'days': len(out)}


# --- rythme des mesures d'État (REL-4) ---------------------------------------------------------------------------------------

MEASURE_LAYERS = ('sanction', 'trade')
MEASURE_SOURCE = 'relation_events'


def business_day(day: date) -> date:
    """Jour ouvré qui porte un acte daté `day` : un samedi ou un dimanche est compté le lundi suivant."""
    return day + timedelta(days=7 - day.weekday()) if day.weekday() >= 5 else day


def _day_of(value) -> date:
    """Jour d'une ligne du stockage : chaîne ISO (PostgreSQL, mémoire) ou objet `date`."""
    return date.fromisoformat(str(value)[:10])


def collect_measure_rhythm(ctx: Context) -> Tuple[List[Observation], dict]:
    """Nombre d'ACTES d'État distincts par jour ouvré et par couche (`sanction`, `trade`), toutes sources de mesures.

    - un texte officiel qui vise plusieurs pays est un seul acte (la table en garde une ligne par cible) ;
    - la série ne compte que les jours ouvrés (les publications officielles n'ont pas lieu le week-end) : un acte daté d'un
      samedi ou d'un dimanche est compté le lundi, sinon chaque lundi serait un pic et chaque week-end un creux ;
    - la série COMMENCE le jour où la dernière source de la couche a produit son premier acte : avant, le niveau est celui des
      seules sources déjà en place, et la référence de 28 jours mélangerait deux niveaux ;
    - un jour ouvré sans acte vaut 0 (c'est un relevé : la série existe dès le début) ; les actes datés d'un jour à venir
      attendent ce jour ; la valeur du jour en cours est marquée `partial`.
    Ne modifie pas `relation_events`."""
    if ctx.relations is None:
        return [], {'absent': True}
    rows = ctx.relations.act_counts(MEASURE_LAYERS, until=ctx.today)
    by_layer: Dict[str, List[dict]] = defaultdict(list)
    for row in rows:
        by_layer[row['layer']].append(row)
    out: List[Observation] = []
    info: Dict[str, dict] = {}
    for layer in MEASURE_LAYERS:
        acts = by_layer.get(layer, [])
        if not acts:
            info[layer] = {'acts': 0, 'days': 0, 'start': None, 'sources': []}
            continue
        first: Dict[str, date] = {}
        for row in acts:
            day = _day_of(row['day'])
            first[row['source']] = min(first.get(row['source'], day), day)
        begin = max(business_day(max(first.values())), ctx.today - timedelta(days=BACKFILL_DAYS))
        per_day: Dict[date, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
        rolled: Dict[date, int] = defaultdict(int)
        for row in acts:                                    # les jours hors de [début, aujourd'hui] ne sont jamais relus plus bas
            day = _day_of(row['day'])
            counted = business_day(day)
            per_day[counted][row['source']] += int(row['n'])
            if counted != day:
                rolled[counted] += int(row['n'])
        subj = registry.subject('system', f'measures-{layer}')
        day, total = begin, 0
        before = len(out)
        while day <= ctx.today:
            if day.weekday() < 5:
                sources = per_day.get(day, {})
                quality = {'source': MEASURE_SOURCE, 'by_source': dict(sorted(sources.items())), 'weekend_acts': rolled.get(day, 0)}
                if day >= ctx.today:
                    quality['partial'] = True
                value = sum(sources.values())
                total += value
                out.append(Observation('rel.measures_rhythm', subj, day, float(value), 1, quality))
            day += timedelta(days=1)
        info[layer] = {'acts': total, 'days': len(out) - before, 'start': begin.isoformat(), 'sources': sorted(first)}
    return out, info


# --- médias : ton et part des thèmes (MED-1, MED-2) --------------------------------------------------------------------------

MEDIA_RECENT_DAYS = 60                  # fenêtre relue à chaque passage (les jours plus anciens restent enregistrés tels quels)
COVERAGE_MIN_SHARE = 0.01               # un jour est « couvert » si au moins 1 % de ses articles portent un thème (0,2 % avant la
                                        # mise en service de l'étiquetage le 19 août 2026, 3,7 % ou plus ensuite : relevé 26.8)
MIN_TONE_ARTICLES = 10                  # en dessous, le ton d'une fenêtre n'est pas enregistré (un article déplacerait trop la valeur)

# Fenêtre (en jours) de chaque thème, fixée sur le relevé de 60 jours du 8 octobre (26.8) : plus de 10 analyses par jour = mesure
# quotidienne ; de 4 à 10 = fenêtre glissante de 3 jours ; moins (rare_earth, 1,5 par jour) = pas de mesure. La liste est EXPLICITE :
# une série ne change pas de définition au gré des volumes ; un thème nouveau est signalé (`unlisted`) mais jamais mesuré en silence.
THEME_WINDOWS = {
    'tensions_USA': 1,          # 208 analyses par jour
    'china': 1,                 # 83
    'conflict_security': 1,     # 56
    'Middle-East': 1,           # 50
    'climate_risk': 1,          # 14
    'nuclear': 1,               # 14
    'trade_war': 1,             # 12
    'cyber_info': 1,            # 11
    'sent_EUROPE': 3,           # 9
    'migration': 3,             # 8
    'energy_transition': 3,     # 7
    'semiconductor': 3,         # 5
    'food_water': 3,            # 4
}
EXCLUDED_THEMES = frozenset({'rare_earth'})


def _incomplete_today(days: Dict[date, dict], today: date) -> Optional[dict]:
    """Le jour en cours a-t-il moins de la moitié des articles analysés d'un jour habituel ? Rend son compte et la
    médiane, ou None (jour assez rempli, ou aucun jour précédent pour en juger)."""
    past = [r['total'] for d, r in days.items() if d < today and r['total'] > 0]
    current = days.get(today)
    if not past or current is None:
        return None
    usual = statistics.median(past)
    if current['total'] < INCOMPLETE_DAY_FRACTION * usual:
        return {'total': current['total'], 'usual': usual}
    return None


def collect_media_themes(ctx: Context) -> Tuple[List[Observation], dict]:
    """Deux séries par thème, sur les seuls articles analysés par `roberta_multilingual` :

    - `med.theme_share` : part du thème dans les articles analysés de la fenêtre, en %. Une part, pas un compte : le volume de presse
      baisse le week-end (environ 35 %) et a baissé de 28 % en septembre, ce qui n'est pas un changement de sujet ;
    - `med.tone` : ton S = part d'articles positifs moins part d'articles négatifs (classes d'origine), si la fenêtre compte au moins
      MIN_TONE_ARTICLES articles.

    Une fenêtre qui touche un jour NON COUVERT par l'étiquetage des thèmes n'est pas enregistrée : le trou reste un trou, il n'est jamais
    comblé ni compté comme zéro. La série d'un thème commence le premier jour couvert. Ne modifie ni `articles` ni `theme_analyses`."""
    if ctx.media is None:
        return [], {'absent': True}
    since = ctx.today - timedelta(days=MEDIA_RECENT_DAYS)
    days: Dict[date, dict] = {_day_of(r['day']): r for r in ctx.media.day_counts(since, ctx.today)}
    covered = {d for d, r in days.items() if r['total'] > 0 and r['tagged'] / r['total'] >= COVERAGE_MIN_SHARE}
    incomplete = _incomplete_today(days, ctx.today)
    if incomplete:
        covered.discard(ctx.today)                            # jour en cours trop peu rempli : pas encore une mesure
    by_theme: Dict[str, Dict[date, dict]] = defaultdict(dict)
    for row in ctx.media.theme_days(since, ctx.today):
        by_theme[row['theme']][_day_of(row['day'])] = row
    start = min(covered) if covered else None
    info: dict = {'days': len(days), 'covered_days': len(covered), 'start': start.isoformat() if start else None,
                  'gaps': sorted(d.isoformat() for d in set(days) - covered if start and d > start),
                  'unlisted': sorted(t for t in by_theme if t not in THEME_WINDOWS and t not in EXCLUDED_THEMES),
                  'absent': [], 'themes': {}, 'today_incomplete': incomplete}
    out: List[Observation] = []
    for theme, width in THEME_WINDOWS.items():
        rows = by_theme.get(theme)
        if not rows or start is None:
            info['absent'].append(theme)                      # aucun article étiqueté de ce thème : pas de série de zéros inventée
            continue
        subj = registry.subject('theme', theme)
        shares = tones = 0
        day = start
        while day <= ctx.today:
            window = [day - timedelta(days=i) for i in range(width)]
            if all(d in covered for d in window):
                total = sum(days[d]['total'] for d in window)
                n = sum(rows[d]['n'] for d in window if d in rows)
                quality = {'source': 'articles', 'articles': n, 'total': total, 'window_days': width, 'feeds': days[day]['feeds']}
                if day >= ctx.today:
                    quality['partial'] = True
                out.append(Observation('med.theme_share', subj, day, 100.0 * n / total, total, quality))
                shares += 1
                rated = sum(rows[d]['rated'] for d in window if d in rows)
                if rated >= MIN_TONE_ARTICLES:
                    pos, neg = (sum(rows[d][k] for d in window if d in rows) for k in ('pos', 'neg'))
                    out.append(Observation('med.tone', subj, day, (pos - neg) / rated, rated,
                                           dict(quality, positive=pos, negative=neg, rated=rated)))
                    tones += 1
            day += timedelta(days=1)
        info['themes'][theme] = {'window': width, 'share_days': shares, 'tone_days': tones}
    return out, info


# --- médias : part des secteurs de l'Investo-Meter (addendum 128) --------------------------------------------------------------

# Fenêtre (en jours) de chaque secteur, fixée sur le relevé du serveur (commande_volume_secteurs.sh), avec la règle des thèmes
# (26.8) : plus de 10 articles par jour, mesure quotidienne ; de 4 à 10, fenêtre glissante de 3 jours ; moins, pas de mesure. La
# liste est EXPLICITE : un secteur absent n'est pas mesuré (`unlisted`), et une série ne change pas de définition au gré des
# volumes.
# Relevé du 29/11/2026 (60 jours, du 30/09 au 28/11/2026, médiane de 6 946 articles analysés par jour ; articles du
# secteur par jour, médiane et moyenne) :
SECTOR_WINDOWS: Dict[str, int] = {
    'energy': 1,                # médiane 104,5, moyenne 110,5
    'defense': 1,               # 101, 106,5
    'tech': 1,                  # 62, 62,6
    'health': 1,                # 59, 62,9
    'metals': 1,                # 24, 26,1
    'agri': 1,                  # 22,5, 24
    'semi': 1,                  # 19, 44,3 (de 1 à 222 : l'écart robuste n'est pas déformé par les pics)
    'rare': 3,                  # 6,5, 7,2
}


def collect_media_sectors(ctx: Context) -> Tuple[List[Observation], dict]:
    """`med.sector_share` : part des articles analysés par `roberta_multilingual` dont le titre porte un mot-clé du secteur
    (table du Facteur Z, `press.SECTOR_KEYWORDS`), sur la fenêtre du secteur, en %. Un jour sans article analysé n'est pas
    couvert : la fenêtre qui le touche n'est pas enregistrée (jamais comblée ni comptée comme zéro) ; un jour couvert sans
    article du secteur vaut 0, c'est une mesure. Ne modifie pas `articles`."""
    if ctx.media is None:
        return [], {'absent': True}
    from Flask.modules.investo_meter.press import SECTOR_KEYWORDS
    since = ctx.today - timedelta(days=MEDIA_RECENT_DAYS)
    days: Dict[date, dict] = {_day_of(r['day']): r for r in ctx.media.day_counts(since, ctx.today)}
    covered = {d for d, r in days.items() if r['total'] > 0}
    incomplete = _incomplete_today(days, ctx.today)
    if incomplete:
        covered.discard(ctx.today)                            # jour en cours trop peu rempli : pas encore une mesure
    listed = {k: v for k, v in SECTOR_KEYWORDS.items() if k in SECTOR_WINDOWS}
    by_sector: Dict[str, Dict[date, int]] = defaultdict(dict)
    for row in ctx.media.keyword_days(since, ctx.today, listed):
        by_sector[row['group']][_day_of(row['day'])] = int(row['n'])
    start = min(covered) if covered else None
    info: dict = {'days': len(days), 'covered_days': len(covered), 'start': start.isoformat() if start else None,
                  'unlisted': sorted(k for k in SECTOR_KEYWORDS if k not in SECTOR_WINDOWS), 'sectors': {},
                  'today_incomplete': incomplete}
    out: List[Observation] = []
    for sector, width in SECTOR_WINDOWS.items():
        if sector not in SECTOR_KEYWORDS or start is None:
            continue
        subj = registry.subject('sector', sector)
        counts = by_sector.get(sector, {})
        shares = 0
        day = start
        while day <= ctx.today:
            window = [day - timedelta(days=i) for i in range(width)]
            if all(d in covered for d in window):
                total = sum(days[d]['total'] for d in window)
                n = sum(counts.get(d, 0) for d in window)            # jour couvert sans article du secteur : 0 mesuré
                quality = {'source': 'articles', 'articles': n, 'total': total, 'window_days': width}
                if day >= ctx.today:
                    quality['partial'] = True
                out.append(Observation('med.sector_share', subj, day, 100.0 * n / total, total, quality))
                shares += 1
            day += timedelta(days=1)
        info['sectors'][sector] = {'window': width, 'share_days': shares}
    return out, info
