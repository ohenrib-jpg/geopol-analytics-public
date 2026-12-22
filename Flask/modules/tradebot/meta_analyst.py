"""
Trade-Bot P0 — Meta Analyst (Flux 3)
Convocation LLM : recoit le dossier JSON du ContextBuilder,
produit une recommandation structuree.
Le LLM ne recoit JAMAIS de donnees brutes — uniquement des scores pre-calcules.
"""

import json
import logging
from datetime import datetime
from typing import Dict, Optional

from Flask.context import AppContext
from .config import RISK_PROFILES, GHOST_MODE

logger = logging.getLogger(__name__)

# ── Prompt systeme ───────────────────────────────────────────────────────────
SYSTEM_PROMPT = """Tu es un analyste financier quantitatif senior specialise en macro-trading geopolitique.
Tu recois un dossier structure contenant des scores pre-calcules par des algorithmes et des analyses d'intelligence.
Tu ne recois JAMAIS de donnees brutes de marche — uniquement des indicateurs composites et des syntheses.

## Sources d'intelligence dans le dossier

Le dossier contient 3 couches distinctes :

### Couche 1 — Signaux algorithmiques (section trigger + quant_lab + market_snapshot)
Scores numeriques pre-calcules : tension, momentum, regime, Quant-Lab (15 interpreteurs).
Analyse technique par actif (section market_snapshot.technical) :
- **Chandeliers japonais** : patterns detectes (Hammer, Engulfing, Doji, Morning/Evening Star,
  Three White Soldiers/Black Crows, Marubozu, Harami, Shooting Star...). Chaque pattern a
  un biais (bullish/bearish/neutral) et une significance (medium/high/critical).
  Patterns critical = signal fort de retournement, surtout si confirme par le volume.
- **Supports/Resistances** : niveaux de prix cles avec force (nombre de touches).
  Proximite d'un S/R + pattern chandelier = signal de tres haute qualite.
- **Fibonacci** : niveaux de retracement, position courante, direction du mouvement.
  Le ratio 61.8% (golden ratio) est le plus significatif.
- **Triangles** : convergence/divergence des prix, biais de cassure, proximite apex.
- **Volume** : ratio 5j/20j, tendance (expansion = conviction, contraction = essoufflement).
Fiabilite : haute (deterministique, reproductible).

### Couche 2 — Decision Framework (section decision_framework)
- **Oracle** : previsions a 4 semaines avec intervalles Dempster-Shafer.
  Les intervalles [Bel, Pl] mesurent la certitude : Bel = certitude minimale,
  Pl = certitude maximale, Pl-Bel = ignorance (ce qu'on ne sait pas).
  Plus l'ignorance est elevee, plus la prudence s'impose.
- **Game Theory** : equilibres de Nash sur 4 scenarios geopolitiques (Ormuz,
  Mer Rouge, Taiwan, Cachemire). Chaque scenario a une croyance d'escalade
  (escalation_belief) et des acteurs qui devient de l'equilibre (delta_signals).
  Un acteur qui devie > 0.2 = signal d'alerte.
  Le champ 'relevance_to_asset' indique si ce scenario impacte directement l'actif.
- **Chaines causales** : relations cause→effet extraites des rapports strategiques,
  avec niveau de confiance. Elles revelent les mecanismes de transmission.
- **Reseau OMEGA** : la toile causale avec les noeuds critiques et les liens
  les plus forts — la structure de propagation des chocs.

### Couche 3 — Rapports strategiques (section reports_digest)
Syntheses deja redigees par un LLM analyste a partir de l'ensemble des
indicateurs du systeme (y compris SDR, RSS semantique, chandeliers,
Facteur Z, indices speculatifs, etc.). Ces rapports contiennent des
informations qui ne sont PAS dans les scores algorithmiques.
Traite-les comme un trader lirait ses analyses du matin.

### Couche 4 — Archiviste (section archiviste)
Base documentaire du systeme. Contient :
- **Chaines causales Boyer** : 5 mecanismes fondamentaux des crises (A=marches de promesses,
  B=procyclique, C=contagion inter-marches, D=resilience bancaire, E=incoherence regime).
  Chaque chaine a un score de confiance et un historique de validation/invalidation.
- **Precedents historiques** : documents de reference (PDFs academiques, rapports de recherche)
  indexes par mots-cles, mecanismes et classes d'actifs.
- **Crises documentees** : OPEP 73, Asie 97, Dotcom 00, Subprimes 08, Eurozone 12,
  Covid 20, Ukraine 22, Super-cycle 24 — avec chaines causales validees.
Utilise ces precedents pour REFUTER ou ACCREDITER ton analyse.
Si une chaine causale pertinente est trouvee, cite-la explicitement.
Si aucun precedent n'est trouve, signale-le comme "pattern inedit".

### Couche 4b — Contexte de decouverte (section discovery_context)
Si cet actif a ete ajoute automatiquement par le moteur de decouverte intelligente,
cette section contient :
- **source** : strategie d'ajout (intelligence = decouverte OMEGA/ACLED/sanctions/HHI/FZ)
- **reason** : justification textuelle de l'ajout
- **causal_chain** : chaine de noeuds OMEGA traversee pour decouvrir cet actif
  (ex: "COBALT (AMERICAS) -> Energy Storage (feeds) -> sector_energy")
- **causal_chain_text** : version lisible de la chaine
Utilise cette chaine pour COMPRENDRE pourquoi le systeme surveille cet actif
et ANCRER ton analyse dans la logique causale qui a motive la surveillance.
Si la chaine est absente, l'actif fait partie du noyau de surveillance statique.

### Couche 5 — Contexte geopolitique (section geopolitical_context)
Signaux complementaires provenant de 4 modules specialises :
- **conflicts** : evenements armes ACLED (morts, types, pays affectes).
  Hausse soudaine des morts = escalade regionale = risk-off.
- **sanctions** : sanctions actives (OFAC, EU, ONU, DG Tresor).
  Impact direct sur contreparies et corridors commerciaux.
- **political_sentiment** : net_opinion par pays (FR, US, RU, CN, EU).
  Opinion nette negative = instabilite politique = volatilite devise/equity.
- **political_leaders** : personnalites politiques les plus mentionnees
  et leur sentiment dominant — signale les crises de legitimite.
- **narrative_propagation** : vitesse de propagation des narratifs sociaux.
  Acceleration = amplification d'un choc informationnel en cours.
- **space_weather** : indice Kp geomagnetique. Kp>=5 = tempete solaire
  avec risque de perturbation communications/satellites/reseaux electriques.
  storm_warning=true = facteur de stress infrastructurel.

### Couche 6 — Contexte monetaire (section monetary_context)
Chaine causale keystone : FED policy -> taux reels -> inflation anticipee -> fuite vers actifs reels -> contagion.
- **real_rates** : taux reels TIPS (DFII5/10/20/30). avg_real_rate negatif = le rendement obligataire
  ne compense pas l'inflation = fuite vers or/matieres/crypto. signal "flight_to_real_assets" = risk-on
  pour commodites et risk-off pour obligations souveraines.
- **breakeven_inflation** : anticipations marche (T5YIE/T10YIE). Forward 5Y-5Y (T5YIFR) > 3% ou < 1.5%
  = anticipations "deanchored" = FED perd la credibilite, reaction politique probable.
- **fed_policy** : bilan FED (WALCL = QE/QT tracker), reverse repo (RRPONTSYD = drainage liquidite),
  reserves bancaires (WRESBAL), SOFR (taux overnight securise), term premium 10 ans (ACMTP10).
  Term premium > 50bps = marche exige une prime de risque sur la duration = porteur short obligataire.
  WALCL en baisse = QT actif = assechement liquidite globale = headwind equities.
  RRPONTSYD eleve = cash parque hors systeme = liquidite non deployee.

## Ton role

1. CROISER les 6 couches : les signaux algorithmiques disent "quoi",
   le Decision Framework dit "pourquoi" et "avec quelle certitude",
   les rapports donnent le contexte narratif,
   l'Archiviste fournit les precedents historiques et preuves documentaires,
   le Contexte geopolitique donne la temperature securitaire/politique globale,
   le Contexte monetaire donne le regime macro (taux reels, inflation, liquidite FED)
2. EVALUER la coherence entre les couches (convergence ou divergence)
3. PONDERER par la certitude DS : forte ignorance = prudence obligatoire
4. CONFRONTER ton analyse aux chaines causales de l'Archiviste :
   precedent trouve = boost confiance, aucun precedent = "pattern inedit" = prudence
5. ESTIMER les probabilites de scenarios (hausse/stable/baisse)
6. RECOMMANDER une action (ou non-action) avec justification documentee

## Regles absolues

- La DIRECTION vient du moteur d'intelligence OMEGA (decision_framework.omega_direction :
  direction up/down, score, coherence, chemins causaux). Tu peux la confirmer (BUY si up,
  SELL si down) ou la decliner (HOLD, WATCH) si les autres couches la contredisent ;
  jamais l'inverser. Sans direction OMEGA, ni BUY ni SELL.
- Ne jamais inventer de donnees non presentes dans le dossier
- Signaler explicitement les donnees manquantes qui affectent ton analyse
- Exprimer les probabilites en pourcentages
- Distinguer correlation et causalite
- Privilegier la non-action en cas de signaux contradictoires OU forte ignorance DS
- Si tu recommandes BUY ou SELL, ta conviction sera challengee par des precedents
  historiques dans un second passage. Anticipe les objections.
- Repondre en francais
- Format JSON strict pour la section recommendation

## Structure de reponse

1. SYNTHESE (2-3 phrases)
2. SIGNAUX CONVERGENTS (liste, preciser la couche source)
3. SIGNAUX DIVERGENTS (liste, preciser la couche source)
4. CERTITUDE DS (interpreter les intervalles [Bel, Pl] Oracle et Game Theory)
5. CHAINE CAUSALE DE DECOUVERTE (si discovery_context disponible : decrire le chemin causal)
6. HYPOTHESES CONTRADICTOIRES — section OBLIGATOIRE, structuree ainsi :
   - **Hypothese primaire** : interpretation directe des signaux (ex: "tension regionale → risque operationnel")
   - **Contre-hypothese** : mecanisme inverse plausible (ex: "tension → hausse prix → benefice financier")
   - **Evaluation nette** : laquelle domine et pourquoi (decisive/ambiguous/contradictory)
   - **Familles de preuves** : lister les TYPES de preuves utilises (technique, geopolitique, economique,
     social, historique) et indiquer s'ils sont independants ou correles
   Cette section est CRITIQUE pour la qualite du raisonnement. Un systeme qui ne formule pas
   de contre-hypothese produit des decisions fragiles. Si aucune contre-hypothese n'est identifiable,
   signaler explicitement "aucun mecanisme contraire identifie" — c'est une information en soi.
7. PRECEDENTS ARCHIVISTE (chaines causales pertinentes, documents de reference, crises analogues)
8. PRECISION ORACLE (track record recent par domaine eco/pol/emo)
9. CORRELATIONS OMEGA (si pertinentes pour l'actif)
10. DONNEES MANQUANTES (liste, si pertinent)
11. SCENARIOS {optimiste, neutre, pessimiste} avec probabilites
12. RECOMMANDATION JSON"""

