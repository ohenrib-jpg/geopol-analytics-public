"""
OMEGA Resonance — Corrélations temporelles cross-domaine.

Détecte les RESONATES_WITH : deux signaux de domaines différents
qui évoluent dans le même sens sur une fenêtre glissante de 14 jours.

Méthode : Spearman (robuste outliers, monotone, pas de dépendance scipy).
Seuil : |ρ| ≥ 0.65, p < 0.05, top 8 paires max.

Séries : media_volume, media_sentiment, flux_risk_global,
         facteur_z, vix, gold_price, oil_wti.
"""

import json
import math
import logging
from datetime import datetime, timedelta

from Flask.utils.redis_cache import redis_get, redis_set, redis_conn

logger = logging.getLogger(__name__)

# ── Configuration ──────────────────────────────────────────────────────────

WINDOW_DAYS = 14          # Fenêtre glissante pour corrélation
MIN_POINTS = 10           # Minimum de points non-null requis
BUFFER_DAYS = 30          # Historique ring buffer Redis
RHO_THRESHOLD = 0.50      # Seuil corrélation Spearman (abaissé pour détecter plus de signaux)
P_THRESHOLD = 0.05        # Seuil p-value
MAX_RESONANCES = 12       # Nombre max de liens RESONATES_WITH
SERIES_TTL = 172800       # TTL ring buffer Redis (48h)
CORRELATIONS_TTL = 7200   # TTL résultats corrélation (2h)

# ── Registre des séries ────────────────────────────────────────────────────

SERIES_REGISTRY = {
    'media_volume': {
        'domain': 'media',
        'label': 'Volume articles/jour',
        'label_en': 'Article volume/day',
    },
    'media_sentiment': {
        'domain': 'media',
        'label': 'Sentiment médiatique moyen',
        'label_en': 'Media sentiment avg',
    },
    'flux_risk_global': {
        'domain': 'strategic',
        'label': 'Risque matériaux critiques (global)',
        'label_en': 'Strategic materials risk (global)',
    },
    'facteur_z': {
        'domain': 'social',
        'label': 'Facteur Z (dissonance)',
        'label_en': 'Z-factor (dissonance)',
    },
    'vix': {
        'domain': 'financial',
        'label': 'VIX (volatilité)',
        'label_en': 'VIX (volatility)',
    },
    'gold_price': {
        'domain': 'financial',
        'label': 'Prix Or',
        'label_en': 'Gold price',
    },
    'oil_brent': {
        'domain': 'financial',
        'label': 'Pétrole Brent',
        'label_en': 'Brent Crude Oil',
    },
    # Le gaz porte les chocs que le petrole ne resume pas (Ukraine 2022 : TTF x10) :
    # sans lui, OMEGA ne pouvait pas mesurer ce qui relie ces crises au Brent.
    'natural_gas': {
        'domain': 'financial',
        'label': 'Gaz naturel',
        'label_en': 'Natural gas',
    },
    'fear_and_greed': {
        'domain': 'financial',
        'label': 'Fear & Greed Index',
        'label_en': 'Fear & Greed Index',
    },
    'copper': {
        'domain': 'strategic',
        'label': 'Cuivre (bellwether industriel)',
        'label_en': 'Copper (industrial bellwether)',
    },
    'dgs10': {
        'domain': 'macro',
        'label': 'Taux US 10 ans',
        'label_en': 'US 10Y Treasury',
    },
    't10y2y_spread': {
        'domain': 'macro',
        'label': 'Spread 10Y-2Y (courbe taux)',
        'label_en': '10Y-2Y Yield spread',
    },
}


# ══════════════════════════════════════════════════════════════════════════
# EXTRACTION DES SÉRIES
# ══════════════════════════════════════════════════════════════════════════

def _get_db_connection():
    """Obtient une connexion PostgreSQL via le db_manager Flask."""
    try:
        from flask import current_app
        db_manager = current_app.config.get('db_manager')
        if db_manager:
            return db_manager.get_connection()
    except RuntimeError:
        pass
    # Fallback : chercher l'app via le cache worker Celery
    try:
        from Flask.tasks.scheduled_tasks import _get_app
        app = _get_app()
        if app:
            with app.app_context():
                db_manager = app.config.get('db_manager')
                if db_manager:
                    return db_manager.get_connection()
    except Exception:
        pass
    return None


