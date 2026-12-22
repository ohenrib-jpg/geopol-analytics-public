"""
Conflits armés pour la théorie des jeux : belligérants, guerres extérieures et engagements d'alliance (décisions de
l'auteur du 06/11/2026, addendum 89).

Deux sources UCDP, complémentaires, déjà lues par le système :
- UCDP/PRIO Armed Conflict Dataset (ACD), annuel, consolidé (`investo_meter.conflict_index.fetch_ucdp_acd`) : camps
  (`side_a`, `side_b`), parties secondaires qui engagent des troupes (`side_a_2nd`, `side_b_2nd`), type de conflit
  (1 extra-systémique, 2 interétatique, 3 interne, 4 interne internationalisé), intensité (1 : 25 à 999 morts dans
  l'année ; 2 : 1 000 et plus), lieu (`gwno_loc`) ;
- événements « candidate » (UCDP Candidate Events) : un fichier par mois, préliminaire, qui ne couvre que son mois
  (v26.0.9 : 1 984 événements de septembre 2026 sur 2 014, essai du 06/11/2026) ; tous les mois de l'année sont lus et
  dédoublonnés par identifiant d'événement. Les deux camps, le pays de l'événement (`country_id`), ses morts (`best`).

Règles :
- un État est partie quand UCDP l'écrit « Government of X », X étant un nom du vocabulaire UCDP (`UCDP_STATES`) ; un
  groupe armé n'est jamais rattaché à un pays par son nom (règle 8 : « Patriotic Front of X » n'est pas l'État X) ;
- un État est « en guerre extérieure » quand la majorité des événements localisés de l'année ont lieu hors de son
  territoire (la part est publiée), ou, sans événement de l'année, quand il n'est pas un pays du lieu du conflit
  (ACD) ; un État qui est pays du lieu d'un conflit interétatique sans événement de l'année : rien n'est établi ;
- les engagements d'alliance (`Flask/lib/blocs.py`) de chaque État partie sont joints, avec leur nature et leur
  condition ; une alliance n'est pas une belligérance, et rien n'y est « déclenché » sans acte établi ;
- un onglet par conflit qui franchit un seuil (intensité de guerre, conflit interétatique ou internationalisé, ou État
  en guerre extérieure), triés par morts de l'année, au plus `MAX_TABS` (15, réglable :
  `GAME_THEORY_MAX_CONFLICT_TABS`) ;
- une source en échec le dit (`status`, raison) ; jamais de conflit fabriqué ni de zéro à la place d'une absence.
"""

import csv
import io
import logging
import os
import re
from collections import Counter
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

REDIS_KEY = 'game_theory:conflicts:latest'
REDIS_TTL = 3 * 86400
MAX_TABS = 15
WAR_DEATHS = 1000                        # seuil UCDP d'une guerre (morts par an)
TYPE_LABELS = {'1': 'extra-systémique', '2': 'interétatique', '3': 'interne', '4': 'interne internationalisé'}
INTERNATIONAL_TYPES = {'2', '4'}
CANDIDATE_URL = 'https://ucdp.uu.se/downloads/candidateged/GEDEvent_v{v}.csv'
_GOVERNMENT = re.compile(r'^\s*Government of\s+(.+?)\s*$', re.I)
_SPLIT_GOVERNMENTS = re.compile(r',\s*(?=Government of )', re.I)

