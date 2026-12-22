"""
Anomalies de cours des matières stratégiques -> GeoJSON de la couche « Anomalies marché » de /map.

Historique (AUDIT_CARTE_2026-10.md) : lot 1 — la tâche Celery créait l'indicateur sans client yFinance puis lisait
les catalogues sous de mauvais noms : GeoJSON vide. Réparé en gardant la méthode d'origine pour que la couche vive
(« réparer le branchement d'abord, revoir la méthode ensuite »). Lot 3 (A2) — la méthode est revue ici.

Pourquoi l'ancienne méthode était inutilisable (mesuré) : elle comparait le NIVEAU du cours du jour à la moyenne des
20 jours précédents (z-score sur les niveaux, seuil 1,2). Un cours qui évolue a un niveau fortement autocorrélé :
sur une marche aléatoire sans aucune nouvelle, **46 % des séries sont « anormales » un jour donné** (simulation,
rendements à queues lourdes) — et la production signalait 8 matériaux sur 16, soit la moitié. De plus, seul le
premier proxy était analysé alors que le popup les annonçait tous.

Méthode actuelle : « le mouvement d'AUJOURD'HUI est-il hors de la norme de CE cours ? »
  1. rendement logarithmique journalier de chaque proxy boursier ;
  2. z ROBUSTE contre le comportement de l'année écoulée (≈ 250 séances précédentes) :
         z = (r_jour − médiane) / (1,4826 × MAD)        MAD = médiane des écarts absolus à la médiane
     (la médiane et la MAD ne sont presque pas faussées par les chocs passés, contrairement à la moyenne et à
     l'écart-type : sur des rendements à queues lourdes, ceux-ci sous-estimeraient l'anormalité d'un vrai choc) ;
  3. UN seul seuil, |z| ≥ 3,5 (Iglewicz & Hoaglin, 1993, « z modifié ») ; taux de fausses alertes attendu par
     proxy et par jour, mesuré par simulation : ≈ 1,7 % (rendements de type Student à 5 degrés de liberté), ≈ 2,8 %
     (3 degrés, cas très défavorable) — soit environ 0,5 alerte parasite par jour pour une trentaine de proxys,
     contre la moitié des matériaux avant ;
  4. un matériau = la MÉDIANE des z de ses proxys (jamais un proxy isolé quand il y en a plusieurs) ; le détail par
     proxy est dans chaque point (popup).

Limites à connaître (affichées dans le popup et le document d'audit) :
  - le « cours du matériau » est celui d'un proxy boursier (action minière ou ETF), jamais celui du métal : la carte
    montre une EXPOSITION des pays producteurs, pas un événement local ;
  - plusieurs matériaux partagent un même proxy (MP Materials pour cinq terres rares, PICK pour six matériaux) : un
    seul choc de cours allume plusieurs matériaux d'un coup. `independent_signals` compte les proxys distincts ;
  - quatre matériaux n'ont aucun proxy (fluorine, germanium, manganèse, sélénium) : signalés, jamais devinés ;
  - les cours de clôture viennent du connecteur arrondis au centième : bruit de discrétisation sur les titres < 5 $.
"""

import math
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

# ── Paramètres de la méthode (un seul endroit, documentés ci-dessus) ─────────────────────────────────────────────
METHOD = 'z_robuste_rendement_1j'
WINDOW_DAYS = 250         # séances de référence (≈ 1 an), hors jour testé
MIN_REFERENCE = 120       # en dessous, pas de verdict : un z sur un historique court n'a pas de sens
Z_THRESHOLD = 3.5         # seuil de retenue
NOTABLE_Z = 2.5           # sous le seuil : « mouvement notable » affiché en orange quand RIEN n'atteint le seuil
TOP_MOVERS = 5            # au plus ce nombre de mouvements notables
MAD_TO_SIGMA = 1.4826     # MAD → écart-type pour une loi normale
TRADING_DAYS = 252
HISTORY_DAYS = 420        # jours calendaires demandés (≈ 290 séances : 250 de référence + marge)