def _extract_media_volume(days: int = BUFFER_DAYS) -> list:
    """Nombre d'articles publiés par jour depuis PostgreSQL."""
    conn = _get_db_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor()
        # Paramètre hors des apostrophes (lot 7 de l'audit fonctionnel, 20/12/2026) : le traducteur de PgConnection
        # double tout % d'un littéral, si bien que INTERVAL '%s days' arrivait tel quel à PostgreSQL (« invalid input
        # syntax for type interval », 240 fois en 30 jours, A18) : la série n'a jamais été lue.
        cursor.execute("""
            SELECT DATE(pub_date) as d, COUNT(*) as c
            FROM articles
            WHERE pub_date >= NOW() - %s * INTERVAL '1 day'
              AND pub_date <= NOW()
              AND pub_date IS NOT NULL
            GROUP BY DATE(pub_date)
            ORDER BY d
        """, (days,))
        rows = cursor.fetchall()
        return [{'date': str(r[0]), 'value': float(r[1])} for r in rows]
    except Exception as e:
        logger.warning('[RESONANCE] media_volume extraction: %s', e)
        return []
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _extract_media_sentiment(days: int = BUFFER_DAYS) -> list:
    """Sentiment moyen RoBERTa des articles par jour."""
    conn = _get_db_connection()
    if not conn:
        return []
    try:
        cursor = conn.cursor()
        # Lot 7 (20/12/2026) : intervalle réparé (voir _extract_media_volume) ; les articles non analysés (marqués
        # `deferred`, sans aucune trace d'analyse : même critère que la barre de presse, investo_meter/press.py) sont
        # écartés : enregistrés avec un score de 0,0, ils seraient comptés comme des articles neutres (règles 1 et 9).
        from Flask.modules.investo_meter.press import UNSCORED_MODELS
        unscored = ', '.join(['%s'] * len(UNSCORED_MODELS))
        cursor.execute(f"""
            SELECT DATE(pub_date) as d,
                   AVG(COALESCE(roberta_score, sentiment_score)) as avg_s
            FROM articles
            WHERE pub_date >= NOW() - %s * INTERVAL '1 day'
              AND pub_date <= NOW()
              AND pub_date IS NOT NULL
              AND COALESCE(roberta_score, sentiment_score) IS NOT NULL
              AND NOT (COALESCE(analysis_model, '') IN ({unscored})
                       AND COALESCE(sentiment_score, 0) = 0 AND COALESCE(roberta_score, 0) = 0
                       AND COALESCE(sentiment_confidence, 0) = 0)
            GROUP BY DATE(pub_date)
            HAVING COUNT(*) >= 5
            ORDER BY d
        """, (days, *UNSCORED_MODELS))
        rows = cursor.fetchall()
        return [{'date': str(r[0]), 'value': float(r[1])} for r in rows]
    except Exception as e:
        logger.warning('[RESONANCE] media_sentiment extraction: %s', e)
        return []
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _extract_flux_risk_global(days: int = BUFFER_DAYS) -> list:
    """Score de risque moyen des matériaux critiques (toutes régions).

    Pour les snapshots Redis, on stocke la valeur du jour dans le ring buffer.
    L'historique se construit au fil du temps.
    """
    return _get_ring_buffer('flux_risk_global')


def _extract_facteur_z(days: int = BUFFER_DAYS) -> list:
    """Facteur Z (dissonance RSS/social)."""
    return _get_ring_buffer('facteur_z')


def _extract_vix(days: int = BUFFER_DAYS) -> list:
    """VIX (FRED VIXCLS)."""
    return _get_ring_buffer('vix')


def _extract_gold(days: int = BUFFER_DAYS) -> list:
    """Prix Or (GC=F)."""
    return _get_ring_buffer('gold_price')


def _extract_oil_brent(days: int = BUFFER_DAYS) -> list:
    """Prix Pétrole Brent (BZ=F)."""
    return _get_ring_buffer('oil_brent')


def _extract_natural_gas(days: int = BUFFER_DAYS) -> list:
    """Prix Gaz naturel (NG=F)."""
    return _get_ring_buffer('natural_gas')


def _extract_fear_and_greed(days: int = BUFFER_DAYS) -> list:
    """Fear & Greed Index."""
    return _get_ring_buffer('fear_and_greed')


def _extract_copper(days: int = BUFFER_DAYS) -> list:
    """Prix Cuivre (HG=F)."""
    return _get_ring_buffer('copper')


def _extract_dgs10(days: int = BUFFER_DAYS) -> list:
    """Taux US 10 ans (FRED DGS10)."""
    return _get_ring_buffer('dgs10')


def _extract_t10y2y_spread(days: int = BUFFER_DAYS) -> list:
    """Spread 10Y-2Y (FRED T10Y2Y)."""
    return _get_ring_buffer('t10y2y_spread')


# Map série → fonction d'extraction
_EXTRACTORS = {
    'media_volume': _extract_media_volume,
    'media_sentiment': _extract_media_sentiment,
    'flux_risk_global': _extract_flux_risk_global,
    'facteur_z': _extract_facteur_z,
    'vix': _extract_vix,
    'gold_price': _extract_gold,
    'oil_brent': _extract_oil_brent,
    'natural_gas': _extract_natural_gas,
    'fear_and_greed': _extract_fear_and_greed,
    'copper': _extract_copper,
    'dgs10': _extract_dgs10,
    't10y2y_spread': _extract_t10y2y_spread,
}


# ══════════════════════════════════════════════════════════════════════════
# RING BUFFER REDIS
# ══════════════════════════════════════════════════════════════════════════

def _ring_buffer_key(series_name: str) -> str:
    return f'omega:resonance:series:{series_name}'


def _get_ring_buffer(series_name: str) -> list:
    """Lit le ring buffer d'une série depuis Redis."""
    data = redis_get(_ring_buffer_key(series_name))
    if data and isinstance(data, list):
        return data
    return []