# États de la numérotation Gleditsch-Ward (colonnes gwno_* de l'ACD, `country_id` des événements) : nom UCDP, ISO2.
# Le nom de chaque code est établi par intersection des colonnes noms et codes de l'ACD 26.1 (essai du 06/11/2026 :
# 163 codes sur 166 ; 31, 51 et 80, toujours ensemble à Haïti, par la numérotation Gleditsch-Ward publiée). Les codes
# communs avec `conflict_index.GW_TO_ISO2` concordent (test). États disparus : pas de code ISO2 (None).
UCDP_STATES = {
    '2': ('United States of America', 'US'), '20': ('Canada', 'CA'), '31': ('Bahamas', 'BS'), '40': ('Cuba', 'CU'),
    '41': ('Haiti', 'HT'), '42': ('Dominican Republic', 'DO'), '51': ('Jamaica', 'JM'),
    '52': ('Trinidad and Tobago', 'TT'), '55': ('Grenada', 'GD'), '70': ('Mexico', 'MX'), '80': ('Belize', 'BZ'),
    '90': ('Guatemala', 'GT'), '91': ('Honduras', 'HN'), '92': ('El Salvador', 'SV'), '93': ('Nicaragua', 'NI'),
    '94': ('Costa Rica', 'CR'), '95': ('Panama', 'PA'), '100': ('Colombia', 'CO'), '101': ('Venezuela', 'VE'),
    '115': ('Suriname', 'SR'), '130': ('Ecuador', 'EC'), '135': ('Peru', 'PE'), '140': ('Brazil', 'BR'),
    '145': ('Bolivia', 'BO'), '150': ('Paraguay', 'PY'), '155': ('Chile', 'CL'), '160': ('Argentina', 'AR'),
    '165': ('Uruguay', 'UY'), '200': ('United Kingdom', 'GB'), '205': ('Ireland', 'IE'), '210': ('Netherlands', 'NL'),
    '211': ('Belgium', 'BE'), '212': ('Luxembourg', 'LU'), '220': ('France', 'FR'), '225': ('Switzerland', 'CH'),
    '230': ('Spain', 'ES'), '235': ('Portugal', 'PT'), '260': ('Germany', 'DE'), '290': ('Poland', 'PL'),
    '305': ('Austria', 'AT'), '310': ('Hungary', 'HU'), '315': ('Czechoslovakia', None),
    '316': ('Czech Republic', 'CZ'), '317': ('Slovakia', 'SK'), '325': ('Italy', 'IT'), '339': ('Albania', 'AL'),
    '341': ('Montenegro', 'ME'), '343': ('North Macedonia', 'MK'), '344': ('Croatia', 'HR'),
    '345': ('Serbia (Yugoslavia)', 'RS'), '346': ('Bosnia-Herzegovina', 'BA'), '349': ('Slovenia', 'SI'),
    '350': ('Greece', 'GR'), '352': ('Cyprus', 'CY'), '355': ('Bulgaria', 'BG'), '359': ('Moldova', 'MD'),
    '360': ('Romania', 'RO'), '365': ('Russia (Soviet Union)', 'RU'), '366': ('Estonia', 'EE'),
    '367': ('Latvia', 'LV'), '368': ('Lithuania', 'LT'), '369': ('Ukraine', 'UA'), '371': ('Armenia', 'AM'),
    '372': ('Georgia', 'GE'), '373': ('Azerbaijan', 'AZ'), '375': ('Finland', 'FI'), '380': ('Sweden', 'SE'),
    '385': ('Norway', 'NO'), '390': ('Denmark', 'DK'), '395': ('Iceland', 'IS'), '404': ('Guinea-Bissau', 'GW'),
    '420': ('Gambia', 'GM'), '432': ('Mali', 'ML'), '433': ('Senegal', 'SN'), '434': ('Benin', 'BJ'),
    '435': ('Mauritania', 'MR'), '436': ('Niger', 'NE'), '437': ('Ivory Coast', 'CI'), '438': ('Guinea', 'GN'),
    '439': ('Burkina Faso', 'BF'), '450': ('Liberia', 'LR'), '451': ('Sierra Leone', 'SL'), '452': ('Ghana', 'GH'),
    '461': ('Togo', 'TG'), '471': ('Cameroon', 'CM'), '475': ('Nigeria', 'NG'), '481': ('Gabon', 'GA'),
    '482': ('Central African Republic', 'CF'), '483': ('Chad', 'TD'), '484': ('Congo', 'CG'),
    '490': ('DR Congo (Zaire)', 'CD'), '500': ('Uganda', 'UG'), '501': ('Kenya', 'KE'), '510': ('Tanzania', 'TZ'),
    '516': ('Burundi', 'BI'), '517': ('Rwanda', 'RW'), '520': ('Somalia', 'SO'), '522': ('Djibouti', 'DJ'),
    '530': ('Ethiopia', 'ET'), '531': ('Eritrea', 'ER'), '540': ('Angola', 'AO'), '541': ('Mozambique', 'MZ'),
    '551': ('Zambia', 'ZM'), '552': ('Zimbabwe (Rhodesia)', 'ZW'), '553': ('Malawi', 'MW'),
    '560': ('South Africa', 'ZA'), '565': ('Namibia', 'NA'), '570': ('Lesotho', 'LS'), '571': ('Botswana', 'BW'),
    '580': ('Madagascar', 'MG'), '581': ('Comoros', 'KM'), '600': ('Morocco', 'MA'), '615': ('Algeria', 'DZ'),
    '616': ('Tunisia', 'TN'), '620': ('Libya', 'LY'), '625': ('Sudan', 'SD'), '626': ('South Sudan', 'SS'),
    '630': ('Iran', 'IR'), '640': ('Turkey', 'TR'), '645': ('Iraq', 'IQ'), '651': ('Egypt', 'EG'),
    '652': ('Syria', 'SY'), '660': ('Lebanon', 'LB'), '663': ('Jordan', 'JO'), '666': ('Israel', 'IL'),
    '670': ('Saudi Arabia', 'SA'), '678': ('Yemen (North Yemen)', 'YE'), '680': ('South Yemen', None),
    '690': ('Kuwait', 'KW'), '692': ('Bahrain', 'BH'), '694': ('Qatar', 'QA'), '696': ('United Arab Emirates', 'AE'),
    '698': ('Oman', 'OM'), '700': ('Afghanistan', 'AF'), '701': ('Turkmenistan', 'TM'), '702': ('Tajikistan', 'TJ'),
    '703': ('Kyrgyzstan', 'KG'), '704': ('Uzbekistan', 'UZ'), '705': ('Kazakhstan', 'KZ'), '710': ('China', 'CN'),
    '712': ('Mongolia', 'MN'), '713': ('Taiwan', 'TW'), '731': ('North Korea', 'KP'), '732': ('South Korea', 'KR'),
    '740': ('Japan', 'JP'), '750': ('India', 'IN'), '751': ('Hyderabad', None), '760': ('Bhutan', 'BT'),
    '770': ('Pakistan', 'PK'), '771': ('Bangladesh', 'BD'), '775': ('Myanmar (Burma)', 'MM'),
    '780': ('Sri Lanka', 'LK'), '790': ('Nepal', 'NP'), '800': ('Thailand', 'TH'),
    '811': ('Cambodia (Kampuchea)', 'KH'), '812': ('Laos', 'LA'), '816': ('Vietnam (North Vietnam)', 'VN'),
    '817': ('South Vietnam', None), '820': ('Malaysia', 'MY'), '830': ('Singapore', 'SG'),
    '840': ('Philippines', 'PH'), '850': ('Indonesia', 'ID'), '900': ('Australia', 'AU'),
    '910': ('Papua New Guinea', 'PG'), '920': ('New Zealand', 'NZ'), '972': ('Tonga', 'TO'),
}
_NAME_TO_ISO2 = {name.lower(): iso for name, iso in UCDP_STATES.values() if iso}
# L'UCDP abrège dans les noms de conflit (« DR Congo » pour « DR Congo (Zaire) », « Yemen ») : nom sans parenthèse
_ALIASES = {**{re.sub(r'\s*\(.*\)\s*$', '', name).lower(): iso for name, iso in UCDP_STATES.values() if iso},
            **_NAME_TO_ISO2}

