"""
Flask/modules/archive/prices.py
Enregistreur de prix quotidiens : cours journaliers (ouverture, plus haut, plus bas, clôture, clôture ajustée, volume) des actifs
déclarés, inscrits dans PostgreSQL (`series_archive`, source `prices:yfinance`, une ligne par actif et par séance), avec un
RATTRAPAGE DE LA PÉRIODE MAXIMALE que le fournisseur donne pour chaque actif (souvent plusieurs décennies pour un indice).

Pourquoi : le seul historique de prix du dépôt, `ticker_history_*`, couvre un an, est réécrit à chaque amorçage et n'est lu que
par le tableau de bord. Les références des signaux de marché (corrélations sur 63 jours, percentile sur un an, rendements en
écarts) et toute étude sur longue durée demandent une série longue, stable, sauvegardée avec le reste de la base.

Principes
- Univers DÉCLARÉ (`UNIVERSE`) : tout ce que la plateforme lit déjà (catalogues du connecteur yFinance, proxys boursiers des
  matériaux, largeur de marché, actifs du Trade-Bot) plus le contexte nécessaire aux signaux de marché (volatilité, taux, dollar,
  crédit). Un test de contrat vérifie que chaque symbole lu ailleurs est dans l'univers. À chaque passage s'y ajoutent les actifs
  du registre du Trade-Bot et les tickers des chaînes de valeur (`dynamic_assets`) : l'inertie mesurée de la v2.2 lit leur série.
- Un actif sans aucune séance archivée est RATTRAPÉ en entier (`period='max'`) ; les autres reprennent quelques jours avant leur
  dernière séance (`OVERLAP_DAYS`) pour recevoir les corrections. Une resynchronisation complète hebdomadaire (`full=True`) récupère
  aussi les révisions de la clôture ajustée (dividendes, fractionnements), qui réécrivent tout le passé d'un actif.
- Idempotent : la clé d'unicité est (source, actif, jour) ; rejouer ne crée aucun doublon, et une valeur corrigée par le
  fournisseur met la ligne à jour.
- Une séance dont la date est celle du jour (UTC) est marquée `partial` : elle est réécrite à l'exécution suivante. Les lecteurs
  qui veulent des séances closes écartent `partial`.
- Un cours négatif est une donnée valide (pétrole WTI, 20 avril 2020) : on ne rejette que l'absent, le non numérique et l'infini.
- Quota : un jeton `yfinance` du gouverneur par actif interrogé ; quota épuisé = arrêt propre, les actifs restants (ceux sans
  historique d'abord) sont repris au passage suivant. Jamais de valeur inventée.
- Un actif en échec n'arrête ni les autres ni le passage ; l'état est publié dans Redis (`prices:status`).
"""

import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from Flask.modules.archive.store import Row

logger = logging.getLogger(__name__)

SOURCE = 'prices:yfinance'
KEY_STATUS = 'prices:status'
STATUS_TTL = 3 * 86400
OVERLAP_DAYS = 7
MAX_CALLS_PER_MINUTE = 60        # plafond de débit vers le fournisseur (pas de quota formel : choix prudent, à ajuster)
PAUSE_S = 60.0 / MAX_CALLS_PER_MINUTE   # pause entre deux actifs : 1 s (avant : 0,4 s, soit jusqu'à 150 appels par minute)
MAX_SECONDS = 1500               # au-delà, arrêt propre ; le reste est repris au passage suivant
MIN_YEAR = 1900
FIELDS = ('open', 'high', 'low', 'close', 'adj_close', 'volume')


@dataclass(frozen=True)
class Asset:
    symbol: str
    name: str
    family: str          # index | volatility | rates | fx | crypto | commodity | etf | equity


def _assets(family: str, items: Iterable[Tuple[str, str]]) -> Tuple[Asset, ...]:
    return tuple(Asset(symbol, name, family) for symbol, name in items)


