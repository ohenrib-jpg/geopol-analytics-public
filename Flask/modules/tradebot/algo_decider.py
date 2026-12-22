"""
Trade-Bot P0 — Algo Decider
Prise de decision AUTONOME sans LLM quand les conditions sont claires.

Deux pistes de decision :
  Piste A (algo) : signaux convergent, DS fiable, Nash stable
                   → decision immediate, zero quota LLM
  Piste B (LLM)  : signaux ambigus, forte ignorance DS, deviation Nash
                   → convocation LLM automatique

Le LLM n'est PAS un prerequis a la decision — c'est un recours en cas d'ambiguite.
L'humain supervise mais n'est PAS requis pour decider.
"""

import json
import logging
from datetime import datetime
from typing import Dict, Optional, Tuple

from .config import INERTIA_LAYERS, get_tracked_assets
from .utils import keyword_matcher

logger = logging.getLogger(__name__)


# ── Seuils de decision algorithmique ────────────────────────────────────────
# Quand TOUTES ces conditions sont remplies, on decide sans LLM

ALGO_DECISION_THRESHOLDS = {
    # Ignorance DS maximale acceptable pour decider sans LLM
    # (Pl - Bel) < seuil = on sait assez pour decider
    'max_ds_ignorance': 0.30,

    # Confiance DS minimale (Oracle)
    'min_oracle_confidence': 0.50,

    # Nombre minimum de composantes de tension au-dessus de 60
    # pour confirmer une convergence (sur 7 composantes)
    'min_convergent_components': 3,

    # Ecart-type max entre les composantes (homogeneite des signaux)
    # 7 composantes heterogenes (prix, regime, quant, FNG, media, geo, TA)
    # = dispersion naturelle plus elevee
    'max_component_stddev': 22.0,

    # Delta max acceptable entre le scan courant et le precedent
    # pour eviter les decisions sur des pics ephemeres
    'max_delta_for_stable_decision': 25.0,

    # Nombre max d'acteurs deviant du Nash (> 0.15) pour considerer
    # que l'equilibre est stable
    'max_nash_deviators': 1,

    # Confiance minimale de la recommendation algo
    'min_algo_confidence': 0.55,
}


class AlgoDecision:
    """Resultat d'une decision algorithmique."""

    def __init__(self, action: str, confidence: float, asset_id: str,
                 horizon: str, rationale: str, risk_level: str,
                 decision_path: str, signals_summary: dict,
                 confidence_status: str = 'resolved',
                 watch_reason: str = None,
                 net_assessment: str = None):
        self.action = action              # BUY, SELL, HOLD, WATCH
        self.confidence = confidence      # 0.0-1.0
        self.asset_id = asset_id
        self.horizon = horizon            # court, moyen, long
        self.rationale = rationale
        self.risk_level = risk_level      # low, medium, high, extreme
        self.decision_path = decision_path  # 'algo' ou 'needs_llm'
        self.signals_summary = signals_summary
        self.decided_at = datetime.utcnow().isoformat()
        self.confidence_status = confidence_status
        self.watch_reason = watch_reason
        # Axe 4 : evaluation nette des hypotheses
        # decisive      = hypothese primaire domine clairement
        # ambiguous      = signaux disponibles mais pas de direction claire
        # contradictory  = mecanismes opposes qui s'annulent
        self.net_assessment = net_assessment

    def to_dict(self) -> dict:
        d = {
            'action': self.action,
            'confidence': round(self.confidence, 3),
            'asset': self.asset_id,
            'horizon': self.horizon,
            'rationale': self.rationale,
            'risk_level': self.risk_level,
            'decision_path': self.decision_path,
            'confidence_status': self.confidence_status,
            'net_assessment': self.net_assessment,
            'signals_summary': self.signals_summary,
            'decided_at': self.decided_at,
            'ghost_mode': True,
        }
        if self.watch_reason:
            d['watch_reason'] = self.watch_reason
        return d


