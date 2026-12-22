"""
Flask/modules/archive/war_channels_prospective.py
Grandes guerres et canaux mondiaux : test prospectif (protocole `archive/protocols/war_channels_prospective.md`, fixé le
15/11/2026 avant tout choc, décisions de l'auteur du même jour).

Trois populations de chocs, lues à part, à partir du 16/11/2026 00:00 UTC :
- 'ouverture' (W2a) : ouverture publique d'hostilités armées entre États (ou par une autorité de fait contrôlant un
  territoire), dont l'attaquant ou la cible est un État doté de l'arme nucléaire ou un grand producteur d'hydrocarbures ;
- 'approvisionnement' (W2b) : attaque armée d'une partie à un conflit armé contre une infrastructure d'approvisionnement
  énergétique d'un grand producteur ou contre un flux logistique d'un détroit des routes du LSI ; c'est l'infrastructure
  qui compte, pas les morts (remarque de l'auteur du 15/11/2026) ;
- 'entree_mesuree' (W2c) : un pays franchit le seuil de guerre des points chauds (1 000 morts de violence politique sur
  12 mois, ACLED) ; le choc est daté par la première histoire de conflit de l'Oracle dans ce pays, la mesure ne faisant
  que confirmer après coup (elle arrive 4 à 8 semaines après le choc).
Les deux premières viennent du registre (`registers/war_shocks.csv`), inscrit à la main au fil de l'eau par une revue
mensuelle exhaustive ; la troisième se calcule sur les données du serveur.

Lecture (W3) : la règle de l'étude par canaux (C4) sur les canaux de l'hypothèse (W1), quand au moins 10 chocs d'une
population ont leur fenêtre de 20 séances écoulée ; jamais avant. L'échantillon décisif est celui des 10 premiers chocs
écoulés, dans l'ordre chronologique ; les suivants sont publiés à part, hors règle (pas de relecture jusqu'à ce que ça
passe). Une ligne du registre qui ne remplit pas les critères est écartée avec sa raison, jamais comptée.
"""

import csv
import os
import random
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from Flask.modules.archive import conflict_channels_study as cc

START = datetime(2026, 11, 16, tzinfo=timezone.utc)      # premier instant prospectif (protocole fixé le 15/11/2026)
READING_MIN = 10                                          # chocs écoulés d'une population avant toute lecture (W3)
EPISODE_GAP_DAYS = 90                                     # même attaquant, même cible : un choc par épisode (W2d)
SAME_SHOCK_HOURS = 24                                     # actes de la même attaque dans les 24 h : un seul choc
SILENCE_DAYS = 28                                         # W2c : 20 séances sans histoire de conflit dans le pays

# États dotés de l'arme nucléaire : les cinq du TNP et l'Inde, le Pakistan, Israël, la Corée du Nord (SIPRI Yearbook)
NUCLEAR = frozenset({'US', 'RU', 'CN', 'FR', 'GB', 'IN', 'PK', 'IL', 'KP'})
# Grands producteurs d'hydrocarbures : au moins 2,5 % de la production mondiale de pétrole ou de gaz en 2024 (Our World in
# Data, energy-data, d'après l'Energy Institute Statistical Review ; téléchargé le 15/11/2026, même fichier que le
# connecteur `owid_energy`). Pétrole : US 18,9 %, RU 11,6, SA 11,2, CA 6,4, IR 5,2, IQ 4,7, CN 4,7, BR 4,0, AE 4,0,
# KW 2,9. Gaz : US 25,0 %, RU 15,3, IR 6,4, CN 6,0, CA 4,7, QA 4,4, AU 3,6, SA 2,9, NO 2,7.
PRODUCERS = frozenset({'US', 'RU', 'SA', 'CA', 'IR', 'IQ', 'CN', 'BR', 'AE', 'KW', 'QA', 'AU', 'NO'})
PRODUCERS_VINTAGE = 'OWID energy-data, année 2024'
# Détroits des routes du LSI (omega_zones.CHOKEPOINT_ZONES) ; Bab-el-Mandeb et le golfe d'Aden sont sur la route de Suez
STRAITS = frozenset({'Hormuz', 'Suez', 'Malacca', 'Bosphore', 'Panama'})

