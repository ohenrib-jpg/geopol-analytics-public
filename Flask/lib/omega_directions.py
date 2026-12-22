"""
Appreciations directionnelles OMEGA — le sens que le moteur d'intelligence donne a
chaque actif suivi par le Trade-Bot (methodologie §5.7 : les directions viennent du
moteur d'intelligence, les marches jugent).

Le sens d'un actif combine les preuves signees de quatre sources du systeme (combinaison decrite plus bas) :

1. Chaines causales du graphe. Ce qui change donne le sens : variations
   significatives d'OMEGA et evenements (Oracle, SDR...). Les niveaux permanents
   (risque d'approvisionnement d'un materiau, stress energetique d'un pays) ne
   donnent pas de sens a eux seuls — le gallium a 99/100 depuis des mois ne dit pas
   ou ira le secteur demain — mais transmettent celui des evenements qui les
   touchent. Les sources propagent leur variation le long des liens signes, sur
   trois sauts au plus :
     - correlations OMEGA (resonance, precurseurs, chaines decouvertes) : signe de rho ;
     - chaines de l'Archiviste : sens lu dans leur texte (cause et effet) ;
     - filieres (base de connaissances) : pays producteur → materiau (+),
       evenement → materiau (+), materiau → secteur consommateur (-),
       evenement energetique → cours de l'energie (+).
   Une chaine redigee n'est activee que si sa cause se produit. Le sens d'un chemin
   est le produit des signes, sa force le produit des poids (fiabilite des chaines).
   Les liens d'association (seconds ordres, recoupements narratifs, pays parents,
   meme region) ne portent pas de sens : ils comptent comme exposition, jusqu'a ce
   qu'une correlation OMEGA les confirme.
2. Orientation du marche : fuite vers les refuges ou reflux vers les actions,
   lue dans ce qui bouge (transitions de regime, signaux de rotation, signaux de
   fuite de l'indice de flux refuge), appliquee selon la nature de l'actif. Le Bitcoin suit l'or quand le systeme le constate « or
   numerique », les actifs risques quand il le constate « risk-off ».
   Liquidation generale (« sell everything ») : les refuges baissent aussi.
3. Cascade des metaux precieux : une forte hausse de l'or (severite OMEGA haute ou
   critique) porte l'argent ; une forte hausse de l'argent, le platine et le palladium.
4. Taux et fragilite (indicateurs perturbes). Un choc de taux en cours (hausse
   brutale du 10 ans que les actions n'acceptent pas, marche penalise par les taux)
   pese sur les actions ; une fuite vers les obligations (VIX eleve, taux en baisse)
   oriente vers les refuges. Les etats perturbes — plafonds souverains, inversion de
   courbe, deni obligations/actions, concentration et largeur de marche degradees —
   forment la base lente : ils amplifient (1 + F) les mouvements qui vont dans le
   sens de la vulnerabilite, a la baisse, sans donner de sens a eux seuls. Un marche
   « calme » porte par quelques valeurs n'est pas un marche sans risque. Les taux
   americains, reference mondiale, fragilisent toutes les actions exposees aux
   marches ; les taux europeens et japonais, les actions de leur zone (pour l'euro,
   avec les marches ancres a sa monnaie : franc CFA...). Les actions chinoises A,
   non accessibles directement, gardent leur inertie nationale : l'inertie mondiale
   passe par les ETF monde qui les detiennent. Taux et structure du marche
   (concentration, largeur) se composent : F = 1 - (1 - Ftaux)(1 - Fstructure).

Les actifs sont ancres au graphe par leurs cours (series OMEGA), leurs pays
d'exposition (GEO_EXPOSURE_ZONES ou country_expo du registre), leurs materiaux et
leurs secteurs. Un risque d'approvisionnement pese sur les secteurs consommateurs et
profite aux producteurs alternatifs (substitution), sauf contagion (indice de
cascade, sanctions, alertes de flux strategiques) : facteur 1 - 2c.

Agregation (O3, decisions de l'auteur du 11/11/2026). D'une meme source vers un actif, une preuve par sens (la plus
forte) ; puis, d'un meme theatre (zone d'omega_zones d'un evenement, histoire de l'Oracle ou point chaud), une preuve par
sens, la plus forte, sans plancher : un point chaud et une histoire du meme theatre ne comptent pas deux fois. Un lieu
mondial, une region large (Moyen-Orient, Europe) ou un lieu inconnu n'etablissent aucun theatre : la preuve reste sa
propre source (regle 8). Les preuves restantes se combinent par sens en « ou bruite » (1 - produit des (1 - p), chaque
preuve plafonnee a 1) ; la force est la hausse moins la baisse, bornee a [-1, 1], et garde le signe du sens dominant.
Chaque appreciation publie ses composantes (theatre ou source, valeur) et son moteur dominant (`driver`), la composante
la plus forte dans le sens retenu : le Trade-Bot y lit la concentration de ses paris.

Sans sens net (force < 0,15 ou coherence < 0,5), l'actif n'a pas de direction : le
Trade-Bot ne prend pas de position directionnelle. La coherence se mesure sur les seules
preuves signees : un chemin de sens inconnu n'est pas une contradiction, c'est de
l'ignorance (Dempster-Shafer : une masse sur l'ensemble des possibles), publiee a part
(`ignorance`, part de l'exposition sans sens ; audit, addendum 75).
"""

import logging
import math
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from Flask.lib import fund_holdings, social_fragility

logger = logging.getLogger(__name__)

# Memes seuils que la decouverte de tickers par le graphe (ticker_discovery)
ACTIVE_DELTA = 0.3          # noeud actif : |variation| >= 0,3
MIN_EDGE_WEIGHT = 0.3       # lien trop faible pour propager
MIN_STRENGTH = 0.15         # force minimale d'un chemin, et d'un sens net
MAX_HOPS = 3
MIN_COHERENCE = 0.5         # part nette des preuves signees : |somme| / somme des |.| (l'inconnu n'y entre pas)

REDIS_KEY = 'omega:directions'
REDIS_TTL = 2400            # comme omega:network_graph

# Filieres de la base de connaissances (omega_knowledge.SUPPLY_CHAINS, PRODUCERS)
_STRUCTURAL_SIGNS = {
    'produces': 1,          # risque pays producteur → risque d'approvisionnement
    'event_logistics': 1,   # evenement chez un producteur → risque d'approvisionnement
    'feeds': -1,            # risque d'approvisionnement → secteur consommateur
    'event_market': 1,      # evenement energetique / sanctions → cours de l'energie
    # O2 : un evenement dans une zone qui borde un detroit perturbe les corridors qui y passent, et un corridor perturbe
    # l'approvisionnement de sa region de destination en materiaux de ses pays d'origine
    'corridor_disruption': 1,
    'corridor_supply': 1,
    'conflict_demand': 1,   # conflit actif → demande du secteur defense (decision de l'auteur, 22/10/2026)
    'chokepoint_oil': 1,    # conflit au bord d'un detroit petrolier → risque sur le brut (addendum 82)
    # Regionalisation (addendum 83) : corridor → approvisionnement de sa region de destination → prix mondial
    'regional_supply': 1,
    'regional_price': 1,
    'export_control': 1,    # restriction d'exportation → approvisionnement de la region visee (addendum 84)
    # Canal d'intrants (PR B2, decisions de l'auteur du 25/10/2026) : engrais ou gaz plus chers → cout des cultures
    # (+) et producteurs d'engrais hors Russie (+) ; decrochement de l'offre russe chez un importateur occidental →
    # ces memes producteurs (+, l'offre n'est pas extensible)
    'input_cost': 1,
    'input_price': 1,
    'input_substitution': 1,
}
_TEXT_SIGNED = {'causal_trigger', 'causal_effect'}
_RHO_SIGNED = {'resonates_with', 'precursor'}
_SYMMETRIC = {'resonates_with'}

# Natures d'actifs (classes du Trade-Bot)
_COMMODITY_CLASSES = {'commodity', 'commodity_future'}
# Histoires qui n'atteignent les marchés d'actions de leur pays que s'il est en guerre mesurée (décision de l'auteur du
# 12/11/2026, addendum 108) : sans guerre établie, une histoire de conflit ou de crise diplomatique n'oriente pas ces
# marchés (règle 8). Constat du 11/11/2026 : « Inculpation d'agents iraniens pour projet d'attentat », typée conflit et
# située aux États-Unis (cible déjouée, lieu du tribunal), faisait baisser 36 actifs exposés aux États-Unis, jusqu'à la
# force maximale. Même règle que pour l'offre des pays producteurs (25/10/2026). Les crises politiques n'en relèvent pas :
# leur effet sur les actions relève de l'étude d'événements multi-blocs (addenda 85, 103 ; POLITICAL_CRISIS_IGNORANCE).
_WAR_GATED_TYPES = {'conflict_escalation', 'diplomatic_crisis'}
# Crise politique sur les actions de son pays (étude d'événements multi-blocs, addendum 103, règle P8 fixée avant tout
# calcul ; décision de l'auteur du 14/11/2026) : la règle « -1 sur les actions du pays, classe C » reste là où l'étude
# la soutient (Turquie ; Inde et Kazakhstan par leur classe de régime V-Dem) ; dans les pays où elle ne l'est pas, avec au
# moins 5 crises mesurées ou par leur classe (Taïwan), sa masse passe à l'ignorance : exposition sans sens. Les pays hors
# de l'étude gardent la règle (non mesurée ; les États-Unis : addendum 85, décision 2, non corrigée sur leurs données).
POLITICAL_CRISIS_IGNORANCE = frozenset({'CN', 'DE', 'FR', 'GB', 'HK', 'JP', 'KR', 'TW'})
FOND_HOPS = 3                 # contributions d'un point chaud (fond mesuré) : couche lente
FOND_SOURCE = 'fond_conflits'  # tous les points chauds : une seule source par actif et par sens (correctif a, 24/10/2026)
FOND_INPUTS_SOURCE = 'fond_intrants'   # chocs d'intrants : une seule source par actif et par sens, comme les conflits
# Canal d'intrants : cultures et producteurs d'engrais hors Russie (et Bielorussie) ancres aux noeuds du graphe
_ASSET_CROPS = {'WHEAT': 'crop_wheat', 'ZW=F': 'crop_wheat', 'CORN': 'crop_maize', 'ZC=F': 'crop_maize',
                'SOYBEAN': 'crop_soybean', 'ZS=F': 'crop_soybean', 'RICE': 'crop_rice', 'ZR=F': 'crop_rice'}
