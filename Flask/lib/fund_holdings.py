"""
Composition réelle des fonds (décision de l'auteur du 07/11/2026, addendum 95) : un fonds de matériaux est un panier
pondéré de ses positions, lu chaque jour chez l'émetteur ; chaque position couverte par la table des acteurs
(`fluxStrategiques.materials.actors_criticality`) apporte ses matériaux, son rôle et son pays de production, au poids
qu'elle a dans le fonds. Le poids non couvert est publié comme tel, jamais deviné.

REMX (VanEck Rare Earth and Strategic Metals) : fichier quotidien des positions, page publique du fonds (une session
ordinaire avec les cookies du site ; essai du 07/11/2026 : 32 actions au 05/11/2026, 56,4 % du fonds couverts par les
tickers exacts, 63,1 % avec les deux doubles cotations de la table d'alias).

Indices d'actions (voie 2, décision de l'auteur du 08/11/2026, addendum 97) : un indice est lu par le fichier de
positions d'un ETF qui le réplique, avec le secteur GICS de chaque valeur. Les sociétés de la table des acteurs y
apportent leur sens ; le reste n'apporte, par son secteur, qu'une largeur (borne haute, publiée comme ignorance). Un
indice sans fichier fidèle (Nasdaq Composite, CAC 40, Nikkei 225, CSI 300, Shanghai : essais du 08/11/2026) n'est pas
lu à travers un indice voisin : il reste sans pondérations.
"""

import csv
import io
import logging
import re
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

REDIS_KEY = 'funds:holdings:{fund}'
REDIS_TTL = 5 * 86400                    # un fichier par séance : le week-end et un jour férié passent
_ISHARES_US = 'https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf'
_ISHARES_UK = 'https://www.ishares.com/uk/individual/en/products/251795/ishares-core-ftse-100-ucits-etf'
_ISHARES_DE = 'https://www.ishares.com/de/privatanleger/de/produkte/251464/ishares-core-dax-ucits-etf-de'
_ISHARES_HK = 'https://www.blackrock.com/hk/en/products/284479/ishares-core-hang-seng-index-etf'
FUNDS = {
    'REMX': {'issuer': 'VanEck', 'format': 'vaneck',
             'page': 'https://www.vaneck.com/us/en/investments/rare-earth-strategic-metals-etf-remx/holdings/',
             'download': 'https://www.vaneck.com/us/en/investments/rare-earth-strategic-metals-etf-remx/downloads/'
                         'holdings/'},
    # Clé : l'actif suivi ; le fichier est celui de l'ETF qui réplique l'indice (essais du 08/11/2026)
    # S&P 500 et Dow Jones : fichiers de SPDR, qui répondent au serveur (iShares lui répond HTTP 403, essai du
    # 08/11/2026 à 02:02) ; sans secteur, ils prennent ceux de la référence GICS millésimée (GICS_REFERENCE)
    'SP500': {'issuer': 'SPDR (State Street)', 'etf': 'SPY', 'format': 'spdr', 'page': None,
              'download': 'https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/'
                          'holdings-daily-us-en-spy.xlsx',
              'sectors': 'gics_us'},
    'DOW': {'issuer': 'SPDR (State Street)', 'etf': 'DIA', 'format': 'spdr', 'page': None,
            'download': 'https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/'
                        'holdings-daily-us-en-dia.xlsx',
            'sectors': 'gics_us'},
    'FTSE': {'issuer': 'iShares', 'etf': 'ISF', 'format': 'ishares', 'page': _ISHARES_UK,
             'download': _ISHARES_UK + '/latest-holdings.csv'},
    'DAX': {'issuer': 'iShares', 'etf': 'EXS1', 'format': 'ishares', 'page': _ISHARES_DE,
            'download': _ISHARES_DE + '/latest-holdings.csv'},
    # Hang Seng : fiche mensuelle de Hang Seng Indexes (50 premières valeurs, poids et secteur HSICS, fin de mois),
    # lue en observation (addendum 101) : publiée, hors des directions d'OMEGA (iShares 3115 refuse le serveur)
    'HSI': {'issuer': 'Hang Seng Indexes', 'etf': 'fiche mensuelle', 'format': 'hsi_factsheet', 'page': None,
            'download': 'https://www.hsi.com.hk/api/wsit-hsi-ddoc-ea-public-website-proxy/v1/content/gcs/download?'
                        'resource=%2Fpublic-website%2Fwebapp%2Ffactsheets%2Fen-hk%2Fhsi.pdf',
            'observation': True, 'ttl': 45 * 86400},
}
# Fonds lus par OMEGA : les autres sont publiés en observation (couverture, largeur), hors des directions
DIRECTION_FUNDS = [f for f, spec in FUNDS.items() if not spec.get('observation')]
# Suffixes de place Bloomberg → yFinance (places relevées dans le fichier de REMX)
_EXCHANGES = {'AU': '.AX', 'FP': '.PA', 'NA': '.AS', 'TT': '.TW', 'CN': '.TO', 'LN': '.L', 'GY': '.DE', 'JP': '.T',
              'KS': '.KS', 'SS': '.ST', 'IM': '.MI', 'BB': '.BR', 'NO': '.OL'}