CRITERIA = {
    'ouverture': {'invasion', 'frappes', 'dirigeant', 'attaque_territoriale'},
    'approvisionnement': {'energie', 'flux'},
}
# Gaz naturel (décision de l'auteur du 15/11/2026, avant toute inscription : le gaz fait les engrais azotés, que le
# système surveille) : absent des canaux de l'étude par canaux, ajouté ici seulement. Le TTF européen fixe le prix du GNL
# que visent les attaques sur l'approvisionnement (Qatar, Ormuz) ; le Henry Hub américain, peu exporté, est publié hors
# règle. Clôtures : journée de New York, comme le Brent (cotations du NYMEX chez Yahoo).
GAS_CHANNELS = (('gaz_europe', 'TTF=F', 'Gaz naturel européen (TTF)', 1),
                ('gaz_us', 'NG=F', 'Gaz naturel américain (Henry Hub)', 1))
CLOSES = {**cc.CLOSES, 'TTF=F': cc.NEW_YORK_DAY, 'NG=F': cc.NEW_YORK_DAY}
# Canaux de l'hypothèse (W1) : ceux que les 15 guerres de l'étude ont fait naître, et le pétrole et le gaz européen pour
# une attaque sur l'approvisionnement (mécanisme de l'auteur) ; les autres canaux sont publiés, hors règle
HYPOTHESIS = {
    'ouverture': {'volatilite', 'defense', 'refuge_franc'},
    'approvisionnement': {'volatilite', 'defense', 'refuge_franc', 'petrole', 'gaz_europe'},
    'entree_mesuree': {'volatilite', 'defense', 'refuge_franc'},
}
POPULATIONS = tuple(HYPOTHESIS)

REGISTER_PATH = os.path.join(os.path.dirname(__file__), 'registers', 'war_shocks.csv')
REGISTER_FIELDS = ('population', 'instant_utc', 'fuseau', 'attaquant', 'cible', 'critere', 'detroit', 'libelle',
                   'sources', 'inscrit_le')


def _codes(text: str) -> Tuple[str, ...]:
    return tuple(c.strip().upper() for c in (text or '').replace(',', ' ').split() if c.strip())


def _instant(text: str, tz: str) -> datetime:
    """'AAAA-MM-JJ HH:MM' en UTC, ou 'AAAA-MM-JJ' (heure inconnue : minuit du jour local du lieu `tz`, règle de P4)."""
    text = (text or '').strip()
    if len(text) > 10:
        return datetime.fromisoformat(text.replace('T', ' ')[:16]).replace(tzinfo=timezone.utc)
    return datetime.combine(date.fromisoformat(text), time(0, 0), ZoneInfo(tz or 'UTC')).astimezone(timezone.utc)


def read_register(path: str = REGISTER_PATH) -> List[Dict]:
    if not os.path.exists(path):
        raise FileNotFoundError(path)              # registre absent : le dire, ne pas lire un registre vide
    with open(path, encoding='utf-8', newline='') as fh:
        return [dict(r) for r in csv.DictReader(fh, delimiter=';')]


