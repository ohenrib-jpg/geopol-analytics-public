"""
Trade-Bot — livre « secteurs » : rotation entre secteurs dirigée par OMEGA (décision de l'auteur du 02/12/2026).

Protocole : `protocols/sector_rotation_omega.md`, fixé le 02/12/2026 (avec ses corrections : couverture par le marché
mondial le 02/12, parts des paniers et coût des valeurs sous 1 $ le 03/12). Les constantes ci-dessous le portent ; les
changer, c'est écrire un nouveau protocole, daté.

- Secteurs : le champ `sector` du registre ; valeurs du domaine des actions hors indices (un ETF de secteur compte pour
  une valeur) ; au moins 3 valeurs. Parts d'un panier : inverses de la volatilité de ses valeurs (σ robuste des 60
  dernières séances archivées) ; poids égal pour tout le panier si l'une n'a pas de volatilité mesurée.
- Note d'un secteur : moyenne des notes d'OMEGA (direction « intelligence », sens × force plafonnée à 1, 0 sans sens
  net) de ses valeurs ; valeur hors du graphe : absente de la moyenne ; aucune valeur notée : secteur absent.
- Mise sur un secteur = sa note (un secteur noté 0 ne porte aucune position) ; exposition nette compensée par la
  position contraire sur ACWI ; exposition brute ramenée au capital du livre.
- Rotation complète tous les 5 jours de séance ; entre deux rotations, déclencheur : un secteur dont la note s'écarte de
  0,25 ou plus de celle de son dernier rééquilibrage est rééquilibré seul, à l'échelle de la dernière rotation (seuls ce
  secteur et ACWI se négocient).
- Deux cas que le protocole ne prévoit pas, tranchés par la règle existante « sans effet de levier » (modèle de coûts,
  costs.py) : un déclencheur sans échelle (la dernière rotation n'avait aucune position) ou qui porterait l'exposition
  brute au-delà du capital provoque une rotation complète.

Module pur : ni Redis ni PostgreSQL. L'état du livre est un dict sérialisable {'ref': {secteur: note}, 'scale': k}.
"""

import math
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Tuple

from . import omega_bulletin as B
from .engine_v2 import V2_THRESHOLDS, VOLATILITY_ASSETS
from .relative_ranking_study import note

PROTOCOL = 'Flask/modules/tradebot/protocols/sector_rotation_omega.md'
BOOK = 'sectors'
HEDGE = 'ACWI'                                   # marché mondial (organisation.SYSTEM_SYMBOLS)
DOMAIN = 'actions'
EXCLUDED_CLASSES = frozenset({'equity_index'})
UNSETTLED_SECTORS = frozenset({'', 'other', 'inconnu'})   # secteur non établi : aucun panier (règle 8)
MIN_MEMBERS = 3
REBALANCE_SESSIONS = 5
VOL_SESSIONS = 60                                # S1 (03/12) : σ robuste des 60 dernières séances archivées
VOL_LOOKBACK_DAYS = 120                          # les 61 clôtures se cherchent dans cette fenêtre
LOW_PRICE = 1.0                                  # S5 (03/12) : cours d'échange sous 1 $ sur une place américaine
LOW_PRICE_COST_BPS = 100.0                       # frais et glissement compris, au lieu des 15 points du modèle c1
TRIGGER = V2_THRESHOLDS['opposing_layer']        # 0,25 : une couche « franchement » opposée du moteur v2


# ── Secteurs et notes ─────────────────────────────────────────────────────────────────────────────────────────────────

def members(tracked: Dict[str, dict], has_prices: Optional[Callable[[str], bool]] = None) -> Dict[str, List[str]]:
    """{secteur: [valeurs]} : valeurs du domaine des actions, hors indices et indices de volatilité, d'un secteur
    établi ; has_prices(actif) écarte une valeur sans cours. Un secteur de moins de MIN_MEMBERS valeurs n'entre pas."""
    groups: Dict[str, List[str]] = defaultdict(list)
    for asset, cfg in sorted(tracked.items()):
        cfg = cfg or {}
        sector = (cfg.get('sector') or '').strip()
        if sector in UNSETTLED_SECTORS or asset in VOLATILITY_ASSETS or asset == HEDGE:
            continue
        if B.domain_of(cfg) != DOMAIN or cfg.get('class') in EXCLUDED_CLASSES:
            continue
        if has_prices is not None and not has_prices(asset):
            continue
        groups[sector].append(asset)
    return {s: m for s, m in groups.items() if len(m) >= MIN_MEMBERS}


def sector_notes(entries: Dict[str, list], groups: Dict[str, List[str]]) -> Dict[str, Optional[float]]:
    """Note de chaque secteur : moyenne des notes d'OMEGA de ses valeurs notées ; None si aucune ne l'est."""
    out = {}
    for sector, assets in groups.items():
        notes = [n for n in (note((entries or {}).get(a)) for a in assets) if n is not None]
        out[sector] = sum(notes) / len(notes) if notes else None
    return out


# ── Positions ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def _stakes(ref: Dict[str, Optional[float]]) -> Dict[str, float]:
    return {s: float(n) for s, n in ref.items() if n}            # None et 0 : aucune position


def rotation(notes: Dict[str, Optional[float]]) -> dict:
    """Rotation complète : les mises de référence sont les notes du moment ; l'échelle ramène l'exposition brute (mises
    et couverture) à 1. Aucune note non nulle : aucune position (échelle 0)."""
    stakes = _stakes(notes)
    gross = sum(abs(v) for v in stakes.values()) + abs(sum(stakes.values()))
    return {'ref': {s: (None if n is None else float(n)) for s, n in notes.items()},
            'scale': (1.0 / gross) if gross > 0 else 0.0}


