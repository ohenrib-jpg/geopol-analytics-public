"""
Alertes commerciales calibrées (audit du 14/10/2026, A06 ; décision du 15/10/2026 : « Activer, seuils calibrés »).

Le service de production renvoyait « détection non disponible » ; l'ancien service en double répondait « succès »
avec des zéros quand COMTRADE échouait, et ses seuils (5 % de variation, 10 Md$ de déficit) n'étaient calibrés sur
rien. Ici :

- 10 pays prioritaires, 4 produits stratégiques, importations et exportations en valeur (USD) ;
- un seul appel COMTRADE par pays couvre toutes les années et tous les produits (paramètres multi-valeurs), au lieu
  d'une boucle séquentielle année par année ; le connecteur garde la réponse 7 jours (Redis et base) et passe par le
  gouverneur de quotas ;
- variation annuelle c_t = ln(v_t / v_{t-1}), seulement entre deux années consécutives mesurées : une année absente
  n'est jamais remplacée par zéro ;
- seuil calibré sur l'historique propre de la série : z = (c_dernier - moyenne des c passés) / écart-type des c
  passés (plancher PLANCHER_ECART_TYPE) ; |z| >= 2 moyenne, >= 2,5 haute, >= 3 critique (seuils fixés a priori) ;
- moins de MIN_HISTORIQUE variations passées : seuil non calibré, alerte seulement au-delà de +50 % / -33 %, sévérité
  moyenne au plus, et l'alerte le dit ;
- la couverture (séries mesurées, non calibrées, en retard, absentes, pays injoignables) est publiée avec le résultat.
"""

import json
import logging
import math
import statistics
from datetime import datetime, timezone
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

PRIORITY_COUNTRIES = {
    'US': {'name': 'États-Unis', 'code': '842'},
    'CN': {'name': 'Chine', 'code': '156'},
    'EU27': {'name': 'Union européenne', 'code': '97'},
    'JP': {'name': 'Japon', 'code': '392'},
    'DE': {'name': 'Allemagne', 'code': '276'},
    'FR': {'name': 'France', 'code': '251'},
    'GB': {'name': 'Royaume-Uni', 'code': '826'},
    'IN': {'name': 'Inde', 'code': '699'},
    'KR': {'name': 'Corée du Sud', 'code': '410'},
    'BR': {'name': 'Brésil', 'code': '76'},
}

STRATEGIC_PRODUCTS = {
    '280530': 'Terres rares',
    '280519': 'Lithium',
    '854231': 'Circuits intégrés',
    '270900': 'Pétrole',
}

FLOWS = {'M': 'importations', 'X': 'exportations'}

ANNEES = 12                       # fenêtre demandée : jusqu'à 11 variations annuelles
MIN_HISTORIQUE = 5                # variations passées nécessaires pour calibrer le seuil
PLANCHER_ECART_TYPE = 0.05        # une série très régulière ne fait pas d'une variation de 3 % un « 5 écarts-types »
SEUILS_Z = ((3.0, 'CRITICAL'), (2.5, 'HIGH'), (2.0, 'MEDIUM'))
SEUIL_NON_CALIBRE = math.log(1.5)  # +50 % / -33 %

SNAPSHOT_KEY = 'economic:trade_alerts:latest'
SNAPSHOT_DB_KEY = 'trade_alerts:latest'
SNAPSHOT_TTL_S = 8 * 86400        # tâche quotidienne ; au-delà de 8 jours, le résultat n'est plus servi

NON_DISPONIBLE = 'Détection non disponible'


def annual_changes(points: Dict[int, float]) -> List[tuple]:
    """[(année, ln(v_année / v_année-1))] pour les années consécutives toutes deux mesurées et non nulles."""
    out = []
    for year in sorted(points):
        prev = points.get(year - 1)
        cur = points[year]
        if prev is not None and prev > 0 and cur is not None and cur > 0:
            out.append((year, math.log(cur / prev)))
    return out