def check_row(row: Dict) -> Tuple[Optional[cc.Shock], Optional[str]]:
    """(choc, None) si la ligne remplit les critères de W2a ou W2b, sinon (None, raison)."""
    population = (row.get('population') or '').strip()
    if population not in CRITERIA:
        return None, f'population inconnue : {population!r}'
    criterion = (row.get('critere') or '').strip()
    if criterion not in CRITERIA[population]:
        return None, f'critère inconnu pour {population} : {criterion!r}'
    attackers, targets = _codes(row.get('attaquant')), _codes(row.get('cible'))
    if not attackers:
        return None, 'attaquant non établi'          # règle 8 : une attribution absente n'est pas devinée
    try:
        instant = _instant(row.get('instant_utc'), (row.get('fuseau') or '').strip())
    except (ValueError, KeyError) as exc:
        return None, f'instant illisible : {exc}'
    if instant < START:
        return None, 'antérieur au protocole (échantillon qui a fait naître l\'hypothèse)'
    if not (row.get('sources') or '').strip() or not (row.get('inscrit_le') or '').strip():
        return None, 'sources ou date d\'inscription absentes'
    strait = (row.get('detroit') or '').strip()
    if population == 'ouverture':
        if not targets:
            return None, 'cible absente'
        if not (set(attackers) | set(targets)) & (NUCLEAR | PRODUCERS):
            return None, 'ni État doté de l\'arme nucléaire ni grand producteur parmi l\'attaquant et la cible'
    else:
        if strait and strait not in STRAITS:
            return None, f'détroit hors des routes du LSI : {strait!r}'
        if criterion == 'energie' and not set(targets) & PRODUCERS:
            return None, 'infrastructure énergétique hors des grands producteurs'
        if criterion == 'flux' and not strait:
            return None, 'flux logistique sans détroit des routes du LSI'
    label = (row.get('libelle') or '').strip() or f'{population} {instant:%Y-%m-%d}'
    parties = tuple(dict.fromkeys(attackers + targets))
    return cc.Shock(population, label, instant.date().isoformat(), instant, parties, False, False), None


def inscription_dates(rows: Iterable[Dict]) -> Dict[tuple, date]:
    """(population, instant) → date d'inscription, pour compter les inscriptions tardives (W2e)."""
    out = {}
    for row in rows:
        shock, _ = check_row(row)
        try:
            inscribed = date.fromisoformat((row.get('inscrit_le') or '').strip()[:10])
        except ValueError:
            continue
        if shock is not None:
            out[(shock.group, shock.instant)] = inscribed
    return out


def register_shocks(rows: Iterable[Dict]) -> Tuple[List[cc.Shock], List[Dict]]:
    """Chocs retenus du registre et lignes écartées (raison). Actes du même attaquant contre la même cible : un seul choc
    dans les 24 h (la même attaque), puis aucun nouveau choc avant 90 jours sans inscription (un épisode)."""
    kept, rejected = [], []
    last: Dict[tuple, datetime] = {}
    rows = list(rows)
    checked = [(check_row(r), r) for r in rows]
    for (shock, why), row in sorted(checked, key=lambda x: x[0][0].instant if x[0][0] else START):
        if shock is None:
            rejected.append({'ligne': row, 'raison': why})
            continue
        key = (shock.group, _codes(row.get('attaquant')), _codes(row.get('cible')) or ((row.get('detroit') or ''),))
        previous = last.get(key)
        if previous is not None and shock.instant - previous < timedelta(hours=SAME_SHOCK_HOURS):
            rejected.append({'ligne': row, 'raison': 'même attaque que le choc précédent (moins de 24 h)'})
            continue
        if previous is not None and shock.instant - previous < timedelta(days=EPISODE_GAP_DAYS):
            rejected.append({'ligne': row, 'raison': 'même épisode (moins de 90 jours après le choc précédent)'})
            last[key] = shock.instant
            continue
        last[key] = shock.instant
        kept.append(shock)
    return kept, rejected


# ── W2c : entrée en guerre mesurée ────────────────────────────────────────

def _months_back(ref: Tuple[int, int], n: int) -> List[Tuple[int, int]]:
    from Flask.modules.investo_meter.conflict_index import months_back
    return months_back(ref, n)


def _sum12(series: Dict, month: Tuple[int, int]) -> int:
    # Un mois sans ligne dans une série publiée est un zéro mesuré (ACLED publie les mois où il s'est passé quelque chose)
    return sum((series.get(k) or {}).get('fatalities', 0) or 0 for k in _months_back(month, 12))


