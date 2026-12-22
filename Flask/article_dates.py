"""Horodatage des articles et des publications : une seule règle pour la date de publication.

Les erreurs d'horodatage revenaient parce que chaque chemin d'ingestion avait sa propre
logique, et que les sources européennes, américaines, russes et chinoises n'écrivent pas
la date de la même façon. Les défauts relevés dans l'ancien code :

  * « il y a 3 heures » n'était pas reconnu (le code cherchait « 3 heures plus tôt »),
    « vor 3 Stunden » non plus (il cherchait « 3 Stunden her ») ; russe, chinois, espagnol,
    portugais n'étaient pas gérés du tout ;
  * 04/10/2026 était lu jour/mois, y compris pour une source américaine : un « 09/11/2026 »
    (11 septembre) devenait le 9 novembre, une date dans le futur ;
  * « 4 oct. 2026 » (point d'abréviation) échouait et retombait sur « maintenant », et ce
    repli ayant l'allure d'un succès, les formats italiens et `dateutil` n'étaient jamais essayés ;
  * un fuseau non précisé était supposé UTC : l'heure de Pékin (UTC+8) ou de Moscou (UTC+3)
    passait pour une heure du futur.

Un script manuel corrigeait les dates futures après coup ; elles bloquaient le traitement des
sentiments quand elles arrivaient en base. Ce module traite la cause (lecture correcte des
dates) et garde un filet (aucune date future ou absurde n'est enregistrée).

Convention du dépôt, rendue explicite ici : `pub_date` est un `TIMESTAMP` sans fuseau qui
contient l'heure **UTC**. feedparser renvoie ses `*_parsed` en UTC ; la date de repli est donc
l'heure UTC courante, et non l'heure du serveur.

    pub_date, fix = resolve_pub_date(entry)            # entrée de flux RSS
    pub_date, fix = coerce_pub_date(valeur)            # datetime, struct_time ou texte, tout chemin
    dt = parse_date_text("il y a 3 heures")            # texte libre, FR/EN/ES/IT/DE/PT/RU/UK/ZH
    repair_article_dates(conn)                         # filet de sécurité, tâche horaire

Ce module n'importe rien du projet : utilisable depuis n'importe quel chemin d'ingestion et
testable seul.
"""

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

# Tolérance sur les décalages d'horloge / de fuseau des flux : au-delà, la date est fausse.
FUTURE_TOLERANCE = timedelta(hours=1)
# Avant cette date, c'est l'époque Unix (0 / 1970) ou une année tronquée : pas une vraie date.
MIN_VALID_DATE = datetime(2000, 1, 1)

# Ordre de préférence des champs d'une entrée feedparser (valeur analysée, puis texte brut)
_PARSED_FIELDS = ('published_parsed', 'updated_parsed', 'created_parsed')
_TEXT_FIELDS = ('published', 'updated', 'created', 'pubDate', 'date', 'dc:date')


