# Flask/oracle/scenario_generator.py
"""
P3 — Générateur de Scénarios (LLM + RAG)
À partir du score de tension DS et du contexte RAG, génère 3 scénarios
(optimiste / neutre / pessimiste) avec horizon 1/4/12 semaines.
"""

import json
import logging
import re
from datetime import datetime
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Seuil tension pour déclencher génération complète vs cache
TENSION_THRESHOLD_LLM = 0.60      # score > 0.60 → LLM systématique
TENSION_THRESHOLD_CACHE = 0.30    # score < 0.30 → réutiliser cache (économie tokens)


# ──────────────────────────────────────────────────────────────────────────────
# Contexte RAG
# ──────────────────────────────────────────────────────────────────────────────

def _build_rag_context(tension_score: float, domain_scores: dict,
                       snapshot: dict, rag_indexer=None) -> tuple:
    """
    Requête RAG sur les 3 signaux les plus actifs.
    Retourne (context_str, rag_used: bool).
    """
    rag_context = ""
    rag_used = False

    # Identifier les domaines mesurés les plus actifs (au-dessus de leur niveau habituel)
    hot_domains = {d: v for d, v in (domain_scores or {}).items()
                   if d in ('economic', 'supply', 'political', 'emotional') and v is not None}
    hot_topics = [k for k, v in sorted(hot_domains.items(), key=lambda x: x[1], reverse=True)
                  if v > 0.55][:2]

    topic_queries = {
        'economic':  'tensions économiques marchés financiers volatilité',
        'supply':    'perturbations approvisionnement fret détroits ports logistique',
        'political': 'conflits géopolitiques crises internationales tensions',
        'emotional': 'opinion publique sentiment social manifestations',
    }

    queries = [topic_queries.get(t, t) for t in hot_topics]
    if not queries:
        queries = ['tensions géopolitiques mondiales situation internationale']

    try:
        # Utiliser le RAGIndexer injecté (pré-chargé, BGE-M3 déjà en RAM)
        # ou en créer un nouveau en dernier recours
        indexer = rag_indexer
        if indexer is None:
            from Flask.rag_indexer import RAGIndexer
            indexer = RAGIndexer()

        all_results = []
        for query in queries[:2]:
            try:
                results = indexer.search(query, domains=None, k=5)
                if results:
                    all_results.extend(results)
            except Exception as e:
                logger.debug("[ORACLE:RAG] query '%s': %s", query, e)

        if all_results:
            seen = set()
            unique = []
            for r in all_results:
                content = r.get('content') or r.get('text', '')
                key = content[:80]
                if key not in seen:
                    seen.add(key)
                    unique.append(content[:300])

            rag_context = "\n---\n".join(unique[:5])
            rag_used = True
            logger.debug("[ORACLE:RAG] %d fragments récupérés", len(unique))

    except Exception as e:
        logger.debug("[ORACLE:RAG] indisponible: %s", e)

    return rag_context, rag_used


# ──────────────────────────────────────────────────────────────────────────────
# Prompt Engineering
# ──────────────────────────────────────────────────────────────────────────────

def _build_system_prompt() -> str:
    return """Tu es un analyste géopolitique expert au sein de la plateforme GEOPOL Analytics.
Tu produis des analyses prospectives structurées, factuelles et nuancées.
Tes réponses sont toujours en JSON valide, sans markdown ni texte en dehors du JSON."""


_DOMAIN_LINES = (('economic', 'Économique'), ('supply', 'Approvisionnement'), ('political', 'Politique'),
                 ('emotional', 'Émotionnel'), ('game_theory', 'Théorie des jeux'))


def _domain_line(name: str, label: str, domain_scores: dict, snapshot: dict) -> str:
    """Une ligne par domaine : composite et couverture, puis ses composantes mesurées (écart en σ à leur histoire)."""
    score = (domain_scores or {}).get(name)
    if score is None:
        return f"  {label:<17}: non mesuré"
    dom = snapshot.get(name) or {}
    cov = dom.get('coverage')
    parts = [f"{c.get('label') or n} {c['z']:+.1f}σ" for n, c in (dom.get('components') or {}).items()
             if c.get('status') == 'measured' and c.get('z') is not None]
    if name == 'game_theory' and dom.get('risk_level'):
        parts.append(f"risque le plus haut : {dom['risk_level']}")
    cov_str = f" (couverture {cov:.0%})" if isinstance(cov, (int, float)) else ''
    return f"  {label:<17}: {score:.2f}{cov_str}  " + ', '.join(parts)


