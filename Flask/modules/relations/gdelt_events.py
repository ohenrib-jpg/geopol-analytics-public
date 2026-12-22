"""
Flask/modules/relations/gdelt_events.py
Lecture des fichiers d'événements ouverts de GDELT 2.0 (un fichier toutes les 15 minutes, sans clé, sans quota) et
agrégation JOURNALIÈRE par couple dirigé de pays (acteur 1 -> acteur 2), limitée aux pays-clés de `scope.py`.

Ce que ce module n'utilise PAS : l'API de documents (limitée en débit, réponse 429 à l'essai) et « GDELT Cloud »
(produit payant). Seuls les fichiers de `data.gdeltproject.org/gdeltv2/` sont lus, en HTTPS (l'adresse « http » de
`lastupdate.txt` redirige vers HTTPS).

Choix de conception :
- Un jour = les 96 fichiers de la journée UTC (date d'AJOUT à GDELT, celle du nom du fichier, pas la date supposée de
  l'événement). Le jour est recalculé en entier à chaque lecture : le résultat ne dépend pas du nombre de passages
  précédents, pas de compteur à incrémenter, pas de doublon possible.
- Un fichier absent (HTTP 404) ou en erreur n'est pas une journée sans événements : la couverture du jour (fichiers lus
  sur fichiers attendus) est enregistrée avec l'agrégat, et le détecteur écarte les jours mal couverts.
- Bruit de codage mesuré sur 48 h réelles : 44 % des lignes des pays-clés sont des répétitions (un même article, le même
  couple, la même famille de faits) → comptées une seule fois par jour ; 1 % des lignes portent une date d'événement
  vieille de 7 ou 30 jours (reprise d'archives) → écartées.
- Le ton et l'échelle de Goldstein sont cumulés (somme) pour pouvoir être agrégés sur plusieurs jours sans perdre
  de poids.
"""

import csv
import io
import logging
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, Iterator, List, Optional, Tuple

from Flask.modules.relations import scope as scope_module
from Flask.modules.relations.scope import MAX_LAG_DAYS, TRACKED_BASE_CODES, cameo_to_iso2, scope_signature

logger = logging.getLogger(__name__)

SOURCE = 'gdelt'
BASE_URL = 'https://data.gdeltproject.org/gdeltv2/'
LASTUPDATE_URL = BASE_URL + 'lastupdate.txt'
SLOT_MINUTES = 15
SLOTS_PER_DAY = 96
TIMEOUT = 60
MAX_UNZIPPED_BYTES = 150 * 1024 * 1024      # un fichier de 15 minutes pèse de 0,5 à 6 Mo décompressé

# Colonnes du fichier « export » (61 colonnes, séparées par des tabulations), numérotées depuis 0
N_COLUMNS = 61
C_SQLDATE, C_ACTOR1_COUNTRY, C_ACTOR2_COUNTRY = 1, 7, 17
C_BASE_CODE, C_ROOT_CODE, C_QUAD, C_GOLDSTEIN, C_MENTIONS, C_TONE = 27, 28, 29, 30, 31, 34
C_DATEADDED, C_URL = 59, 60

_MISSING = object()     # fichier absent côté GDELT (404) : distinct d'une erreur réseau


def slot_url(ts: datetime) -> str:
    return f'{BASE_URL}{ts:%Y%m%d%H%M%S}.export.CSV.zip'


def day_slots(day: date, until: Optional[datetime] = None) -> List[datetime]:
    """Les 96 fichiers attendus d'un jour UTC, limités à ceux publiés au plus tard à `until`."""
    start = datetime(day.year, day.month, day.day)
    slots = [start + timedelta(minutes=SLOT_MINUTES * i) for i in range(SLOTS_PER_DAY)]
    return [s for s in slots if until is None or s <= until]


def parse_lastupdate(text: str) -> Optional[datetime]:
    """Horodatage du dernier fichier d'événements publié, lu dans `lastupdate.txt` ; None si illisible."""
    for line in (text or '').splitlines():
        parts = line.split()
        if parts and parts[-1].endswith('.export.CSV.zip'):
            stamp = parts[-1].rsplit('/', 1)[-1][:14]
            try:
                return datetime.strptime(stamp, '%Y%m%d%H%M%S')
            except ValueError:
                return None
    return None


def fetch_latest_slot(session) -> Optional[datetime]:
    resp = session.get(LASTUPDATE_URL, timeout=30)
    resp.raise_for_status()
    return parse_lastupdate(resp.content.decode('utf-8', 'replace'))


def read_zip(content: bytes, max_bytes: int = MAX_UNZIPPED_BYTES) -> str:
    """Texte du premier fichier d'une archive ; refuse une archive dont le contenu dépasse la taille attendue."""
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        info = zf.infolist()[0]
        if info.file_size > max_bytes:
            raise ValueError(f'archive trop grosse ({info.file_size} octets décompressés)')
        with zf.open(info) as fh:
            data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError('archive trop grosse')
    return data.decode('utf-8', 'replace')


def iter_rows(text: str) -> Iterator[List[str]]:
    # QUOTE_NONE : une apostrophe ou un guillemet dans une adresse ne doit pas fusionner des lignes
    return csv.reader(io.StringIO(text), delimiter='\t', quoting=csv.QUOTE_NONE)