def utc_now() -> datetime:
    """Heure UTC courante, sans fuseau (même forme que `pub_date` en base)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_naive_utc(value: Any) -> Optional[datetime]:
    """Convertit une date (struct_time, datetime ou texte ISO) en datetime UTC sans fuseau.

    Une date avec fuseau est ramenée à UTC : PostgreSQL ignore silencieusement le décalage
    d'un `TIMESTAMP` sans fuseau, ce qui stockait l'heure *locale de la source* comme
    si elle était UTC. Une date sans fuseau est supposée déjà en UTC. Renvoie None si la
    valeur est inutilisable (pour un texte libre non ISO, voir `parse_date_text`).
    """
    if value is None or value == '':
        return None
    try:
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, str):
            dt = datetime.fromisoformat(value.strip().replace('Z', '+00:00').replace(' ', 'T', 1))
        else:                                              # time.struct_time ou tuple
            return datetime(*tuple(value)[:6])
    except (TypeError, ValueError, OverflowError):
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


# ── Vocabulaire multilingue ──────────────────────────────────────────────────

def _months(*groups: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for group in groups:
        for number, names in enumerate(group.split('|'), start=1):
            for name in names.split():
                out[name] = number
    return out


# Un mois par groupe séparé par « | » ; formes complètes, abréviations, génitifs (russe), sans accents.
_MONTHS = _months(
    # anglais
    'january jan|february feb|march mar|april apr|may|june jun|july jul|august aug|september sep sept|october oct|november nov|december dec',
    # français
    'janvier janv|février fevrier févr fevr|mars|avril avr|mai|juin|juillet juil|août aout|septembre sept|octobre|novembre|décembre decembre déc',
    # espagnol
    'enero ene|febrero feb|marzo mar|abril abr|mayo may|junio jun|julio jul|agosto ago|septiembre setiembre sep set|octubre oct|noviembre nov|diciembre dic',
    # italien
    'gennaio gen|febbraio feb|marzo mar|aprile apr|maggio mag|giugno giu|luglio lug|agosto ago|settembre set|ottobre ott|novembre nov|dicembre dic',
    # allemand
    'januar jänner jan|februar feb|märz maerz mär mrz|april apr|mai|juni jun|juli jul|august aug|september sep|oktober okt|november nov|dezember dez',
    # portugais
    'janeiro jan|fevereiro fev|março marco mar|abril abr|maio mai|junho jun|julho jul|agosto ago|setembro set|outubro out|novembro nov|dezembro dez',
    # russe (nominatif, génitif, abréviations)
    'январь января янв|февраль февраля фев февр|март марта мар|апрель апреля апр|май мая|июнь июня июн|июль июля июл|август августа авг|сентябрь сентября сен сент|октябрь октября окт|ноябрь ноября ноя нояб|декабрь декабря дек',
    # ukrainien (génitif)
    'січня|лютого|березня|квітня|травня|червня|липня|серпня|вересня|жовтня|листопада|грудня',
)
# « mar » est aussi « mardi / martes » : écarté quand un autre mois est présent (« mar 4 oct 2026 »)
_AMBIGUOUS_WITH_WEEKDAY = {'mar', 'mär'}

_NOW_WORDS = (
    'just now', 'right now', 'now', "à l'instant", 'a l instant', 'maintenant', 'ahora mismo', 'ahora',
    'proprio ora', 'adesso', 'gerade eben', 'soeben', 'jetzt', 'agora mesmo', 'agora',
    'только что', 'сейчас', '刚刚', '剛剛', '刚才', '现在',
)
# mot → décalage en jours par rapport à aujourd'hui
_DAY_WORDS = {
    'today': 0, "aujourd'hui": 0, 'aujourdhui': 0, 'hoy': 0, 'oggi': 0, 'heute': 0, 'hoje': 0, 'сегодня': 0, 'сьогодні': 0, '今天': 0, '今日': 0,
    'yesterday': -1, 'hier': -1, 'ayer': -1, 'ieri': -1, 'gestern': -1, 'ontem': -1, 'вчера': -1, 'вчора': -1, '昨天': -1, '昨日': -1,
    'avant-hier': -2, 'anteayer': -2, 'antier': -2, "l'altro ieri": -2, 'vorgestern': -2, 'anteontem': -2, 'позавчера': -2, '前天': -2,
}

# unité → (mots), tous comparés en minuscules
_UNIT_WORDS = {
    'seconds': 'sec secs second seconds seconde secondes segundo segundos secondo secondi sekunde sekunden sek секунда секунду секунды секунд сек',
    'minutes': 'min mins minute minutes minuto minutos minuti minuten минута минуту минуты минут мин',
    'hours': 'h hr hrs hour hours heure heures hora horas ora ore stunde stunden std час часа часов ч',
    'days': 'day days jour jours día días dia dias giorno giorni tag tage tagen день дня дней дн',
    'weeks': 'week weeks wk semaine semaines semana semanas settimana settimane woche wochen неделя неделю недели недель нед',
    'months': 'month months mois mes meses mese mesi monat monate monaten месяц месяца месяцев мес',
    'years': 'year years yr yrs an ans année années año años ano anos anno anni jahr jahre jahren год года лет',
}
_UNIT_BY_WORD = {w: unit for unit, words in _UNIT_WORDS.items() for w in words.split()}
_UNIT_RE = '|'.join(sorted((re.escape(w) for w in _UNIT_BY_WORD), key=len, reverse=True))
_ONE_WORDS = ('a', 'an', 'un', 'une', 'una', 'uno', 'ein', 'eine', 'einer', 'один', 'одну', 'одна')
_ONE_RE = '|'.join(_ONE_WORDS)
# « 3 heures » / « une heure » / « час » : quantité facultative (absente ou article = 1), puis l'unité.
# L'ordre « nombre + unité + marqueur » (3 hours ago, 3 ore fa, 3 часа назад) et « marqueur + nombre +
# unité » (il y a 3 heures, vor 3 Stunden, hace 3 horas, há 3 horas) sont les deux seuls acceptés :
# un marqueur isolé (« ago » est aussi « août » en espagnol) ne suffit pas à lire une durée.
_QTY = rf"(?:(\d+)|\b(?:{_ONE_RE})['’]?\s*)?"
_REL_SUFFIX = re.compile(rf"{_QTY}\s*({_UNIT_RE})\s*(?:ago|fa|her|назад|тому назад|atrás|atras|plus tôt|plus tot)\b")
_REL_PREFIX = re.compile(rf"\b(?:il y a|hace|há|vor)\s*{_QTY}\s*({_UNIT_RE})\b")

_ZH_UNITS = {'秒': 'seconds', '分钟': 'minutes', '分鐘': 'minutes', '小时': 'hours', '小時': 'hours', '钟头': 'hours', '鐘頭': 'hours',
             '天': 'days', '日': 'days', '周': 'weeks', '週': 'weeks', '个月': 'months', '個月': 'months', '年': 'years'}
_ZH_AGO_RE = re.compile(r'(\d+)\s*(?:个|個)?\s*(秒|分钟|分鐘|小时|小時|钟头|鐘頭|天|周|週|个月|個月|年)\s*(?:钟)?\s*前')

_DELTA_DAYS = {'seconds': 0, 'minutes': 0, 'hours': 0, 'days': 1, 'weeks': 7, 'months': 30, 'years': 365}

_TZ_ABBREVIATIONS = {
    'z': 0, 'utc': 0, 'gmt': 0, 'msk': 3, 'мск': 3, 'cet': 1, 'cest': 2, 'eet': 2, 'eest': 3, 'bst': 1,
    'est': -5, 'edt': -4, 'cdt': -5, 'mdt': -6, 'pst': -8, 'pdt': -7, 'jst': 9, 'kst': 9, 'hkt': 8,
}

_TIME_RE = re.compile(
    r'(?<![\d.])(\d{1,2})[:：](\d{2})(?:[:：](\d{2}))?(?:[.,]\d+)?'
    r'\s*(a\.?\s?m\.?|p\.?\s?m\.?)?(?![a-z])'
    r'(?:\s*(z|utc|gmt|msk|мск|cest|cet|eest|eet|bst|est|edt|cdt|mdt|pst|pdt|jst|kst|hkt|[+-]\d{2}:?\d{2})(?![\d:]))?',
    re.IGNORECASE)
_TIME_FR_RE = re.compile(r'(?<![\d.])(\d{1,2})\s?h\s?(\d{2})(?!\d)', re.IGNORECASE)
_TIME_ZH_RE = re.compile(r'(上午|下午|晚上|中午|凌晨|早上)?\s*(\d{1,2})\s*[点時时]\s*(?:(\d{1,2})\s*分?)?')


def _norm(text: str) -> str:
    """Texte normalisé : NFKC (chiffres et deux-points pleine chasse), minuscules, espaces simples."""
    text = unicodedata.normalize('NFKC', str(text)).strip().lower().replace('’', "'").replace('`', "'")
    return re.sub(r'\s+', ' ', text)


def _offset_minutes(token: Optional[str]) -> Optional[int]:
    if not token:
        return None
    token = token.lower()
    if token in _TZ_ABBREVIATIONS:
        return _TZ_ABBREVIATIONS[token] * 60
    m = re.fullmatch(r'([+-])(\d{2}):?(\d{2})', token)
    if not m:
        return None
    minutes = int(m.group(2)) * 60 + int(m.group(3))
    return minutes if m.group(1) == '+' else -minutes


def _extract_time(text: str) -> Tuple[Optional[Tuple[int, int, int]], Optional[int], str]:
    """Heure (h, m, s), décalage éventuel (minutes) et texte sans l'heure."""
    m = _TIME_RE.search(text)
    if m:
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
        ampm = (m.group(4) or '').replace('.', '').replace(' ', '')
        if ampm == 'pm' and h < 12:
            h += 12
        elif ampm == 'am' and h == 12:
            h = 0
        if h > 23 or mi > 59 or s > 59:
            return None, None, text
        return (h, mi, s), _offset_minutes(m.group(5)), text[:m.start()] + ' ' + text[m.end():]
    m = _TIME_ZH_RE.search(text)
    if m:
        h, mi = int(m.group(2)), int(m.group(3) or 0)
        if m.group(1) in ('下午', '晚上') and h < 12:
            h += 12
        if h > 23 or mi > 59:
            return None, None, text
        return (h, mi, 0), None, text[:m.start()] + ' ' + text[m.end():]
    m = _TIME_FR_RE.search(text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 23 or mi > 59:
            return None, None, text
        return (h, mi, 0), None, text[:m.start()] + ' ' + text[m.end():]
    return None, None, text


def _build(year: int, month: int, day: int, time_parts: Optional[Tuple[int, int, int]],
           offset_min: Optional[int], source_offset_min: int) -> Optional[datetime]:
    """datetime naïf UTC. Sans décalage explicite, l'heure est celle de la source (`source_offset_min`)."""
    try:
        h, mi, s = time_parts or (0, 0, 0)
        dt = datetime(year, month, day, h, mi, s)
    except ValueError:
        return None
    if time_parts:                                    # une date sans heure reste à minuit UTC
        dt -= timedelta(minutes=offset_min if offset_min is not None else source_offset_min)
    return dt


def _not_future(dt: Optional[datetime], now: datetime) -> bool:
    """Le *jour* de `dt` n'est pas dans le futur (marge de 14 h : le décalage UTC le plus avancé).
    Sert à départager des lectures d'une même date : on compare des jours, pas des heures, car
    l'heure d'un site chinois ou russe est en avance sur UTC sans que la date soit fausse."""
    return dt is not None and dt.date() <= (now + timedelta(hours=14)).date()


def _resolve_year(month: int, day: int, now: datetime, time_parts, offset_min, source_offset_min):
    """Année manquante (« 4 oct », « 10月4日 ») : l'année courante, ou la précédente si la date serait future."""
    this_year = _build(now.year, month, day, time_parts, offset_min, source_offset_min)
    if _not_future(this_year, now):
        return this_year
    return _build(now.year - 1, month, day, time_parts, offset_min, source_offset_min)


def _pick_ambiguous(a: int, b: int, year: int, now: datetime, dayfirst: bool, build):
    """`a/b/année` : jour/mois ou mois/jour ? On tranche par les nombres, puis par la vraisemblance."""
    if a > 12 and b > 12:
        return None
    if a > 12:
        return build(year, b, a)                       # a est forcément le jour
    if b > 12:
        return build(year, a, b)                       # b est forcément le jour
    day_first, month_first = build(year, b, a), build(year, a, b)
    first, second = (day_first, month_first) if dayfirst else (month_first, day_first)
    if _not_future(first, now):
        return first
    if _not_future(second, now):
        return second                                  # la lecture voulue est dans le futur, l'autre non : on garde l'autre
    return first or second


def _has_word(text: str, word: str) -> bool:
    """Mot entier (pas une sous-chaîne d'un autre mot) ; le chinois n'a pas de frontières de mots."""
    if re.search(r'[\u4e00-\u9fff]', word):
        return word in text
    return re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text) is not None


