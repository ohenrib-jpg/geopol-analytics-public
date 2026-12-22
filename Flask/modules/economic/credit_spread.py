"""Successeur du TED : écart papier commercial financier à 3 mois − bon du Trésor à 3 mois (lot 8 de l'audit
fonctionnel, 20/12/2026 ; décision de l'auteur du 20/12/2026).

Défaut corrigé : le TED (FRED `TEDRATE`, LIBOR 3 mois − bon du Trésor 3 mois) est arrêté depuis le 21/01/2022, avec la fin
du LIBOR (dernière valeur 0,09). Le détecteur de divergence ne le lisait qu'à moins de 30 jours : la composante était
toujours absente ; la théorie des jeux le lisait sans contrôle d'âge. Aucun successeur n'avait été branché.

Mesure : DCPF3M (taux du papier commercial financier AA à 3 mois, Fed, H.15) − DTB3 (bon du Trésor à 3 mois, marché
secondaire), en points de pourcentage, deux observations du MÊME jour, la plus récente au plus `MAX_AGE_DAYS` jours.
Comme le TED, il mesure la prime de risque bancaire à court terme sur le taux sans risque.

Seuils. Le détecteur notait le TED à 0,5 / 1,0 / 2,0 point (1, 3 et 6 points de stress). Les seuils du successeur sont
calés par le protocole suivant, fixé le 20/12/2026 avant tout résultat :
1. période : du 02/01/2008 au 31/12/2021, jours où TEDRATE, DCPF3M et DTB3 sont tous publiés ;
2. pour chaque seuil t du TED, part p des jours où TED > t ;
3. seuil du successeur = quantile (1 − p) de DCPF3M − DTB3 sur les mêmes jours (même fréquence de dépassement),
   arrondi au centième ;
4. publiés avec la corrélation des deux séries et, pour chaque seuil, la part des jours où les deux classements
   concordent.
Sans seuils calés (`CP_TBILL_THRESHOLDS` à None), l'écart est publié comme mesure et n'entre dans aucun score. Le calage
est fait (20/12/2026, voir la constante).
"""

import statistics
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Tuple

SERIES = ('DCPF3M', 'DTB3')
MAX_AGE_DAYS = 5
SOURCE = 'FRED (DCPF3M − DTB3)'
TED_THRESHOLDS = (0.5, 1.0, 2.0)
TED_POINTS = {0.5: 1, 1.0: 3, 2.0: 6}
CALIBRATION_PERIOD = ('2008-01-01', '2021-12-31')

# Seuils calés (protocole ci-dessus) : {seuil TED: seuil CP−T-bill}. None : calage non fait, aucun score.
# Calage du 20/12/2026 sur l'historique FRED lu par la commande T8 sur le serveur (fichier T8_ted_calage.csv) :
# 3 248 jours communs du 02/01/2008 au 30/12/2021 ; corrélation TED / (DCPF3M − DTB3) = 0,924.
#   TED > 0,5 : 14,47 % des jours → 0,35 (concordance des deux classements : 94,21 %)
#   TED > 1,0 :  5,54 % des jours → 0,86 (98,49 %)
#   TED > 2,0 :  1,14 % des jours → 1,90 (99,32 %)
# Contrôle (hors protocole, sans effet sur les seuils) : 2008–2014 → 0,26 / 0,85 / 1,67 ; 2015–2021 → 0,38 / 1,06 / 2,57
# (le TED n'y dépasse jamais 2,0). Écart connu : en mars 2020, CP − T-bill a culminé à 2,57 quand le TED plafonnait à
# 1,42 (gel du marché du papier commercial) : le successeur note ce choc « sévère », le TED « modéré ».
CP_TBILL_THRESHOLDS: Optional[Dict[float, float]] = {0.5: 0.35, 1.0: 0.86, 2.0: 1.90}


def _obs(entry) -> Dict[str, float]:
    out = {}
    if not isinstance(entry, dict):
        return out
    for o in entry.get('observations') or []:
        if isinstance(o, dict) and o.get('value') is not None and o.get('date'):
            try:
                out[str(o['date'])[:10]] = float(o['value'])
            except (TypeError, ValueError):
                continue
    if not out and entry.get('latest_value') is not None and entry.get('latest_date'):
        out[str(entry['latest_date'])[:10]] = float(entry['latest_value'])
    return out


def cp_tbill_point(risk_cache, today: date) -> Optional[Dict]:
    """Écart du jour le plus récent où les deux séries sont publiées, s'il a au plus MAX_AGE_DAYS jours ; sinon None."""
    if not isinstance(risk_cache, dict):
        return None
    data = risk_cache.get('data', risk_cache)
    if not isinstance(data, dict):
        return None
    cp, tb = _obs(data.get('DCPF3M')), _obs(data.get('DTB3'))
    common = sorted(set(cp) & set(tb), reverse=True)
    if not common:
        return None
    d = common[0]
    age = (today - datetime.strptime(d, '%Y-%m-%d').date()).days
    if age < 0 or age > MAX_AGE_DAYS:
        return None
    return {'value': round(cp[d] - tb[d], 3), 'date': d, 'age_days': age, 'source': SOURCE,
            'components': {'DCPF3M': cp[d], 'DTB3': tb[d]}}


def stress_points(spread: Optional[float], thresholds: Optional[Dict[float, float]] = None) -> Optional[int]:
    """Points de stress (0, 1, 3, 6) comme pour le TED ; None si l'écart ou le calage manque."""
    thresholds = CP_TBILL_THRESHOLDS if thresholds is None else thresholds
    if spread is None or not thresholds:
        return None
    pts = 0
    for ted_t in sorted(TED_POINTS):
        c = thresholds.get(ted_t)
        if c is not None and spread > c:
            pts = TED_POINTS[ted_t]
    return pts


def _quantile(sorted_vals: List[float], q: float) -> float:
    """Quantile empirique (interpolation linéaire, comme numpy par défaut)."""
    if not sorted_vals:
        raise ValueError('aucune valeur')
    pos = q * (len(sorted_vals) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def calibrate(rows: Iterable[Tuple[str, Optional[float], Optional[float], Optional[float]]],
              ted_thresholds=TED_THRESHOLDS, period=CALIBRATION_PERIOD) -> Dict:
    """rows : (date ISO, TEDRATE, DCPF3M, DTB3). Applique le protocole du module ; rend seuils et contrôles."""
    days = [(d, ted, cp - tb) for d, ted, cp, tb in rows
            if period[0] <= d <= period[1] and None not in (ted, cp, tb)]
    if len(days) < 250:
        return {'success': False, 'error': f'{len(days)} jours communs sur la période : calage impossible'}
    ted = [t for _, t, _ in days]
    spr = [s for _, _, s in days]
    spr_sorted = sorted(spr)
    out = {'success': True, 'days': len(days), 'first': days[0][0], 'last': days[-1][0],
           'correlation': round(statistics.correlation(ted, spr), 3), 'thresholds': {}, 'agreement': {},
           'exceedance': {}}
    for t in ted_thresholds:
        p = sum(1 for x in ted if x > t) / len(ted)
        c = round(_quantile(spr_sorted, 1 - p), 2)
        out['thresholds'][t] = c
        out['exceedance'][t] = round(p, 4)
        out['agreement'][t] = round(sum(1 for x, s in zip(ted, spr) if (x > t) == (s > c)) / len(ted), 4)
    return out