_FERTILIZER_PRODUCERS = {'CF': ('nitrogen',), 'YAR.OL': ('nitrogen',), 'NTR': ('potash', 'nitrogen'),
                         'MOS': ('potash', 'phosphate'), 'ICL': ('potash', 'phosphate'), 'SDF.DE': ('potash',)}
# Pays de production des producteurs suivis (siège et principales usines) : règle de signe des actes de l'UE
_PRODUCER_COUNTRY = {'CF': 'US', 'YAR.OL': 'NO', 'NTR': 'CA', 'MOS': 'US', 'ICL': 'IL', 'SDF.DE': 'DE'}
_CROP_OF_NODE = {v: v[len('crop_'):] for v in _ASSET_CROPS.values()}
_EQUITY_CLASSES = {'equity_index', 'strategic_stock', 'etf_sector', 'stock', 'equity', 'etf'}
_RISK_ASSETS = {'COPPER'}     # matieres premieres cycliques (bellwether industriel)
_SAFE_HAVEN_POLARITY = {      # +1 : monte quand les refuges sont recherches
    'GOLD': 1,
    'DXY': 1,                 # « Cash is King » (Refuge Flow Index)
    'EUR_USD': -1,            # le dollar refuge monte contre l'euro
    'EUR_JPY': -1,            # le yen refuge monte contre l'euro
    '^VIX': 1,                # la volatilite implicite monte quand les refuges sont recherches (audit du 21/10/2026)
}
# Indices de volatilite : classes comme indices actions dans le registre, ils bougent a l'inverse des actions. Les
# pressions recues par leurs pays, secteurs et filieres (lues comme pour une action) sont donc inversees ; celles de
# leur propre cours ne le sont pas.
_VOLATILITY_ASSETS = {'^VIX'}

# Ancrage des actifs que les tables du Trade-Bot ne relient pas d'elles-memes
_ASSET_MATERIALS = {          # ETF de producteurs et matieres cotees → materiaux suivis
    'COPPER': ['COPPER'],
    'URA': ['URANIUM'],
    'LIT': ['LITHIUM'],
    'BATT': ['LITHIUM'],      # Amplify Lithium & Battery Technology (indice EQM) : le lithium, seul matériau de son nom
    # Pétrole brut : risque des détroits (omega_graph.oil_chokepoint_wiring, addendum 82)
    'BRENT': ['PÉTROLE BRUT'],
    'WTI': ['PÉTROLE BRUT'],
}
# Fonds de terres rares et métaux stratégiques (VanEck REMX) : les matériaux du secteur 'rare'. Une société n'est jamais
# producteur alternatif au seul titre de son secteur (décision de l'auteur du 02/11/2026, addendum 65) : le libellé
# yFinance « Specialty Chemicals » classait Air Liquide et Linde en 'rare', et la règle de secteur en faisait des
# producteurs de dysprosium (Exxon de l'uranium, Deere du cacao). Une table sourcée des matériaux produits par chaque
# société viendra avec O4 ; d'ici là, aucun.
# REMX : panier de ses positions reelles (Flask/lib/fund_holdings.py, decision de l'auteur du 07/11/2026, addendum 95) ;
# avant : tous les materiaux du secteur 'rare', a poids egal (gallium et germanium compris, tungstene absent)
_SECTOR_FUNDS: Dict[str, str] = {}
_ASSET_SECTOR = {'SOXX': 'semi'}
# Regionalisation des materiaux (decision de l'auteur du 06/11/2026, addendum 83). Une action lit l'approvisionnement de
# sa region (omega_graph.corridor_wiring), et le prix mondial ; un indice ne lit ni secteur ni materiau tant que ses
# ponderations sectorielles ne sont pas sourcees (releve du 05/11 : le Nasdaq a -1,52 par le gallium d'une route vers
# l'Europe). Membres de l'Union europeenne (traites, 27 depuis le 01/02/2020).
_EU27 = {'AT', 'BE', 'BG', 'CY', 'CZ', 'DE', 'DK', 'EE', 'ES', 'FI', 'FR', 'GR', 'HR', 'HU', 'IE', 'IT', 'LT', 'LU',
         'LV', 'MT', 'NL', 'PL', 'PT', 'RO', 'SE', 'SI', 'SK'}
_COST_ROLES = {'end_user', 'transformer'}          # le materiau est un intrant : sa rarete est un cout
_PRODUCER_ROLES = {'producer', 'refiner'}          # hors de la route coupee : producteur alternatif


def _supply_region(country: Optional[str]) -> Optional[str]:
    """Region d'approvisionnement des scores regionaux (UE-27, Etats-Unis, Japon) d'un pays ; None ailleurs."""
    if country == 'EU' or country in _EU27:
        return 'EU27'
    return country if country in ('US', 'JP') else None


# Pays de production, quand il n'est pas celui du siege que donne la table des acteurs (règle 8 : un producteur
# « americain » dont l'usine est en Chine n'est pas une alternative a l'offre chinoise)
_PRODUCTION_COUNTRY: Dict[str, Optional[str]] = {
    # AXT Inc. : substrats de GaAs et de germanium fabriques par sa filiale Beijing Tongmei Xtal, exportes sous licence
    # du ministere chinois du Commerce (communiques d'AXT des 05/07 et 20/09/2023)
    'AXTI': 'CN',
    # Nvidia : plaquettes gravees par des fonderies (TSMC, Samsung) situees hors des Etats-Unis, chaine
    # d'approvisionnement « concentree en Asie » (10-K de l'exercice clos le 25/01/2026) ; aucun pays n'est etabli :
    # pas de region d'approvisionnement, le seul prix mondial (regle 8 ; addendum 98)
    'NVDA': None,
    # Almonty Industries : tungstène de Panasqueira (Portugal) et de Sangdong (Corée du Sud, exploitation commerciale
    # depuis décembre 2025, usine en montée en cadence) ; aucun volume par mine publié (rapport de gestion du 2T 2026, du
    # 11/08/2026 : seulement « −20,8 % » à Panasqueira) : pas de pays établi tant que la production par site manque
    # (règle 8, addendum 100 ; avant : le Canada, son siège). Répartition par site dès qu'elle est publiée (addendum 96)
    'AII.TO': None,
}


def _actor_roles(tickers: List[str]) -> List[Tuple[str, str, str]]:
    """(materiau, role, pays de production) des societes de la table des acteurs (fluxStrategiques
    ACTORS_CRITICALITY) dont le ticker yFinance est celui de l'actif."""
    try:
        from Flask.fluxStrategiques.materials.actors_criticality import ACTORS_CRITICALITY
    except Exception:
        return []
    wanted = set(tickers)
    return [(mat, a.get('role'), _PRODUCTION_COUNTRY.get(a['ticker_yf'], a.get('country')))
            for mat, actors in ACTORS_CRITICALITY.items() for a in actors
            if a.get('ticker_yf') and a.get('ticker_yf') in wanted]


def _outside_disruption(nodes: Dict[str, Dict], path: List[str], country: Optional[str]) -> bool:
    """Un producteur n'est une alternative que si le choc ne frappe pas son propre pays : ni par une route coupee
    dont il est l'origine, ni par le risque de son pays producteur. Sinon le sens est indetermine : absent (regle 8)."""
    if not country:
        return False
    for nid in path:
        if nid in (f'producer_{country}', f'country_{country}'):
            return False
        if country in (nodes.get(nid, {}).get('export_issuers') or ()):
            return False                  # contrôle à l'exportation émis par son propre pays (addendum 84)
        if nid.startswith('corridor_') and country in (nodes.get(nid, {}).get('origin') or ()):
            return False
    return True


_CONSUMER_SECTOR_NODES = {    # secteurs du Trade-Bot → noeuds secteur (SUPPLY_CHAINS)
    'semi': 'sector_semiconductors',
    'defense': 'sector_defense',
    'health': 'sector_medical',
}

# Cours → noeuds du graphe (symboles d'omega_engine.NUMERIC_METRICS et des series
# de resonance)
_RESONANCE_SYMBOLS = {'GC=F': 'gold_price', 'BZ=F': 'oil_brent', 'HG=F': 'copper',
                      'NG=F': 'natural_gas'}