# Doubles cotations : la ligne du fonds et celle de la table des acteurs sont la même société
ALIASES = {
    '1772.HK': '002460.SZ',     # Ganfeng Lithium : actions H (Hong Kong) et A (Shenzhen)
    'ALM': 'AII.TO',            # Almonty Industries : Nasdaq et Bourse de Toronto
}


def yf_ticker(bloomberg: str) -> Optional[str]:
    """Ticker yFinance d'un ticker Bloomberg du fichier (« LYC AU » → « LYC.AX », « 600111 C1 » → « 600111.SS »)."""
    text = str(bloomberg or '').strip()
    if not text:
        return None
    m = re.match(r'^(\d{6}) C[12]$', text)                 # actions A chinoises (Stock Connect)
    if m:
        return m.group(1) + ('.SS' if m.group(1)[0] == '6' else '.SZ')
    m = re.match(r'^(\S+) ([A-Z]{2})$', text)
    if m:
        code, place = m.groups()
        if place == 'HK':
            return code.zfill(4) + '.HK'
        return code + _EXCHANGES[place] if place in _EXCHANGES else None     # place inconnue : absent
    return text if re.match(r'^[A-Z.]+$', text) else None


def _percent(text) -> Optional[float]:
    m = re.match(r'^\s*(-?[\d.]+)\s*%\s*$', str(text or ''))
    return float(m.group(1)) if m else None


def parse_vaneck(content: bytes) -> Dict:
    """Positions d'un fichier quotidien de VanEck : date, actions (ticker, nom, FIGI, poids en %), liquidités."""
    import openpyxl
    sheet = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    rows = [r for r in sheet.iter_rows(values_only=True) if r and any(c not in (None, '') for c in r)]
    as_of = None
    m = re.search(r'(\d{2})/(\d{2})/(\d{4})', str(rows[0][0] if rows else ''))
    if m:
        as_of = f'{m.group(3)}-{m.group(1)}-{m.group(2)}'
    header = next((i for i, r in enumerate(rows) if r and r[0] == 'Number'), None)
    if header is None:
        raise ValueError('en-tête des positions introuvable')
    cols = {name: i for i, name in enumerate(rows[header])}
    holdings, other = [], 0.0
    for r in rows[header + 1:]:
        if not isinstance(r[0], int):
            continue
        weight = _percent(r[cols['% of Net Assets']])
        if weight is None:
            continue
        if r[cols['Asset Class']] == 'Stock':
            holdings.append({'ticker': str(r[cols['Ticker']]).strip(), 'name': str(r[cols['Holding Name']]).strip(),
                             'figi': str(r[cols['Identifier (FIGI)']]).strip() or None, 'weight': weight})
        else:
            other += weight
    return {'as_of': as_of, 'holdings': holdings, 'cash_and_other': round(other, 2)}


_MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'mär': 3, 'apr': 4, 'may': 5, 'mai': 5, 'jun': 6, 'jul': 7, 'aug': 8,
           'sep': 9, 'oct': 10, 'okt': 10, 'nov': 11, 'dec': 12, 'dez': 12}