# Termes des noms de conflit UCDP (« Pays: enjeu ») relevés dans l'ACD 26.1 et les événements de 2026 ; un terme absent
# reste en anglais, jamais deviné.
TERMS_FR = {
    'Government': 'gouvernement', 'Islamic State': 'État islamique', 'Ambazonia': 'Ambazonie', 'Arakan': 'Arakan',
    'Amhara': 'Amhara', 'Azawad': 'Azawad', 'Balochistan': 'Baloutchistan', 'Benishangul-Gumuz': 'Benishangul-Gumuz',
    'Bougainville': 'Bougainville', 'Kashmir': 'Cachemire', 'Katanga': 'Katanga', 'Kurdistan': 'Kurdistan',
    'Manipur': 'Manipur', 'Nagaland': 'Nagaland', 'Northeastern Province and Coast': 'Province du Nord-Est et Côte',
    'Oromiya': 'Oromia', 'Palestine': 'Palestine', 'Patani': 'Patani', 'Rojava Kurdistan': 'Kurdistan syrien (Rojava)',
    'Southern Lebanon': 'Sud-Liban', 'Suweida': 'Soueïda', 'West Papua': 'Papouasie occidentale',
}
_FR_NAMES: Dict[str, str] = {}


def country_fr(iso: Optional[str]) -> Optional[str]:
    """Nom français d'un pays : celui des fiches « Conseils aux voyageurs » du ministère des Affaires étrangères
    (`advisory_geo_ext.FR_NAME_TO_ISO2`), plus la France et Israël (fiche commune « Israël/Palestine »)."""
    if not _FR_NAMES:
        from Flask.modules.game_theory.advisory_geo_ext import FR_NAME_TO_ISO2
        _FR_NAMES.update({iso2: name for name, iso2 in FR_NAME_TO_ISO2.items() if isinstance(iso2, str)})
        _FR_NAMES.update({'FR': 'France', 'IL': 'Israël'})
    return _FR_NAMES.get(iso) if iso else None