_FREIGHT_BASKETS = (
    ('ZIM', 'ZIM Integrated Shipping'), ('MAERSK-B.CO', 'A.P. Moller-Maersk'), ('HLAG.DE', 'Hapag-Lloyd'),
    ('1919.HK', 'COSCO Shipping Holdings'), ('2603.TW', 'Evergreen Marine'),
    ('BEZ.L', 'Beazley'), ('HSX.L', 'Hiscox'), ('LRE.L', 'Lancashire Holdings'), ('MUV2.DE', 'Munich Re'),
    ('SREN.SW', 'Swiss Re'), ('HNR1.DE', 'Hannover Re'),
    ('WKC', 'World Kinect'), ('RUI.PA', 'Rubis'), ('SUN', 'Sunoco'), ('VPK.AS', 'Vopak'),
)

UNIVERSE: Tuple[Asset, ...] = (
    _assets('index', (
        ('^GSPC', 'S&P 500'), ('^DJI', 'Dow Jones'), ('^IXIC', 'Nasdaq Composite'), ('^NDX', 'Nasdaq 100'),
        ('^RUT', 'Russell 2000'), ('^FCHI', 'CAC 40'), ('^GDAXI', 'DAX'), ('^FTSE', 'FTSE 100'), ('^STOXX50E', 'Euro Stoxx 50'),
        ('^N225', 'Nikkei 225'), ('^HSI', 'Hang Seng'), ('000001.SS', 'Shanghai Composite'), ('000300.SS', 'CSI 300'), ('399001.SZ', 'Shenzhen Component'),
        ('^KS11', 'KOSPI'), ('^NSEI', 'Nifty 50'),
        # Étude d'événements multi-blocs (brouillon de protocole, archive/protocols) : séries longues de la première vague,
        # vérifiées dans Yahoo le 10/11/2026 (premières séances : 07/1997 pour les trois)
        ('^BSESN', 'Sensex'), ('XU100.IS', 'BIST 100'), ('^TWII', 'TAIEX'),
    )) +
    _assets('volatility', (('^VIX', 'VIX'), ('^VIX3M', 'VIX 3 mois'))) +
    _assets('rates', (
        ('^IRX', 'Rendement des bons du Trésor à 13 semaines'), ('^FVX', 'Rendement US 5 ans'), ('^TNX', 'Rendement US 10 ans'),
        ('^TYX', 'Rendement US 30 ans'),
    )) +
    _assets('fx', (
        ('DX-Y.NYB', 'Indice dollar'), ('EURUSD=X', 'EUR/USD'), ('EURGBP=X', 'EUR/GBP'), ('EURJPY=X', 'EUR/JPY'),
        ('USDJPY=X', 'USD/JPY'), ('USDCNY=X', 'USD/CNY'), ('USDCHF=X', 'USD/CHF'), ('GBPUSD=X', 'GBP/USD'),
        # Franc suisse contre l'euro : la valeur refuge par excellence (espace de marché du moteur de motifs, phase 2)
        ('EURCHF=X', 'EUR/CHF'),
        # Changes des pays des crises interétatiques (protocole conflict_channels, décision de l'auteur du 14/11/2026) ;
        # symboles essayés le 14/11/2026 : séries depuis 2002-2005, journée de Londres (Europe/London)
        ('USDTRY=X', 'USD/TRY'), ('USDINR=X', 'USD/INR'), ('USDTWD=X', 'USD/TWD'), ('USDKRW=X', 'USD/KRW'),
        ('USDPKR=X', 'USD/PKR'), ('USDKZT=X', 'USD/KZT'), ('USDPHP=X', 'USD/PHP'),
    )) +
    _assets('crypto', (
        ('BTC-USD', 'Bitcoin'), ('ETH-USD', 'Ether'), ('BNB-USD', 'BNB'), ('XRP-USD', 'XRP'), ('ADA-USD', 'Cardano'),
        ('SOL-USD', 'Solana'), ('DOT-USD', 'Polkadot'),
    )) +
    _assets('commodity', (
        ('GC=F', 'Or'), ('SI=F', 'Argent'), ('PL=F', 'Platine'), ('PA=F', 'Palladium'), ('HG=F', 'Cuivre'),
        ('CL=F', 'Pétrole WTI'), ('BZ=F', 'Pétrole Brent'), ('NG=F', 'Gaz naturel'), ('ZW=F', 'Blé'), ('ZC=F', 'Maïs'),
        # Gaz européen (test prospectif des grandes guerres, décision de l'auteur du 15/11/2026) : contrat « Dutch TTF »
        # du NYMEX chez Yahoo, essayé le 15/11/2026 : séances depuis le 23/10/2017, journée de New York, en euros
        ('TTF=F', 'Gaz naturel européen (TTF)'),
        ('ZS=F', 'Soja'), ('ZO=F', 'Avoine'), ('KE=F', "Blé d'hiver de Kansas"), ('ZM=F', 'Tourteau de soja'), ('ZL=F', 'Huile de soja'),
        ('CC=F', 'Cacao'), ('KC=F', 'Café'), ('CT=F', 'Coton'), ('SB=F', 'Sucre'), ('OJ=F', "Jus d'orange"),
    )) +
    _assets('etf', (
        ('SPY', 'SPDR S&P 500'), ('RSP', 'S&P 500 équipondéré'), ('QQQ', 'Invesco QQQ'), ('EEM', 'Émergents'),
        ('TLT', 'Obligations US 20 ans +'), ('IEF', 'Obligations US 7-10 ans'), ('HYG', 'Obligations à haut rendement'),
        ('LQD', 'Obligations de qualité'), ('GLD', "SPDR Or"), ('URA', 'Uranium'), ('LIT', 'Lithium et batteries'),
        ('REMX', 'Terres rares'), ('BATT', 'Batteries'), ('COPX', 'Mines de cuivre'), ('PICK', 'Mines diversifiées'),
        ('SMH', 'Semi-conducteurs'), ('SOXX', 'Semi-conducteurs iShares'),
        # Facteurs du modèle organisationnel (Trade-Bot v2.2) : le système mondial et les groupes (secteurs)
        ('ACWI', 'MSCI ACWI (marché mondial)'), ('XLK', 'Secteur technologie'), ('XLE', 'Secteur énergie'),
        ('XLF', 'Secteur finance'), ('XLV', 'Secteur santé'), ('XLY', 'Consommation cyclique'), ('XLP', 'Consommation de base'),
        ('XLI', 'Secteur industrie'), ('XLU', 'Services aux collectivités'), ('XLB', 'Secteur matériaux'),
        ('XLRE', 'Secteur immobilier'), ('XLC', 'Services de communication'), ('ITA', 'Aéronautique et défense'),
        ('DBA', 'Matières premières agricoles'),
        # ETF sectoriels des onglets de la Console du tableau de bord (mini-courbes : une série absente affiche « n/d »)
        ('XAR', 'Aérospatiale et défense (SPDR)'), ('PPA', 'Aérospatiale et défense (Invesco)'), ('VGT', 'Technologie (Vanguard)'),
        ('IBB', 'Biotechnologie'), ('MOO', 'Agrobusiness'),
        # Moteur de motifs v2 : fret vrac sec (variation sur 5 séances ; ce n'est pas le fret conteneurs)
        ('BDRY', 'Breakwave Dry Bulk Shipping (fret vrac sec)'),
    )) +
    _assets('equity', (
        ('MP', 'MP Materials'), ('LYSDY', 'Lynas Rare Earths (ADR)'), ('LYC.AX', 'Lynas Rare Earths'), ('ALB', 'Albemarle'),
        ('SQM', 'SQM'), ('TSM', 'TSMC'), ('ASML', 'ASML'), ('NVDA', 'NVIDIA'), ('INTC', 'Intel'), ('FCX', 'Freeport-McMoRan'),
        ('FSLR', 'First Solar'), ('WOLF', 'Wolfspeed'), ('ATI', 'ATI'), ('CCJ', 'Cameco'), ('RIO', 'Rio Tinto'), ('VALE', 'Vale'),
        ('TROX', 'Tronox'), ('QRVO', 'Qorvo'), ('SWKS', 'Skyworks'), ('AII.TO', 'Almonty Industries'),
        ('LGO.TO', 'Largo'), ('VNP.TO', '5N Plus'),
        # Kazakhstan, étude multi-blocs : l'indice KASE est absent de Yahoo ; deux certificats cotés à Londres servent
        # d'approximations NOMMÉES du marché kazakh, jamais d'« indice » (décision de l'auteur du 10/11/2026 ; premières
        # séances dans Yahoo : 12/2006 et 11/2018)
        ('HSBK.IL', 'Halyk Bank (certificats, Londres)'), ('KAP.IL', 'Kazatomprom (certificats, Londres)'),
    )) +
    # Actions individuelles des onglets sectoriels de la Console (mini-courbes) : énergie, matériaux, alimentation, armement,
    # technologie, santé
    _assets('equity', (
        ('XOM', 'Exxon Mobil'), ('TTE', 'TotalEnergies (ADR)'), ('BP', 'BP (ADR)'), ('SLB', 'SLB'),
        ('NEM', 'Newmont'), ('AA', 'Alcoa'),
        ('ADM', 'Archer-Daniels-Midland'), ('BG', 'Bunge'), ('DE', 'Deere'),
        ('LMT', 'Lockheed Martin'), ('RTX', 'RTX'), ('NOC', 'Northrop Grumman'), ('BA', 'Boeing'), ('LHX', 'L3Harris'),
        ('AAPL', 'Apple'), ('MSFT', 'Microsoft'), ('AMD', 'AMD'),
        ('JNJ', 'Johnson & Johnson'), ('PFE', 'Pfizer'), ('UNH', 'UnitedHealth'), ('ABBV', 'AbbVie'), ('MRK', 'Merck'),
    )) +
    # S3b-bis : armateurs conteneurs, assureurs maritimes et réassureurs, distributeurs de carburant (indice de tension
    # du fret et ses canaux d'observation, Flask/modules/economic/freight_tension.py)
    _assets('equity', _FREIGHT_BASKETS)
)