# Place du fichier d'iShares → suffixe yFinance ; une place absente d'ici : pas de ticker (la valeur garde son secteur)
_ISHARES_PLACES = {'NASDAQ': '', 'NYSE': '', 'Cboe BZX': '', 'London Stock Exchange': '.L', 'Xetra': '.DE',
                   'Deutsche Börse AG': '.DE', 'Hong Kong Stock Exchange': '.HK'}
# Valeurs cotées hors de leur place d'origine dans un fichier (fichier d'EXS1 du 05/11/2026)
_ISHARES_ALIASES = {('Boerse Berlin', 'AIR'): 'AIR.PA'}       # Airbus, place de Berlin dans le fichier du DAX


def _as_of(text: str) -> Optional[str]:
    """Date d'un fichier d'iShares : « Nov 05, 2026 », « 05/Nov/2026 », « 05.Nov.2026 », « 05-Nov-2026 »."""
    m = re.search(r'([A-Za-zä]{3})[a-z]* (\d{1,2}), (\d{4})', text) or None
    if m:
        mon, day, year = m.groups()
    else:
        m = re.search(r'(\d{1,2})[./-]([A-Za-zä]{3})[a-z]*[./-](\d{4})', text)
        if not m:
            return None
        day, mon, year = m.groups()
    month = _MONTHS.get(mon.lower())
    return f'{year}-{month:02d}-{int(day):02d}' if month else None


def _number(text, german: bool) -> Optional[float]:
    t = str(text or '').strip()
    t = t.replace('.', '').replace(',', '.') if german else t.replace(',', '')
    try:
        return float(t)
    except ValueError:
        return None


def _ishares_yf(ticker: str, place: str) -> Optional[str]:
    if (place, ticker) in _ISHARES_ALIASES:
        return _ISHARES_ALIASES[(place, ticker)]
    if place not in _ISHARES_PLACES or not ticker or ticker == '-':
        return None
    if place == 'Hong Kong Stock Exchange':
        return ticker.zfill(4) + '.HK' if ticker.isdigit() else None
    return ticker.rstrip('.').replace(' ', '-').replace('.', '-') + _ISHARES_PLACES[place]


def parse_ishares(content: bytes) -> Dict:
    """Positions d'un fichier d'iShares (États-Unis, Royaume-Uni, Allemagne, Hong Kong) : date, actions (ticker,
    ticker yFinance, nom, secteur GICS, poids en %), le reste (liquidités, contrats à terme) à part."""
    from Flask.fluxStrategiques.materials.chain_sectors_gics import GERMAN_SECTORS
    lines = content.decode('utf-8-sig', 'replace').splitlines()
    header = next((i for i, line in enumerate(lines) if line.startswith(('Ticker,', 'Emittententicker,'))), None)
    if header is None:
        raise ValueError('en-tête des positions introuvable')
    dated = [line for line in lines[:header] if re.match(r'(?i)(fund holdings as of|fondsposition per)', line)]
    as_of = _as_of(dated[0]) if dated else None          # la ligne de la date des positions, pas celle de création
    rows = list(csv.reader(lines[header:]))
    cols = {name.strip(): i for i, name in enumerate(rows[0])}
    german = 'Gewichtung (%)' in cols

    def col(row, *names):
        i = next((cols[n] for n in names if n in cols), None)
        return row[i].replace('\xa0', ' ').strip() if i is not None and i < len(row) else None

    holdings, other = [], 0.0
    for r in rows[1:]:
        weight = _number(col(r, 'Weight (%)', 'Market Weight', 'Gewichtung (%)'), german)
        if weight is None:
            continue
        equity = col(r, 'Asset Class', 'Anlageklasse') in ('Equity', 'Aktien') and col(r, 'Type') in (None, 'EQUITY')
        if not equity:
            other += weight
            continue
        ticker, sector = col(r, 'Ticker', 'Emittententicker'), col(r, 'Sector', 'Sektor')
        holdings.append({'ticker': ticker, 'yf': _ishares_yf(ticker, col(r, 'Exchange', 'Börse')),
                         'name': col(r, 'Name'), 'sector': GERMAN_SECTORS.get(sector, sector) or None,
                         'weight': weight})
    return {'as_of': as_of, 'holdings': holdings, 'cash_and_other': round(other, 2)}