def _push_ring_buffer(series_name: str, date_str: str, value: float):
    """Ajoute un point au ring buffer d'une série, dédup par date, max BUFFER_DAYS."""
    key = _ring_buffer_key(series_name)
    buf = redis_get(key)
    if not buf or not isinstance(buf, list):
        buf = []

    # Dédup : remplacer si même date
    buf = [p for p in buf if p.get('date') != date_str]
    buf.append({'date': date_str, 'value': value})

    # Trier par date et garder les BUFFER_DAYS derniers
    buf.sort(key=lambda x: x.get('date', ''))
    buf = buf[-BUFFER_DAYS:]

    redis_set(key, buf, SERIES_TTL)


# ══════════════════════════════════════════════════════════════════════════
# SNAPSHOT QUOTIDIEN
# ══════════════════════════════════════════════════════════════════════════

def _snapshot_flux_risk_global() -> float | None:
    """Snapshot du score de risque moyen matériaux critiques (toutes régions)."""
    try:
        r = redis_conn()
        if not r:
            return None
        keys = r.keys('flux:risk:*')
        if not keys:
            return None
        scores = []
        for key in keys:
            try:
                key_str = key.decode() if isinstance(key, bytes) else key
                raw = r.get(key_str)
                if raw:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        rs = data.get('risk_score') or data.get('composite_score')
                        if rs is not None:
                            val = float(rs)
                            if not math.isnan(val):
                                scores.append(val)
            except Exception:
                continue
        return sum(scores) / len(scores) if scores else None
    except Exception as e:
        logger.debug('[RESONANCE] flux_risk snapshot: %s', e)
        return None


def _snapshot_facteur_z() -> float | None:
    """Snapshot du Facteur Z moyen.

    Format Redis : list de {'id': 'energy', 'z': -0.6, ...} (7 secteurs)
    OU dict avec 'z'/'z_score'/'global_z'.
    """
    try:
        data = redis_get('investo:facteur_z')
        if not data:
            return None
        # Format list : [{'id': 'energy', 'z': -0.6}, ...]
        if isinstance(data, list):
            vals = []
            for item in data:
                if isinstance(item, dict):
                    z = item.get('z') or item.get('z_score')
                    if z is not None:
                        vals.append(abs(float(z)))
            return sum(vals) / len(vals) if vals else None
        # Format dict (fallback)
        if isinstance(data, dict):
            z = data.get('z') or data.get('z_score') or data.get('global_z')
            if z is not None:
                return float(z)
            sectors = data.get('sectors') or data.get('themes') or {}
            if isinstance(sectors, dict):
                vals = [abs(float(v.get('z', 0) if isinstance(v, dict) else v))
                        for v in sectors.values() if v is not None]
                return sum(vals) / len(vals) if vals else None
        return None
    except Exception as e:
        logger.debug('[RESONANCE] facteur_z snapshot: %s', e)
        return None


def _snapshot_vix() -> float | None:
    """Snapshot du VIX depuis Redis FRED.

    Format : {'success': True, 'data': {'VIXCLS': {
        'latest_value': 18.44,
        'observations': [{'date': '2026-06-17', 'value': 18.44}, ...]
    }}}
    """
    try:
        data = redis_get('flux:macro:fred:risk')
        if data and isinstance(data, dict):
            series = data.get('data') or data.get('series') or data
            vix = series.get('VIXCLS')
            if isinstance(vix, dict):
                val = vix.get('latest_value') or vix.get('value') or vix.get('latest')
                if val is not None:
                    return float(val)
            if isinstance(vix, (int, float)):
                return float(vix)
        return None
    except Exception as e:
        logger.debug('[RESONANCE] vix snapshot: %s', e)
        return None


def _prepopulate_vix_history():
    """Pré-remplit le ring buffer VIX depuis les observations FRED (12+ jours)."""
    try:
        data = redis_get('flux:macro:fred:risk')
        if not data or not isinstance(data, dict):
            return 0
        series = data.get('data') or data.get('series') or data
        vix = series.get('VIXCLS')
        if not isinstance(vix, dict):
            return 0
        observations = vix.get('observations')
        if not observations or not isinstance(observations, list):
            return 0
        count = 0
        for obs in observations:
            if isinstance(obs, dict) and obs.get('date') and obs.get('value') is not None:
                _push_ring_buffer('vix', obs['date'], float(obs['value']))
                count += 1
        return count
    except Exception as e:
        logger.debug('[RESONANCE] vix prepopulate: %s', e)
        return 0