def apply_omega_guard(decision: dict, omega: dict) -> dict:
    """Garde-fou de la voie LLM (methodologie §5.7 et §0.3 : les LLM consomment
    l'intelligence, ils ne la produisent pas).

    Le LLM peut confirmer la direction d'OMEGA ou la decliner (HOLD, WATCH), jamais
    l'inverser ni en creer une : sans direction OMEGA, un BUY/SELL devient WATCH ;
    contre la direction OMEGA, il devient HOLD.
    """
    action = str(decision.get('action', '')).upper()
    if action not in ('BUY', 'SELL'):
        return decision
    omega = omega or {}
    omega_dir = omega.get('direction') if omega.get('available') else None
    wanted = 'up' if action == 'BUY' else 'down'
    if omega_dir == wanted:
        return decision
    guarded = dict(decision)
    guarded['llm_action'] = action
    if omega_dir is None:
        guarded.update(action='WATCH', watch_reason='no_omega_direction')
        note = "sans direction OMEGA, pas de position directionnelle"
    else:
        guarded.update(action='HOLD', watch_reason='llm_contradicts_omega')
        note = f"contraire a la direction OMEGA ({omega_dir})"
    guarded['rationale'] = f"[{action} du LLM ecarte : {note}] {decision.get('rationale', '')}"
    return guarded


