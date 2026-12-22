"""
Trade-Bot — moteur directionnel v2 (arbitrage du 2026-10-01, PR 2).

Le moteur v1 calcule une « tension » sans direction puis applique
« stress → vendre, calme → acheter » a tous les actifs : il ne peut pas dire
« cette crise favorise cet actif » et renvoie presque tout au LLM.

Le moteur v2 traduit chaque conclusion du systeme en une contribution SIGNEE
propre a l'actif (+1 pousse a l'achat, -1 a la vente), regroupee dans les trois
couches de la methodologie (§5.7) :

    tactique    (1-5 jours)   30 %  technique, momentum, presse
    strategique (1-4 semaines) 40 %  regime de risque (Quant-Lab + Oracle),
                                     theorie des jeux, exposition geopolitique,
                                     fragilite des marches actions
    structurelle (1-6 mois)   30 %  taux reels, cout reel, logistique,
                                     concentration des approvisionnements

    tables     = 0,30 x tactique + 0,40 x strategique + 0,30 x structurelle
    conviction = 0,75 x tables + 0,25 x OMEGA                      (v2.2)

OMEGA, le moteur d'intelligence, donne son appreciation directionnelle de l'actif
(Flask/lib/omega_directions.py). Le Trade-Bot en est le role financier : depuis la v2.2,
cette appreciation entre dans la conviction avec un poids de depart de 0,25, que le
bulletin d'OMEGA (omega_bulletin.py) calibrera par la mesure. Une appreciation sans sens
net (OMEGA a regarde et ne voit rien) compte pour 0. OMEGA absent, perime ou muet sur
l'actif : la conviction se calcule sur les tables seules et l'evaluation est marquee
« degradee » ; aucun blocage (pas de veto, ni d'OMEGA ni de son absence).

Decision : un pari si la conviction est nette et qu'aucune couche ne s'y oppose
franchement ; le LLM n'est consulte qu'en cas de vrai conflit (signaux forts de
sens opposes) quand la conviction nette passe le seuil d'action, et seulement pour
confirmer ce sens ou s'abstenir (v2.1) ; sinon on ne fait rien (« le silence est
une reponse valide »).
Avant d'agir, le moteur cherche le contre-argument le plus fort (refutation).

Les seuils sont fixes a priori, avant la periode fantome, et ne sont pas
ajustes sur les 21 trades passes. Toute modification ulterieure = nouvelle
version du moteur, mesuree separement.

Sens des effets : ce moteur porte sa propre lecture analytique des transmissions
(tables de signes ci-dessous, ecrites a la main). Il est conserve integre comme
instrument de comparaison d'arbitrage, de calibration et de confirmation
multi-signal, a cote des appreciations directionnelles du moteur d'intelligence
(OMEGA, chaines causales de l'Archiviste, Oracle, theorie des jeux, Pattern
Engine), formulation academique du logiciel (methodologie §5.7).

Ce module est pur : il ne lit ni Redis ni PostgreSQL (voir gather_inputs pour
la lecture), ce qui permet de le tester hors serveur.
"""

import math
from typing import List, Optional

# v2.1 (2026-10-10) : le LLM ne confirme que le sens de la conviction nette, au-dela du seuil
# d'action ; un conflit sous ce seuil donne WATCH sans le consulter (arbiter_v2.allowed_bet).
# v2.2 (2026-10-14, S2 « alter ego ») : OMEGA entre dans la conviction (poids 0,25, sans veto) ;
# le moteur decide au rythme mesure de chaque actif (momentum a son horizon propre, conviction
# lissee, stops et horizons en sigma, candidats propres) ; la taille baisse avec l'ignorance.
# v2.3 (2026-10-21, audit de la periode fantome, decisions A1 et B1) : OMEGA ne compte que par sa direction
# « intelligence » (chaines, evenements, filieres ; sans l'orientation de marche, que les tables lisent deja) ; le
# momentum garde une persistance non significative, ponderee par sa confiance ; le VIX monte avec le stress.
# v2.4 (2026-11-01, decision de l'auteur : harmoniser les deux moteurs) : la conviction lissee est multipliee, avant la
# decision, par le facteur de precision de l'Oracle que le v1 applique a sa confiance (oracle_precision.factor) ; sans
# precision de la methode en cours de l'Oracle, le facteur est absent et ne change rien.
ENGINE_V2_VERSION = 'v2.5'

# ── Poids des couches (methodologie §5.7) ──────────────────────────────────
LAYER_WEIGHTS = {'tactical': 0.30, 'strategic': 0.40, 'structural': 0.30}

# Poids des contributions a l'interieur de chaque couche
CONTRIBUTION_WEIGHTS = {
    'tactical': {'technical': 0.50, 'momentum': 0.25, 'news': 0.25},
    'strategic': {'risk_regime': 0.35, 'game_theory': 0.35, 'geo_exposure': 0.20,
                  'equity_fragility': 0.10},
    'structural': {'real_rates': 0.35, 'real_cost': 0.25, 'logistics': 0.20,
                   'supply_concentration': 0.20},
}