def _place_fr(token: str) -> str:
    token = token.strip()
    return country_fr(_ALIASES.get(token.lower())) or token


def name_fr(name: Optional[str]) -> Optional[str]:
    """Nom d'un conflit UCDP en français : « Russia - Ukraine » → « Russie – Ukraine » ; « Mali: Government/Azawad »
    → « Mali : gouvernement / Azawad ». Un nom provisoire (« XXX475 ») ou un terme inconnu reste tel quel."""
    if not name or name.startswith('XXX'):
        return name
    if ':' in name:
        place, stake = name.split(':', 1)
        return _place_fr(place) + ' : ' + ' / '.join(TERMS_FR.get(t.strip(), t.strip()) for t in stake.split('/'))
    return ' – '.join(', '.join(_place_fr(t) for t in side.split(',')) for side in name.split(' - '))


def max_tabs() -> int:
    try:
        return max(1, int(os.environ.get('GAME_THEORY_MAX_CONFLICT_TABS', MAX_TABS)))
    except ValueError:
        return MAX_TABS


def gw_countries(field: Optional[str]) -> List[str]:
    """Codes ISO2 d'une liste de codes Gleditsch-Ward (« 365, 369 ») ; un code inconnu est laissé de côté."""
    out = []
    for gw in str(field or '').split(','):
        entry = UCDP_STATES.get(gw.strip())
        if entry and entry[1] and entry[1] not in out:
            out.append(entry[1])
    return out


def parties(field: Optional[str], role: str) -> List[Dict]:
    """Parties d'un champ UCDP (« Government of Russia (Soviet Union), Government of North Korea », ou un groupe)."""
    text = (field or '').strip()
    if not text:
        return []
    out = []
    for part in _SPLIT_GOVERNMENTS.split(text):
        part = part.strip().strip(',').strip()
        if not part:
            continue
        gov = _GOVERNMENT.match(part)
        country = _NAME_TO_ISO2.get(gov.group(1).lower()) if gov else None    # nom hors vocabulaire : absent
        out.append({'name': part, 'label': (country_fr(country) or gov.group(1)) if gov else part, 'state': bool(gov),
                    'country': country, 'role': role})
    return out


