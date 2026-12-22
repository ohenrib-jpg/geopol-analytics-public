"""
Mesures datées tirées des actes de l'UE (canal d'intrants d'OMEGA), validées par exception.

Décisions de l'auteur (25/10/2026) :

- **charge inversée** : une mesure extraite d'un acte (`eu_acts`) entre d'elle-même dans le canal après un délai de
  relecture de 48 heures, avec la classe « entrée, non relue » ; un oubli de l'auteur n'est plus un refus silencieux
  (une mesure qui provoque une inertie rapide ne doit pas attendre). L'auteur peut confirmer, corriger ou rejeter, avec
  une raison consignée ; un rejet reste visible ;
- **poids par une règle fixée avant tout résultat** : variation du droit au palier en équivalent ad valorem (points de
  pourcentage), poids = min(1, |Δ| / 25). Un droit spécifique (€/t) est converti avec le prix mesuré du produit (Pink
  Sheet, $/t) et le change EUR/USD mesuré ; **sans prix mesuré, pas de poids** : la mesure reste un rendez-vous ;
- **règle de signe** : un droit relevé sur une origine favorise les producteurs des autres origines ; un droit abaissé
  pour une origine favorise ses producteurs, à destination de l'UE ;
- **rendez-vous** : échéances et points de contrôle des actes (rapport, test, clause de suspension) publiés datés, sans
  direction ; aucune valeur fabriquée ;
- **retour d'expérience** : chaque décision humaine est comparée à la règle automatique (journal), pour mesurer les
  biais de l'un et de l'autre.

La base d'un palier est le palier précédent du même acte ; au premier palier, seul le droit spécifique compte (le
taux ad valorem antérieur n'est pas dans l'acte). Un taux unique sans base (« shall be 0 % ») ne donne pas de poids.
Une échéance validée à la main dans l'échéancier (`scheduled_measures.json`) l'emporte : la mesure extraite n'est pas
comptée deux fois, l'écart entre les deux poids est consigné.
"""

from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

REDIS_KEY = 'economic:eu_measures:active'
REDIS_TTL = 3 * 86400
REVIEW_HOURS = 48
FULL_SCALE_PTS = 25.0
CLASS_ENTERED = 'entrée, non relue'
ACTIONS = ('confirm', 'correct', 'reject')

# Chapitre ou position du tarif → produit du canal (et série de prix du Pink Sheet, $/t)
CN_PRODUCTS = {'3102': ('nitrogen',), '3103': ('phosphate',), '3104': ('potash',), '3105': ('phosphate',),
               '31': ('nitrogen', 'phosphate', 'potash')}
PRICE_SERIES = {'nitrogen': ('urea',), 'phosphate': ('dap', 'tsp'), 'potash': ('potash',)}
# Chapitres agricoles → cultures du canal (pour les rendez-vous)
CN_CROPS = {'10': ('wheat', 'maize', 'rice'), '12': ('soybean',)}


def products_of(cn: Optional[str]) -> Tuple[str, ...]:
    code = (cn or '').replace(' ', '')[:4]
    return CN_PRODUCTS.get(code) or CN_PRODUCTS.get(code[:2]) or ()


def steps(ext: Dict) -> List[Dict]:
    """Paliers datés d'un acte : un par droit spécifique daté, avec sa variation par rapport au palier précédent du
    même article et de la même position."""
    out = []
    groups: Dict[Tuple, List[Dict]] = {}
    for d in ext.get('duties') or []:
        if d.get('from') and d.get('specific_eur_t') is not None:
            groups.setdefault((d.get('article'), d.get('cn')), []).append(d)
    for (art, cn), duties in groups.items():
        previous = None
        for d in sorted(duties, key=lambda x: x['from']):
            spec = d['specific_eur_t'] - (previous['specific_eur_t'] if previous else 0.0)
            adv = d['ad_valorem_pct'] - previous['ad_valorem_pct'] if previous else 0.0
            code = (cn or '').replace(' ', '')[:4]
            for product in products_of(cn):
                out.append({'id': f"eu_{ext.get('celex')}_{art}_{code}_{d['from']}_{product}",
                            'act': ext.get('number'), 'celex': ext.get('celex'), 'article': art, 'cn': cn,
                            'product': product, 'date': d['from'], 'delta_eur_t': round(spec, 2),
                            'delta_ad_valorem_pts': round(adv, 2), 'level_eur_t': d['specific_eur_t'],
                            'origins': list(ext.get('countries_mentioned') or []), 'text': d.get('text'),
                            'source': ext.get('url'), 'class_extraction': ext.get('class')})
            previous = d
    return out


def _price(prices: Dict, product: str) -> Optional[Dict]:
    for name in PRICE_SERIES.get(product, ()):
        r = (prices or {}).get(name)
        if isinstance(r, dict) and isinstance(r.get('value'), (int, float)) and r['value'] > 0:
            return {'series': name, 'usd_t': float(r['value']), 'period': r.get('period')}
    return None


def weigh(step: Dict, prices: Dict, eurusd: Optional[Dict]) -> Dict:
    """Variation en équivalent ad valorem et poids ; sans prix ou sans change mesuré, pas de poids (et la raison)."""
    out = dict(step, weight=None, delta_pts=None, direction=None, price=None, fx=None, weight_reason=None)
    price = _price(prices, step['product'])
    if step['delta_eur_t'] and price is None:
        out['weight_reason'] = f"prix {step['product']} non mesuré"
        return out
    rate = (eurusd or {}).get('usd_per_eur')
    if step['delta_eur_t'] and not (isinstance(rate, (int, float)) and rate > 0):
        out['weight_reason'] = 'change EUR/USD non mesuré'
        return out
    pts = step['delta_ad_valorem_pts']
    if step['delta_eur_t']:
        eur_t = price['usd_t'] / rate
        pts += step['delta_eur_t'] / eur_t * 100
        out.update(price=dict(price, eur_t=round(eur_t, 2)), fx=dict(eurusd))
    if not pts:
        out['weight_reason'] = 'aucune variation du droit au palier'
        return out
    out.update(delta_pts=round(pts, 2), weight=round(min(1.0, abs(pts) / FULL_SCALE_PTS), 3),
               direction='hausse' if pts > 0 else 'baisse')
    return out