# ── Seuils (echelle des convictions : -1 a +1) ─────────────────────────────
V2_THRESHOLDS = {
    # Conviction minimale pour un pari : un tiers de l'echelle
    'act': 0.30,
    # Une couche de sens oppose au-dela de ce niveau rend la situation conflictuelle
    'opposing_layer': 0.25,
    # Intensite (moyenne des |couches|) a partir de laquelle un desaccord merite le LLM ;
    # en dessous, les signaux sont simplement faibles : on ne fait rien
    'conflict_intensity': 0.30,
    # Refutation : un contre-argument individuel au-dela de ce niveau...
    'refute': 0.60,
    # ...et pesant au moins cette part de la conviction bloque le pari (WATCH)
    'refute_share': 0.10,
    # Une position se ferme quand la conviction passe de l'autre cote de ce seuil
    'exit': 0.15,
    # Une position dont la conviction reste de son cote au-dela de ce seuil voit
    # son horizon prolonge (jusqu'au double)
    'hold_extend': 0.15,
    # Couches renseignees minimum pour decider
    'min_layers': 2,
    # v2.2 : coherence interne de l'organisation (organisation.coherence) en deca de laquelle on n'ouvre pas de pari :
    # les familles qui lisent l'actif se contredisent, la regulation ne tient plus
    'coherence': 0.25,
}

# ── OMEGA dans la conviction (v2.2) ────────────────────────────────────────
OMEGA_WEIGHT = 0.25
# Etats de l'appreciation OMEGA d'un actif : 'directed' (un sens net) et 'neutral' (aucun sens net) entrent dans la
# conviction ; les autres la laissent aux tables seules et marquent l'evaluation comme degradee.
OMEGA_COUNTED = ('directed', 'neutral')
OMEGA_DEGRADED = ('absent', 'stale', 'uncovered')
OMEGA_STATUS_LABELS = {
    'directed': 'sens net', 'neutral': 'aucun sens net (compte pour 0)', 'absent': 'appreciations absentes',
    'stale': 'appreciations perimees', 'uncovered': "actif hors du graphe d'OMEGA",
}

# Echelle des ecarts (z) : z = 2,5 ecarts-types donne une contribution pleine
Z_SCALE = 2.5

# ── Table signee des scenarios geopolitiques ───────────────────────────────
# Sens attendu du prix de chaque actif quand l'ESCALADE du scenario devient plus
# probable (+1 hausse, -1 baisse ; 1 = effet principal, 0,5 = effet secondaire).
# L'ancienne table (decision_framework.SCENARIO_ASSET_IMPACT) disait quels actifs
# etaient touches, pas dans quel sens : « primary » voulait dire hausse pour Ormuz
# (petrole) mais baisse pour Taiwan (semi-conducteurs).
# Lecture analytique propre au moteur v2 : ces signes, comme ceux des tables de
# sensibilite ci-dessous, sont ecrits a la main. Ils sont conserves tels quels pour
# la comparaison avec les appreciations du moteur d'intelligence (voir l'en-tete).
SCENARIO_ASSET_DIRECTION = {
    'ormuz': {      # blocage → choc d'offre energie → inflation → risk-off
        'BRENT': 1.0, 'WTI': 1.0, 'NAT_GAS': 1.0,
        'GOLD': 0.5, 'SILVER': 0.5,
        'EUR_USD': -0.5,            # dollar refuge, Europe importatrice d'energie
        'SP500': -0.75, 'NASDAQ': -0.75, 'DOW': -0.75,
    },
    'red_sea': {    # perturbation → fret → inflation importee → stress supply chain
        'BRENT': 1.0, 'WTI': 1.0,
        'WHEAT': 0.5, 'COFFEE': 0.5,
        'SP500': -0.5, 'CAC40': -0.75, 'DAX': -0.75,   # Europe la plus exposee a Suez
    },
    'taiwan': {     # escalade → rupture des semi-conducteurs → choc tech mondial
        'TSM': -1.0, 'SOXX': -1.0, 'NASDAQ': -1.0,
        'NVDA': -0.5, 'SP500': -0.5, 'HSI': -0.5, 'CSI300': -0.5,
        'GOLD': 0.5,
    },
    'kashmir': {    # escalade → fuite vers la qualite
        'GOLD': 1.0, 'SILVER': 1.0,
        'BRENT': 0.5, 'WTI': 0.5,
        'EUR_USD': -0.5,
        'SP500': -0.75, 'NASDAQ': -0.75, 'NIKKEI': -0.75,
    },
    'china_triple_leverage': {   # terres rares + energie + IA
        'REMX': 1.0, 'LIT': 1.0, 'GOLD': 1.0, 'WTI': 1.0, 'BRENT': 1.0,
        'COPPER': 0.5, 'URA': 0.5, 'SILVER': 0.5, 'NAT_GAS': 0.5, 'WHEAT': 0.5,
        'NASDAQ': -1.0, 'SOXX': -1.0, 'NVDA': -1.0, 'TSM': -1.0, 'SP500': -1.0,
    },
}