def _side(primary: Optional[str], secondary: Optional[str]) -> List[Dict]:
    return parties(primary, 'principale') + parties(secondary, 'secondaire')


def acd_conflicts(rows: Iterable[Dict], version: Optional[str]) -> Tuple[List[Dict], Optional[int]]:
    """Conflits de la dernière année publiée de l'ACD. Retourne (conflits, année)."""
    rows = [r for r in rows or [] if str(r.get('year', '')).strip().isdigit()]
    if not rows:
        return [], None
    year = max(int(r['year']) for r in rows)
    out = []
    for r in rows:
        if int(r['year']) != year:
            continue
        kind = str(r.get('type_of_conflict') or '').strip()
        intensity = str(r.get('intensity_level') or '').strip()
        out.append({
            'id': str(r.get('conflict_id') or '').strip(), 'location': (r.get('location') or '').strip(),
            'location_fr': name_fr((r.get('location') or '').strip()),
            'location_countries': gw_countries(r.get('gwno_loc')),
            'type': TYPE_LABELS.get(kind), 'type_code': kind,
            'intensity': 'guerre' if intensity == '2' else ('mineur' if intensity == '1' else None),
            'side_a': _side(r.get('side_a'), r.get('side_a_2nd')),
            'side_b': _side(r.get('side_b'), r.get('side_b_2nd')),
            'acd': {'source': 'UCDP/PRIO Armed Conflict Dataset', 'version': version, 'year': year},
            'candidate': None,
        })
    return out, year


def parse_candidate_csv(text: str) -> List[Dict]:
    return list(csv.DictReader(io.StringIO(text.lstrip('﻿'))))


def candidate_conflicts(events: Iterable[Dict], version: Optional[str]) -> Dict[str, Dict]:
    """Violence entre un État et une autre partie (type 1) des événements « candidate », par conflit UCDP : morts
    (`best`), événements par pays, mois couverts, camps. Un événement présent dans deux fichiers mensuels (une
    correction tardive) compte une fois : la dernière version lue l'emporte. Retourne {identifiant : agrégat}."""
    unique: Dict[str, Dict] = {}
    for i, e in enumerate(events or []):
        unique[str(e.get('id') or '').strip() or f'sans-id-{i}'] = e
    out: Dict[str, Dict] = {}
    for e in unique.values():
        if str(e.get('type_of_violence') or '').strip() != '1':
            continue
        cid = str(e.get('conflict_new_id') or '').strip()
        if not cid:
            continue
        agg = out.setdefault(cid, {'deaths': 0, 'deaths_missing': 0, 'events': 0, 'unchecked': 0,
                                   'months': set(), 'country_events': Counter(),
                                   'side_a': e.get('side_a'), 'side_b': e.get('side_b'),
                                   'name': e.get('conflict_name'), 'version': version})
        agg['events'] += 1
        if str(e.get('code_status') or '').strip() not in ('', 'Clear'):
            agg['unchecked'] += 1                    # événement que l'UCDP signale à vérifier (« Check ... »)
        best = str(e.get('best') or '').strip()
        if best.isdigit():
            agg['deaths'] += int(best)
        else:
            agg['deaths_missing'] += 1               # un mort non renseigné n'est pas un zéro : compté à part
        start = str(e.get('date_start') or '')[:7]
        if len(start) == 7:
            agg['months'].add(start)
        for cc in gw_countries(e.get('country_id')):
            agg['country_events'][cc] += 1
    for agg in out.values():
        agg['months'] = sorted(agg['months'])
        agg['country_events'] = dict(agg['country_events'].most_common())
        agg['countries'] = list(agg['country_events'])
    return out


