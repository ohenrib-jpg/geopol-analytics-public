"""
Flask/modules/game_theory/travel_advisory_connector.py
Avis aux voyageurs officiels : collecte, normalisation, consensus, instantané quotidien et changements.

Neuf émetteurs. Cinq « de base » (lot 6a), tous par une API officielle :
- US : cadataapi.state.gov (JSON). Les codes de pays y sont FIPS, pas ISO : rattachement par le nom (advisory_geo.py).
- CA : data.international.gc.ca (JSON, ISO alpha-2).
- GB : API de contenu de gov.uk (une requête par pays, `alert_status`, pays entier ou partie).
- DE : Auswärtiges Amt, données ouvertes (JSON, ISO alpha-2).
- NL : Nederland Wereldwijd, données ouvertes (JSON, ISO alpha-3 ; le niveau est la couleur écrite dans le texte).
Quatre « étendus » (lot 6b-3, advisory_ext.py), de couverture différente (voir `COVERAGE`) :
- NZ : SafeTravel (page des destinations, JSON incorporé, cinq niveaux, ISO alpha-2) — couverture complète ;
- JP : liste des informations de danger du ministère japonais (niveaux 1 à 4 par zone) — couverture complète ;
- CN : rappels de sécurité du ministère chinois, AUCUN niveau publié : niveau déduit de la formule, rappels datés ;
- FR : onglet « Sécurité » des fiches françaises, texte libre : seul le rouge se lit de façon fiable.
Le « groupe UE » est une vue, pas un émetteur : les États membres qui publient un flux lisible par machine (DE, NL).

Échelle commune 1 à 4 (1 précautions normales, 2 vigilance accrue, 3 déconseillé sauf raison impérative, 4 ne pas voyager).
Chaque émetteur donne un niveau **national** ; une consigne limitée à une partie du pays est portée à part (`partial`,
`regional_level`) et ne change pas le niveau national.

Un pays reçoit, calculés sur les cinq émetteurs de BASE (le calibrage d'Omega, d'Investo et de la théorie des jeux, fait
au lot 6a, ne bouge pas : les nouveaux émetteurs ne le modifient pas en silence) :
- `risk_level`      : le maximum des émetteurs (lu par la théorie des jeux, sens inchangé) ;
- `consensus_level` : le deuxième niveau le plus haut, donc celui qu'au moins deux émetteurs atteignent (lu par Omega
                      et Investo : un seul émetteur à 4 ne suffit plus à fixer le risque d'un pays) ;
- `issuers`         : le détail par émetteur, TOUS émetteurs (niveau, partiel, date de mise à jour).
et, à part, `extended` : les mêmes mesures sur tous les émetteurs (`risk_level`, `consensus_level`, `n_issuers`), pour décider
plus tard, chiffres en main, de remplacer la base du consensus.
"""

import html as _html
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import requests

from Flask.modules.game_theory import advisory_ext
from Flask.modules.game_theory.advisory_common import (COVERAGE_EVENTS, COVERAGE_FULL, COVERAGE_RED_ONLY, VALID_ISO2,
                                                       entry as _entry, isos as _isos, merge as _merge)
from Flask.modules.game_theory.advisory_geo import ISO3_TO_ISO2, UK_SLUG_TO_ISO2, us_name_to_iso2
from Flask.modules.game_theory.advisory_geo_ext import FR_NAME_TO_ISO2, fr_slug

logger = logging.getLogger(__name__)

CORE_ISSUERS = ('US', 'CA', 'GB', 'DE', 'NL')          # lot 6a : base du calibrage d'Omega, d'Investo et de la théorie des jeux
EXTENDED_ISSUERS = ('JP', 'NZ', 'CN', 'FR')              # lot 6b-3
ISSUERS = CORE_ISSUERS + EXTENDED_ISSUERS
EU_MEMBERS = ('DE', 'NL')
# Ce que dit l'absence d'un pays chez l'émetteur (voir advisory_common)
COVERAGE = {'US': COVERAGE_FULL, 'CA': COVERAGE_FULL, 'GB': COVERAGE_FULL, 'DE': COVERAGE_FULL, 'NL': COVERAGE_FULL,
            'JP': COVERAGE_FULL, 'NZ': COVERAGE_FULL, 'CN': COVERAGE_EVENTS, 'FR': COVERAGE_RED_ONLY}

