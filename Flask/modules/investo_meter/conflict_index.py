"""
Indice de conflit par pays (0-100) — composante « conflits » du risque pays (10 %)
et valeur « conflits » de la décomposition affichée (simulateur).

Méthode arbitrée le 10 octobre 2026 ; le score est le plus élevé de trois termes :

1. Violence meurtrière — morts de violence politique sur 12 mois, sur le territoire
   (ACLED via HDX ; cartels et gangs compris) ; échelle logarithmique, 100 à
   100 000 morts par an. Les seuils de l'UCDP servent de repères : conflit armé
   (25 morts/an) = 28,3 ; guerre (1 000/an) = 60.
2. Plancher de belligérance — un État partie principale (side_a / side_b) à un conflit
   actif de l'UCDP/PRIO Armed Conflict Dataset (dernière année publiée) ne descend pas
   sous le seuil d'intensité de ce conflit : 60 pour une guerre, 28,3 pour un conflit
   armé. Les parties secondaires (troupes en soutien) sont exclues. Même règle pour
   tous les pays.
3. Agitation sans morts, pondérée par le régime — manifestations et émeutes du dernier
   mois complet (ACLED), en écarts-types robustes par rapport aux 24 mois précédents
   du même pays (médiane, écart absolu médian ; plancher de Poisson √médiane pour les
   petits effectifs). Comparer chaque pays à sa propre normale neutralise les écarts de
   recensement entre régimes. Intensité = z / 3 (bornée à 1), multipliée par le plafond
   de durée puis par le poids démocratique v = (VA + 2,5) / 5 (Banque mondiale, WGI
   « Voice and Accountability »). Plafond pour une démocratie parfaite : la moitié du
   seuil de guerre (30) pour une vague d'un mois, 45 si elle dure deux mois, le seuil
   de guerre (60) à partir de trois mois consécutifs significatifs (z >= 2) : une vague
   qui s'installe se radicalise et appelle une répression, même en démocratie
   (gilets jaunes, Black Lives Matter).

La violence meurtrière n'est pas pondérée par le régime : une guerre reste une guerre,
et la comparaison entre pays serait faussée.
"""

import csv
import io
import logging
import math
import statistics
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

REDIS_KEY = 'investo:conflict_index'
REDIS_TTL = 3 * 86400            # tâche quotidienne : 3 jours tiennent un raté

FATALITY_CEILING = 100_000       # morts par an pour 100
UCDP_MINOR, UCDP_WAR = 25, 1000  # seuils UCDP (morts par an)

UNREST_BASELINE_MONTHS = 24
UNREST_SIGNIFICANT_Z = 2.0
UNREST_MAX_Z = 3.0
# Fraction du seuil de guerre selon le nombre de mois consécutifs significatifs
UNREST_DURATION_SHARE = {1: 0.5, 2: 0.75, 3: 1.0}

# Nom ACLED de chaque pays affiché (le jeu HDX est « <nom>-acled-conflict-data ») ;
# Hong Kong n'a pas de jeu propre : le RSS sert alors de secours.
ACLED_NAMES = {
    'FR': 'France', 'DE': 'Germany', 'US': 'United States', 'CN': 'China', 'RU': 'Russia',
    'SA': 'Saudi Arabia', 'BR': 'Brazil', 'AU': 'Australia', 'CD': 'DR Congo', 'TW': 'Taiwan',
    'GB': 'United Kingdom', 'JP': 'Japan', 'KR': 'South Korea', 'IN': 'India', 'CA': 'Canada',
    'CH': 'Switzerland', 'SG': 'Singapore', 'NL': 'Netherlands', 'SE': 'Sweden', 'NO': 'Norway',
    'DK': 'Denmark', 'IE': 'Ireland', 'ES': 'Spain', 'IT': 'Italy', 'IL': 'Israel',
    'AE': 'United Arab Emirates', 'QA': 'Qatar', 'MX': 'Mexico', 'AR': 'Argentina', 'CL': 'Chile',
    'ZA': 'South Africa', 'NG': 'Nigeria', 'IR': 'Iran', 'PL': 'Poland', 'GR': 'Greece',
    'FI': 'Finland', 'BE': 'Belgium', 'AT': 'Austria', 'PT': 'Portugal', 'ID': 'Indonesia',
    'TH': 'Thailand', 'VN': 'Vietnam', 'PH': 'Philippines', 'MY': 'Malaysia', 'CO': 'Colombia',
    'KW': 'Kuwait', 'LU': 'Luxembourg', 'NZ': 'New Zealand', 'UA': 'Ukraine', 'IQ': 'Iraq',
    'VE': 'Venezuela', 'LY': 'Libya', 'DZ': 'Algeria', 'KZ': 'Kazakhstan', 'UZ': 'Uzbekistan',
    'MM': 'Myanmar', 'NE': 'Niger', 'CI': 'Ivory Coast', 'GH': 'Ghana', 'PE': 'Peru',
    'KY': 'Cayman Islands', 'BM': 'Bermuda',
    # Points chauds du graphe OMEGA hors des pays affichés (même méthode, même échelle)
    'YE': 'Yemen', 'SD': 'Sudan', 'SS': 'South Sudan', 'SY': 'Syria', 'LB': 'Lebanon', 'PS': 'Palestine',
    'ET': 'Ethiopia', 'SO': 'Somalia', 'ML': 'Mali', 'BF': 'Burkina Faso', 'AF': 'Afghanistan', 'PK': 'Pakistan',
    'HT': 'Haiti', 'MZ': 'Mozambique',
}