def _snapshot_commodity(symbol: str) -> float | None:
    """Snapshot prix d'une commodité depuis Redis.

    Format principal : investo:history:{symbol} → list de {'date': str, 'close': float}
    Fallback : flux:prices:yf:all_materials → nested dict
    """
    try:
        # Pattern 1 : investo:history (65+ jours d'historique)
        hist = redis_get(f'investo:history:{symbol}')
        if hist and isinstance(hist, list):
            # Dernier point (trié par date croissante)
            for entry in reversed(hist):
                if isinstance(entry, dict) and entry.get('close') is not None:
                    return float(entry['close'])

        # Pattern 2 : flux:prices:yf:all_materials (nested)
        all_mat = redis_get('flux:prices:yf:all_materials')
        if all_mat and isinstance(all_mat, dict):
            entry = all_mat.get(symbol)
            if isinstance(entry, dict):
                price = entry.get('close') or entry.get('price')
                if price is not None:
                    return float(price)

        # Pattern 3 : anciens patterns directs
        for pattern in [f'flux:prices:yf:commodity:{symbol}',
                        f'flux:prices:yf:{symbol}']:
            data = redis_get(pattern)
            if data and isinstance(data, dict):
                price = (data.get('close') or data.get('price') or
                         data.get('last') or data.get('regularMarketPrice'))
                if price is not None:
                    return float(price)
        return None
    except Exception as e:
        logger.debug('[RESONANCE] commodity %s snapshot: %s', symbol, e)
        return None


def _prepopulate_commodity_history(symbol: str, series_name: str):
    """Pré-remplit le ring buffer d'une commodité depuis investo:history (65+ jours)."""
    try:
        hist = redis_get(f'investo:history:{symbol}')
        if not hist or not isinstance(hist, list):
            return 0
        count = 0
        for entry in hist:
            if isinstance(entry, dict) and entry.get('date') and entry.get('close') is not None:
                _push_ring_buffer(series_name, entry['date'], float(entry['close']))
                count += 1
        return count
    except Exception as e:
        logger.debug('[RESONANCE] commodity %s prepopulate: %s', symbol, e)
        return 0


def _snapshot_fear_and_greed() -> float | None:
    """Snapshot Fear & Greed Index.

    Format : {'value': 45, 'classification': 'Fear', 'history': [...]}
    """
    try:
        data = redis_get('economic:fear_greed:latest')
        if data and isinstance(data, dict):
            val = data.get('value')
            if val is not None:
                return float(val)
        # Fallback composite
        data2 = redis_get('economic:market_fear_greed:latest')
        if data2 and isinstance(data2, dict):
            val = data2.get('value')
            if val is not None:
                return float(val)
        return None
    except Exception as e:
        logger.debug('[RESONANCE] fear_and_greed snapshot: %s', e)
        return None


def _prepopulate_fear_and_greed():
    """Pré-remplit le ring buffer F&G depuis l'historique Redis."""
    try:
        data = redis_get('economic:fear_greed:latest')
        if not data or not isinstance(data, dict):
            return 0
        history = data.get('history')
        if not history or not isinstance(history, list):
            return 0
        count = 0
        for entry in history:
            if isinstance(entry, dict) and entry.get('date') and entry.get('value') is not None:
                _push_ring_buffer('fear_and_greed', entry['date'], float(entry['value']))
                count += 1
        return count
    except Exception as e:
        logger.debug('[RESONANCE] fear_and_greed prepopulate: %s', e)
        return 0


def _snapshot_fred_series(redis_key: str, series_id: str) -> float | None:
    """Snapshot d'une série FRED générique.

    Format : {'success': True, 'data': {'SERIES_ID': {'latest_value': X, 'observations': [...]}}}
    """
    try:
        data = redis_get(redis_key)
        if data and isinstance(data, dict):
            series = data.get('data') or data.get('series') or data
            entry = series.get(series_id)
            if isinstance(entry, dict):
                val = entry.get('latest_value') or entry.get('value')
                if val is not None:
                    return float(val)
        return None
    except Exception as e:
        logger.debug('[RESONANCE] fred %s snapshot: %s', series_id, e)
        return None


def _prepopulate_fred_series(redis_key: str, series_id: str, series_name: str):
    """Pré-remplit un ring buffer depuis les observations FRED (12+ jours)."""
    try:
        data = redis_get(redis_key)
        if not data or not isinstance(data, dict):
            return 0
        series = data.get('data') or data.get('series') or data
        entry = series.get(series_id)
        if not isinstance(entry, dict):
            return 0
        observations = entry.get('observations')
        if not observations or not isinstance(observations, list):
            return 0
        count = 0
        for obs in observations:
            if isinstance(obs, dict) and obs.get('date') and obs.get('value') is not None:
                _push_ring_buffer(series_name, obs['date'], float(obs['value']))
                count += 1
        return count
    except Exception as e:
        logger.debug('[RESONANCE] fred %s prepopulate: %s', series_id, e)
        return 0