def measured_war_entries(monthly: Dict[str, Dict], complete: Dict[str, Optional[Tuple[int, int]]],
                         stories: Sequence[Tuple[str, datetime]], war: int = 1000,
                         since: Tuple[int, int] = (2026, 11)) -> List[Dict]:
    """Entrées en guerre mesurées (W2c). `monthly[pays]` : {(année, mois): {'fatalities'}} (violence politique,
    ACLED) ; `complete[pays]` : dernier mois complet de la série (None : complétude inconnue, rien n'est lu) ;
    `stories` : (pays, instant UTC de création) des histoires de conflit de l'Oracle. Le pays franchit le seuil au mois M
    (12 mois jusqu'à M ≥ `war`, jusqu'à M-1 en deçà) ; le choc est la première histoire de conflit du pays créée en M-1 ou
    M après 28 jours sans histoire de conflit dans le pays ; sans elle, l'entrée est publiée « non datable », hors
    lecture. Une série qui ne couvre pas les 13 mois n'est pas lue."""
    by_country: Dict[str, List[datetime]] = {}
    for country, created in stories:
        by_country.setdefault(country, []).append(created)
    out = []
    for country, series in sorted(monthly.items()):
        last = complete.get(country)
        if not series or last is None:
            continue
        month = since
        while month <= last:
            previous, following = _months_back(month, 2)[0], _next(month)
            if min(series) > _months_back(month, 13)[0]:
                month = following
                continue
            now12, before12 = _sum12(series, month), _sum12(series, previous)
            if now12 >= war > before12:
                first = datetime(previous[0], previous[1], 1, tzinfo=timezone.utc)
                end = datetime(following[0], following[1], 1, tzinfo=timezone.utc)
                times = sorted(by_country.get(country, []))
                instant = next((t for t in times if first <= t < end and t >= START
                                and not any(t - timedelta(days=SILENCE_DAYS) <= u < t for u in times)), None)
                out.append({'country': country, 'month': f'{month[0]}-{month[1]:02d}', 'fatalities_12m': now12,
                            'previous_12m': before12, 'instant': instant,
                            'status': 'datée' if instant else 'non datable (aucune histoire de conflit après 28 jours '
                                                               'de silence en M-1 ou M)'})
            month = following
    return out


def _next(month: Tuple[int, int]) -> Tuple[int, int]:
    return (month[0] + (month[1] == 12), month[1] % 12 + 1)


def entry_shocks(entries: Sequence[Dict]) -> List[cc.Shock]:
    return [cc.Shock('entree_mesuree', f"Entrée en guerre mesurée : {e['country']} ({e['month']})",
                     e['instant'].date().isoformat(), e['instant'], (e['country'],), False, False)
            for e in entries if e.get('instant')]


# ── Lecture (W3) ──────────────────────────────────────────────────────────

class ProspectivePrices(cc.ChannelPrices):
    """Les prix de l'étude par canaux, et le gaz, chaque série datée par sa clôture propre (C2c)."""

    def instants(self, symbol: str) -> List[datetime]:
        if symbol not in self._instants:
            tz, hhmm = CLOSES[symbol]
            hh, mm = (int(x) for x in hhmm.split(':'))
            self._instants[symbol] = [datetime.combine(d, time(hh, mm), ZoneInfo(tz)).astimezone(timezone.utc)
                                      for d in self.days.get(symbol) or []]
        return self._instants[symbol]


def channels_of(shock: cc.Shock) -> List[Tuple[str, str, int]]:
    """Les canaux de l'étude par canaux (C3), puis le gaz."""
    return cc.channels_of(shock) + [(key, symbol, sign) for key, symbol, _label, sign in GAS_CHANNELS]


