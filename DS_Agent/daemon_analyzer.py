"""
daemon_analyzer.py — DS_Agent / EMMA Intelligence Platform

Daemon principal qui orchestre automatiquement le pipeline d'analyse:
1. Omega sweep (Phase 1)
2. RAG search sur hot_topics (Phase 2 RAG)
3. Indicators snapshot (Phase 2)
4. Cross-analysis (Phase 3)
5. Emergent detection (Phase 4)
6. Alert dispatch (Phase 4)
7. Brief LLM + rapport pour dashboard (Phase 4 P4)

Usage:
    python daemon_analyzer.py --config daemon_config.json [--test] [--once]

Options:
    --config    Chemin vers le fichier de configuration (défaut: daemon_config.json)
    --test      Mode test (intervalle Court, logging verbeux)
    --once      Exécute un seul cycle puis s'arrête (pour debug)
"""

import sys
import os
import time
import json
import logging
import signal
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List

# Ajouter le répertoire parent au PYTHONPATH pour imports DS_Agent
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logger = logging.getLogger(__name__)

# Imports conditionnels (gèrent indisponibilitéGraceful)
try:
    from omega_bridge import OmegaBridge
    OMEGA_AVAILABLE = True
except ImportError:
    OMEGA_AVAILABLE = False
    logger.warning("[Daemon] omega_bridge non disponible")

try:
    from rag_bridge import search_rag_domains
    RAG_AVAILABLE = True
except ImportError:
    RAG_AVAILABLE = False
    logger.warning("[Daemon] rag_bridge non disponible")

try:
    from indicators_client import IndicatorsClient
    INDICATORS_AVAILABLE = True
except ImportError:
    INDICATORS_AVAILABLE = False
    logger.warning("[Daemon] indicators_client non disponible")

try:
    from cross_analyzer import CrossAnalyzer
    CROSS_AVAILABLE = True
except ImportError:
    CROSS_AVAILABLE = False
    logger.warning("[Daemon] cross_analyzer non disponible")

try:
    from emergent_detector import EmergentDetector
    EMERGENT_AVAILABLE = True
except ImportError:
    EMERGENT_AVAILABLE = False
    logger.warning("[Daemon] emergent_detector non disponible")

try:
    from alert_dispatcher import AlertDispatcher
    ALERT_DISPATCHER_AVAILABLE = True
except ImportError:
    ALERT_DISPATCHER_AVAILABLE = False
    logger.warning("[Daemon] alert_dispatcher non disponible")

try:
    import omega_reporter as _omega_reporter_mod
    from omega_reporter import send_report_to_dashboard, save_report_to_log
    REPORTER_AVAILABLE = True
except ImportError:
    REPORTER_AVAILABLE = False
    logger.warning("[Daemon] omega_reporter non disponible")

try:
    from llm_client import LLMClient
    LLM_AVAILABLE = True
except ImportError:
    LLM_AVAILABLE = False
    logger.warning("[Daemon] llm_client non disponible — briefs LLM désactivés")


def _flask_service(name):
    """Module de Flask/services (aiguillage llm_routes, compteur llm_usage). Lancé seul (`python daemon_analyzer.py`), le démon n'a
    que DS_Agent/ dans son chemin d'import : la racine du projet y est ajoutée, en dernier, pour ne masquer aucun module de
    DS_Agent. Le cycle Celery (ds_agent_tasks) l'a déjà."""
    import importlib
    try:
        return importlib.import_module(f'Flask.services.{name}')
    except ImportError:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if root not in sys.path:
            sys.path.append(root)
        return importlib.import_module(f'Flask.services.{name}')


_COMPACT_SKIP_KEYS = {'success', 'error', 'timestamp', 'timestamp_iso', 'geometry', 'coordinates', 'type', 'cached'}


def _compact_values(data, budget=320, max_items=10, max_depth=3):
    """Résumé borné d'une réponse d'indicateurs pour un prompt : valeurs simples (nombres, textes courts) en parcours en
    profondeur, nombre d'éléments des listes (et les valeurs des 3 premiers quand ce sont des objets) au lieu de leur contenu
    complet. Au plus `max_items` valeurs et `budget` caractères, quelle que soit la forme de la réponse.
    Sur un instantané de la forme réelle (indices avec historique, GeoJSON de 2 000 conflits, 500 thèmes), l'ancien format
    « 4 premières clés = valeur brute » produisait 1,2 million de caractères ; celui-ci, moins de 2 000 pour 5 domaines."""
    parts = []

    def scalar(value):
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, float):
            return f'{value:.4g}'
        if isinstance(value, int):
            return str(value)
        text = str(value).strip()
        return text[:40] if text and not isinstance(value, (dict, list, tuple)) else None

    def item_fields(item, limit=3):
        """Valeurs simples d'un élément de liste, et de ses sous-objets d'un niveau (les « properties » d'un GeoJSON)."""
        fields = []
        if not isinstance(item, dict):
            return []                       # liste de nombres (série de cours, coordonnées) : seul son effectif est utile
        for key, value in item.items():
            if str(key) in _COMPACT_SKIP_KEYS:
                continue
            pairs = value.items() if isinstance(value, dict) else [(key, value)]
            for sub_key, sub_value in pairs:
                text = scalar(sub_value) if str(sub_key) not in _COMPACT_SKIP_KEYS else None
                if text is not None:
                    fields.append(f'{sub_key}={text}')
                if len(fields) >= limit:
                    return fields
        return fields

    def walk(obj, path, depth):
        if len(parts) >= max_items or depth > max_depth:
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                if str(key) in _COMPACT_SKIP_KEYS:
                    continue
                walk(value, f'{path}.{key}' if path else str(key), depth + 1)
                if len(parts) >= max_items:
                    return
        elif isinstance(obj, (list, tuple)):
            parts.append(f'{path or "liste"} : {len(obj)} élément(s)')
            for item in list(obj)[:3]:
                fields = item_fields(item)
                if fields and len(parts) < max_items:
                    parts.append(' '.join(fields))
        else:
            value = scalar(obj)
            if value is not None:
                parts.append(f'{path}={value}')

    walk(data, '', 0)
    text = ', '.join(parts) or 'aucune valeur'
    return text if len(text) <= budget else text[:budget - 1] + '…'