_PRECIOUS_CASCADE = [('gold', ['SILVER', 'SI=F']), ('silver', ['PLATINUM', 'PALLADIUM', 'PL=F', 'PA=F'])]


def _severity_weights() -> Dict[str, float]:
    try:
        from Flask.lib.omega_engine import ANALOGY_SEVERITY_WEIGHT
        return dict(ANALOGY_SEVERITY_WEIGHT)
    except Exception:
        return {'critical': 1.0, 'high': 0.8, 'moderate': 0.6}


def _metric_symbols() -> Dict[str, str]:
    """Symbole yfinance → cle de metrique OMEGA."""
    try:
        from Flask.lib.omega_engine import NUMERIC_METRICS
        return {sym: key for key, _label, _thr, sym, _pol in NUMERIC_METRICS}
    except Exception:
        return {}


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


# ── 1. Propagation dans le graphe ────────────────────────────────────────────

def _driver(node: Dict, sev_w: Dict[str, float]) -> float:
    """Variation propre d'un noeud actif (0 si le noeud n'est pas une source)."""
    from Flask.lib.omega_graph import _node_space
    ntype, nid = node.get('type'), node.get('id', '')
    # Chaines (activees par leurs causes), clusters de presse et indices de marche
    # (orientation), secteurs et ancres de series ne sont pas des sources ; les
    # niveaux de risque d'approvisionnement et de stress energetique non plus
    # (etats, pas variations : ils transmettent le sens des evenements)
    if ntype in ('causal', 'media', 'finance', 'demand', 'resonance', 'logistics', 'energy'):
        return 0.0
    # Pare-feu des vitalités (O1) : un nœud bâti sur une source périmée n'est pas une preuve
    if node.get('stale'):
        return 0.0
    if nid.startswith('mkt_'):
        weight = sev_w.get(str(node.get('severity', '')).lower(), 0.0)
        pct = node.get('pct_change') or 0
        if _node_space(node) == 'price':
            return math.copysign(weight, pct) if pct else 0.0
        # Compteurs OMEGA : seule une métrique de risque dit le sens du risque, par le signe de sa variation (O1). Un
        # compteur neutre (volume de presse, posts sociaux) n'est pas une preuve. Avant : +poids pour tout compteur, une
        # baisse de 1,1 % du volume RSS valait +1,0 « risque en hausse ».
        if node.get('polarity') != 'risk' or not pct:
            return 0.0
        return math.copysign(weight, pct)
    delta = _clip(float(node.get('delta') or 0))
    return delta if abs(delta) >= ACTIVE_DELTA else 0.0


def _edges(graph: Dict) -> Dict[str, List[Tuple[str, Optional[int], float, str]]]:
    """Aretes sortantes : (cible, signe ou None si association, poids, type)."""
    nodes = {n['id']: n for n in graph.get('nodes', [])}
    out: Dict[str, list] = {}

    def add(src, tgt, sign, weight, ltype):
        out.setdefault(src, []).append((tgt, sign, weight, ltype))

    for link in graph.get('links', []):
        src, tgt = link.get('source'), link.get('target')
        src = src.get('id') if isinstance(src, dict) else src
        tgt = tgt.get('id') if isinstance(tgt, dict) else tgt
        if src not in nodes or tgt not in nodes:
            continue
        ltype, weight = link.get('type', ''), float(link.get('weight') or 0)
        if weight < MIN_EDGE_WEIGHT:
            continue
        discovered = [n for n in (nodes[src], nodes[tgt])
                      if n.get('type') == 'causal' and n.get('source_type') == 'discovered']
        if discovered:
            # Chaine decouverte (correlation promue) : le signe de rho s'applique une
            # fois, a la sortie de la chaine, quel que soit le cote d'entree
            chain = discovered[0]
            rho = chain.get('rho') or link.get('rho') or 0
            sign_out = 1 if rho >= 0 else -1
            if chain['id'] == src:
                add(src, tgt, sign_out, weight, ltype)
                if ltype in _SYMMETRIC:
                    add(tgt, src, 1, weight, ltype)
            else:
                add(src, tgt, 1, weight, ltype)
            continue
        if ltype in _RHO_SIGNED:
            rho = link.get('rho')
            if rho is None:
                rho = {'positive': 1, 'negative': -1}.get(link.get('direction'), 0)
            sign = (1 if rho > 0 else -1) if rho else None
            add(src, tgt, sign, weight, ltype)
            if ltype in _SYMMETRIC:
                add(tgt, src, sign, weight, ltype)
        elif ltype in _TEXT_SIGNED:
            add(src, tgt, {'positive': 1, 'negative': -1}.get(link.get('direction')), weight, ltype)
        elif ltype in _STRUCTURAL_SIGNS:
            add(src, tgt, _STRUCTURAL_SIGNS[ltype], weight, ltype)
        else:
            add(src, tgt, None, weight, ltype)     # association : exposition seulement
    return out


def propagate(graph: Dict, sev_w: Optional[Dict[str, float]] = None) -> Dict[str, Dict]:
    """Pression signee et exposition recues par chaque noeud, avec les chemins.

    Retourne {node_id: {'pressure', 'exposure', 'paths': [(valeur, [ids], sauts)]}}.
    """
    sev_w = sev_w or _severity_weights()
    nodes = {n['id']: n for n in graph.get('nodes', [])}
    edges = _edges(graph)
    acc: Dict[str, Dict] = {}

    for nid, node in nodes.items():
        drive = _driver(node, sev_w)
        if not drive:
            continue
        stack = [(nid, drive, True, 0, [nid])]
        while stack:
            cur, value, signed, hops, path = stack.pop()
            if hops >= MAX_HOPS:
                continue
            for tgt, sign, weight, ltype in edges.get(cur, ()):
                if tgt in path:
                    continue
                still_signed = signed and sign is not None
                new_value = value * weight * (sign if still_signed else 1)
                if abs(new_value) < MIN_STRENGTH:
                    continue
                target = nodes[tgt]
                # Un nœud périmé (source en retard sur sa fraîcheur attendue) ne relaie aucune preuve (O1)
                if target.get('stale'):
                    continue
                # Une chaine redigee n'est activee que si sa cause se produit
                if (ltype == 'causal_trigger' and target.get('type') == 'causal'
                        and target.get('source_type') != 'discovered'
                        and (not still_signed or new_value <= 0)):
                    continue
                entry = acc.setdefault(tgt, {'pressure': 0.0, 'exposure': 0.0, 'paths': []})
                entry['exposure'] += abs(new_value)
                if still_signed:
                    entry['pressure'] += new_value
                    entry['paths'].append((new_value, path + [tgt], hops + 1))
                stack.append((tgt, new_value, still_signed, hops + 1, path + [tgt]))
    return acc


# ── 2. Orientation du marche ─────────────────────────────────────────────────

# Signaux de rotation (mouvements, pas niveaux) : +1 fuite vers les refuges,
# -1 reflux des refuges vers les actions
_REGIME_ROTATION = {'GOLD_FLIGHT': 1, 'BOND_FLIGHT': 1, 'SELL_EVERYTHING': 1, 'RISK_ON_TOTAL': -1}
_REFUGE_FLIGHT = {'FLIGHT_TO_SAFETY_CONFIRMED', 'FLIGHT_TO_SAFETY_EMERGING',
                  'PERSISTENT_FLIGHT_5D', 'USD_CASH_BRIDGE', 'GOLD_REFUGE_ACTIVE',
                  'VIX_FEAR_SPIKE'}
_BOND_FLIGHT = {'FLIGHT_TO_QUALITY'}     # VIX eleve + taux en baisse (bond_interpreter)


def market_orientation(regime: Optional[Dict], refuge: Optional[Dict],
                       sev_w: Optional[Dict[str, float]] = None,
                       bonds: Optional[Dict] = None) -> Dict:
    """Orientation refuge (+1 fuite vers les refuges, -1 reflux vers les actions).

    Comme pour les chaines, ce qui change donne le sens : transitions de regime
    probabilisees, signaux de rotation du regime (fuite vers l'or ou les
    obligations, risk-on generalise, liquidation), signaux de fuite de l'indice de
    flux refuge — chacun pese par sa severite. Les niveaux (score composite du
    regime, score de l'indice refuge) n'orientent pas a eux seuls : un regime
    d'expansion calme ne dit pas d'acheter les actions.
    """
    sev_w = sev_w or _severity_weights()

    def weight(signal):
        return _weight(signal, sev_w, sev_w.get('moderate', 0.6))

    parts = []
    codes = set()
    if isinstance(regime, dict):
        shift = 0.0
        for t in regime.get('transitions') or []:
            p = float(t.get('probability') or 0)
            if t.get('to') in ('STRESS', 'CRISIS'):
                shift += p
            elif t.get('to') in ('RECOVERY', 'EXPANSION'):
                shift -= p
        if shift:
            parts.append(('transition', _clip(shift)))
        for sig in regime.get('signals') or []:
            if isinstance(sig, dict) and sig.get('code') in _REGIME_ROTATION:
                codes.add(sig['code'])
                parts.append((sig['code'].lower(), _REGIME_ROTATION[sig['code']] * weight(sig)))
    if isinstance(refuge, dict):
        for sig in refuge.get('signals') or []:
            if not isinstance(sig, dict):
                continue
            codes.add(sig.get('signal'))
            if sig.get('signal') in _REFUGE_FLIGHT:
                parts.append((sig['signal'].lower(), weight(sig)))
    for sig in _signals(bonds):
        if _code(sig) in _BOND_FLIGHT:
            parts.append((_code(sig).lower(), weight(sig)))
    value = _clip(sum(v for _, v in parts) / len(parts)) if parts else 0.0
    btc_mode = ('digital_gold' if 'BTC_DIGITAL_GOLD' in codes
                else 'risk' if 'BTC_RISK_OFF' in codes else None)
    return {
        'value': round(value, 3),
        'components': {k: round(v, 3) for k, v in parts},
        'liquidation': 'SELL_EVERYTHING' in codes,
        'btc_mode': btc_mode,
    }