class AlgoDecider:
    """
    Decide algorithmiquement quand les conditions sont claires.
    Renvoie soit une decision directe, soit un verdict 'needs_llm'.
    """

    def evaluate(self, asset_id: str, scan_data: dict,
                 decision_framework: dict,
                 temporal_dynamics: dict = None,
                 cross_asset: dict = None,
                 db_manager=None) -> AlgoDecision:
        """
        Evalue si une decision algorithmique est possible.

        Args:
            asset_id: identifiant actif
            scan_data: resultat du scan pour cet actif (tension, delta, components)
            decision_framework: section decision_framework du dossier
            temporal_dynamics: dynamique temporelle (acceleration, tendances)
            cross_asset: coherence cross-asset des deltas

        Returns:
            AlgoDecision avec decision_path = 'algo' ou 'needs_llm'
        """
        tension = scan_data.get('tension', 50.0)
        delta = scan_data.get('delta', 0.0)
        components = scan_data.get('components', {})
        layer_id = scan_data.get('layer', 'medium')
        layer = INERTIA_LAYERS.get(layer_id, INERTIA_LAYERS['medium'])

        # ── Etape 1 : Evaluer la clarte des signaux ────────────────────
        clarity = self._assess_signal_clarity(components)

        # ── Etape 2 : Evaluer la certitude DS (Oracle) ─────────────────
        ds_clarity = self._assess_ds_clarity(decision_framework)

        # ── Etape 3 : Evaluer la stabilite Nash (Game Theory) ──────────
        nash_stability = self._assess_nash_stability(
            asset_id, decision_framework
        )

        # ── Etape 4 : Evaluer les chaines causales pertinentes ─────────
        causal_signal = self._assess_causal_chains(
            asset_id, decision_framework, db_manager=db_manager
        )

        # ── Etape 5 : Evaluer l'acceleration temporelle ────────────────
        accel_assessment = self._assess_acceleration(
            temporal_dynamics or {}, cross_asset or {}
        )

        # ── Etape 6 : Direction OMEGA (§5.7 : le sens vient du moteur d'intelligence)
        omega = decision_framework.get('omega_direction') or {}

        # ── Synthese : peut-on decider sans LLM ? ──────────────────────
        signals_summary = {
            'omega_direction': {k: omega.get(k) for k in ('direction', 'score', 'coherence', 'explanation',
                                                          'fragility', 'rendezvous')}
            if omega.get('available') else {'available': False},
            'signal_clarity': clarity,
            'ds_clarity': ds_clarity,
            'nash_stability': nash_stability,
            'causal_signal': causal_signal,
            'acceleration': accel_assessment,
            'tension': tension,
            'delta': delta,
            'layer': layer_id,
        }

        can_decide_algo = self._can_decide_algorithmically(
            clarity, ds_clarity, nash_stability, delta, accel_assessment,
            causal=causal_signal,
        )

        if not can_decide_algo:
            # Axe 2 : categoriser le WATCH selon la raison
            watch_reason = self._classify_watch_reason(
                clarity, ds_clarity, nash_stability, delta, causal_signal
            )
            # Calculer une confidence preliminaire (pas 0.0) pour que le LLM
            # ait un point de depart et que la decision soit exploitable si LLM echoue
            prelim_conf = 0.40
            if clarity.get('clear'):
                prelim_conf += 0.10
            if nash_stability.get('stable', True):
                prelim_conf += 0.05
            if abs(delta) > 3:
                prelim_conf += 0.05  # momentum detecte
            if causal_signal and causal_signal.get('relevant_chains', 0) > 0:
                prelim_conf += 0.05  # chaines causales = signal fort
            prelim_conf = min(prelim_conf, 0.65)

            return AlgoDecision(
                action='WATCH',
                confidence=prelim_conf,
                asset_id=asset_id,
                horizon=layer.get('horizon', 'semaines'),
                rationale=(
                    f'Signaux ambigus (conf prelim {prelim_conf:.0%}) — '
                    f'convocation LLM necessaire (reason: {watch_reason})'
                ),
                risk_level='medium',
                decision_path='needs_llm',
                signals_summary=signals_summary,
                confidence_status='pending_llm',
                watch_reason=watch_reason,
            )

        # ── Decision algorithmique ──────────────────────────────────────
        return self._make_algo_decision(
            asset_id, tension, delta, components,
            clarity, ds_clarity, nash_stability, causal_signal,
            layer, signals_summary, accel_assessment, omega=omega,
        )

    def _assess_signal_clarity(self, components: dict) -> dict:
        """Evalue la convergence des composantes de tension."""
        values = [v for v in components.values() if isinstance(v, (int, float))]
        if not values:
            return {'clear': False, 'reason': 'no_components'}

        mean_val = sum(values) / len(values)

        # Ecart-type
        variance = sum((v - mean_val) ** 2 for v in values) / len(values)
        stddev = variance ** 0.5

        # Combien de composantes au-dessus de 60 (signal fort)
        high_count = sum(1 for v in values if v > 60)
        # Combien en-dessous de 40 (signal calme)
        low_count = sum(1 for v in values if v < 40)

        # Direction dominante
        if high_count >= ALGO_DECISION_THRESHOLDS['min_convergent_components']:
            direction = 'stress'
        elif low_count >= ALGO_DECISION_THRESHOLDS['min_convergent_components']:
            direction = 'calm'
        else:
            direction = 'mixed'

        is_clear = (
            stddev <= ALGO_DECISION_THRESHOLDS['max_component_stddev']
            and direction != 'mixed'
        )

        return {
            'clear': is_clear,
            'direction': direction,
            'stddev': round(stddev, 1),
            'mean': round(mean_val, 1),
            'high_count': high_count,
            'low_count': low_count,
            'total': len(values),
        }

    def _assess_ds_clarity(self, df: dict) -> dict:
        """Evalue la certitude Dempster-Shafer (Oracle)."""
        oracle = df.get('oracle', {})
        if not oracle.get('available'):
            return {'clear': False, 'reason': 'oracle_unavailable'}

        ds = oracle.get('ds_intervals', {})
        tension_ds = ds.get('tension', {})
        stable_ds = ds.get('stable', {})

        bel_t = tension_ds.get('belief', 0)
        pl_t = tension_ds.get('plausibility', 0)
        ign_t = tension_ds.get('ignorance', 1.0)
        bel_s = stable_ds.get('belief', 0)
        ign_s = stable_ds.get('ignorance', 1.0)

        confidence = oracle.get('confidence', 0)
        max_ignorance = max(ign_t, ign_s)

        is_clear = (
            max_ignorance <= ALGO_DECISION_THRESHOLDS['max_ds_ignorance']
            and confidence >= ALGO_DECISION_THRESHOLDS['min_oracle_confidence']
        )

        # Direction DS
        if bel_t > bel_s and bel_t > 0.4:
            ds_direction = 'tension'
        elif bel_s > bel_t and bel_s > 0.4:
            ds_direction = 'stable'
        else:
            ds_direction = 'uncertain'

        return {
            'clear': is_clear,
            'direction': ds_direction,
            'ignorance': round(max_ignorance, 3),
            'confidence': round(confidence, 3),
            'bel_tension': round(bel_t, 3),
            'bel_stable': round(bel_s, 3),
        }

    def _assess_nash_stability(self, asset_id: str, df: dict) -> dict:
        """Evalue la stabilite des equilibres de Nash pour l'actif."""
        gt = df.get('game_theory', {})
        if not gt.get('available'):
            return {'stable': False, 'reason': 'game_theory_unavailable', 'no_data': True}

        total_deviators = 0
        relevant_scenarios = []
        max_escalation = 0.0

        for sid, sdata in gt.get('scenarios', {}).items():
            if not sdata.get('available'):
                continue

            relevance = sdata.get('relevance_to_asset', 'none')
            if relevance == 'none':
                continue

            relevant_scenarios.append(sid)
            deviators = sdata.get('deviating_actors', {})
            total_deviators += len(deviators)

            esc_bel = sdata.get('dempster_shafer', {}).get(
                'escalation_belief', 0
            )
            max_escalation = max(max_escalation, esc_bel)

        is_stable = (
            total_deviators <= ALGO_DECISION_THRESHOLDS['max_nash_deviators']
            and max_escalation < 0.5
        )

        return {
            'stable': is_stable,
            'total_deviators': total_deviators,
            'max_escalation_belief': round(max_escalation, 3),
            'relevant_scenarios': relevant_scenarios,
        }

    def _assess_causal_chains(self, asset_id: str, df: dict, db_manager=None) -> dict:
        """Evalue les chaines causales pertinentes pour l'actif."""
        causal = df.get('causal_intelligence', {})
        chains_data = causal.get('causal_chains', {})

        if not chains_data.get('available'):
            return {'signal': 'neutral', 'relevant_chains': 0}

        chains = chains_data.get('chains', [])
        asset_cfg = get_tracked_assets().get(asset_id, {})
        asset_label = asset_cfg.get('label', asset_id).lower()
        asset_class = asset_cfg.get('class', '').lower()

        # Chercher des chaines pertinentes par mots-cles
        keywords = set()
        keywords.add(asset_id)  # sigle en capitales : casse exacte (SOL ≠ « sol »)
        keywords.add(asset_label)
        # Ajouter des mots-cles contextuels par classe. Recherche mot a mot :
        # l'inclusion de texte trouvait « or » dans « production » et « ia » dans
        # « Russia », rendant presque toute chaine « pertinente ».
        class_keywords = {
            'crypto': {'bitcoin', 'crypto', 'btc', 'ethereum', 'blockchain'},
            'commodity_future': {'petrole', 'pétrole', 'oil', "l'or", 'gold', 'gaz', 'energie', 'énergie'},
            'commodity': {'blé', 'maïs', 'soja', 'cuivre', 'cacao', 'café',
                         'wheat', 'copper', 'silver', 'uranium', 'lithium'},
            'equity_index': {'bourse', 'indices boursiers', 'actions', 'wall street',
                            'sp500', 'nasdaq', 'cac', 'dax', 'nikkei'},
            'forex': {'dollar', 'euro', 'yen', 'devise', 'devises', 'taux de change'},
            'etf_sector': {'semi-conducteur', 'semi-conducteurs', 'technologie', 'semiconducteur'},
            'strategic_stock': {'nvidia', 'tsmc', 'semiconducteur', 'semi-conducteurs', 'gpu'},
        }
        keywords.update(class_keywords.get(asset_class, set()))
        matches = keyword_matcher(keywords)

        relevant = []
        for chain in chains:
            text = (chain.get('cause', '') or '') + ' ' + (chain.get('effect', '') or '')
            if matches(text):
                relevant.append({
                    'cause': chain.get('cause', ''),
                    'effect': chain.get('effect', ''),
                    'confidence_score': chain.get('confidence_score', 0.5),
                    'chain_id': chain.get('chain_id', ''),
                })

        if not relevant:
            return {
                'signal': 'neutral',
                'relevant_chains': 0,
                'decisive': False,
                'chains': [],
            }

        # Fiabilites bayesiennes depuis PostgreSQL si db_manager disponible
        from .causal_learning import assess_chains_with_reliability, get_chains_reliability_batch
        reliability_map = {}
        if db_manager:
            chain_ids = [c['chain_id'] for c in relevant if c.get('chain_id')]
            if chain_ids:
                reliability_map = get_chains_reliability_batch(db_manager, chain_ids)
        return assess_chains_with_reliability(relevant, reliability_map)

    def _assess_acceleration(self, temporal: dict, cross_asset: dict) -> dict:
        """
        Evalue l'acceleration temporelle et la coherence cross-asset.
        Produit un verdict d'urgence utilisable par le decideur.
        """
        summary = temporal.get('summary', {})
        urgency = summary.get('urgency', 'low')
        accel_count = summary.get('accelerating_count', 0)
        indicators_avail = summary.get('indicators_tracked',
                                        summary.get('indicators_available', 0))

        # Coherence cross-asset (contagion Boyer mecanisme C)
        coherent = cross_asset.get('coherent', False)
        coherence_dir = cross_asset.get('direction', 'mixed')

        # Verdict combine
        if urgency == 'high' and coherent:
            combined = 'systemic_acceleration'
        elif urgency == 'high':
            combined = 'indicator_acceleration'
        elif coherent and coherence_dir == 'down':
            combined = 'contagion_sell'
        elif coherent and coherence_dir == 'up':
            combined = 'contagion_rally'
        else:
            combined = 'normal'

        return {
            'urgency': urgency,
            'accelerating_indicators': accel_count,
            'indicators_available': indicators_avail,
            'cross_asset_coherent': coherent,
            'cross_asset_direction': coherence_dir,
            'combined_verdict': combined,
        }

    def _can_decide_algorithmically(self, clarity: dict, ds_clarity: dict,
                                     nash: dict, delta: float,
                                     accel: dict = None,
                                     causal: dict = None) -> bool:
        """Determine si les conditions permettent une decision algo.

        Correction fuite #1 : une chaine causale DECISIVE (reliability >= 0.7,
        peu de conflits) ne doit PAS forcer le LLM — au contraire, c'est
        l'information la plus exploitable du systeme.
        Seules les chaines AMBIGUES justifient un appel LLM.

        Correction fuite #6 : l'ignorance DS est testee avec le seuil
        ADAPTATIF (0.40 en crise), plus la constante 0.25 en dur.
        """
        causal = causal or {}
        thresholds = self._get_adaptive_thresholds()

        # Fuite #1 corrigee : chaines causales
        # Si des chaines existent ET qu'elles sont decisives → pas de LLM
        # Si des chaines existent mais sont ambigues → LLM necessaire
        if causal.get('relevant_chains', 0) > 0:
            if not causal.get('decisive', False):
                # Chaines ambigues : le LLM peut interpreter les analogies
                return False
            # Chaines decisives : on peut decider sans LLM

        # Fuite #6 corrigee : utiliser le seuil adaptatif au regime
        if ds_clarity.get('ignorance', 0) > thresholds['max_ds_ignorance']:
            return False

        signals_clear = clarity.get('clear', False)
        ds_clear = ds_clarity.get('clear', False)
        nash_no_data = nash.get('no_data', False)
        nash_stable = nash.get('stable', True) if not nash_no_data else True

        # Delta trop fort = instabilite, mieux vaut consulter le LLM
        delta_stable = abs(delta) <= ALGO_DECISION_THRESHOLDS[
            'max_delta_for_stable_decision'
        ]

        # On exige au moins 2 critères, MAIS si les signaux sont mixtes,
        # on exige que les deux autres soient absolument clairs (convergence totale).
        criteria_met = sum([signals_clear, ds_clear])
        if not nash_no_data and nash.get('stable'):
            criteria_met += 1

        required = 3 if not signals_clear else 2
        if criteria_met < required:
            return False  # Convergence insuffisante -> LLM

        if delta_stable:
            return True

        # Cas special : signaux tres clairs meme sans Oracle ni Nash
        if signals_clear and delta_stable and not ds_clarity.get('available', True):
            return True

        # Cas special acceleration : si acceleration systemique detectee
        # avec signaux clairs, on decide meme si delta est fort
        # (l'acceleration JUSTIFIE le delta fort)
        if accel and accel.get('combined_verdict') == 'systemic_acceleration':
            if signals_clear:
                return True

        return False

    def _get_adaptive_thresholds(self) -> dict:
        """Adapte les seuils en fonction du regime de marche (Redis).

        Regimes : crisis/stress → agir vite (0.45),
                  expansion → standard (0.50),
                  euphoria → prudent (0.60),
                  recovery/unknown → standard (0.50).

        Cache le resultat sur l'instance pour eviter 33 appels Redis
        par scan (appele 3x par actif × ~11 actifs).
        """
        # Cache instance : valide pour la duree du scan
        if hasattr(self, '_thresholds_cache'):
            return self._thresholds_cache

        try:
            from Flask.utils.redis_cache import redis_get
            regime = redis_get('economic:market_regime:signals')
            if not regime or not isinstance(regime, dict):
                self._thresholds_cache = ALGO_DECISION_THRESHOLDS
                return self._thresholds_cache

            label = (regime.get('regime', '') or regime.get('regime_label', '')
                     or regime.get('label', '')).lower()

            adapted = dict(ALGO_DECISION_THRESHOLDS)

            if label in ('crisis', 'stress'):
                adapted['min_algo_confidence'] = 0.45
                adapted['max_ds_ignorance'] = 0.40
            elif label == 'euphoria':
                adapted['min_algo_confidence'] = 0.60
            elif label in ('expansion', 'recovery', ''):
                adapted['min_algo_confidence'] = 0.50
            else:
                adapted['min_algo_confidence'] = 0.50

            logger.debug("[TRADEBOT] Regime adaptatif: %s → min_conf=%.2f",
                         label or 'unknown', adapted['min_algo_confidence'])
            self._thresholds_cache = adapted
            return adapted
        except Exception:
            self._thresholds_cache = ALGO_DECISION_THRESHOLDS
            return self._thresholds_cache

    def invalidate_thresholds_cache(self):
        """Invalide le cache des seuils (appeler entre deux scans)."""
        if hasattr(self, '_thresholds_cache'):
            del self._thresholds_cache

    def _make_algo_decision(self, asset_id: str, tension: float, delta: float,
                            components: dict, clarity: dict, ds_clarity: dict,
                            nash: dict, causal: dict, layer: dict,
                            signals_summary: dict,
                            accel: dict = None, omega: dict = None) -> AlgoDecision:
        """Produit la decision algorithmique finale.

        Le sens de la decision vient d'OMEGA (omega_direction, methodologie §5.7) :
        les signaux de climat (stress/calme, Oracle, Nash, acceleration) ne fixent
        plus la direction — « marches calmes, donc on achete » achetait tous les
        actifs a la fois — mais la confiance et le garde-fou des signaux
        contradictoires. Sans direction OMEGA, pas de position directionnelle.
        """
        horizon = layer.get('horizon', 'semaines')
        accel = accel or {}

        # ── Seuils adaptatifs au regime de marche ──────────────────────
        thresholds = self._get_adaptive_thresholds()

        # ── Direction dominante ─────────────────────────────────────────
        signal_dir = clarity.get('direction', 'mixed')
        ds_dir = ds_clarity.get('direction', 'uncertain')
        esc_belief = nash.get('max_escalation_belief', 0)

        # ── Calcul de la confiance ──────────────────────────────────────
        base_confidence = 0.5
        # Bonus si signaux et DS convergent (correspondance semantique)
        _CONVERGENCE = {
            ('stress', 'tension'): True,
            ('calm', 'stable'): True,
            ('stress', 'stress'): True,
            ('calm', 'calm'): True,
            ('calm', 'uncertain'): True,   # calme + Oracle pas dispo = pas contradictoire
            ('stress', 'uncertain'): True,  # idem pour stress
        }
        converged = (
            _CONVERGENCE.get((signal_dir, ds_dir), False)
            or signal_dir == ds_dir
        )
        if converged:
            # Bonus plus fort si Oracle confirme, modere si Oracle absent
            if ds_dir == 'uncertain':
                base_confidence += 0.10  # convergence partielle (sans Oracle)
            else:
                base_confidence += 0.15  # convergence complete
        # Bonus si Nash est stable (avec donnees reelles, pas par defaut)
        if nash.get('stable') and not nash.get('no_data'):
            base_confidence += 0.10
        # Bonus si chaines causales pertinentes
        if causal.get('signal') == 'strong':
            base_confidence += 0.10
        elif causal.get('signal') == 'moderate':
            base_confidence += 0.05
        # Malus si ecart-type eleve (signaux disperses)
        stddev = clarity.get('stddev', 20)
        if stddev > 15:
            base_confidence -= 0.05
        # Malus si ignorance DS elevee
        ignorance = ds_clarity.get('ignorance', 0.5)
        base_confidence -= ignorance * 0.2
        # Malus de l'ignorance d'OMEGA (part de son exposition sans sens), au même coefficient que l'Oracle : la même
        # entrée que la taille du v2 (décision de l'auteur du 08/11/2026, addendum 100). None : aucune exposition, rien
        # d'inconnu (un vrai zéro) ; une publication sans le champ n'en applique aucun
        if omega and omega.get('available') and omega.get('ignorance') is not None:
            base_confidence -= float(omega['ignorance']) * 0.2

        # ── Modulation par acceleration temporelle ──────────────────────
        accel_verdict = accel.get('combined_verdict', 'normal')
        accel_note = ''

        if accel_verdict == 'systemic_acceleration':
            # Acceleration systemique = forte conviction dans la direction
            base_confidence += 0.12
            accel_note = (
                f" ACCELERATION SYSTEMIQUE: {accel.get('accelerating_indicators', 0)} "
                f"indicateurs en acceleration + contagion cross-asset."
            )
        elif accel_verdict == 'indicator_acceleration':
            # Acceleration indicateurs sans contagion
            base_confidence += 0.07
            accel_note = (
                f" Acceleration sur {accel.get('accelerating_indicators', 0)} indicateurs."
            )
        elif accel_verdict == 'contagion_sell':
            # Contagion baissiere sans acceleration indicateurs
            base_confidence += 0.05
            accel_note = " Contagion baissiere cross-asset (Boyer mec. C)."
        elif accel_verdict == 'contagion_rally':
            # Contagion haussiere
            base_confidence += 0.05
            accel_note = " Rally cross-asset coherent."

        confidence = max(0.0, min(1.0, base_confidence))

        # ── Ajustement Oracle AVANT la decision ────────────────────────
        confidence = self._apply_oracle_precision_adjustment(confidence, components)

        # ── Axe 5 : decay factor sur WATCH consecutifs ─────────────────
        try:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            confidence = self._apply_watch_decay(asset_id, confidence, rc)
        except Exception:
            pass

        # ── Axe 4 : net_assessment algo ────────────────────────────────
        # Note : ds_dir='uncertain' est le default quand Oracle n'a pas de donnees
        # claires — ne pas penaliser systematiquement en 'ambiguous'
        nash_confirmed_stable = nash.get('stable') and not nash.get('no_data')
        if converged and nash_confirmed_stable:
            net_assessment = 'decisive'
        elif converged:
            # Convergence sans Nash stable = direction claire mais risquee
            net_assessment = 'decisive'
        elif signal_dir != 'mixed' and ds_dir == 'uncertain':
            # Signaux clairs + Oracle incertain = signal exploitable
            net_assessment = 'leaning'
        elif signal_dir == 'mixed':
            net_assessment = 'ambiguous'
        else:
            net_assessment = 'contradictory'

        # ── Decision (seuils adaptatifs au regime) ─────────────────────
        min_conf = thresholds['min_algo_confidence']
        if confidence < min_conf:
            action = 'WATCH'
            rationale = (
                f"Confiance algo {confidence:.0%} insuffisante "
                f"(seuil {min_conf:.0%}, regime adaptatif). "
                f"Direction signaux: {signal_dir}, DS: {ds_dir}."
                f"{accel_note}"
            )
            risk_level = 'medium'
            # Axe 2 : WATCH algo = confiance calculee mais insuffisante
            return AlgoDecision(
                action=action,
                confidence=confidence,
                asset_id=asset_id,
                horizon=horizon,
                rationale=rationale,
                risk_level=risk_level,
                decision_path='algo',
                signals_summary=signals_summary,
                confidence_status='resolved',
                watch_reason='below_threshold',
                net_assessment=net_assessment,
            )
        omega = omega or {}
        omega_dir = omega.get('direction') if omega.get('available') else None
        explanation = '; '.join(e.get('path', '') for e in (omega.get('explanation') or [])[:2])
        climate = f"Climat: signaux {signal_dir}, DS {ds_dir}, tension {tension:.0f}.{accel_note}"
        # Base fragile (taux, concentration, largeur) : le calme est relatif
        fragility = omega.get('fragility') or {}
        if fragility:
            climate += (f" Base fragile {fragility.get('value', 0):.0%} "
                        f"({', '.join(fragility.get('sources') or [])}).")
        watch_reason = None
        if omega_dir is None:
            action = 'HOLD'
            watch_reason = 'no_omega_direction'
            rationale = (
                "Aucune direction OMEGA pour cet actif (sens net insuffisant ou "
                f"incoherent) : pas de position directionnelle. {climate}"
            )
            risk_level = 'medium'
        elif net_assessment == 'contradictory':
            # Signaux contradictoires = JAMAIS prendre position
            action = 'HOLD'
            rationale = (
                f"Direction OMEGA {omega_dir} mais signaux contradictoires "
                f"(signal={signal_dir}, DS={ds_dir}). Attente clarification. {climate}"
            )
            risk_level = 'medium'
        else:
            action = 'BUY' if omega_dir == 'up' else 'SELL'
            rationale = (
                f"Direction OMEGA {omega_dir} (score {omega.get('score', 0):+.2f}, "
                f"coherence {omega.get('coherence', 0):.0%}) : {explanation}. {climate}"
            )
            risk_level = 'extreme' if accel_verdict == 'systemic_acceleration' else (
                'high' if signal_dir == 'stress' or esc_belief > 0.4 else 'low' if signal_dir == 'calm' else 'medium')
            if fragility and action == 'BUY' and risk_level == 'low':
                risk_level = 'medium'   # achat contre la vulnerabilite de la base

        return AlgoDecision(
            action=action,
            confidence=confidence,
            asset_id=asset_id,
            horizon=horizon,
            rationale=rationale,
            risk_level=risk_level,
            decision_path='algo',
            signals_summary=signals_summary,
            confidence_status='resolved',
            watch_reason=watch_reason,
            net_assessment=net_assessment,
        )

    def _classify_watch_reason(self, clarity: dict, ds_clarity: dict,
                                nash: dict, delta: float,
                                causal: dict = None) -> str:
        """Axe 2 : classifie la raison du WATCH en 3 categories.

        - insufficient_signal  : pas assez de donnees/composantes pour decider
        - contradictory_signals : signaux disponibles mais contradictoires
        - pending_llm_analysis : chaines causales ou ignorance DS elevee
                                 necessitent interpretation LLM
        """
        causal = causal or {}

        # Cas 1 : chaines causales AMBIGUES → LLM necessaire
        # (chaines decisives ne declenchent PAS le LLM)
        if causal.get('relevant_chains', 0) > 0 and not causal.get('decisive', False):
            return 'pending_llm_analysis'
        # Ignorance DS : seuil adaptatif (pas 0.25 en dur)
        thresholds = self._get_adaptive_thresholds()
        if ds_clarity.get('ignorance', 0) > thresholds['max_ds_ignorance']:
            return 'pending_llm_analysis'

        # Cas 2 : pas assez de composantes claires
        if not clarity.get('clear', False) and clarity.get('direction') == 'mixed':
            if clarity.get('total', 0) < 3:
                return 'insufficient_signal'

        # Cas 3 : signaux disponibles mais contradictoires
        # (signaux disent une chose, DS dit l'inverse, ou Nash instable)
        signal_dir = clarity.get('direction', 'mixed')
        ds_dir = ds_clarity.get('direction', 'uncertain')
        contradictions = 0
        if signal_dir == 'stress' and ds_dir == 'stable':
            contradictions += 1
        if signal_dir == 'calm' and ds_dir == 'tension':
            contradictions += 1
        if not nash.get('stable', True):
            contradictions += 1
        if abs(delta) > ALGO_DECISION_THRESHOLDS['max_delta_for_stable_decision']:
            contradictions += 1

        if contradictions >= 1:
            return 'contradictory_signals'

        # Fallback : pas assez de signal pour trancher
        return 'insufficient_signal'

    def _apply_oracle_precision_adjustment(self, confidence: float, components: dict) -> float:
        """Phase V-3 : ajuste la confiance selon la precision de l'Oracle (oracle_precision.factor, commun au v2).

        Oracle fiable = Trade-Bot decisif ; Oracle peu fiable = Trade-Bot prudent. Sans precision de la methode en cours
        de l'Oracle, la confiance n'est pas modifiee."""
        try:
            from Flask.utils.redis_cache import redis_conn
            from .oracle_precision import read_factor
            oracle_factor = read_factor(redis_conn())
            if oracle_factor is None:
                return confidence
            adjusted = max(0.05, min(0.99, confidence * oracle_factor))
            logger.info("[TRADEBOT] oracle_factor=%.3f → confidence %.3f → %.3f", oracle_factor, confidence, adjusted)
            return adjusted
        except Exception as e:
            logger.debug("[TRADEBOT] Oracle precision adjustment skip: %s", e)
            return confidence

    def _apply_watch_decay(self, asset_id, confidence, rc):
        """Axe 5 : decay factor sur WATCH consecutifs.

        Si un actif reste en WATCH pendant N cycles consecutifs,
        la confiance recoit un malus progressif.
        Au-dela de 5 WATCH : -0.02 par cycle, plafonne a -0.10.
        """
        if not rc:
            return confidence
        try:
            # Cle alimentee par _build_trigger_context() dans tradebot_tasks.py
            history = rc.lrange('tradebot:decision_history', 0, 49)
            consecutive_watch = 0
            for raw in history:
                entry = json.loads(raw)
                if entry.get('asset_id') != asset_id:
                    continue
                if entry.get('action') == 'WATCH':
                    consecutive_watch += 1
                else:
                    break

            if consecutive_watch >= 5:
                decay = min(0.10, (consecutive_watch - 4) * 0.02)
                adjusted = confidence - decay
                logger.debug(
                    "[TRADEBOT] Watch decay %s: %d consecutive → -%.2f (%.3f → %.3f)",
                    asset_id, consecutive_watch, decay, confidence, adjusted
                )
                return max(0.05, adjusted)
        except Exception as e:
            logger.debug("[TRADEBOT] Watch decay skip: %s", e)
        return confidence