# Codes ISO 3166 alpha-3 des pays de ACLED_NAMES : HDX HAPI interroge ACLED par ce code (addendum 79)
ACLED_ISO3 = {
    'FR': 'FRA', 'DE': 'DEU', 'US': 'USA', 'CN': 'CHN', 'RU': 'RUS', 'SA': 'SAU', 'BR': 'BRA', 'AU': 'AUS', 'CD': 'COD',
    'TW': 'TWN', 'GB': 'GBR', 'JP': 'JPN', 'KR': 'KOR', 'IN': 'IND', 'CA': 'CAN', 'CH': 'CHE', 'SG': 'SGP', 'NL': 'NLD',
    'SE': 'SWE', 'NO': 'NOR', 'DK': 'DNK', 'IE': 'IRL', 'ES': 'ESP', 'IT': 'ITA', 'IL': 'ISR', 'AE': 'ARE', 'QA': 'QAT',
    'MX': 'MEX', 'AR': 'ARG', 'CL': 'CHL', 'ZA': 'ZAF', 'NG': 'NGA', 'IR': 'IRN', 'PL': 'POL', 'GR': 'GRC', 'FI': 'FIN',
    'BE': 'BEL', 'AT': 'AUT', 'PT': 'PRT', 'ID': 'IDN', 'TH': 'THA', 'VN': 'VNM', 'PH': 'PHL', 'MY': 'MYS', 'CO': 'COL',
    'KW': 'KWT', 'LU': 'LUX', 'NZ': 'NZL', 'UA': 'UKR', 'IQ': 'IRQ', 'VE': 'VEN', 'LY': 'LBY', 'DZ': 'DZA', 'KZ': 'KAZ',
    'UZ': 'UZB', 'MM': 'MMR', 'NE': 'NER', 'CI': 'CIV', 'GH': 'GHA', 'PE': 'PER', 'KY': 'CYM', 'BM': 'BMU',
    'YE': 'YEM', 'SD': 'SDN', 'SS': 'SSD', 'SY': 'SYR', 'LB': 'LBN', 'PS': 'PSE', 'ET': 'ETH', 'SO': 'SOM', 'ML': 'MLI',
    'BF': 'BFA', 'AF': 'AFG', 'PK': 'PAK', 'HT': 'HTI', 'MZ': 'MOZ',
}

# Escalade (addendum 79) : morts du dernier mois de référence contre les 24 mois précédents du même pays, en écarts-types
# robustes, comme l'agitation. Un conflit stable reste proche de 0 : son niveau est connu des marchés ; seul l'écart à sa
# propre normale est une nouvelle.
ESCALATION_BASELINE_MONTHS = 24
# Complétude (addendum 80) : le 05/11/2026, HAPI servait le fichier ACLED « as-of 2026-10-30 », où octobre faisait
# 702 morts au Nigéria contre 1 048 dans le fichier national du 4 novembre (couverture jusqu'au 30 octobre) ; Myanmar
# (-2,51) et Mali (-2,22) passaient pour des désescalades. La fin de période publiée est la fin du mois, pas la
# couverture. Un mois ne sert à l'escalade que si la version de ses données (date « as-of » du fichier, ou à défaut date
# du téléchargement) suit sa fin d'au moins COMPLETE_MARGIN_DAYS ; sinon le dernier mois complet sert.
COMPLETE_MARGIN_DAYS = 7

