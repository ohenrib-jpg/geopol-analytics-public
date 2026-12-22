"""
Economic Coupling Index for Game Theory
========================================
Measures economic interdependence between actors as a game modifier.

Core insight (historical pattern):
- High coupling → high cost of escalation → deters aggressive strategies
- Progressive decoupling → signals escalation intent
- Sector sequence: tech/military → energy/metals → health/agriculture → total
- When basic-needs sectors are sanctioned, it signals maximum determination

Two complementary signals:
1. TRADE COUPLING: bilateral trade volumes by sector (COMTRADE)
2. CAPITAL CONFIDENCE: FDI flows + safe-haven shifts (markets)

Both feed into payoff modifiers for the game theory solver.

Vérité des données (vérification du 12/12/2026) : le couplage n'est calculé que sur un commerce bilatéral mesuré
(cache `comtrade:bilateral:{A}:{B}`, écrit chaque semaine par `bilateral_trade.py` : niveau = dépendance mutuelle,
secteurs = année récente contre année de pic). Sans mesure, le couplage est absent, publié comme tel, et n'ajoute aucun
modificateur aux gains. Avant, une table de couplages écrits en dur, ni sourcés ni datés (États-Unis–Chine 0,75 ;
paire inconnue « couplage modéré » 0,5), tenait lieu de mesure et modifiait les matrices de quatre scénarios, faute
d'écrivain de ce cache. De même, la fuite des capitaux ne compte que les valeurs refuges dont la variation est mesurée.
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from datetime import datetime


# ─────────────────────────────────────────────────────────────────────────
# SECTOR ESCALATION LADDER
# ─────────────────────────────────────────────────────────────────────────

# Ordered by escalation severity (lower = first sanctioned, higher = extreme)
SECTOR_ESCALATION = {
    'military': {
        'level': 1, 'weight': 0.5,
        'hs_codes_prefix': ['93', '87'],  # arms, military vehicles
        'description': 'Military/defense equipment',
    },
    'dual_use_tech': {
        'level': 2, 'weight': 0.7,
        'hs_codes_prefix': ['84', '85', '90'],  # machinery, electronics, instruments
        'description': 'Dual-use technology, semiconductors',
    },
    'energy': {
        'level': 3, 'weight': 1.0,
        'hs_codes_prefix': ['27'],  # mineral fuels, oil, gas
        'description': 'Energy (oil, gas, coal, uranium)',
    },
    'strategic_metals': {
        'level': 4, 'weight': 1.2,
        'hs_codes_prefix': ['26', '28', '71', '72', '74', '75', '76', '81'],
        'description': 'Strategic metals and minerals (titanium, rare earths)',
    },
    'chemicals_fertilizers': {
        'level': 5, 'weight': 1.5,
        'hs_codes_prefix': ['31', '38'],  # fertilizers, chemicals
        'description': 'Chemicals and fertilizers (agriculture inputs)',
    },
    'agriculture': {
        'level': 6, 'weight': 1.8,
        'hs_codes_prefix': ['10', '11', '12', '15'],  # cereals, flour, seeds, fats
        'description': 'Agriculture and food commodities',
    },
    'health': {
        'level': 7, 'weight': 2.0,
        'hs_codes_prefix': ['30'],  # pharmaceuticals
        'description': 'Health and pharmaceuticals (basic needs)',
    },
}

# Escalation interpretation thresholds
DECOUPLING_THRESHOLDS = {
    'normal': 0.0,           # no significant decoupling
    'mild_tension': -0.15,   # 15% trade decline = early signal
    'sanctions_active': -0.30,  # 30% decline = active sanctions
    'severe': -0.50,         # 50% decline = severe decoupling
    'near_total': -0.75,     # 75% decline = near-total break
    'total_break': -0.90,    # 90%+ = complete rupture
}

# KEY INSIGHT: sanctions are ASYMMETRIC
# The EMITTER (sanctioned country) usually REDIRECTS flows, not loses them
# The RECEIVER (sanctioning country) suffers the real shortage
# Exception: when production CAPACITY is destroyed (strikes, sabotage)
#
# Trade flow redirection = adaptation signal (not escalation)
# Trade flow reduction (capacity loss) = true vulnerability signal
# Basic needs embargo on civilians = "guerre sale" (extreme signal)
FLOW_DYNAMICS = {
    'redirection': {
        'description': 'Emitter redirects to alternative buyers (Russia→India→EU)',
        'emitter_cost': 0.1,    # minimal — just logistics friction
        'receiver_cost': 0.7,   # high — pays more, less supply security
        'signal_type': 'adaptation',
    },
    'capacity_loss': {
        'description': 'Production capacity destroyed (strikes on refineries)',
        'emitter_cost': 0.9,    # severe — cannot produce regardless of buyer
        'receiver_cost': 0.5,   # moderate — global market tightens
        'signal_type': 'vulnerability',
    },
    'civilian_embargo': {
        'description': 'Basic needs cut to expose civilian populations (guerre sale)',
        'emitter_cost': 0.3,    # moderate — loses soft power, potential ICC
        'receiver_cost': 1.0,   # extreme — famine, health crisis
        'signal_type': 'guerre_sale',
    },
}

# Safe haven assets (capital flight indicators)
SAFE_HAVENS = {
    'gold': {'ticker': 'GC=F', 'weight': 1.0},
    'usd_index': {'ticker': 'DX-Y.NYB', 'weight': 0.8},
    'us_bonds': {'ticker': '^TNX', 'weight': 0.7},  # inverse: yield down = flight to bonds
    'swiss_franc': {'ticker': 'CHF=X', 'weight': 0.6},
    'bitcoin': {'ticker': 'BTC-USD', 'weight': 0.3},  # partial safe haven
}


@dataclass
class CouplingResult:
    """Result of economic coupling analysis between two actors."""
    actor_a: str
    actor_b: str
    coupling_index: Optional[float]           # [0, 1]: 0=decoupled, 1=fully interdependent; None = not measured
    decoupling_trend: Optional[float]         # rate of change (negative = decoupling); None = not measured
    sector_breakdown: Dict[str, float]        # per-sector coupling (measured sectors only)
    escalation_level: Optional[int]           # 0-7 based on highest sanctioned sector
    basic_needs_affected: Optional[bool]      # True if health/agriculture hit
    capital_flight_score: Optional[float]     # [0, 1]: safe-haven flow intensity; None = no measured move
    game_modifier: Optional[float]            # payoff modifier for game theory; None = no modifier applied
    interpretation: str
    signals: List[str]
    timestamp: str = ''
    status: str = 'measured'                  # 'measured' or 'absent' (no bilateral trade measured)
    source: Optional[str] = None


class EconomicCouplingEngine:
    """
    Computes economic interdependence between geopolitical actors.

    Feeds into game theory as:
    - High coupling → escalation cost HIGH → reduces aggressive payoffs
    - Low coupling → escalation cost LOW → aggressive strategies cheaper
    - Decoupling TREND → signal of escalation intent
    - Basic-needs sector hit → signal of "point of no return"

    Usage:
        engine = EconomicCouplingEngine()

        # From cached trade data
        result = engine.compute_coupling('IR', 'US', trade_data, market_data)

        # Game modifier
        modifier = result.game_modifier  # add to payoff matrix
    """

    def __init__(self):
        self._redis_get = None
        try:
            from Flask.utils.redis_cache import redis_get
            self._redis_get = redis_get
        except ImportError:
            pass

    def compute_coupling(self, actor_a: str, actor_b: str,
                         trade_data: Optional[Dict] = None,
                         market_data: Optional[Dict] = None) -> CouplingResult:
        """
        Compute bilateral economic coupling index.

        Args:
            actor_a, actor_b: ISO-2 country codes
            trade_data: bilateral trade volumes (from COMTRADE cache or direct)
                Format: {'total_current': X, 'total_baseline': Y,
                         'sectors': {'energy': {'current': X, 'baseline': Y}, ...}}
            market_data: market signals (safe havens, VIX)
        """
        if trade_data is None:
            trade_data = self._fetch_trade_data(actor_a, actor_b)
        if market_data is None:
            market_data = self._fetch_market_data()
        capital_flight = self._compute_capital_flight(market_data)

        measured = (trade_data or {}).get('coupling_index')
        if isinstance(measured, bool) or not isinstance(measured, (int, float)):
            # Couplage non mesuré : aucun modificateur (jamais une constante). La raison vient de la collecte
            # (pays qui ne déclare pas, échec COMTRADE) ou de l'absence du cache.
            why = (trade_data or {}).get('reason') or "aucune serie COMTRADE bilaterale en cache"
            return CouplingResult(
                actor_a=actor_a, actor_b=actor_b, coupling_index=None, decoupling_trend=None,
                sector_breakdown={}, escalation_level=None, basic_needs_affected=None,
                capital_flight_score=capital_flight, game_modifier=None,
                interpretation=(f"Commerce bilateral {actor_a}-{actor_b} non mesure ({why}) : pas de couplage "
                                f"publie, aucun modificateur de gains."),
                signals=[], timestamp=datetime.utcnow().isoformat(), status='absent',
                source='comtrade:bilateral',
            )

        # 1. Overall coupling index : dépendance mutuelle mesurée (bilateral_trade.py), dans [0, 1]
        coupling_index = min(1.0, max(0.0, float(measured)))

        # 2. Sector breakdown and escalation level detection
        sectors = trade_data.get('sectors', {})
        sector_coupling = {}
        max_escalation_level = 0
        basic_needs = False
        signals = []

        for sector_name, sector_info in SECTOR_ESCALATION.items():
            sector_data = sectors.get(sector_name, {})
            s_current = sector_data.get('current', 0)
            s_baseline = sector_data.get('baseline', 0)

            if s_baseline > 0:
                ratio = s_current / s_baseline
                sector_coupling[sector_name] = round(ratio, 3)

                # Detect significant decline
                if ratio < 0.5:  # more than 50% decline
                    max_escalation_level = max(max_escalation_level, sector_info['level'])
                    signals.append(
                        f"{sector_name} trade down {(1-ratio)*100:.0f}% "
                        f"(level {sector_info['level']})"
                    )
                    if sector_info['level'] >= 6:
                        basic_needs = True
            else:
                sector_coupling[sector_name] = 0.0

        # 3. Decoupling trend (measured month-on-month change, absent otherwise)
        trend_pct = trade_data.get('trend_pct_month')
        trend = trend_pct / 100 if isinstance(trend_pct, (int, float)) else None

        # 5. Game theory modifier — ASYMMETRIC logic
        #
        # KEY: sanctions hurt the RECEIVER more than the EMITTER
        # The emitter redirects flows (Russia→India→EU triangle)
        # The receiver pays more or faces shortage
        #
        # For game theory: what matters is whether the PAIR can still
        # deter each other through economic interdependence
        #
        # Already decoupled (IR-US) → no economic deterrence → aggression cheaper
        # Highly coupled (US-CN) → mutual destruction → strong deterrence
        # Partially decoupled + redirection (RU-US) → emitter free to act,
        #   receiver lacks leverage
        # Basic needs cut → "guerre sale" signal = beyond normal escalation

        if basic_needs:
            game_modifier = -8.0  # guerre sale = point of no return
            interpretation = (
                f"GUERRE SALE: secteurs vitaux coupes (sante/agriculture). "
                f"Signal de determination absolue. L'emetteur accepte les consequences "
                f"morales/juridiques. Au-dela de l'escalade normale."
            )
        elif max_escalation_level >= 4 and coupling_index < 0.2:
            # Already decoupled + advanced sanctions = no leverage left
            game_modifier = -3.0
            interpretation = (
                f"Decouplage consomme (niveau {max_escalation_level}/7, couplage {coupling_index:.0%}). "
                f"Plus de levier economique = barriere a l'escalade effondree. "
                f"L'emetteur a probablement redirige ses flux vers d'autres marches."
            )
        elif max_escalation_level >= 4:
            game_modifier = coupling_index * 3 - 2.0
            interpretation = (
                f"Decouplage avance (niveau {max_escalation_level}/7) mais couplage residuel "
                f"({coupling_index:.0%}). Escalade couteuse pour le recepteur, "
                f"pas forcement pour l'emetteur (redirection possible)."
            )
        elif coupling_index > 0.7:
            game_modifier = coupling_index * 8  # strong mutual deterrent
            interpretation = (
                f"Fort couplage ({coupling_index:.0%}). "
                f"Interdependance mutuelle = dissuasion forte des deux cotes. "
                f"Rupture couterait cher aux DEUX parties (ex: US-Chine)."
            )
        elif coupling_index > 0.3:
            game_modifier = coupling_index * 4
            interpretation = (
                f"Couplage modere ({coupling_index:.0%}). "
                f"L'emetteur peut rediriger partiellement, "
                f"le recepteur subit un surcoût. Escalade envisageable."
            )
        else:
            game_modifier = 0.5  # near-zero deterrence
            interpretation = (
                f"Faible couplage ({coupling_index:.0%}). "
                f"Peu d'interdependance = pas de levier economique. "
                f"Les sanctions sont deja en place ou n'ont jamais existe."
            )

        # Capital flight amplifies the signal
        if capital_flight is not None and capital_flight > 0.6:
            game_modifier -= 2.0
            signals.append(f"Fuite de capitaux intense ({capital_flight:.0%})")
            interpretation += " Fuite de capitaux detectee."

        return CouplingResult(
            actor_a=actor_a,
            actor_b=actor_b,
            coupling_index=round(coupling_index, 4),
            decoupling_trend=None if trend is None else round(trend, 4),
            sector_breakdown=sector_coupling,
            escalation_level=max_escalation_level,
            basic_needs_affected=basic_needs,
            capital_flight_score=None if capital_flight is None else round(capital_flight, 4),
            game_modifier=round(game_modifier, 2),
            interpretation=interpretation,
            signals=signals,
            timestamp=datetime.utcnow().isoformat(),
            status='measured',
            source=trade_data.get('source', 'comtrade:bilateral'),
        )

    def _compute_capital_flight(self, market_data: Dict) -> Optional[float]:
        """
        Compute capital flight intensity from safe-haven moves.

        High simultaneous moves in gold + USD + bonds = panic flight. Only safe havens whose 5-day change is measured
        count (weights renormalised over them); with none measured, the score is None, never 0 (a calm).
        """
        if not market_data:
            return None

        flight_score = 0.0
        total_weight = 0.0

        for asset, config in SAFE_HAVENS.items():
            entry = market_data.get(config['ticker'])
            change = entry.get('change_pct_5d') if isinstance(entry, dict) else None
            if isinstance(change, bool) or not isinstance(change, (int, float)):
                continue
            weight = config['weight']

            # Positive change in safe havens = flight signal
            if asset == 'us_bonds':
                change = -change  # yield down = price up = flight
            if change > 2:  # >2% move in 5 days = significant
                flight_score += (change / 10) * weight  # normalize to ~[0,1]
            total_weight += weight

        return min(1.0, flight_score / total_weight) if total_weight > 0 else None

    def _fetch_trade_data(self, actor_a: str, actor_b: str) -> Dict:
        """
        Fetch bilateral trade data from the COMTRADE cache. None when it is not measured (no estimate in its place).
        Enrichit avec TIC (Treasury International Capital) si un acteur est US.
        """
        if not self._redis_get:
            return None

        # Try COMTRADE cache
        key = f'comtrade:bilateral:{actor_a}:{actor_b}'
        data = self._redis_get(key)
        if not data or not isinstance(data, dict):
            key_rev = f'comtrade:bilateral:{actor_b}:{actor_a}'
            data = self._redis_get(key_rev)

        if not data or not isinstance(data, dict):
            return None
        data = dict(data)

        # Enrichir avec TIC si un acteur est US
        if 'US' in (actor_a, actor_b):
            try:
                tic_raw = self._redis_get('flux:macro:fred:tic')
                if tic_raw and isinstance(tic_raw, dict) and tic_raw.get('success'):
                    tic_data = tic_raw.get('data', {})
                    holdings = tic_data.get('FDHBFIGN', {}).get('latest_value')
                    net_flows = tic_data.get('BOGZ1FL263061105Q', {}).get('latest_value')
                    if holdings is not None:
                        data['tic_holdings_bn'] = float(holdings)
                    if net_flows is not None:
                        data['tic_net_flows_bn'] = float(net_flows)
                        # Flux nets négatifs = vente de dette US = pression
                        if float(net_flows) < 0:
                            data['tic_pressure'] = 'SELL'
                        else:
                            data['tic_pressure'] = 'BUY'
            except Exception:
                pass

        # Stress de crédit : successeur du TED (DCPF3M − DTB3, daté ; lot 8 de l'audit fonctionnel, 20/12/2026).
        # Avant : TEDRATE, arrêté en 2022, lu sans contrôle d'âge (dernière valeur 0,09). « credit_stress » n'est posé
        # que si les seuils du successeur sont calés ; sinon il reste absent.
        try:
            from Flask.modules.economic.credit_spread import cp_tbill_point, stress_points
            cp = cp_tbill_point(self._redis_get('flux:macro:fred:risk'), datetime.now().date())
            if cp:
                data['cp_tbill_spread'] = cp
                pts = stress_points(cp['value'])
                if pts is not None:
                    data['credit_stress'] = pts > 0
        except Exception:
            pass

        return data

    def _fetch_market_data(self) -> Dict:
        """Fetch market data for safe-haven analysis."""
        if not self._redis_get:
            return {}
        return self._redis_get('market:tickers:latest') or {}

    # ─────────────────────────────────────────────────────────────────
    # GAME THEORY INTEGRATION
    # ─────────────────────────────────────────────────────────────────

    def get_escalation_cost(self, actor_a: str, actor_b: str,
                             capacity_degraded: bool = False) -> Dict:
        """
        Compute ASYMMETRIC escalation cost for both players.

        Key insight (historical pattern):
        - The EMITTER of sanctions usually REDIRECTS flows (Russia→India→EU)
          → Low cost for emitter, HIGH cost for receiver
        - Exception: when production CAPACITY is destroyed (Ukrainian strikes on
          Russian refineries) → then emitter truly suffers
        - Basic needs embargo = "guerre sale" signal = extreme determination

        Args:
            actor_a, actor_b: the two actors
            capacity_degraded: True if actor_a's production capacity is damaged

        Returns:
            Asymmetric cost structure
        """
        result = self.compute_coupling(actor_a, actor_b)
        if result.coupling_index is None:
            # Couplage non mesuré : aucun coût d'escalade chiffré
            return {
                'available': False,
                'reason': result.interpretation,
                'cost_for_a': None, 'cost_for_b': None, 'asymmetry': None, 'deterrence_strength': None,
                'flow_dynamics': None, 'breaking_point_sector': None, 'coupling_index': None,
                'basic_needs_affected': None, 'capital_flight': result.capital_flight_score,
                'capacity_degraded': capacity_degraded, 'has_alternative_buyers': None,
                'interpretation': result.interpretation,
            }

        # Determine flow dynamics
        if result.basic_needs_affected:
            dynamics = FLOW_DYNAMICS['civilian_embargo']
        elif capacity_degraded:
            dynamics = FLOW_DYNAMICS['capacity_loss']
        else:
            dynamics = FLOW_DYNAMICS['redirection']

        # Cost for A (emitter/sanctioned): usually LOW unless capacity lost
        # They redirect to new buyers (India, China, etc.)
        cost_a = result.coupling_index * 10 * dynamics['emitter_cost']

        # Cost for B (receiver/sanctioner): usually HIGH
        # They lose cheap supply, pay more for alternatives
        cost_b = result.coupling_index * 10 * dynamics['receiver_cost']

        # If already decoupled (like US-Iran), costs are minimal
        # The price has already been paid
        if result.coupling_index < 0.1:
            cost_a *= 0.1
            cost_b *= 0.1

        # Third-party redirection reduces emitter cost further
        # (Russia can sell to India/China → almost no loss)
        # But increases GLOBAL price (receiver pays even more)
        has_alternative_buyers = self._check_alternative_buyers(actor_a)
        if has_alternative_buyers and not capacity_degraded:
            cost_a *= 0.3  # emitter barely affected
            cost_b *= 1.3  # receiver pays premium

        asymmetry = cost_a - cost_b  # negative = B suffers more
        deterrence = (cost_a + cost_b) / 2

        breaking_sector = 'none'
        for sector, ratio in sorted(result.sector_breakdown.items(),
                                     key=lambda x: x[1]):
            if ratio < 0.5:
                breaking_sector = sector
                break

        return {
            'available': True,
            'cost_for_a': round(cost_a, 2),
            'cost_for_b': round(cost_b, 2),
            'asymmetry': round(asymmetry, 2),
            'deterrence_strength': round(deterrence, 2),
            'flow_dynamics': dynamics['signal_type'],
            'breaking_point_sector': breaking_sector,
            'coupling_index': result.coupling_index,
            'basic_needs_affected': result.basic_needs_affected,
            'capital_flight': result.capital_flight_score,
            'capacity_degraded': capacity_degraded,
            'has_alternative_buyers': has_alternative_buyers,
            'interpretation': self._interpret_asymmetry(
                actor_a, actor_b, cost_a, cost_b, dynamics, capacity_degraded
            ),
        }

    def _check_alternative_buyers(self, actor: str) -> bool:
        """
        Check if sanctioned actor has viable alternative markets.
        Russia → India/China, Iran → China/India, etc.
        """
        # Known alternative market availability
        ALTERNATIVE_MARKETS = {
            'RU': True,   # India, China, Turkey massively buy redirected Russian goods
            'IR': True,   # China buys Iranian oil despite sanctions
            'VE': False,  # Venezuela lacks logistics for large redirection
            'KP': False,  # North Korea too isolated
            'CU': False,  # Cuba limited options
            'CN': True,   # China has ASEAN, Global South
            'SA': True,   # Saudi can sell to anyone
        }
        return ALTERNATIVE_MARKETS.get(actor, False)

    def _interpret_asymmetry(self, actor_a: str, actor_b: str,
                              cost_a: float, cost_b: float,
                              dynamics: Dict, capacity_degraded: bool) -> str:
        """Generate human-readable interpretation of cost asymmetry."""
        signal = dynamics['signal_type']

        if signal == 'guerre_sale':
            return (
                f"GUERRE SALE: {actor_a} coupe les besoins vitaux. "
                f"Signal de determination extreme. Cout moral pour {actor_a}, "
                f"cout humanitaire pour {actor_b}."
            )
        elif signal == 'vulnerability' or capacity_degraded:
            return (
                f"CAPACITE DEGRADEE: {actor_a} ne peut plus rediriger ses flux. "
                f"Vulnerabilite reelle (cout {actor_a}: {cost_a:.1f}, {actor_b}: {cost_b:.1f})."
            )
        elif cost_b > cost_a * 2:
            return (
                f"ASYMETRIE FORTE: {actor_a} redirige ses flux (cout faible: {cost_a:.1f}), "
                f"mais {actor_b} subit la penurie (cout: {cost_b:.1f}). "
                f"Les sanctions coûtent plus au sanctionneur."
            )
        elif abs(cost_a - cost_b) < 1:
            return (
                f"Couts symetriques ({cost_a:.1f} vs {cost_b:.1f}). "
                f"Interdependance mutuelle = dissuasion equilibree."
            )
        else:
            return (
                f"Cout {actor_a}: {cost_a:.1f}, cout {actor_b}: {cost_b:.1f}. "
                f"Dynamique de {signal}."
            )

    # Domaine du modificateur de couplage (game_modifier), lu sur ses branches : « guerre sale » −8, découplage consommé
    # −3, découplage avancé [−2 ; 1], fort couplage ]5,6 ; 8], modéré ]1,2 ; 2,8], faible 0,5, moins 2 en cas de fuite
    # des capitaux : [−10 ; 8]
    GAME_MODIFIER_RANGE = (-10.0, 8.0)
    CAPITAL_FLIGHT_BONUS = 3.0

    def payoff_modifier_bounds(self, actor_a: str, actor_b: str, n_strategies_a: int, n_strategies_b: int) -> Dict:
        """Modificateur ponctuel (payoff_modifier_matrix) et ses bornes pour le jeu à intervalles (moindre engagement) :
        couplage non mesuré → le modificateur parcourt tout son domaine ; fuite des capitaux non mesurée → le bonus
        défensif vaut entre 0 et 3."""
        import numpy as np

        result = self.compute_coupling(actor_a, actor_b)
        point_a, point_b = self.payoff_modifier_matrix(actor_a, actor_b, n_strategies_a, n_strategies_b)
        shape = (n_strategies_a, n_strategies_b)
        lo_a, hi_a, lo_b, hi_b = (np.zeros(shape) for _ in range(4))
        if result.game_modifier is None:
            low, high = self.GAME_MODIFIER_RANGE
            for i in range(n_strategies_a):
                aggr = i / max(1, n_strategies_a - 1)
                lo_a[i, :] += min(-high * aggr * 0.5, -low * aggr * 0.5)
                hi_a[i, :] += max(-high * aggr * 0.5, -low * aggr * 0.5)
            for j in range(n_strategies_b):
                aggr = j / max(1, n_strategies_b - 1)
                lo_b[:, j] += min(-high * aggr * 0.5, -low * aggr * 0.5)
                hi_b[:, j] += max(-high * aggr * 0.5, -low * aggr * 0.5)
        if result.capital_flight_score is None:
            hi_a[0, :] += self.CAPITAL_FLIGHT_BONUS
            hi_b[:, 0] += self.CAPITAL_FLIGHT_BONUS
        unknown = result.game_modifier is None or result.capital_flight_score is None
        return {'point_a': point_a, 'point_b': point_b, 'lo_a': lo_a, 'hi_a': hi_a, 'lo_b': lo_b, 'hi_b': hi_b,
                'unknown': unknown, 'status': result.status}

    def payoff_modifier_matrix(self, actor_a: str, actor_b: str,
                                n_strategies_a: int,
                                n_strategies_b: int) -> tuple:
        """
        Generate payoff modifier matrices based on economic coupling.

        Aggressive strategies (later indices) get penalized more when
        coupling is high. When coupling is low, penalty is minimal.

        Returns:
            (modifier_A, modifier_B) as numpy arrays
        """
        import numpy as np

        result = self.compute_coupling(actor_a, actor_b)
        if result.game_modifier is None:
            # Couplage non mesuré : aucun modificateur (le jeu garde ses gains nominaux et ceux tirés des données)
            return np.zeros((n_strategies_a, n_strategies_b)), np.zeros((n_strategies_a, n_strategies_b))
        base_mod = result.game_modifier

        # Create gradient: aggressive strategies get more modifier
        # Row player (actor_a): later rows = more aggressive
        mod_a = np.zeros((n_strategies_a, n_strategies_b))
        for i in range(n_strategies_a):
            aggressiveness = i / max(1, n_strategies_a - 1)  # 0 to 1
            # Positive game_modifier = high coupling = penalizes aggression
            mod_a[i, :] = -base_mod * aggressiveness * 0.5

        # Col player (actor_b): later cols = more aggressive
        mod_b = np.zeros((n_strategies_a, n_strategies_b))
        for j in range(n_strategies_b):
            aggressiveness = j / max(1, n_strategies_b - 1)
            mod_b[:, j] = -base_mod * aggressiveness * 0.5

        # Capital flight bonus for defensive strategies (index 0)
        if result.capital_flight_score is not None and result.capital_flight_score > 0.5:
            mod_a[0, :] += 3  # status_quo becomes relatively more attractive
            mod_b[:, 0] += 3

        return mod_a, mod_b
