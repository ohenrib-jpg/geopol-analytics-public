"""
Flask/modules/pattern_engine/chain_validator.py
Valide les outcomes et cree des chaines causales validees.
Classification automatique par pattern_type (13 categories).

v2 (audit du 16/10/2026, P1) : une chaîne est « validée » quand sa photographie (v2) et sa suite, mesurée à l'horizon
dans l'archive des prix, sont justes, et que la suite est significative. La confiance dit l'ampleur de la suite et la
couverture de la photographie ; la comparaison à l'Oracle est publiée à part (direction_accuracy) et n'entre plus dans
la confiance. Une valeur absente ne déclenche aucune règle (v1 : absente = 0, si bien que « largeur < 35 » était vraie
sans donnée), et la largeur se lit dans son sens (BSI élevé = marché concentré, stress).
"""

import logging
import uuid

from .models import ENGINE_VERSION

logger = logging.getLogger(__name__)

# Suite significative à l'horizon : S&P ou or au-delà de 2 %, ou VIX au-delà de 5 points
SIGNIFICANT = {'spy_change_pct': 2.0, 'gold_change_pct': 2.0, 'vix_change': 5.0}
MAGNITUDE_SCALE = {'spy_change_pct': 5.0, 'gold_change_pct': 5.0, 'vix_change': 12.5}
MIN_CONFIDENCE = 0.3


def _safe_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _get_snap_val(snapshot, field, default=None):
    """Extrait une valeur du snapshot (dict ou Row)."""
    if isinstance(snapshot, dict):
        return snapshot.get(field, default)
    if hasattr(snapshot, 'get'):
        return snapshot.get(field, default)
    return getattr(snapshot, field, default)


def _gt(value, threshold):
    return value is not None and value > threshold


def _lt(value, threshold):
    return value is not None and value < threshold


def classify_pattern(snapshot, outcome):
    """
    Regles heuristiques pour assigner un pattern_type (13 categories).
    Une règle ne joue que si toutes ses valeurs sont mesurées.
    """
    def snap(field):
        return _safe_float(_get_snap_val(snapshot, field))

    def out(field):
        return _safe_float(_get_snap_val(outcome, field))

    bed, refuge, fng, carry = snap('bed_score'), snap('refuge_score'), snap('fng_score'), snap('carry_score')
    lsi, breadth, cascade = snap('lsi_score'), snap('breadth_score'), snap('cascade_score')
    corr, energy_risk = snap('correlation_spy_tlt'), snap('energy_risk')
    omega_rl = _get_snap_val(snapshot, 'omega_risk_level')
    per_fwd_spread, sector_rot = snap('per_forward_spread'), snap('sector_rotation_score')
    gold_rate_corr, freight_5d = snap('gold_rate_correlation'), snap('bdi_change_5d')

    gold_chg, spy_chg, vix_chg = out('gold_change_pct'), out('spy_change_pct'), out('vix_change')

    # ── Classifications Pensee8 (prioritaires si données disponibles) ──
    if _gt(per_fwd_spread, 8) and _lt(spy_chg, -3):
        return 'valuation_divergence'
    if _gt(sector_rot, 60) and _lt(spy_chg, -1):
        return 'semiconductor_rotation'
    # v1 : « BDI > 2000 » sur une clé qui contient l'ETF BDRY (~10 $) : jamais vrai
    if _gt(freight_5d, 10) and _gt(energy_risk, 60):
        return 'chokepoint_disruption'
    if _gt(cascade, 50) and _gt(energy_risk, 50) and omega_rl in ('CRITICAL', 'HIGH'):
        return 'infrastructure_break'
    if _gt(gold_rate_corr, 0.3) and _gt(gold_chg, 1):
        return 'gold_rate_decorrelation'

    # ── Classifications originales ──
    if _gt(refuge, 50) and _gt(gold_chg, 1):
        return 'flight_to_safety'
    if _gt(bed, 55) and _lt(spy_chg, -2):
        return 'bond_stress_correction'
    if omega_rl == 'CRITICAL' and _gt(cascade, 40):
        return 'geopolitical_escalation'
    if _gt(carry, 50) and _gt(vix_chg, 5):
        return 'carry_unwind'
    # BSI : 0 = marché large et sain, 100 = concentration extrême (v1 : « < 35 », échelle lue à l'envers)
    if _gt(lsi, 55) and _gt(breadth, 65):
        return 'liquidity_squeeze'
    if _gt(corr, 0.6) and _gt(cascade, 40):
        return 'contagion_spread'
    if _gt(fng, 70) and _gt(spy_chg, 2):
        return 'risk_appetite_return'

    return 'generic_stress'


def _build_conditions_summary(snapshot):
    """Resume lisible des conditions du snapshot (valeurs mesurées seulement)."""
    parts = []
    fields = [
        ('omega_risk_level', 'OMEGA'),
        ('bed_score', 'BED'),
        ('vix_value', 'VIX'),
        ('carry_score', 'Carry'),
        ('cascade_score', 'Cascade'),
        ('fng_score', 'F&G'),
        ('breadth_score', 'BSI'),
        ('refuge_score', 'Refuge'),
        ('lsi_score', 'LSI'),
        ('sox_trend_gap', 'SOXX/MM200 %'),
        ('bdi_change_5d', 'BDRY 5 s. %'),
        ('per_forward_spread', 'PER/Fwd'),
        ('gold_rate_correlation', 'Au/10Y'),
        ('sector_rotation_score', 'SectRot'),
    ]
    for field, label in fields:
        val = _get_snap_val(snapshot, field)
        if val is not None:
            if isinstance(val, float):
                parts.append(f"{label}={val:.1f}")
            else:
                parts.append(f"{label}={val}")
    return ', '.join(parts)