def _signals(data: Optional[Dict]) -> List[Dict]:
    sigs = (data or {}).get('signals') if isinstance(data, dict) else None
    return [x for x in (sigs or []) if isinstance(x, dict)]


def _code(sig: Dict) -> str:
    return str(sig.get('signal') or sig.get('type') or sig.get('code') or '')


_SEVERITY_ALIASES = {'medium': 'moderate'}   # vocabulaire des interpretes du Quant-Lab


def _weight(sig: Dict, sev_w: Dict[str, float], default: float = 0.0) -> float:
    """Poids d'un signal selon sa severite (« low » et inconnues : default)."""
    sev = str(sig.get('severity', '')).lower()
    return sev_w.get(_SEVERITY_ALIASES.get(sev, sev), default)


# ── 2b. Fragilite et taux (indicateurs perturbes) ────────────────────────────
# Un marche « calme » (VIX bas) peut reposer sur des taux souverains aux plafonds et
# sur quelques valeurs dominantes. Ces etats ne donnent pas l'heure : ils forment
# la base (couche lente) qui amplifie les mouvements allant dans le sens de la
# vulnerabilite, a la baisse, d'un facteur 1 + F. Leurs alertes de mouvement
# (hausse brutale des taux, marche penalise par les taux) donnent le sens.
#
# Inerties : les taux americains sont la reference mondiale — leur fragilite pese sur
# toutes les actions exposees aux marches ; les taux europeens et japonais, sur les
# actions de leur zone (marche d'origine, premier pays d'exposition), et les taux
# europeens aussi sur les marches dont la monnaie est ancree a l'euro (franc CFA...).
# Les actions chinoises A ne sont pas accessibles directement aux flux mondiaux
# (inertie nationale) : l'inertie mondiale les atteint par les ETF monde qui les
# detiennent (technologie, terres et mineraux rares), qui en sont les references.
_RATE_SENSITIVE = _EQUITY_CLASSES | {'etf_strategic'}
_US_RATES_FRAGILITY = {
    'BOND_EQUITY_DIVERGENCE',   # taux en hausse, actions en hausse : deni
    'DENIAL_PHASE',             # divergence prolongee, VIX bas : complaisance
    'CORRELATION_BREAK',        # actions et obligations montent ensemble
    'INVERSION',                # courbe 10 ans - 2 ans inversee (signal recessif)
}
_EU_RATES_FRAGILITY = {'FR_SPREAD'}         # spread OAT-Bund
# Plafonds souverains (bond_equity_divergence.YIELD_CEILINGS) : zone de chaque taux
_CEILING_ZONES = {'us_10y': 'US', 'us_30y': 'US', 'fr_10y': 'EU', 'de_10y': 'EU', 'jp_10y': 'JP'}
_EU_COUNTRIES = {
    'EU', 'AT', 'BE', 'BG', 'CY', 'DE', 'EE', 'ES', 'FI', 'FR', 'GR', 'HR', 'IE', 'IT',
    'LT', 'LU', 'LV', 'MT', 'NL', 'PT', 'SI', 'SK',            # zone euro
    'AD', 'MC', 'ME', 'SM', 'XK',                               # euro sans emission
    'BJ', 'BF', 'CI', 'GW', 'ML', 'NE', 'SN', 'TG',             # franc CFA (UEMOA)
    'CM', 'CF', 'TD', 'CG', 'GQ', 'GA',                         # franc CFA (CEMAC)
    'KM', 'CV', 'ST', 'BA', 'DK',                               # autres ancrages a l'euro
}
_MAINLAND_CN = re.compile(r'^(?:(?:sh|sz)\d{6}|\d{6}\.(?:SS|SZ))$')   # actions A (Shanghai, Shenzhen)


def _national_inertia(asset_id: str, cfg: Dict) -> bool:
    """Marche non accessible directement aux flux mondiaux (actions chinoises A)."""
    return any(_MAINLAND_CN.match(str(t)) for t in (cfg.get('tickers') or [asset_id]))
_CONCENTRATION_FRAGILITY = {'EXTREME_CONCENTRATION', 'HIGH_CONCENTRATION', 'TOP5_DOMINANCE',
                            'TOP10_HEAVY', 'MEGA_CAP_LEADER', 'CONCENTRATION_RISING'}
_BREADTH_INDEX = {'SP500_BREADTH_EXTREME': 'sp500', 'SP500_BREADTH_HIGH': 'sp500',
                  'LARGECAP_DOMINANCE': 'sp500', 'BREADTH_PERSISTENT_DIVERGENCE': 'sp500',
                  'NASDAQ_BREADTH_EXTREME': 'nasdaq100', 'NASDAQ_BREADTH_HIGH': 'nasdaq100',
                  'NASDAQ_BREADTH_PERSISTENT': 'nasdaq100'}
_INDEX_ASSETS = {'sp500': ['SP500'], 'nasdaq100': ['NASDAQ']}
# Mouvements de taux (bond_interpreter) : hausse rapide du 10 ans (RISK_UP), sauf si
# les actions l'acceptent (GROWTH : croissance anticipee) ; marche penalise par la
# hausse des taux (HAWKISH)
_RATES_SHOCK = {'RISK_UP', 'HAWKISH'}
_RATES_ACCEPTED = {'GROWTH': 'RISK_UP'}


def rates_pressure(bonds: Optional[Dict], sev_w: Dict[str, float]) -> Tuple[float, List[str]]:
    """Choc de taux en cours (0-1) : pese sur les actions."""
    sigs = _signals(bonds)
    codes = {_code(x) for x in sigs}
    accepted = {v for k, v in _RATES_ACCEPTED.items() if k in codes}
    hits = [(_weight(x, sev_w), _code(x)) for x in sigs
            if _code(x) in _RATES_SHOCK and _code(x) not in accepted]
    hits = [h for h in hits if h[0]]
    if not hits:
        return 0.0, []
    return max(w for w, _ in hits), [c for _, c in hits]


def _ceiling_zones(bonds: Optional[Dict]) -> Optional[set]:
    """Zones dont un taux souverain a atteint son seuil d'alerte (None : inconnu).
    `ceiling_levels` (lot 8, 20/12/2026) : point quotidien frais, sinon moyenne mensuelle OCDE de moins de deux mois ;
    un cache antérieur n'a que `bonds` (nombres sans date)."""
    if not isinstance(bonds, dict):
        return None
    levels = bonds.get('ceiling_levels') if isinstance(bonds.get('ceiling_levels'), dict) else bonds.get('bonds')
    if not isinstance(levels, dict):
        return None
    try:
        from Flask.modules.economic.bond_equity_divergence import YIELD_CEILINGS
    except Exception:
        return None
    zones = set()
    for key, thr in YIELD_CEILINGS.items():
        val = levels.get(key)
        if isinstance(val, (int, float)) and val >= thr['warn'] and key in _CEILING_ZONES:
            zones.add(_CEILING_ZONES[key])
    return zones


def _home_zone(asset_id: str, cfg: Dict, zones_table: Dict[str, List[str]]) -> Optional[str]:
    zones = list(cfg.get('country_expo') or zones_table.get(asset_id) or [])
    if not zones:
        return None
    return 'EU' if zones[0] in _EU_COUNTRIES else zones[0]