def assess_series(points: Dict[int, float], newest_year: int) -> dict:
    """Statut d'une série annuelle : measured (avec z ou non calibrée), stale (dernière variation trop ancienne),
    insufficient (aucune variation calculable) ou missing (aucune valeur)."""
    if not points:
        return {'status': 'missing'}
    changes = annual_changes(points)
    if not changes:
        return {'status': 'insufficient', 'years': sorted(points)}
    last_year, change = changes[-1]
    if last_year < newest_year - 1:
        return {'status': 'stale', 'last_year': last_year}

    history = [c for _, c in changes[:-1]]
    out = {'status': 'measured', 'year': last_year, 'change': change, 'n_history': len(history),
           'current': points[last_year], 'previous': points[last_year - 1],
           'variation_percent': (math.exp(change) - 1) * 100}
    if len(history) >= MIN_HISTORIQUE:
        sd = max(statistics.stdev(history), PLANCHER_ECART_TYPE)
        z = (change - statistics.fmean(history)) / sd
        out.update(calibrated=True, z=z,
                   severity=next((sev for seuil, sev in SEUILS_Z if abs(z) >= seuil), None))
    else:
        out.update(calibrated=False, z=None,
                   severity='MEDIUM' if abs(change) >= SEUIL_NON_CALIBRE else None)
    return out


def _points(values: dict, reporter: str, hs: str, flow: str) -> Dict[int, float]:
    cells = (((values.get(reporter) or {}).get(hs) or {}).get(flow) or {})
    return {int(y): float(c['value_usd']) for y, c in cells.items()
            if isinstance(c, dict) and c.get('value_usd') is not None}


def _alert(iso: str, country: dict, hs: str, flow: str, a: dict, computed_at: str) -> dict:
    product = STRATEGIC_PRODUCTS[hs]
    up = a['change'] > 0
    kind = ('HAUSSE_' if up else 'CHUTE_') + ('IMPORTS' if flow == 'M' else 'EXPORTS')
    pct = a['variation_percent']
    if a['calibrated']:
        z_fr = f"{a['z']:+.1f}".replace('.', ',')
        why = f"{z_fr} écarts-types par rapport à sa variation habituelle, {a['n_history']} ans d'historique"
        threshold = '|z| ≥ 2'
    else:
        why = (f"seuil non calibré, {a['n_history']} variation(s) d'historique : "
               f"alerte au-delà de +50 % / -33 %")
        threshold = '+50 % / -33 % (non calibré)'
    return {
        'id': f"{iso}_{a['year']}_{hs}_{flow}",
        'type': kind,
        'severity': a['severity'],
        'country_code': iso,
        'country_name': country['name'],
        'year': a['year'],
        'hs_code': hs,
        'product_name': product,
        'flow': flow,
        'indicator': f"{FLOWS[flow].capitalize()} — {product} (HS {hs})",
        'current_value': round(a['current'], 0),
        'previous_value': round(a['previous'], 0),
        'variation_percent': round(pct, 2),
        'z_score': None if a['z'] is None else round(a['z'], 2),
        'calibrated': a['calibrated'],
        'history_changes': a['n_history'],
        'threshold': threshold,
        'direction': 'HAUSSE' if up else 'BAISSE',
        'message': (f"{country['name']} : {FLOWS[flow]} de {product.lower()} {pct:+.0f} % en {a['year']} "
                    f"({why})"),
        'timestamp': computed_at,
    }