def _human_match(m: Dict, schedule: Iterable[Dict]) -> Optional[Dict]:
    for h in schedule or []:
        same = h.get('regulation') == m.get('act') and h.get('date') == m['date']
        if same and m['product'] in (h.get('products') or ()):
            return h
    return None


def latest_decisions(journal: Iterable[Dict]) -> Dict[str, Dict]:
    out = {}
    for d in journal or []:
        if d.get('id') and d.get('action') in ACTIONS:
            out[d['id']] = d                         # le journal est chronologique : la dernière décision vaut
    return out


def validate_decision(body: Dict) -> Tuple[Optional[Dict], Optional[str]]:
    """Décision humaine : action, raison obligatoire, poids entre 0 et 1 pour une correction."""
    action = str((body or {}).get('action') or '').strip()
    reason = str((body or {}).get('reason') or '').strip()
    if action not in ACTIONS:
        return None, 'action inconnue (confirm, correct, reject)'
    if not reason:
        return None, 'raison obligatoire (elle est consignée)'
    out = {'action': action, 'reason': reason[:1000]}
    if action == 'correct':
        w = body.get('weight')
        if not isinstance(w, (int, float)) or isinstance(w, bool) or not 0 <= w <= 1:
            return None, 'poids corrigé entre 0 et 1 requis'
        out['weight'] = float(w)
    return out, None


def rendezvous(ext: Dict, today: str) -> List[Dict]:
    """Échéances et points de contrôle à venir d'un acte qui touche le canal : datés, sans direction."""
    if not ext.get('success') or not ext.get('channel_topics'):
        return []
    chapters = {c for cs in (ext.get('annex_chapters') or {}).values() for c in cs}
    products = sorted({p for c in chapters for p in CN_PRODUCTS.get(c, ())})
    crops = sorted({k for c in chapters for k in CN_CROPS.get(c, ())})
    return [{'id': f"rdv_{ext.get('celex')}_{d['article']}_{d['date']}", 'date': d['date'], 'role': d['role'],
             'act': ext.get('number'), 'article': d['article'], 'text': d['text'][:220], 'products': products,
             'crops': crops, 'topics': ext.get('channel_topics'), 'source': ext.get('url')}
            for d in ext.get('rendezvous') or [] if d.get('date') and d['date'] >= today]


def build(index: Dict, prices: Dict, eurusd: Optional[Dict], schedule: Iterable[Dict], journal: Iterable[Dict],
          state: Dict, now: Optional[datetime] = None) -> Tuple[Dict, Dict]:
    """Publication du canal et nouvel état (première détection de chaque mesure)."""
    now = now or datetime.utcnow()
    first_seen = dict((state or {}).get('first_seen') or {})
    decisions = latest_decisions(journal)
    out = {'computed_at': now.isoformat(), 'review_hours': REVIEW_HOURS, 'full_scale_pts': FULL_SCALE_PTS,
           'measures': [], 'pending': [], 'rejected': [], 'superseded': [], 'unweighted': [], 'rendezvous': [],
           'comparisons': []}
    today = now.date().isoformat()
    for ref, ext in sorted((index or {}).items()):
        if not isinstance(ext, dict) or not ext.get('success'):
            continue
        out['rendezvous'].extend(rendezvous(ext, today))
        for s in steps(ext):
            m = weigh(s, prices, eurusd)
            seen = first_seen.setdefault(m['id'], now.isoformat())
            m['detected_at'] = seen
            human = _human_match(m, schedule)
            if human is not None:
                m.update(status='échéancier (lecture de l\'auteur)', human_weight=human.get('weight'))
                out['superseded'].append(m)
                out['comparisons'].append({'id': m['id'], 'auto': m['weight'], 'human': human.get('weight'),
                                           'by': 'échéancier'})
                continue
            if m['weight'] is None:
                m['status'] = 'rendez-vous (sans poids)'
                out['unweighted'].append(m)
                continue
            d = decisions.get(m['id'])
            if d:
                m['decision'] = d
                if d['action'] != 'confirm':
                    out['comparisons'].append({'id': m['id'], 'auto': m['weight'],
                                               'human': d.get('weight') if d['action'] == 'correct' else 0.0,
                                               'by': d['action']})
                if d['action'] == 'reject':
                    m['status'] = 'rejetée'
                    out['rejected'].append(m)
                    continue
                if d['action'] == 'correct':
                    m.update(auto_weight=m['weight'], weight=d['weight'])
                m['status'] = 'confirmée' if d['action'] == 'confirm' else 'corrigée'
                out['measures'].append(m)
                continue
            due = datetime.fromisoformat(seen) + timedelta(hours=REVIEW_HOURS)
            m['review_until'] = due.isoformat()
            if now >= due:
                m['status'] = CLASS_ENTERED
                out['measures'].append(m)
            else:
                m['status'] = 'en relecture'
                out['pending'].append(m)
    diffs = [abs((c['auto'] or 0) - (c['human'] or 0)) for c in out['comparisons']
             if isinstance(c.get('human'), (int, float))]
    out['journal'] = {'decisions': len(decisions), 'comparisons': len(out['comparisons']),
                      'mean_abs_gap': round(sum(diffs) / len(diffs), 3) if diffs else None}
    return out, {'first_seen': first_seen}