# Sous ce nombre de pays, une réponse est tenue pour une panne (page tronquée, format changé) et non pour un relevé.
MIN_COUNTRIES = {'US': 150, 'CA': 150, 'GB': 150, 'DE': 120, 'NL': 150, 'JP': 150, 'NZ': 150, 'CN': 0, 'FR': 0}
STALE_DAYS = 3            # un émetteur en panne garde ses derniers niveaux jusqu'à 3 jours, marqués périmés
REQUEST_TIMEOUT = 30
HEADERS = {'User-Agent': 'GeopolAnalytics/1.0 (+https://geopolanalytics.fr)', 'Accept': 'application/json'}

US_URL = 'https://cadataapi.state.gov/api/TravelAdvisories'
CA_URL = 'https://data.international.gc.ca/travel-voyage/index-alpha-eng.json'
UK_INDEX_URL = 'https://www.gov.uk/api/content/foreign-travel-advice'
UK_PAGE_URL = UK_INDEX_URL + '/{slug}'
DE_URL = 'https://www.auswaertiges-amt.de/opendata/travelwarning'
NZ_URL = 'https://www.safetravel.govt.nz/destinations'
JP_URL = 'https://www.anzen.mofa.go.jp/kiken_list.html'
CN_URL = 'https://cs.mfa.gov.cn/gyls/lsgz/lsyj/'
FR_URL = 'https://www.diplomatie.gouv.fr/fr/information-par-pays/{slug}/conseils-aux-voyageurs-securite'
FR_HOME_URL = 'https://www.diplomatie.gouv.fr/fr/conseils-aux-voyageurs'
NL_URL = 'https://opendata.nederlandwereldwijd.nl/v2/sources/nederlandwereldwijd/infotypes/traveladvice?output=json&offset={offset}'

KEY_LATEST = 'travel:advisories:latest'
KEY_ISSUERS = 'travel:advisories:issuers'
KEY_STATUS = 'travel:advisories:status'
KEY_CHANGES = 'travel:advisories:changes'
KEY_SNAPSHOT = 'travel:advisories:snapshot'
HISTORY_NAME = 'travel_advisories'
TTL_LATEST = 90000                 # 25 h : un relevé manqué ne vide pas la clé avant le suivant
TTL_ISSUERS = 5 * 86400
CHANGE_WINDOWS = (7, 30)
MAX_EVENTS = 300


UK_WHOLE = {'avoid_all_travel_to_whole_country': 4, 'avoid_all_but_essential_travel_to_whole_country': 3}
UK_PARTS = {'avoid_all_travel_to_parts': 4, 'avoid_all_but_essential_travel_to_parts': 3}
NL_COLORS = {'groen': 1, 'geel': 2, 'oranje': 3, 'rood': 4}
_NL_COLOR_RE = re.compile(r'kleurcode(?: van het reisadvies)?(?: voor [^.]{0,60}?)? (?:is|geldt)? ?(groen|geel|oranje|rood)')


# ---------------------------------------------------------------------------
# Normalisation : une fonction par émetteur, sans réseau (testables hors ligne)
# ---------------------------------------------------------------------------

def parse_us(data) -> Tuple[Dict[str, dict], List[str]]:
    """Avis américains : « Pays - Level N: … ». Le code `Category` est du FIPS : on s'appuie sur le nom."""
    out, unmapped = {}, []
    for item in data or []:
        title = str(item.get('Title') or '')
        match = re.search(r'Level\s*(\d)', title)
        if not match or not 1 <= int(match.group(1)) <= 4:
            continue
        name = re.split(r'\s+[-–]\s+Level', title)[0].strip()
        iso = us_name_to_iso2(name)
        if not iso:
            unmapped.append(name)
            continue
        for code in _isos(iso):
            _merge(out, code, _entry(match.group(1), updated=item.get('Updated')))
    return out, unmapped