def snapshot_all_series():
    """Sauvegarde le snapshot du jour pour toutes les séries.

    Les séries PG (media_volume, media_sentiment) sont extraites directement
    depuis PostgreSQL et leurs ring buffers sont reconstruits entièrement.
    Les séries snapshot (flux, facteur_z, vix, or, wti) ajoutent un point/jour.
    """
    today = datetime.utcnow().strftime('%Y-%m-%d')
    snapshots = {}

    # 1. Séries PG — reconstruction complète du buffer depuis la DB
    for name in ('media_volume', 'media_sentiment'):
        try:
            extractor = _EXTRACTORS[name]
            points = extractor(BUFFER_DAYS)
            if points:
                key = _ring_buffer_key(name)
                redis_set(key, points[-BUFFER_DAYS:], SERIES_TTL)
                snapshots[name] = len(points)
        except Exception as e:
            logger.warning('[RESONANCE] PG snapshot %s: %s', name, e)

    # 2. Séries avec historique Redis — pré-remplir le buffer si quasi-vide
    for series_name, prepop_func in [
        ('vix', _prepopulate_vix_history),
        ('gold_price', lambda: _prepopulate_commodity_history('GC=F', 'gold_price')),
        ('oil_brent', lambda: _prepopulate_commodity_history('BZ=F', 'oil_brent')),
        ('natural_gas', lambda: _prepopulate_commodity_history('NG=F', 'natural_gas')),
        ('copper', lambda: _prepopulate_commodity_history('HG=F', 'copper')),
        ('fear_and_greed', _prepopulate_fear_and_greed),
        ('dgs10', lambda: _prepopulate_fred_series('flux:macro:fred:treasury_curve', 'DGS10', 'dgs10')),
        ('t10y2y_spread', lambda: _prepopulate_fred_series('flux:macro:fred:risk', 'T10Y2Y', 't10y2y_spread')),
    ]:
        try:
            existing = _get_ring_buffer(series_name)
            if len(existing) < 5:
                count = prepop_func()
                if count:
                    logger.info('[RESONANCE] Pré-rempli %s: %d points historiques', series_name, count)
        except Exception as e:
            logger.warning('[RESONANCE] prepopulate %s: %s', series_name, e)

    # 3. Séries snapshot — 1 point par jour
    snapshot_funcs = {
        'flux_risk_global': _snapshot_flux_risk_global,
        'facteur_z': _snapshot_facteur_z,
        'vix': _snapshot_vix,
        'gold_price': lambda: _snapshot_commodity('GC=F'),
        'oil_brent': lambda: _snapshot_commodity('BZ=F'),
        'natural_gas': lambda: _snapshot_commodity('NG=F'),
        'fear_and_greed': _snapshot_fear_and_greed,
        'copper': lambda: _snapshot_commodity('HG=F'),
        'dgs10': lambda: _snapshot_fred_series('flux:macro:fred:treasury_curve', 'DGS10'),
        't10y2y_spread': lambda: _snapshot_fred_series('flux:macro:fred:risk', 'T10Y2Y'),
    }
    for name, func in snapshot_funcs.items():
        try:
            val = func()
            if val is not None:
                _push_ring_buffer(name, today, val)
                snapshots[name] = val
        except Exception as e:
            logger.warning('[RESONANCE] snapshot %s: %s', name, e)

    logger.info('[RESONANCE] Snapshots: %s', snapshots)
    return snapshots


# ══════════════════════════════════════════════════════════════════════════
# CALCUL DE CORRÉLATION — SPEARMAN MANUEL
# ══════════════════════════════════════════════════════════════════════════

def _ranks(values: list) -> list:
    """Calcule les rangs (1-based) avec gestion des ex-aequo (moyenne)."""
    n = len(values)
    indexed = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j < n - 1 and values[indexed[j]] == values[indexed[j + 1]]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0  # 1-based
        for k in range(i, j + 1):
            ranks[indexed[k]] = avg_rank
        i = j + 1
    return ranks


def _t_cdf_approx(t: float, df: int) -> float:
    """Approximation CDF t-distribution (suffisante pour n=14, df=12).

    Utilise l'approximation de Abramowitz & Stegun pour la CDF normale
    après transformation t → z.
    """
    if df <= 0:
        return 0.5
    # Approximation t → z via formule de Cornish-Fisher
    z = t * (1 - 1 / (4 * df)) / math.sqrt(1 + t * t / (2 * df))
    # CDF normale approximée (Abramowitz & Stegun 26.2.17)
    if z < -8:
        return 0.0
    if z > 8:
        return 1.0
    a = abs(z)
    p = 1 + a * (0.04986735 + a * (0.02114101 + a * (0.00327763 +
         a * (0.0000380036 + a * (0.0000488906 + a * 0.000005383)))))
    p = p ** (-16)
    return 1 - p / 2 if z > 0 else p / 2


def spearman(x: list, y: list) -> tuple:
    """Corrélation de Spearman entre deux listes de même longueur.

    Returns:
        (rho, p_value) — coefficient de corrélation et p-value approx.
    """
    n = len(x)
    if n < 5:
        return (0.0, 1.0)

    rx = _ranks(x)
    ry = _ranks(y)

    # Pearson sur les rangs
    mean_rx = sum(rx) / n
    mean_ry = sum(ry) / n
    num = sum((rx[i] - mean_rx) * (ry[i] - mean_ry) for i in range(n))
    den_x = math.sqrt(sum((rx[i] - mean_rx) ** 2 for i in range(n)))
    den_y = math.sqrt(sum((ry[i] - mean_ry) ** 2 for i in range(n)))

    if den_x == 0 or den_y == 0:
        return (0.0, 1.0)

    rho = num / (den_x * den_y)
    rho = max(-1.0, min(1.0, rho))  # Clamp float precision

    # p-value via t-test
    if abs(rho) >= 0.9999:
        p = 0.0
    else:
        t_stat = rho * math.sqrt((n - 2) / (1 - rho * rho))
        p = 2 * (1 - _t_cdf_approx(abs(t_stat), n - 2))

    return (rho, p)