BY_SYMBOL: Dict[str, Asset] = {a.symbol: a for a in UNIVERSE}

# --- univers dynamique (Trade-Bot v2.2) ------------------------------------------------------------------------------------
# L'inertie de chaque actif se mesure sur sa propre série : les actifs du registre (découverts au fil de l'eau) et ceux des
# chaînes de valeur doivent être archivés comme le reste. Ils s'ajoutent à l'univers déclaré à chaque passage.

_SYMBOL_RE = re.compile(r'[\^A-Z0-9.=\-]{1,20}')
_FAMILY_BY_CLASS = {
    'equity_index': 'index', 'stock': 'equity', 'strategic_stock': 'equity', 'equity': 'equity',
    'etf': 'etf', 'etf_sector': 'etf', 'etf_strategic': 'etf', 'commodity': 'commodity', 'commodity_future': 'commodity',
    'forex': 'fx', 'forex_index': 'fx', 'crypto': 'crypto',
}


def family_of(symbol: str, asset_class: str = '') -> str:
    """Famille d'archive d'un symbole : par la classe du Trade-Bot si elle est connue, sinon par l'écriture Yahoo."""
    if asset_class in _FAMILY_BY_CLASS:
        return _FAMILY_BY_CLASS[asset_class]
    if symbol.endswith('=F'):
        return 'commodity'
    if symbol.endswith('=X'):
        return 'fx'
    if symbol.endswith('-USD'):
        return 'crypto'
    if symbol.startswith('^'):
        return 'index'
    return 'equity'