def _build_user_prompt(fusion_result: dict, rag_context: str, snapshot: dict) -> str:
    tension    = fusion_result['tension_score']
    label      = fusion_result.get('tension_label', '')
    corr       = fusion_result.get('corroborations', [])
    contra     = fusion_result.get('contradictions', [])
    domain_scores = fusion_result.get('domain_scores', {})
    ts         = (fusion_result.get('timestamp') or datetime.now().isoformat())[:10]
    domain_block = '\n'.join(_domain_line(n, lbl, domain_scores, snapshot) for n, lbl in _DOMAIN_LINES)

    rag_block = ""
    if rag_context:
        rag_block = f"""
CONTEXTE DOCUMENTAIRE RÉCENT (RAG) :
{rag_context[:1200]}
"""

    # Pattern Engine — precedents valides
    pattern_block = ""
    try:
        from Flask.utils.redis_cache import redis_get as _rg_pattern
        conc = _rg_pattern('pattern:concordance:latest')
        if conc and conc.get('matches'):
            parts = ["PRÉCÉDENTS HISTORIQUES VALIDÉS (Pattern Engine) :"]
            for m in conc['matches'][:3]:
                avg_out = m.get('avg_outcome', {})
                parts.append(
                    f"  - {m.get('pattern_type')} (concordance={m.get('concordance_score', 0):.2f}, "
                    f"{m.get('chain_count', 0)} precedents) → S&P {avg_out.get('spy_change', '?')}%, "
                    f"VIX {avg_out.get('vix_change', '?')}, Gold {avg_out.get('gold_change', '?')}%"
                )
            parts.append("  Calibre les probabilites sur ces precedents reels.")
            pattern_block = "\n".join(parts) + "\n"
    except Exception:
        pass

    corr_str  = "\n".join(f"  - {c}" for c in corr)   or "  Aucune"
    contra_str = "\n".join(f"  - {c}" for c in contra) or "  Aucune"

    return f"""Date d'analyse : {ts}
Score de tension global (Dempster-Shafer) : {tension:.2f}/1.0 — {label}
Intervalle de croyance : [{fusion_result['ds_bel_tension']:.2f}, {fusion_result['ds_pl_tension']:.2f}]

SIGNAUX PAR DOMAINE (0,5 = niveau habituel de chaque source ; écarts en σ à leur propre histoire) :
{domain_block}

CORROBORATIONS (signaux convergents) :
{corr_str}

CONTRADICTIONS (signaux divergents) :
{contra_str}
{rag_block}{pattern_block}
Génère exactement le JSON suivant (sans texte autour) :
{{
  "scenarios": {{
    "optimiste": {{
      "description": "Scénario favorable — 2 phrases maximum.",
      "probability": <float entre 0.10 et 0.40>,
      "drivers": ["facteur 1", "facteur 2"],
      "horizon_1w": "évolution probable sur 1 semaine",
      "horizon_4w": "évolution probable sur 4 semaines",
      "horizon_12w": "évolution probable sur 12 semaines"
    }},
    "neutre": {{
      "description": "Scénario de continuité — 2 phrases maximum.",
      "probability": <float entre 0.30 et 0.60>,
      "drivers": ["facteur 1", "facteur 2"],
      "horizon_1w": "...",
      "horizon_4w": "...",
      "horizon_12w": "..."
    }},
    "pessimiste": {{
      "description": "Scénario de dégradation — 2 phrases maximum.",
      "probability": <float entre 0.10 et 0.50>,
      "drivers": ["facteur 1", "facteur 2"],
      "horizon_1w": "...",
      "horizon_4w": "...",
      "horizon_12w": "..."
    }}
  }},
  "key_risks": ["risque majeur 1", "risque majeur 2"],
  "key_opportunities": ["opportunité 1"],
  "analyst_note": "Note analytique courte (1 phrase)"
}}
Contrainte : la somme des probabilités doit être égale à 1.0."""


# ──────────────────────────────────────────────────────────────────────────────
# Fallback scénarios
# ──────────────────────────────────────────────────────────────────────────────

# ──────────────────────────────────────────────────────────────────────────────
# Générateur principal
# ──────────────────────────────────────────────────────────────────────────────