def measure(prices: cc.ChannelPrices, shocks: Sequence[cc.Shock]) -> List[Dict]:
    """Comme `conflict_channels_study.measure`, sur les canaux de ce test."""
    out = []
    for s in shocks:
        for key, symbol, sign in channels_of(s):
            base = prices.base(symbol, s.instant)
            windows = {}
            for k in cc.WINDOWS:
                value, why = prices.window(symbol, base, k)
                windows[k] = {'return': value, 'absent': why}
            out.append({'shock': s, 'channel': 'change_pays' if key.startswith('change_') else key, 'party':
                        key[len('change_'):] if key.startswith('change_') else None, 'symbol': symbol, 'sign': sign,
                        'base': base, 'windows': windows})
    return out


def load(store) -> ProspectivePrices:
    closes, errors = {}, {}
    for symbol in CLOSES:
        try:
            closes[symbol] = store.closes(cc.ARCHIVE_SOURCE, symbol)
        except Exception as exc:
            closes[symbol], errors[symbol] = [], f'{type(exc).__name__}: {exc}'[:200]
    return ProspectivePrices(closes, errors)


def _elapsed(prices: cc.ChannelPrices, shock: cc.Shock) -> bool:
    """La fenêtre de 20 séances est écoulée pour chaque canal de l'hypothèse dont la série existe."""
    for key, symbol, _sign in channels_of(shock):
        if key not in HYPOTHESIS[shock.group] or not prices.closes.get(symbol):
            continue
        value, why = prices.window(symbol, prices.base(symbol, shock.instant), max(cc.WINDOWS))
        if value is None and why == 'fenêtre au-delà de la dernière séance archivée':
            return False
    return True


def _late(prices: cc.ChannelPrices, shock: cc.Shock, inscribed: Optional[date]) -> Optional[bool]:
    """Inscrit après la clôture de la séance 5 du VIX ? None si la date d'inscription ou la séance manquent."""
    base = prices.base('^VIX', shock.instant)
    instants = prices.instants('^VIX')
    if inscribed is None or base is None or base + 5 >= len(instants):
        return None
    return inscribed > instants[base + 5].date()


def read(prices: cc.ChannelPrices, prospective: Sequence[cc.Shock], historical: Optional[Sequence[cc.Shock]] = None,
         now: Optional[datetime] = None, inscribed: Optional[Dict[tuple, date]] = None) -> Dict:
    """Un résultat par population : « en attente » (nombre de chocs, écoulés) tant que moins de 10 sont écoulés ; sinon
    la règle C4 sur les 10 premiers écoulés, canaux de l'hypothèse seuls sous la règle, les autres publiés hors règle.
    Pour les populations du registre, le nombre d'inscriptions postérieures à la séance 5 est publié."""
    inscribed = inscribed or {}
    historical = cc.shocks() if historical is None else list(historical)
    every = list(historical) + list(prospective)                  # le placebo s'écarte de tout choc connu
    out = {'protocol': 'war_channels_prospective.md (fixé le 15/11/2026)', 'start': START.isoformat(),
           'read_at': (now or datetime.now(timezone.utc)).isoformat()}
    for population in POPULATIONS:
        shocks = sorted((s for s in prospective if s.group == population), key=lambda s: s.instant)
        elapsed = [s for s in shocks if _elapsed(prices, s)]
        entry = {'shocks': len(shocks), 'elapsed': len(elapsed), 'hypothesis': sorted(HYPOTHESIS[population])}
        if population in CRITERIA:
            late = [_late(prices, s, inscribed.get((s.group, s.instant))) for s in shocks]
            entry['inscribed_after_session_5'] = sum(x is True for x in late)
            entry['inscription_unknown'] = sum(x is None for x in late)
        if len(elapsed) < READING_MIN:
            entry['status'] = 'en attente'
            out[population] = entry
            continue
        decisive = elapsed[:READING_MIN]
        rng = random.Random(cc.SEED)
        measures = measure(prices, decisive)
        found = cc.cells(prices, measures, every, population, rng)
        for cell in found:
            if cell['channel'] not in HYPOTHESIS[population]:
                cell['status'] = 'publié, hors règle'
                cell['null_support'] = None
        later = elapsed[READING_MIN:]
        entry.update({'status': 'lue', 'decisive': [s.label for s in decisive], 'cells': found,
                      'supported': sum(c.get('status') == 'soutenue' for c in found),
                      'expected_by_chance': round(sum(c['null_support'] for c in found
                                                      if c.get('null_support') is not None), 2),
                      'later_out_of_rule': [s.label for s in later]})
        out[population] = entry
    out['series_errors'] = {s: prices.reason(s) for s in CLOSES if prices.reason(s)}
    return out