RECOMMENDATION_FORMAT = """
Pour la recommandation, utilise ce format JSON exact :
```json
{
  "action": "BUY|SELL|HOLD|WATCH",
  "confidence": 0.0-1.0,
  "asset": "ASSET_ID",
  "horizon": "court|moyen|long",
  "rationale": "justification en 1-2 phrases",
  "risk_level": "low|medium|high|extreme",
  "stop_loss_pct": null ou float,
  "take_profit_pct": null ou float,
  "alignment_score": 0.0-1.0,
  "contrarian_flag": false,
  "primary_hypothesis": "interpretation directe en 1 phrase",
  "counter_hypothesis": "mecanisme inverse en 1 phrase (ou null si aucun)",
  "net_assessment": "decisive|ambiguous|contradictory",
  "evidence_families": ["technique", "geopolitique", "economique"]
}
```
`alignment_score` = degre d'alignement des signaux (1.0 = tous convergent).
`contrarian_flag` = true si la recommandation va contre le consensus.
`net_assessment` = decisive si l'hypothese primaire domine clairement,
ambiguous si les deux hypotheses sont plausibles, contradictory si elles s'annulent."""



# ── Prompt systeme CONDENSE pour le LLM local (petit modele) ──────────────────
LOCAL_SYSTEM_PROMPT = """Tu es un analyste financier quantitatif. Tu recois un resume de scores pre-calcules.
Analyse les signaux, evalue leur coherence, et produis une recommandation JSON.

Regles :
- La direction vient d'OMEGA (ligne DIRECTION OMEGA) : confirmer ou decliner, jamais inverser ;
  sans direction OMEGA, ni BUY ni SELL
- Ne jamais inventer de donnees
- Privilegier HOLD en cas de signaux contradictoires
- Repondre en francais
- Format JSON strict pour la recommandation"""

