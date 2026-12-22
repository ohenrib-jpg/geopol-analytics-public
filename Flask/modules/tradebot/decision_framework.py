"""
Trade-Bot P0 — Decision Framework
Couche intermediaire entre ContextBuilder et MetaAnalyst.

Integre les trois piliers du moteur d'intelligence :
1. Chaines de causalite (OMEGA graph + report causal chains)
   → amplitudes et frequences des consequences
2. Theorie des jeux Von Neumann/Nash (Game Theory module)
   → equilibres strategiques sur 4 scenarios geopolitiques
3. Dempster-Shafer (Oracle + Game Theory)
   → croyances/plausibilites calibrees, gestion de l'inconnu

Consomme egalement les rapports IA generes comme le ferait
un trader humain lisant ses analyses avant de decider.
"""

import json
import logging
import os
from datetime import datetime
from typing import Dict, List, Optional

from Flask.lib import facteur_z
from ...fluxStrategiques.gdelt_severity import measured_score, measured_tone

logger = logging.getLogger(__name__)

from .utils import safe_json as _safe_json, safe_float as _safe_float
from .config import yf_cache_key as _yf_cache_key


# ── Mapping scenarios geopolitiques → actifs impactes ───────────────────────
# Chaque scenario Game Theory a des consequences directes sur certains actifs
SCENARIO_ASSET_IMPACT = {
    'ormuz': {
        'description': 'Detroit d\'Ormuz — transit petrolier mondial',
        'primary': ['BRENT', 'WTI', 'NAT_GAS'],
        'secondary': ['GOLD', 'SILVER', 'EUR_USD', 'EUR_JPY'],
        'inverse': ['SP500', 'NASDAQ', 'DOW'],
        'transmission': 'Blocage → choc offre energie → inflation → risk-off',
    },
    'red_sea': {
        'description': 'Mer Rouge / Suez — logistique mondiale',
        'primary': ['BRENT', 'WTI'],
        'secondary': ['WHEAT', 'COFFEE', 'COPPER'],
        'inverse': ['SP500', 'CAC40', 'DAX'],
        'transmission': 'Perturbation → hausse fret → inflation importee → stress supply chain',
    },
    'taiwan': {
        'description': 'Taiwan — semiconducteurs mondiaux',
        'primary': ['TSM', 'SOXX', 'NASDAQ'],
        'secondary': ['NVDA', 'SP500', 'HSI', 'CSI300'],
        'inverse': [],
        'transmission': 'Escalade → rupture supply semi → choc tech mondial',
    },
    'kashmir': {
        'description': 'Cachemire — risque nucleaire regional',
        'primary': ['GOLD', 'SILVER'],
        'secondary': ['BRENT', 'WTI', 'EUR_USD'],
        'inverse': ['SP500', 'NASDAQ', 'NIKKEI'],
        'transmission': 'Escalade → flight-to-safety → or/argent, sell equities',
    },
    'china_triple_leverage': {
        'description': 'Triple levier chinois — energie + terres rares + IA',
        # Levier 1 : reserves petrolieres strategiques + charbon + petrole russe/iranien a prix casse
        # Levier 2 : monopole terres rares (gallium, germanium, antimoine) — restriction prevue nov 2026
        # Levier 3 : modeles IA 6x moins chers (DeepSeek/Qwen) = avantage competitif mass market
        'primary': ['REMX', 'LIT', 'GOLD', 'WTI', 'BRENT'],
        'secondary': ['COPPER', 'URA', 'SILVER', 'NAT_GAS', 'WHEAT'],
        'inverse': ['NASDAQ', 'SOXX', 'NVDA', 'TSM', 'SP500'],
        'transmission': (
            'Restriction terres rares → rupture supply semi-conducteurs occidentaux → '
            'hausse matieres strategiques + or (hedge) → '
            'chute tech US/TW (SOXX, NVDA, TSM dependants des inputs CN). '
            'Petrole : CN accumule discretement via tankers sanctionnes (AIS shadow fleet) '
            '→ reserves strategiques pleines → arme de negociation OPEC+. '
            'IA : cout token 6x inferieur (DeepSeek R1/V3) → avantage mass market CN → '
            'erosion marges GAFAM sur inference.'
        ),
        'indicators': {
            'comtrade_rare_earths': 'HS 2846 — exports CN vers US/EU en baisse',
            'ais_shadow_fleet': 'Tankers sanctionnes IR/RU/VE vers ports CN',
            'akshare_rare_earth_prices': 'Prix gallium/germanium/antimoine Sina',
            'fred_spr': 'US Strategic Petroleum Reserve (WTTSTUS1)',
            'fred_cn_oil_imports': 'COMTRADE HS 2709 CN imports (accumulation)',
            'gdelt_restriction_narrative': 'GDELT tone sur "rare earth export ban"',
        },
        'trigger_events': [
            'Annonce restriction export terres rares par Beijing',
            'Sanctions US sur semiconducteurs CN (escalade)',
            'Hausse >30% prix gallium/germanium en 30 jours',
            'SPR US en baisse + imports CN en hausse simultanee',
        ],
    },
}