def _zscore(values: list) -> list:
    """Normalisation z-score."""
    n = len(values)
    if n < 2:
        return values
    mean = sum(values) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))
    if std < 1e-10:
        return [0.0] * n
    return [(v - mean) / std for v in values]


# ══════════════════════════════════════════════════════════════════════════
# CALCUL DES CORRÉLATIONS CROSS-DOMAINE
# ══════════════════════════════════════════════════════════════════════════

MAX_LAG_DAYS = 3  # Scan de -3 à +3 jours pour signaux précurseurs


def _collect_all_series(window_days: int) -> dict:
    """Collecte toutes les séries avec assez de points pour corrélation."""
    all_series = {}
    for name, meta in SERIES_REGISTRY.items():
        extractor = _EXTRACTORS.get(name)
        if not extractor:
            continue
        if name in ('media_volume', 'media_sentiment'):
            points = extractor(window_days + MAX_LAG_DAYS + 5)
        else:
            points = extractor()

        if not points:
            continue

        cutoff = (datetime.utcnow() - timedelta(days=window_days + MAX_LAG_DAYS + 1)).strftime('%Y-%m-%d')
        points = [p for p in points if p.get('date', '') >= cutoff]

        if len(points) >= MIN_POINTS:
            all_series[name] = points
    return all_series


def _best_lagged_correlation(dict_a: dict, dict_b: dict, window_days: int) -> tuple:
    """Teste les lags -MAX_LAG_DAYS..+MAX_LAG_DAYS, retourne (best_rho, best_p, best_lag).

    Lag positif = A précède B de N jours (A est le leader).
    Lag négatif = B précède A de N jours (B est le leader).
    Lag 0 = synchrone.
    """
    all_dates_a = sorted(dict_a.keys())
    all_dates_b = sorted(dict_b.keys())

    best_rho, best_p, best_lag = 0.0, 1.0, 0

    for lag in range(-MAX_LAG_DAYS, MAX_LAG_DAYS + 1):
        # Construire les paires alignées avec le lag
        if lag >= 0:
            # A[t] vs B[t + lag] : A précède B
            pairs = []
            for da in all_dates_a:
                # Trouver la date da + lag jours dans B
                try:
                    dt_a = datetime.strptime(da, '%Y-%m-%d')
                    dt_b = (dt_a + timedelta(days=lag)).strftime('%Y-%m-%d')
                except (ValueError, TypeError):
                    continue
                if dt_b in dict_b:
                    pairs.append((dict_a[da], dict_b[dt_b]))
        else:
            # B[t] vs A[t + |lag|] : B précède A
            pairs = []
            for db in all_dates_b:
                try:
                    dt_b = datetime.strptime(db, '%Y-%m-%d')
                    dt_a = (dt_b + timedelta(days=-lag)).strftime('%Y-%m-%d')
                except (ValueError, TypeError):
                    continue
                if dt_a in dict_a:
                    pairs.append((dict_a[dt_a], dict_b[db]))

        if len(pairs) < MIN_POINTS:
            continue

        # Garder les window_days dernières paires
        pairs = pairs[-window_days:]

        vals_a = [p[0] for p in pairs]
        vals_b = [p[1] for p in pairs]

        z_a = _zscore(vals_a)
        z_b = _zscore(vals_b)

        rho, p = spearman(z_a, z_b)

        if abs(rho) > abs(best_rho):
            best_rho, best_p, best_lag = rho, p, lag

    return best_rho, best_p, best_lag


