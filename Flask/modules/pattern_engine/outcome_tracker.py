"""
Flask/modules/pattern_engine/outcome_tracker.py
Mesure les outcomes reels a T+7, T+14, T+30 pour chaque snapshot pending.
Compare les resultats aux scenarios Oracle enregistres dans le snapshot.

v2 (audit du 16/10/2026, P1) : la suite est mesurée dans l'archive des prix, entre la dernière clôture du jour de la
photographie et la première clôture à l'horizon. La v1 la mesurait le jour du contrôle, avec les cours du moment : une
photographie contrôlée en retard recevait la même suite à T+7, T+14 et T+30. Une série absente donne None (avant : un
VIX absent valait 0, soit « −20 points »).
"""

import json
import logging
from datetime import datetime, timedelta, timezone

from .market_features import ARCHIVE_SOURCE, OUTCOME_GRACE_DAYS, OUTCOME_SYMBOLS, close_on_or_after, close_on_or_before
from .models import ENGINE_VERSION

logger = logging.getLogger(__name__)

HORIZONS = [7, 14, 30]  # jours
SIGNIFICANT_SPY_MOVE = 1.0      # % : en deçà, la suite est « neutre »

# Scénarios de l'Oracle et direction annoncée pour le S&P ; « neutre » n'annonce aucune direction
_SCENARIO_DIRECTION = {'optimiste': 'up', 'pessimiste': 'down', 'neutre': None}
_REALIZED_SCENARIO = {'up': 'optimiste', 'down': 'pessimiste', 'neutral': 'neutre'}


def _archive():
    from Flask.modules.archive.store import PgArchiveStore
    return PgArchiveStore()


def _safe_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _pct_change(old, new):
    """Calcule le pourcentage de variation."""
    if old is None or new is None or old == 0:
        return None
    try:
        return round(((float(new) - float(old)) / float(old)) * 100, 3)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _match_scenario(oracle_scenarios, outcome_direction, magnitude):
    """
    Compare la suite réelle au scénario le plus probable de l'Oracle enregistré dans la photographie.
    Retourne (scénario le plus probable, direction_match, magnitude_match, probabilité donnée à ce qui s'est produit).

    direction_match vaut None — rien n'est validé — quand l'Oracle n'a rien prévu : repli statique (scénarios écrits
    d'avance, sans modèle), scénario « neutre » le plus probable, ou probabilités absentes. magnitude_match est
    toujours None : l'Oracle n'annonce pas d'ampleur. (v1 : format dict ignoré, mots-clés cherchés dans les
    descriptions, « neutre » comptait comme une réussite, probabilité absente lue 0,3.)
    """
    if not isinstance(oracle_scenarios, dict) or oracle_scenarios.get('_source') == 'fallback_static':
        return None, None, None, None
    probs = {name: _safe_float((oracle_scenarios.get(name) or {}).get('probability'))
             for name in _SCENARIO_DIRECTION if isinstance(oracle_scenarios.get(name), dict)}
    probs = {k: v for k, v in probs.items() if v is not None}
    if not probs:
        return None, None, None, None
    best = max(probs, key=probs.get)
    realized = probs.get(_REALIZED_SCENARIO.get(outcome_direction))
    predicted = _SCENARIO_DIRECTION[best]
    if predicted is None or outcome_direction is None:
        return best, None, None, realized
    return best, predicted == outcome_direction, None, realized


def measure(store, symbol, snapshot_day, target_day):
    """(clôture de base, date, clôture à l'horizon, date) ; None aux places introuvables."""
    base = close_on_or_before(store, symbol, snapshot_day)
    out = close_on_or_after(store, symbol, target_day)
    return (base[1] if base else None, base[0] if base else None,
            out[1] if out else None, out[0] if out else None)