# ── Sensibilites par actif ou par classe d'actif ───────────────────────────
# Reaction a une montee du stress de marche (risk-off) : -1 l'actif baisse, +1 il monte.
RISK_OFF_BETA_BY_CLASS = {
    'equity_index': -1.0, 'stock': -1.0, 'strategic_stock': -1.0,
    'etf_sector': -0.8, 'etf_strategic': -0.5, 'crypto': -1.0,
    'commodity_future': -0.3, 'commodity': -0.2,
    'forex': 0.0, 'forex_index': 0.5,
}
RISK_OFF_BETA_BY_ASSET = {
    'GOLD': 1.0, 'SILVER': 0.3, 'DXY': 0.6,
    '^VIX': 1.0,                # volatilite implicite : monte avec le stress (audit du 21/10/2026, classe indice actions)
    'EUR_USD': -0.4,            # dollar refuge
    'EUR_JPY': -0.8,            # yen refuge, debouclement du carry trade
    'BRENT': -0.4, 'WTI': -0.4, 'NAT_GAS': -0.2,
    'COPPER': -0.6,             # « docteur cuivre » : sensible a la demande
    'WHEAT': 0.0, 'CORN': 0.0, 'SOYBEAN': 0.0, 'COCOA': 0.0, 'COFFEE': 0.0,
}

# Conflit, sanctions ou instabilite dans les pays d'exposition :
# matiere premiere produite la → choc d'offre (+) ; marche actions ou devise du pays → (-)
GEO_EXPOSURE_SIGN_BY_CLASS = {
    'commodity_future': 1.0, 'commodity': 1.0, 'etf_strategic': 0.7,
    'equity_index': -1.0, 'stock': -0.8, 'strategic_stock': -1.0, 'etf_sector': -0.6,
    'forex': -0.5, 'forex_index': 0.0, 'crypto': 0.0,
}
GEO_EXPOSURE_SIGN_BY_ASSET = {'GOLD': 0.5, 'SILVER': 0.5, 'DXY': 0.0, '^VIX': 0.5}
# Indices de volatilite (classes indices actions dans le registre) : la fragilite des actions les fait monter
VOLATILITY_ASSETS = {'^VIX'}

# Inflation des biens essentiels (ICR) et stress logistique : actifs reels (+), actions (-)
INFLATION_SIGN_BY_CLASS = {
    'commodity_future': 0.5, 'commodity': 0.5, 'etf_strategic': 0.3,
    'equity_index': -0.3, 'stock': -0.3, 'strategic_stock': -0.3, 'etf_sector': -0.3,
}
INFLATION_SIGN_BY_ASSET = {'GOLD': 0.5, 'SILVER': 0.3, '^VIX': 0.0}   # VIX : pas de sens etabli (et pas celui des actions)

# Taux reels bas (TIPS 10 ans) : fuite vers les actifs reels et les actifs « longs »
REAL_RATES_SIGN_BY_CLASS = {'crypto': 0.5, 'commodity_future': 0.2, 'commodity': 0.2,
                            'etf_strategic': 0.2}
REAL_RATES_SIGN_BY_ASSET = {
    'GOLD': 1.0, 'SILVER': 0.7, 'DXY': -0.5, 'EUR_USD': 0.3,
    'NASDAQ': 0.3, 'SOXX': 0.3, 'NVDA': 0.3, 'TSM': 0.3,
}
# Taux reel TIPS 10 ans neutre (%) et demi-largeur de l'echelle
REAL_RATE_NEUTRAL = 1.25
# v2.5 (03/11/2026, audit addendum 72) : les niveaux structurels (taux réel, ICR, LSI, HHI) lus contre des neutres fixes
# n'entrent plus dans la conviction ; ils sont publiés à titre d'observation (structural_levels), en attendant leur
# lecture en écart à leur propre histoire
STRUCTURAL_LEVELS_IN_CONVICTION = False

# Concentration des approvisionnements strategiques (Flux Strategiques, HHI)
SUPPLY_SIGN_BY_CLASS = {'etf_strategic': 0.7}
SUPPLY_SIGN_BY_ASSET = {'COPPER': 0.3, 'SILVER': 0.2}
HHI_NEUTRAL = 0.25          # seuil « marche concentre » de SUPER_CYCLE_DETECTION

# Actifs pour lesquels le sentiment de presse se lit directement
NEWS_CLASSES = {'equity_index', 'stock', 'strategic_stock', 'etf_sector', 'crypto'}
NEWS_MIN_ARTICLES = 3

# Echelle du momentum journalier (variation qui donne une contribution pleine), en %
MOMENTUM_SCALE = {'forex': 1.0, 'forex_index': 1.0, 'crypto': 6.0}
MOMENTUM_SCALE_DEFAULT = 2.5

# Indicateurs de stress lus en ecart a leur moyenne propre
STRESS_SIGNALS = ('regime', 'refuge', 'carry', 'cascade', 'bonds', 'oracle')
FRAGILITY_SIGNALS = ('bed', 'breadth', 'concentration')
EQUITY_CLASSES = {'equity_index', 'stock', 'strategic_stock', 'etf_sector'}


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _sensitivity(asset_id: str, cls: str, by_asset: dict, by_class: dict) -> float:
    if asset_id in by_asset:
        return by_asset[asset_id]
    return by_class.get(cls, 0.0)