def fragility_by_asset(assets: Dict[str, Dict], sev_w: Dict[str, float], bonds=None, bed=None,
                       concentration=None, breadth=None,
                       zones_table: Optional[Dict[str, List[str]]] = None,
                       social: Optional[Dict] = None) -> Dict[str, Dict]:
    """Fragilite de base de chaque action exposee (0-1) et ses sources. `social` : etat publie de la fragilite
    sociale (`Flask/lib/social_fragility.py`, addenda 93 et 94)."""
    def w(sig):
        return _weight(sig, sev_w)

    zones_table = zones_table or {}
    by_zone: Dict[str, list] = {}       # 'US' : reference mondiale
    for sig in _signals(bed) + _signals(bonds):
        code = _code(sig)
        if code in _US_RATES_FRAGILITY:
            by_zone.setdefault('US', []).append((w(sig), code))
        elif code in _EU_RATES_FRAGILITY:
            by_zone.setdefault('EU', []).append((w(sig), code))
        elif code == 'SOVEREIGN_CEILING':
            # Taux inconnus : module centre sur le marche americain. Aucun taux au
            # seuil : alerte venue du spread OAT-Bund (FR_SPREAD la porte) ou du TED
            zones = _ceiling_zones(bonds)
            for zone in sorted({'US'} if zones is None else zones):
                by_zone.setdefault(zone, []).append((w(sig), f'{code} {zone}'))
    by_index: Dict[str, list] = {}
    leaders: Dict[str, list] = {}
    indices = (concentration.get('indices') or {}) if isinstance(concentration, dict) else {}
    for sig in _signals(concentration):
        if _code(sig) in _CONCENTRATION_FRAGILITY:
            idx = str(sig.get('index') or '').lower()
            by_index.setdefault(idx, []).append((w(sig), f'{_code(sig)} {idx}'))
            for ticker in (indices.get(idx) or {}).get('top5_names') or []:
                leaders.setdefault(ticker, []).append((w(sig), f'{_code(sig)} {idx}'))
    for sig in _signals(breadth):
        idx = _BREADTH_INDEX.get(_code(sig))
        if idx:
            by_index.setdefault(idx, []).append((w(sig), _code(sig)))
    for sig in _signals(bed):
        if _code(sig) == 'LEVERAGE_CONCENTRATION':
            for idx in ('sp500', 'nasdaq100'):
                by_index.setdefault(idx, []).append((w(sig), _code(sig)))

    # Trois dimensions independantes : les taux, la structure du marche (concentration,
    # largeur), la societe du pays d'origine (fragilite sociale, d'amplitude mesuree sur
    # l'histoire). Dans une dimension, les signaux redondants ne se cumulent pas (max) ;
    # entre dimensions, les fragilites se composent : F = 1 - (1 - Ftaux)(1 - Fstructure)(1 - Fsociete)
    out = {}
    for asset_id, cfg in (assets or {}).items():
        if str(cfg.get('class', '')).lower() not in _RATE_SENSITIVE:
            continue
        rates = []
        if not _national_inertia(asset_id, cfg):
            rates += by_zone.get('US', [])
            home = _home_zone(asset_id, cfg, zones_table)
            if home and home != 'US':
                rates += by_zone.get(home, [])
        structure = []
        for idx, idx_hits in by_index.items():
            if asset_id in _INDEX_ASSETS.get(idx, []):
                structure += idx_hits
        for t in [asset_id] + list(cfg.get('tickers') or []):
            structure += leaders.get(t, [])
        society = []
        origin = (list(cfg.get('country_expo') or zones_table.get(asset_id) or []) or [None])[0]
        f_social = social_fragility.country_fragility(social, origin)
        if f_social:
            state = ((social or {}).get('countries') or {}).get(origin) or {}
            society.append((f_social, f"SOCIAL_STRESS {origin} {state.get('state_month')}"))
        dims = {name: max((v for v, _ in hits if v), default=0.0)
                for name, hits in (('rates', rates), ('structure', structure), ('social', society))}
        if not any(dims.values()):
            continue
        value = 1 - math.prod(1 - v for v in dims.values())
        out[asset_id] = {'value': round(value, 3),
                         'dimensions': {k: round(v, 3) for k, v in dims.items() if v},
                         'sources': sorted({c for v, c in rates + structure + society if v})}
    return out


def _orientation_polarity(asset_id: str, cfg: Dict, orientation: Dict) -> int:
    cls = str(cfg.get('class', '')).lower()
    if cls == 'crypto':
        polarity = {'digital_gold': 1, 'risk': -1}.get(orientation.get('btc_mode'), 0)
    elif asset_id in _SAFE_HAVEN_POLARITY:
        polarity = _SAFE_HAVEN_POLARITY[asset_id]
    elif cls in _EQUITY_CLASSES or cls == 'etf_strategic' or asset_id in _RISK_ASSETS:
        polarity = -1
    else:
        polarity = 0        # energie, agriculture, argent : ni refuge ni actif risque
    if orientation.get('liquidation') and polarity > 0:
        polarity = -1       # liquidation generale : les refuges sont vendus aussi
    return polarity


# ── 3. Contagion et cascade des metaux precieux ──────────────────────────────

def _changes(omega_latest: Optional[Dict]) -> Dict[str, Dict]:
    changes = (omega_latest or {}).get('changes') or []
    return {c.get('key'): c for c in changes if isinstance(c, dict)}


def contagion_factor(cascade: Optional[Dict], omega_latest: Optional[Dict],
                     sev_w: Dict[str, float]) -> float:
    """Contagion du risque aux producteurs alternatifs (0-1)."""
    values = [0.0]
    cci = (cascade or {}).get('cci') if isinstance(cascade, dict) else None
    if isinstance(cci, dict) and isinstance(cci.get('score'), (int, float)):
        values.append(cci['score'] / 100)
    changes = _changes(omega_latest)
    for key in ('sanctions_entries', 'flux_alerts'):
        c = changes.get(key) or {}
        if (c.get('abs_change') or c.get('pct_change') or 0) > 0:
            values.append(sev_w.get(c.get('severity'), 0.0))
    return round(_clip(max(values), 0.0, 1.0), 3)


def precious_cascade(omega_latest: Optional[Dict], sev_w: Dict[str, float]) -> Dict[str, Tuple[float, str]]:
    """{identifiant ou ticker : (contribution, explication)}."""
    out = {}
    changes = _changes(omega_latest)
    for metal, followers in _PRECIOUS_CASCADE:
        c = changes.get(metal) or {}
        sev, pct = c.get('severity'), c.get('pct_change') or 0
        if sev in ('high', 'critical') and pct > 0:
            for f in followers:
                out[f] = (sev_w.get(sev, 0.0), f"Cascade des métaux précieux : {metal} {pct:+.1f}% ({sev})")
    return out


# ── 4. Ancrage des actifs et synthese ────────────────────────────────────────

def _class_sign(cls: str, index: int) -> int:
    """Effet d'un risque pays sur l'actif selon sa nature."""
    if cls in _COMMODITY_CLASSES or cls == 'etf_strategic':
        return 1            # perturbation chez un producteur : le cours monte
    if cls == 'forex':
        return -1 if index == 0 else 1   # devise de base / devise de cotation
    return -1               # marche d'origine d'un indice ou d'une action


_CONFLICT_TYPES = {'conflict_escalation', 'conflict_level'}


def _defence_path(nodes: Dict[str, Dict], path: List[str]) -> bool:
    """Pour le secteur de la défense, un conflit ne compte que par la demande qu'il crée (lien direct conflit →
    défense), jamais par le coût de ses intrants (décision de l'auteur du 05/11/2026, addendum 82). Relevé du
    05/11 : l'escalade du Yémen tirait la défense vers le bas par le terbium (-0,794) plus fort que la demande
    (+0,5). Les grands contrats d'armement répercutent largement le coût des matières à l'État client."""
    source = nodes.get(path[0]) or {}
    if (source.get('_etype') or source.get('event_type')) not in _CONFLICT_TYPES:
        return True
    return len(path) == 2


def _not_a_conflict(nodes: Dict[str, Dict], path: List[str]) -> bool:
    """Lecture directe d'un materiau par la defense : un conflit n'y entre jamais (son cout d'intrants est repercute,
    addendum 82) ; la demande qu'il cree passe par le noeud secteur (_defence_path)."""
    source = nodes.get(path[0]) or {}
    return (source.get('_etype') or source.get('event_type')) not in _CONFLICT_TYPES


def _label(nodes: Dict[str, Dict], path: List[str]) -> str:
    return ' → '.join(str(nodes.get(p, {}).get('label', p))[:40] for p in path)


def _source_of(nodes: Dict[str, Dict], nid: str) -> str:
    """Source d'une contribution. Les points chauds forment un seul fond : sans ce regroupement, trente pays en conflit
    donnaient trente sources à la demande de défense (force 10,45 contre 0,45 pour une histoire de l'Oracle) et le fond
    écrasait les chocs (relevé du 24/10/2026)."""
    node = nodes.get(nid, {})
    if node.get('layer') != 'fond':
        return nid
    return FOND_INPUTS_SOURCE if node.get('fond_group') == 'intrants' else FOND_SOURCE


def strongest_per_key(contributions: List[Tuple[float, str, int]], keys: List[Optional[str]]) -> List[int]:
    """Indices gardes : pour chaque cle, la plus forte contribution a la hausse et la plus forte a la baisse. Une
    contribution sans cle (None) est gardee telle quelle."""
    best: Dict[Tuple[str, bool], int] = {}
    for i, (value, _why, _h) in enumerate(contributions):
        key = keys[i] if i < len(keys) else None
        if key is None or not value:
            continue
        slot = (key, value > 0)
        if slot not in best or abs(value) > abs(contributions[best[slot]][0]):
            best[slot] = i
    keep = set(best.values()) | {i for i, c in enumerate(contributions)
                                 if i >= len(keys) or keys[i] is None or not c[0]}
    return sorted(keep)


def one_evidence_per_source(contributions: List[Tuple[float, str, int]], sources: List[str],
                            exposure: float) -> Tuple[List[Tuple[float, str, int]], float]:
    """Une preuve par source et par sens : pour chaque source, la plus forte contribution a la hausse et la plus forte a
    la baisse (deux mecanismes opposes d'une meme source se compensent, comme la substitution et la contagion) ; les
    chemins de meme sens ne s'additionnent plus. L'exposition perd ce que les chemins ecartes y avaient ajoute. Les
    contributions sans source connue sont gardees."""
    keep = set(strongest_per_key(contributions, sources))
    dropped = sum(abs(contributions[i][0]) for i in range(len(contributions)) if i not in keep)
    return [c for i, c in enumerate(contributions) if i in keep], max(0.0, exposure - dropped)