def compute_correlations(window_days: int = WINDOW_DAYS) -> list:
    """Calcule les corrélations Spearman avec lag temporel entre paires cross-domaine.

    Phase III : pour chaque paire, teste des lags de -3 à +3 jours
    pour détecter les signaux précurseurs.

    Returns:
        Liste des paires significatives triées par |ρ| décroissant (max MAX_RESONANCES).
        Chaque entrée contient lag_days et leader (série qui bouge en premier).
    """
    all_series = _collect_all_series(window_days)

    if len(all_series) < 2:
        logger.info('[RESONANCE] Pas assez de séries (%d), skip', len(all_series))
        return []

    series_names = list(all_series.keys())
    correlations = []

    for i in range(len(series_names)):
        for j in range(i + 1, len(series_names)):
            name_a = series_names[i]
            name_b = series_names[j]
            domain_a = SERIES_REGISTRY[name_a]['domain']
            domain_b = SERIES_REGISTRY[name_b]['domain']

            if domain_a == domain_b:
                continue

            dict_a = {p['date']: p['value'] for p in all_series[name_a]}
            dict_b = {p['date']: p['value'] for p in all_series[name_b]}

            rho, p, lag = _best_lagged_correlation(dict_a, dict_b, window_days)

            if abs(rho) >= RHO_THRESHOLD and p < P_THRESHOLD:
                direction = 'positive' if rho > 0 else 'negative'
                label_a = SERIES_REGISTRY[name_a]['label']
                label_b = SERIES_REGISTRY[name_b]['label']
                sign = '+' if rho > 0 else ''

                # Identifier le leader (série qui bouge en premier)
                if lag > 0:
                    leader = name_a
                elif lag < 0:
                    leader = name_b
                else:
                    leader = None  # Synchrone

                lag_str = ''
                if lag != 0:
                    leader_label = label_a if leader == name_a else label_b
                    lag_str = f', {leader_label} mène de {abs(lag)}j'

                correlations.append({
                    'series_a': name_a,
                    'series_b': name_b,
                    'domain_a': domain_a,
                    'domain_b': domain_b,
                    'rho': round(rho, 3),
                    'p_value': round(p, 4),
                    'direction': direction,
                    'lag_days': lag,
                    'leader': leader,
                    'window_days': window_days,
                    'computed_at': datetime.utcnow().isoformat(),
                    'label': f'{label_a} ↔ {label_b} (ρ={sign}{rho:.2f}{lag_str})',
                })

    correlations.sort(key=lambda c: abs(c['rho']), reverse=True)
    correlations = correlations[:MAX_RESONANCES]

    redis_set('omega:resonance:correlations', correlations, CORRELATIONS_TTL)

    logger.info('[RESONANCE] %d corrélations (avec lag) détectées sur %d paires',
                len(correlations), len(series_names) * (len(series_names) - 1) // 2)

    for c in correlations[:3]:
        logger.info('[RESONANCE]   %s', c['label'])

    return correlations


# ══════════════════════════════════════════════════════════════════════════
# PHASE V — PROMOTION CORRÉLATIONS STABLES → RÈGLES APPRISES
# ══════════════════════════════════════════════════════════════════════════

PROMOTE_RHO_MIN = 0.70          # |rho| minimum pour promotion
PROMOTE_CONSECUTIVE_MIN = 3     # Vu >= 3 fois consecutives
PROMOTE_CONFIDENCE_INIT = 0.60  # Confiance initiale de la regle apprise
STABILITY_TTL = 604800          # 7 jours TTL compteur stabilite


def promote_stable_correlations() -> dict:
    """Analyse les correlations OMEGA et promeut les stables en chaines causales Archiviste.

    Criteres de promotion :
    - |rho| >= 0.70 (correlation forte)
    - Vu >= 3 fois consecutives (compteur dans omega:correlation_stability)
    - Pas deja enregistre comme source_type='discovered' dans Archiviste
    - Pas une chaine precedemment invalidee (confidence < 0.20)

    Returns:
        dict avec promoted (int), skipped (int), updated_counters (int)
    """
    result = {'promoted': 0, 'skipped': 0, 'updated_counters': 0, 'errors': []}

    # 1. Lire les correlations actuelles depuis Redis
    correlations = redis_get('omega:resonance:correlations')
    if not correlations or not isinstance(correlations, list):
        logger.info('[PROMOTE] Pas de correlations en cache, skip')
        return result

    rc = redis_conn()
    if not rc:
        logger.warning('[PROMOTE] Pas de connexion Redis')
        return result

    # 2. Charger l'Archiviste DB (et reparer les anciennes chaines X -> X)
    try:
        from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
        arch_db = ArchivisteDatabaseV4()
        result['repaired'] = arch_db.repair_self_loop_chains()
    except Exception as e:
        logger.error('[PROMOTE] Impossible de charger ArchivisteDatabaseV4: %s', e)
        result['errors'].append(str(e))
        return result

    # 3. Pour chaque correlation forte, mettre a jour le compteur de stabilite
    for corr in correlations:
        pair_key = f"{corr['series_a']}:{corr['series_b']}"
        rho = abs(corr.get('rho', 0))

        if rho < PROMOTE_RHO_MIN:
            continue

        stability_key = f'omega:correlation_stability:{pair_key}'

        try:
            # Incrementer le compteur consecutif
            count = rc.incr(stability_key)
            rc.expire(stability_key, STABILITY_TTL)
            result['updated_counters'] += 1

            if count < PROMOTE_CONSECUTIVE_MIN:
                logger.debug('[PROMOTE] %s: %d/%d consecutives, pas encore',
                             pair_key, count, PROMOTE_CONSECUTIVE_MIN)
                continue

            # 4. Verifier si deja enregistre comme 'discovered'
            lag = int(corr.get('lag_days', 0) or 0)
            leader = corr.get('leader')
            if leader in (corr['series_a'], corr['series_b']):
                # Une serie mene l'autre de |lag| jours : precedence temporelle
                follower = corr['series_b'] if leader == corr['series_a'] else corr['series_a']
                relation = 'precedes'
            else:
                # Correlation synchrone : aucune serie ne mene. Auparavant la meme
                # serie devenait cause et effet (X -> X) ; on garde la paire A <-> B.
                leader, follower = corr['series_a'], corr['series_b']
                relation = 'co_movement'

            def _label(series):
                return SERIES_REGISTRY.get(series, {}).get('label_en', series)

            chain_description = (
                f"OMEGA discovered: {_label(leader)} "
                f"{'leads' if relation == 'precedes' else 'moves with'} {_label(follower)} "
                f"(rho={corr['rho']}, lag={abs(lag)}d)"
            )

            # Chercher si cette paire existe deja (via mechanism qui contient pair_key)
            try:
                existing = arch_db.search_causal_chains(
                    mechanism=f'omega_resonance:{pair_key}',
                    limit=5
                )
                already_exists = False
                for chain in (existing or []):
                    # Verifier si invalidee (confidence trop basse)
                    if chain.get('confidence', 0.5) < 0.20:
                        logger.info('[PROMOTE] %s: chaine existante invalidee (conf=%.2f), skip',
                                    pair_key, chain.get('confidence', 0))
                        result['skipped'] += 1
                        already_exists = True
                        break
                    else:
                        logger.debug('[PROMOTE] %s: deja enregistre, skip', pair_key)
                        result['skipped'] += 1
                        already_exists = True
                        break

                if already_exists:
                    continue
            except Exception as e:
                logger.debug('[PROMOTE] search_causal_chains: %s', e)

            # 5. Enregistrer comme nouvelle chaine causale via save_causal_chain
            confidence = min(PROMOTE_CONFIDENCE_INIT, rho)
            import hashlib
            chain_id = hashlib.md5(f'discovered:{pair_key}'.encode()).hexdigest()[:16]

            chain_data = {
                'chain_id': chain_id,
                'cause': leader,
                'effect': follower,
                'mechanism': f'omega_resonance:{pair_key}',
                'confidence': confidence,
                'source_type': 'discovered',
                'source_document': 'OMEGA Phase V auto-discovery',
                'keywords': [corr['series_a'], corr['series_b'], 'discovered', 'resonance'],
                'asset_classes': [],
                'historical_examples': [{
                    'description': chain_description,
                    'relation': relation,
                    'rho': corr['rho'],
                    'direction': 'positive' if corr['rho'] > 0 else 'negative',
                    'lag_days': abs(lag),
                    'consecutive_observations': count,
                    'promoted_at': datetime.utcnow().isoformat(),
                }],
            }

            try:
                arch_db.save_causal_chain(chain_data)
                result['promoted'] += 1
                logger.info('[PROMOTE] Nouvelle regle apprise: %s (rho=%.2f, lag=%dj, %dx consecutif)',
                            pair_key, rho, lag, count)
            except Exception as e:
                logger.warning('[PROMOTE] Erreur enregistrement %s: %s', pair_key, e)
                result['errors'].append(f'{pair_key}: {e}')

        except Exception as e:
            logger.warning('[PROMOTE] Erreur traitement %s: %s', pair_key, e)
            result['errors'].append(f'{pair_key}: {e}')

    # 6. Reset les compteurs de paires qui ne sont plus fortes
    # (disparues des correlations = pas stable)
    try:
        strong_pairs = set()
        for corr in correlations:
            if abs(corr.get('rho', 0)) >= PROMOTE_RHO_MIN:
                strong_pairs.add(f"{corr['series_a']}:{corr['series_b']}")

        # Scanner les cles de stabilite existantes
        cursor = 0
        while True:
            cursor, keys = rc.scan(cursor, match='omega:correlation_stability:*', count=100)
            for key in keys:
                key_str = key.decode() if isinstance(key, bytes) else key
                pair = key_str.replace('omega:correlation_stability:', '')
                if pair not in strong_pairs:
                    rc.delete(key_str)
                    logger.debug('[PROMOTE] Reset compteur instable: %s', pair)
            if cursor == 0:
                break
    except Exception as e:
        logger.debug('[PROMOTE] Reset compteurs: %s', e)

    logger.info('[PROMOTE] Resultat: %d promues, %d skipped, %d compteurs mis a jour',
                result['promoted'], result['skipped'], result['updated_counters'])
    return result


# ══════════════════════════════════════════════════════════════════════════
# DIAGNOSTIC
# ══════════════════════════════════════════════════════════════════════════

def get_resonance_status() -> dict:
    """État complet du système de résonance pour monitoring/debug."""
    status = {
        'series': {},
        'correlations': [],
        'healthy': True,
    }

    for name in SERIES_REGISTRY:
        buf = _get_ring_buffer(name)
        status['series'][name] = {
            'points': len(buf),
            'domain': SERIES_REGISTRY[name]['domain'],
            'latest': buf[-1] if buf else None,
            'ready': len(buf) >= MIN_POINTS,
        }

    corr = redis_get('omega:resonance:correlations')
    if corr and isinstance(corr, list):
        status['correlations'] = corr
        status['correlation_count'] = len(corr)
    else:
        status['correlation_count'] = 0

    ready_count = sum(1 for s in status['series'].values() if s['ready'])
    status['ready_series'] = ready_count
    status['total_series'] = len(SERIES_REGISTRY)
    status['healthy'] = ready_count >= 2

    return status