# Pays calculés pour les points chauds d'OMEGA sans être affichés par l'Investo-Meter
HOTSPOT_CODES = ('YE', 'SD', 'SS', 'SY', 'LB', 'PS', 'ET', 'SO', 'ML', 'BF', 'AF', 'PK', 'HT', 'MZ')

# Numérotation Gleditsch-Ward (colonnes gwno_* de l'UCDP) des États affichés
GW_TO_ISO2 = {
    '2': 'US', '20': 'CA', '70': 'MX', '100': 'CO', '101': 'VE', '135': 'PE', '140': 'BR',
    '155': 'CL', '160': 'AR', '200': 'GB', '205': 'IE', '210': 'NL', '211': 'BE', '212': 'LU',
    '220': 'FR', '225': 'CH', '230': 'ES', '235': 'PT', '260': 'DE', '290': 'PL', '305': 'AT',
    '325': 'IT', '350': 'GR', '365': 'RU', '369': 'UA', '375': 'FI', '380': 'SE', '385': 'NO',
    '390': 'DK', '436': 'NE', '437': 'CI', '452': 'GH', '475': 'NG', '490': 'CD', '560': 'ZA',
    '615': 'DZ', '620': 'LY', '630': 'IR', '645': 'IQ', '666': 'IL', '670': 'SA', '690': 'KW',
    '694': 'QA', '696': 'AE', '704': 'UZ', '705': 'KZ', '710': 'CN', '713': 'TW', '732': 'KR',
    '740': 'JP', '750': 'IN', '775': 'MM', '800': 'TH', '816': 'VN', '820': 'MY', '830': 'SG',
    '840': 'PH', '850': 'ID', '900': 'AU', '920': 'NZ',
    # Points chauds (la Palestine n'est pas un État du jeu Gleditsch-Ward : pas de plancher, ACLED seul)
    '41': 'HT', '432': 'ML', '439': 'BF', '520': 'SO', '530': 'ET', '541': 'MZ', '625': 'SD', '626': 'SS',
    '652': 'SY', '660': 'LB', '678': 'YE', '700': 'AF', '770': 'PK',
}

UCDP_ACD_URL = 'https://ucdp.uu.se/downloads/ucdpprio/ucdp-prio-acd-{v}-csv.zip'
WGI_URL = ('https://api.worldbank.org/v2/country/{codes}/indicator/GOV_WGI_VA.EST'
           '?source=3&format=json&mrv=1&per_page=300')
# L'API ne donne pas de code pays a Taiwan (« Taiwan, China ») : rattachement par le nom
WGI_NAME_TO_ISO2 = {'Taiwan, China': 'TW'}


# ── Calculs (fonctions pures) ────────────────────────────────────────────

def lethal_score(fatalities):
    """Morts par an -> 0-100, logarithmique, 100 a FATALITY_CEILING."""
    if fatalities is None:
        return None
    return round(100 * math.log10(1 + max(0, fatalities)) / math.log10(1 + FATALITY_CEILING), 1)


MINOR_SCORE = lethal_score(UCDP_MINOR)   # 28,3
WAR_SCORE = lethal_score(UCDP_WAR)       # 60,0


def voice_weight(va):
    """WGI Voice and Accountability (-2,5 a +2,5) -> poids democratique 0-1."""
    if va is None:
        return None
    return max(0.0, min(1.0, (float(va) + 2.5) / 5.0))


def robust_z(value, baseline):
    """Ecart a la normale en ecarts-types robustes : (x - mediane) / sigma, ou sigma est
    le plus grand de 1,4826 x MAD, de la racine de la mediane (bruit de Poisson d'un
    comptage) et de 1."""
    med = statistics.median(baseline)
    mad = statistics.median(abs(b - med) for b in baseline) * 1.4826
    sigma = max(mad, math.sqrt(med), 1.0)
    return (value - med) / sigma