# ── Sur le serveur ────────────────────────────────────────────────────────

def server_entries(now: Optional[datetime] = None) -> List[Dict]:
    """W2c sur les données du serveur : séries ACLED de l'indice de conflit (mêmes connecteurs que la tâche
    `precompute_conflict_index`) et histoires de conflit de la base de l'Oracle (horodatées en heure du serveur, UTC)."""
    import sqlite3
    from Flask.lib.omega_zones import countries_named
    from Flask.modules.geopolitical.signals_routes import _get_acled_hdx
    from Flask.modules.investo_meter.conflict_index import ACLED_NAMES, last_complete_month, months_back
    from Flask.oracle import oracle_db
    from Flask.security_governance.acled_hapi_connector import monthly_source
    now = now or datetime.utcnow()
    acled = monthly_source(_get_acled_hdx())
    monthly, complete = {}, {}
    for code, name in ACLED_NAMES.items():
        try:
            monthly[code] = acled.get_monthly_totals(name, 'political_violence')
        except Exception:
            continue                                   # série absente : le pays n'est pas lu
        versioned, dated = getattr(acled, 'data_version', None), getattr(acled, 'data_as_of', None)
        version = (versioned(name, 'political_violence') if callable(versioned) else None) or \
                  (dated(name, 'political_violence') if callable(dated) else None)
        complete[code] = last_complete_month(months_back((now.year, now.month), 2)[0], version)
    if not os.path.exists(oracle_db.DB_PATH):
        raise FileNotFoundError(oracle_db.DB_PATH)
    conn = sqlite3.connect(oracle_db.DB_PATH)
    try:
        rows = conn.execute("SELECT location, created_at FROM events WHERE type = 'conflict_escalation'").fetchall()
    finally:
        conn.close()
    stories = []
    for location, created in rows:
        try:
            at = datetime.fromisoformat(str(created)[:19]).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        for country in countries_named(location):
            stories.append((country, at))
    return measured_war_entries(monthly, complete, stories)


# Sur le serveur : python -m Flask.modules.archive.war_channels_prospective [fichier.json]
if __name__ == '__main__':
    import json
    import sys
    from Flask.modules.archive.store import PgArchiveStore
    rows = read_register()
    shocks, rejected = register_shocks(rows)
    try:
        entries = server_entries()
        entries_error = None
    except Exception as exc:
        entries, entries_error = [], f'{type(exc).__name__}: {exc}'[:300]
    result = read(load(PgArchiveStore()), shocks + entry_shocks(entries), inscribed=inscription_dates(rows))
    result.update({'register_rejected': rejected, 'entries': entries, 'entries_error': entries_error})
    path = sys.argv[1] if len(sys.argv) > 1 else 'war_channels_prospective.json'
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({'fichier': path, **{p: {k: result[p][k] for k in ('status', 'shocks', 'elapsed')}
                                          for p in POPULATIONS},
                      'lignes_ecartees': len(rejected), 'entrees_mesurees': len(entries),
                      'erreur_entrees': entries_error, 'series_errors': result['series_errors']},
                     ensure_ascii=False, indent=1, default=str))