def merge(acd: List[Dict], candidate: Dict[str, Dict]) -> List[Dict]:
    """Un conflit par identifiant UCDP : l'année consolidée (ACD) et l'année en cours (candidate) côte à côte."""
    by_id = {c['id']: c for c in acd}
    for cid, agg in candidate.items():
        entry = by_id.get(cid)
        if entry is None:                            # conflit de l'année en cours, absent de la dernière ACD
            entry = by_id[cid] = {
                'id': cid, 'location': None, 'location_fr': None, 'location_countries': [],
                'type': None, 'type_code': None, 'intensity': None,
                'side_a': parties(agg['side_a'], 'principale'), 'side_b': parties(agg['side_b'], 'principale'),
                'acd': None}
        entry['name'] = agg['name']
        entry['name_fr'] = name_fr(agg['name'])
        entry['candidate'] = {'source': 'UCDP Candidate Events', 'version': agg['version'], 'deaths': agg['deaths'],
                              'deaths_missing': agg['deaths_missing'], 'events': agg['events'],
                              'unchecked': agg['unchecked'], 'months': agg['months'],
                              'country_events': agg['country_events'], 'countries': agg['countries']}
    return list(by_id.values())


def _outside(c: Dict, p: Dict) -> Tuple[Optional[bool], Optional[float], Optional[str]]:
    """(hors de son territoire ?, part des événements localisés hors de son territoire, fondement). Une partie
    secondaire est celle de la dernière ACD : elle est jugée sur l'année de l'ACD, jamais sur les événements d'une
    autre année."""
    country = p['country']
    counts = (c.get('candidate') or {}).get('country_events') or {}
    total = sum(counts.values())
    if total and not (p['role'] == 'secondaire' and c.get('acd')):
        share = round(sum(n for cc, n in counts.items() if cc != country) / total, 3)
        return share > 0.5, share, "événements de l'année"
    where = c.get('location_countries') or []
    if where and country not in where:
        return True, None, 'lieu du conflit (ACD)'
    return None, None, None                          # pays du lieu, sans événement : rien n'est établi


def external_wars(conflicts: Iterable[Dict]) -> List[Dict]:
    """États parties à un conflit hors de leur territoire, avec la part, le fondement et la source qui l'établissent."""
    out = []
    for c in conflicts:
        for side in ('side_a', 'side_b'):
            for p in c.get(side) or []:
                if not (p['state'] and p['country']):
                    continue
                outside, share, basis = _outside(c, p)
                if not outside:
                    continue
                cand = c.get('candidate') if share is not None else None
                src = cand or c.get('acd') or {}
                out.append({'country': p['country'], 'country_fr': country_fr(p['country']), 'conflict': c['id'],
                            'name': c.get('name') or c.get('location'),
                            'name_fr': c.get('name_fr') or c.get('location_fr'),
                            'role': p['role'], 'share_outside': share, 'basis': basis, 'source': src.get('source'),
                            'period': (cand['months'][-1] if cand and cand['months']
                                       else (c.get('acd') or {}).get('year'))})
    return sorted(out, key=lambda w: (w['country'], w['conflict']))


def _deaths(c: Dict) -> int:
    return int((c.get('candidate') or {}).get('deaths') or 0)    # tri seulement : aucun calcul n'en dépend


def provisional(c: Dict) -> bool:
    """Conflit que l'UCDP n'a pas encore codé (nom provisoire « XXX475 ») : aucun belligérant identifié."""
    return str(c.get('name') or '').startswith('XXX') and not c.get('acd')


def crosses_threshold(c: Dict) -> bool:
    """Intensité de guerre (ACD, ou 1 000 morts dans l'année en cours), conflit interétatique ou internationalisé, ou
    État partie en guerre extérieure. Un conflit provisoire n'a pas d'onglet : rien n'y est encore attribué."""
    if provisional(c):
        return False
    if c.get('intensity') == 'guerre' or _deaths(c) >= WAR_DEATHS or c.get('type_code') in INTERNATIONAL_TYPES:
        return True
    return bool(external_wars([c]))


