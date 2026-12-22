"""
Commerce bilatéral mesuré pour le couplage économique de la théorie des jeux (cache `comtrade:bilateral:{A}:{B}`).

Source : UN Comtrade, séries **annuelles** d'importations déclarées par chaque pays, ventilées par partenaire
(`ComtradeConnector.get_partner_series`, `/data/v1/get` avec la clé du serveur, sous le gouverneur de quotas, en cache
7 jours). Les données récentes et mensuelles ne sont pas utilisées : leur accès a évolué (certaines sont payantes et
exigent l'API V2) ; le système lit les historiques annuels. La tendance mensuelle reste donc absente.

Deux mesures, décision de l'auteur du 12/12/2026 (« niveau + déclin ») :

1. **Niveau (couplage)** : dépendance mutuelle = moyenne géométrique des parts du partenaire dans les importations de
   chaque pays, à la dernière année que chacun a déclarée ; une part de 10 % (`FULL_COUPLING_SHARE`, convention publiée)
   vaut un couplage plein (1). Un pays qui ne déclare pas (ou dont la dernière déclaration a plus de `MAX_YEAR_GAP` ans
   de retard) laisse le couplage absent : sa part n'est jamais remplacée par celle de l'autre.
2. **Déclin (secteurs)** : commerce bilatéral de l'année récente comparé à son année de pic sur `WINDOW_YEARS` ans,
   au total et par secteur (chapitres SH de `SECTOR_ESCALATION`), sur les seules directions déclarées les deux années
   (panel constant). Un secteur tombé sous la moitié de son niveau de pic signale un niveau de sanctions.

Conventions de COMTRADE reprises du connecteur : une année sans ligne n'est pas déclarée (absente) ; un partenaire
absent de la ventilation d'une année déclarée n'a rien vendu (zéro mesuré).
"""

import math
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from .economic_coupling import SECTOR_ESCALATION

# Paires des scénarios qui appliquent le couplage (Ormuz IR-US ; Taïwan et levier chinois CN-US ; Cachemire PK-IN),
# dans l'ordre où economic_coupling les lit
PAIRS: Tuple[Tuple[str, str], ...] = (('IR', 'US'), ('CN', 'US'), ('PK', 'IN'))
REDIS_KEY = 'comtrade:bilateral:{a}:{b}'
REDIS_TTL = 8 * 86400            # collecte hebdomadaire ; au-delà la clé disparaît et le couplage redevient absent
WINDOW_YEARS = 10
MAX_YEAR_GAP = 3                 # dernière déclaration plus vieille de 3 ans que l'année visée : part absente
FULL_COUPLING_SHARE = 0.10       # convention : 10 % des importations de chacun = couplage plein
WORLD = '0'
SECTOR_CHAPTERS: Dict[str, List[str]] = {name: list(info['hs_codes_prefix']) for name, info in SECTOR_ESCALATION.items()}


def _declared_years(cells: Dict) -> List[str]:
    """Années déclarées avec leur ligne « Monde » (total des importations du pays)."""
    return sorted(y for y, partners in (cells or {}).items() if isinstance(partners, dict) and WORLD in partners)


def _value(partners: Dict, code: str) -> float:
    """Valeur d'un partenaire dans une ventilation déclarée : absent = zéro mesuré (convention COMTRADE)."""
    return float(((partners or {}).get(code) or {}).get('value_usd') or 0.0)


def _shares(values: Dict, ca: str, cb: str, last_year: int) -> Dict[str, Dict]:
    """Part du partenaire dans les importations de chaque pays, à sa dernière année déclarée."""
    out = {}
    for rep, partner in ((ca, cb), (cb, ca)):
        cells = ((values.get(rep) or {}).get('TOTAL')) or {}
        years = _declared_years(cells)
        if not years:
            out[rep] = {'status': 'absent', 'reason': 'aucune déclaration annuelle dans la fenêtre'}
            continue
        year = years[-1]
        if int(year) < last_year - MAX_YEAR_GAP:
            out[rep] = {'status': 'absent', 'year': int(year),
                        'reason': f'dernière déclaration {year}, plus de {MAX_YEAR_GAP} ans avant {last_year}'}
            continue
        world = _value(cells[year], WORLD)
        if world <= 0:
            out[rep] = {'status': 'absent', 'year': int(year), 'reason': 'total des importations non déclaré'}
            continue
        bilateral = _value(cells[year], partner)
        out[rep] = {'status': 'measured', 'year': int(year), 'bilateral_usd': bilateral, 'world_usd': world,
                    'share': round(bilateral / world, 6)}
    return out


def _panel(values: Dict, codes: List[str]) -> Tuple[List[str], List[str]]:
    """Déclarants présents au moins deux années, et années communes à tous ces déclarants."""
    declared = {rep: set(_declared_years(((values.get(rep) or {}).get('TOTAL')) or {})) for rep in codes}
    panel = [rep for rep in codes if len(declared[rep]) >= 2]
    if not panel:
        return [], []
    common = set.intersection(*(declared[rep] for rep in panel))
    return panel, sorted(common)