class ScenarioGenerator:
    """
    Génère 3 scénarios géopolitiques à partir du résultat de fusion DS.
    Utilise le LLM distant (OpenRouter) + RAG existant.
    Fallback vers scénarios statiques si LLM indisponible.
    """

    def generate(self, fusion_result: dict, snapshot: dict,
                 force_llm: bool = False, rag_indexer=None) -> dict:
        """
        Retourne le dict de scénarios complet.

        Paramètres :
          fusion_result : sortie de FusionEngine.fuse()
          snapshot      : sortie de SignalExtractor.extract()
          force_llm     : forcer appel LLM même si tension basse
        """
        tension = fusion_result.get('tension_score')
        conf    = fusion_result.get('confidence')
        if tension is None or conf is None:
            raise ValueError('fusion non disponible : aucun domaine mesuré, pas de scénario')
        ts      = fusion_result.get('timestamp') or datetime.now().isoformat()

        # Décider si on appelle le LLM — seuil adaptatif via Redis (S3.2)
        _conf_threshold = 0.65
        try:
            from Flask.utils.redis_cache import redis_get
            _stored = redis_get('oracle:confidence_threshold')
            if _stored is not None:
                _conf_threshold = float(_stored)
        except Exception:
            pass
        use_llm = force_llm or (tension >= TENSION_THRESHOLD_LLM) or (conf >= _conf_threshold)

        # Récupérer le contexte RAG (indexer injecté depuis oracle_tasks → BGE-M3 déjà en RAM)
        rag_context, rag_used = _build_rag_context(
            tension,
            fusion_result.get('domain_scores', {}),
            snapshot,
            rag_indexer=rag_indexer,
        )

        # Enrichissement temporel cross-module (Archiviste V5)
        try:
            from Flask.utils.temporal_helper import fetch_temporal_context, format_for_oracle
            _domains = {d: v for d, v in (fusion_result.get('domain_scores') or {}).items() if v is not None}
            _top = max(_domains, key=_domains.get) if _domains else 'geopolitique'
            _tq = fetch_temporal_context(f"{_top} tension mondiale", days=30)
            _tq_text = format_for_oracle(_tq)
            if _tq_text:
                rag_context = (rag_context + "\n\n" + _tq_text) if rag_context else _tq_text
        except Exception:
            pass

        # Enrichissement chaines causales (mecanismes Boyer + crises historiques)
        chains_referenced = []
        try:
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
            _chain_db = ArchivisteDatabaseV4()
            _domains = {d: v for d, v in (fusion_result.get('domain_scores') or {}).items() if v is not None}
            _top_domain = max(_domains, key=_domains.get) if _domains else 'economic'

            # Requete large : toutes les chaines > 0.70 confiance
            _chains = _chain_db.search_causal_chains(
                min_confidence=0.70, limit=5
            )
            # Affiner : si tension haute, chercher aussi par domaine dominant
            if tension >= 0.50 and _top_domain:
                _domain_chains = _chain_db.search_causal_chains(
                    cause_keyword=_top_domain, min_confidence=0.60, limit=3
                )
                _seen = {c['chain_id'] for c in _chains}
                for dc in _domain_chains:
                    if dc['chain_id'] not in _seen:
                        _chains.append(dc)

            if _chains:
                chain_parts = ["MECANISMES CAUSAUX HISTORIQUES (Boyer) :"]
                for c in _chains[:5]:
                    examples = c.get('historical_examples', [])
                    ex_str = f" — ex: {', '.join(examples[:2])}" if examples else ""
                    chain_parts.append(
                        f"  - [{c.get('mechanism', '?')}] {c.get('cause', '')} -> {c.get('effect', '')}"
                        f" (confiance {c.get('confidence', 0):.0%}{ex_str})"
                    )
                chain_parts.append("  Ancre tes scenarios sur ces mecanismes si pertinents.")
                chain_block = "\n".join(chain_parts) + "\n"
                rag_context = (rag_context + "\n\n" + chain_block) if rag_context else chain_block
                chains_referenced = [c.get('chain_id') for c in _chains[:5]]
                logger.info("[ORACLE:P3] %d chaines causales injectees (top=%s)", len(chains_referenced), _top_domain)
        except Exception as _ce:
            logger.debug("[ORACLE:P3] Chaines causales indisponibles: %s", _ce)

        scenarios_data = None
        llm_model = ''

        if use_llm:
            try:
                system_prompt = _build_system_prompt()
                user_prompt   = _build_user_prompt(fusion_result, rag_context, snapshot)

                from Flask.services.remote_llm_service import RemoteLLMService
                llm = RemoteLLMService()
                response = llm.generate_structured(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    report_type='oracle',
                    max_tokens=1024,
                    temperature=0.4,
                )
                llm_model = response.get('model', response.get('provider', ''))

                if response.get('success') and response.get('content'):
                    content = response['content'].strip()
                    # Extraire le JSON depuis la réponse
                    json_match = re.search(r'\{[\s\S]*\}', content)
                    if json_match:
                        parsed = json.loads(json_match.group(0))
                        if 'scenarios' in parsed:
                            scenarios_data = parsed
                            logger.info(
                                "[ORACLE:P3] Scénarios LLM générés (modèle=%s tension=%.2f)",
                                llm_model, tension
                            )

            except Exception as e:
                logger.warning("[ORACLE:P3] LLM indisponible: %s — fallback statique", e)

        # Sans réponse du modèle de langue (non sollicité, indisponible ou illisible) : aucun scénario. Les scénarios écrits
        # d'avance selon le seul seuil de tension (probabilités 0,22 / 0,45 / 0,33, moteurs « dialogue multilatéral »…)
        # ne sont plus publiés (S7 de l'audit du site en ligne, décision de l'auteur du 21/12/2026) ; les croyances de
        # Dempster-Shafer, mesurées, restent publiées.
        scenarios_status, scenarios_reason = 'llm', None
        if scenarios_data is None:
            scenarios_status = 'unavailable'
            scenarios_reason = ('modèle de langue non sollicité (tension et confiance sous les seuils)' if not use_llm
                                else 'modèle de langue indisponible ou réponse illisible')
            scenarios_data = {'scenarios': {}, 'key_risks': [], 'key_opportunities': [],
                              'analyst_note': f'Scénarios non disponibles : {scenarios_reason}.'}
            llm_model = None
            logger.info("[ORACLE:P3] Pas de scénario : %s (tension=%.2f)", scenarios_reason, tension)

        # Normaliser les probabilités publiées (somme 1) ; une probabilité absente reste absente, jamais 0
        scen = scenarios_data.get('scenarios') or {}
        if not isinstance(scen, dict):
            scen = {}
        _probs = {k: v.get('probability') for k, v in scen.items()
                  if isinstance(v, dict) and isinstance(v.get('probability'), (int, float))
                  and not isinstance(v.get('probability'), bool)}
        prob_sum = sum(_probs.values())
        if prob_sum > 0 and abs(prob_sum - 1.0) > 0.05:
            for k, p in _probs.items():
                scen[k]['probability'] = round(p / prob_sum, 3)

        # ── Double validation : scoring statistique des scénarios LLM ─────
        # predict_scenario() utilise le modèle calibré P5 (LogisticRegression)
        # pour prédire indépendamment le scénario le plus probable.
        # Si le modèle statistique diverge du LLM → signal de prudence.
        stat_predicted = None
        stat_divergence = False
        try:
            from Flask.oracle.lora_trainer import predict_scenario
            domain_scores = fusion_result.get('domain_scores', {})
            stat_predicted = predict_scenario(
                eco=domain_scores.get('economic'),
                sup=domain_scores.get('supply'),
                pol=domain_scores.get('political'),
                emo=domain_scores.get('emotional'),
                gt=domain_scores.get('game_theory'),
                bel=fusion_result.get('ds_bel_tension'),
                pl=fusion_result.get('ds_pl_tension'),
                conf=conf,
                pred_tension=tension,
            )
            if stat_predicted and _probs:
                # Identifier le scénario LLM dominant (proba max, parmi les probabilités publiées)
                llm_dominant = max(_probs, key=_probs.get)
                stat_divergence = (stat_predicted != llm_dominant)
                if stat_divergence:
                    logger.info(
                        "[ORACLE:P3] DIVERGENCE stat=%s vs LLM=%s — confiance reduite",
                        stat_predicted, llm_dominant
                    )
                else:
                    logger.info(
                        "[ORACLE:P3] Convergence stat+LLM → %s", stat_predicted
                    )
        except Exception as _ps_err:
            logger.debug("[ORACLE:P3] predict_scenario indisponible: %s", _ps_err)

        result = {
            'timestamp':         ts,
            'tension_score':     tension,
            'tension_label':     fusion_result.get('tension_label', 'Modérée'),
            'tension_color':     fusion_result.get('tension_color', '#eab308'),
            'confidence':        conf,
            'horizon_weeks':     [1, 4, 12],
            'scenarios':         scen,
            'key_risks':         scenarios_data.get('key_risks', []),
            'key_opportunities': scenarios_data.get('key_opportunities', []),
            'analyst_note':      scenarios_data.get('analyst_note', ''),
            'corroborations':    fusion_result.get('corroborations', []),
            'contradictions':    fusion_result.get('contradictions', []),
            'domain_scores':     fusion_result.get('domain_scores', {}),
            'ds_bel_tension':    fusion_result.get('ds_bel_tension'),
            'ds_pl_tension':     fusion_result.get('ds_pl_tension'),
            'ds_bel_stable':     fusion_result.get('ds_bel_stable'),
            'ds_pl_stable':      fusion_result.get('ds_pl_stable'),
            'llm_model':         llm_model,
            'scenarios_status':  scenarios_status,
            'scenarios_reason':  scenarios_reason,
            'rag_used':          rag_used,
            'chains_referenced': chains_referenced,
            'sources_used':      fusion_result.get('sources_used', []),
            'data_quality':      fusion_result.get('data_quality'),
            'domain_coverage':   fusion_result.get('domain_coverage', {}),
            # Double validation statistique (P5 calibration)
            'stat_predicted':    stat_predicted,
            'stat_divergence':   stat_divergence,
        }
        return result