def unrest_component(monthly, va):
    """Agitation ponderee. `monthly` : effectifs mensuels consecutifs (manifestations et
    emeutes), le dernier etant le dernier mois complet. None sans poids democratique ou
    sans 24 mois de reference."""
    weight = voice_weight(va)
    if weight is None or len(monthly) < UNREST_BASELINE_MONTHS + 1:
        return None

    def z_at(i):
        return robust_z(monthly[i], monthly[i - UNREST_BASELINE_MONTHS:i])

    last = len(monthly) - 1
    z = z_at(last)
    months, i = 0, last
    while (months < max(UNREST_DURATION_SHARE) and i >= UNREST_BASELINE_MONTHS
           and z_at(i) >= UNREST_SIGNIFICANT_Z):
        months += 1
        i -= 1
    ceiling = WAR_SCORE * UNREST_DURATION_SHARE[max(1, months)]
    intensity = max(0.0, min(1.0, z / UNREST_MAX_Z))
    return {'score': round(weight * ceiling * intensity, 1), 'z': round(z, 2),
            'months': months, 'ceiling': round(ceiling, 1),
            'last_month': monthly[-1], 'weight': round(weight, 2)}


def last_complete_month(ref, version: Optional[str]):
    """Dernier mois <= `ref` que la version des données couvre entièrement : sa fin précède la version d'au moins
    COMPLETE_MARGIN_DAYS jours. None sans version datée (complétude inconnue)."""
    try:
        v = datetime.fromisoformat(str(version)[:10]) if version else None
    except ValueError:
        v = None
    if v is None:
        return None
    for y, m in months_back(ref, 3)[::-1]:
        first_next = datetime(y + (m == 12), m % 12 + 1, 1)
        if (v - first_next).days >= COMPLETE_MARGIN_DAYS:
            return (y, m)
    return None


def _robust_deviation(fatalities_by_month, ref):
    months = months_back(ref, ESCALATION_BASELINE_MONTHS + 1)
    published = [k for k in fatalities_by_month if k <= ref]
    if not published or min(published) > months[0]:
        return None
    values = [(fatalities_by_month.get(k) or {}).get('fatalities', 0) for k in months]
    return round(robust_z(values[-1], values[:-1]), 2), values[-1], statistics.median(values[:-1])


def escalation(fatalities_by_month, ref):
    """Écart des morts du mois `ref` aux `ESCALATION_BASELINE_MONTHS` mois précédents, en écarts-types robustes, et
    celui du mois d'avant (`z_previous`, chacun sur sa propre référence) : une désescalade ne compte que si elle tient
    deux mois complets de suite (addendum 81). Un mois sans ligne dans une série publiée est un zéro mesuré (ACLED
    publie les mois où il s'est passé quelque chose). None si la série ne couvre pas la fenêtre."""
    current = _robust_deviation(fatalities_by_month, ref)
    if current is None:
        return None
    z, fatalities, median = current
    previous = _robust_deviation(fatalities_by_month, months_back(ref, 2)[0])
    return {'z': z, 'month': f'{ref[0]}-{ref[1]:02d}', 'fatalities': fatalities, 'baseline_median': median,
            'z_previous': previous[0] if previous else None}


def belligerency_floors(acd_rows):
    """Plancher par pays pour la derniere annee du jeu UCDP/PRIO : seuil d'intensite du
    conflit le plus intense dont l'Etat est partie principale. Retourne (planchers, annee)."""
    years = [int(r['year']) for r in acd_rows if str(r.get('year', '')).strip().isdigit()]
    if not years:
        return {}, None
    last = max(years)
    floors = {}
    for r in acd_rows:
        if str(r.get('year', '')).strip() != str(last):
            continue
        level = WAR_SCORE if str(r.get('intensity_level', '')).strip() == '2' else MINOR_SCORE
        for key in ('gwno_a', 'gwno_b'):
            for gw in str(r.get(key) or '').split(','):
                iso = GW_TO_ISO2.get(gw.strip())
                if iso and level > floors.get(iso, {}).get('floor', 0):
                    floors[iso] = {'floor': level,
                                   'conflict': f"{r.get('side_a', '')} / {r.get('side_b', '')}"[:160]}
    return floors, last