def dynamic_assets(tracked: Optional[dict] = None, chain_symbols: Optional[Iterable[str]] = None) -> Tuple[Asset, ...]:
    """Actifs suivis par le Trade-Bot (registre compris) et tickers des chaînes de valeur absents de l'univers déclaré.
    Une source illisible n'arrête rien : elle n'ajoute simplement rien."""
    if tracked is None:
        try:
            from Flask.modules.tradebot.config import get_tracked_assets
            tracked = get_tracked_assets()
        except Exception as exc:
            logger.warning('[PRIX] actifs du Trade-Bot illisibles : %s', exc)
            tracked = {}
    if chain_symbols is None:
        try:
            from Flask.lib.value_chains import tickers
            chain_symbols = tickers()
        except Exception as exc:
            logger.warning('[PRIX] chaînes de valeur illisibles : %s', exc)
            chain_symbols = ()
    from Flask.modules.tradebot.market_hours import yf_symbol
    found: Dict[str, Asset] = {}
    for asset_id, cfg in (tracked or {}).items():
        symbols = (cfg or {}).get('tickers') or []
        # Codes AKShare des indices chinois (sh000001) : leur symbole yFinance (000001.SS) ; jusqu'ici SH000001 et SH000300
        # étaient demandés chaque nuit au fournisseur, en échec (« possibly delisted »)
        symbol = yf_symbol(symbols[0]) if symbols else ''
        if symbol and symbol not in BY_SYMBOL and _SYMBOL_RE.fullmatch(symbol):
            found.setdefault(symbol, Asset(symbol, str(cfg.get('label') or asset_id)[:80], family_of(symbol, cfg.get('class', ''))))
    for symbol in chain_symbols or ():
        symbol = str(symbol).strip().upper()
        if symbol and symbol not in BY_SYMBOL and _SYMBOL_RE.fullmatch(symbol):
            found.setdefault(symbol, Asset(symbol, symbol, family_of(symbol)))
    return tuple(found[s] for s in sorted(found))


