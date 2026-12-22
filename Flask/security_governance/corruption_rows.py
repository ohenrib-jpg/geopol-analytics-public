"""Lignes du panneau « Corruption » (page sécurité) : Transparency International (CPI) et Banque mondiale (WGI, CC.EST).

Audit en ligne du 21/12/2026 (S4) : le classement mondial valait 0 et la tendance « Stable » pour les 199 pays servis
par le WGI ; un score absent devenait 0 ; une valeur WGI portait l'étiquette « Indice Perception » (le CPI). Règles :
- un score absent ou illisible : la ligne n'est pas publiée (jamais 0) ;
- classement : celui que publie la source (le CPI en publie un) ; le WGI n'en publie pas, il reste absent (None) ;
- tendance : celle que publie la source, sinon absente (None), jamais « Stable » par défaut ;
- l'étiquette nomme la source réelle de la valeur.
Ce panneau est un affichage : aucun moteur ne lit ces lignes.
"""

import math
from typing import Dict, List, Optional

CPI_TYPE = 'Indice de perception de la corruption (CPI)'
WGI_TYPE = 'WGI Control of Corruption'


def _num(v) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _rank(v) -> Optional[int]:
    f = _num(v)
    return int(f) if f is not None and f >= 1 else None


def cpi_rows(data) -> List[Dict]:
    """Lignes CPI (transparency_cpi_connector.get_cpi_data()['data'])."""
    rows = []
    for d in data or []:
        if not isinstance(d, dict):
            continue
        score = _num(d.get('cpi_score'))
        if score is None:
            continue
        rows.append({
            'pays': d.get('country') or 'Inconnu',
            'type_corruption': CPI_TYPE,
            'score_corruption': score,
            'classement_mondial': _rank(d.get('global_rank')),
            'tendance': d.get('trend') or None,
            'secteurs_risque': f"Région : {d['region']}" if d.get('region') else None,
            'efforts_lutte': f"Source : {d.get('source') or 'CPI'}",
        })
    return rows


def wgi_rows(data) -> List[Dict]:
    """Lignes WGI (worldbank_corruption_connector.get_latest_data()['corruption_data']) : score 0–100 dérivé de
    CC.EST (−2,5 → 0, +2,5 → 100). Le WGI ne publie ni classement ni tendance."""
    rows = []
    for d in data or []:
        if not isinstance(d, dict) or not d.get('country_name'):
            continue
        score = _num(d.get('readable_score'))
        if score is None:
            continue
        year = d.get('year')
        rows.append({
            'pays': d['country_name'],
            'type_corruption': WGI_TYPE,
            'score_corruption': round(score, 1),
            'classement_mondial': None,
            'tendance': None,
            'secteurs_risque': f"Niveau : {d['corruption_level']}" if d.get('corruption_level') else None,
            'efforts_lutte': f"Source : World Bank WGI {year}" if year else 'Source : World Bank WGI',
        })
    return rows


def summary(rows: List[Dict], sources: List[str], plugin_status: str, timestamp: str) -> Dict:
    """Réponse du panneau ; moyenne des scores publiés, None sans ligne."""
    scores = [r['score_corruption'] for r in rows if isinstance(r.get('score_corruption'), (int, float))]
    return {
        'success': True,
        'timestamp': timestamp,
        'data': rows,
        'metrics': {
            'pays_surveilles': len(rows),
            'score_moyen_corruption': round(sum(scores) / len(scores), 1) if scores else None,
        },
        'sources': sources,
        'plugin_status': plugin_status,
    }
