"""
Alert Evaluator — EMMA Intelligence Platform
Décide si un résultat Omega Engine mérite une alerte push, à quel tier,
et génère le texte de l'alerte (LLM si dispo, rule-based sinon).
"""
import json
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ── Tiers d'alerte ─────────────────────────────────────────────────────────
TIER_FLASH    = 'FLASH'     # 🔴 critique, cooldown 5 min
TIER_PRIORITY = 'PRIORITY'  # 🟡 important, cooldown 30 min
TIER_ROUTINE  = 'ROUTINE'   # 🔵 informatif, cooldown 60 min

TIER_EMOJI = {
    TIER_FLASH:    '🔴',
    TIER_PRIORITY: '🟡',
    TIER_ROUTINE:  '🔵',
}

# Mots-clés nucléaires/CBRN pour déclencher FLASH immédiat
_NUCLEAR_KEYWORDS = {
    'nuclear', 'nucléaire', 'radiological', 'radiologique', 'nuke',
    'missile balistique', 'ballistic', 'cbrn', 'chemical weapon',
    'arme chimique', 'dirty bomb', 'bombe sale',
}


@dataclass
class AlertDecision:
    """Résultat de l'évaluation : faut-il envoyer une alerte ?"""
    should_alert: bool      = False
    tier:         str       = TIER_ROUTINE
    headline:     str       = ''           # Titre court (1 ligne)
    details:      str       = ''           # Corps de l'alerte
    signals:      list      = field(default_factory=list)  # clés Omega déclencheuses
    source:       str       = 'rule'       # 'llm' | 'rule'

    def to_dict(self) -> dict:
        return {
            'should_alert': self.should_alert,
            'tier':         self.tier,
            'headline':     self.headline,
            'details':      self.details,
            'signals':      self.signals,
            'source':       self.source,
        }