# --- lecture des barres du fournisseur -----------------------------------------------------------------------------------

def _number(value) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_bar(bar: dict) -> Optional[Tuple[date, dict]]:
    """(jour, valeurs) d'une barre `{date, open, high, low, close, adj_close, volume}`, ou None si elle est inutilisable :
    date illisible ou hors bornes, clôture absente. Les autres champs absents valent None."""
    raw = bar.get('date')
    try:
        day = raw if isinstance(raw, date) and not isinstance(raw, datetime) else datetime.strptime(str(raw)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None
    if not MIN_YEAR <= day.year <= date.today().year + 1:
        return None
    values = {name: _number(bar.get(name)) for name in FIELDS}
    if values['close'] is None:
        return None
    if values['volume'] is not None:
        values['volume'] = int(values['volume'])
    return day, values


def bars_from_frame(frame) -> List[dict]:
    """Barres à partir d'un DataFrame de `yfinance.Ticker.history` (index = séance, éventuellement avec fuseau ; colonnes Open,
    High, Low, Close, Adj Close si `auto_adjust=False`, Volume). Vide ou None : liste vide. La date de séance est celle de l'index
    (date locale de la place, minuit), sans conversion de fuseau."""
    if frame is None or getattr(frame, 'empty', True):
        return []
    bars = []
    for stamp, row in frame.iterrows():
        bars.append({'date': stamp.date() if hasattr(stamp, 'date') else str(stamp)[:10],
                     'open': row.get('Open'), 'high': row.get('High'), 'low': row.get('Low'), 'close': row.get('Close'),
                     'adj_close': row.get('Adj Close'), 'volume': row.get('Volume')})
    return bars


def yfinance_fetch(symbol: str, start: Optional[date] = None, timeout: int = 60) -> List[dict]:
    """Séances quotidiennes d'un actif : tout l'historique si `start` est None, sinon depuis `start`. Non ajustées
    (`auto_adjust=False`) : la clôture ajustée est conservée à part."""
    import yfinance as yf

    ticker = yf.Ticker(symbol)
    options = dict(interval='1d', auto_adjust=False, actions=False, timeout=timeout, raise_errors=True)
    frame = ticker.history(period='max', **options) if start is None else ticker.history(start=start.isoformat(), **options)
    return bars_from_frame(frame)


# --- passage -----------------------------------------------------------------------------------------------------------------

def rows_from_bars(symbol: str, bars: Iterable[dict], today: date) -> Tuple[List[Row], int]:
    """(lignes, barres écartées). Une séance datée d'aujourd'hui (UTC) ou plus tard est provisoire."""
    rows, rejected = [], 0
    for bar in bars:
        parsed = parse_bar(bar)
        if parsed is None:
            rejected += 1
            continue
        day, values = parsed
        if day >= today:
            values = dict(values, partial=True)
        rows.append(Row(SOURCE, symbol, datetime(day.year, day.month, day.day, tzinfo=timezone.utc), 'day', values))
    return rows, rejected


def plan(universe: Iterable[Asset], latest: Dict[str, datetime], full: bool = False) -> List[Tuple[Asset, Optional[date]]]:
    """(actif, début) dans l'ordre de travail : d'abord les actifs sans séance archivée (rattrapage complet, début None),
    puis les plus en retard. `full` : tout l'univers en rattrapage complet (resynchronisation), les sans-historique d'abord."""
    work = []
    for asset in universe:
        last = latest.get(asset.symbol)
        if full or last is None:
            work.append((asset, None, last))
        else:
            work.append((asset, last.date() - timedelta(days=OVERLAP_DAYS), last))
    work.sort(key=lambda w: (w[2] is not None, w[2] or datetime.min.replace(tzinfo=timezone.utc), w[0].symbol))
    return [(asset, start) for asset, start, _ in work]


def run(store, fetch: Callable[[str, Optional[date]], List[dict]] = yfinance_fetch,
        allow: Optional[Callable[[], bool]] = None, universe: Iterable[Asset] = UNIVERSE, now: Optional[datetime] = None,
        full: bool = False, sleep: Callable[[float], None] = time.sleep, max_seconds: float = MAX_SECONDS) -> dict:
    """Un passage. `fetch(symbole, début)` rend des barres ; `allow()` consomme un jeton de quota (None : illimité)."""
    started = time.monotonic()
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(timezone.utc).date()
    report = {'generated_at': now.isoformat(), 'ok': True, 'error': None, 'full': full, 'assets': {}, 'errors': [], 'stopped': None,
              'counts': {'ok': 0, 'no_data': 0, 'error': 0, 'skipped': 0}, 'bars': 0, 'inserted': 0, 'updated': 0, 'unchanged': 0}
    universe = list(universe)
    try:
        latest = store.latest_by_key(SOURCE)
    except Exception as exc:
        report.update(ok=False, error=f'lecture de l\'archive : {type(exc).__name__}: {exc}'[:200])
        return report
    work = plan(universe, latest, full)
    fetched = 0
    for asset, start in work:
        info = report['assets'][asset.symbol] = {'status': 'skipped', 'family': asset.family, 'backfill': start is None, 'bars': 0,
                                                  'inserted': 0, 'updated': 0, 'unchanged': 0, 'rejected': 0, 'first': None,
                                                  'last': None, 'error': None}
        if report['stopped']:
            report['counts']['skipped'] += 1
            continue
        if time.monotonic() - started > max_seconds:
            report['stopped'] = 'delai'
        elif allow is not None and not allow():
            report['stopped'] = 'quota'
        if report['stopped']:
            report['counts']['skipped'] += 1
            continue
        if fetched:
            sleep(PAUSE_S)
        fetched += 1
        try:
            bars = fetch(asset.symbol, start)
            rows, info['rejected'] = rows_from_bars(asset.symbol, bars or [], today)
            if not rows:
                info['status'] = 'no_data'
                report['counts']['no_data'] += 1
                continue
            written = store.upsert_many(rows)
        except Exception as exc:
            info.update(status='error', error=f'{type(exc).__name__}: {exc}'[:200])
            report['counts']['error'] += 1
            report['errors'].append(f'{asset.symbol} : {info["error"]}')
            logger.warning('[PRIX] %s : %s', asset.symbol, exc)
            continue
        days = sorted(r.ts for r in rows)
        info.update(status='ok', bars=len(rows), first=days[0].date().isoformat(), last=days[-1].date().isoformat(),
                    **{k: written[k] for k in ('inserted', 'updated', 'unchanged')})
        report['counts']['ok'] += 1
        for name in ('inserted', 'updated', 'unchanged'):
            report[name] += written[name]
        report['bars'] += len(rows)
    if report['counts']['error'] or report['stopped']:
        report['ok'] = False
        report['error'] = (report['errors'][0] if report['errors'] else None) or f"arrêt : {report['stopped']}"
    report['seconds'] = round(time.monotonic() - started, 1)
    return report


def run_and_publish(store=None, fetch=yfinance_fetch, allow=None, sink: Optional[Callable] = None, now=None, full: bool = False,
                    **kwargs) -> dict:
    if store is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()
    if allow is None:
        allow = _governor_allows
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    if 'universe' not in kwargs:
        kwargs['universe'] = UNIVERSE + dynamic_assets()
    report = run(store, fetch=fetch, allow=allow, now=now, full=full, **kwargs)
    try:
        sink(KEY_STATUS, report, STATUS_TTL)
    except Exception as exc:
        logger.warning('[PRIX] état non publié : %s', exc)
    return report


def _governor_allows() -> bool:
    from Flask.modules.tradebot.quota_governor import may_call
    return may_call('yfinance')