def theatre_of(nodes: Dict[str, Dict], nid: Optional[str], names: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Theatre d'une source : la zone (omega_zones) d'un evenement, histoire de l'Oracle ou point chaud. Un lieu mondial,
    une region large (Moyen-Orient, Europe) ou un lieu inconnu n'en etablissent aucun (None, regle 8) ; une source qui
    n'est pas un evenement (cours, correlation, chaine) n'a pas de lieu."""
    from Flask.lib.omega_zones import GLOBAL, _WIDE_THEATRES, zone_of
    node = nodes.get(nid) or {}
    if node.get('type') != 'event':
        return None
    zone = node['zone'] if 'zone' in node else zone_of(node.get('location'), names)
    if not zone or zone == GLOBAL or zone in _WIDE_THEATRES:
        return None
    return zone


def _noisy_or(values: List[float]) -> float:
    """1 - produit des (1 - p), chaque preuve plafonnee a 1 : deux preuves independantes de 0,6 donnent 0,84, pas 1,2."""
    rest = 1.0
    for v in values:
        rest *= 1.0 - min(1.0, abs(v))
    return 1.0 - rest


def _asset_rendezvous(asset_id: str, tickers: List[str], rendezvous: List[Dict], materials=()) -> List[Dict]:
    """Rendez-vous datés qui touchent l'actif : actes de l'UE (culture ou produit d'un producteur d'engrais), contrôles
    à l'exportation (materiau de l'actif, addendum 84). Visibles dans le dossier, sans direction."""
    keys = [asset_id] + list(tickers)
    crops = {_CROP_OF_NODE[_ASSET_CROPS[k]] for k in keys if k in _ASSET_CROPS}
    products = {p for k in keys for p in _FERTILIZER_PRODUCERS.get(k, ())}
    mats = set(materials)
    return [dict({k: r.get(k) for k in ('date', 'act', 'article', 'role', 'text')},
                 **({'materials': r['materials']} if r.get('materials') else {}))
            for r in rendezvous
            if crops & set(r.get('crops') or ()) or products & set(r.get('products') or ())
            or mats & set(r.get('materials') or ())][:5]


def compute_directions(graph: Dict, assets: Dict[str, Dict], omega_latest: Optional[Dict] = None,
                       regime: Optional[Dict] = None, refuge: Optional[Dict] = None,
                       cascade: Optional[Dict] = None, now: Optional[datetime] = None,
                       bonds: Optional[Dict] = None, bed: Optional[Dict] = None,
                       concentration: Optional[Dict] = None, breadth: Optional[Dict] = None,
                       social: Optional[Dict] = None, holdings: Optional[Dict[str, Dict]] = None) -> Dict:
    """Appreciation directionnelle de chaque actif (voir le docstring du module)."""
    from Flask.lib.omega_graph import _country_names, carries_supply_risk, unrest_durable, war_territories
    from Flask.lib.omega_zones import countries_named
    try:
        from Flask.modules.tradebot.config import (GEO_EXPOSURE_ZONES, MATERIAL_TO_SECTOR,
                                                   STRATEGIC_PRODUCERS)
    except Exception:
        GEO_EXPOSURE_ZONES, MATERIAL_TO_SECTOR, STRATEGIC_PRODUCERS = {}, {}, {}

    sev_w = _severity_weights()
    nodes = {n['id']: n for n in graph.get('nodes', [])}
    rendezvous = ((graph.get('meta') or {}).get('inputs') or {}).get('rendezvous') or []
    acc = propagate(graph, sev_w)
    orientation = market_orientation(regime, refuge, sev_w, bonds)
    rates_shock, rates_sources = rates_pressure(bonds, sev_w)
    fragility = fragility_by_asset(assets, sev_w, bonds, bed, concentration, breadth,
                                   GEO_EXPOSURE_ZONES, social)
    contagion = contagion_factor(cascade, omega_latest, sev_w)
    cascade_boost = precious_cascade(omega_latest, sev_w)
    symbols = _metric_symbols()
    names = _country_names()

    flux_by_material = {n.get('label', '').split('(')[0].strip().upper(): nid
                        for nid, n in nodes.items() if n.get('type') == 'logistics'}
    events_by_country: Dict[str, List[Tuple[float, str]]] = {}
    war = war_territories(list(nodes.values()))         # pays en guerre mesurée : seuls à porter l'offre d'une histoire
    for nid, n in nodes.items():
        if n.get('type') != 'event' or nid.startswith(('producer_', 'country_')):
            continue
        # Une sanction n'agit que par le canal de l'énergie (cours du pétrole et du gaz, si elle vise un producteur ;
        # omega_graph.sanction_hits_market) : son lieu est souvent le pays émetteur, et elle ne pèse jamais sur le marché
        # de ce pays (addendum 62 ; avant : « Sanctions britanniques contre des commandants soudanais » baissait le FTSE)
        etype = n.get('event_type') or n.get('_etype')
        if etype == 'sanctions_pressure':
            continue
        # Troubles sociaux (addendum 63) : sans effet avant 14 jours ; durables, ils agissent par les flux (offre des
        # matières premières du pays), pas directement sur ses actions
        if etype == 'social_unrest' and not unrest_durable(n):
            continue
        drive = _driver(n, sev_w)
        if not drive:
            continue
        # O2 : le pays que la localisation nomme (Iran → IR), ou ceux d'un lieu infranational (Gaza → IL, PS ; « Gaza »
        # ne nommait aucun pays). Pas tout le theatre : jusqu'au correctif du 22/10/2026 au soir, un conflit en Iran
        # touchait l'Arabie, le Qatar, le Koweit... ; l'effet sur les voisins passe par les detroits et les corridors.
        countries = countries_named(n.get('location', ''), names)
        for cc in countries:
            events_by_country.setdefault(cc, []).append((drive, nid, n.get('layer') == 'fond'))
    sector_of_ticker = {t: s for s, tickers in STRATEGIC_PRODUCERS.items() for t in tickers}
    feeds_into: Dict[str, List[Tuple[str, float]]] = {}     # noeud secteur → [(materiau mondial, poids)]
    for link in graph.get('links', []):
        if link.get('type') == 'feeds':
            src, tgt = link.get('source'), link.get('target')
            src = src.get('id') if isinstance(src, dict) else src
            tgt = tgt.get('id') if isinstance(tgt, dict) else tgt
            feeds_into.setdefault(tgt, []).append((src, float(link.get('weight') or 0)))

    result = {}
    for asset_id, cfg in (assets or {}).items():
        cls = str(cfg.get('class', '')).lower()
        tickers = list(cfg.get('tickers') or [asset_id])
        contributions: List[Tuple[float, str, int]] = []   # (valeur, explication, sauts)
        sources: List[str] = []                            # source (premier noeud du chemin) de chaque contribution
        theatres: List[Optional[str]] = []                 # theatre de la source (O3), None s'il n'est pas etabli
        exposure = 0.0

        def from_node(node_id, factor, why, keep=None):
            """Pression recue par le noeud d'ancrage (jamais sa propre variation :
            pour un cours, ce serait du momentum). `keep` : filtre des chemins."""
            nonlocal exposure
            if not factor or node_id not in nodes:
                return
            entry = acc.get(node_id)
            if not entry:
                return
            exposure += entry['exposure'] * abs(factor)
            for value, path, hops in entry['paths']:
                if keep is not None and not keep(path):
                    continue
                if nodes.get(path[0], {}).get('layer') == 'fond':
                    hops = max(hops, FOND_HOPS)              # un point chaud est un fond : couche lente
                contributions.append((value * factor, f"{why} : {_label(nodes, path)}", hops))
                sources.append(_source_of(nodes, path[0]))
                theatres.append(theatre_of(nodes, path[0], names))

        def from_basket(node_id, positions, factor, why, of_what='du fonds'):
            """Producteurs d'un fonds : sur chaque chemin, la somme des poids des positions hors du pays frappe (une
            position dans le pays du choc n'a pas de sens etabli : absente, regle 8)."""
            nonlocal exposure
            entry = acc.get(node_id) if node_id in nodes else None
            if not entry:
                return
            exposure += entry['exposure'] * abs(factor) * sum(w for _c, w in positions)
            for value, path, hops in entry['paths']:
                weight = sum(w for country, w in positions if _outside_disruption(nodes, path, country))
                if not weight:
                    continue
                if nodes.get(path[0], {}).get('layer') == 'fond':
                    hops = max(hops, FOND_HOPS)
                contributions.append((value * factor * weight, f"{why} ({weight:.0%} {of_what}) : {_label(nodes, path)}",
                                      hops))
                sources.append(_source_of(nodes, path[0]))
                theatres.append(theatre_of(nodes, path[0], names))

        # Cours de l'actif (series OMEGA)
        for t in tickers:
            for nid in (f"mkt_{symbols.get(t, '')}", f"res_{_RESONANCE_SYMBOLS.get(t, '')}"):
                from_node(nid, 1, 'Cours')
        n_course = len(contributions)
        # Pays d'exposition
        zones = list(cfg.get('country_expo') or GEO_EXPOSURE_ZONES.get(asset_id) or [])
        for i, cc in enumerate(zones):
            sign = _class_sign(cls, i)
            for nid in (f'producer_{cc}', f'country_{cc}'):
                from_node(nid, sign, f'Pays {cc}')
            supply = cls in _COMMODITY_CLASSES or cls == 'etf_strategic'
            for drive, evt, fond in events_by_country.get(cc, []):
                # Un point chaud (fond) n'atteint que l'offre des pays producteurs, jamais leurs marchés d'actions :
                # le niveau d'une guerre est connu des marchés, son choc passe par les histoires de la presse
                if fond and not supply:
                    continue
                etype = nodes[evt].get('event_type') or nodes[evt].get('_etype')
                if not supply and etype == 'social_unrest':
                    continue                                 # troubles durables : les flux, pas les marchés d'actions
                # Conflit ou crise diplomatique : les marchés d'actions du pays seulement s'il est en guerre mesurée ;
                # sans mesure de l'intensité (aucun point chaud, war None), la guerre n'est pas établie (règle 8)
                if not supply and etype in _WAR_GATED_TYPES and not (war and cc in war):
                    continue
                # Crise politique dans un pays où l'étude multi-blocs ne soutient pas la baisse : incertitude, pas de sens
                if not supply and etype == 'political_crisis' and cc in POLITICAL_CRISIS_IGNORANCE:
                    exposure += abs(drive * sign)
                    continue
                # Offre du producteur : ni troubles sociaux, ni guerre menée hors du territoire (24/10/2026), ni histoire
                # de conflit hors d'un pays en guerre mesurée (25/10/2026)
                if supply and not carries_supply_risk(nodes[evt], war, [cc]):
                    continue
                value = drive * sign
                exposure += abs(value)
                contributions.append((value, f"Pays {cc} : {nodes[evt].get('label', evt)[:60]}",
                                      FOND_HOPS if fond else 1))
                sources.append(_source_of(nodes, evt))
                theatres.append(theatre_of(nodes, evt, names))
        # Materiaux et secteurs
        sector = _ASSET_SECTOR.get(asset_id) or cfg.get('sector') or next(
            (sector_of_ticker[t] for t in tickers if t in sector_of_ticker), None)
        materials = list(_ASSET_MATERIALS.get(asset_id, []))
        if asset_id in _SECTOR_FUNDS:
            materials += [m for m, s in MATERIAL_TO_SECTOR.items() if s == _SECTOR_FUNDS[asset_id]]
        # Fonds lu par ses positions : chaque materiau au poids des positions qui le produisent ou le consomment
        # Indice (voie 2, addendum 97) : le fichier de l'ETF qui le réplique ; ses sociétés de la table des acteurs ont un
        # sens, le reste n'a qu'une largeur sectorielle, comptee dans l'exposition sans sens (ignorance, regle 7)
        fund_basket = fund_holdings.basket((holdings or {}).get(asset_id)) if asset_id in fund_holdings.FUNDS else None
        sector_ignorance: Dict[str, float] = {}
        if fund_basket:
            what, of_what = ('Indice', "de l'indice") if cls == 'equity_index' else ('Fonds', 'du fonds')
            groups: Dict[Tuple[str, str], list] = {}
            for mat, role, country, w in fund_basket['positions']:
                kind = 'prod' if role in _PRODUCER_ROLES else 'cost' if role in _COST_ROLES else None
                if kind:
                    groups.setdefault((mat, kind), []).append((country, w))
            for (mat, kind), positions in groups.items():
                nid = flux_by_material.get(mat)
                if not nid:
                    continue
                if kind == 'prod':
                    from_basket(nid, positions, 1 - 2 * contagion, f'{what}, producteurs {mat}', of_what)
                else:
                    share = sum(w for _c, w in positions)
                    from_node(nid, -share, f'{what}, coût {mat} ({share:.0%} {of_what})')
            for mat, width in (fund_basket.get('sector_width') or {}).items():
                entry = acc.get(flux_by_material.get(mat))
                if entry and entry['exposure']:
                    exposure += entry['exposure'] * width
                    sector_ignorance[mat] = width
        for mat in dict.fromkeys(materials):
            nid = flux_by_material.get(mat)
            if not nid:
                continue
            if cls in _COMMODITY_CLASSES:
                from_node(nid, 1, f'Approvisionnement {mat}')
            else:
                # Producteur alternatif : substitution, sauf contagion
                from_node(nid, 1 - 2 * contagion, f'Producteur alternatif {mat}')
        keep = (lambda path: _defence_path(nodes, path)) if sector == 'defense' else None
        keep_cost = (lambda path: _not_a_conflict(nodes, path)) if sector == 'defense' else None
        stock = cls in _EQUITY_CLASSES and cls != 'equity_index'    # un indice : ni secteur ni materiau (addendum 83)
        if sector in _CONSUMER_SECTOR_NODES and (stock or cls not in _EQUITY_CLASSES):
            sector_node = _CONSUMER_SECTOR_NODES[sector]
            from_node(sector_node, 1, f'Secteur {sector}', keep=keep)
            # Materiaux du secteur lus directement, au poids du lien materiau → secteur : l'approvisionnement de la
            # region de l'actif (une route coupee vers elle), et le prix mondial (les autres regions). Par le noeud
            # secteur, le chemin d'une route coupee depasse MAX_HOPS des que la region s'intercale.
            region = _supply_region(_home_zone(asset_id, cfg, GEO_EXPOSURE_ZONES))
            for flux_id, w in feeds_into.get(sector_node, ()):
                if region:
                    from_node(f'appro_{region}_{flux_id}', -w, f'Secteur {sector}, approvisionnement {region}',
                              keep=keep_cost)
                from_node(flux_id, -w, f'Secteur {sector}, prix mondial', keep=keep_cost)
        # Materiaux de l'actif, pour ses rendez-vous dates (addendum 84) : declares, de son secteur, de son role
        asset_materials = set(materials) | {m for m, _r, _c, _w in (fund_basket or {}).get('positions', [])}
        if sector in _CONSUMER_SECTOR_NODES and (stock or cls not in _EQUITY_CLASSES):
            asset_materials |= {str(nodes.get(f, {}).get('label', '')).split('(')[0].strip().upper()
                                for f, _w in feeds_into.get(_CONSUMER_SECTOR_NODES[sector], ())}
        actor_roles = _actor_roles(tickers) if stock else []
        asset_materials |= {mat for mat, _r, _c in actor_roles}
        # Societes de la table des acteurs : le role dit le sens (addendum 83)
        for mat, role, country in actor_roles:
            nid = flux_by_material.get(mat)
            if not nid:
                continue
            if role in _COST_ROLES:
                region = _supply_region(country)
                if region:
                    from_node(f'appro_{region}_{nid}', -1, f'Coût {mat} ({role}, {region})', keep=keep_cost)
                from_node(nid, -1, f'Coût {mat} ({role})', keep=keep_cost)
            elif role in _PRODUCER_ROLES:
                from_node(nid, 1 - 2 * contagion, f'Producteur alternatif {mat} ({country})',
                          keep=lambda path, c=country: _outside_disruption(nodes, path, c))
        # Canal d'intrants : cout des cultures, et producteurs d'engrais hors Russie (couche lente : les chemins partent
        # d'un fond)
        for key in dict.fromkeys([asset_id] + tickers):
            if key in _ASSET_CROPS:
                from_node(_ASSET_CROPS[key], 1, 'Intrants agricoles')
                break
        for key in dict.fromkeys([asset_id] + tickers):
            if key in _FERTILIZER_PRODUCERS:
                country = _PRODUCER_COUNTRY.get(key)
                for product in _FERTILIZER_PRODUCERS[key]:
                    from_node(f'sector_fertilizers_{product}', 1, 'Producteur d\'engrais hors Russie')
                    # Actes de l'UE (règle de signe) : producteurs de l'origine dont le droit baisse, ou des autres
                    # origines quand le droit monte
                    from_node(f'sector_fertilizers_{product}_from_{country}', 1, f"Producteur d'engrais ({country})")
                    for nid in nodes:
                        prefix = f'sector_fertilizers_{product}_outside_'
                        if nid.startswith(prefix) and country not in nid[len(prefix):].split('_'):
                            from_node(nid, 1, f"Producteur d'engrais hors {nid[len(prefix):]}")
                break
        if asset_id in _VOLATILITY_ASSETS:
            contributions[n_course:] = [(-v, why, h) for v, why, h in contributions[n_course:]]
        # Ce qui precede vient du moteur d'intelligence (chaines, evenements, filieres) ; ce qui suit est une lecture du
        # marche (orientation, cascade des metaux, choc de taux), que le Trade-Bot lit deja dans ses tables (decision A1
        # du 21/10/2026 : le Trade-Bot ne retient que la direction « intelligence »)
        # Une preuve par source et par sens (O2, audit OMEGA du 22/10/2026) : d'une meme source vers un meme actif, le
        # chemin le plus fort dans chaque sens. Avant : la somme de tous les chemins (une attaque en mer Rouge passait par
        # trois materiaux et pesait trois fois sur un groupe de defense).
        # O3 (decisions de l'auteur du 11/11/2026) : puis une preuve par theatre et par sens, la plus forte, sans
        # plancher. Avant : un point chaud et une histoire du meme theatre comptaient deux fois (Yemen, -0,570 et -0,307,
        # releve du 02/11/2026)
        for keep_by in ('source', 'theatre'):
            keep = strongest_per_key(contributions, sources if keep_by == 'source' else theatres)
            kept = set(keep)
            exposure = max(0.0, exposure - sum(abs(c[0]) for i, c in enumerate(contributions) if i not in kept))
            contributions = [contributions[i] for i in keep]
            sources = [sources[i] for i in keep]
            theatres = [theatres[i] for i in keep]
        keys = [f'theatre:{th}' if th else f'source:{src}' for src, th in zip(sources, theatres)]
        n_intel, exposure_intel = len(contributions), exposure
        # Orientation du marche
        polarity = _orientation_polarity(asset_id, cfg, orientation)
        if polarity and orientation['value']:
            value = orientation['value'] * polarity
            exposure += abs(value)
            contributions.append((value, f"Orientation du marché ({orientation['value']:+.2f}, "
                                         f"{'refuge' if polarity > 0 else 'actif risqué'})", 0))
            keys.append('mecanisme:orientation')
        # Cascade des metaux precieux
        for key in [asset_id] + tickers:
            if key in cascade_boost:
                value, why = cascade_boost[key]
                exposure += abs(value)
                contributions.append((value, why, 0))
                keys.append('mecanisme:cascade')
                break

        # Choc de taux en cours (taux americains, reference mondiale) : pese sur les actions
        if rates_shock and cls in _RATE_SENSITIVE and asset_id not in _VOLATILITY_ASSETS \
                and not _national_inertia(asset_id, cfg):
            exposure += rates_shock
            contributions.append((-rates_shock, f"Choc de taux ({', '.join(rates_sources)})", 0))
            keys.append('mecanisme:taux')
        # Fragilite de base : amplifie les mouvements qui vont dans le sens de la
        # vulnerabilite (a la baisse), pas les autres
        # La fragilite amplifie les baisses des actifs vulnerables ; un indice de volatilite n'en est pas un
        frag = fragility.get(asset_id) if asset_id not in _VOLATILITY_ASSETS else None
        if frag:
            factor = 1 + frag['value']
            amplified = []
            for i, (v, why, h) in enumerate(contributions):
                if v < 0:
                    exposure += abs(v) * frag['value']
                    if i < n_intel:
                        exposure_intel += abs(v) * frag['value']
                    amplified.append((v * factor, why, h))
                else:
                    amplified.append((v, why, h))
            contributions = amplified

        result[asset_id] = dict(_judge(contributions, exposure, keys), fragility=frag,
                                intelligence=_judge(contributions[:n_intel], exposure_intel, keys[:n_intel]),
                                rendezvous=_asset_rendezvous(asset_id, tickers, rendezvous, asset_materials))
        if sector_ignorance:
            # Materiaux du graphe actifs sur l'actif par sa seule largeur sectorielle (part de l'indice), sans sens
            result[asset_id]['sector_ignorance'] = sector_ignorance

    return {
        'computed_at': (now or datetime.utcnow()).isoformat(),
        'orientation': orientation,
        'rates_shock': {'value': rates_shock, 'sources': rates_sources},
        'contagion': contagion,
        'drivers': sum(1 for n in nodes.values() if _driver(n, sev_w)),
        'assets': result,
    }