# Modèle OpenRouter gratuit du brief en repli (DS_AGENT_OPENROUTER_MODEL pour le changer) : celui qui a répondu au détecteur d'événements,
# à l'Oracle et aux notes de la rédaction le 14 octobre (compteur llm_usage), hors de la capacité Google de Gemma
OPENROUTER_BRIEF_MODEL = 'nvidia/nemotron-3-super-120b-a12b:free'


# ============== DAEMON CLASS ==============

class DaemonAnalyzer:
    """
    Daemon principal qui exécute le pipeline d'analyse à intervalle régulier.
    Gère le cycle complet: Omega → RAG → Indicators → Cross → Emergent → Dispatch.
    """

    def __init__(self, config_path: str = 'daemon_config.json'):
        """
        Initialise le daemon avec un fichier de configuration.

        Args:
            config_path: Chemin vers le fichier JSON de configuration.
        """
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.running = False
        self.last_cycle_time = 0
        self.cycle_count = 0
        self.stats = {
            'cycles_total': 0,
            'cycles_success': 0,
            'alerts_generated': 0,
            'errors': 0
        }

        # Initialiser composants selon config
        self._init_components()

        # Gestion du signal SIGTERM/SIGINT
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

        logger.info("[Daemon] Initialisé — intervalle: %ds — test_mode: %s",
                    self.config.get('interval_seconds', 600),
                    self.config.get('test_mode', False))

    def _load_config(self) -> Dict[str, Any]:
        """Charge la configuration JSON depuis le fichier."""
        if not self.config_path.exists():
            logger.warning("[Daemon] Fichier config non trouvé, création d'un défaut")
            default_config = self._create_default_config()
            self._save_config(default_config)
            return default_config

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            # Resoudre les references ${ENV_VAR} dans la config
            self._resolve_env_vars(config)
            logger.info("[Daemon] Configuration chargée depuis %s", self.config_path)
            return config
        except Exception as e:
            logger.error("[Daemon] Erreur lecture config: %s — utilisation défaut", e)
            default_config = self._create_default_config()
            return default_config

    @staticmethod
    def _resolve_env_vars(obj):
        """Remplace les valeurs '${VAR}' par os.environ.get('VAR', '') recursivement."""
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v.startswith('${') and v.endswith('}'):
                    env_key = v[2:-1]
                    obj[k] = os.environ.get(env_key, '')
                elif isinstance(v, (dict, list)):
                    DaemonAnalyzer._resolve_env_vars(v)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                if isinstance(v, str) and v.startswith('${') and v.endswith('}'):
                    obj[i] = os.environ.get(v[2:-1], '')
                elif isinstance(v, (dict, list)):
                    DaemonAnalyzer._resolve_env_vars(v)

    def _create_default_config(self) -> Dict[str, Any]:
        """Crée une configuration par défaut."""
        return {
            "interval_seconds": 600,
            "test_mode": False,
            "omega": {
                "enabled": True,
                "timeout": 10
            },
            "indicators": {
                "enabled": True,
                "timeout": 20
            },
            "rag": {
                "enabled": True,
                "domains": ["rss", "economic", "conflict"],
                "top_k_each": 3
            },
            "cross_analysis": {
                "enabled": True,
                "min_confidence": 0.6,
                "max_insights": 10
            },
            "emergent": {
                "enabled": True,
                "thresholds": {
                    "combination": 0.7,
                    "acceleration": 50.0,
                    "inverse_corr": 0.6
                }
            },
            "alerts": {
                "enabled": True,
                "channels": ["flux"],
                "min_level": "WARNING",
                "telegram": {
                    "enabled": False,
                    "bot_token": "",
                    "chat_id": ""
                },
                "discord": {
                    "enabled": False,
                    "webhook_url": ""
                }
            },
            "topics_priority": ["Ukraine", "Lithium", "Taiwan", "Middle East"]
        }

    def _save_config(self, config: Dict[str, Any]):
        """Sauvegarde la configuration dans le fichier."""
        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            logger.info("[Daemon] Configuration sauvegardée dans %s", self.config_path)
        except Exception as e:
            logger.error("[Daemon] Erreur sauvegarde config: %s", e)

    def _init_components(self):
        """Initialise les instances des composants selon disponibilité."""
        self.omega_bridge = OmegaBridge() if OMEGA_AVAILABLE else None
        self.indicators_client = IndicatorsClient() if INDICATORS_AVAILABLE else None
        self.cross_analyzer = CrossAnalyzer() if CROSS_AVAILABLE else None
        self.emergent_detector = EmergentDetector(
            config=self.config.get('emergent', {}).get('thresholds')
        ) if EMERGENT_AVAILABLE else None
        try:
            self.alert_dispatcher = AlertDispatcher(
                db_path=self.config.get('alerts', {}).get('db_path', '../instance/geopol.db'),
                telegram_config=self.config.get('alerts', {}).get('telegram') if self.config.get('alerts', {}).get('telegram', {}).get('enabled') else None,
                discord_webhook_url=self.config.get('alerts', {}).get('discord', {}).get('webhook_url') if self.config.get('alerts', {}).get('discord', {}).get('enabled') else None
            ) if ALERT_DISPATCHER_AVAILABLE and self.config.get('alerts', {}).get('enabled', True) else None
        except Exception as e:
            logger.error("[Daemon] AlertDispatcher init failed (%s) — alertes desactivees", e)
            self.alert_dispatcher = None
        # omega_reporter est un module (pas une classe) — importé au top-level
        self._reporter_ok = REPORTER_AVAILABLE

    # ============== CYCLE PRINCIPAL ==============

    def should_run(self) -> bool:
        """Détermine si un cycle doit être exécuté (selon intervalle)."""
        interval = self.config.get('interval_seconds', 600)
        elapsed = time.time() - self.last_cycle_time
        return elapsed >= interval or self.last_cycle_time == 0

    def run_cycle(self) -> bool:
        """
        Exécute un cycle complet d'analyse.

        Returns:
            True si succès, False sinon.
        """
        self.cycle_count += 1
        cycle_start = time.time()
        logger.info("[Daemon] === Début cycle #%d ===", self.cycle_count)

        try:
            # 1. Omega sweep
            omega_data = {}
            if self.config.get('omega', {}).get('enabled', True) and self.omega_bridge:
                logger.info("[Daemon] 1/6 Omega sweep...")
                omega_data = self._run_omega_sweep()
                logger.info("[Daemon]   Omega: hot_topics=%d", len(omega_data.get('hot_topics', [])))

            # 2. RAG search (priorité: hot_topics d'Omega, sinon topics priority)
            rag_articles = []
            if self.config.get('rag', {}).get('enabled', True) and RAG_AVAILABLE:
                logger.info("[Daemon] 2/6 RAG search...")
                query = self._build_rag_query(omega_data)
                rag_articles = self._run_rag_search(query)
                logger.info("[Daemon]   RAG: %d articles récupérés", len(rag_articles))

            # 3. Indicators snapshot
            indicators_snapshot = {}
            if self.config.get('indicators', {}).get('enabled', True) and INDICATORS_AVAILABLE:
                logger.info("[Daemon] 3/6 Indicators snapshot...")
                indicators_snapshot = self._run_indicators_snapshot()
                logger.info("[Daemon]   Indicators: domaines=%s", list(indicators_snapshot.keys()))

            # 4. Cross analysis
            cross_insights = []
            self.cross_coverage = None          # bilan de l'analyse croisée de ce cycle (None : pas exécutée)
            if self.config.get('cross_analysis', {}).get('enabled', True) and CROSS_AVAILABLE:
                logger.info("[Daemon] 4/6 Cross analysis...")
                cross_insights = self._run_cross_analysis(rag_articles, indicators_snapshot)
                logger.info("[Daemon]   Cross: %d insights détectés", len(cross_insights))

            # 5. Emergent detection
            emergent_alerts = []
            if self.config.get('emergent', {}).get('enabled', True) and EMERGENT_AVAILABLE:
                logger.info("[Daemon] 5/6 Emergent detection...")
                emergent_alerts = self.emergent_detector.detect(
                    omega_data, indicators_snapshot, rag_articles, cross_insights
                )
                logger.info("[Daemon]   Emergent: %d alertes générées", len(emergent_alerts))

            # 6. Alert dispatch
            if self.config.get('alerts', {}).get('enabled', True) and ALERT_DISPATCHER_AVAILABLE and self.alert_dispatcher:
                logger.info("[Daemon] 6/6 Alert dispatch...")
                dispatched = self.alert_dispatcher.dispatch_many(emergent_alerts)
                logger.info("[Daemon]   Dispatch: %d/%d alertes envoyées", dispatched, len(emergent_alerts))

            # 7. Omega rapport avec brief LLM (pour dashboard)
            # Toujours générer le brief — omega_data peut être {} (dict vide = falsy) quand Omega calme
            logger.info("[Daemon]   7/7 Génération rapport Omega + brief LLM...")
            self._generate_omega_report(omega_data, indicators_snapshot, cross_insights, emergent_alerts)

            # Succès
            self.stats['cycles_total'] += 1
            self.stats['cycles_success'] += 1
            self.stats['alerts_generated'] += len(emergent_alerts)

            cycle_elapsed = time.time() - cycle_start
            logger.info("[Daemon] === Cycle #%d terminé en %.2fs — %d alertes ===",
                        self.cycle_count, cycle_elapsed, len(emergent_alerts))

            return True

        except Exception as e:
            self.stats['errors'] += 1
            logger.error("[Daemon] Cycle #%d échoué: %s", self.cycle_count, e, exc_info=True)
            return False

    # ============== SUBROUTINES ==============

    def _run_omega_sweep(self) -> Dict[str, Any]:
        """Exécute un sweep Omega et retourne les données enrichies.
        Utilise /api/omega/situation qui fournit le risk_level calculé,
        plutôt que /api/omega/current qui retourne le delta brut."""
        if not self.omega_bridge:
            return {}

        try:
            omega_data = self.omega_bridge.get_situation() or {}
            if not omega_data or omega_data.get('error'):
                # Fallback sur get_current() si situation indisponible
                omega_data = self.omega_bridge.get_current() or {}
            return omega_data
        except Exception as e:
            logger.error("[Daemon] Omega sweep error: %s", e)
            return {}

    def _build_rag_query(self, omega_data: Dict[str, Any]) -> str:
        """
        Construit une requête RAG depuis les hot_topics d'Omega ou topics priority.
        """
        hot_topics = omega_data.get('hot_topics', [])
        if hot_topics:
            # Prendre les 3 premiers hot_topics
            topics = hot_topics[:3]
            query = ' '.join(topics)
            logger.debug("[Daemon] RAG query_from hot_topics: %s", query)
            return query
        else:
            # Fallback sur config topics_priority
            priority = self.config.get('topics_priority', ['geopolitics'])
            query = ' '.join(priority[:3])
            logger.debug("[Daemon] RAG query_from priority topics: %s", query)
            return query

    def _run_rag_search(self, query: str) -> List[Dict[str, Any]]:
        """Effectue une recherche RAG et retourne les articles."""
        if not RAG_AVAILABLE:
            return []

        try:
            rag_config = self.config.get('rag', {})
            domains = rag_config.get('domains', ['rss', 'economic', 'conflict'])
            top_k_each = rag_config.get('top_k_each', 3)

            result = search_rag_domains(query, domains=domains, top_k_each=top_k_each)
            if result['available']:
                return result['chunks']
            return []
        except Exception as e:
            logger.error("[Daemon] RAG search error: %s", e)
            return []

    def _run_indicators_snapshot(self) -> Dict[str, Any]:
        """Récupère le snapshot des indicateurs (utilise le client singleton)."""
        if not self.indicators_client:
            return {}

        try:
            snapshot = self.indicators_client.get_all()
            return snapshot
        except Exception as e:
            logger.error("[Daemon] Indicators snapshot error: %s", e)
            return {}

    def _run_cross_analysis(self, rag_articles: List[Dict[str, Any]], indicators: Dict[str, Any]) -> List[Any]:
        """Lance l'analyse croisée et retourne les insights (utilise le singleton)."""
        if not self.cross_analyzer:
            return []

        try:
            insights = self.cross_analyzer.analyze(rag_articles, indicators)
            self.cross_coverage = getattr(self.cross_analyzer, 'last_coverage', None)
            return insights
        except Exception as e:
            logger.error("[Daemon] Cross analysis error: %s", e)
            self.cross_coverage = {'failed': str(e)[:160] or type(e).__name__}
            return []

    def _cross_state(self, cross_insights: List[Any]):
        """
        État de l'analyse croisée pour le brief : ce qu'elle a pu évaluer, pas seulement ce qu'elle a trouvé.
        Retourne (état, phrase) ; état parmi found, evaluated, not_evaluated, not_run, failed. Une analyse dont aucun
        critère n'avait de mesure ne dit pas « aucune corrélation » (règle 6 : une façade non branchée le dit).
        """
        if cross_insights:
            return 'found', ''
        cov = getattr(self, 'cross_coverage', None)
        if not isinstance(cov, dict):
            return 'not_run', 'Analyse croisée non exécutée.'
        if cov.get('failed'):
            return 'failed', f"Analyse croisée en échec ({cov['failed']})."
        if not cov.get('topics'):
            return 'not_evaluated', (f"Analyse croisée non évaluée : aucun sujet ne réunit {cov.get('min_articles', '?')} "
                                     "articles dans la recherche RAG.")
        detectors = cov.get('detectors') or {}
        evaluated = sum(d.get('evaluated', 0) for d in detectors.values())
        blind = []
        for d in detectors.values():
            blind += [m for m in d.get('missing', []) if m not in blind]
        if not evaluated:
            return 'not_evaluated', f"Analyse croisée non évaluée : indicateurs absents ({', '.join(blind)})."
        text = 'Aucune corrélation détectée parmi les critères évaluables.'
        if blind:
            text += f" Non évaluables faute d'indicateur : {', '.join(blind)}."
        return 'evaluated', text

    def _generate_llm_brief(
        self,
        omega_data: Dict[str, Any],
        indicators_snapshot: Dict[str, Any],
        cross_insights: List[Any],
        emergent_alerts: List[Any],
    ) -> Optional[str]:
        """
        Génère un brief de situation bilingue via LLM : Gemini (chaîne « light » de Flask/services/llm_routes), puis
        OpenRouter, Ollama Cloud, et le modèle local en dernier recours.
        Construit un prompt structuré avec toutes les données collectées,
        puis demande 4 phrases en français et 4 en anglais.

        Returns:
            Texte du brief ou None si LLM indisponible/en erreur.
        """
        # ── Construire le prompt ────────────────────────────────────────────
        now_str = datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')

        # Section OMEGA deltas
        changes   = omega_data.get('changes', [])
        direction = omega_data.get('direction', 'STABLE')
        cc        = omega_data.get('critical_count', 0)
        hc        = omega_data.get('high_count', 0)

        # Utiliser risk_level fourni par /api/omega/situation (prioritaire)
        # Fallback sur calcul local si absent (ex: get_current() sans risk_level)
        risk_level = omega_data.get('risk_level') or (
            'CRITICAL' if (cc >= 3 or (direction == 'ESCALATING' and cc >= 1)) else
            'HIGH'     if (cc >= 1 or hc >= 3 or direction == 'ESCALATING') else
            'ELEVATED' if (hc >= 1 or direction == 'ESCALATING') else
            'STABLE'
        )
        logger.info("[Daemon] Omega risk_level=%s direction=%s cc=%d hc=%d", risk_level, direction, cc, hc)

        omega_lines = [f"Direction globale: {direction} — Niveau de risque: {risk_level}"]
        for c in changes[:8]:
            label = c.get('label', c.get('key', '?'))
            pct = c.get('pct_change', 0)
            sev = c.get('severity', 'low')
            if c.get('type') == 'count':
                omega_lines.append(f"  - {label}: {int(c.get('abs_change', 0)):+d} ({sev})")
            else:
                omega_lines.append(f"  - {label}: {pct:+.1f}% ({sev})")

        # Section indicateurs
        ind_lines = []
        # Chaque domaine est une réponse d'API entière (indices, matières premières, GeoJSON des conflits, liste des thèmes…) :
        # recopier ses premières valeurs telles quelles donnait un prompt de plusieurs dizaines de milliers de caractères, au-delà
        # du débit de Gemma (12 800 jetons/min), qui était alors toujours sauté (constat du 10 octobre 2026). Résumé borné.
        for domain, data in indicators_snapshot.items():
            if str(domain).startswith('timestamp'):
                continue
            if isinstance(data, dict):
                ind_lines.append(f"  - {domain}: {_compact_values(data)}")
            else:
                ind_lines.append(f"  - {domain}: {str(data)[:80]}")

        # Section cross-insights
        insight_lines = []
        for i in cross_insights[:5]:
            if hasattr(i, 'to_dict'):
                i = i.to_dict()
            if isinstance(i, dict):
                insight_lines.append(f"  - [{i.get('confidence', '?')}] {str(i.get('description', i.get('text', str(i))))[:160]}")
            else:
                insight_lines.append(f"  - {str(i)[:100]}")

        # Section alertes émergentes
        alert_lines = []
        for a in emergent_alerts[:5]:
            if hasattr(a, 'to_dict'):
                a = a.to_dict()
            if isinstance(a, dict):
                alert_lines.append(f"  - [{a.get('level', '?')}] {a.get('title', a.get('type', '?'))}: {a.get('description', '')[:80]}")
            else:
                alert_lines.append(f"  - {str(a)[:100]}")

        system_prompt = (
            "Tu es EMMA, un analyste de renseignement géopolitique senior. "
            "Tu produis des briefs de situation ULTRA-CONCIS bilingues (français puis anglais). "
            "RÈGLE ABSOLUE : 4 phrases en français, puis 4 phrases en anglais. "
            "Style : télégraphique, factuel, priorisé par niveau de risque. "
            "Pas de disclaimers, pas de formules de politesse, pas d'introduction. "
            "Format obligatoire :\n[FR]\n(4 phrases)\n[EN]\n(4 sentences)"
        )

        user_prompt = f"""BRIEF DE SITUATION — {now_str}

=== DELTA OMEGA (variations depuis dernier sweep) ===
{chr(10).join(omega_lines) if omega_lines else 'Aucune variation significative.'}

=== INDICATEURS CLÉS ===
{chr(10).join(ind_lines) if ind_lines else 'Aucun indicateur disponible.'}

=== CORRÉLATIONS CROISÉES ===
{chr(10).join(insight_lines) if insight_lines else self._cross_state(cross_insights)[1]}

=== ALERTES ÉMERGENTES ===
{chr(10).join(alert_lines) if alert_lines else 'Aucune alerte émergente.'}

---
Rédige le brief bilingue :
[FR] 4 phrases : (1) mouvements marchés/indicateurs, (2) corrélations ou alertes, (3) faits saillants, (4) niveau de vigilance global ({risk_level}).
[EN] 4 sentences : same content translated to professional English.
Format : texte brut, pas de markdown, pas de puces."""

        import os as _os

        # Ordre des tentatives (chantier LLM, lot 1 — 10 octobre 2026). Le modèle local (Qwen2.5-1.5B, port 8081) passait en
        # premier : c'est un serveur à un seul emplacement, partagé avec l'assistant du site, et chacun de ses échecs retombait sur
        # gemini-3.5-flash-lite, le quota des rapports et du Trade-Bot. Désormais : chaîne « light » de llm_routes (Gemma 4,
        # 14 400 requêtes/jour), puis OpenRouter, Ollama Cloud, et le modèle local en dernier recours seulement.

        # ── Tentative 1 : Gemini, chaîne « light » (Gemma 4 26B, puis 3.1-flash-lite plafonné) ──
        if _os.environ.get('GEMINI_API_KEY'):
            try:
                llm_routes = _flask_service('llm_routes')
                start = time.time()
                brief, model = llm_routes.gemini_generate('ds_agent_brief', user_prompt, system=system_prompt,
                                                          max_tokens=1200, temperature=0.4, timeout=30, total_timeout=60)
                if brief and len(brief) > 20:
                    logger.info("[Daemon] Brief %s généré en %.1fs (%d car.)", model, time.time() - start, len(brief))
                    return brief
                logger.warning("[Daemon] Brief %s trop court (%d car.) — fallback OpenRouter", model, len(brief or ''))
            except Exception as e_gemini:
                logger.warning("[Daemon] Gemini indisponible (%s) — fallback OpenRouter", str(e_gemini)[:200])
        else:
            logger.info("[Daemon] GEMINI_API_KEY absent — fallback OpenRouter")

        # ── Tentative 2 : OpenRouter. Le fournisseur est nommé : le défaut du client DS_Agent est Gemini (DS_AGENT_PROVIDER),
        # et ce « repli » rappelait gemini-3.5-flash-lite, jusqu'à 3 fois, juste après son échec. Le modèle l'est aussi : celui de
        # la configuration (ia_config.json) était google/gemma-4-26b-a4b-it:free, derrière la même capacité Google que la tentative
        # 1 et « temporarily rate-limited upstream » à chaque appel (26 refus de suite au 15 octobre). DS_AGENT_OPENROUTER_MODEL ──
        if LLM_AVAILABLE:
            try:
                client = LLMClient(provider='openrouter', model=_os.environ.get('DS_AGENT_OPENROUTER_MODEL', '').strip() or OPENROUTER_BRIEF_MODEL)
                if client.api_key:
                    logger.info("[Daemon] Appel OpenRouter pour brief...")
                    start = time.time()
                    brief = client.generate(system_prompt, user_prompt, max_tokens=1024, temperature=0.4)
                    if brief and len(brief.strip()) > 20:
                        logger.info("[Daemon] Brief OpenRouter généré en %.1fs (%d car.)", time.time() - start, len(brief))
                        return brief.strip()
                    logger.warning("[Daemon] Brief OpenRouter trop court ou vide")
            except Exception as e:
                logger.warning("[Daemon] Erreur brief OpenRouter: %s", e)

        # ── Tentative 3 : Ollama Cloud (quota mensuel indépendant) : Flask/services/ollama_cloud.py. Le modèle en dur, qwen3.5, avait
        # été retiré du catalogue (410 Gone à chaque appel) ; OLLAMA_CLOUD_MODEL le règle ──
        if _os.environ.get('OLLAMA_CLOUD_API_KEY'):
            try:
                ollama_cloud = _flask_service('ollama_cloud')
                logger.info("[Daemon] Appel Ollama Cloud (%s) pour brief...", ollama_cloud.model())
                start = time.time()
                brief = ollama_cloud.chat(system_prompt, user_prompt, max_tokens=1200, temperature=0.4, timeout=45,
                                          origin='ds_agent_brief')
                elapsed = time.time() - start
                if brief and len(brief) > 20:
                    logger.info("[Daemon] Brief Ollama Cloud généré en %.1fs (%d car.)", elapsed, len(brief))
                    return brief
                logger.warning("[Daemon] Brief Ollama Cloud trop court")
            except Exception as e_oc:
                logger.warning("[Daemon] Ollama Cloud indisponible: %s", e_oc)

        # ── Tentative 4 : GGUF local (Qwen2.5-1.5B, port 8081), dernier recours : tous les services distants ont échoué ──
        # API native llama.cpp /completion (pas /v1/chat/completions), gabarit de conversation Qwen.
        if _os.environ.get('DISABLE_LOCAL_LLM', 'false').lower() not in ('true', '1'):
            try:
                import requests as _req_local
                local_port = int(_os.environ.get('LOCAL_LLM_PORT', '8081'))
                logger.info("[Daemon] Appel GGUF local (port %d) pour brief, dernier recours...", local_port)
                start = time.time()
                full_prompt = (
                    f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
                    f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
                    f"<|im_start|>assistant\n"
                )
                local_resp = _req_local.post(
                    f'http://localhost:{local_port}/completion',
                    json={
                        'prompt': full_prompt,
                        'n_predict': 600,
                        'temperature': 0.4,
                        'top_p': 0.85,
                        'top_k': 40,
                        'repeat_penalty': 1.1,
                        'stop': ['<|im_end|>', '<|im_start|>', '<|endoftext|>'],
                        'stream': False,
                    },
                    headers={'Content-Type': 'application/json'},
                    timeout=60,
                )
                local_resp.raise_for_status()
                brief = local_resp.json().get('content', '').strip()
                if brief and len(brief) > 50:
                    logger.info("[Daemon] Brief GGUF local généré en %.1fs (%d car.)", time.time() - start, len(brief))
                    return brief
                logger.warning("[Daemon] Brief GGUF local trop court (%d car.)", len(brief) if brief else 0)
            except Exception as e_local:
                logger.warning("[Daemon] GGUF local indisponible (%s)", e_local)

        return None

    def _build_fallback_brief(
        self,
        omega_data: Dict[str, Any],
        cross_insights: List[Any],
        emergent_alerts: List[Any],
    ) -> str:
        """
        Construit un brief de secours bilingue (sans LLM) à partir des données brutes.
        Produit 3-4 phrases FR + EN exploitables même sans modèle de langage.
        Retourne le format [FR]...[EN]... parsable par _parse_bilingual_brief().
        """
        now_str   = datetime.utcnow().strftime('%H:%M')
        direction = omega_data.get('direction', 'STABLE')
        changes   = omega_data.get('changes', [])
        critical  = omega_data.get('critical_count', 0)
        high      = omega_data.get('high_count', 0)
        risk_level = omega_data.get('risk_level') or (
            'CRITICAL' if (critical >= 3 or (direction == 'ESCALATING' and critical >= 1)) else
            'HIGH'     if (critical >= 1 or high >= 3 or direction == 'ESCALATING') else
            'ELEVATED' if (high >= 1 or direction == 'ESCALATING') else
            'STABLE'
        )

        # Variations significatives
        significant = [c for c in changes if c.get('severity') in ('critical', 'high', 'moderate')]
        var_parts = []
        for c in significant[:3]:
            label = c.get('label', c.get('key', '?'))
            if c.get('type') == 'count':
                var_parts.append(f"{label} {int(c.get('abs_change', 0)):+d}")
            else:
                var_parts.append(f"{label} {c.get('pct_change', 0):+.1f}%")

        alert_count = len(emergent_alerts) if emergent_alerts else 0
        corr_count  = len(cross_insights) if cross_insights else 0

        # ── Version française ──
        fr1 = f"[{now_str} UTC] Vigilance {risk_level}"
        if critical > 0:
            fr1 += f" — {critical} signal(s) critique(s)"
        if high > 0:
            fr1 += f", {high} signal(s) élevé(s)"
        fr1 += "."
        fr2 = ("Variations notables : " + ", ".join(var_parts) + ".") if var_parts else "Aucune variation notable détectée."
        fr_alerts = []
        if alert_count:
            fr_alerts.append(f"{alert_count} pattern(s) émergent(s)")
        if corr_count:
            fr_alerts.append(f"{corr_count} corrélation(s) croisée(s)")
        fr3 = ("Signaux : " + ", ".join(fr_alerts) + ".") if fr_alerts else "Aucun signal émergent."
        cross_unknown = not corr_count and self._cross_state(cross_insights)[0] != 'evaluated'
        if cross_unknown:
            fr3 += " Analyse croisée non évaluée."
        fr4 = f"Niveau de vigilance global : {risk_level}."

        # ── Version anglaise ──
        en1 = f"[{now_str} UTC] Alert level {risk_level}"
        if critical > 0:
            en1 += f" — {critical} critical signal(s)"
        if high > 0:
            en1 += f", {high} high signal(s)"
        en1 += "."
        en2 = ("Notable changes: " + ", ".join(var_parts) + ".") if var_parts else "No notable changes detected."
        en_alerts = []
        if alert_count:
            en_alerts.append(f"{alert_count} emerging pattern(s)")
        if corr_count:
            en_alerts.append(f"{corr_count} cross-correlation(s)")
        en3 = ("Signals: " + ", ".join(en_alerts) + ".") if en_alerts else "No emerging signals."
        if cross_unknown:
            en3 += " Cross-analysis not evaluated."
        en4 = f"Overall alert level: {risk_level}."

        return f"[FR]\n{fr1} {fr2} {fr3} {fr4}\n[EN]\n{en1} {en2} {en3} {en4}"

    @staticmethod
    def _parse_bilingual_brief(raw: str):
        """Parse un brief [FR]...[EN]... en tuple (brief_fr, brief_en)."""
        import re
        m = re.search(r'\[FR\]\s*(.*?)\s*\[EN\]\s*(.*)', raw, re.DOTALL)
        if m:
            fr_part = m.group(1).strip()
            en_part = m.group(2).strip()
            if fr_part and en_part:
                return fr_part, en_part
        # Fallback : pas de marqueurs → tout est FR
        return raw.strip(), ''

    def _generate_omega_report(
        self,
        omega_data: Dict[str, Any],
        indicators_snapshot: Dict[str, Any],
        cross_insights: List[Any],
        emergent_alerts: List[Any],
    ):
        """Génère un rapport Omega avec brief LLM et l'envoie au dashboard."""
        try:
            # Étape 1 : Tenter un brief LLM
            llm_brief = self._generate_llm_brief(
                omega_data, indicators_snapshot, cross_insights, emergent_alerts
            )

            # Étape 2 : Fallback textuel si LLM indisponible
            if not llm_brief:
                llm_brief = self._build_fallback_brief(omega_data, cross_insights, emergent_alerts)
                logger.info("[Daemon] Brief fallback textuel utilisé (LLM indisponible)")

            # Étape 2b : Parser bilingue [FR]...[EN]...
            brief_fr, brief_en = self._parse_bilingual_brief(llm_brief)
            if not brief_en:
                logger.info("[Daemon] Brief EN absent — brief FR uniquement")
            logger.info("[Daemon] Brief généré (FR %d car., EN %d car.)", len(brief_fr), len(brief_en))

            # Étape 3 : Écriture Redis directe (canal primaire — fiable)
            try:
                import redis as _redis
                import os as _os
                _r = _redis.from_url(
                    _os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                    decode_responses=True, socket_timeout=2,
                )
                import json as _json
                _payload = _json.dumps({
                    'brief_fr':    brief_fr,
                    'brief_en':    brief_en,
                    'report':      brief_fr,
                    'source':      'DS_Agent',
                    'timestamp':   datetime.utcnow().isoformat() + 'Z',
                    'received_at': datetime.utcnow().isoformat() + 'Z',
                }, ensure_ascii=False)
                _r.set('omega:ds_agent_report', _payload, ex=7200)
                logger.info("[Daemon] Brief bilingue écrit dans Redis (TTL 2h)")
            except Exception as e_redis:
                logger.warning("[Daemon] Redis write échoué: %s", e_redis)

            # Étape 4 : Envoi HTTP dashboard (optionnel — ne bloque pas si indisponible)
            if REPORTER_AVAILABLE:
                try:
                    success = send_report_to_dashboard(llm_brief, source='DS_Agent')
                    if success:
                        logger.info("[Daemon] Brief transmis au dashboard via HTTP")
                except Exception as e_http:
                    logger.debug("[Daemon] HTTP dashboard optionnel échoué: %s", e_http)

            # Étape 5 : Log fichier (optionnel)
            if REPORTER_AVAILABLE:
                try:
                    save_report_to_log({
                        'timestamp':   datetime.utcnow().isoformat() + 'Z',
                        'report_text': llm_brief,
                    })
                except Exception:
                    pass

        except Exception as e:
            logger.error("[Daemon] Erreur génération rapport: %s", e)

    # ============== MAIN LOOP ==============

    def run(self):
        """Boucle principale du daemon."""
        logger.info("[Daemon] Démarrage du daemon — intervalle: %ds", self.config.get('interval_seconds', 600))
        self.running = True

        try:
            while self.running:
                if self.should_run():
                    success = self.run_cycle()
                    self.last_cycle_time = time.time()

                    # Si mode test avec --once, sortir après un cycle
                    if self.config.get('test_mode', False) or os.getenv('DAEMON_ONCE'):
                        logger.info("[Daemon] Mode test/once — arrêt après cycle #%d", self.cycle_count)
                        break

                    # Pause avant de revérifier should_run
                    time.sleep(min(10, self.config.get('interval_seconds', 600) / 10))
                else:
                    # Calculer temps restant
                    remaining = self.config.get('interval_seconds', 600) - (time.time() - self.last_cycle_time)
                    if remaining > 0:
                        time.sleep(min(60, remaining))
        except KeyboardInterrupt:
            logger.info("[Daemon] Interruption clavier reçue — arrêt propre")
        except Exception as e:
            logger.error("[Daemon] Erreur fatale: %s", e, exc_info=True)
        finally:
            self._shutdown()

    def _handle_signal(self, signum, frame):
        """Gère les signaux SIGINT/SIGTERM pour arrêt propre."""
        logger.info("[Daemon] Signal %d reçu — arrêt en cours...", signum)
        self.running = False

    def _shutdown(self):
        """Ferme proprement les ressources."""
        logger.info("[Daemon] Arrêt — stats: cycles=%d, alerts=%d, errors=%d",
                    self.stats['cycles_total'], self.stats['alerts_generated'], self.stats['errors'])
        # Fermer les connexions si nécessaire
        if hasattr(self, 'alert_dispatcher') and self.alert_dispatcher:
            self.alert_dispatcher.close()


# ============== ENTRY POINT ==============

def main():
    """Point d'entrée en ligne de commande."""
    import argparse

    parser = argparse.ArgumentParser(description='DS_Agent Daemon Analyzer')
    parser.add_argument('--config', default='daemon_config.json', help='Fichier de configuration JSON')
    parser.add_argument('--test', action='store_true', help='Mode test (intervalle court)')
    parser.add_argument('--once', action='store_true', help='Exécute un seul cycle puis arrêt')
    args = parser.parse_args()

    # Configuration logging
    log_level = logging.DEBUG if args.test else logging.INFO
    logging.basicConfig(
        level=log_level,
        format='[%(asctime)s] [%(levelname)-8s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Créer et lancer le daemon
    daemon = DaemonAnalyzer(config_path=args.config)

    # Appliquer options CLI
    if args.test:
        daemon.config['test_mode'] = True
        daemon.config['interval_seconds'] = 30  # 30s en mode test
    if args.once:
        os.environ['DAEMON_ONCE'] = '1'

    try:
        daemon.run()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        logger.error("[Daemon] Erreur non gérée: %s", e, exc_info=True)
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(main())