STATUS_OK = 'ok'
STATUS_NO_DATA = 'no_data'
REASON_EMPTY_CATALOG = 'catalogue_vide'          # aucun proxy boursier chargé : les catalogues n'ont pas été lus
REASON_NO_PRICES = 'cours_indisponibles'         # des proxys existent mais aucun cours n'a pu être lu (Yahoo)

# Catalogues des matières (module, nom de la variable). Ces noms sont EXACTS : l'ancienne tâche lisait
# CRITICAL_MINERALS / RARE_EARTHS / SEMICONDUCTORS (qui n'existent pas) avec getattr(mod, var, {}) — jamais
# d'erreur, jamais un proxy : les matériaux n'avaient aucun ticker (audit /map, C1, second défaut).
CATALOGS = (
    ('Flask.fluxStrategiques.materials.critical_minerals', 'CRITICAL_MINERALS_CATALOG'),
    ('Flask.fluxStrategiques.materials.rare_earths', 'RARE_EARTHS_CATALOG'),
    ('Flask.fluxStrategiques.materials.semiconductors', 'SEMICONDUCTORS_CATALOG'),
)


def material_tickers_from_catalogs(catalogs: Iterable[dict]) -> Dict[str, List[str]]:
    """Catalogues {matériau: {…, 'yfinance_proxies': [tickers]}} -> {matériau: [tickers]} (liste vide si aucun proxy)."""
    out: Dict[str, List[str]] = {}
    for catalog in catalogs:
        for code, info in (catalog or {}).items():
            out[code] = list((info or {}).get('yfinance_proxies') or [])
    return out


def load_material_tickers(logger=None) -> Dict[str, List[str]]:
    """Lit les trois catalogues. Une erreur d'import ou de nom est JOURNALISÉE (jamais avalée) : sans proxy, la
    couche ne peut rien calculer et doit le dire."""
    import importlib
    catalogs = []
    for module_path, var in CATALOGS:
        try:
            catalogs.append(getattr(importlib.import_module(module_path), var))   # pas de valeur par défaut : un nom faux lève
        except Exception as e:
            if logger:
                logger.error(f"[MARKET-ANOMALIES] catalogue {module_path}.{var} illisible : {e}")
    tickers = material_tickers_from_catalogs(catalogs)
    if not tickers and logger:
        logger.error("[MARKET-ANOMALIES] aucun proxy boursier chargé : catalogues vides ou illisibles")
    return tickers


def invert_country_materials(country_to_materials: Dict[str, Iterable[str]]) -> Dict[str, List[str]]:
    """{pays: [matériaux]} -> {matériau: [pays]}."""
    out: Dict[str, List[str]] = {}
    for country, materials in country_to_materials.items():
        for material in materials:
            out.setdefault(material, []).append(country)
    return out


# ── Statistique (fonctions pures) ────────────────────────────────────────────────────────────────────────────────

def _median(values: List[float]) -> float:
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


def log_returns(closes: List[float]) -> List[float]:
    """Rendements logarithmiques entre séances consécutives ; un cours nul ou négatif (donnée corrompue) est sauté."""
    out = []
    for prev, cur in zip(closes, closes[1:]):
        if prev and cur and prev > 0 and cur > 0:
            out.append(math.log(cur / prev))
    return out


def robust_z(value: float, reference: List[float]) -> Optional[float]:
    """z robuste de `value` contre `reference` (médiane / MAD × 1,4826). None si l'historique est trop court ou si la
    série est figée (MAD nulle : cours inchangés, donnée périmée — aucun verdict possible, jamais une division par 0)."""
    if len(reference) < MIN_REFERENCE:
        return None
    med = _median(reference)
    scale = MAD_TO_SIGMA * _median([abs(r - med) for r in reference])
    if scale <= 0:
        return None
    return (value - med) / scale