def _judge(contributions: List[Tuple[float, str, int]], exposure: float,
           keys: Optional[List[str]] = None) -> Dict:
    """Sens, force, coherence, ignorance, couche et explication d'un ensemble de contributions.

    Force (O3, decision de l'auteur du 11/11/2026) : par sens, « ou bruite » des preuves (1 - produit des (1 - p), chaque
    preuve plafonnee a 1), puis la hausse moins la baisse, bornee a [-1, 1]. Avant : la somme signee, sans borne (deux
    theatres a 0,6 donnaient 1,2, trente points chauds 11,3 avant le regroupement du fond).
    Coherence : |force| / (hausse + baisse). Seule une preuve contraire contredit. Avant le 03/11/2026, le denominateur
    etait toute l'exposition, chemins de sens inconnu compris : le Brent, avec +0,986 de preuves toutes a la hausse pour
    une exposition d'environ 3,1, n'avait pas de sens (coherence 0,32 ; audit, addendum 74). L'exposition sans sens est
    publiee comme ignorance (masse sur l'ensemble des possibles), pas comptee contre le sens.
    keys (O3) : theatre ou source de chaque contribution ; publie les composantes et le moteur dominant (`driver`), la
    composante la plus forte dans le sens retenu (None sans sens)."""
    up = _noisy_or([v for v, _, _ in contributions if v > 0])
    down = _noisy_or([v for v, _, _ in contributions if v < 0])
    score = up - down
    signed = sum(abs(v) for v, _, _ in contributions)
    coherence = abs(score) / (up + down) if up + down else 0.0
    ignorance = max(0.0, exposure - signed) / exposure if exposure else None
    direction = None
    if abs(score) >= MIN_STRENGTH and coherence >= MIN_COHERENCE:
        direction = 'up' if score > 0 else 'down'
    top = sorted(contributions, key=lambda c: abs(c[0]), reverse=True)[:3]
    hops = min((h for _, _, h in top), default=0)
    out = {
        'direction': direction,
        'score': round(score, 3),
        'exposure': round(exposure, 3),
        'coherence': round(coherence, 3),
        'ignorance': None if ignorance is None else round(ignorance, 3),
        'layer': 'fast' if hops <= 1 else 'medium' if hops == 2 else 'slow',
        'explanation': [{'contribution': round(v, 3), 'path': why} for v, why, _ in top],
    }
    if keys is not None:
        ranked = sorted(zip(contributions, keys), key=lambda ck: abs(ck[0][0]), reverse=True)
        out['components'] = [{'key': k, 'value': round(c[0], 3)} for c, k in ranked if c[0]]
        wanted = 1 if direction == 'up' else -1 if direction == 'down' else 0
        out['driver'] = next((k for c, k in ranked if wanted and c[0] * wanted > 0), None)
    return out