class DecisionFramework:
    """
    Construit la couche decisionnelle du dossier Trade-Bot.
    Lit Oracle, Game Theory, Rapports IA — zero appel API.
    """

    def build(self, asset_id: str, rc, reports_dir: str = None,
              db_manager=None) -> Dict:
        """
        Assemble la section decision_framework pour un actif.

        Args:
            asset_id: identifiant actif (GOLD, SP500, etc.)
            rc: connexion Redis
            reports_dir: chemin vers instance/reports/ (optionnel)
            db_manager: pool PostgreSQL (optionnel)

        Returns:
            Section decision_framework du dossier
        """
        return {
            'omega_direction': self._build_omega_direction(asset_id, rc),
            'oracle': self._build_oracle(rc),
            'game_theory': self._build_game_theory(asset_id, rc),
            'causal_intelligence': self._build_causal_intelligence(rc, db_manager),
            'reports_digest': self._build_reports_digest(rc, reports_dir),
            'asset_exposure': self._compute_asset_exposure(asset_id, rc),
            'strategic_materials': self._build_strategic_materials(asset_id, rc),
            'super_cycle': self._detect_super_cycle(asset_id, rc),
            'flux_intelligence': self._build_flux_intelligence(asset_id, rc),
            'geopolitical_context': self._build_geopolitical_context(rc),
            'monetary_context': self._build_monetary_context(rc),
        }

    # ── 0. Direction OMEGA (methodologie §5.7) ──────────────────────────
    # Le sens vient du moteur d'intelligence : appreciation calculee a chaque
    # reconstruction du graphe (Flask/lib/omega_directions.py).

    def _build_omega_direction(self, asset_id: str, rc) -> Dict:
        data = _safe_json(rc.get('omega:directions'))
        if not data:
            return {'available': False, 'reason': 'omega_directions_absent'}
        entry = (data.get('assets') or {}).get(asset_id)
        if not entry:
            return {'available': False, 'reason': 'actif_non_ancre'}
        return {
            'available': True,
            'computed_at': data.get('computed_at'),
            'orientation': (data.get('orientation') or {}).get('value'),
            **entry,
        }

    # ── 1. Oracle : DS croyances + scenarios probabilises ───────────────

    def _build_oracle(self, rc) -> Dict:
        """
        Lit oracle:adjusted (Phase II auto-correction) en priorite,
        fallback oracle:latest pour retrocompatibilite.
        Produit des intervalles de croyance [Bel, Pl] pour tension et stabilite.
        """
        oracle = _safe_json(rc.get('oracle:adjusted'))
        if not oracle:
            oracle = _safe_json(rc.get('oracle:latest'))
        if not oracle:
            return {'available': False}

        # Intervalles DS — le nerf de guerre pour la prise de decision
        bel_tension = _safe_float(oracle.get('ds_bel_tension'), 0)
        pl_tension = _safe_float(oracle.get('ds_pl_tension'), 0)
        bel_stable = _safe_float(oracle.get('ds_bel_stable'), 0)
        pl_stable = _safe_float(oracle.get('ds_pl_stable'), 0)

        # L'ignorance = pl - bel (ce qu'on ne sait pas)
        ignorance_tension = pl_tension - bel_tension
        ignorance_stable = pl_stable - bel_stable

        # Scénarios publiés par l'Oracle (S7 de l'audit du site en ligne) : seulement ceux qui existent, leur texte lu
        # dans « description » (avant : « title » et « body », absents, donc toujours vides), une probabilité absente
        # reste absente (avant : 0) ; sans scénario, la raison de l'Oracle
        scenarios = oracle.get('scenarios') if isinstance(oracle.get('scenarios'), dict) else {}
        scenario_summary = {}
        for sname in ('optimiste', 'neutre', 'pessimiste'):
            s = scenarios.get(sname)
            if not isinstance(s, dict):
                continue
            scenario_summary[sname] = {
                'title': sname,
                'probability': _safe_float(s.get('probability')),
                'body': (s.get('description') or '')[:500],
                'drivers': [d for d in (s.get('drivers') or []) if isinstance(d, str)][:5],
            }

        # Poids auto-calibres des domaines
        source_weights = _safe_json(rc.get('oracle:source_weights'))

        return {
            'available': True,
            'tension_score': _safe_float(oracle.get('tension_score')),
            'confidence': _safe_float(oracle.get('confidence')),
            'ds_intervals': {
                'tension': {
                    'belief': round(bel_tension, 4),
                    'plausibility': round(pl_tension, 4),
                    'ignorance': round(ignorance_tension, 4),
                },
                'stable': {
                    'belief': round(bel_stable, 4),
                    'plausibility': round(pl_stable, 4),
                    'ignorance': round(ignorance_stable, 4),
                },
                'interpretation': self._interpret_ds_intervals(
                    bel_tension, pl_tension, bel_stable, pl_stable
                ),
            },
            'scenarios': scenario_summary,
            'scenarios_status': 'available' if scenario_summary else 'unavailable',
            'scenarios_reason': None if scenario_summary else (oracle.get('scenarios_reason')
                                                               or 'aucun scénario publié par l\'Oracle'),
            'corroborations': (oracle.get('corroborations') or [])[:5],
            'contradictions': (oracle.get('contradictions') or [])[:5],
            'source_weights': {
                'economic': _safe_float((source_weights or {}).get('economic')),
                'political': _safe_float((source_weights or {}).get('political')),
                'emotional': _safe_float((source_weights or {}).get('emotional')),
            } if source_weights else None,
            'llm_model': oracle.get('llm_model'),
            'timestamp': oracle.get('timestamp'),
            # Phase II — auto-correction
            'bias_corrected': oracle.get('bias_corrected', False),
            'raw_tension': _safe_float(oracle.get('raw_tension')),
            'domain_precision': oracle.get('domain_precision'),
        }

    def _interpret_ds_intervals(self, bel_t, pl_t, bel_s, pl_s) -> str:
        """Interpretation humaine des intervalles DS pour le LLM."""
        ign_t = pl_t - bel_t
        ign_s = pl_s - bel_s

        if bel_t > 0.6:
            base = "Forte certitude de tension"
        elif bel_t > 0.4:
            base = "Tension probable"
        elif bel_s > 0.6:
            base = "Forte certitude de stabilite"
        elif bel_s > 0.4:
            base = "Stabilite probable"
        else:
            base = "Situation ambigue"

        if max(ign_t, ign_s) > 0.4:
            base += " — MAIS forte ignorance (donnees insuffisantes ou contradictoires)"
        elif max(ign_t, ign_s) > 0.2:
            base += " — incertitude moderee"
        else:
            base += " — signaux convergents"

        return base

    # ── 2. Game Theory : Nash + DS par scenario geopolitique ────────────

    def _build_game_theory(self, asset_id: str, rc) -> Dict:
        """
        Lit les 4 scenarios Game Theory.
        Pour chaque scenario, extrait :
        - Equilibre Nash (strategies dominantes)
        - Croyances DS (escalation belief/plausibility)
        - Delta signaux (deviation = alerte)
        - Pertinence pour l'actif courant
        """
        scenarios_keys = {
            'ormuz': 'game_theory:ormuz:latest',
            'red_sea': 'game_theory:red_sea:latest',
            'taiwan': 'game_theory:taiwan:latest',
            'kashmir': 'game_theory:kashmir:latest',
            'china_triple_leverage': 'game_theory:china_triple_leverage:latest',
        }

        result = {'available': False, 'scenarios': {}}
        any_available = False

        for scenario_id, redis_key in scenarios_keys.items():
            gt = _safe_json(rc.get(redis_key))
            if not gt:
                result['scenarios'][scenario_id] = {'available': False}
                continue

            any_available = True
            impact = SCENARIO_ASSET_IMPACT.get(scenario_id, {})

            # Pertinence pour cet actif
            relevance = 'none'
            if asset_id in impact.get('primary', []):
                relevance = 'primary'
            elif asset_id in impact.get('secondary', []):
                relevance = 'secondary'
            elif asset_id in impact.get('inverse', []):
                relevance = 'inverse'

            # Extraire les metriques cles
            esc_belief = _safe_float(gt.get('escalation_belief'), 0)
            esc_plaus = _safe_float(gt.get('escalation_plausibility'), 0)
            ds_conf = _safe_float(gt.get('ds_confidence'), 0)
            ds_ign = _safe_float(gt.get('ds_ignorance'), 0)

            # Delta signaux : deviation > 0.2 = acteur devie du Nash
            delta_signals = gt.get('delta_signals', {})
            deviating_actors = {
                k: v for k, v in delta_signals.items()
                if isinstance(v, (int, float)) and abs(v) > 0.15
            }

            result['scenarios'][scenario_id] = {
                'available': True,
                'label': gt.get('label', scenario_id),
                'overall_risk': gt.get('overall_risk', 'unknown'),
                'relevance_to_asset': relevance,
                'transmission': impact.get('transmission', ''),
                'nash_equilibrium': {
                    'game_value': _safe_float(gt.get('game_value')),
                    'row_actor': gt.get('row_actor'),
                    'col_actor': gt.get('col_actor'),
                    'row_strategy': gt.get('row_dominant_strategy'),
                    'col_strategy': gt.get('col_dominant_strategy'),
                },
                'dempster_shafer': {
                    'escalation_belief': round(esc_belief, 4),
                    'escalation_plausibility': round(esc_plaus, 4),
                    'ignorance': round(ds_ign, 4),
                    'confidence': round(ds_conf, 4),
                    'robust_interval': gt.get('robust_interval'),
                },
                'delta_signals': delta_signals,
                'deviating_actors': deviating_actors,
                'projections': (gt.get('projections') or [])[:3],
                'timestamp': gt.get('timestamp'),
                # S3b : part des sources de preuve observees et sources absentes (le LLM sait sur quoi repose le
                # scenario ; le moteur v2 l'affaiblit d'autant)
                'data_coverage': _safe_float(gt.get('data_coverage')),
                'missing_sources': (gt.get('missing_sources') or [])[:8],
            }

        result['available'] = any_available

        # Synthese : quel scenario est le plus critique pour cet actif ?
        if any_available:
            result['asset_relevant_scenarios'] = self._rank_scenarios_for_asset(
                asset_id, result['scenarios']
            )

        return result

    def _rank_scenarios_for_asset(self, asset_id: str,
                                   scenarios: Dict) -> List[Dict]:
        """Classe les scenarios par pertinence et risque pour cet actif."""
        ranked = []
        relevance_weight = {'primary': 3, 'secondary': 2, 'inverse': 1.5, 'none': 0}

        for sid, sdata in scenarios.items():
            if not sdata.get('available'):
                continue
            rel = sdata.get('relevance_to_asset', 'none')
            if rel == 'none':
                continue

            esc_bel = sdata.get('dempster_shafer', {}).get('escalation_belief', 0)
            risk_map = {'critical': 5, 'high': 4, 'elevated': 3, 'moderate': 2, 'low': 1}
            # Un risque indéterminé ou absent n'est pas classé (avant le 12/12/2026, il valait « low »)
            risk_score = risk_map.get(sdata.get('overall_risk'))
            if risk_score is None:
                continue

            # Score composite : risque * pertinence * croyance escalade
            composite = risk_score * relevance_weight[rel] * (1 + esc_bel)

            ranked.append({
                'scenario': sid,
                'relevance': rel,
                'risk_level': sdata.get('overall_risk'),
                'escalation_belief': esc_bel,
                'composite_score': round(composite, 2),
                'transmission': sdata.get('transmission', ''),
            })

        ranked.sort(key=lambda x: x['composite_score'], reverse=True)
        return ranked

    # ── 3. Intelligence causale : chaines + reseau OMEGA ────────────────

    def _build_causal_intelligence(self, rc, db_manager=None) -> Dict:
        """
        Lit les chaines causales extraites des rapports IA
        + le reseau OMEGA (noeuds + liens ponderes).
        Enrichit chaque chaine avec sa fiabilite bayesienne apprise
        (table PG tradebot_causal_reliability, via causal_learning).
        """
        result = {
            'causal_chains': {'available': False},
            'omega_network': {'available': False},
        }

        # Chaines causales des rapports IA
        chains_raw = _safe_json(rc.get('omega:report_causal_chains'))
        if chains_raw:
            chains = chains_raw.get('causal_chains', [])

            # Normaliser en preservant chain_id = cle de jointure fiabilite
            normalized = []
            for c in chains[:10]:
                normalized.append({
                    'cause': c.get('cause', ''),
                    'effect': c.get('effect', ''),
                    'confidence': c.get('confidence', ''),
                    'confidence_score': _safe_float(
                        c.get('confidence_score'), 0.5
                    ),
                    'chain_id': c.get('chain_id', ''),
                })

            # Fiabilite apprise depuis PostgreSQL
            chain_ids = [c['chain_id'] for c in normalized if c.get('chain_id')]
            reliability_map = self._load_chain_reliability(chain_ids, db_manager)

            # Enrichissement bayesien (mutate normalized : ajoute 'reliability')
            from .causal_learning import assess_chains_with_reliability
            assessment = assess_chains_with_reliability(normalized, reliability_map)

            # Exposer explicitement la fiabilite retenue + sa source
            for c in normalized:
                c['learned_reliability'] = round(
                    c.get('reliability', c.get('confidence_score', 0.5)), 3
                )
                c['reliability_source'] = (
                    'learned' if c.get('chain_id') in reliability_map
                    else 'archiviste'
                )

            result['causal_chains'] = {
                'available': True,
                'count': len(normalized),
                'chains': normalized,
                'signal': assessment.get('signal', 'neutral'),
                'avg_reliability': assessment.get('avg_reliability', 0.0),
                'min_reliability': assessment.get('min_reliability', 0.0),
                'conflict_ratio': assessment.get('conflict_ratio', 1.0),
                'decisive': assessment.get('decisive', False),
                'report_type': chains_raw.get('report_type', ''),
                'date': chains_raw.get('dateCreated', ''),
            }

        # Reseau OMEGA — structure causale (noeuds + liens)
        graph = _safe_json(rc.get('omega:network_graph'))
        if graph:
            nodes = graph.get('nodes', [])
            links = graph.get('links', [])
            meta = graph.get('meta', {})

            # Extraire les noeuds critiques (score eleve)
            critical_nodes = sorted(
                [n for n in nodes if isinstance(n, dict)],
                key=lambda n: n.get('score', n.get('weight', 0)),
                reverse=True
            )[:10]

            # Extraire les liens les plus forts
            strong_links = sorted(
                [l for l in links if isinstance(l, dict)],
                key=lambda l: l.get('weight', l.get('strength', 0)),
                reverse=True
            )[:10]

            result['omega_network'] = {
                'available': True,
                'total_nodes': len(nodes),
                'total_links': len(links),
                'critical_nodes': [
                    {
                        'id': n.get('id', n.get('name', '')),
                        'label': n.get('label', n.get('name', '')),
                        'score': n.get('score', n.get('weight', 0)),
                        'category': n.get('category', n.get('group', '')),
                    }
                    for n in critical_nodes
                ],
                'strongest_links': [
                    {
                        'source': l.get('source', ''),
                        'target': l.get('target', ''),
                        'weight': l.get('weight', l.get('strength', 0)),
                        'type': l.get('type', l.get('label', '')),
                    }
                    for l in strong_links
                ],
                'meta': {
                    k: meta[k] for k in ('risk_level', 'direction', 'timestamp')
                    if k in meta
                } if meta else {},
            }

        # Brief de situation de DS_Agent (4 phrases) : lu ici par le moteur v1, et par l'arbitre du moteur v2 dans son
        # extrait du dossier (arbiter_v2.build_prompt). Sans `brief_fr`, il est absent et le dit : la cle peut ne porter
        # qu'une ligne d'etat (repli de ds_agent_tasks) ou avoir expire (2 h). Q12 de l'audit satellite (11/12/2026).
        ds_brief = _safe_json(rc.get('omega:ds_agent_report'))
        ds_brief = ds_brief if isinstance(ds_brief, dict) else None
        ds_text = ((ds_brief or {}).get('brief_fr') or '').strip()
        if ds_text:
            result['ds_agent_brief'] = {
                'available': True,
                'brief_fr': ds_text[:500],
                'timestamp': ds_brief.get('timestamp'),
            }
        else:
            result['ds_agent_brief'] = {
                'available': False,
                'reason': ('aucun brief DS_Agent de moins de 2 h' if ds_brief is None else
                           'le dernier rapport DS_Agent ne porte pas de brief (brief_fr absent)'),
                'timestamp': (ds_brief or {}).get('timestamp'),
            }

        return result

    def _load_chain_reliability(self, chain_ids, db_manager=None) -> Dict[str, float]:
        """Charge {chain_id: reliability} depuis PostgreSQL.

        Reutilise db_manager (pool existant) si fourni, sinon ouvre une
        connexion via DATABASE_URL (meme schema que algo_decider).
        Fail-open : retourne {} en cas d'echec — les chaines retombent
        alors sur confidence_score de l'Archiviste.
        """
        if not chain_ids:
            return {}
        try:
            if db_manager is not None:
                from .causal_learning import get_chains_reliability_batch
                return get_chains_reliability_batch(db_manager, chain_ids)

            if not os.environ.get('DATABASE_URL', ''):
                return {}
            from .pg import cursor
            with cursor() as cur:                    # pool du Trade-Bot, delais bornes (A05)
                cur.execute("SELECT chain_id, reliability FROM tradebot_causal_reliability WHERE chain_id = ANY(%s)",
                            (list(chain_ids),))
                return {r['chain_id']: float(r['reliability']) for r in cur.fetchall()}
        except Exception as e:
            logger.debug("[DECISION_FRAMEWORK] reliability lookup skip: %s", e)
            return {}

    # ── 4. Rapports IA : syntheses pre-digerees ─────────────────────────

    def _build_reports_digest(self, rc, reports_dir: str = None) -> Dict:
        """
        Lit les derniers rapports IA generes (fichiers disque)
        + le rapport Investo quotidien (Redis).
        Le Trade-Bot les consomme comme un trader lit ses analyses.
        """
        result = {
            'strategic_reports': [],
            'investo_report': {'available': False},
        }

        # Rapports strategiques depuis le disque
        if reports_dir is None:
            reports_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                'instance', 'reports'
            )

        for domain in ('economique-strategique', 'geopolitique-securite'):
            report_path = os.path.join(reports_dir, f'latest_{domain}.json')
            try:
                if os.path.exists(report_path):
                    with open(report_path, 'r', encoding='utf-8') as f:
                        report = json.load(f)

                    # Extraire le texte brut (sans HTML)
                    content = report.get('content', report.get('report', ''))
                    if isinstance(content, str):
                        # Nettoyer le HTML basique
                        import re
                        text = re.sub(r'<[^>]+>', ' ', content)
                        text = re.sub(r'\s+', ' ', text).strip()
                        # Tronquer a 3000 chars (suffisant pour le LLM)
                        text = text[:3000]
                    else:
                        text = ''

                    result['strategic_reports'].append({
                        'domain': domain,
                        'generated_at': report.get('generated_at',
                                                    report.get('timestamp', '')),
                        'model': report.get('model', ''),
                        'digest': text,
                        'available': bool(text),
                    })
            except Exception as e:
                logger.debug("Report read failed %s: %s", domain, e)

        # Rapport Investo quotidien depuis Redis
        investo_reports = rc.get('investo:reports:history')
        if investo_reports:
            try:
                if isinstance(investo_reports, bytes):
                    investo_reports = investo_reports.decode('utf-8', errors='replace')
                reports_list = json.loads(investo_reports)
                if isinstance(reports_list, list) and reports_list:
                    # Le plus recent en tete (_store_report insere en 0). Le service
                    # ecrit 'content' (markdown) et 'generated' : 'report_html' et
                    # 'generated_at' n'existaient pas → rapport jamais transmis
                    latest = reports_list[0] if isinstance(reports_list[0], dict) else {}
                    raw = latest.get('content') or latest.get('report_html') or ''
                    if raw:
                        import re
                        text = re.sub(r'<[^>]+>', ' ', raw)
                        text = re.sub(r'\s+', ' ', text).strip()[:2000]
                        result['investo_report'] = {
                            'available': True,
                            'digest': text,
                            'topic': latest.get('topic', ''),
                            'generated_at': latest.get('generated') or latest.get('generated_at', ''),
                        }
            except Exception as e:
                logger.debug("Investo report read failed: %s", e)

        # Insight quotidien Investo (court)
        insight = _safe_json(rc.get('investo:insight:daily'))
        # model 'fallback' : texte d'attente (« Briefing IA en cours... »), pas une analyse
        if isinstance(insight, dict) and insight.get('model') != 'fallback':
            text = (insight.get('text') or insight.get('insight') or '')[:500]
            if text:
                result['investo_insight'] = {
                    'available': True,
                    'text': text,
                    'generated_at': insight.get('generated', ''),
                }

        # Maslow pyramids — Seq 6 : lecture detaillee FR + US
        for country_code, result_key in [('fr', 'maslow_france'), ('us', 'maslow_us')]:
            maslow = _safe_json(rc.get(f'maslow:{country_code}:pyramid'))
            if not maslow:
                continue

            raw_levels = maslow.get('levels', {})

            # Composants detailles par niveau
            levels_detail = {}
            for n in range(1, 6):
                lvl = raw_levels.get(n) or raw_levels.get(str(n))
                if not isinstance(lvl, dict):
                    continue
                comps = lvl.get('components', {})
                levels_detail[n] = {
                    'score': _safe_float(lvl.get('score')),
                    'status': lvl.get('status', ''),
                    'n_available': lvl.get('n_available', 0),
                    'n_total': lvl.get('n_total', 0),
                    'components': {
                        k: {
                            'raw': v.get('raw'),
                            'score': _safe_float(v.get('score')),
                        }
                        for k, v in comps.items() if isinstance(v, dict)
                    },
                }

            # Historique : tendance sur les dernieres semaines
            history = _safe_json(rc.get(f'maslow:{country_code}:history')) or []
            trend = []
            for entry in history[:8]:  # 8 semaines max
                if isinstance(entry, dict):
                    trend.append({
                        'date': entry.get('date', ''),
                        'gap': _safe_float(entry.get('gap')),
                        'tension': entry.get('tension', ''),
                        'l1': _safe_float(entry.get('level_1')),
                        'l5': _safe_float(entry.get('level_5')),
                    })

            result[result_key] = {
                'available': True,
                'gap': _safe_float(maslow.get('gap')),
                'gap_velocity': _safe_float(maslow.get('gap_velocity')),
                'tension': maslow.get('tension', ''),
                'cascade_risk': maslow.get('cascade_risk') or {},
                'levels': levels_detail,
                'trend': trend,
            }

        return result

    # ── 5. Exposition de l'actif aux scenarios ──────────────────────────

    def _compute_asset_exposure(self, asset_id: str, rc) -> Dict:
        """
        Calcule l'exposition composite de l'actif aux risques geopolitiques.
        Combine les croyances DS de tous les scenarios pertinents.
        """
        exposure = {
            'asset_id': asset_id,
            'geopolitical_risk_score': 0.0,
            'dominant_scenario': None,
            'risk_factors': [],
        }

        total_risk = 0.0
        max_risk = 0.0
        max_scenario = None

        for scenario_id, impact in SCENARIO_ASSET_IMPACT.items():
            relevance = 'none'
            if asset_id in impact.get('primary', []):
                relevance = 'primary'
            elif asset_id in impact.get('secondary', []):
                relevance = 'secondary'
            elif asset_id in impact.get('inverse', []):
                relevance = 'inverse'

            if relevance == 'none':
                continue

            # Lire les donnees GT
            gt = _safe_json(rc.get(f'game_theory:{scenario_id}:latest'))
            if not gt:
                continue

            esc_bel = _safe_float(gt.get('escalation_belief'), 0)
            esc_pl = _safe_float(gt.get('escalation_plausibility'), 0)

            # Poids selon pertinence
            weight = {'primary': 1.0, 'secondary': 0.6, 'inverse': 0.8}[relevance]

            # Score de risque : croyance escalade * poids pertinence
            # On utilise le milieu de l'intervalle DS [Bel, Pl]
            midpoint = (esc_bel + esc_pl) / 2.0
            risk = midpoint * weight * 100.0

            total_risk += risk

            if risk > max_risk:
                max_risk = risk
                max_scenario = scenario_id

            exposure['risk_factors'].append({
                'scenario': scenario_id,
                'relevance': relevance,
                'escalation_belief': round(esc_bel, 3),
                'escalation_plausibility': round(esc_pl, 3),
                'contribution': round(risk, 1),
                'direction': 'adverse' if relevance != 'inverse' else 'favorable',
            })

        exposure['geopolitical_risk_score'] = round(min(100.0, total_risk), 1)
        exposure['dominant_scenario'] = max_scenario

        return exposure

    # ── 6. Pont Flux Strategiques → materiaux critiques ──────────────

    # Mapping actif Trade-Bot → materiaux strategiques lies
    # Un actif ETF/commodity peut dependre de plusieurs materiaux
    ASSET_MATERIAL_MAP = {
        'REMX': ['NEODYMIUM', 'DYSPROSIUM', 'TERBIUM', 'PRASEODYMIUM',
                 'LANTHANUM', 'CERIUM', 'EUROPIUM', 'SCANDIUM'],
        'LIT': ['LITHIUM', 'COBALT', 'GRAPHITE', 'NICKEL', 'MANGANESE'],
        'URA': ['HAFNIUM'],  # byproduct zirconium, reacteurs nucleaires
        'COPPER': ['COPPER'],
        'GOLD': ['GOLD'],
        'SILVER': ['SILVER'],
        'SOXX': ['GALLIUM', 'GERMANIUM', 'SILICON', 'HAFNIUM', 'FLUORSPAR'],
        'NVDA': ['GALLIUM', 'GERMANIUM', 'SILICON', 'HAFNIUM'],
        'TSM': ['GALLIUM', 'GERMANIUM', 'SILICON', 'HAFNIUM', 'FLUORSPAR'],
        'WTI': [],   # petroleum — pas de materiau minier direct
        'BRENT': [],
        'NAT_GAS': [],
        'WHEAT': [],
        'CORN': [],
        'SOYBEAN': [],
        'COCOA': [],
        'COFFEE': [],
    }

    def _build_strategic_materials(self, asset_id: str, rc) -> Dict:
        """
        Pont Flux Strategiques → Trade-Bot.
        Lit les scores de risque des materiaux lies a l'actif
        depuis le cache Redis des Flux Strategiques.

        Cles Redis consommees :
        - flux:risk:{MATERIAL_CODE}:{REGION} (TTL 3 h depuis le 06/12/2026, score composite, date stored_at)
        - flux:hhi_temporal:{MATERIAL_CODE} (evolution HHI)

        Ce pont permet au Trade-Bot de savoir :
        1. Quels materiaux strategiques impactent cet actif
        2. Leur niveau de risque actuel (score composite Flux)
        3. La concentration supply chain (HHI mining + refining)
        4. Les bottlenecks (monopole raffinage CN = BOTTLENECK_A)
        """
        materials = self.ASSET_MATERIAL_MAP.get(asset_id, [])
        if not materials:
            return {'available': False, 'reason': 'Pas de materiau strategique lie'}

        result = {
            'available': True,
            'linked_materials': [],
            'aggregate_risk': 0.0,
            'bottleneck_count': 0,
            'cn_monopoly_count': 0,
        }

        risk_scores = []

        for mat_code in materials:
            mat_data = {
                'code': mat_code,
                'flux_risk': None,
                'hhi_refining': None,
                'hhi_mining': None,
                'bottleneck_type': None,
                'criticality_score': None,
            }

            # Lire le score de risque Flux Strategiques
            for region in ('EU27', 'US', 'GLOBAL'):
                flux_risk = _safe_json(rc.get(f'flux:risk:{mat_code}:{region}'))
                if flux_risk:
                    score = _safe_float(flux_risk.get('composite_score',
                                                       flux_risk.get('score')))
                    mat_data['flux_risk'] = {
                        'score': round(score, 1) if score else None,
                        'category': flux_risk.get('risk_category',
                                                   flux_risk.get('category')),
                        'region': region,
                    }
                    if score:
                        risk_scores.append(score)
                    break

            # HHI temporel
            hhi_data = _safe_json(rc.get(f'flux:hhi_temporal:{mat_code}'))
            if hhi_data:
                mat_data['hhi_refining'] = _safe_float(
                    hhi_data.get('refining_hhi', hhi_data.get('hhi'))
                )
                mat_data['hhi_mining'] = _safe_float(
                    hhi_data.get('mining_hhi')
                )

            # Enrichir depuis le catalogue statique (dependency_chains)
            try:
                from ...fluxStrategiques.materials.dependency_chains import (
                    get_material, compute_vulnerability_score, BOTTLENECK_A
                )
                chain = get_material(mat_code)
                if chain:
                    mat_data['bottleneck_type'] = chain.get('bottleneck_type')
                    mat_data['criticality_score'] = chain.get('criticality_score')
                    mat_data['vulnerability_score'] = compute_vulnerability_score(chain)
                    mat_data['recycling_rate'] = chain.get('recycling_rate')
                    mat_data['is_byproduct'] = chain.get('is_byproduct', False)

                    # Compter les monopoles CN
                    refining = chain.get('refining', {})
                    cn_pct = refining.get('top_refiners', {}).get('CN', 0)
                    mat_data['cn_refining_pct'] = cn_pct

                    if chain.get('bottleneck_type') == BOTTLENECK_A:
                        result['bottleneck_count'] += 1
                    if cn_pct >= 60:
                        result['cn_monopoly_count'] += 1
            except ImportError:
                pass

            result['linked_materials'].append(mat_data)

        # Score de risque agrege
        if risk_scores:
            result['aggregate_risk'] = round(
                sum(risk_scores) / len(risk_scores), 1
            )

        # Interpretation pour le LLM
        result['interpretation'] = self._interpret_materials_risk(
            asset_id, result
        )

        return result

    def _interpret_materials_risk(self, asset_id: str, data: Dict) -> str:
        """Interpretation humaine du risque materiaux pour le LLM."""
        n_mats = len(data.get('linked_materials', []))
        bottlenecks = data.get('bottleneck_count', 0)
        cn_mono = data.get('cn_monopoly_count', 0)
        agg_risk = data.get('aggregate_risk', 0)

        if bottlenecks == 0:
            return f"{asset_id} n'a pas de dependance a un monopole de raffinage."

        parts = []
        if cn_mono > 0:
            parts.append(
                f"{cn_mono}/{n_mats} materiaux lies a {asset_id} "
                f"dependent du raffinage chinois (>60%)"
            )
        if agg_risk >= 75:
            parts.append(
                f"Risque Flux Strategiques CRITIQUE ({agg_risk}/100)"
            )
        elif agg_risk >= 50:
            parts.append(
                f"Risque Flux Strategiques ELEVE ({agg_risk}/100)"
            )

        if bottlenecks >= 3:
            parts.append(
                f"ATTENTION: {bottlenecks} bottlenecks type A (monopole raffinage) — "
                "vulnerable au scenario China Triple Leverage"
            )

        return ". ".join(parts) + "." if parts else "Risque materiaux modere."

    # ── 7. Detection Super-Cycle ───────────────────────────────────────

    def _detect_super_cycle(self, asset_id: str, rc) -> Dict:
        """
        Detecte les signaux de super-cycle sur un actif.

        Pattern historique (Boyer, 400 ans) :
        Innovation → Anticipations → Credit → Explosion prix →
        Mimetisme rationnel → Fragilite → Krach → Intervention publique

        Mecanisme cle (user insight) : investisseurs ne cherchent plus
        le rendement mais l'ACCES a une ressource strategique →
        acheteurs se multiplient, vendeurs se rarefient →
        compression des gains extraordinaire sur 6-12 mois.

        Signaux consommes (Redis, zero API) :
        - Prix : vitesse de gain yfinance (6 mois glissants)
        - Volume : spike ratio vs moyenne 90j
        - HHI : concentration flux (Flux Strategiques)
        - COMTRADE : volumes d'import matieres
        - AIS : mouvements tankers anormaux
        - GDELT : narratif "acces strategique"
        - FRED : cycle credit (expansion = carburant)
        - Futures : contango/backwardation (penurie physique)
        """
        from .config import SUPER_CYCLE_DETECTION

        eligible = SUPER_CYCLE_DETECTION.get('eligible_assets', [])
        if asset_id not in eligible:
            return {'eligible': False, 'reason': 'Actif non eligible au super-cycle'}

        criteria = SUPER_CYCLE_DETECTION.get('entry_criteria', {})
        signals = []
        signal_details = {}

        # ── Signal 1 : Vitesse de prix (yfinance historique Redis) ──────
        price_velocity = self._check_price_velocity(asset_id, rc, criteria)
        if price_velocity:
            signals.append('price_velocity')
            signal_details['price_velocity'] = price_velocity

        # ── Signal 2 : Volume spike ─────────────────────────────────────
        volume_spike = self._check_volume_spike(asset_id, rc, criteria)
        if volume_spike:
            signals.append('volume_spike')
            signal_details['volume_spike'] = volume_spike

        # ── Signal 3 : HHI concentration (Flux Strategiques) ───────────
        hhi = self._check_hhi_concentration(rc, criteria)
        if hhi:
            signals.append('hhi_concentration')
            signal_details['hhi_concentration'] = hhi

        # ── Signal 3b : Risque materiaux Flux Strategiques ─────────────
        mat_risk = self._check_materials_flux_risk(asset_id, rc)
        if mat_risk:
            signals.append('materials_flux_risk')
            signal_details['materials_flux_risk'] = mat_risk

        # ── Signal 4 : Credit en expansion (FRED via Redis) ─────────────
        credit = self._check_credit_expansion(rc)
        if credit:
            signals.append('credit_expansion')
            signal_details['credit_expansion'] = credit

        # ── Signal 5 : Contango/Backwardation futures ───────────────────
        futures = self._check_futures_curve(asset_id, rc, criteria)
        if futures:
            signals.append('futures_curve')
            signal_details['futures_curve'] = futures

        # ── Signal 6 : COMTRADE volumes anormaux ────────────────────────
        comtrade = self._check_comtrade_volumes(asset_id, rc)
        if comtrade:
            signals.append('comtrade_volume')
            signal_details['comtrade_volume'] = comtrade

        # ── Signal 7 : GDELT narratif "acces strategique" ──────────────
        gdelt = self._check_gdelt_narrative(rc)
        if gdelt:
            signals.append('gdelt_strategic_narrative')
            signal_details['gdelt_strategic_narrative'] = gdelt

        # CB-10 : Signal 8 (AIS tanker anomalies) retire — feature pas implementee ; le squelette qui lisait
        # ais:tanker:anomalies (aucun ecrivain) est supprime (catalogue commun des sources, S3b)

        # ── Verdict ────────────────────────────────────────────────────
        min_alert = SUPER_CYCLE_DETECTION.get('min_signals_for_alert', 3)
        min_conviction = SUPER_CYCLE_DETECTION.get('min_signals_for_conviction', 5)

        n = len(signals)
        if n >= min_conviction:
            phase = 'confirmed'
            confidence = min(1.0, n / 8.0)
        elif n >= min_alert:
            phase = 'emerging'
            confidence = n / 8.0
        elif n >= 1:
            phase = 'early_signal'
            confidence = n / 8.0
        else:
            phase = 'none'
            confidence = 0.0

        return {
            'eligible': True,
            'phase': phase,
            'signal_count': n,
            'signals': signals,
            'signal_details': signal_details,
            'confidence': round(confidence, 3),
            'interpretation': self._interpret_super_cycle(phase, n, asset_id),
        }

    def _check_price_velocity(self, asset_id: str, rc, criteria: dict) -> Optional[Dict]:
        """Verifie la vitesse de gain sur 6 mois (historique Redis)."""
        # Chercher historique prix dans Redis (tier-3 timeseries si disponible)
        hist_key = f'tier3:timeseries:{asset_id}:price'
        hist_raw = _safe_json(rc.get(hist_key))
        if not hist_raw:
            return None

        prices = hist_raw.get('values', [])
        if len(prices) < 2:
            return None

        # Comparer premier et dernier point
        try:
            oldest = float(prices[0].get('value', prices[0]) if isinstance(prices[0], dict) else prices[0])
            newest = float(prices[-1].get('value', prices[-1]) if isinstance(prices[-1], dict) else prices[-1])
            if oldest <= 0:
                return None
            velocity_pct = ((newest - oldest) / oldest) * 100.0
        except (ValueError, TypeError, IndexError):
            return None

        threshold = criteria.get('price_velocity_threshold', 100.0)
        if abs(velocity_pct) >= threshold:
            return {
                'velocity_pct': round(velocity_pct, 1),
                'threshold': threshold,
                'window_points': len(prices),
                'direction': 'up' if velocity_pct > 0 else 'down',
            }
        return None

    def _check_volume_spike(self, asset_id: str, rc, criteria: dict) -> Optional[Dict]:
        """Detecte un spike de volume vs moyenne 90j."""
        from .config import get_yfinance_redis_keys
        yf_keys = get_yfinance_redis_keys().get(asset_id, [])
        for key in yf_keys:
            data = _safe_json(rc.get(_yf_cache_key(key)))
            if data and data.get('success'):
                volume = _safe_float(data.get('volume'))
                avg_volume = _safe_float(data.get('avg_volume',
                                                   data.get('average_volume')))
                if volume and avg_volume and avg_volume > 0:
                    ratio = volume / avg_volume
                    threshold = criteria.get('volume_spike_ratio', 3.0)
                    if ratio >= threshold:
                        return {
                            'ratio': round(ratio, 2),
                            'volume': volume,
                            'avg_volume': avg_volume,
                            'threshold': threshold,
                        }
        return None

    def _check_hhi_concentration(self, rc, criteria: dict) -> Optional[Dict]:
        """Verifie la concentration sectorielle via Flux Strategiques HHI."""
        # Cle primaire : agregat global
        hhi_data = _safe_json(rc.get('flux:hhi:latest'))
        if not hhi_data:
            # Fallback : lire les HHI temporels par materiau et prendre le max
            try:
                cursor = 0
                max_hhi, max_mat = None, 'unknown'
                while True:
                    cursor, keys = rc.scan(cursor, match='flux:hhi_temporal:*', count=50)
                    for k in keys:
                        d = _safe_json(rc.get(k))
                        if d:
                            series = d.get('series', [])
                            if series:
                                val = _safe_float(series[-1].get('hhi'))
                                if val is not None and (max_hhi is None or val > max_hhi):
                                    max_hhi = val
                                    max_mat = d.get('material', 'unknown')
                    if cursor == 0:
                        break
                if max_hhi is not None:
                    hhi_data = {'hhi': max_hhi, 'sector': max_mat}
            except Exception:
                pass

        if not hhi_data:
            return None

        hhi_val = _safe_float(hhi_data.get('hhi', hhi_data.get('value')))
        threshold = criteria.get('hhi_threshold', 0.25)
        if hhi_val is not None and hhi_val >= threshold:
            return {
                'hhi': round(hhi_val, 4),
                'threshold': threshold,
                'sector': hhi_data.get('sector', 'unknown'),
            }
        return None

    def _check_materials_flux_risk(self, asset_id: str,
                                     rc) -> Optional[Dict]:
        """Verifie si les materiaux lies a l'actif sont en risque critique
        via les scores Flux Strategiques (pont materiaux)."""
        materials = self.ASSET_MATERIAL_MAP.get(asset_id, [])
        if not materials:
            return None

        critical_mats = []
        for mat_code in materials:
            for region in ('EU27', 'US', 'GLOBAL'):
                flux = _safe_json(rc.get(f'flux:risk:{mat_code}:{region}'))
                if flux:
                    score = _safe_float(flux.get('composite_score',
                                                  flux.get('score')))
                    if score and score >= 70:
                        critical_mats.append({
                            'material': mat_code,
                            'score': round(score, 1),
                            'region': region,
                        })
                    break

        if critical_mats:
            return {
                'critical_count': len(critical_mats),
                'materials': critical_mats,
                'max_score': max(m['score'] for m in critical_mats),
            }
        return None

    def _check_credit_expansion(self, rc) -> Optional[Dict]:
        """Verifie le cycle credit via donnees FRED en cache Redis.
        Lit depuis flux:macro:fred:fed_policy (WALCL = bilan FED, proxy credit).
        Les anciennes cles fred:TOTBKCR:latest et fred:M2SL:latest n'existent plus.
        """
        indicators = {}

        # Bilan FED (WALCL) depuis fed_policy cache
        fed_policy = _safe_json(rc.get('flux:macro:fred:fed_policy'))
        if fed_policy:
            walcl = _safe_float(fed_policy.get('WALCL', {}).get('value')
                                if isinstance(fed_policy.get('WALCL'), dict)
                                else fed_policy.get('WALCL'))
            if walcl and walcl > 7000:
                indicators['fed_balance_sheet_bn'] = round(walcl, 1)

            # Reverse repo = liquidite excedentaire
            rrp = _safe_float(fed_policy.get('RRPONTSYD', {}).get('value')
                              if isinstance(fed_policy.get('RRPONTSYD'), dict)
                              else fed_policy.get('RRPONTSYD'))
            if rrp is not None and rrp < 100:
                indicators['reverse_repo_drained'] = True

        if indicators:
            return indicators
        return None

    def _check_futures_curve(self, asset_id: str, rc,
                              criteria: dict) -> Optional[Dict]:
        """Detecte contango/backwardation sur futures (penurie physique)."""
        curve_data = _safe_json(rc.get(f'futures:curve:{asset_id}'))
        if not curve_data:
            return None

        spread = _safe_float(curve_data.get('spread',
                                             curve_data.get('contango_pct')))
        if spread is None:
            return None

        contango_t = criteria.get('contango_threshold', 0.05)
        backw_t = criteria.get('backwardation_threshold', -0.03)

        if spread > contango_t or spread < backw_t:
            return {
                'spread': round(spread, 4),
                'structure': 'contango' if spread > 0 else 'backwardation',
                'severity': 'strong' if abs(spread) > 0.10 else 'moderate',
            }
        return None

    def _check_comtrade_volumes(self, asset_id: str, rc) -> Optional[Dict]:
        """Detecte hausse anormale des volumes COMTRADE pour l'actif."""
        # Mapping actif → code HS COMTRADE
        asset_hs = {
            'COPPER': '2603', 'URA': '2612', 'LIT': '283691',
            'REMX': '2846', 'WHEAT': '1001', 'COFFEE': '0901',
            'COCOA': '1801', 'WTI': '2709', 'BRENT': '2709',
            'GOLD': '7108', 'SILVER': '7106', 'NAT_GAS': '2711',
        }
        hs_code = asset_hs.get(asset_id)
        if not hs_code:
            return None

        # Croissance annuelle des importations de l'UE (economic/import_growth.py, audit A06, 16/10/2026). Avant :
        # flux:trade:comtrade:{mat} n'etait ecrit que pour les Flux strategiques et sans taux de croissance, le
        # signal ne s'allumait jamais. Le dossier est commun au v1 et a l'arbitrage du v2 : les deux le voient.
        asset_mat = {
            'COPPER': 'COPPER', 'URA': 'URANIUM', 'LIT': 'LITHIUM',
            'REMX': 'RARE_EARTHS', 'WHEAT': 'WHEAT', 'COFFEE': 'COFFEE',
            'COCOA': 'COCOA', 'WTI': 'OIL', 'BRENT': 'OIL',
            'GOLD': 'GOLD', 'SILVER': 'SILVER', 'NAT_GAS': 'NATURAL_GAS',
        }
        ct_data = _safe_json(rc.get(f'economic:comtrade:import_growth:{asset_mat.get(asset_id, asset_id)}'))
        if not isinstance(ct_data, dict) or not ct_data.get('success'):
            return None

        growth = _safe_float(ct_data.get('yoy_growth_pct'))
        if growth is not None and growth > 20.0:
            return {
                'hs_code': ct_data.get('hs_code', hs_code),
                'growth_pct': round(growth, 1),
                'basis': ct_data.get('basis'),            # poids (volume) ou valeur
                'years': [ct_data.get('previous_year'), ct_data.get('year')],
                'scope': ct_data.get('scope'),
                'top_importers': (ct_data.get('top_importers') or [])[:5],
            }
        return None

    def _check_gdelt_narrative(self, rc) -> Optional[Dict]:
        """Detecte un narratif 'acces strategique' dans GDELT."""
        gdelt_tone = _safe_json(rc.get('gdelt:tone:strategic_access'))
        if not gdelt_tone:
            # Fallback : OMEGA media sentiment
            omega = _safe_json(rc.get('omega:latest'))
            if omega:
                media_s = _safe_float(omega.get('media_sentiment'))
                if media_s is not None and media_s < -0.3:
                    return {
                        'source': 'omega_media_sentiment',
                        'sentiment': round(media_s, 3),
                        'note': 'Sentiment media negatif fort (proxy GDELT)',
                    }
            return None

        articles = _safe_float(gdelt_tone.get('article_count'))
        avg_tone = _safe_float(gdelt_tone.get('avg_tone'))
        if articles and articles > 50 and avg_tone is not None and avg_tone < -2.0:
            return {
                'source': 'gdelt',
                'articles': int(articles),
                'avg_tone': round(avg_tone, 2),
            }
        return None

    def _interpret_super_cycle(self, phase: str, n: int,
                                asset_id: str) -> str:
        """Interpretation humaine du verdict super-cycle pour le LLM."""
        if phase == 'confirmed':
            return (
                f"SUPER-CYCLE CONFIRME sur {asset_id} — "
                f"{n} signaux convergents. Flux massifs vers ressource strategique. "
                "Boyer pattern : mimetisme rationnel en cours, "
                "acheteurs cherchent l'ACCES, pas le rendement. "
                "Compression des gains potentiellement extraordinaire (6-12 mois). "
                "ATTENTION : fragilite croissante — surveiller signals d'epuisement."
            )
        elif phase == 'emerging':
            return (
                f"Super-cycle EMERGENT sur {asset_id} — "
                f"{n} signaux. Phase d'acceleration possible. "
                "Confirmer avec volumes COMTRADE + narratif GDELT "
                "avant conviction."
            )
        elif phase == 'early_signal':
            return (
                f"Signal precoce super-cycle sur {asset_id} — "
                f"{n} signal(s). Insuffisant pour conviction, "
                "a surveiller sur prochains scans."
            )
        else:
            return f"Pas de signal super-cycle sur {asset_id}."

    # ── 8. Flux Intelligence : alertes + GDELT + FZ sectoriel ──────────

    def _build_flux_intelligence(self, asset_id: str, rc) -> Dict:
        """
        Seq 5 — Enrichissement Flux Strategiques pour le Trade-Bot.
        Lit 4 sources complementaires aux materiaux deja cables :

        1. Alertes Flux (SQLite) — critical/high 24h
        2. GDELT risk par materiau — signal media geopolitique
        3. Facteur Z sectoriel — dissonance RSS/social par secteur
        4. Cotations producteurs/raffineurs strategiques

        Design dynamique : tout actif est accepte. Le mapping
        class→secteurs FZ determine les enrichissements pertinents.
        Un ticker inconnu recoit tous les secteurs en fallback.
        """
        from .config import (
            ASSET_CLASS_TO_FZ_SECTORS, STRATEGIC_PRODUCERS,
            get_tracked_assets,
        )

        result = {
            'flux_alerts': {'available': False},
            'gdelt_material_risk': {'available': False},
            'facteur_z_sectors': {'available': False},
            'producer_signals': {'available': False},
        }

        # ── Determiner les secteurs FZ pertinents pour cet actif ──
        asset_cfg = get_tracked_assets().get(asset_id, {})
        asset_class = asset_cfg.get('class', '')
        tickers = asset_cfg.get('tickers', [])
        fz_sectors = self._resolve_fz_sectors(
            asset_id, asset_class, tickers, ASSET_CLASS_TO_FZ_SECTORS
        )

        # ── 1. Alertes Flux Strategiques (SQLite) ──
        try:
            from ...fluxStrategiques.alerts_integration import (
                get_flux_alerts_service,
            )
            svc = get_flux_alerts_service()
            materials = self.ASSET_MATERIAL_MAP.get(asset_id, [])

            # Alertes critical + high des 24 dernieres heures
            all_alerts = svc.get_alerts(hours=24, limit=100)
            relevant = [
                a for a in all_alerts
                if a.get('severity') in ('critical', 'high')
            ]
            # Filtrer par materiaux lies si possible
            if materials:
                mat_alerts = [
                    a for a in relevant
                    if a.get('material_code') in materials
                ]
            else:
                mat_alerts = relevant

            if relevant:
                result['flux_alerts'] = {
                    'available': True,
                    'total_critical_high_24h': len(relevant),
                    'asset_relevant': len(mat_alerts),
                    'top_alerts': [
                        {
                            'title': a['title'],
                            'severity': a['severity'],
                            'category': a['category'],
                            'material': a.get('material_code'),
                            'score': a.get('score'),
                            'source': a.get('source'),
                        }
                        for a in mat_alerts[:5]
                    ],
                    'by_category': self._count_by(relevant, 'category'),
                    'by_severity': self._count_by(relevant, 'severity'),
                }
        except Exception as e:
            logger.debug("[FLUX-INTEL] Alertes Flux indisponibles: %s", e)

        # ── 2. GDELT risk par materiau lie ──
        materials = self.ASSET_MATERIAL_MAP.get(asset_id, [])
        if materials:
            gdelt_risks = []
            for mat in materials:
                raw = _safe_json(rc.get(f'flux:gdelt:risk:{mat}'))
                if raw:
                    gdelt_risks.append({
                        'material': mat,
                        'risk_score': measured_score(raw),
                        'tone': measured_tone(raw),
                        'article_count': raw.get('events_count', raw.get('article_count', raw.get('num_articles'))),
                        'themes': (raw.get('top_themes', []) or [])[:3],
                    })
            scored = [g['risk_score'] for g in gdelt_risks if g['risk_score'] is not None]
            if gdelt_risks and not scored:
                # Des relevés existent mais aucun score : on le dit, on ne publie pas « risque modéré (0/100) » (avant : 0)
                result['gdelt_material_risk'] = {
                    'available': False,
                    'materials_scanned': len(gdelt_risks),
                    'interpretation': "Score GDELT absent (composantes non mesurées) : non utilisé",
                }
            if scored:
                avg_risk = sum(scored) / len(scored)
                result['gdelt_material_risk'] = {
                    'available': True,
                    'materials_scanned': len(gdelt_risks),
                    'avg_risk': round(avg_risk, 1),
                    'details': gdelt_risks,
                    'interpretation': (
                        f"Risque media GDELT eleve ({avg_risk:.0f}/100) "
                        f"sur {len(gdelt_risks)} materiau(x) lies a {asset_id}"
                        if avg_risk >= 60
                        else f"Risque media modere ({avg_risk:.0f}/100)"
                    ),
                }

        # ── 3. Facteur Z sectoriel — dissonance RSS/social (lecteur unique ; périmé, il est signalé, pas servi) ──
        fz = facteur_z.read(rc, with_history=False)
        if fz['status'] == 'carried':
            result['facteur_z_sectors'] = {'available': False, 'age_s': fz['age_s'],
                                           'interpretation': "Facteur Z perime : non utilise (contrat Investo-Meter)"}
        fz_relevant = [{
            'sector': sid,
            'z': info['z'],
            'rss_sentiment': info['rss'],
            'social_sentiment': info['social'],
            'rss_volume': info['rss_n'],
            'social_volume': info['social_n'],
            'divergent': info['diverge'],
            'interpretation': info['interp'],
        } for sid, info in fz['sectors'].items() if sid in fz_sectors] if fz['status'] == 'measured' else []
        if fz_relevant:
            n_divergent = sum(1 for f in fz_relevant if f['divergent'])
            max_z = max(abs(f['z']) for f in fz_relevant)
            result['facteur_z_sectors'] = {
                'available': True,
                'sectors': fz_relevant,
                'n_divergent': n_divergent,
                'max_abs_z': round(max_z, 2),
                'interpretation': (
                    f"DISSONANCE FORTE (Z={max_z:.2f}) — "
                    f"narratif RSS/social en desaccord sur "
                    f"{n_divergent} secteur(s) lies a {asset_id}"
                    if n_divergent > 0
                    else f"Narratifs alignes sur les secteurs lies "
                    f"a {asset_id} (Z max={max_z:.2f})"
                ),
            }

        # ── 4. Cotations producteurs/raffineurs strategiques ──
        producer_data = []
        for sector in fz_sectors:
            producers = STRATEGIC_PRODUCERS.get(sector, [])
            for ticker in producers:
                price_raw = _safe_json(rc.get(_yf_cache_key(f'yfinance_any_{ticker}')))
                if not price_raw:
                    price_raw = _safe_json(
                        rc.get(_yf_cache_key(f'yfinance_commodity_{ticker}'))
                    )
                if isinstance(price_raw, dict) and isinstance(price_raw.get('data'), dict):
                    # Déplier l'enveloppe cache_manager {data: {...}, cached_at, ...}
                    price_raw = price_raw['data']
                if price_raw:
                    change = _safe_float(
                        price_raw.get('change_percent',
                                      price_raw.get('regularMarketChangePercent'))
                    )
                    producer_data.append({
                        'ticker': ticker,
                        'sector': sector,
                        'price': _safe_float(
                            price_raw.get('current_price',
                                          price_raw.get('regularMarketPrice'))
                        ),
                        'change_pct': round(change, 2) if change else None,
                    })

        if producer_data:
            # Signaux : producteurs en forte hausse/baisse
            movers = [
                p for p in producer_data
                if p['change_pct'] is not None and abs(p['change_pct']) >= 2.0
            ]
            result['producer_signals'] = {
                'available': True,
                'count': len(producer_data),
                'movers': sorted(
                    movers,
                    key=lambda p: abs(p['change_pct'] or 0),
                    reverse=True
                )[:5],
                'all': producer_data,
            }

        return result

    # ── 9. Contexte geopolitique — Seq 7 ─────────────────────────────────

    def _build_geopolitical_context(self, rc) -> Dict:
        """
        Agrege les signaux de 4 modules non cables jusqu'ici :
        Securite/Gouvernance, Politico-Meter, OSoME, SDR.
        Le LLM meta-analyste recevra ces donnees comme contexte
        pour evaluer le risque geopolitique global.
        """
        result = {}

        # --- A. Securite / Conflits (ACLED + sanctions + letalite) ---

        acled_summary = _safe_json(rc.get('sec:acled:summary'))
        if acled_summary and acled_summary.get('success'):
            result['conflicts'] = {
                'available': True,
                'total_events': acled_summary.get('total_events', 0),
                'total_fatalities': acled_summary.get('total_fatalities', 0),
                'by_type': acled_summary.get('by_type', []),
                'top_countries': acled_summary.get('top_countries', [])[:10],
            }

        sanctions = _safe_json(rc.get('sec:sanctions:summary'))
        if sanctions and sanctions.get('success'):
            data = sanctions.get('data', [])
            result['sanctions'] = {
                'available': True,
                'count': sanctions.get('count', len(data)),
                'sources': list({s.get('source', '') for s in data
                                 if isinstance(s, dict)}) if data else [],
            }

        death_7d = _safe_json(rc.get('sec:death:days7'))
        if death_7d:
            result['conflict_lethality'] = {
                'available': True,
                'week': death_7d.get('week', death_7d),
            }

        # --- B. Politico-Meter ---

        net_opinion = _safe_json(rc.get('politico:net_opinion:latest'))
        if net_opinion and net_opinion.get('countries'):
            countries = net_opinion['countries']
            result['political_sentiment'] = {
                'available': True,
                'countries': {
                    k: _safe_float(v) for k, v in countries.items()
                    if isinstance(v, (int, float, str))
                },
                'generated_at': net_opinion.get('generated_at', ''),
            }

        pm_summary = _safe_json(rc.get('pm:daily_summary'))
        if pm_summary and pm_summary.get('countries'):
            leaders = {}
            for country, data in pm_summary['countries'].items():
                if not isinstance(data, dict):
                    continue
                top = data.get('top_personalities', [])[:3]
                if top:
                    leaders[country] = [
                        {
                            'name': p.get('name', ''),
                            'composite_score': _safe_float(p.get('composite_score')),
                            'dominant_sentiment': p.get('dominant_sentiment', ''),
                            'total_mentions': p.get('total_mentions', 0),
                        }
                        for p in top if isinstance(p, dict)
                    ]
            if leaders:
                result['political_leaders'] = {
                    'available': True,
                    'countries': leaders,
                }

        # --- C. OSoME — Propagation narrative ---

        osome = _safe_json(rc.get('osome:dashboard:latest'))
        if osome:
            result['narrative_propagation'] = {
                'available': True,
                'posts_24h': osome.get('posts_24h', 0),
                'propagations_7d': osome.get('propagations_7d', 0),
                'avg_speed_hours': _safe_float(osome.get('avg_speed_hours')),
            }

        # --- D. SDR — Meteo spatiale (Kp / tempetes geomagnetiques) ---

        space_wx = _safe_json(rc.get('sdr:space_weather:latest'))
        if space_wx:
            kp = _safe_float(space_wx.get('kp'))
            result['space_weather'] = {
                'available': True,
                'kp': kp,
                'kp_max_3h': _safe_float(space_wx.get('kp_max_3h')),
                'xray_class': space_wx.get('xray_class', ''),
                'ionospheric_state': space_wx.get('ionospheric_state', ''),
                # Kp absent : alerte inconnue (None), jamais « pas de tempête »
                'storm_warning': (kp >= 5) if kp is not None else None,
            }

        return result

    # ── 10. Contexte monetaire — Taux reels / FED policy ─────────────────

    def _build_monetary_context(self, rc) -> Dict:
        """
        Chaine causale keystone :
        FED policy (bilan/SOFR/term premium) → taux reels TIPS → breakeven inflation
        → fuite vers actifs reels quand taux reels negatifs → contagion marches.

        Lit les 3 groupes pre-calcules par precompute_fred_real_rates :
        - flux:macro:fred:real_rates   (DFII5/10/20/30)
        - flux:macro:fred:breakeven    (T5YIE/T10YIE/T5YIFR)
        - flux:macro:fred:fed_policy   (WALCL/RRPONTSYD/WRESBAL/SOFR/ACMTP10)
        """
        result = {}

        # --- A. Taux reels TIPS ---
        real_rates_raw = _safe_json(rc.get('flux:macro:fred:real_rates'))
        if real_rates_raw and real_rates_raw.get('success'):
            data = real_rates_raw.get('data', {})
            tips = {}
            for series_id in ['DFII5', 'DFII10', 'DFII20', 'DFII30']:
                s = data.get(series_id)
                if isinstance(s, dict):
                    v = s.get('latest_value', s.get('value'))
                    if v is not None:
                        tips[series_id] = {
                            'value': _safe_float(v),
                            'date': s.get('latest_date', s.get('date', '')),
                        }
            if tips:
                # Signal cle : taux reels negatifs = fuite vers actifs reels
                values = [v['value'] for v in tips.values()
                          if v.get('value') is not None]
                avg_real = sum(values) / len(values) if values else None
                result['real_rates'] = {
                    'available': True,
                    'tips': tips,
                    'avg_real_rate': avg_real,
                    'negative_real_rates': avg_real is not None and avg_real < 0,
                    'signal': 'flight_to_real_assets' if (avg_real is not None and avg_real < 0)
                              else 'positive_real_yield',
                }

        # --- B. Breakeven inflation (anticipations marche) ---
        breakeven_raw = _safe_json(rc.get('flux:macro:fred:breakeven'))
        if breakeven_raw and breakeven_raw.get('success'):
            data = breakeven_raw.get('data', {})
            be = {}
            for series_id in ['T5YIE', 'T10YIE', 'T5YIFR']:
                s = data.get(series_id)
                if isinstance(s, dict):
                    v = s.get('latest_value', s.get('value'))
                    if v is not None:
                        be[series_id] = {
                            'value': _safe_float(v),
                            'date': s.get('latest_date', s.get('date', '')),
                        }
            if be:
                fwd_5y5y = be.get('T5YIFR', {}).get('value')
                result['breakeven_inflation'] = {
                    'available': True,
                    'expectations': be,
                    'forward_5y5y': fwd_5y5y,
                    'deanchored': fwd_5y5y is not None and (fwd_5y5y > 3.0 or fwd_5y5y < 1.5),
                }

        # --- C. FED balance sheet et liquidite ---
        fed_raw = _safe_json(rc.get('flux:macro:fred:fed_policy'))
        if fed_raw and fed_raw.get('success'):
            data = fed_raw.get('data', {})
            fed = {}
            labels = {
                'WALCL': 'fed_total_assets',
                'RRPONTSYD': 'reverse_repo',
                'WRESBAL': 'bank_reserves',
                'SOFR': 'sofr_rate',
                'ACMTP10': 'term_premium_10y',
            }
            for series_id, label in labels.items():
                s = data.get(series_id)
                if isinstance(s, dict):
                    v = s.get('latest_value', s.get('value'))
                    if v is not None:
                        fed[label] = {
                            'value': _safe_float(v),
                            'date': s.get('latest_date', s.get('date', '')),
                        }
            if fed:
                tp = fed.get('term_premium_10y', {}).get('value')
                # Determiner QT/QE dynamiquement via WALCL
                walcl_val = fed.get('fed_balance_sheet', {}).get('value')
                # Si WALCL diminue ou est < pic historique ~9T, c'est du QT
                qt_active = walcl_val is not None and walcl_val < 8500
                result['fed_policy'] = {
                    'available': True,
                    'indicators': fed,
                    'qt_active': qt_active,
                    'term_premium_elevated': tp is not None and tp > 0.5,
                }

        return result

    @staticmethod
    def _resolve_fz_sectors(
        asset_id: str, asset_class: str,
        tickers: list, class_map: dict
    ) -> list:
        """
        Determine les secteurs FZ pertinents pour un actif.
        Logique : class → secteurs, avec fallback par ticker si
        commodity_future (sous-categories), et fallback global
        si actif totalement inconnu.
        """
        mapping = class_map.get(asset_class)

        if mapping is None:
            # Actif inconnu → tous les secteurs (le LLM fera le tri)
            return ['energy', 'metals', 'rare', 'semi', 'agri',
                    'defense', 'health']

        if isinstance(mapping, list):
            return mapping

        if isinstance(mapping, dict):
            # Sous-mapping par ticker (ex: commodity_future)
            for t in tickers:
                if t in mapping:
                    return mapping[t]
            return mapping.get('_default', ['energy', 'metals'])

        return ['energy', 'metals']

    @staticmethod
    def _count_by(items: list, key: str) -> dict:
        """Comptage par valeur d'un champ."""
        counts = {}
        for item in items:
            val = item.get(key, 'unknown')
            counts[val] = counts.get(val, 0) + 1
        return counts