def _new_pair() -> dict:
    return {'n': 0, 'mentions': 0, 'gold': 0.0, 'tone': 0.0, 'q': [0, 0, 0, 0], 'codes': {}}


class DayAggregator:
    """Agrège les lignes d'un jour : filtre, dédoublonne, cumule par couple dirigé."""

    def __init__(self, scope=None, max_lag: int = MAX_LAG_DAYS):
        # périmètre lu à l'appel (pas à la définition) : le périmètre courant est toujours celui de `scope.py`
        self.scope = scope_module.KEY_COUNTRIES if scope is None else scope
        self.max_lag = max_lag
        self.pairs: Dict[Tuple[str, str], dict] = {}
        self.stats: Counter = Counter()
        self._seen = set()

    def add_text(self, text: str) -> None:
        for row in iter_rows(text):
            self.add_row(row)

    def add_row(self, r: List[str]) -> None:
        self.stats['rows'] += 1
        if len(r) < N_COLUMNS:
            self.stats['malformed'] += 1
            return
        actor, target = cameo_to_iso2(r[C_ACTOR1_COUNTRY]), cameo_to_iso2(r[C_ACTOR2_COUNTRY])
        if not actor or not target:
            self.stats['no_country'] += 1          # pas de pays, ou région/groupe (EUR, AFR, WST…)
            return
        if actor == target:
            self.stats['same_country'] += 1
            return
        if actor not in self.scope or target not in self.scope:
            self.stats['out_of_scope'] += 1
            return
        try:
            lag = (datetime.strptime(r[C_DATEADDED][:8], '%Y%m%d') - datetime.strptime(r[C_SQLDATE][:8], '%Y%m%d')).days
            quad = int(r[C_QUAD])
            gold = float(r[C_GOLDSTEIN])
            tone = float(r[C_TONE])
            mentions = int(r[C_MENTIONS] or 0)
        except (ValueError, IndexError):
            self.stats['malformed'] += 1
            return
        if lag < 0 or lag > self.max_lag or quad not in (1, 2, 3, 4):
            self.stats['stale_date'] += 1          # reprise d'un événement ancien : ne dit rien de la relation du jour
            return
        root, base, url = r[C_ROOT_CODE].zfill(2), r[C_BASE_CODE], r[C_URL]
        if url:
            key = (url, actor, target, root)
            if key in self._seen:
                self.stats['duplicate'] += 1       # même article, même couple, même famille de faits
                return
            self._seen.add(key)
        p = self.pairs.setdefault((actor, target), _new_pair())
        p['n'] += 1
        p['mentions'] += mentions
        p['gold'] += gold
        p['tone'] += tone
        p['q'][quad - 1] += 1
        p['codes']['r' + root] = p['codes'].get('r' + root, 0) + 1
        if base in TRACKED_BASE_CODES:
            p['codes']['c' + base] = p['codes'].get('c' + base, 0) + 1
        self.stats['kept'] += 1


@dataclass
class DayResult:
    day: date
    pairs: Dict[Tuple[str, str], dict] = field(default_factory=dict)
    slots_expected: int = 0
    slots_ok: int = 0
    slots_missing: int = 0          # 404 : GDELT n'a pas publié ce fichier
    slots_error: int = 0            # erreur réseau ou archive illisible : à relire
    rows_total: int = 0
    rows_kept: int = 0
    stats: Dict[str, int] = field(default_factory=dict)
    scope: str = field(default_factory=scope_signature)       # empreinte du périmètre et des règles du calcul

    @property
    def coverage(self) -> float:
        return self.slots_ok / self.slots_expected if self.slots_expected else 0.0


def fetch_slot(session, ts: datetime, retries: int = 2, sleep=None):
    """Octets de l'archive d'un fichier, `_MISSING` si GDELT ne l'a pas publié (404) ; remonte l'erreur sinon."""
    import time
    sleep = sleep or time.sleep
    last = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(slot_url(ts), timeout=TIMEOUT)
            if resp.status_code == 404:
                return _MISSING
            resp.raise_for_status()
            return resp.content
        except Exception as exc:
            last = exc
            if attempt < retries:
                sleep(1 + attempt)
    raise last


def compute_day(session, day: date, until: Optional[datetime] = None, workers: int = 6, sleep=None,
                scope=None) -> DayResult:
    """Lit tous les fichiers du jour (jusqu'à `until`) et rend l'agrégat par couple avec la couverture."""
    slots = day_slots(day, until)
    agg = DayAggregator(scope=scope)
    result = DayResult(day=day, slots_expected=len(slots), scope=scope_signature(agg.scope))

    def load(ts):
        try:
            return fetch_slot(session, ts, sleep=sleep)
        except Exception as exc:
            logger.debug('[GDELT] %s : %s', ts, exc)
            return exc

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for ts, content in zip(slots, pool.map(load, slots)):
            if content is _MISSING:
                result.slots_missing += 1
                continue
            if isinstance(content, Exception):
                result.slots_error += 1
                continue
            try:
                agg.add_text(read_zip(content))
                result.slots_ok += 1
            except Exception as exc:                # archive corrompue : lue comme une erreur, pas comme du vide
                logger.warning('[GDELT] archive illisible %s : %s', ts, exc)
                result.slots_error += 1
    result.pairs = agg.pairs
    result.rows_total, result.rows_kept = agg.stats['rows'], agg.stats['kept']
    result.stats = dict(agg.stats)
    return result