def with_alliances(c: Dict, member_rows, on: date) -> Dict:
    """Engagements d'alliance de chaque État partie (blocs.engagements_of) : nature, clause, condition, statut."""
    from Flask.lib.blocs import SEED_BLOCS, engagements_of
    labels = {code: label for code, label, *_rest in SEED_BLOCS}
    keys = ('bloc', 'nature', 'clause', 'condition', 'invoked', 'status', 'source')
    out = dict(c)
    for side in ('side_a', 'side_b'):
        out[side] = [dict(p, engagements=[dict({k: e.get(k) for k in keys}, label=labels.get(e.get('bloc')))
                                          for e in engagements_of(member_rows, p['country'], on)
                                          if e.get('shown', True)]          # RSII : retirée de l'affichage
                          if p['state'] and p['country'] else [])
                     for p in c.get(side) or []]
    return out


def build(acd_rows, acd_version, events, candidate_version, member_rows, now: Optional[datetime] = None,
          acd_error: Optional[str] = None, candidate_error: Optional[str] = None, cap: Optional[int] = None,
          candidate_missing: Optional[List[str]] = None) -> Dict:
    now = now or datetime.utcnow()
    acd, year = acd_conflicts(acd_rows, acd_version) if acd_error is None else ([], None)
    candidate = candidate_conflicts(events, candidate_version) if candidate_error is None else {}
    conflicts = merge(acd, candidate)
    selected = sorted((c for c in conflicts if crosses_threshold(c)),
                      key=lambda c: (-_deaths(c), c.get('intensity') != 'guerre', c['id']))
    cap = cap or max_tabs()
    tabs = [with_alliances(c, member_rows, now.date()) for c in selected[:cap]]
    return {
        'computed_at': now.isoformat(),
        'sources': {
            'acd': {'status': 'erreur', 'error': acd_error} if acd_error else
                   {'status': 'ok', 'version': acd_version, 'year': year, 'conflicts': len(acd)},
            'candidate': {'status': 'erreur', 'error': candidate_error} if candidate_error else
                         {'status': 'ok', 'version': candidate_version, 'conflicts': len(candidate),
                          'missing_months': candidate_missing or []},
        },
        'cap': cap, 'eligible': len(selected), 'dropped': max(0, len(selected) - cap),
        'provisional': [{'id': c['id'], 'name': c.get('name'), 'deaths': _deaths(c),
                         'countries': (c.get('candidate') or {}).get('countries')}
                        for c in conflicts if provisional(c)],
        'conflicts': tabs,
        'external_wars': external_wars(conflicts),
    }


def _get(session, version: str):
    return session.get(CANDIDATE_URL.format(v=version.replace('.', '_')), timeout=(10, 120))


def _is_csv(resp) -> bool:
    return resp.status_code == 200 and resp.text[:300].count(',') > 5


def latest_candidate(session, now: datetime, back: int = 13) -> Tuple[int, int]:
    """(année, mois) de la dernière version « candidate » publiée (AA.0.M), du mois courant en arrière."""
    yy, m = now.year % 100, now.month
    for _ in range(back):
        resp = session.get(CANDIDATE_URL.format(v=f'{yy}_0_{m}'), timeout=(10, 30), headers={'Range': 'bytes=0-300'})
        if resp.status_code in (200, 206) and resp.text.count(',') > 5:
            return yy, m
        yy, m = (yy, m - 1) if m > 1 else (yy - 1, 12)
    raise ValueError('UCDP Candidate Events introuvables (13 derniers mois essayés)')


def fetch_candidate(session, now: datetime) -> Tuple[List[Dict], str, List[str]]:
    """Tous les mois publiés de l'année de la dernière version : (événements, dernière version, mois manquants)."""
    yy, last = latest_candidate(session, now)
    events, missing = [], []
    for m in range(1, last + 1):
        version = f'{yy}.0.{m}'
        resp = _get(session, version)
        if _is_csv(resp):
            events.extend(parse_candidate_csv(resp.text))
        else:
            missing.append(version)                  # un mois manquant est dit, jamais comblé
    return events, f'{yy}.0.{last}', missing