def detect(series_by_country: Dict[str, dict], newest_year: int, computed_at: str,
           countries: Optional[Dict[str, dict]] = None) -> dict:
    """Alertes et couverture à partir des réponses de ComtradeConnector.get_annual_series (une par pays)."""
    countries = countries or PRIORITY_COUNTRIES
    alerts, missing, unavailable = [], [], []
    counts = {'measured': 0, 'calibrated': 0, 'uncalibrated': 0, 'stale': 0, 'missing': 0}
    history = {}
    for iso, country in countries.items():
        resp = series_by_country.get(iso) or {}
        if not resp.get('success'):
            unavailable.append({'country': iso, 'error': resp.get('error') or 'non interrogé'})
            counts['missing'] += len(STRATEGIC_PRODUCTS) * len(FLOWS)
            continue
        values = resp.get('values') or {}
        for hs, product in STRATEGIC_PRODUCTS.items():
            for flow in FLOWS:
                pts = _points(values, country['code'], hs, flow)
                if pts:
                    history.setdefault(iso, {}).setdefault(hs, {})[flow] = {str(y): v for y, v in sorted(pts.items())}
                a = assess_series(pts, newest_year)
                if a['status'] == 'measured':
                    counts['measured'] += 1
                    counts['calibrated' if a['calibrated'] else 'uncalibrated'] += 1
                    if a['severity']:
                        alerts.append(_alert(iso, country, hs, flow, a, computed_at))
                    continue
                counts['stale' if a['status'] == 'stale' else 'missing'] += 1
                missing.append(f"{iso} · {product} · {FLOWS[flow]}"
                               + (f" (dernière variation {a['last_year']})" if a['status'] == 'stale' else ''))

    order = {'CRITICAL': 0, 'HIGH': 1, 'MEDIUM': 2}
    alerts.sort(key=lambda x: (order.get(x['severity'], 3), -abs(x['z_score'] or 0)))
    requested = len(countries) * len(STRATEGIC_PRODUCTS) * len(FLOWS)
    computed = counts['measured'] > 0
    out = {
        'success': True,
        'computed': computed,
        'alerts': alerts,
        'stats': stats_of(alerts),
        'coverage': {'series_requested': requested, 'series_measured': counts['measured'],
                     'series_calibrated': counts['calibrated'], 'series_uncalibrated': counts['uncalibrated'],
                     'series_stale': counts['stale'], 'series_missing': counts['missing'],
                     'missing': missing, 'countries_unavailable': unavailable},
        'method': {'variation': 'ln(v_t / v_t-1), années consécutives mesurées', 'min_history': MIN_HISTORIQUE,
                   'std_floor': PLANCHER_ECART_TYPE, 'z_thresholds': {s: t for t, s in SEUILS_Z},
                   'uncalibrated_threshold': '+50 % / -33 %', 'years': [newest_year - ANNEES + 1, newest_year],
                   'source': 'UN Comtrade, valeurs annuelles en USD'},
        'history': history,
        'countries_analyzed': len(countries) - len(unavailable),
        'computed_at': computed_at,
        'timestamp': computed_at,
    }
    if not computed:
        out['message'] = (f"{NON_DISPONIBLE} : COMTRADE n'a fourni aucune série exploitable "
                          f"(quota, clé API ou panne)")
    elif counts['measured'] < requested:
        out['message'] = (f"{counts['measured']}/{requested} séries mesurées ; "
                          f"{counts['uncalibrated']} sans historique suffisant (seuil non calibré)")
    return out


def stats_of(alerts: List[dict]) -> dict:
    stats = {'total': len(alerts), 'critical': 0, 'high': 0, 'medium': 0, 'by_type': {}}
    for a in alerts:
        sev = (a.get('severity') or '').lower()
        if sev in stats:
            stats[sev] += 1
        stats['by_type'][a.get('type')] = stats['by_type'].get(a.get('type'), 0) + 1
    return stats


def compute(connector, now: Optional[datetime] = None, countries: Optional[Dict[str, dict]] = None) -> dict:
    """Interroge COMTRADE (un appel par pays, cache 7 jours) puis détecte."""
    now = now or datetime.now(timezone.utc)
    countries = countries or PRIORITY_COUNTRIES
    newest_year = now.year - 1
    years = list(range(newest_year - ANNEES + 1, newest_year + 1))
    series = {}
    for iso, country in countries.items():
        try:
            series[iso] = connector.get_annual_series([country['code']], list(STRATEGIC_PRODUCTS), years,
                                                      tuple(FLOWS))
        except Exception as e:                       # un pays en erreur ne fait pas tomber les autres
            logger.warning("[TRADE_ALERTS] %s : %s", iso, e)
            series[iso] = {'success': False, 'error': str(e)}
    return detect(series, newest_year, now.isoformat(), countries)


def publish(rc, connector, result: dict) -> None:
    """Instantané servi par la page : Redis (8 jours) et base (survit à un vidage de Redis)."""
    if rc:
        try:
            rc.setex(SNAPSHOT_KEY, SNAPSHOT_TTL_S, json.dumps(result, default=str, ensure_ascii=False))
        except Exception as e:
            logger.warning("[TRADE_ALERTS] Redis : %s", e)
    if connector is not None:
        connector.db_cache_put(SNAPSHOT_DB_KEY, result)


def load(rc, connector) -> Optional[dict]:
    """Dernier instantané de moins de 8 jours, ou None."""
    if rc:
        try:
            raw = rc.get(SNAPSHOT_KEY)
            if raw:
                return json.loads(raw.decode('utf-8') if isinstance(raw, bytes) else raw)
        except (TypeError, ValueError) as e:
            logger.debug("[TRADE_ALERTS] instantané illisible : %s", e)
        except Exception as e:
            logger.debug("[TRADE_ALERTS] Redis : %s", e)
    if connector is not None and hasattr(connector, 'db_cache_get'):
        return connector.db_cache_get(SNAPSHOT_DB_KEY, SNAPSHOT_TTL_S)
    return None