def combine(lethal, floor, unrest):
    """Score final : le plus eleve des termes disponibles."""
    terms = [t for t in (lethal, floor, unrest) if t is not None]
    return round(max(terms), 1) if terms else None


# ── Collecte ─────────────────────────────────────────────────────────────

def months_back(ref, n):
    """Les n mois consecutifs se terminant par ref = (annee, mois), du plus ancien au plus recent."""
    y, m = ref
    out = []
    for _ in range(n):
        out.append((y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out[::-1]


def parse_acd_zip(content):
    """Lignes du CSV UCDP/PRIO contenu dans l'archive zip."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith('.csv'))
        return list(csv.DictReader(io.TextIOWrapper(z.open(name), encoding='utf-8')))


def fetch_ucdp_acd(session, now):
    """Derniere version publiee du jeu UCDP/PRIO (AA.1, annuelle) : essaie l'annee
    suivante, l'annee en cours puis la precedente. Retourne (lignes, version)."""
    yy = now.year % 100
    for year in (yy + 1, yy, yy - 1):
        version = f'{year}1'
        resp = session.get(UCDP_ACD_URL.format(v=version), timeout=(10, 60))
        if resp.status_code == 200 and resp.content[:2] == b'PK':
            return parse_acd_zip(resp.content), f'{year}.1'
    raise ValueError('UCDP/PRIO Armed Conflict Dataset introuvable')


def fetch_voice(session, codes):
    """WGI Voice and Accountability, derniere annee, pour les codes ISO2 donnes."""
    resp = session.get(WGI_URL.format(codes=';'.join(codes)), timeout=(10, 60))
    resp.raise_for_status()
    payload = resp.json()
    out = {}
    for row in (payload[1] if isinstance(payload, list) and len(payload) > 1 else None) or []:
        iso = row.get('country', {}).get('id') or WGI_NAME_TO_ISO2.get(row.get('country', {}).get('value'))
        if iso in codes and row.get('value') is not None:
            out[iso] = {'value': round(float(row['value']), 3), 'year': row.get('date')}
    return out


def build_index(codes, acled, session, now=None, previous=None):
    """Indice de conflit des pays `codes` (ISO2).

    acled : objet exposant get_monthly_totals(nom, kind) ({(annee, mois): {'events', 'fatalities'}}).
    previous : indice precedent ; une source en panne reprend sa derniere valeur connue.
    """
    now = now or datetime.utcnow()
    previous = previous or {}
    prev_countries = previous.get('countries') or {}
    sources = {}

    # Banque mondiale (WGI) et UCDP : annuels, derniere valeur connue en cas de panne
    try:
        voice = fetch_voice(session, codes)
        sources['wgi'] = {'status': 'ok', 'year': max((v['year'] for v in voice.values()), default=None)}
    except Exception as e:
        logger.warning('[CONFLICT] WGI indisponible : %s', e)
        voice = {c: {'value': p.get('voice'), 'year': None} for c, p in prev_countries.items()
                 if p.get('voice') is not None}
        sources['wgi'] = {'status': 'stale', 'error': str(e)[:120]}
    try:
        acd_rows, version = fetch_ucdp_acd(session, now)
        floors, year = belligerency_floors(acd_rows)
        sources['ucdp'] = {'status': 'ok', 'version': version, 'year': year}
    except Exception as e:
        logger.warning('[CONFLICT] UCDP indisponible : %s', e)
        floors = {c: {'floor': p['floor'], 'conflict': p.get('floor_conflict')}
                  for c, p in prev_countries.items() if p.get('floor')}
        sources['ucdp'] = {'status': 'stale', 'error': str(e)[:120]}

    # ACLED : series mensuelles (violence politique, manifestations), 3 telechargements a la fois
    def fetch(code):
        name = ACLED_NAMES[code]
        pv, dm = (acled.get_monthly_totals(name, 'political_violence'),
                  acled.get_monthly_totals(name, 'demonstration'))
        # Date des données (téléchargement, ou cache quand HDX refuse : addendum 78) ; un connecteur qui ne date pas
        # ses données est lu comme frais
        dated = getattr(acled, 'data_as_of', None)
        stamps = [dated(name, k) for k in ('political_violence', 'demonstration')] if callable(dated) else []
        versioned = getattr(acled, 'data_version', None)
        version = versioned(name, 'political_violence') if callable(versioned) else None
        served = getattr(acled, 'served_by', None)
        by = sorted({served(name, k) for k in ('political_violence', 'demonstration')} - {None}) if callable(served) \
            else []
        as_of = min((t for t in stamps if t), default=now.isoformat())
        # Version des morts : date « as-of » du fichier servi par HAPI, sinon date du téléchargement (un fichier ne
        # couvre rien après sa récupération)
        downloaded = stamps[0] if stamps and stamps[0] else as_of
        return pv, dm, as_of, '+'.join(by) or None, version or downloaded

    series, failed = {}, []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [(c, pool.submit(fetch, c)) for c in codes if c in ACLED_NAMES]
        for code, future in futures:
            try:
                series[code] = future.result()
            except Exception as e:
                logger.info('[CONFLICT] ACLED %s : %s', code, e)
                failed.append(code)

    # Mois de reference : le plus recent publie par ACLED, jamais le mois en cours (partiel)
    last_complete = months_back((now.year, now.month), 2)[0]
    published = [k for pv, dm, *_ in series.values() for k in list(pv) + list(dm) if k <= last_complete]
    ref = max(published) if published else last_complete
    window12 = months_back(ref, 12)
    window_unrest = months_back(ref, UNREST_BASELINE_MONTHS + max(UNREST_DURATION_SHARE))
    day_ago = (now - timedelta(days=1)).isoformat()
    cached = sorted(c for c, (_, _, as_of, *_) in series.items() if as_of < day_ago)
    sources['acled'] = {'status': ('cache' if cached else 'ok') if series else 'stale',
                        'reference_month': f'{ref[0]}-{ref[1]:02d}', 'countries': len(series), 'failed': failed,
                        'cached': cached,
                        'oldest_data': min((as_of for _, _, as_of, *_ in series.values()), default=None),
                        'provider': getattr(acled, 'PROVIDER', None),
                        'fallback': sorted(c for c, (_, _, _, by, _) in series.items() if by and by != 'hapi')}

    countries = {}
    for code in codes:
        floor = floors.get(code, {})
        va = (voice.get(code) or {}).get('value')
        if code in series:
            pv, dm, data_as_of, served_by, version = series[code]
            fatalities = sum((pv.get(k) or {}).get('fatalities', 0) for k in window12)
            lethal = lethal_score(fatalities)
            unrest = unrest_component([(dm.get(k) or {}).get('events', 0) for k in window_unrest], va)
            complete = last_complete_month(ref, version)
            esc = escalation(pv, complete) if complete else None
            if esc is not None:
                esc['data_version'] = str(version)[:10]
        elif code in prev_countries and prev_countries[code].get('lethal') is not None:
            p = prev_countries[code]                    # panne ponctuelle : dernier calcul ACLED, avec sa date
            fatalities, lethal = p.get('fatalities_12m'), p.get('lethal')
            data_as_of = p.get('data_as_of')            # None : valeur reprise d'avant la datation (addendum 78)
            esc = p.get('escalation')
            served_by = p.get('served_by')
            unrest = {'score': p.get('unrest'), 'z': p.get('unrest_z'), 'months': p.get('unrest_months'),
                      'ceiling': p.get('unrest_ceiling'), 'weight': p.get('voice_weight')} \
                if p.get('unrest') is not None else None
        else:
            continue                                     # pas de donnees ACLED : secours RSS
        countries[code] = {
            'score': combine(lethal, floor.get('floor'), unrest and unrest['score']),
            'lethal': lethal, 'fatalities_12m': fatalities,
            'floor': floor.get('floor', 0.0), 'floor_conflict': floor.get('conflict'),
            'unrest': unrest and unrest['score'], 'unrest_z': unrest and unrest['z'],
            'unrest_months': unrest and unrest['months'], 'unrest_ceiling': unrest and unrest['ceiling'],
            'voice': va, 'voice_weight': voice_weight(va) if va is not None else None,
            'stale': code not in series,
            'data_as_of': data_as_of,
            'escalation': esc,
            'served_by': served_by,
        }
    return {'computed_at': now.isoformat() + 'Z', 'reference_month': sources['acled']['reference_month'],
            'sources': sources, 'countries': countries}