def build_pair(connector, a: str, b: str, last_year: int) -> Dict:
    """Mesure du couplage d'une paire. Rend toujours un dict ; `coupling_index` est None si le niveau n'est pas mesuré,
    avec sa raison. Lève rien : un échec de COMTRADE est rendu comme `success: False` avec son message."""
    ca, cb = connector.reporter_code(a), connector.reporter_code(b)
    base = {'pair': [a, b], 'reporter_codes': {a: ca, b: cb}, 'last_year': last_year,
            'full_coupling_share': FULL_COUPLING_SHARE, 'window_years': WINDOW_YEARS,
            'source': 'UN Comtrade, importations annuelles déclarées, par partenaire',
            'computed_at': datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
    if not ca or not cb:
        return {**base, 'success': False, 'coupling_index': None,
                'reason': f"pays inconnu de la table COMTRADE : {a if not ca else b}"}

    years = list(range(last_year - WINDOW_YEARS + 1, last_year + 1))
    totals = connector.get_partner_series([a, b], ['TOTAL'], years, flow='M')
    if not totals.get('success'):
        return {**base, 'success': False, 'coupling_index': None,
                'reason': f"COMTRADE (totaux) : {totals.get('error') or 'échec'}"}
    values = totals.get('values') or {}

    # 1. Niveau : dépendance mutuelle
    shares = _shares(values, ca, cb, last_year)
    if all(s['status'] == 'measured' for s in shares.values()):
        geomean = math.sqrt(shares[ca]['share'] * shares[cb]['share'])
        coupling = round(min(1.0, geomean / FULL_COUPLING_SHARE), 4)
        level_reason = None
    else:
        geomean, coupling = None, None
        missing = [f"{code_name}: {shares[code]['reason']}" for code, code_name in ((ca, a), (cb, b))
                   if shares[code]['status'] != 'measured']
        level_reason = 'part non mesurée (' + ' ; '.join(missing) + ')'

    # 2. Déclin : total et secteurs, année récente contre année de pic, panel constant
    panel, common = _panel(values, [ca, cb])
    decline = {'panel': panel, 'current_year': None, 'baseline_year': None, 'total_current': None,
               'total_baseline': None, 'retention': None, 'sectors': {}}
    if len(common) >= 2:
        partner_of = {ca: cb, cb: ca}

        def total(y):
            return sum(_value(values[rep]['TOTAL'][y], partner_of[rep]) for rep in panel)

        current = common[-1]
        peak = max(common, key=total)
        decline.update(current_year=int(current), baseline_year=int(peak), total_current=total(current),
                       total_baseline=total(peak))
        if decline['total_baseline'] > 0:
            decline['retention'] = round(decline['total_current'] / decline['total_baseline'], 4)
        chapters = sorted({c for chs in SECTOR_CHAPTERS.values() for c in chs})
        reporters = [a if rep == ca else b for rep in panel]
        by_chapter = connector.get_partner_series(reporters, chapters, sorted({int(peak), int(current)}), flow='M')
        if by_chapter.get('success'):
            cv = by_chapter.get('values') or {}
            # Un déclarant dont l'une des deux années manque à toute la ventilation par chapitre n'est pas lu :
            # les secteurs restent absents plutôt que comptés à zéro
            declared_ch = {rep: {y for cells in (cv.get(rep) or {}).values() for y in cells} for rep in panel}
            if all({current, peak} <= declared_ch[rep] for rep in panel):
                for name, chs in SECTOR_CHAPTERS.items():
                    cur = base_v = 0.0
                    for rep in panel:
                        for ch in chs:
                            # chapitre sans ligne une année déclarée : rien échangé dans ce chapitre (zéro mesuré)
                            cells = ((cv.get(rep) or {}).get(ch)) or {}
                            cur += _value(cells.get(current), partner_of[rep])
                            base_v += _value(cells.get(peak), partner_of[rep])
                    decline['sectors'][name] = {'current': cur, 'baseline': base_v}
            else:
                decline['sectors_error'] = 'ventilation par chapitre incomplète pour une des deux années'
        else:
            decline['sectors_error'] = by_chapter.get('error') or 'échec'

    return {**base, 'success': True, 'coupling_index': coupling, 'mutual_share': geomean,
            'shares': {a: shares[ca], b: shares[cb]}, 'reason': level_reason, **decline}


def last_complete_year() -> int:
    """Dernière année civile close : les déclarations annuelles arrivent ensuite, pays par pays."""
    return datetime.now(timezone.utc).year - 1


def collect(connector, last_year: Optional[int] = None) -> Dict[str, Dict]:
    """Toutes les paires : {clé Redis: mesure}."""
    last_year = last_year or last_complete_year()
    return {REDIS_KEY.format(a=a, b=b): build_pair(connector, a, b, last_year) for a, b in PAIRS}
