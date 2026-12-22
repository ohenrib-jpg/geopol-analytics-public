"""
Tâche Celery — Pipeline DS_Agent (6 phases + brief LLM).
Migre le daemon standalone vers Celery Beat (cycle toutes les 30 min).

Queue : llm (concurrency=1 — phase 7 appelle Qwen3.5-9B via LLMClient)

Le brief est envoyé au dashboard via deux canaux :
  1. HTTP POST → /api/omega/ds-agent-report (comportement inchangé du daemon)
     → l'endpoint écrit dans Redis omega:ds_agent_report (fix multi-workers)
  2. Écriture directe Redis en fallback si le POST HTTP échoue (gunicorn restart...)
"""

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── Chemin absolu vers DS_Agent/ ─────────────────────────────────────────────
_DS_AGENT_DIR = Path(__file__).parent.parent.parent / 'DS_Agent'
_CONFIG_PATH  = _DS_AGENT_DIR / 'daemon_config.json'
_REDIS_KEY    = 'omega:ds_agent_report'

# Ajouter DS_Agent/ au sys.path pour que daemon_analyzer.py trouve ses imports
# (omega_bridge, rag_bridge, indicators_client, cross_analyzer, emergent_detector…)
if str(_DS_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(_DS_AGENT_DIR))


# ── Helper Redis direct (fallback si HTTP POST échoue) ───────────────────────

def _redis_write_brief(brief_text: str) -> bool:
    """Écrit le brief DS_Agent directement dans Redis (TTL 2h) + tier-2 SQLite + tier-3 PG."""
    try:
        from Flask.utils.redis_cache import redis_set, persist_indicator
        payload = {
            'report':      brief_text,
            'source':      'DS_Agent/Celery',
            'timestamp':   datetime.now(timezone.utc).isoformat(),
            'received_at': datetime.now(timezone.utc).isoformat(),
        }
        redis_set(_REDIS_KEY, payload, 7200)
        # Tier-3 : archiver pour pattern detection
        try:
            persist_indicator('ds_agent_brief', {
                'report': brief_text[:500],
                'source': 'DS_Agent/Celery',
            }, redis_key='ts:ds_agent_brief', ttl=86400)
        except Exception:
            pass
        return True
    except Exception as e:
        logger.debug('[DS_AGENT:TASK] Redis write brief: %s', e)
        return False


def _redis_brief_exists(min_age_secs: int = 3600) -> bool:
    """Vérifie si un brief récent existe déjà dans Redis.
    min_age_secs : âge minimal requis pour considérer le brief "récent".
    TTL initial = 7200s → si TTL > 7200 - min_age_secs, brief plus récent que min_age_secs.
    """
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if not r:
            return False
        raw = r.get(_REDIS_KEY)
        if not raw:
            return False
        ttl = r.ttl(_REDIS_KEY)
        return ttl > (7200 - min_age_secs)
    except Exception:
        return False


def maybe_trigger_ds_agent(new_articles: int = 0) -> bool:
    """Déclenche le cycle DS_Agent si la situation a significativement évolué.

    Appelé après chaque collecte RSS majeure.
    Conditions pour déclencher :
      - Au moins 30 nouveaux articles (seuil d'activité significative)
      - Pas de brief récent (< 45 min)

    Retourne True si la tâche a été déclenchée.
    """
    if new_articles < 30:
        return False
    if _redis_brief_exists(min_age_secs=2700):  # brief < 45 min → skip
        logger.debug('[DS_AGENT] Trigger conditionnel ignoré — brief récent (< 45 min)')
        return False
    try:
        ds_agent_cycle.apply_async(queue='llm')
        logger.info('[DS_AGENT] Trigger conditionnel déclenché — %d nouveaux articles', new_articles)
        return True
    except Exception as e:
        logger.warning('[DS_AGENT] Trigger conditionnel échoué: %s', e)
        return False


# ── Tâche principale ─────────────────────────────────────────────────────────