def check_outcomes(redis_conn, db_manager):
    """
    Pour chaque photographie v2 en attente dont un horizon est échu, mesure la suite dans l'archive des prix et
    l'enregistre. Retourne le nombre de suites enregistrées. (`redis_conn` n'est plus lu : la v1 y prenait les cours
    du jour du contrôle.)
    """
    conn = db_manager.get_connection()
    now = datetime.utcnow()
    outcomes_recorded = 0

    rows = conn.execute(
        "SELECT snapshot_id, created_at, spy_price, vix_value, yield_10y, "
        "btc_price, gold_price, oracle_scenarios "
        "FROM causal_snapshots WHERE resolution_status = 'pending' AND engine_version = %s "
        "ORDER BY created_at ASC", (ENGINE_VERSION,)
    ).fetchall()
    if not rows:
        return 0

    store = _archive()
    # L'archive doit être lisible et à jour : sinon une panne se lirait comme des suites absentes, et les
    # photographies seraient closes sans mesure passé le délai de grâce
    try:
        recent = store.rows(ARCHIVE_SOURCE, OUTCOME_SYMBOLS['spy'], since=datetime.now(timezone.utc) - timedelta(days=7))
    except Exception as e:
        logger.warning("[PATTERN_ENGINE] Archive des prix inaccessible — suites non mesurées : %s", e)
        return 0
    if not recent:
        logger.warning("[PATTERN_ENGINE] Archive des prix sans clôture SPY depuis 7 jours — suites non mesurées")
        return 0

    for row in rows:
        snapshot_id = row[0]
        created_at = row[1]
        if isinstance(created_at, str):
            try:
                created_at = datetime.fromisoformat(created_at)
            except ValueError:
                continue
        if getattr(created_at, 'tzinfo', None):
            created_at = created_at.replace(tzinfo=None) - (created_at.utcoffset() or timedelta(0))
        oracle_scenarios = row[7]
        if isinstance(oracle_scenarios, str):
            try:
                oracle_scenarios = json.loads(oracle_scenarios)
            except (json.JSONDecodeError, TypeError):
                oracle_scenarios = {}

        all_horizons_done = True
        snapshot_day = created_at.date()

        for horizon in HORIZONS:
            target_day = snapshot_day + timedelta(days=horizon)
            if now.date() < target_day:
                all_horizons_done = False
                continue

            existing = conn.execute(
                "SELECT id FROM causal_outcomes WHERE snapshot_id = %s AND horizon_days = %s",
                (snapshot_id, horizon)
            ).fetchone()
            if existing:
                continue

            m = {name: measure(store, symbol, snapshot_day, target_day) for name, symbol in OUTCOME_SYMBOLS.items()}
            if m['spy'][2] is None and now.date() <= target_day + timedelta(days=OUTCOME_GRACE_DAYS):
                all_horizons_done = False          # clôture de l'horizon pas encore archivée : on repassera
                continue

            spy_change = _pct_change(m['spy'][0], m['spy'][2])
            vix_change = round(m['vix'][2] - m['vix'][0], 3) if None not in (m['vix'][0], m['vix'][2]) else None
            yield_change = round(m['tnx'][2] - m['tnx'][0], 3) if None not in (m['tnx'][0], m['tnx'][2]) else None
            btc_change = _pct_change(m['btc'][0], m['btc'][2])
            gold_change = _pct_change(m['gold'][0], m['gold'][2])

            outcome_direction = None
            if spy_change is not None:
                outcome_direction = ('down' if spy_change < -SIGNIFICANT_SPY_MOVE else
                                     'up' if spy_change > SIGNIFICANT_SPY_MOVE else 'neutral')
            best_scenario, dir_match, mag_match, sc_score = _match_scenario(
                oracle_scenarios, outcome_direction, abs(spy_change) if spy_change is not None else None)

            try:
                conn.execute("""
                    INSERT INTO causal_outcomes (
                        snapshot_id, horizon_days,
                        spy_price, spy_change_pct,
                        vix_value, vix_change,
                        yield_10y, yield_change,
                        btc_price, btc_change_pct,
                        gold_price, gold_change_pct,
                        best_matching_scenario, direction_match,
                        magnitude_match, scenario_score,
                        base_date, outcome_date, source, engine_version
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                """, (
                    snapshot_id, horizon,
                    m['spy'][2], spy_change,
                    m['vix'][2], vix_change,
                    m['tnx'][2], yield_change,
                    m['btc'][2], btc_change,
                    m['gold'][2], gold_change,
                    best_scenario, dir_match,
                    mag_match, sc_score,
                    m['spy'][1], m['spy'][3], ARCHIVE_SOURCE, ENGINE_VERSION,
                ))
                conn.commit()
                outcomes_recorded += 1
                logger.info(
                    "[PATTERN_ENGINE] Outcome T+%d pour %s: SPY=%s%% (%s → %s), VIX=%s, dir_match=%s",
                    horizon, snapshot_id, spy_change, m['spy'][1], m['spy'][3], vix_change, dir_match,
                )
            except Exception as e:
                logger.error("[PATTERN_ENGINE] INSERT outcome error: %s", e)
                all_horizons_done = False

        if all_horizons_done:
            try:
                conn.execute(
                    "UPDATE causal_snapshots SET resolution_status = 'resolved', "
                    "resolved_at = NOW() WHERE snapshot_id = %s",
                    (snapshot_id,)
                )
                conn.commit()
            except Exception as e:
                logger.error("[PATTERN_ENGINE] resolve snapshot error: %s", e)

    return outcomes_recorded