def parse_spdr(content: bytes) -> Dict:
    """Positions d'un fichier quotidien de SPDR (DIA) : date, actions (ticker, nom, poids en %) ; sans secteur."""
    import openpyxl
    sheet = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True).worksheets[0]
    rows = [r for r in sheet.iter_rows(values_only=True) if r and any(c not in (None, '') for c in r)]
    as_of = next((_as_of(str(r[1])) for r in rows if r[0] == 'Holdings:'), None)
    header = next((i for i, r in enumerate(rows) if r[0] == 'Name' and 'Weight' in r), None)
    if header is None:
        raise ValueError('en-tête des positions introuvable')
    cols = {name: i for i, name in enumerate(rows[header]) if name}
    holdings, other = [], 0.0
    for r in rows[header + 1:]:
        weight, ticker = r[cols['Weight']], str(r[cols['Ticker']] or '').strip()
        if not isinstance(weight, (int, float)):
            continue
        if not re.match(r'^[A-Z][A-Z.]*$', ticker):       # liquidités (« - ») et lignes sans valeur
            other += float(weight)
            continue
        holdings.append({'ticker': ticker, 'yf': ticker.replace('.', '-'), 'name': str(r[cols['Name']]).strip(),
                         'sector': None, 'weight': float(weight)})
    return {'as_of': as_of, 'holdings': holdings, 'cash_and_other': round(other, 2)}


# Référence GICS statique et millésimée (décision de l'auteur du 08/11/2026, option A) : ticker → secteur, tirée d'un
# fichier d'iShares (IVV, S&P 500) ; régénérée depuis une machine qu'iShares accepte :
#   python -m Flask.lib.fund_holdings gics-reference <fichier IVV.csv>
GICS_REFERENCE = {'gics_us': 'Flask/fluxStrategiques/materials/gics_reference_us.json'}


def gics_reference(name: str = 'gics_us') -> Optional[Dict]:
    """Référence GICS {source, as_of, sectors: {ticker: secteur}} ; None si le fichier manque."""
    import json
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        with open(os.path.join(root, GICS_REFERENCE[name]), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError, KeyError):
        return None


def build_gics_reference(ishares_csv: bytes) -> Dict:
    """Référence GICS tirée d'un fichier de positions d'iShares (secteur de chaque action, par ticker yFinance)."""
    out = parse_ishares(ishares_csv)
    sectors = {h['yf']: h['sector'] for h in out['holdings'] if h.get('yf') and h.get('sector')}
    return {'source': 'iShares, fichier de positions (secteurs GICS)', 'as_of': out['as_of'],
            'sectors': dict(sorted(sectors.items()))}


def fill_sectors(payload: Dict, reference: Optional[Dict]) -> Dict:
    """Secteur des positions d'un fichier qui n'en a pas (SPDR), pris dans la référence GICS par ticker ; sans
    référence, ou un ticker absent de la référence : sans secteur. La date de la référence est publiée avec les
    positions (`sectors_as_of`)."""
    sectors = (reference or {}).get('sectors') or {}
    for h in payload['holdings']:
        h['sector'] = h.get('sector') or sectors.get(h.get('yf'))
    payload['sectors_as_of'] = (reference or {}).get('as_of')
    return payload


_HSI_LINE = re.compile(r'^(\d{4}) ([A-Z]{2}[A-Z0-9]{9}\d) (.+?) (' + '|'.join(
    re.escape(s) for s in ('Financials', 'Information Technology', 'Consumer Discretionary', 'Consumer Staples',
                           'Healthcare', 'Telecommunications', 'Energy', 'Materials', 'Industrials', 'Utilities',
                           'Properties & Construction', 'Conglomerates')) + r') .*? (\d+\.\d{2})$')