def _z_contrib(z: Optional[float]) -> Optional[float]:
    return None if z is None else _clip(z / Z_SCALE)


def _mean(values) -> Optional[float]:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


# ── Contributions ──────────────────────────────────────────────────────────

def technical_reading(ta: Optional[dict]) -> Optional[float]:
    """Lecture directionnelle de ta:summary pour un actif (-1 a +1).

    Une tendance laterale ne compte pour 0 que mesuree (cours pris entre deux lignes contraires) : une tendance non
    mesurable, ou le silence d'une serie sans ligne de tendance, ne donne rien (Flask/modules/archive/technical.py)."""
    if not isinstance(ta, dict) or not ta:
        return None
    parts = []
    trend = ta.get('trend_direction')
    if trend in ('up', 'down'):
        parts.append(0.5 if trend == 'up' else -0.5)
    elif trend == 'sideways' and ta.get('trend_status') == 'measured':
        parts.append(0.0)
    tri = ta.get('triangle') or {}
    if tri.get('detected') and tri.get('breakout_bias') in ('up', 'down'):
        prob = float(tri.get('breakout_probability') or 0)
        prob = prob / 100.0 if prob > 1 else prob
        parts.append((0.5 if tri['breakout_bias'] == 'up' else -0.5) * prob)
    candle = ta.get('candlestick') or {}
    bull, bear = int(candle.get('bullish_count') or 0), int(candle.get('bearish_count') or 0)
    if bull + bear:
        parts.append(0.3 * (bull - bear) / (bull + bear))
    if not parts:
        return None
    return _clip(sum(parts))