MOVEMENT_MAX_AGE_S = 86400     # couche rapide : un mouvement lu il y a plus d'un jour n'en est plus un


def _is_stale(value: Optional[Dict], now: Optional[datetime] = None) -> bool:
    """Lecture plus ancienne que MOVEMENT_MAX_AGE_S (horodatage 'timestamp' des
    interpretes, heure locale). Sans horodatage lisible : non perimee."""
    ts = value.get('timestamp') if isinstance(value, dict) else None
    try:
        written = datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return False
    if written.tzinfo:
        written = written.astimezone().replace(tzinfo=None)
    return ((now or datetime.now()) - written).total_seconds() > MOVEMENT_MAX_AGE_S


def movement_inputs(regime, refuge, bonds, now: Optional[datetime] = None):
    """Ecarte les mouvements perimes (tache en echec, cache de 72 h) ; les etats
    lents des memes lectures (inversion, spread OAT-Bund) restent la base."""
    stale = []
    if _is_stale(regime, now):
        regime, stale = None, stale + ['regime']
    if _is_stale(refuge, now):
        refuge, stale = None, stale + ['refuge']
    if _is_stale(bonds, now):
        bonds = {**bonds, 'signals': [s for s in _signals(bonds)
                                      if _code(s) not in _RATES_SHOCK | _BOND_FLIGHT]}
        stale.append('bonds')
    return regime, refuge, bonds, stale


def publish_directions(graph: Dict) -> Optional[Dict]:
    """Calcule et publie les appreciations (Redis omega:directions) apres chaque
    reconstruction du graphe."""
    from Flask.utils.redis_cache import redis_set
    directions = directions_from_redis(graph)
    if directions is None:
        return None
    redis_set(REDIS_KEY, directions, REDIS_TTL)
    oriented = sum(1 for a in directions['assets'].values() if a['direction'])
    logger.info('[OMEGA:DIRECTIONS] %d/%d actifs orientes (%d sources actives, orientation %+.2f)',
                oriented, len(directions['assets']), directions['drivers'],
                directions['orientation']['value'])
    return directions


def directions_from_redis(graph: Dict) -> Optional[Dict]:
    """Appreciations d'un graphe, avec les entrees de marche lues dans Redis, sans les publier (rejeu d'O3)."""
    from Flask.utils.redis_cache import redis_get
    try:
        from Flask.modules.tradebot.config import get_tracked_assets
        assets = get_tracked_assets()
    except Exception as e:
        logger.warning('[OMEGA:DIRECTIONS] actifs indisponibles: %s', e)
        return None
    regime, refuge, bonds, stale = movement_inputs(
        redis_get('economic:market_regime:signals'),
        redis_get('economic:refuge_flow:signals'),
        redis_get('economic:bonds:signals'))
    if stale:
        logger.warning('[OMEGA:DIRECTIONS] mouvements perimes ecartes: %s', ', '.join(stale))
    directions = compute_directions(
        graph, assets,
        omega_latest=redis_get('omega:latest'),
        regime=regime,
        refuge=refuge,
        cascade=redis_get('economic:cascade_index:signals'),
        bonds=bonds,
        bed=redis_get('economic:bond_equity_divergence:signals'),
        concentration=redis_get('economic:concentration:signals'),
        breadth=redis_get('economic:breadth:signals'),
        social=redis_get(social_fragility.REDIS_KEY),
        holdings={fund: redis_get(fund_holdings.REDIS_KEY.format(fund=fund)) for fund in fund_holdings.DIRECTION_FUNDS},
    )
    directions['stale_movements'] = stale
    return directions