def analyze_closes(closes: List[float]) -> Optional[dict]:
    """Verdict sur un proxy à partir de ses clôtures chronologiques. None si l'historique est insuffisant ou figé."""
    closes = [c for c in closes if c is not None]
    rets = log_returns(closes)
    if len(rets) < MIN_REFERENCE + 1:
        return None
    today, reference = rets[-1], rets[-(WINDOW_DAYS + 1):-1]
    z = robust_z(today, reference)
    if z is None:
        return None
    mean = sum(reference) / len(reference)
    var = sum((r - mean) ** 2 for r in reference) / max(1, len(reference) - 1)
    return {
        'z': z,
        'return_pct': (math.exp(today) - 1.0) * 100.0,
        'move_20d_pct': ((closes[-1] / closes[-21]) - 1.0) * 100.0 if len(closes) > 20 and closes[-21] > 0 else None,
        'volatility_annual_pct': math.sqrt(var) * math.sqrt(TRADING_DAYS) * 100.0,
        'last_close': closes[-1],
        'n_reference': len(reference),
    }


def fetch_closes(yf_client, ticker: str, now: datetime) -> Optional[List[Tuple[str, float]]]:
    """[(date, clôture)] d'un proxy sur ~14 mois via le connecteur yFinance ; None si indisponible."""
    try:
        resp = yf_client.get_historical_data(
            ticker,
            start_date=(now - timedelta(days=HISTORY_DAYS)).strftime('%Y-%m-%d'),
            end_date=now.strftime('%Y-%m-%d'))
    except Exception:
        return None
    if not (resp and resp.get('success') and resp.get('data')):
        return None
    rows = [(str(r.get('date') or ''), float(r['close'])) for r in resp['data'] if r.get('close')]
    return rows or None


# ── Construction de la couche ────────────────────────────────────────────────────────────────────────────────────

def _feature(entry: dict, country: str, coords, top_mover: bool) -> dict:
    lat, lon = coords
    z = entry['z']
    if top_mover:
        color = '#ff9800'
        radius = max(6, min(12, int(4 + abs(z) * 1.5)))
    else:
        color = '#ef4444' if z > 0 else '#3b82f6'
        radius = max(8, min(18, int(8 + abs(z) * 1.5)))
    props = {
        'material': entry['material'], 'country': country,
        'z_score': round(z, 2), 'direction': entry['direction'],
        'severity': round(min(1.0, abs(z) / 7.0), 2),
        'return_pct': _r(entry['return_pct']), 'move_20d_pct': _r(entry['move_20d_pct']),
        'volatility': _r(entry['volatility_annual_pct']),           # % annualisé (écart-type des rendements × √252)
        'color': color, 'radius': radius,
        'proxies': [d['ticker'] for d in entry['detail']], 'proxies_detail': entry['detail'],
        'reference_days': WINDOW_DAYS, 'threshold': Z_THRESHOLD,
    }
    if top_mover:
        props['is_top_mover'] = True
    return {'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [lon - 0.5, lat - 0.5]},  # décalage : évite le recouvrement
            'properties': props}


def _r(v, nd=2):
    return None if v is None else round(v, nd)


def _material_entry(material: str, per_ticker: Dict[str, dict], tickers: List[str]) -> Optional[dict]:
    """Agrège les proxys d'un matériau (médiane des z). None si aucun proxy n'a de verdict."""
    detail = [{'ticker': t, 'z': round(per_ticker[t]['z'], 2), 'return_pct': _r(per_ticker[t]['return_pct'])}
              for t in tickers if t in per_ticker]
    if not detail:
        return None
    zs = [per_ticker[d['ticker']]['z'] for d in detail]
    z = _median(zs)
    pick = lambda key: _median([per_ticker[d['ticker']][key] for d in detail if per_ticker[d['ticker']].get(key) is not None] or [0.0])
    has20 = any(per_ticker[d['ticker']].get('move_20d_pct') is not None for d in detail)
    return {
        'material': material, 'z': z, 'direction': 'hausse_anormale' if z > 0 else 'baisse_anormale',
        'return_pct': pick('return_pct'), 'move_20d_pct': pick('move_20d_pct') if has20 else None,
        'volatility_annual_pct': pick('volatility_annual_pct'), 'detail': detail,
    }