def compute_contributions(asset_id: str, cfg: dict, inputs: dict) -> List[dict]:
    """Contributions signees de l'actif, chacune dans [-1, 1].

    inputs (voir gather_inputs) :
      ta, change_pct, news            lectures propres a l'actif
      z                               {signal: z} ecarts a la moyenne (None en echauffement)
      geo_z                           z de la composante geopolitique propre a l'actif
      scenarios                       {scenario: {'z': z, 'ignorance': x, 'coverage': c (S3b, None = 1)}}
      icr_tension, lsi_score,
      real_rate_10y, supply_hhi       niveaux structurels
    Une contribution n'est retenue que si la donnee existe ET que l'actif y est sensible.
    """
    cls = cfg.get('class', '')
    out = []

    def add(key, layer, value, label, detail=None):
        if value is None:
            return
        out.append({'key': key, 'layer': layer, 'value': round(_clip(value), 4),
                    'weight': CONTRIBUTION_WEIGHTS[layer][key], 'label': label,
                    'detail': detail})

    # ── Tactique ─────────────────────────────────────────────────────
    add('technical', 'tactical', technical_reading(inputs.get('ta')),
        'Analyse technique (tendance, triangles, chandeliers)')
    rhythm = inputs.get('rhythm')
    chg = inputs.get('change_pct')
    if rhythm is None:
        # Sans base d'inertie publiee (tache en echec) : momentum journalier de la v2.1, evaluation marquee degradee
        if chg is not None:
            scale = MOMENTUM_SCALE.get(cls, MOMENTUM_SCALE_DEFAULT)
            add('momentum', 'tactical', chg / scale, 'Variation du jour', f'{chg:+.2f} %')
    elif rhythm.get('ret') is not None and rhythm.get('sigma') and rhythm.get('h'):
        # v2.2 : rendement sur l'horizon propre de l'actif, en ecarts-types de ce meme horizon (σ·√h). Un actif sans
        # persistance mesurable n'a pas de momentum (rhythm['ret'] absent).
        zr = rhythm['ret'] / (rhythm['sigma'] * math.sqrt(rhythm['h']))
        # v2.3 (B1) : une persistance non significative compte, reduite par sa confiance min(1, t/2)
        conf = rhythm.get('confidence')
        conf = 1.0 if conf is None else max(0.0, min(1.0, float(conf)))
        add('momentum', 'tactical', conf * zr / Z_SCALE, f"Momentum sur {rhythm['h']} seance(s) (horizon propre)",
            f"{rhythm['ret'] * 100:+.2f} %, z={zr:+.2f}, confiance {conf:.2f}")
    # Ton de presse (decision de l'auteur du 31/10/2026) : ecart du ton de l'actif a celui de l'actualite, puis a sa
    # propre histoire, en ecarts-types (signal_aggregator._press_tone). Absent en echauffement. Avant : 2 x le sentiment
    # moyen brut, negatif par nature dans une presse geopolitique (biais vendeur commun aux deux moteurs)
    news = inputs.get('news') or {}
    if cls in NEWS_CLASSES and news.get('total', 0) >= NEWS_MIN_ARTICLES and news.get('tone_z') is not None:
        rel = news.get('relative_sentiment')
        add('news', 'tactical', _z_contrib(news['tone_z']),
            "Ton de la presse (ecart a l'actualite, puis a son histoire propre ; RSS, 3 jours)",
            f"{news['total']} articles, ecart a l'actualite {rel:+.3f}, z={news['tone_z']:+.2f}"
            if rel is not None else f"{news['total']} articles, z={news['tone_z']:+.2f}")

    # ── Strategique ──────────────────────────────────────────────────
    z = inputs.get('z') or {}
    beta = _sensitivity(asset_id, cls, RISK_OFF_BETA_BY_ASSET, RISK_OFF_BETA_BY_CLASS)
    stress = _mean(z.get(name) for name in STRESS_SIGNALS)
    if beta and stress is not None:
        add('risk_regime', 'strategic', beta * _z_contrib(stress),
            'Regime de risque (Quant-Lab + Oracle)', f'stress z={stress:+.2f}, beta={beta:+.1f}')

    scen = inputs.get('scenarios') or {}
    num = den = ign = 0.0
    used = []
    for sid, weights in SCENARIO_ASSET_DIRECTION.items():
        w = weights.get(asset_id)
        info = scen.get(sid) or {}
        if not w or info.get('z') is None:
            continue
        ignorance_s = _clip(float(info.get('ignorance') or 0.0), 0.0, 1.0)
        # S3b : un scenario dont une partie des sources de preuve manque est affaibli d'autant (couverture), en plus de
        # son ignorance ; un resume anterieur a S3b ne publie pas de couverture (1)
        cov = info.get('coverage')
        cov = 1.0 if cov is None else _clip(float(cov), 0.0, 1.0)
        known = (1.0 - ignorance_s) * cov
        esc = _z_contrib(info['z']) * known
        num += w * esc
        den += abs(w)
        ign += abs(w) * (1.0 - known)
        used.append(f'{sid} z={info["z"]:+.2f}' + (f' couv.={cov:.0%}' if cov < 1.0 else ''))
    if den:
        add('game_theory', 'strategic', num / den,
            "Theorie des jeux (probabilite d'escalade, signee par actif)", ', '.join(used))
        out[-1]['ignorance'] = round(ign / den, 4)       # ignorance et sources manquantes (taille des positions, B-1)

    geo_sign = _sensitivity(asset_id, cls, GEO_EXPOSURE_SIGN_BY_ASSET, GEO_EXPOSURE_SIGN_BY_CLASS)
    if geo_sign and inputs.get('geo_z') is not None:
        add('geo_exposure', 'strategic', geo_sign * _z_contrib(inputs['geo_z']),
            "Conflits, sanctions et instabilite des pays d'exposition",
            f"z={inputs['geo_z']:+.2f}")

    if cls in EQUITY_CLASSES:
        frag = _mean(z.get(name) for name in FRAGILITY_SIGNALS)
        if frag is not None:
            add('equity_fragility', 'strategic', (1.0 if asset_id in VOLATILITY_ASSETS else -1.0) * _z_contrib(frag),
                'Fragilite actions (divergence obligations, largeur, concentration)',
                f'z={frag:+.2f}')

    # ── Structurel : hors de la conviction (v2.5, décision de l'auteur du 03/11/2026) ──
    if STRUCTURAL_LEVELS_IN_CONVICTION:
        out += structural_levels(asset_id, cfg, inputs)

    # ── OMEGA (v2.2) : hors des trois couches, poids propre dans la conviction ──
    om = inputs.get('omega') or {}
    if om.get('status') in OMEGA_COUNTED and om.get('value') is not None:
        detail = OMEGA_STATUS_LABELS[om['status']]
        if om['status'] == 'directed':
            detail = f"force {om.get('score', 0):+.2f}, coherence {om.get('coherence') or 0:.2f}, couche {om.get('layer')}"
            if om.get('kind'):
                detail += f" ; source principale : {om['kind']}"
        out.append({'key': 'omega', 'layer': 'omega', 'value': round(_clip(om['value']), 4), 'weight': OMEGA_WEIGHT,
                    'label': "Appreciation OMEGA (moteur d'intelligence)", 'detail': detail})
        if 'ignorance' in om:
            out[-1]['ignorance'] = om['ignorance']

    return out