def _build_outcome_summary(outcome, horizon):
    """Resume lisible de l'outcome."""
    parts = [f"T+{horizon}j"]
    for field, label, unit in [
        ('spy_change_pct', 'S&P', '%'),
        ('vix_change', 'VIX', ' pts'),
        ('gold_change_pct', 'Gold', '%'),
        ('btc_change_pct', 'BTC', '%'),
    ]:
        val = _get_snap_val(outcome, field)
        if val is not None:
            sign = '+' if float(val) >= 0 else ''
            parts.append(f"{label} {sign}{float(val):.1f}{unit}")
    return ', '.join(parts)


def outcome_confidence(outcome, snapshot_coverage):
    """Ampleur de la suite (la plus forte des mesures significatives, ramenée à 0-1) × couverture de la
    photographie ; None si aucune mesure n'est significative ou si la couverture est inconnue."""
    magnitudes = []
    for field, threshold in SIGNIFICANT.items():
        v = _safe_float(outcome.get(field))
        if v is not None and abs(v) > threshold:
            magnitudes.append(min(1.0, abs(v) / MAGNITUDE_SCALE[field]))
    cov = _safe_float(snapshot_coverage)
    if not magnitudes or cov is None:
        return None
    return round(max(magnitudes) * cov, 3)


def _as_dict(row, columns=None):
    if hasattr(row, 'keys'):
        return {k: row[k] for k in row.keys()}
    return dict(zip(columns or (), row))


def validate_outcomes(db_manager):
    """
    Examine les suites v2 enregistrées et crée des validated_chains quand la suite est significative.
    Retourne le nombre de chaines creees.
    """
    conn = db_manager.get_connection()
    chains_created = 0

    rows = conn.execute("""
        SELECT o.id, o.snapshot_id, o.horizon_days, o.direction_match,
               o.magnitude_match, o.scenario_score,
               o.spy_change_pct, o.vix_change, o.gold_change_pct, o.btc_change_pct
        FROM causal_outcomes o
        LEFT JOIN validated_chains vc ON vc.outcome_id = o.id
        WHERE vc.id IS NULL AND o.engine_version = %s
        AND (ABS(o.spy_change_pct) > %s OR ABS(o.gold_change_pct) > %s OR ABS(o.vix_change) > %s)
    """, (ENGINE_VERSION, SIGNIFICANT['spy_change_pct'], SIGNIFICANT['gold_change_pct'],
          SIGNIFICANT['vix_change'])).fetchall()

    for row in rows:
        outcome_id, snapshot_id, horizon_days, direction_match = row[0], row[1], row[2], row[3]

        snap_row = conn.execute(
            "SELECT * FROM causal_snapshots WHERE snapshot_id = %s",
            (snapshot_id,)
        ).fetchone()
        if not snap_row:
            continue
        # Lecture par nom de colonne : la v1 plaquait 36 noms sur SELECT * et perdait les colonnes ajoutées ensuite
        snapshot = _as_dict(snap_row)
        if snapshot.get('engine_version') != ENGINE_VERSION:
            continue                    # photographie héritée : jamais validée

        outcome = {
            'spy_change_pct': _safe_float(row[6]),
            'vix_change': _safe_float(row[7]),
            'gold_change_pct': _safe_float(row[8]),
            'btc_change_pct': _safe_float(row[9]),
        }
        confidence = outcome_confidence(outcome, snapshot.get('coverage'))
        if confidence is None or confidence < MIN_CONFIDENCE:
            continue

        pattern_type = classify_pattern(snapshot, outcome)
        chain_id = f"chain_{uuid.uuid4().hex[:12]}"
        conditions_summary = _build_conditions_summary(snapshot)
        outcome_summary = _build_outcome_summary(outcome, horizon_days)
        significant = [f for f, t in SIGNIFICANT.items() if outcome.get(f) is not None and abs(outcome[f]) > t]

        try:
            conn.execute("""
                INSERT INTO validated_chains (
                    chain_id, snapshot_id, outcome_id,
                    pattern_type, confidence, horizon_days,
                    conditions_summary, outcome_summary,
                    direction_accuracy, magnitude_accuracy, cross_domain_score, engine_version
                ) VALUES (
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s,
                    %s, %s, %s, %s
                )
            """, (
                chain_id, snapshot_id, outcome_id,
                pattern_type, confidence, horizon_days,
                conditions_summary, outcome_summary,
                None if direction_match is None else (1.0 if direction_match else 0.0),
                None,                                   # l'Oracle n'annonce pas d'ampleur
                round(len(significant) / len(SIGNIFICANT), 3),
                ENGINE_VERSION,
            ))
            conn.commit()
            chains_created += 1
            logger.info(
                "[PATTERN_ENGINE] Chain %s: type=%s, confidence=%.2f, %s → %s",
                chain_id, pattern_type, confidence, conditions_summary[:60], outcome_summary,
            )
        except Exception as e:
            logger.error("[PATTERN_ENGINE] INSERT chain error: %s", e)

    return chains_created