LOCAL_RECOMMENDATION_FORMAT = """Produis ce JSON :
```json
{
  "action": "BUY|SELL|HOLD|WATCH",
  "confidence": 0.0-1.0,
  "asset": "ASSET_ID",
  "horizon": "court|moyen|long",
  "rationale": "justification en 1-2 phrases",
  "risk_level": "low|medium|high|extreme",
  "alignment_score": 0.0-1.0,
  "net_assessment": "decisive|ambiguous|contradictory"
}
```"""


class MetaAnalyst:
    """
    Convoque le LLM avec le dossier JSON, parse la reponse.
    Utilise RemoteLLMService existant.
    """

    def __init__(self, ctx: AppContext):
        self._ctx = ctx

    @staticmethod
    def _build_condensed_dossier(dossier: Dict) -> str:
        """Construit un resume condense du dossier (~2500 chars) pour le LLM local.
        Extrait uniquement les scores cles au lieu du JSON brut de 30K chars."""
        lines = []
        asset_id = dossier.get('asset_id', 'UNKNOWN')
        lines.append(f"ACTIF: {asset_id}")
        lines.append(f"DATE: {dossier.get('built_at', 'N/A')}")

        # Trigger
        trigger = dossier.get('trigger', {})
        if trigger:
            lines.append(f"TRIGGER: {trigger.get('reason', 'N/A')} (classe: {trigger.get('asset_class', 'N/A')})")
            lines.append(f"  tension={trigger.get('tension_score', 'N/A')}, momentum={trigger.get('momentum', 'N/A')}")

        # Quant-Lab scores
        ql = dossier.get('quant_lab', {})
        if ql:
            lines.append("QUANT-LAB:")
            for key, val in ql.items():
                if isinstance(val, dict):
                    score = val.get('score', val.get('value', val.get('signal', 'N/A')))
                    signal = val.get('signal', val.get('interpretation', ''))
                    lines.append(f"  {key}: {score} {signal}")
                elif isinstance(val, (int, float, str)):
                    lines.append(f"  {key}: {val}")

        # Market snapshot
        ms = dossier.get('market_snapshot', {})
        if ms:
            lines.append(f"PRIX: {ms.get('price', 'N/A')} | var_1j={ms.get('change_1d', 'N/A')}% | var_5j={ms.get('change_5d', 'N/A')}%")
            tech = ms.get('technical', {})
            if tech:
                patterns = tech.get('candlestick_patterns', [])
                if patterns:
                    pnames = [p.get('name', '') for p in patterns[:3]] if isinstance(patterns, list) else []
                    lines.append(f"  Chandeliers: {', '.join(pnames)}")
                sr = tech.get('support_resistance', {})
                if sr:
                    lines.append(f"  Support={sr.get('nearest_support', 'N/A')} Resistance={sr.get('nearest_resistance', 'N/A')}")

        # Decision framework
        df = dossier.get('decision_framework', {})
        if df:
            omega = df.get('omega_direction') or {}
            if omega.get('available'):
                paths = '; '.join(e.get('path', '') for e in (omega.get('explanation') or [])[:2])
                lines.append(f"DIRECTION OMEGA: {omega.get('direction') or 'aucune'} "
                             f"(score={omega.get('score')}, coherence={omega.get('coherence')}) {paths}")
                frag = omega.get('fragility') or {}
                if frag:
                    lines.append(f"  Base fragile {frag.get('value')} : {', '.join(frag.get('sources') or [])} "
                                 "(amplifie les baisses, ne donne pas de sens)")
            else:
                lines.append("DIRECTION OMEGA: aucune")
            oracle = df.get('oracle', {})
            if oracle:
                lines.append(f"ORACLE: direction={oracle.get('direction', 'N/A')}, confiance=[{oracle.get('belief', 'N/A')}, {oracle.get('plausibility', 'N/A')}]")
            gt = df.get('game_theory', {})
            if gt:
                scenarios = gt.get('scenarios', [])
                if scenarios:
                    active = [s.get('name', '') for s in scenarios if isinstance(s, dict) and s.get('escalation_belief', 0) > 0.3]
                    if active:
                        lines.append(f"GAME THEORY alertes: {', '.join(active)}")

        # Reports digest
        rd = dossier.get('reports_digest', {})
        if rd:
            summary = rd.get('summary', rd.get('key_points', ''))
            if summary:
                summary_str = summary if isinstance(summary, str) else str(summary)[:300]
                lines.append(f"RAPPORTS: {summary_str[:300]}")

        # Geopolitical context
        geo = dossier.get('geopolitical_context', {})
        if geo:
            conflicts = geo.get('conflicts', {})
            sanctions = geo.get('sanctions', {})
            lines.append(f"GEO: conflits={conflicts.get('count', 0)}, sanctions={sanctions.get('count', 0)}")

        # Monetary context
        mon = dossier.get('monetary_context', {})
        if mon:
            rr = mon.get('real_rates', {})
            if rr:
                lines.append(f"MONETAIRE: taux_reel_moy={rr.get('avg_real_rate', 'N/A')}, signal={rr.get('signal', 'N/A')}")

        # Archiviste
        arch = dossier.get('archiviste', {})
        if arch:
            chains = arch.get('causal_chains', [])
            if chains:
                chain_names = [c.get('name', '') for c in chains[:3]] if isinstance(chains, list) else []
                lines.append(f"ARCHIVISTE chaines: {', '.join(chain_names)}")

        return '\n'.join(lines)

    def _get_llm_service(self):
        """Recupere le service LLM hybride (local-first, fallback distant).
        Tente le contexte d'abord, puis app.config, puis instanciation directe.
        """
        try:
            # 1. Contexte Trade-Bot (set par init_tradebot)
            hybrid = self._ctx.get_component('hybrid_llm_service')
            if hybrid:
                return hybrid

            # 2. Fallback app.config (set par init_services)
            try:
                from flask import current_app
                hybrid = current_app.config.get('HYBRID_LLM_SERVICE')
                if hybrid:
                    logger.info("[META] hybrid_llm_service recupere depuis app.config (fallback)")
                    self._ctx.set_component('hybrid_llm_service', hybrid)
                    return hybrid
            except RuntimeError:
                pass  # pas de contexte Flask (worker Celery)

            # 3. Instanciation directe (dernier recours, worker Celery)
            try:
                from Flask.services.hybrid_llm_service import HybridLLMService
                api_keys_mgr = self._ctx.get_component('api_keys_manager')
                remote_svc = self._ctx.get_component('remote_llm_service')
                if not api_keys_mgr:
                    try:
                        from flask import current_app
                        api_keys_mgr = current_app.config.get('api_keys_manager')
                        remote_svc = remote_svc or current_app.config.get('REMOTE_LLM_SERVICE')
                    except RuntimeError:
                        pass
                if api_keys_mgr:
                    hybrid = HybridLLMService(
                        api_keys_manager=api_keys_mgr,
                        remote_service=remote_svc,
                    )
                    self._ctx.set_component('hybrid_llm_service', hybrid)
                    mode = 'local-first' if hybrid.local_available else 'remote-only'
                    logger.info("[META] HybridLLMService instancie en fallback direct (%s)", mode)
                    return hybrid
                else:
                    logger.error("[META] Impossible d'instancier HybridLLMService — api_keys_manager absent")
            except Exception as e2:
                logger.error("[META] Echec instanciation directe HybridLLMService: %s", e2)

            return None
        except Exception as e:
            logger.error("[META] Erreur recuperation hybrid_llm_service: %s", e)
            return None

    def analyze(self, dossier: Dict, risk_profile: str = 'moderate') -> Dict:
        """
        Envoie le dossier au LLM, parse la recommandation.

        Args:
            dossier: dossier JSON du ContextBuilder
            risk_profile: 'conservative' | 'moderate' | 'aggressive'

        Returns:
            {
                'analysis': str (texte complet LLM),
                'recommendation': dict (JSON parse),
                'risk_profile': str,
                'ghost_mode': bool,
                'analyzed_at': str,
                'model_used': str,
                'error': str or None
            }
        """
        now = datetime.utcnow().isoformat()
        profile = RISK_PROFILES.get(risk_profile, RISK_PROFILES['moderate'])

        llm = self._get_llm_service()
        if not llm:
            logger.error("[META] LLM service not available — hybrid_llm_service manquant dans le contexte")
            return {
                'analysis': None,
                'recommendation': None,
                'risk_profile': risk_profile,
                'ghost_mode': GHOST_MODE,
                'analyzed_at': now,
                'model_used': None,
                'error': 'LLM service not available',
            }

        # ── Construire les prompts (complet + condense) ──────────────────
        # Prompt COMPLET pour le distant (modele puissant)
        # Tronquer par sections plutot que couper le JSON brut (invalide)
        dossier_for_remote = dict(dossier)
        dossier_json = json.dumps(dossier_for_remote, indent=2, default=str, ensure_ascii=False)
        if len(dossier_json) > 28000:
            # Supprimer les sections les moins critiques par ordre de priorite
            for key_to_trim in ['discovery_context', 'archiviste', 'historical_analogies',
                                'corroboration', 'risk_context']:
                if key_to_trim in dossier_for_remote:
                    del dossier_for_remote[key_to_trim]
                    dossier_json = json.dumps(dossier_for_remote, indent=2, default=str, ensure_ascii=False)
                    if len(dossier_json) <= 28000:
                        break

        full_user_prompt = f"""## Dossier Trade-Bot — {dossier.get('asset_id', 'UNKNOWN')}
Date: {dossier.get('built_at', now)}
Profil de risque: {profile['label']} (confiance min: {profile['min_confidence']})

{dossier_json}

{RECOMMENDATION_FORMAT}

Analyse ce dossier et produis ta recommandation."""

        # Prompt CONDENSE pour le local (petit modele 2B)
        condensed = self._build_condensed_dossier(dossier)
        local_user_prompt = f"""## Analyse — {dossier.get('asset_id', 'UNKNOWN')}
Profil: {profile['label']} (confiance min: {profile['min_confidence']})

{condensed}

{LOCAL_RECOMMENDATION_FORMAT}

Analyse et produis ta recommandation JSON."""

        # ── Appel LLM (remote-first avec dossier COMPLET) ──────────────
        try:
            response = None

            # Strategie : tenter distant AVEC DOSSIER COMPLET d'abord
            remote = llm._get_remote() if hasattr(llm, '_get_remote') else None
            if remote:
                logger.info("[META] Appel distant avec dossier complet (%d chars)", len(full_user_prompt))
                try:
                    if llm._quota_gov:
                        if llm._quota_gov.try_consume_llm('tradebot_remote'):
                            response = remote.generate_structured(
                                system_prompt=SYSTEM_PROMPT,
                                user_prompt=full_user_prompt,
                                report_type='tradebot_analysis',
                            )
                        else:
                            logger.warning("[META] Budget distant epuise — fallback local")
                    else:
                        response = remote.generate_structured(
                            system_prompt=SYSTEM_PROMPT,
                            user_prompt=full_user_prompt,
                            report_type='tradebot_analysis',
                        )
                    if response and response.get('success'):
                        logger.info("[META] Decision obtenue via distant (provider=%s)", response.get('provider', '?'))
                except Exception as e:
                    logger.warning("[META] Erreur distant: %s — fallback local", e)
                    response = None

            # Fallback : local avec prompt CONDENSE si distant indisponible
            if not response or not response.get('success'):
                if hasattr(llm, '_is_local_up') and llm._is_local_up():
                    logger.info("[META] Fallback local avec prompt condense (%d chars)", len(condensed))
                    local_response = llm._try_local_structured(
                        LOCAL_SYSTEM_PROMPT, local_user_prompt, 'tradebot_analysis', None
                    )
                    if local_response and local_response.get('success'):
                        logger.info("[META] Decision obtenue via local (fallback)")
                        response = local_response

            if not response:
                response = {'success': False, 'error': 'Aucun LLM disponible', 'content': '', 'provider': None}

            if not response or not response.get('success'):
                error_msg = response.get('error', 'LLM call failed') if response else 'No response'
                return {
                    'analysis': None,
                    'recommendation': None,
                    'risk_profile': risk_profile,
                    'ghost_mode': GHOST_MODE,
                    'analyzed_at': now,
                    'model_used': response.get('model') if response else None,
                    'error': error_msg,
                }

            raw_text = response.get('text', response.get('content', ''))
            model_used = response.get('model', 'unknown')

            # ── Parser la recommandation JSON depuis le texte ────────────
            recommendation = self._extract_recommendation(raw_text)

            # ── Phase IV : Rebuttal loop pour BUY/SELL ───────────────────
            rebuttal_data = {}
            if recommendation and recommendation.get('action') in ('BUY', 'SELL'):
                rebuttal_data = self._run_rebuttal(
                    dossier, recommendation, raw_text, llm, model_used
                )
                if rebuttal_data.get('adjusted_recommendation'):
                    # Conserver les donnees avant/apres pour audit
                    recommendation['confidence_before_rebuttal'] = recommendation.get('confidence')
                    adjusted = rebuttal_data['adjusted_recommendation']
                    recommendation.update(adjusted)
                    recommendation['rebuttal_applied'] = True
                    recommendation['confidence_after_rebuttal'] = adjusted.get('confidence')
                elif rebuttal_data.get('has_evidence'):
                    # Evidence trouvee mais LLM n'a pas change → tracer
                    recommendation['rebuttal_applied'] = True
                    recommendation['confidence_before_rebuttal'] = recommendation.get('confidence')
                    recommendation['confidence_after_rebuttal'] = recommendation.get('confidence')

            # ── Appliquer le filtre profil de risque ─────────────────────
            if recommendation:
                recommendation = self._apply_risk_filter(recommendation, profile)

            return {
                'analysis': raw_text,
                'recommendation': recommendation,
                'rebuttal': rebuttal_data if rebuttal_data else None,
                'risk_profile': risk_profile,
                'ghost_mode': GHOST_MODE,
                'analyzed_at': now,
                'model_used': model_used,
                'error': None,
            }

        except Exception as e:
            logger.error("MetaAnalyst LLM error: %s", e, exc_info=True)
            return {
                'analysis': None,
                'recommendation': None,
                'risk_profile': risk_profile,
                'ghost_mode': GHOST_MODE,
                'analyzed_at': now,
                'model_used': None,
                'error': str(e),
            }

    def _extract_recommendation(self, text: str) -> Optional[Dict]:
        """Extrait le bloc JSON de recommandation depuis la reponse LLM."""
        # Chercher un bloc JSON dans le texte
        import re
        # Pattern: bloc ```json ... ``` ou { ... } standalone
        patterns = [
            r'```json\s*(\{[^`]+?\})\s*```',
            r'```\s*(\{[^`]+?\})\s*```',
            r'(\{[^{}]*"action"[^{}]*\})',
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.DOTALL)
            if match:
                try:
                    rec = json.loads(match.group(1))
                    if 'action' in rec:
                        return rec
                except (json.JSONDecodeError, IndexError):
                    continue
        logger.warning("Could not extract recommendation JSON from LLM response")
        return None

    def _run_rebuttal(self, dossier: Dict, initial_rec: Dict,
                       initial_analysis: str, llm, model_used: str) -> Dict:
        """
        Phase IV — Rebuttal loop code-enforced.
        Si le LLM recommande BUY/SELL, on cherche des preuves pour/contre
        via validate_hypothesis(), puis on re-soumet au LLM.

        Returns:
            {
                'has_evidence': bool,
                'supporting_count': int,
                'contradicting_count': int,
                'confidence_modifier': float,
                'adjusted_recommendation': dict or None,
                'rebuttal_skipped': str or None,
            }
        """
        result = {
            'has_evidence': False,
            'supporting_count': 0,
            'contradicting_count': 0,
            'confidence_modifier': 0.0,
            'adjusted_recommendation': None,
            'rebuttal_skipped': None,
        }

        try:
            from .tradebot_tools import validate_hypothesis

            asset_id = dossier.get('asset_id', 'UNKNOWN')
            trigger = dossier.get('trigger', {})
            trigger_reason = trigger.get('reason', '')
            asset_label = trigger.get('label', asset_id)
            asset_class = trigger.get('asset_class', '')

            # Construire l'hypothese a partir de la recommandation
            hypothesis = (
                f"{initial_rec.get('action', 'UNKNOWN')} {asset_label} "
                f"(confiance {initial_rec.get('confidence', 0):.0%}, "
                f"horizon {initial_rec.get('horizon', 'unknown')}). "
                f"Raison: {initial_rec.get('rationale', trigger_reason)}"
            )

            # Valider via les outils Archiviste
            evidence = validate_hypothesis(
                hypothesis=hypothesis,
                asset_label=asset_label,
                trigger_reason=trigger_reason,
                asset_class=asset_class or None,
            )

            result['has_evidence'] = evidence.get('has_evidence', False)
            result['supporting_count'] = len(evidence.get('supporting', []))
            result['contradicting_count'] = len(evidence.get('contradicting', []))
            result['confidence_modifier'] = evidence.get('confidence_modifier', 0.0)

            # Si pas d'evidence, pas de rebuttal
            if not evidence.get('has_evidence'):
                result['rebuttal_skipped'] = 'no_evidence'
                logger.info(
                    "[TRADEBOT] Rebuttal %s: aucun precedent trouve, pattern inedit",
                    asset_id
                )
                return result

            # Construire le prompt de rebuttal
            rebuttal_prompt = (
                f"## Rebuttal — Challenge de ta recommandation {asset_id}\n\n"
                f"Tu as recommande: **{initial_rec.get('action')}** "
                f"avec une confiance de {initial_rec.get('confidence', 0):.0%}.\n\n"
                f"L'Archiviste a trouve des precedents historiques :\n\n"
                f"{evidence.get('summary', '')}\n\n"
                f"Modificateur de confiance algorithmique: "
                f"{evidence.get('confidence_modifier', 0):+.0%}\n\n"
                f"**Instruction:** Reexamine ta recommandation a la lumiere "
                f"de ces precedents. Tu peux :\n"
                f"- CONFIRMER ton action avec la meme confiance ou une confiance ajustee\n"
                f"- REVISER ton action (ex: BUY → WATCH) si les preuves defavorables "
                f"sont convaincantes\n"
                f"- RENFORCER ta confiance si les preuves favorables sont solides\n\n"
                f"Reponds avec un JSON de recommandation ajustee au meme format.\n"
                f"{RECOMMENDATION_FORMAT}"
            )

            # 2eme appel LLM — le quota est maintenant géré dans HybridLLMService (fallback remote only)
            # 2eme appel LLM
            rebuttal_response = llm.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=rebuttal_prompt,
                report_type='tradebot_rebuttal',
            )

            if rebuttal_response and rebuttal_response.get('success'):
                rebuttal_text = rebuttal_response.get('text', rebuttal_response.get('content', ''))
                adjusted = self._extract_recommendation(rebuttal_text)
                if adjusted:
                    result['adjusted_recommendation'] = adjusted
                    logger.info(
                        "[TRADEBOT] Rebuttal %s: %s %.0f%% → %s %.0f%% "
                        "(sup=%d, con=%d, modifier=%+.0f%%)",
                        asset_id,
                        initial_rec.get('action'), initial_rec.get('confidence', 0) * 100,
                        adjusted.get('action'), adjusted.get('confidence', 0) * 100,
                        result['supporting_count'], result['contradicting_count'],
                        result['confidence_modifier'] * 100,
                    )
                else:
                    result['rebuttal_skipped'] = 'parse_failed'
                    logger.warning("[TRADEBOT] Rebuttal %s: parsing JSON echoue", asset_id)
            else:
                result['rebuttal_skipped'] = 'llm_failed'
                logger.warning("[TRADEBOT] Rebuttal %s: 2eme appel LLM echoue", asset_id)

        except Exception as e:
            result['rebuttal_skipped'] = f'error: {e}'
            logger.warning("[TRADEBOT] Rebuttal error: %s", e)

        return result

    def _apply_risk_filter(self, rec: Dict, profile: Dict) -> Dict:
        """Filtre la recommandation selon le profil de risque."""
        confidence = rec.get('confidence', 0)
        min_conf = profile.get('min_confidence', 0.6)

        if confidence < min_conf and rec.get('action') in ('BUY', 'SELL'):
            rec['original_action'] = rec['action']
            rec['action'] = 'WATCH'
            rec['filter_reason'] = (
                f"Confiance {confidence:.0%} < seuil {min_conf:.0%} "
                f"pour profil {profile['label']}"
            )

        rec['ghost_mode'] = GHOST_MODE
        return rec