def structural_levels(asset_id: str, cfg: dict, inputs: dict) -> List[dict]:
    """Lectures structurelles de l'actif, publiées à titre d'observation : elles n'entrent pas dans la conviction tant que
    STRUCTURAL_LEVELS_IN_CONVICTION est faux (v2.5).

    Ce sont des niveaux lus contre des neutres fixes (taux réel TIPS 10 ans contre 1,25 %, ICR et LSI contre 50, HHI
    contre 0,25), qui ne sont pas des mesures. Rejeu de la période du v2.3 (audit, addendum 72) : le taux réel, à 2,63 %,
    donnait −1 à l'or à chaque scan pendant dix jours (−0,5 aux cryptos, +0,5 au dollar) ; ces niveaux, connus du marché,
    donnaient à chaque actif une poussée de signe constant. Décision de l'auteur : retrait immédiat (b), puis retour en
    écart à leur propre histoire (a)."""
    cls = cfg.get('class', '')
    out = []

    def add(key, value, label, detail):
        if value is None:
            return
        out.append({'key': key, 'layer': 'structural', 'value': round(_clip(value), 4),
                    'weight': CONTRIBUTION_WEIGHTS['structural'][key], 'label': label, 'detail': detail})

    rr_sign = _sensitivity(asset_id, cls, REAL_RATES_SIGN_BY_ASSET, REAL_RATES_SIGN_BY_CLASS)
    rr = inputs.get('real_rate_10y')
    if rr_sign and rr is not None:
        add('real_rates', rr_sign * _clip((REAL_RATE_NEUTRAL - rr) / REAL_RATE_NEUTRAL),
            'Taux reels (TIPS 10 ans)', f'{rr:.2f} %')

    infl_sign = _sensitivity(asset_id, cls, INFLATION_SIGN_BY_ASSET, INFLATION_SIGN_BY_CLASS)
    if infl_sign and inputs.get('icr_tension') is not None:
        add('real_cost', infl_sign * (inputs['icr_tension'] - 50.0) / 50.0,
            'Cout reel des biens essentiels (ICR)', f"tension {inputs['icr_tension']:.0f}")
    if infl_sign and inputs.get('lsi_score') is not None:
        add('logistics', infl_sign * (inputs['lsi_score'] - 50.0) / 50.0,
            'Stress logistique (LSI)', f"score {inputs['lsi_score']:.0f}")

    sup_sign = _sensitivity(asset_id, cls, SUPPLY_SIGN_BY_ASSET, SUPPLY_SIGN_BY_CLASS)
    hhi = inputs.get('supply_hhi')
    if sup_sign and hhi is not None:
        add('supply_concentration', sup_sign * _clip((hhi - HHI_NEUTRAL) / HHI_NEUTRAL),
            'Concentration des approvisionnements (HHI)', f'HHI {hhi:.2f}')
    return out