def triggered(state: dict, notes: Dict[str, Optional[float]], threshold: float = TRIGGER) -> List[str]:
    """Secteurs dont la note s'écarte de `threshold` ou plus de celle de leur dernier rééquilibrage (absente : 0, aucune
    position ; un secteur qui disparaît du registre se ferme ainsi)."""
    ref = (state or {}).get('ref') or {}
    out = []
    for sector in sorted(set(ref) | set(notes)):
        now, before = notes.get(sector) or 0.0, ref.get(sector) or 0.0
        if abs(now - before) >= threshold - 1e-12:
            out.append(sector)
    return out


def gross(state: dict) -> float:
    """Exposition brute du livre, en part du capital (mises et couverture)."""
    return sum(abs(w) for w in weights(state).values())


def apply_triggers(state: dict, notes: Dict[str, Optional[float]],
                   threshold: float = TRIGGER) -> Tuple[dict, List[str], bool]:
    """Rééquilibrage des seuls secteurs déclenchés, à l'échelle de la dernière rotation. Rend (état, secteurs,
    rotation) : rotation complète quand la dernière rotation n'avait aucune position (échelle 0) ou quand l'échelle
    ancienne porterait l'exposition brute au-delà du capital (aucun effet de levier)."""
    hits = triggered(state, notes, threshold)
    if not hits:
        return state, [], False
    if not (state or {}).get('scale'):
        return rotation(notes), hits, True
    ref = dict(state['ref'])
    for sector in hits:
        ref[sector] = notes.get(sector)
    new = {'ref': ref, 'scale': state['scale']}
    if gross(new) > 1.0 + 1e-9:
        return rotation(notes), hits, True
    return new, hits, False


def weights(state: dict) -> Dict[str, float]:
    """Poids cibles : {secteur: échelle × mise, HEDGE: −échelle × exposition nette} ; un secteur sans mise est
    absent."""
    k = float((state or {}).get('scale') or 0.0)
    stakes = _stakes((state or {}).get('ref') or {})
    if not k or not stakes:
        return {}
    out = {s: k * v for s, v in stakes.items()}
    net = sum(stakes.values())
    if net:
        out[HEDGE] = -k * net
    return out


def basket_split(assets: List[str], volatility: Optional[Callable[[str], Optional[float]]] = None
                 ) -> Tuple[Dict[str, float], str]:
    """Parts des valeurs d'un panier (S1, correction du 03/12/2026) : inverses de leur volatilité, ramenées à 1. Si une
    seule valeur n'a pas de volatilité mesurée, tout le panier revient au poids égal : aucune volatilité n'est inventée.
    Rend (parts, règle appliquée : 'inverse_volatility' ou 'equal')."""
    if not assets:
        return {}, 'equal'
    if volatility is not None:
        sig = {a: volatility(a) for a in assets}
        if all(s is not None and math.isfinite(s) and s > 0 for s in sig.values()):
            total = sum(1.0 / s for s in sig.values())
            return {a: (1.0 / s) / total for a, s in sig.items()}, 'inverse_volatility'
    return {a: 1.0 / len(assets) for a in assets}, 'equal'


def _members(key: str, groups: Dict[str, List[str]], available: Optional[Callable[[str], bool]]) -> List[str]:
    return [a for a in groups.get(key, []) if available is None or available(a)]


def asset_weights(sector_weights: Dict[str, float], groups: Dict[str, List[str]],
                  available: Optional[Callable[[str], bool]] = None,
                  volatility: Optional[Callable[[str], Optional[float]]] = None) -> Dict[str, float]:
    """Poids par valeur : le poids d'un secteur, réparti entre ses valeurs disponibles selon `basket_split` (poids égal
    sans `volatility`) ; ACWI tel quel. Un secteur sans valeur disponible ne se négocie pas (son poids est perdu, jamais
    reporté sur un autre)."""
    out: Dict[str, float] = {}
    for key, w in sector_weights.items():
        if key == HEDGE:
            out[HEDGE] = out.get(HEDGE, 0.0) + w
            continue
        split, _ = basket_split(_members(key, groups, available), volatility)
        for a, part in split.items():
            out[a] = out.get(a, 0.0) + w * part
    return out


def basket_rules(sector_weights: Dict[str, float], groups: Dict[str, List[str]],
                 available: Optional[Callable[[str], bool]] = None,
                 volatility: Optional[Callable[[str], Optional[float]]] = None) -> Dict[str, str]:
    """Règle de parts appliquée à chaque panier ('inverse_volatility' ou 'equal'), publiée avec la décision."""
    return {key: basket_split(_members(key, groups, available), volatility)[1]
            for key in sector_weights if key != HEDGE}


def rotation_due(sessions_since_rotation: Optional[int]) -> bool:
    """Rotation complète due : aucune encore (None), ou REBALANCE_SESSIONS séances écoulées depuis la dernière."""
    return sessions_since_rotation is None or sessions_since_rotation >= REBALANCE_SESSIONS


def step(state: Optional[dict], notes: Dict[str, Optional[float]], sessions_since_rotation: Optional[int]) -> dict:
    """Une lecture du livre à un scan : rotation si elle est due, sinon déclencheurs. Rend {'state', 'kind', 'sectors'}
    (kind : 'rotation', 'trigger' ou None)."""
    if state is None or rotation_due(sessions_since_rotation):
        return {'state': rotation(notes), 'kind': 'rotation', 'sectors': sorted(notes)}
    new, hits, full = apply_triggers(state, notes)
    kind = ('rotation' if full else 'trigger') if hits else None
    return {'state': new, 'kind': kind, 'sectors': hits}