def parse_hsi_factsheet(content: bytes) -> Dict:
    """Fiche mensuelle du Hang Seng Index : date (« as at »), 50 premières valeurs (code, ISIN, nom, secteur HSICS
    et son libellé GICS, poids en %). Le reste de l'indice n'y figure pas : publié comme non couvert, jamais réparti."""
    import pypdf
    from Flask.fluxStrategiques.materials.chain_sectors_gics import HSICS_SECTORS
    text = '\n'.join(page.extract_text() or '' for page in pypdf.PdfReader(io.BytesIO(content)).pages)
    start = text.find('CONSTITUENTS')
    if start < 0:
        raise ValueError('tableau des composantes introuvable')
    m = re.search(r'as at (\d{1,2} [A-Za-z]{3} \d{4})', text)
    as_of = _as_of(m.group(1).replace(' ', '-')) if m else None
    holdings = []
    for line in text[start:].splitlines():
        hit = _HSI_LINE.match(line.strip())
        if hit:
            code, isin, name, hsics, weight = hit.groups()
            holdings.append({'ticker': code, 'yf': code + '.HK', 'isin': isin, 'name': name.strip(),
                             'sector_provider': hsics, 'sector': HSICS_SECTORS[hsics], 'weight': float(weight)})
    listed = round(sum(h['weight'] for h in holdings), 2)
    return {'as_of': as_of, 'holdings': holdings, 'cash_and_other': None, 'unlisted_weight': round(100 - listed, 2)}


def turnover(previous: Optional[Dict], current: Dict) -> Optional[float]:
    """Écart entre deux compositions (moitié de la somme des écarts de poids, en points), mesuré d'une fiche à la
    suivante : il dira si des poids vieux d'un mois peuvent entrer dans un calcul. None sans fiche précédente."""
    if not previous or not previous.get('holdings') or previous.get('as_of') == current.get('as_of'):
        return None
    old = {h['ticker']: h['weight'] for h in previous['holdings']}
    new = {h['ticker']: h['weight'] for h in current['holdings']}
    return round(sum(abs(new.get(k, 0.0) - old.get(k, 0.0)) for k in set(old) | set(new)) / 2, 2)


_PARSERS = {'vaneck': parse_vaneck, 'ishares': parse_ishares, 'spdr': parse_spdr, 'hsi_factsheet': parse_hsi_factsheet}


def fetch(fund: str, session) -> Dict:
    """Fichier des positions du jour : la page du fonds d'abord (elle pose les cookies de session), puis le
    téléchargement."""
    spec = FUNDS[fund]
    session.headers.setdefault('User-Agent', 'Mozilla/5.0')
    if spec.get('page'):
        session.get(spec['page'], timeout=60)
    resp = session.get(spec['download'], timeout=60)
    magic = {'vaneck': b'PK', 'spdr': b'PK', 'hsi_factsheet': b'%PDF'}.get(spec['format'])
    if resp.status_code != 200 or (magic and not resp.content.startswith(magic)):
        raise ValueError(f"{spec['issuer']} : HTTP {resp.status_code}, pas de fichier de positions")
    out = _PARSERS[spec['format']](resp.content)
    if not out['holdings']:
        raise ValueError(f"{spec['issuer']} : fichier sans position")
    return dict(out, fund=fund, issuer=spec['issuer'], etf=spec.get('etf', fund), source=spec['download'])


def _sites(actor: Dict) -> Optional[List[Tuple[str, float]]]:
    """(pays, part) des sites d'un acteur à plusieurs mines : la part est celle de sa production mesurée (champ
    `sites`, avec `sites_measure` : unité, période, source). None si une production manque : la répartition n'est pas
    établie (règle 8)."""
    sites = actor.get('sites') or []
    outputs = [s.get('output') for s in sites]
    if not sites or any(not isinstance(o, (int, float)) or o < 0 for o in outputs) or not sum(outputs):
        return None
    total = sum(outputs)
    return [(s['country'], o / total) for s, o in zip(sites, outputs)]


