# Flask/oracle/game_theory_bridge.py
"""
Pont Théorie des jeux → Oracle : lit les résumés des scénarios par le catalogue commun et les ramène sur 0-1.

Règles (audit, addendum 58 ; consigne de l'auteur du 01/11/2026 : « être prudent » avec le 0,5 de la théorie des jeux,
qui peut être une absence, mais aussi un équilibre ou un point de bascule)
- Un 0,5 calculé (niveau de risque « elevated ») est une mesure et reste une mesure.
- Un scénario sans résumé, au niveau de risque absent ou inconnu, ou dont aucune entrée n'est observée (`data_coverage`
  nulle : le jeu n'a tourné que sur ses a priori) ne compte pas. Aucun scénario retenu : le domaine est absent (None)
  et entre dans la fusion comme ignorance totale. Auparavant, un risque manquant valait « moderate » (0,30) et l'absence
  de tout scénario 0,5.
- Les cinq scénarios du registre sont lus (le scénario du levier chinois, lu par le Trade-Bot, ne l'était pas ici).
"""

import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Niveau de risque du scénario (projector.get_summary) → 0-1
_RISK_MAP = {
    'low':      0.10,
    'moderate': 0.30,
    'elevated': 0.50,
    'high':     0.70,
    'critical': 0.90,
}

SCENARIOS = ('ormuz', 'red_sea', 'taiwan', 'kashmir', 'china_triple_leverage')


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def summarize(summaries: dict, ages: Optional[dict] = None) -> dict:
    """summaries : {scénario: résumé ou None}. Rend le domaine « théorie des jeux » de l'Oracle."""
    ages = ages or {}
    kept, skipped, raw = [], {}, {}
    for sid in SCENARIOS:
        s = summaries.get(sid)
        if not isinstance(s, dict):
            skipped[sid] = 'résumé absent'
            continue
        risk = s.get('overall_risk')
        if risk == 'undetermined':
            skipped[sid] = 'risque indéterminé (ignorance dominante ou entrées non mesurées)'
            continue
        if risk not in _RISK_MAP:
            skipped[sid] = f'niveau de risque {"absent" if risk is None else "inconnu : " + str(risk)}'
            continue
        cov = _num(s.get('data_coverage'))
        if cov is not None and cov <= 0:
            skipped[sid] = 'aucune entrée observée (a priori seuls)'
            continue
        deltas = s.get('delta_signals') if isinstance(s.get('delta_signals'), dict) else {}
        devs = [min(1.0, max(0.0, d)) for d in (_num(v) for v in deltas.values()) if d is not None]
        entry = {
            'risk': risk, 'risk_score': _RISK_MAP[risk], 'coverage': cov,
            'escalation_belief': _num(s.get('escalation_belief')),
            'ds_ignorance': _num(s.get('ds_ignorance')),
            'nash_deviation_max': max(devs) if devs else None,
            'game_value': s.get('game_value'), 'age_s': ages.get(sid),
        }
        kept.append(entry)
        raw[sid] = entry

    if not kept:
        return {'composite': None, 'coverage': 0.0, 'nash_deviation_max': None, 'escalation_pressure': None,
                'ds_ignorance_mean': None, 'risk_level': None, 'sources': [], 'raw': {}, 'skipped': skipped}

    worst = max(kept, key=lambda e: e['risk_score'])
    esc = [e['escalation_belief'] for e in kept if e['escalation_belief'] is not None]
    devs = [e['nash_deviation_max'] for e in kept if e['nash_deviation_max'] is not None]
    covs = [e['coverage'] for e in kept if e['coverage'] is not None]
    composite = sum(e['risk_score'] for e in kept) / len(kept)
    ign = _mean(e['ds_ignorance'] for e in kept)
    return {
        'composite':           round(composite, 4),
        # part des scénarios retenus, pondérée par la couverture observée de chacun quand elle est publiée
        'coverage':            round(sum(covs + [1.0] * (len(kept) - len(covs))) / len(SCENARIOS), 3),
        'nash_deviation_max':  round(max(devs), 4) if devs else None,
        'escalation_pressure': round(max(esc), 4) if esc else None,
        'ds_ignorance_mean':   round(ign, 4) if ign is not None else None,
        'risk_level':          worst['risk'],
        'sources':             [f'game_theory:{sid}' for sid in raw],
        'raw':                 raw,
        'skipped':             skipped,
    }


def extract_gt_signals(read=None) -> dict:
    """Lit `game_theory:{scénario}:latest` (catalogue : valeur, âge) pour les scénarios du registre."""
    if read is None:
        try:
            from Flask.lib import data_catalog as catalog
            read = catalog.reader()
        except Exception as e:
            logger.warning('[GT_BRIDGE] catalogue indisponible : %s', e)
            return summarize({})
    summaries, ages = {}, {}
    for sid in SCENARIOS:
        try:
            env = read(f'game_theory:{sid}:latest')
        except Exception as e:
            logger.debug('[GT_BRIDGE] %s illisible : %s', sid, e)
            continue
        if getattr(env, 'status', 'absent') != 'absent':
            summaries[sid] = env.value
            ages[sid] = round(env.age_s) if getattr(env, 'age_s', None) is not None else None
    out = summarize(summaries, ages)
    logger.info('[GT_BRIDGE] %d scénario(s) retenu(s) — composite=%s risque=%s écartés=%s',
                len(out['raw']), out['composite'], out['risk_level'], out['skipped'])
    return out