@celery_app.task(
    name='Flask.tasks.ds_agent_tasks.ds_agent_cycle',
    bind=True,
    time_limit=600,       # 10 min hard limit — pipeline 7 phases + OpenRouter latence (F4 audit OMEGA)
    soft_time_limit=540,  # 9 min → SoftTimeLimitExceeded → logging propre
    queue='llm',          # séquentiel avec Oracle — 1 seul appel LLM à la fois
    max_retries=0,        # pas de retry — le prochain cycle arrive dans 1h (ou trigger conditionnel)
)
def ds_agent_cycle(self):
    """
    Exécute un cycle complet du pipeline DS_Agent :
      Phase 1 : Omega sweep
      Phase 2 : RAG search (hot_topics)
      Phase 3 : Indicators snapshot
      Phase 4 : Cross-analysis
      Phase 5 : Emergent detection
      Phase 6 : Alert dispatch
      Phase 7 : Brief LLM (Qwen3.5-9B) → Redis omega:ds_agent_report

    Cycle planifié toutes les 30 min par Celery Beat.
    """
    start = time.time()
    logger.info('[DS_AGENT:TASK] Démarrage cycle pipeline (config=%s)', _CONFIG_PATH)

    # Import du daemon — sys.path enrichi au module level pour les imports relatifs
    try:
        from daemon_analyzer import DaemonAnalyzer
    except ImportError as e:
        logger.error('[DS_AGENT:TASK] Import DaemonAnalyzer impossible: %s', e)
        return {'success': False, 'error': f'import: {e}'}

    # Changer le cwd vers DS_Agent/ : le daemon utilise des chemins relatifs
    # (ex: ../instance/geopol.db) qui sont corrects depuis DS_Agent/ mais pas depuis /var/www/geopol/
    _original_cwd = os.getcwd()
    os.chdir(str(_DS_AGENT_DIR))
    try:
        daemon = DaemonAnalyzer(config_path=str(_CONFIG_PATH))
    except Exception as e:
        os.chdir(_original_cwd)
        logger.error('[DS_AGENT:TASK] Init DaemonAnalyzer échoué: %s', e)
        return {'success': False, 'error': f'init: {e}'}

    try:
        success = daemon.run_cycle()
        elapsed = round(time.time() - start, 1)

        alerts = daemon.stats.get('alerts_generated', 0)
        errors = daemon.stats.get('errors', 0)
        logger.info(
            '[DS_AGENT:TASK] Cycle terminé en %.1fs — success=%s alerts=%d errors=%d',
            elapsed, success, alerts, errors,
        )

        # Enrichissement brief avec precedents Pattern Engine
        try:
            from Flask.utils.redis_cache import redis_get as _rg_pe
            conc = _rg_pe('pattern:concordance:latest')
            if conc and conc.get('injection_ready'):
                top = conc['matches'][0]
                avg_out = top.get('avg_outcome', {})
                pe_section = (
                    f"\n[Pattern Engine] Concordance {top['pattern_type']} "
                    f"({top['concordance_score']:.0%}, {top.get('chain_count', 0)} precedents) "
                    f"— outcome historique: S&P {avg_out.get('spy_change', '?')}%"
                )
                from Flask.utils.redis_cache import redis_conn as _rc_pe
                _r_pe = _rc_pe()
                if _r_pe:
                    existing = _r_pe.get(_REDIS_KEY)
                    if existing:
                        import json as _json_pe
                        data = _json_pe.loads(existing)
                        if isinstance(data, dict) and 'report' in data:
                            data['report'] += pe_section
                            data['pattern_concordance'] = {
                                'type': top['pattern_type'],
                                'score': top['concordance_score'],
                                'chains': top.get('chain_count', 0),
                                'outcome': avg_out,
                            }
                            _r_pe.set(_REDIS_KEY, _json_pe.dumps(data), ex=7200)
        except Exception as _pe_err:
            logger.debug('[DS_AGENT:TASK] Pattern Engine enrichment: %s', _pe_err)

        # Vérification : si le brief n'a pas atteint Redis (POST HTTP raté),
        # on tente une écriture directe avec un fallback minimal.
        if not _redis_brief_exists():
            fallback = (
                f"[{datetime.utcnow().strftime('%H:%M')} UTC] "
                f"Cycle DS_Agent — {daemon.stats.get('cycles_total', 1)} cycle(s) "
                f"— {alerts} alerte(s)"
            )
            if _redis_write_brief(fallback):
                logger.info('[DS_AGENT:TASK] Brief fallback écrit directement dans Redis')

        return {
            'success':  success,
            'elapsed':  elapsed,
            'alerts':   alerts,
            'errors':   errors,
            'cycles':   daemon.stats.get('cycles_total', 1),
        }

    except Exception as exc:
        elapsed = round(time.time() - start, 1)
        logger.error(
            '[DS_AGENT:TASK] Cycle échoué après %.1fs: %s', elapsed, exc, exc_info=True,
        )
        return {'success': False, 'error': str(exc), 'elapsed': elapsed}

    finally:
        os.chdir(_original_cwd)