def _relative(text: str, now: datetime) -> Optional[datetime]:
    """« il y a 3 heures », « 3 hours ago », « vor 3 Stunden », « 3 часа назад », « 3小时前 », « à l'instant »…"""
    if not re.search(r'\d', text) and any(_has_word(text, w) for w in _NOW_WORDS):
        return now
    zh = _ZH_AGO_RE.search(text)
    if zh:
        return _shift(now, int(zh.group(1)), _ZH_UNITS[zh.group(2)])
    if re.search(r'半(?:个)?小时前|半(?:個)?小時前|(?<!\w)полчаса назад', text):
        return now - timedelta(minutes=30)
    m = _REL_SUFFIX.search(text) or _REL_PREFIX.search(text)
    if m:
        return _shift(now, int(m.group(1)) if m.group(1) else 1, _UNIT_BY_WORD[m.group(2)])
    return None


def _shift(now: datetime, quantity: int, unit: str) -> datetime:
    if unit == 'seconds':
        return now - timedelta(seconds=quantity)
    if unit == 'minutes':
        return now - timedelta(minutes=quantity)
    if unit == 'hours':
        return now - timedelta(hours=quantity)
    return now - timedelta(days=quantity * _DELTA_DAYS[unit])


def parse_date_text(text: Any, now: Optional[datetime] = None, dayfirst: bool = True,
                    source_utc_offset_hours: float = 0) -> Optional[datetime]:
    """Lit une date écrite par un site, en français, anglais, espagnol, italien, allemand,
    portugais, russe, ukrainien ou chinois. Renvoie un datetime UTC sans fuseau, ou None.

    `now`           heure UTC de référence (défaut : maintenant).
    `dayfirst`      lecture des dates numériques ambiguës (04/10/2026) : jour d'abord par défaut ;
                    si cette lecture tombe dans le futur et pas l'autre, c'est l'autre qui est retenue.
    `source_utc_offset_hours`  fuseau d'une heure écrite sans fuseau (8 pour Pékin, 3 pour Moscou).
    Ne renvoie jamais une date inventée : un texte illisible donne None, à l'appelant de choisir.
    """
    if text is None:
        return None
    now = now or utc_now()
    raw = _norm(text)
    if not raw:
        return None
    src = int(source_utc_offset_hours * 60)

    # Horodatage Unix : 10 chiffres (secondes) ou 13 (millisecondes)
    if re.fullmatch(r'\d{10}(\d{3})?', raw):
        try:
            seconds = int(raw) / (1000 if len(raw) == 13 else 1)
            return datetime.fromtimestamp(seconds, timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None

    rel = _relative(raw, now)
    if rel is not None:
        return rel

    time_parts, offset_min, rest = _extract_time(raw)

    # hier / aujourd'hui / вчера / 昨天 (+ heure éventuelle) : « aujourd'hui » est le jour *de la source*
    for word, shift in sorted(_DAY_WORDS.items(), key=lambda kv: -len(kv[0])):
        if _has_word(rest, word):
            day = (now + timedelta(minutes=src, days=shift)).date()
            if time_parts:
                return _build(day.year, day.month, day.day, time_parts, offset_min, src)
            return now + timedelta(days=shift)

    # ISO 8601 / année en premier (2026-10-04, 2026/10/04, 2026.10.04) : sans ambiguïté
    m = re.search(r'(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)', rest)
    if m:
        return _build(int(m.group(1)), int(m.group(2)), int(m.group(3)), time_parts, offset_min, src)
    # 2026年10月4日 / 10月4日 (sans année : année courante)
    m = re.search(r'(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*[日号號]?', rest)
    if m:
        return _build(int(m.group(1)), int(m.group(2)), int(m.group(3)), time_parts, offset_min, src)
    m = re.search(r'(\d{1,2})\s*月\s*(\d{1,2})\s*[日号號]?', rest)
    if m:
        return _resolve_year(int(m.group(1)), int(m.group(2)), now, time_parts, offset_min, src)

    # 04/10/2026, 4.10.26, 10-04-2026 : jour/mois ou mois/jour
    m = re.search(r'(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)', rest)
    if m:
        a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        year = year + 2000 if year < 100 else year
        sep = rest[m.start(1) + len(m.group(1))]
        # le point est l'usage russe/allemand : jour d'abord, sans ambiguïté possible
        return _pick_ambiguous(a, b, year, now, True if sep == '.' else dayfirst,
                               lambda y, mo, d: _build(y, mo, d, time_parts, offset_min, src))

    # 4 oct. 2026, Oct 4 2026, 4 октября 2026 г., 4 de octubre de 2026, dimanche 4 octobre
    tokens = []
    for word in re.findall(r'[^\W\d_]+', rest):
        if word in _MONTHS:
            tokens.append((word, _MONTHS[word]))
    if len(tokens) > 1:
        kept = [t for t in tokens if t[0] not in _AMBIGUOUS_WITH_WEEKDAY]
        tokens = kept or tokens
    if tokens:
        month = tokens[-1][1] if len({t[1] for t in tokens}) > 1 else tokens[0][1]
        digits = [int(n) for n in re.findall(r'(?<!\d)\d{1,4}(?!\d)', rest)]
        years = [n for n in digits if n >= 1000]
        small = [n for n in digits if n < 1000]
        if len(years) > 1 or len(small) > 2:
            return None
        if years:
            year = years[0]
            if len(small) != 1:
                return None
            return _build(year, month, small[0], time_parts, offset_min, src)
        if len(small) == 2:                                    # « 4 oct 26 » : jour puis année sur deux chiffres
            day, yy = small
            if day > 31 and yy <= 31:
                day, yy = yy, day
            return _build(yy + 2000 if yy < 100 else yy, month, day, time_parts, offset_min, src)
        if len(small) == 1:
            return _resolve_year(month, small[0], now, time_parts, offset_min, src)
    return None


# ── Règle commune : aucune date future ni absurde n'est enregistrée ──────────

def sanitize_date(dt: Optional[datetime], now: Optional[datetime] = None) -> Tuple[datetime, Optional[str]]:
    """`(date, correction)` pour un datetime UTC sans fuseau.

    correction : None (date conservée), 'missing' (pas de date), 'invalid' (avant 2000 : époque
    Unix, année tronquée), 'future' (plus d'une heure après l'heure courante) ; dans les trois
    cas la date devient l'heure courante.
    """
    now = now or utc_now()
    if dt is None:
        return now, 'missing'
    if dt < MIN_VALID_DATE:
        return now, 'invalid'
    if dt > now + FUTURE_TOLERANCE:
        return now, 'future'
    return dt, None


def coerce_pub_date(value: Any, now: Optional[datetime] = None, dayfirst: bool = True,
                    source_utc_offset_hours: float = 0) -> Tuple[datetime, Optional[str]]:
    """Date de publication à enregistrer, quel que soit le type reçu (datetime, struct_time,
    texte ISO ou texte libre dans une des langues gérées). Point d'entrée unique des chemins
    d'ingestion ; renvoie `(date, correction)` comme `sanitize_date`.

    `source_utc_offset_hours` : fuseau d'une heure écrite *sans* fuseau par la source (Pékin = 8,
    Moscou = 3) ; sans lui, l'heure locale d'un site chinois passait pour une heure du futur.
    """
    now = now or utc_now()
    if isinstance(value, str):
        dt = parse_date_text(value, now, dayfirst, source_utc_offset_hours) or to_naive_utc(value)
    else:
        dt = to_naive_utc(value)
        if (dt is not None and source_utc_offset_hours and isinstance(value, datetime) and value.tzinfo is None):
            dt -= timedelta(hours=source_utc_offset_hours)
    return sanitize_date(dt, now)


# Écart au-delà duquel deux lectures d'une même date ne peuvent pas être de simples fuseaux
# différents (les fuseaux vont de UTC−12 à UTC+14, soit 26 h) : l'une des deux est fausse.
_TZ_SPAN = timedelta(hours=30)


def resolve_pub_date(entry: Any, now: Optional[datetime] = None) -> Tuple[datetime, Optional[str]]:
    """Date de publication à enregistrer pour une entrée de flux RSS/Atom.

    Renvoie `(date, correction)` ; `correction` vaut None quand la date du flux est retenue
    telle quelle, sinon :
      'misparsed'  feedparser a lu la date de travers : le texte brut du flux, lu par
                   `parse_date_text`, la contredit de plus de 30 h (cas relevé : « 2026年10月4日 15:30 »
                   devient le 1er octobre) — c'est la lecture du texte qui est retenue ;
      'missing' / 'invalid' / 'future'  voir `sanitize_date` (la date devient l'heure courante).
    Quand feedparser n'a pas su lire la date (« 4 октября 2026 », « dimanche 4 octobre 2026 »…),
    le texte brut du flux est repris par `parse_date_text`.
    `entry` est une entrée feedparser (accès par attribut ou par clé) ou un dict.
    """
    now = now or utc_now()
    getter = entry.get if hasattr(entry, 'get') else (lambda k, d=None: getattr(entry, k, d))
    parsed = None
    for field in _PARSED_FIELDS:
        parsed = to_naive_utc(getter(field, None))
        if parsed is not None:
            break
    text_dt = None
    for field in _TEXT_FIELDS:
        raw = getter(field, None)
        if isinstance(raw, str) and raw.strip():
            text_dt = parse_date_text(raw, now) or to_naive_utc(raw)
            if text_dt is not None:
                break
    misparsed = False
    if parsed is None:
        parsed = text_dt
    elif text_dt is not None and abs(parsed - text_dt) > _TZ_SPAN:
        parsed, misparsed = text_dt, True
    date, fix = sanitize_date(parsed, now)
    return date, fix or ('misparsed' if misparsed else None)


def repair_article_dates(conn: Any, now: Optional[datetime] = None, top: int = 5,
                         table: str = 'articles', group_by: str = 'feed_url') -> Dict[str, Any]:
    """Remet à la date d'ingestion (`created_at`) les lignes déjà en base dont `pub_date` est
    dans le futur ou antérieure à 2000, quel que soit le chemin qui les a insérées.

    Idempotent ; ne touche ni aux lignes valides, ni à celles dont `created_at` est lui-même
    inexploitable. `conn` : connexion DB-API (placeholders `?`, comme le reste du dépôt).
    `table` / `group_by` : `articles` + `feed_url`, ou `social_posts` + `source`.
    Renvoie `{'repaired': n, 'feeds': [(source, n), …]}` — les sources fautives en tête, pour
    savoir lesquelles corriger ou désactiver.
    """
    if table not in ('articles', 'social_posts') or group_by not in ('feed_url', 'source'):
        raise ValueError('table ou colonne non prévue')
    now = now or utc_now()
    limit = now + FUTURE_TOLERANCE
    where = ("(pub_date > ? OR pub_date < ?) AND created_at IS NOT NULL "
             "AND created_at <= ? AND created_at >= ?")
    params = (limit, MIN_VALID_DATE, limit, MIN_VALID_DATE)
    cur = conn.cursor()
    cur.execute(f"SELECT {group_by}, COUNT(*) FROM {table} WHERE {where} "
                f"GROUP BY {group_by} ORDER BY COUNT(*) DESC", params)
    offenders = [(row[0], row[1]) for row in cur.fetchall()]
    repaired = sum(n for _, n in offenders)
    if repaired:
        cur.execute(f"UPDATE {table} SET pub_date = created_at WHERE {where}", params)
        conn.commit()
    return {'repaired': repaired, 'feeds': offenders[:top]}