class AlertEvaluator:
    """
    Évalue un OmegaResult et retourne une AlertDecision.

    Stratégie :
    1. Filtrer les signaux déjà supprimés (dédup omega_memory)
    2. Essayer évaluation LLM (OpenRouter via remote_llm_service)
    3. Fallback rule-based si LLM indisponible ou timeout
    """

    def __init__(self, app=None):
        self._app = app

    def init_app(self, app):
        self._app = app

    # ─── Point d'entrée ────────────────────────────────────────────────────

    def evaluate(self, omega_result: dict, resonance: dict = None) -> AlertDecision:
        """
        Évalue le résultat d'un sweep Omega et retourne une AlertDecision.
        omega_result : dict retourné par OmegaResult.to_dict()
        resonance : dict optionnel {amplitude, convergent_paths} pour upgrade
        """
        self._resonance = resonance
        changes  = omega_result.get('changes', [])
        direction = omega_result.get('direction', 'STABLE')

        # Filtrer les signaux significatifs (non stable)
        significant = [c for c in changes if c.get('severity') != 'stable']
        if not significant and direction == 'STABLE':
            return AlertDecision(should_alert=False)

        # Filtrer les signaux déjà supprimés (dédup)
        significant = self._filter_suppressed(significant)
        if not significant and direction == 'STABLE':
            return AlertDecision(should_alert=False)

        # Essai LLM
        try:
            decision = self._llm_evaluate(significant, omega_result)
            if decision:
                decision.source = 'llm'
                return decision
        except Exception as e:
            logger.debug('[ALERT EVAL] LLM indisponible, fallback rule-based: %s', e)

        # Fallback rule-based
        return self._rule_based_evaluate(omega_result, significant)

    # ─── LLM evaluation ────────────────────────────────────────────────────

    def _llm_evaluate(self, signals: list, omega_result: dict) -> Optional[AlertDecision]:
        """
        Appelle remote_llm_service pour évaluer les signaux.
        Attend un JSON structuré { tier, headline, details, should_alert }.
        Timeout court (8s) pour ne pas bloquer le sweep.
        """
        if not self._app:
            return None

        # Import lazy — remote_llm_service peut ne pas être dispo
        try:
            with self._app.app_context():
                from Flask.services.remote_llm_service import RemoteLLMService
                llm = RemoteLLMService()
                if not llm.is_available():
                    return None
        except Exception:
            return None

        # Construire le prompt
        signals_txt = '\n'.join(
            f"- {c['label']} : {c.get('pct_change', 0):+.1f}% "
            f"[{c['severity'].upper()}]"
            for c in signals[:8]  # max 8 signaux pour garder le prompt court
        )
        direction = omega_result.get('direction', 'STABLE')
        prompt = (
            f"Tu es un analyste OSINT. Évalue ces signaux géopolitiques/marchés :\n\n"
            f"Direction globale : {direction}\n"
            f"Signaux significatifs :\n{signals_txt}\n\n"
            f"Réponds UNIQUEMENT en JSON valide (pas de markdown) :\n"
            f'{{"should_alert": true/false, "tier": "FLASH|PRIORITY|ROUTINE", '
            f'"headline": "titre court <80 chars", "details": "2-3 phrases max"}}\n\n'
            f"Critères : FLASH = menace critique immédiate ou ≥2 criticals corrélés. "
            f"PRIORITY = escalade notable. ROUTINE = information. "
            f"Ne pas alerter si direction STABLE et signaux modérés."
        )

        try:
            with self._app.app_context():
                response = llm.generate(
                    prompt=prompt,
                    max_tokens=200,
                    temperature=0.1,
                    timeout=8,
                )
            if not response:
                return None
            # Parser le JSON dans la réponse
            start = response.find('{')
            end   = response.rfind('}') + 1
            if start < 0 or end <= start:
                return None
            data = json.loads(response[start:end])
            return AlertDecision(
                should_alert = bool(data.get('should_alert', False)),
                tier         = data.get('tier', TIER_ROUTINE),
                headline     = str(data.get('headline', ''))[:100],
                details      = str(data.get('details', ''))[:400],
                signals      = [c['key'] for c in signals],
            )
        except (json.JSONDecodeError, Exception) as e:
            logger.debug('[ALERT EVAL] LLM parse error: %s', e)
            return None

    # ─── Rule-based evaluation ─────────────────────────────────────────────

    def _rule_based_evaluate(self, omega_result: dict, significant: list) -> AlertDecision:
        """
        Évaluation déterministe : seuils hard-codés.
        """
        direction  = omega_result.get('direction', 'STABLE')
        n_critical = omega_result.get('critical_count', 0)
        n_high     = omega_result.get('high_count', 0)
        signal_keys = [c['key'] for c in significant]

        # Détecter mots-clés nucléaires dans les labels
        all_labels = ' '.join(c.get('label', '').lower() for c in significant)
        nuclear = any(kw in all_labels for kw in _NUCLEAR_KEYWORDS)

        # ── FLASH ──
        if nuclear or (n_critical >= 2 and direction == 'ESCALATING'):
            tier = TIER_FLASH
            headline = (
                'ALERTE NUCLÉAIRE/CBRN détectée'
                if nuclear else
                f'ESCALADE CRITIQUE — {n_critical} signaux critiques corrélés'
            )
            details = self._build_details(significant, direction)
            return AlertDecision(True, tier, headline, details, signal_keys)

        # ── PRIORITY ──
        if (n_critical + n_high >= 2 and direction == 'ESCALATING') or \
           (n_critical >= 1 and direction == 'ESCALATING'):
            tier = TIER_PRIORITY
            headline = f'Escalade notable — {n_critical} critique(s), {n_high} élevé(s)'
            details = self._build_details(significant, direction)
            return AlertDecision(True, tier, headline, details, signal_keys)

        # ── ROUTINE ──
        if n_critical >= 1 or n_high >= 3:
            tier = TIER_ROUTINE
            headline = f'Variation significative — {n_critical + n_high} signal(s) actifs'
            details = self._build_details(significant, direction)
            decision = AlertDecision(True, tier, headline, details, signal_keys)
            # Résonance upgrade : si amplitude forte, monter d'un tier
            res = getattr(self, '_resonance', None)
            if res and res.get('amplitude', 0) > 0.7:
                if decision.tier == TIER_ROUTINE:
                    decision.tier = TIER_PRIORITY
                    decision.headline += ' [RÉSONANCE FORTE]'
            return decision

        # Pas d'alerte
        return AlertDecision(should_alert=False)

    # ─── Helpers ───────────────────────────────────────────────────────────

    def _filter_suppressed(self, signals: list) -> list:
        """Retire les signaux déjà alertés récemment (omega_memory)."""
        try:
            from Flask.lib.omega_memory import omega_memory
            return [
                c for c in signals
                if not omega_memory.is_signal_suppressed(c['key'])
            ]
        except Exception:
            return signals  # si omega_memory indispo, on garde tout

    def _mark_alerted(self, signal_keys: list):
        """Marque les signaux comme alertés pour éviter le spam."""
        try:
            from Flask.lib.omega_memory import omega_memory
            for key in signal_keys:
                omega_memory.mark_signal_alerted(key)
        except Exception:
            pass

    @staticmethod
    def _build_details(signals: list, direction: str) -> str:
        lines = [f'Direction : {direction}']
        for c in signals[:5]:
            sign = '+' if (c.get('abs_change', 0) or c.get('pct_change', 0)) >= 0 else ''
            val  = (f"{sign}{c['pct_change']:+.1f}%"
                    if c.get('type') == 'numeric' else
                    f"{sign}{c['abs_change']:+.0f}")
            lines.append(f"• {c['label']} : {val} [{c['severity'].upper()}]")
        if len(signals) > 5:
            lines.append(f'  ... +{len(signals)-5} autres signaux')
        return '\n'.join(lines)


# Singleton global
alert_evaluator = AlertEvaluator()
