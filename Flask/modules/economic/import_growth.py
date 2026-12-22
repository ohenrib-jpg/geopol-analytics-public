"""
Croissance annuelle des importations de l'Union européenne par matière (signal « volumes COMTRADE » du dossier
super-cycle du Trade-Bot, decision_framework._check_comtrade_volumes ; décision du 15/10/2026).

Le signal ne s'était jamais allumé : il lisait `flux:trade:comtrade:{matière}`, que la tâche n'écrivait que pour 12
matériaux des Flux stratégiques (le lithium seul en commun), et attendait un taux de croissance que personne ne
calculait. Ici, un seul appel COMTRADE (UE et ses 6 principaux membres, 11 matières, 3 ans, importations) donne :

- la croissance sur la dernière paire d'années mesurée des deux côtés : importations extra-UE (reporter 97) si l'UE
  est déclarée, sinon la somme des membres mesurés LES DEUX années (jamais 6 pays une année et 5 l'autre) ;
- en poids net quand il est déclaré partout (un volume, indépendant du prix), sinon en valeur, et c'est dit (basis) ;
- rien quand rien n'est mesuré : la clé n'est pas écrite, le signal reste éteint.

Le dossier est commun à l'analyse du v1 et à l'arbitrage LLM du v2 : la mise en marche touche les deux moteurs de la
même façon. Sa date est consignée dans l'archive des observations (comtrade_signal).
"""

import json
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Matière (nom lu par le Trade-Bot) → code HS
MATERIALS = {
    'COPPER': '2603', 'URANIUM': '2612', 'LITHIUM': '283691', 'RARE_EARTHS': '2846', 'WHEAT': '1001',
    'COFFEE': '0901', 'COCOA': '1801', 'OIL': '2709', 'GOLD': '7108', 'SILVER': '7106', 'NATURAL_GAS': '2711',
}
EU_REPORTER = '97'
EU_MEMBERS = {'251': 'France', '276': 'Allemagne', '380': 'Italie', '724': 'Espagne', '528': 'Pays-Bas',
              '616': 'Pologne'}

GROWTH_KEY = 'economic:comtrade:import_growth:{material}'
GROWTH_TTL_S = 8 * 86400            # tâche quotidienne, données annuelles
SIGNAL_SINCE = '2026-10-16'         # mise en marche du signal dans le dossier (v1 et v2 ensemble)


def _cells(values: dict, reporter: str, hs: str) -> Dict[int, dict]:
    cells = (((values.get(reporter) or {}).get(hs) or {}).get('M') or {})
    return {int(y): c for y, c in cells.items() if isinstance(c, dict) and c.get('value_usd') is not None}


def _ratio(pairs, field):
    cur = sum(p[0][field] for p in pairs)
    prev = sum(p[1][field] for p in pairs)
    return (cur / prev - 1) * 100 if prev > 0 else None


def growth(values: dict, hs: str, years) -> Optional[dict]:
    """Croissance des importations sur la paire d'années (Y-1, Y) la plus récente mesurée des deux côtés."""
    for y in sorted(years, reverse=True):
        if y - 1 not in years:
            continue
        eu = _cells(values, EU_REPORTER, hs)
        if y in eu and y - 1 in eu:
            scope, used = 'UE (importations extra-UE)', [EU_REPORTER]
        else:
            used = [r for r in EU_MEMBERS if y in _cells(values, r, hs) and y - 1 in _cells(values, r, hs)]
            scope = f"{len(used)} principaux membres de l'UE (mesurés les deux années)"
        if not used:
            continue
        pairs = [(_cells(values, r, hs)[y], _cells(values, r, hs)[y - 1]) for r in used]
        by_weight = all(p[0].get('net_wgt_kg') and p[1].get('net_wgt_kg') for p in pairs)
        pct = _ratio(pairs, 'net_wgt_kg' if by_weight else 'value_usd')
        if pct is None:
            continue
        members = sorted(((r, _cells(values, r, hs).get(y, {}).get('value_usd')) for r in EU_MEMBERS),
                         key=lambda rv: -(rv[1] or 0))
        return {
            'yoy_growth_pct': round(pct, 1),
            'basis': 'poids' if by_weight else 'valeur',
            'year': y,
            'previous_year': y - 1,
            'scope': scope,
            'reporters': used,
            'top_importers': [EU_MEMBERS[r] for r, v in members if v],
        }
    return None


def compute_and_publish(connector, rc, now: Optional[datetime] = None) -> dict:
    """Un appel COMTRADE (cache 7 jours), une clé par matière mesurée."""
    now = now or datetime.now(timezone.utc)
    years = [now.year - 3, now.year - 2, now.year - 1]
    resp = connector.get_annual_series([EU_REPORTER] + list(EU_MEMBERS), list(MATERIALS.values()), years, ('M',))
    if not resp.get('success'):
        return {'success': False, 'error': resp.get('error'), 'published': 0}
    published, missing = 0, []
    for material, hs in MATERIALS.items():
        g = growth(resp.get('values') or {}, hs, years)
        if not g:
            missing.append(material)
            continue
        payload = dict(g, success=True, material=material, hs_code=hs, source='UN Comtrade',
                       computed_at=now.isoformat(), signal_since=SIGNAL_SINCE)
        if rc:
            try:
                rc.setex(GROWTH_KEY.format(material=material), GROWTH_TTL_S,
                         json.dumps(payload, ensure_ascii=False))
                published += 1
            except Exception as e:
                logger.warning("[IMPORT_GROWTH] %s : %s", material, e)
    return {'success': True, 'published': published, 'missing': missing}