def basket(payload: Optional[Dict]) -> Optional[Dict]:
    """Positions couvertes par la table des acteurs : [(matériau, rôle, pays, poids en fraction du fonds)], et la part
    non couverte. Une société à plusieurs sites répartit son poids selon leur production (décision de l'auteur du
    07/11/2026) ; deux entrées d'une même société pour un même matériau, sans répartition, compteraient son poids deux
    fois : ce matériau reste non lu pour elle (`ambiguous`). None sans positions."""
    if not isinstance(payload, dict) or not payload.get('holdings'):
        return None
    from Flask.fluxStrategiques.materials.actors_criticality import ACTORS_CRITICALITY
    from Flask.lib.omega_directions import _PRODUCTION_COUNTRY
    entries: Dict[Tuple[str, str], List[Dict]] = {}
    for mat, actors in ACTORS_CRITICALITY.items():
        for a in actors:
            if a.get('ticker_yf'):
                entries.setdefault((a['ticker_yf'], mat), []).append(a)
    by_ticker: Dict[str, List[Tuple[str, str, str, float]]] = {}
    ambiguous = []
    for (ticker, mat), actors in entries.items():
        if len(actors) > 1:
            ambiguous.append({'ticker': ticker, 'material': mat})
            continue
        a = actors[0]
        if a.get('sites'):
            sites = _sites(a)
            if sites is None:
                ambiguous.append({'ticker': ticker, 'material': mat})
                continue
        else:
            sites = [(_PRODUCTION_COUNTRY.get(ticker, a.get('country')), 1.0)]
        by_ticker.setdefault(ticker, []).extend((mat, a.get('role'), cc, share) for cc, share in sites)
    covered, uncovered, signed = [], [], []
    for h in payload['holdings']:
        yf = h['yf'] if 'yf' in h else yf_ticker(h['ticker'])
        actor = ALIASES.get(yf, yf)
        roles = by_ticker.get(actor) if actor else None
        signed.append({mat for mat, *_ in roles or ()})
        if roles:
            covered += [(mat, role, country, h['weight'] / 100 * share) for mat, role, country, share in roles]
        else:
            uncovered.append({'ticker': h['ticker'], 'name': h['name'], 'weight': h['weight']})
    covered_weight = sum(h['weight'] for h in payload['holdings']) - sum(u['weight'] for u in uncovered)
    return {'as_of': payload.get('as_of'), 'positions': covered, 'coverage': round(covered_weight / 100, 4),
            'uncovered': uncovered, 'ambiguous': ambiguous, 'sector_width': _sector_width(payload['holdings'], signed)}


def _sector_width(holdings: List[Dict], signed: List[set]) -> Dict[str, float]:
    """Largeur sectorielle d'un indice, par matériau : poids des valeurs dont le secteur GICS est celui d'une chaîne
    d'usage du matériau, hors des valeurs que la table des acteurs relie déjà à ce matériau (elles ont un sens). Une
    borne haute de l'exposition, jamais un sens (addendum 97). Vide pour un fonds sans secteurs (REMX)."""
    if not any(h.get('sector') for h in holdings):
        return {}
    from Flask.fluxStrategiques.materials.chain_sectors_gics import material_gics
    from Flask.fluxStrategiques.materials.dependency_chains import DEPENDENCY_CHAINS
    out = {}
    for mat in DEPENDENCY_CHAINS:
        sectors = material_gics(mat)
        width = sum(h['weight'] for h, s in zip(holdings, signed) if h.get('sector') in sectors and mat not in s)
        if width:
            out[mat] = round(width / 100, 4)
    return out


if __name__ == '__main__':
    import json
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == 'gics-reference':
        with open(sys.argv[2], 'rb') as f:
            ref = build_gics_reference(f.read())
        with open(GICS_REFERENCE['gics_us'], 'w', encoding='utf-8') as f:
            json.dump(ref, f, ensure_ascii=False, indent=0)
            f.write('\n')
        print(f"{GICS_REFERENCE['gics_us']} : {len(ref['sectors'])} tickers au {ref['as_of']}")
    else:
        print('usage : python -m Flask.lib.fund_holdings gics-reference <fichier IVV.csv>')