def omega_value(entry) -> dict:
    """Appreciation OMEGA d'un actif (forme compacte [sens, force, coherence, couche, nature]) -> entree du moteur.

    Un sens net donne la force signee, plafonnee a 1 (une appreciation de force 1 ou plus compte pleinement) ;
    aucun sens net donne 0 : OMEGA a regarde l'actif et n'y voit pas de direction."""
    if not isinstance(entry, (list, tuple)) or len(entry) < 2:
        return {'status': 'uncovered', 'value': None}
    direction = entry[0]
    try:
        score = float(entry[1] or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    coherence = entry[2] if len(entry) > 2 else None
    layer = entry[3] if len(entry) > 3 else None
    kind = entry[4] if len(entry) > 4 else None
    if direction not in ('up', 'down'):
        out = {'status': 'neutral', 'value': 0.0, 'score': score, 'coherence': coherence, 'layer': layer, 'kind': kind}
    else:
        sign = 1.0 if direction == 'up' else -1.0
        out = {'status': 'directed', 'value': sign * min(1.0, abs(score)), 'score': score, 'coherence': coherence,
               'layer': layer, 'kind': kind}
    if len(entry) > 5:
        # Ignorance d'OMEGA (addendum 100) ; None : aucune exposition, rien d'inconnu (un vrai zéro). Une forme à cinq
        # éléments (archives antérieures à la bascule) n'a pas la clé : la lecture d'OMEGA y reste connue (ancienne règle)
        out['ignorance'] = 0.0 if entry[5] is None else _clip(float(entry[5]), 0.0, 1.0)
    return out


# ── Conviction ─────────────────────────────────────────────────────────────

def _omega_contribution(contributions: List[dict]) -> Optional[dict]:
    return next((c for c in contributions if c['layer'] == 'omega'), None)


def conviction(contributions: List[dict], omega_status: Optional[str] = None) -> dict:
    """Couches (moyennes ponderees des contributions renseignees), tables 30/40/30 et conviction.

    Avec une appreciation OMEGA comptee : conviction = (1 - OMEGA_WEIGHT) x tables + OMEGA_WEIGHT x OMEGA.
    Sans elle, la conviction est celle des tables, et 'degraded' le dit (omega_status : voir OMEGA_STATUS_LABELS)."""
    layers = {}
    for layer in LAYER_WEIGHTS:
        items = [c for c in contributions if c['layer'] == layer]
        w = sum(c['weight'] for c in items)
        layers[layer] = round(sum(c['value'] * c['weight'] for c in items) / w, 4) if w else None
    avail = {l: v for l, v in layers.items() if v is not None}
    lw = sum(LAYER_WEIGHTS[l] for l in avail)
    tables = sum(LAYER_WEIGHTS[l] * v for l, v in avail.items()) / lw if lw else 0.0
    intensity = sum(LAYER_WEIGHTS[l] * abs(v) for l, v in avail.items()) / lw if lw else 0.0
    om = _omega_contribution(contributions)
    if om is not None:
        conv = (1.0 - OMEGA_WEIGHT) * tables + OMEGA_WEIGHT * om['value']
        intensity = (1.0 - OMEGA_WEIGHT) * intensity + OMEGA_WEIGHT * abs(om['value'])
    else:
        conv = tables
    status = omega_status or ('directed' if om is not None and om['value'] else 'neutral' if om is not None else 'absent')
    return {
        'layers': layers,
        'layers_available': len(avail),
        'conviction': round(conv, 4),
        'intensity': round(intensity, 4),
        'tables': round(tables, 4),
        'omega': None if om is None else om['value'],
        'omega_status': status,
        'degraded': ['omega'] if om is None else [],
    }


def _effective_share(c: dict, contributions: List[dict], layers_available: dict) -> float:
    """Poids effectif d'une contribution dans la conviction (0 a 1)."""
    om = _omega_contribution(contributions)
    if c['layer'] == 'omega':
        return OMEGA_WEIGHT
    in_layer = sum(x['weight'] for x in contributions if x['layer'] == c['layer'])
    lw = sum(LAYER_WEIGHTS[l] for l in layers_available)
    if not in_layer or not lw:
        return 0.0
    share = (LAYER_WEIGHTS[c['layer']] / lw) * (c['weight'] / in_layer)
    return share * (1.0 - OMEGA_WEIGHT) if om is not None else share


def strongest_counter(contributions: List[dict], direction: int, layers: dict) -> Optional[dict]:
    """Contre-argument le plus fort : contribution de sens oppose au pari envisage."""
    avail = {l for l, v in layers.items() if v is not None}
    best = None
    for c in contributions:
        if c['value'] * direction >= 0:
            continue
        share = _effective_share(c, contributions, avail)
        cand = dict(c, share=round(share, 4))
        if best is None or abs(c['value']) * share > abs(best['value']) * best['share']:
            best = cand
    return best


def decide(conv: dict, contributions: List[dict], position_side: int = 0,
           coherence: Optional[float] = None, act: Optional[float] = None) -> dict:
    """Decision du moteur v2.

    position_side : +1 position acheteuse ouverte, -1 vendeuse, 0 aucune.
    L'algorithme connait les positions (pour sortir et ne pas empiler) ;
    le LLM, lui, ne les connait pas (methodologie §5.7).
    coherence : coherence interne de l'organisation sur l'actif (v2.2) ; sous le seuil, aucun pari ne s'ouvre.
    act : seuil d'action a la place de V2_THRESHOLDS['act'] (etude des seuils en rejeu, threshold_study.py) ; la
    production ne le passe jamais.

    Une appreciation OMEGA de sens oppose au-dela du seuil des couches rend la situation conflictuelle, comme une
    couche : le LLM arbitre (v2.2). Ce n'est pas un veto.

    Retourne {action, path, reason, stratum, confidence, counter}.
      path    : 'algo' (decide seul) ou 'needs_llm' (conflit a arbitrer)
      stratum : 'A' direction nette, 'B' conflit, 'C' signaux faibles
    """
    t = V2_THRESHOLDS
    act = t['act'] if act is None else act
    c = conv['conviction']
    layers = dict(conv['layers'])
    if conv.get('omega') is not None:
        layers['omega'] = conv['omega']
    direction = 1 if c > 0 else -1 if c < 0 else 0

    def out(action, path, reason, stratum, counter=None):
        if action in ('BUY', 'SELL'):
            confidence = 0.5 + min(abs(c), 0.9) / 2
        else:
            confidence = 0.5 + min(conv['intensity'], 0.9) / 4
        return {'action': action, 'path': path, 'reason': reason, 'stratum': stratum,
                'confidence': round(confidence, 3), 'counter': counter}

    if conv['layers_available'] < t['min_layers']:
        return out('HOLD', 'algo', 'insufficient_layers', 'C')

    opposing = [l for l, v in layers.items()
                if v is not None and direction and v * direction < 0 and abs(v) >= t['opposing_layer']]
    clear = abs(c) >= act and not opposing
    conflict = not clear and conv['intensity'] >= t['conflict_intensity']
    stratum = 'A' if clear else 'B' if conflict else 'C'

    # Positions ouvertes : sortir sur retournement, ne jamais empiler
    if position_side:
        if position_side * c < 0 and abs(c) >= t['exit']:
            return out('SELL' if position_side > 0 else 'BUY', 'algo', 'signal_reversal', stratum)
        return out('HOLD', 'algo', 'position_held', stratum)

    if clear:
        counter = strongest_counter(contributions, direction, conv['layers'])
        if counter and abs(counter['value']) >= t['refute'] and counter['share'] >= t['refute_share']:
            return out('WATCH', 'algo', 'refuted', stratum, counter)
        if coherence is not None and coherence < t['coherence']:
            return out('WATCH', 'algo', 'low_coherence', stratum, counter)
        return out('BUY' if direction > 0 else 'SELL', 'algo', 'clear_direction', stratum, counter)
    if conflict:
        # Le LLM ne peut confirmer que le sens de la conviction, au-dela du seuil d'action
        # (arbiter_v2.allowed_bet) : en dessous, il ne pourrait repondre que WATCH.
        if abs(c) < act:
            return out('WATCH', 'algo', 'conflict_below_threshold', stratum)
        return out('WATCH', 'needs_llm', 'conflicting_layers', stratum)
    return out('HOLD', 'algo', 'weak_signals', stratum)


def size_scale(conv_value: float) -> float:
    """Modulation de la taille par la conviction : 0,5 au seuil d'action, 1 a conviction maximale."""
    t = V2_THRESHOLDS['act']
    return round(0.5 + 0.5 * _clip((abs(conv_value) - t) / (1.0 - t), 0.0, 1.0), 4)


def ignorance(conv: dict, contributions: List[dict]) -> float:
    """Part de la conviction prevue qui repose sur de l'inconnu (0 a 1), pour la taille des positions (audit B-1).

    Les tables comptent pour 1 - OMEGA_WEIGHT, OMEGA pour OMEGA_WEIGHT. Dans les tables, une couche absente est inconnue
    pour tout son poids ; dans la couche strategique, la theorie des jeux l'est a hauteur de l'ignorance de ses scenarios
    (Dempster-Shafer), au prorata de sa part dans la couche. OMEGA degrade (absent, perime, muet sur l'actif) est inconnu
    pour tout son poids ; une lecture d'OMEGA (sens net ou neutre) l'est a hauteur de sa propre ignorance, la part de son
    exposition sans sens (decision de l'auteur du 08/11/2026, addendum 100 : avant, un OMEGA neutre ignorant a 99 % sur
    les materiaux d'un indice pesait comme une certitude de calme). Une lecture archivee sans ignorance reste connue."""
    layers = conv.get('layers') or {}
    tables = sum(LAYER_WEIGHTS[l] for l in LAYER_WEIGHTS if layers.get(l) is None)
    gt = next((c for c in contributions if c['key'] == 'game_theory'), None)
    if gt is not None and layers.get('strategic') is not None:
        in_layer = sum(c['weight'] for c in contributions if c['layer'] == 'strategic')
        if in_layer:
            tables += LAYER_WEIGHTS['strategic'] * (gt['weight'] / in_layer) * float(gt.get('ignorance') or 0.0)
    om = _omega_contribution(contributions)
    if om is None:
        omega_unknown = 1.0
    elif 'ignorance' in om:
        omega_unknown = om['ignorance']
    else:
        omega_unknown = 0.0         # lecture archivee avant la bascule (forme a cinq elements) : l'ancienne regle
    return round(_clip((1.0 - OMEGA_WEIGHT) * tables + OMEGA_WEIGHT * omega_unknown, 0.0, 1.0), 4)


def knowledge_scale(conv: dict, contributions: List[dict]) -> float:
    """Modulation de la taille par ce qui est connu : 1 - ignorance."""
    return round(1.0 - ignorance(conv, contributions), 4)


def evidence_table(contributions: List[dict], conv: dict) -> str:
    """Tableau texte des contributions signees, pour le LLM et le journal."""
    om = _omega_contribution(contributions)
    share = f'{(1.0 - OMEGA_WEIGHT) * 100:.0f} % de la conviction' if om is not None else 'toute la conviction'
    names = {'tactical': 'TACTIQUE (30 %)', 'strategic': 'STRATEGIQUE (40 %)',
             'structural': 'STRUCTURELLE (30 %)'}
    lines = [f"TABLES DU MOTEUR ({share}) : {conv.get('tables', conv['conviction']):+.2f}"]
    for layer in LAYER_WEIGHTS:
        v = conv['layers'].get(layer)
        lines.append(f"{names[layer]} : {'n/d' if v is None else f'{v:+.2f}'}")
        for c in sorted((x for x in contributions if x['layer'] == layer),
                        key=lambda x: -abs(x['value'])):
            lines.append(f"  {c['value']:+.2f}  {c['label']}" + (f" [{c['detail']}]" if c.get('detail') else ''))
    status = conv.get('omega_status')
    if om is not None:
        lines.append(f"OMEGA ({OMEGA_WEIGHT * 100:.0f} %) : {om['value']:+.2f}" + (f" [{om['detail']}]" if om.get('detail') else ''))
    else:
        lines.append(f"OMEGA : n/d ({OMEGA_STATUS_LABELS.get(status, 'absent')} ; evaluation degradee)")
    if conv.get('raw') is not None:
        lines.append(f"CONVICTION (lissee au rythme de l'actif) : {conv['conviction']:+.2f}  "
                     f"(instantanee {conv['raw']:+.2f}, intensite {conv['intensity']:.2f})")
    else:
        lines.append(f"CONVICTION : {conv['conviction']:+.2f}  (intensite {conv['intensity']:.2f})")
    return '\n'.join(lines)


def scenario_group(asset_id: str) -> Optional[str]:
    """Scenario dont l'actif depend le plus (plafond d'exposition par scenario)."""
    best, best_w = None, 0.0
    for sid, weights in SCENARIO_ASSET_DIRECTION.items():
        w = abs(weights.get(asset_id, 0.0))
        if w > best_w:
            best, best_w = sid, w
    return best if best_w >= 1.0 else None