def compute_market_anomalies(yf_client, material_countries: Dict[str, List[str]],
                             material_tickers: Dict[str, List[str]],
                             country_coords: Dict[str, List[float]],
                             logger=None, now: Optional[datetime] = None) -> dict:
    """Calcule la FeatureCollection des anomalies.

    `yf_client` : connecteur yFinance (`get_historical_data(ticker, start_date=, end_date=)` → {success, data:[{date,close}]}).
    Seuls les matériaux rattachés à au moins un pays sont analysés : les autres ne peuvent produire aucun point sur la
    carte. Chaque proxy est interrogé UNE fois, même s'il sert plusieurs matériaux (MP Materials : cinq terres rares).
    """
    now = now or datetime.utcnow()
    tracked = sorted(m for m in set(material_countries) | set(material_tickers) if material_countries.get(m))
    no_proxy = [m for m in tracked if not material_tickers.get(m)]
    wanted = sorted({t for m in tracked for t in (material_tickers.get(m) or [])})

    per_ticker: Dict[str, dict] = {}
    failed_tickers: List[str] = []
    as_of = ''
    for ticker in wanted:
        rows = fetch_closes(yf_client, ticker, now)
        verdict = analyze_closes([c for _d, c in rows]) if rows else None
        if verdict is None:
            failed_tickers.append(ticker)
            if logger:
                logger.warning(f"[MARKET-ANOMALIES] {ticker}: {'cours indisponibles' if not rows else 'historique insuffisant ou figé'}")
            continue
        per_ticker[ticker] = verdict
        as_of = max(as_of, rows[-1][0])

    entries, failed_materials = [], []
    for material in tracked:
        tickers = list(material_tickers.get(material) or [])
        if not tickers:
            continue
        entry = _material_entry(material, per_ticker, tickers)
        if entry is None:
            failed_materials.append(material)
        else:
            entries.append(entry)

    features: List[dict] = []
    flagged = [e for e in entries if abs(e['z']) >= Z_THRESHOLD]
    for e in flagged:
        for country in material_countries.get(e['material'], []):
            coords = country_coords.get(country)
            if coords:
                features.append(_feature(e, country, coords, top_mover=False))

    if not features and entries:
        for e in sorted(entries, key=lambda x: abs(x['z']), reverse=True)[:TOP_MOVERS]:
            if abs(e['z']) < NOTABLE_Z:
                continue
            for country in material_countries.get(e['material'], []):
                coords = country_coords.get(country)
                if coords:
                    features.append(_feature(e, country, coords, top_mover=True))

    reason = None
    if not entries:
        reason = REASON_NO_PRICES if wanted else REASON_EMPTY_CATALOG
    flagged_tickers = {d['ticker'] for e in flagged for d in e['detail'] if abs(d['z']) >= Z_THRESHOLD}
    return {
        'type': 'FeatureCollection',
        'features': features,
        'metadata': {
            # ok = des cours ont été lus (même sans anomalie) ; no_data = aucun cours lu (reason : pourquoi)
            'status': STATUS_OK if entries else STATUS_NO_DATA,
            'reason': reason,
            # anomalies = matériaux AU-DESSUS du seuil ; les mouvements notables (sous le seuil, en orange) sont comptés à part
            'anomalies': len({f['properties']['material'] for f in features if not f['properties'].get('is_top_mover')}),
            'notable_movers': len({f['properties']['material'] for f in features if f['properties'].get('is_top_mover')}),
            'countries_affected': len({f['properties']['country'] for f in features}),
            'materials_total': len(tracked),
            'materials_analyzed': len(entries),
            'materials_failed': sorted(failed_materials),
            'materials_without_proxy': sorted(no_proxy),
            'tickers_total': len(wanted),
            'tickers_analyzed': len(per_ticker),
            'tickers_failed': sorted(failed_tickers),
            # proxys distincts derrière les matériaux signalés : cinq terres rares sur MP Materials = UN signal
            'independent_signals': len(flagged_tickers),
            'as_of': as_of or None,
            'method': METHOD, 'window_days': WINDOW_DAYS, 'threshold': Z_THRESHOLD, 'notable_threshold': NOTABLE_Z,
            'proxy_based': True,
            'timestamp': now.isoformat(),
        },
    }