def parse_ca(data) -> Tuple[Dict[str, dict], List[str]]:
    """Avis canadiens : `advisory-state` 0 à 3 (0 = précautions normales), plus un indicateur de consigne régionale."""
    out, unmapped = {}, []
    for key, item in ((data or {}).get('data') or {}).items():
        code = str(item.get('country-iso') or key)
        state = item.get('advisory-state')
        if code not in VALID_ISO2:
            unmapped.append(f"{item.get('country-eng') or key} ({code})")   # Açores « PT-20 », Canaries « IC »
            continue
        if state not in (0, 1, 2, 3):
            continue
        updated = (item.get('date-published') or {}).get('date')
        _merge(out, code, _entry(state + 1, partial=bool(item.get('has-regional-advisory')), updated=updated))
    return out, unmapped


def parse_uk(pages: Dict[str, dict]) -> Tuple[Dict[str, dict], List[str]]:
    """Avis britanniques : `alert_status` dit si la consigne vaut pour le pays entier ou pour une partie seulement."""
    out, unmapped = {}, []
    for slug, page in pages.items():
        iso = UK_SLUG_TO_ISO2.get(slug)
        if not iso:
            unmapped.append(slug)
            continue
        status = set((page.get('details') or {}).get('alert_status') or [])
        whole = max([UK_WHOLE[s] for s in status if s in UK_WHOLE], default=1)
        parts = max([UK_PARTS[s] for s in status if s in UK_PARTS], default=None)
        for code in _isos(iso):
            _merge(out, code, _entry(whole, partial=parts is not None, regional_level=parts,
                                     updated=page.get('public_updated_at')))
    return out, unmapped


def parse_de(data) -> Tuple[Dict[str, dict], List[str]]:
    """Avis allemands : Reisewarnung = 4, Sicherheitshinweis = 2 ; les variantes « Teil… » ne visent qu'une partie."""
    out, unmapped = {}, []
    response = (data or {}).get('response') or {}
    for content_id in response.get('contentList') or []:
        item = response.get(str(content_id)) or {}
        code = str(item.get('countryCode') or '')
        if code not in VALID_ISO2:
            unmapped.append(str(item.get('countryName') or content_id))
            continue
        if item.get('warning'):
            level = 4
        elif item.get('situationWarning'):
            level = 2
        else:
            level = 1
        regional = 4 if item.get('partialWarning') else (2 if item.get('situationPartWarning') else None)
        stamp = item.get('lastModified')
        updated = (datetime.fromtimestamp(stamp, tz=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                   if isinstance(stamp, (int, float)) else None)
        _merge(out, code, _entry(level, partial=regional is not None, regional_level=regional, updated=updated))
    return out, unmapped


def nl_colors(intro_html: str) -> List[int]:
    """Niveaux (1 à 4) des couleurs de « kleurcode » écrites dans le texte d'un avis néerlandais, dans l'ordre."""
    text = re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', intro_html or ''))).lower()
    return [NL_COLORS[c] for c in _NL_COLOR_RE.findall(text)]


def parse_nl(records) -> Tuple[Dict[str, dict], List[str]]:
    """Avis néerlandais : plusieurs couleurs = consigne par région ; le niveau national est la plus basse, la plus haute
    est portée comme niveau régional."""
    out, unmapped = {}, []
    for record in records or []:
        raw = str(record.get('isocode') or '')
        iso = ISO3_TO_ISO2.get(raw)
        if not iso:
            unmapped.append(raw)
            continue
        colors = nl_colors(record.get('introduction'))
        if not colors:
            continue
        low, high = min(colors), max(colors)
        _merge(out, iso, _entry(low, partial=high > low, regional_level=high if high > low else None,
                                updated=record.get('lastmodified')))
    return out, unmapped


# ---------------------------------------------------------------------------
# Agrégat par pays, instantané, changements
# ---------------------------------------------------------------------------

def _votes(issuers: Dict[str, dict], only=None) -> List[int]:
    """Niveaux qui comptent pour un consensus. Un émetteur de couverture partielle (CN : rappels ; FR : rouge seulement) ne
    vote que s'il dit quelque chose du pays entier (niveau ≥ 2) : un « niveau 1 » d'une consigne régionale n'est pas un avis
    « précautions normales »."""
    out = []
    for issuer, e in issuers.items():
        if only is not None and issuer not in only:
            continue
        if COVERAGE.get(issuer, COVERAGE_FULL) != COVERAGE_FULL and e['level'] < 2:
            continue
        out.append(e['level'])
    return sorted(out, reverse=True)


def aggregate(issuer_entries: Dict[str, Dict[str, dict]], now_iso: str) -> Dict[str, dict]:
    """Un enregistrement par pays, compatible avec l'ancien format (`risk_level`, `sources`, `details`).
    Les champs historiques ne portent que sur les émetteurs de BASE ; `issuers` donne tous les émetteurs ; `extended` donne
    les mêmes mesures sur tous (voir l'en-tête du module)."""
    by_country: Dict[str, Dict[str, dict]] = {}
    for issuer, entries in issuer_entries.items():
        for iso, entry in entries.items():
            if iso == issuer:                      # un pays ne rend pas d'avis sur lui-même
                continue
            by_country.setdefault(iso, {})[issuer] = entry
    out = {}
    for iso, issuers in by_country.items():
        core = {i: e for i, e in issuers.items() if i in CORE_ISSUERS}
        core_levels = _votes(core) or [1]
        all_levels = _votes(issuers) or [1]
        record = {
            'risk_level': core_levels[0],
            'consensus_level': core_levels[1] if len(core_levels) > 1 else core_levels[0],
            'n_issuers': len(core),
            'n_high': sum(1 for lv in core_levels if lv >= 3) if core else 0,
            'sources': list(core),
            'details': {i: e['level'] for i, e in core.items()},
            'issuers': issuers,
            'extended': {
                'risk_level': all_levels[0],
                'consensus_level': all_levels[1] if len(all_levels) > 1 else all_levels[0],
                'n_issuers': len(_votes(issuers)),
                'n_high': sum(1 for lv in _votes(issuers) if lv >= 3),
            },
            'updated_at': now_iso,
        }
        eu = {i: issuers[i]['level'] for i in EU_MEMBERS if i in issuers}
        if eu:
            record['eu'] = {'members': eu, 'n': len(eu), 'high': sum(1 for lv in eu.values() if lv >= 3)}
        out[iso] = record
    return out


def compact_snapshot(aggregated: Dict[str, dict], ok_issuers, day: str) -> dict:
    """Instantané quotidien pour l'historique : seuls les pays où un émetteur a un niveau ≥ 2 ou une consigne partielle
    (un pays absent vaut « niveau 1 » chez tous). `ok` dit quels émetteurs ont répondu ce jour-là."""
    countries = {}
    for iso, rec in aggregated.items():
        row = {i: [e['level'], 1 if e.get('partial') else 0]
               for i, e in rec['issuers'].items() if e['level'] >= 2 or e.get('partial')}
        if row:
            countries[iso] = row
    return {'date': day, 'ok': sorted(ok_issuers), 'c': countries}


def diff_snapshots(old: dict, new: dict) -> List[dict]:
    """Ce qui a changé entre deux instantanés, émetteur par émetteur, pour les seuls émetteurs qui ont répondu les deux
    jours (un émetteur ajouté ou revenu d'une panne ne produit pas de fausse vague de changements).

    Pour un émetteur de couverture partielle (CN, FR), une entrée qui DISPARAÎT n'est pas un retour au « niveau 1 » : un
    rappel chinois qui sort de la fenêtre d'un an ne produit aucun événement ; la France qui ne classe plus un pays en rouge
    produit `lapsed` (« n'est plus formellement déconseillé », niveau actuel non lu, `to` vaut None)."""
    ok = set(old.get('ok') or []) & set(new.get('ok') or [])
    events = []
    for iso in set(old.get('c') or {}) | set(new.get('c') or {}):
        for issuer in sorted(ok):
            old_row = (old.get('c') or {}).get(iso, {}).get(issuer)
            new_row = (new.get('c') or {}).get(iso, {}).get(issuer)
            before, after = old_row or [1, 0], new_row or [1, 0]
            if before == after:
                continue
            if new_row is None and COVERAGE.get(issuer, COVERAGE_FULL) != COVERAGE_FULL:
                if COVERAGE[issuer] == COVERAGE_EVENTS:
                    continue                       # rappel sorti de la fenêtre : rien n'a été assoupli
                kind = 'lapsed' if before[0] >= 2 else 'regional_down'
                events.append({'country': iso, 'issuer': issuer, 'from': before[0], 'to': None if kind == 'lapsed' else before[0],
                               'partial_from': bool(before[1]), 'partial_to': False, 'kind': kind})
                continue
            if after[0] != before[0]:
                kind = 'escalation' if after[0] > before[0] else 'easing'
            else:
                kind = 'regional_up' if after[1] > before[1] else 'regional_down'
            events.append({'country': iso, 'issuer': issuer, 'from': before[0], 'to': after[0],
                           'partial_from': bool(before[1]), 'partial_to': bool(after[1]), 'kind': kind})

    def size(e):
        return abs((e['to'] if e['to'] is not None else e['from'] - 1) - e['from'])
    events.sort(key=lambda e: (-size(e), -(e['to'] or 0), e['country'], e['issuer']))
    return events[:MAX_EVENTS]


def build_changes(snapshots: List[dict], current: dict, windows=CHANGE_WINDOWS) -> dict:
    """Changements sur 7 et 30 jours. La référence est le dernier instantané vieux d'au moins N jours ; si l'historique
    est plus court, on prend le plus ancien et la fenêtre est marquée incomplète (la page l'affiche)."""
    by_date = {s['date']: s for s in snapshots if isinstance(s, dict) and s.get('date')}
    today = datetime.strptime(current['date'], '%Y-%m-%d')
    prior = sorted(d for d in by_date if d < current['date'])
    out = {'generated_at': current['date'], 'windows': {}}
    for days in windows:
        target = (today - timedelta(days=days)).strftime('%Y-%m-%d')
        eligible = [d for d in prior if d <= target]
        base = eligible[-1] if eligible else (prior[0] if prior else None)
        if base is None:
            out['windows'][str(days)] = {'baseline': None, 'age_days': 0, 'complete': False, 'events': []}
            continue
        age = (today - datetime.strptime(base, '%Y-%m-%d')).days
        out['windows'][str(days)] = {'baseline': base, 'age_days': age,
                                     'complete': bool(eligible) and age <= days + 3,
                                     'events': diff_snapshots(by_date[base], current)}
    return out


# ---------------------------------------------------------------------------
# Collecte
# ---------------------------------------------------------------------------

def _utcnow() -> datetime:
    """Maintenant en UTC, sans fuseau (les dates stockées sont des ISO naïves en UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _age_days(iso: Optional[str], now: datetime) -> Optional[float]:
    try:
        return (now - datetime.fromisoformat(str(iso).replace('Z', ''))).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


class TravelAdvisoryConnector:
    """Collecte des neuf émetteurs. `session` et `sleep` sont injectables (tests hors ligne)."""

    def __init__(self, session=None, sleep=time.sleep):
        self._session = session or requests.Session()
        self._session.headers.update(HEADERS)
        self._sleep = sleep

    def _get_json(self, url: str, retries: int = 2):
        last = None
        for attempt in range(retries + 1):
            try:
                resp = self._session.get(url, timeout=REQUEST_TIMEOUT)
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:      # réseau, HTTP, JSON : on réessaie, puis on remonte la dernière erreur
                last = exc
                if attempt < retries:
                    self._sleep(1 + attempt)
        raise last

    def _fetch_us(self):
        return parse_us(self._get_json(US_URL))

    def _fetch_ca(self):
        return parse_ca(self._get_json(CA_URL))

    def _fetch_de(self):
        return parse_de(self._get_json(DE_URL))

    def _fetch_uk(self):
        index = self._get_json(UK_INDEX_URL)
        slugs = []
        for child in (index.get('links') or {}).get('children') or []:
            slug = ((child.get('details') or {}).get('country') or {}).get('slug') \
                or str(child.get('base_path') or '').rstrip('/').rsplit('/', 1)[-1]
            if slug:
                slugs.append(slug)

        def page(slug):
            try:
                return slug, self._get_json(UK_PAGE_URL.format(slug=slug), retries=1)
            except Exception as exc:
                logger.warning('[ADVISORY] GB %s : %s', slug, exc)
                return slug, None

        with ThreadPoolExecutor(max_workers=4) as pool:
            pages = {slug: data for slug, data in pool.map(page, slugs) if data}
        return parse_uk(pages)

    def _fetch_nl(self):
        records, offset = [], 0
        for _ in range(20):                    # 226 pays : 2 pages de 200 au plus, 20 est un garde-fou
            batch = self._get_json(NL_URL.format(offset=offset))
            if not batch:
                break
            records.extend(batch)
            offset += len(batch)
        return parse_nl(records)

    def _get_text(self, url: str, retries: int = 2, timeout: Optional[int] = None) -> str:
        last = None
        for attempt in range(retries + 1):
            try:
                resp = self._session.get(url, timeout=timeout or REQUEST_TIMEOUT)
                resp.raise_for_status()
                resp.encoding = resp.encoding or 'utf-8'
                return resp.content.decode('utf-8', 'replace')
            except Exception as exc:
                last = exc
                if attempt < retries:
                    self._sleep(1 + attempt)
        raise last

    def _fetch_nz(self):
        return advisory_ext.parse_nz(self._get_text(NZ_URL))

    def _fetch_jp(self):
        return advisory_ext.parse_jp(self._get_text(JP_URL))

    def _fetch_cn(self, today):
        return advisory_ext.parse_cn(self._get_text(CN_URL), today=today)

    def _fetch_fr(self):
        """Une page par fiche (202 ; 190 ont un onglet « Sécurité », les microÉtats et territoires n'en ont pas : 404 =
        absent, pas une erreur). Lecture par groupes de 4, pour ne pas surcharger le site."""
        names = list(FR_NAME_TO_ISO2)

        def page(name):
            try:
                resp = self._session.get(FR_URL.format(slug=fr_slug(name)), timeout=REQUEST_TIMEOUT)
                if resp.status_code == 404:
                    return name, None
                resp.raise_for_status()
                return name, resp.content.decode('utf-8', 'replace')
            except Exception as exc:
                logger.warning('[ADVISORY] FR %s : %s', name, exc)
                return name, None

        with ThreadPoolExecutor(max_workers=4) as pool:
            pages = dict(pool.map(page, names))
        return advisory_ext.parse_fr(pages)

    def _fetch_one(self, issuer: str, previous: Optional[dict], now: datetime) -> dict:
        fetchers = {'US': self._fetch_us, 'CA': self._fetch_ca, 'GB': self._fetch_uk, 'DE': self._fetch_de,
                    'NL': self._fetch_nl, 'JP': self._fetch_jp, 'NZ': self._fetch_nz, 'CN': lambda: self._fetch_cn(now.date()),
                    'FR': self._fetch_fr}
        now_iso = now.isoformat()
        error, entries, unmapped = None, {}, []
        try:
            entries, unmapped = fetchers[issuer]()
            if len(entries) < MIN_COUNTRIES[issuer]:
                error = f'{len(entries)} pays seulement (minimum {MIN_COUNTRIES[issuer]}) : format probablement changé'
        except Exception as exc:
            error = f'{type(exc).__name__}: {exc}'[:200]
        if error is None:
            logger.info('[OK] Avis %s : %d pays (%d non reconnus)', issuer, len(entries), len(unmapped))
            return {'ok': True, 'stale': False, 'entries': entries, 'count': len(entries), 'unmapped': unmapped[:20],
                    'unmapped_count': len(unmapped), 'error': None, 'fetched_at': now_iso,
                    'coverage': COVERAGE[issuer]}
        logger.warning('[ADVISORY] %s indisponible : %s', issuer, error)
        prev = (previous or {}).get(issuer) or {}
        age = _age_days(prev.get('fetched_at'), now)
        keep = bool(prev.get('entries')) and age is not None and age <= STALE_DAYS
        return {'ok': False, 'stale': keep, 'entries': prev['entries'] if keep else {},
                'count': len(prev['entries']) if keep else 0, 'unmapped': [], 'unmapped_count': 0, 'error': error,
                'fetched_at': prev.get('fetched_at') if keep else None, 'coverage': COVERAGE[issuer]}

    def fetch_issuers(self, previous: Optional[dict] = None, now: Optional[datetime] = None) -> Dict[str, dict]:
        """Un résultat par émetteur : niveaux, état (`ok`, `stale`, `error`), pays non reconnus. Un émetteur en panne
        garde ses derniers niveaux (marqués périmés) pendant STALE_DAYS jours, jamais plus."""
        now = now or _utcnow()
        # Les neuf émetteurs sont indépendants : lus en parallèle, la durée totale est celle du plus lent (la France, une
        # page par fiche), pas leur somme.
        with ThreadPoolExecutor(max_workers=len(ISSUERS)) as pool:
            fetched = list(pool.map(lambda issuer: (issuer, self._fetch_one(issuer, previous, now)), ISSUERS))
        return dict(fetched)

    def fetch_all(self) -> Dict[str, dict]:
        """Compatibilité : l'agrégat par pays, sans mémoire d'un relevé précédent."""
        issuers = self.fetch_issuers()
        return aggregate({i: r['entries'] for i, r in issuers.items() if r['entries']}, _utcnow().isoformat())


class RedisStore:
    """Redis (cache), SQLite (repli) et table PostgreSQL permanente `indicator_timeseries` (historique)."""

    def get(self, key):
        from Flask.utils.redis_cache import redis_get
        return redis_get(key)

    def set(self, key, value, ttl):
        from Flask.utils.redis_cache import redis_set
        redis_set(key, value, ttl)

    def persist(self, name, value, key, ttl):
        from Flask.utils.redis_cache import persist_indicator
        persist_indicator(name, value, redis_key=key, ttl=ttl)

    def history(self, name, days, limit):
        from Flask.utils.redis_cache import get_indicator_history
        return get_indicator_history(name, days=days, limit=limit)


def refresh(connector: Optional[TravelAdvisoryConnector] = None, store=None, now: Optional[datetime] = None) -> dict:
    """Relevé quotidien : collecte, agrégat, état par émetteur, instantané et changements. Si aucun émetteur n'est
    disponible, les clés existantes ne sont pas touchées."""
    now = now or _utcnow()
    connector = connector or TravelAdvisoryConnector()
    store = store or RedisStore()

    previous = store.get(KEY_ISSUERS) or {}
    issuers = connector.fetch_issuers(previous, now)
    status = {'generated_at': now.isoformat(),
              'issuers': {i: {k: r[k] for k in ('ok', 'stale', 'count', 'unmapped', 'unmapped_count', 'error', 'fetched_at', 'coverage')}
                          for i, r in issuers.items()}}
    store.set(KEY_STATUS, status, TTL_LATEST)

    usable = {i: r['entries'] for i, r in issuers.items() if r['entries']}
    if not usable:
        return {'success': False, 'error': 'aucun émetteur disponible', 'issuers': status['issuers']}

    aggregated = aggregate(usable, now.isoformat())
    store.set(KEY_LATEST, aggregated, TTL_LATEST)
    store.set(KEY_ISSUERS, {i: {'fetched_at': r['fetched_at'], 'entries': r['entries']} for i, r in issuers.items()
                            if r['entries'] and r['fetched_at']}, TTL_ISSUERS)

    ok = [i for i, r in issuers.items() if r['ok']]
    changes = None
    if ok:
        snapshot = compact_snapshot(aggregated, ok, now.strftime('%Y-%m-%d'))
        history = [h.get('value') for h in (store.history(HISTORY_NAME, 40, 80) or []) if isinstance(h, dict)]
        store.persist(HISTORY_NAME, snapshot, KEY_SNAPSHOT, TTL_LATEST)
        changes = build_changes(history, snapshot)
        store.set(KEY_CHANGES, changes, TTL_LATEST)

    return {'success': True, 'countries': len(aggregated),
            'danger_3plus': sum(1 for r in aggregated.values() if r['consensus_level'] >= 3),
            'issuers_ok': ok, 'issuers_stale': [i for i, r in issuers.items() if r['stale']],
            'issuers_down': [i for i, r in issuers.items() if not r['ok'] and not r['stale']],
            'changes_7d': len(((changes or {}).get('windows') or {}).get('7', {}).get('events', []))}
