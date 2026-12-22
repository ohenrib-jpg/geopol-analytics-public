# Flask/tasks/security_tasks.py
"""
Tâches Celery pour la pré-computation du module Sécurité & Gouvernance.
Pattern cache_only : les routes lisent Redis (instantané), Celery rafraîchit en background.

Clés Redis :
  sec:widget_data        → TTL 1800s (30 min), refresh toutes les 20 min
  sec:sanctions:summary  → TTL 21600s (6h),   refresh toutes les 4h
  sec:corruption:summary → TTL 86400s (24h),  refresh toutes les 12h
  sec:threats:apt        → TTL 21600s (6h),   refresh toutes les 4h
  sec:threats:cve        → TTL 14400s (4h),   refresh toutes les 4h
  sec:abuse_ch:overview  → TTL 86400s (24h),  refresh 1x/jour
  sec:icc:overview       → TTL 604800s (7j),  refresh 1x/semaine
  sec:ocha:data          → TTL 14400s (4h),   refresh toutes les 6h (consolidated)
  sec:acled:recent       → TTL 3600s (1h),    refresh toutes les 2h
  sec:acled:summary      → TTL 7200s (2h),    refresh toutes les 2h
  sec:otx:data           → TTL 21600s (6h),   refresh toutes les 6h (consolidated)
"""

import logging
import json
from Flask.tasks.task_utils import _task_dedup
from Flask.utils.redis_cache import redis_set as _redis_set, redis_get as _redis_get, redis_conn as _redis_conn

logger = logging.getLogger(__name__)


# ── App Flask mis en cache (1 seule init par process worker) ─────────────────
_cached_app = None


def _get_app():
    """Retourne (et met en cache) l'instance Flask. Évite create_app() à chaque tâche."""
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    import os
    import sys
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    flask_dir = os.path.join(project_root, 'Flask')
    if flask_dir not in sys.path:
        sys.path.insert(0, flask_dir)
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# _get_app() est appelé paresseusement au premier appel de tâche.
# Les time_limit (900s widget, 840s soft) absorbent les ~66s de create_app().
# PAS de worker_process_init ici — ça causait OOM cgroup avec concurrency=2
# (chaque fork essayait create_app() ~2GB simultanément → SIGKILL → boucle).


# ---------------------------------------------------------------------------
# Import Celery app
# ---------------------------------------------------------------------------
try:
    from Flask.celery_app import celery_app as celery
except ImportError:
    from celery_app import celery_app as celery


# ---------------------------------------------------------------------------
# Tâche 1 : Widget data (toutes les 20 min)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_widget_data', bind=True, max_retries=1,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_widget_data(self):
    """Pré-calcule les données widget du dashboard Sécurité"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import (
                sanctions_plugin, corruption_plugin,
                security_analytics_dashboard, _widget_fallback
            )
            import concurrent.futures
            import time
            from datetime import datetime

            widget_data = {
                'active_conflicts': 0,
                'corruption_index': 'N/A',
                'recent_sanctions': 0,
                'timestamp': datetime.now().isoformat()
            }
            sources_used = []
            total_start = time.time()

            # Plugins en parallèle
            tasks = []
            if sanctions_plugin:
                tasks.append(('sanctions', sanctions_plugin.run))
            if corruption_plugin:
                tasks.append(('corruption', corruption_plugin.run))

            plugin_results = {}
            if tasks:
                with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as ex:
                    futs = {ex.submit(fn): name for name, fn in tasks}
                    try:
                        for fut in concurrent.futures.as_completed(futs, timeout=20):
                            name = futs[fut]
                            try:
                                plugin_results[name] = fut.result()
                            except Exception as e:
                                logger.warning(f"[SEC:CELERY:WIDGET] Plugin {name}: {e}")
                    except concurrent.futures.TimeoutError:
                        logger.warning("[SEC:CELERY:WIDGET] Timeout global plugins 20s")

            if 'sanctions' in plugin_results:
                r = plugin_results['sanctions']
                if r.get('status') == 'success':
                    widget_data['recent_sanctions'] = len(r.get('data', []))
                    sources_used.append('sanctions-plugin')

            if 'corruption' in plugin_results:
                r = plugin_results['corruption']
                if r.get('status') == 'success':
                    scores = [
                        d.get('score_corruption', 0)
                        for d in r.get('data', [])
                        if isinstance(d.get('score_corruption'), (int, float))
                    ]
                    if scores:
                        widget_data['corruption_index'] = round(sum(scores) / len(scores), 1)
                        sources_used.append('corruption-plugin')

            # Fallback analytics dashboard
            if security_analytics_dashboard:
                try:
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                        overview = ex.submit(security_analytics_dashboard.get_global_overview).result(timeout=45)
                    if overview.get('success') and overview.get('available'):
                        cs = overview.get('sections', {}).get('conflicts', {})
                        if cs.get('status') == 'success' and widget_data['active_conflicts'] == 0:
                            # total_events est au niveau racine OU dans statistics.total
                            conflict_count = cs.get('total_events', 0) or cs.get('statistics', {}).get('total', 0) or cs.get('statistics', {}).get('total_events', 0)
                            widget_data['active_conflicts'] = conflict_count
                            sources_used.append('ucdp')
                        if widget_data['corruption_index'] == 'N/A':
                            corr_s = overview.get('sections', {}).get('corruption', {})
                            if corr_s.get('status') == 'success':
                                avg = corr_s.get('cpi', {}).get('average_score', 0) or corr_s.get('world_bank', {}).get('average_score', 0)
                                if avg > 0:
                                    widget_data['corruption_index'] = round(avg, 1)
                                    sources_used.append('cpi-worldbank')
                        if widget_data['recent_sanctions'] == 0:
                            sanc_s = overview.get('sections', {}).get('sanctions', {})
                            if sanc_s.get('status') == 'success':
                                widget_data['recent_sanctions'] = sanc_s.get('total_entries', 0)
                                sources_used.append('ofac')
                except Exception as e:
                    logger.debug(f"[SEC:CELERY:WIDGET] analytics_dashboard: {e}")

            # PAS de fallback statique — regle fondamentale : donnees reelles ou N/A
            has_conflict_source = any(s in sources_used for s in ('ucdp', 'acled'))
            has_corruption_source = any(s in sources_used for s in ('corruption-plugin', 'cpi-worldbank'))
            has_sanctions_source = any(s in sources_used for s in ('sanctions-plugin', 'ofac'))

            if widget_data['active_conflicts'] == 0 and not has_conflict_source:
                widget_data['active_conflicts'] = 'N/A'
            if widget_data['corruption_index'] == 'N/A' and not has_corruption_source:
                pass  # deja N/A
            if widget_data['recent_sanctions'] == 0 and not has_sanctions_source:
                widget_data['recent_sanctions'] = 'N/A'

            sources_str = ', '.join(sources_used) if sources_used else 'mock'
            real_sources = [s for s in sources_used if s not in ('fallback', 'mock')]
            result = {
                'success': True,
                'data': widget_data,
                'sources': sources_str,
                'has_real_data': len(real_sources) > 0,
                'real_source_count': len(real_sources),
                'execution_time': round(time.time() - total_start, 2)
            }
            _redis_set('sec:widget_data', result, 1800)
            logger.info(f"[SEC:CELERY] widget_data mis à jour ({result['execution_time']:.1f}s) — {sources_str}")
            return {'status': 'ok', 'sources': sources_str}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_widget_data erreur: {exc}")
        raise self.retry(exc=exc, countdown=600)


# ---------------------------------------------------------------------------
# Tâche 2 : Sanctions (toutes les 4h)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_sanctions', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_sanctions(self):
    """Pré-calcule les données de sanctions OFAC/UE/ONU/DG Trésor"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import get_consolidated_sanctions_data
            result = get_consolidated_sanctions_data()
            if result.get('success'):
                _redis_set('sec:sanctions:summary', result, 21600)
                count = len(result.get('data', []))
                logger.info(f"[SEC:CELERY] sanctions mis à jour — {count} entrées")
                return {'status': 'ok', 'count': count}
            else:
                logger.warning(f"[SEC:CELERY] sanctions: {result.get('error')}")
                return {'status': 'error', 'error': result.get('error')}
    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_sanctions erreur: {exc}")
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 2b : Crime & Interpol via OpenSanctions bulk (toutes les 12h)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_crime_interpol', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=600)
def refresh_crime_interpol(self):
    """Pré-calcule les données Crime organisé + Interpol Red Notices (bulk OpenSanctions)"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import opensanctions_connector

            # Crime organisé
            crime_result = opensanctions_connector.get_crime_entities(limit=500)
            if crime_result.get('success'):
                _redis_set('sec:crime:summary', crime_result, 43200)  # TTL 12h
                logger.info(f"[SEC:CELERY] crime mis à jour — {crime_result.get('total', 0)} entités")
            else:
                logger.warning(f"[SEC:CELERY] crime: {crime_result.get('error')}")

            # Interpol Red Notices
            interpol_result = opensanctions_connector.get_interpol_red_notices(limit=500)
            if interpol_result.get('success'):
                _redis_set('sec:interpol:summary', interpol_result, 43200)  # TTL 12h
                logger.info(f"[SEC:CELERY] interpol mis à jour — {interpol_result.get('total', 0)} fugitifs")
            else:
                logger.warning(f"[SEC:CELERY] interpol: {interpol_result.get('error')}")

            return {
                'status': 'ok',
                'crime': crime_result.get('total', 0),
                'interpol': interpol_result.get('total', 0)
            }
    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_crime_interpol erreur: {exc}")
        raise self.retry(exc=exc, countdown=300)


# ---------------------------------------------------------------------------
# Tâche 2b : Téléchargement mensuel bulk OpenSanctions (crime + sanctions)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.download_opensanctions_bulk', bind=True, max_retries=1,
             time_limit=900, soft_time_limit=840)
@_task_dedup(lock_ttl=900)
def download_opensanctions_bulk(self):
    """Telecharge les datasets bulk OpenSanctions sur disque (mensuel)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance.opensanctions_connector import OpenSanctionsConnector
            connector = OpenSanctionsConnector()
            results = connector.download_all_bulk()
            total = sum(r.get('entities', 0) for r in results.values() if r.get('success'))
            logger.info(f"[SEC:CELERY] OpenSanctions bulk: {total} entites telechargees — {results}")
            return {'status': 'ok', 'datasets': results}
    except Exception as exc:
        logger.error(f"[SEC:CELERY] download_opensanctions_bulk erreur: {exc}")
        raise self.retry(exc=exc, countdown=600)


# ---------------------------------------------------------------------------
# Tâche 2c : instantané public OpenSanctions (quotidien ; lot 8 de l'audit fonctionnel, 20/12/2026)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_opensanctions_snapshot', bind=True, max_retries=0,
             time_limit=300, soft_time_limit=240)
@_task_dedup(lock_ttl=300)
def refresh_opensanctions_snapshot(self):
    """Statistiques et cibles récentes du jeu « sanctions » d'OpenSanctions (données publiques, sans clé).
    Un échec le dit et laisse en place l'instantané précédent, qui expire seul (72 h) : jamais d'instantané vide."""
    from Flask.security_governance import opensanctions_public as osp
    snap = osp.build_snapshot()
    if not snap.get('success'):
        logger.warning(f"[SEC:CELERY] OpenSanctions (public) : {snap.get('error')}")
        return {'success': False, 'error': snap.get('error')}
    _redis_set(osp.REDIS_KEY, snap, osp.REDIS_TTL)
    logger.info(f"[SEC:CELERY] OpenSanctions (public) version {snap.get('version')} : {snap.get('target_count')} cibles, "
                f"{snap.get('rows_read')} lignes lues, {len(snap.get('recent') or [])} récentes")
    return {'success': True, 'version': snap.get('version'), 'target_count': snap.get('target_count')}


# ---------------------------------------------------------------------------
# Tâche 3 : Corruption (toutes les 12h)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_corruption', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_corruption(self):
    """Pré-calcule les données de corruption CPI/World Bank"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import (
                corruption_plugin, cpi_connector,
                worldbank_corruption_connector, get_corruption_fallback
            )
            from datetime import datetime

            result = None

            # Plugin newarchi
            if corruption_plugin:
                try:
                    r = corruption_plugin.run()
                    if r.get('status') == 'success' and len(r.get('data', [])) > 2:
                        result = {
                            'success': True,
                            'timestamp': r['timestamp'],
                            'data': r['data'],
                            'metrics': r['metrics'],
                            'sources': ['Transparency International', 'FATF', 'World Bank'],
                            'plugin_status': 'active'
                        }
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:CORRUPTION] plugin: {e}")

            # Lignes normalisées (corruption_rows) : score absent → ligne absente, classement et tendance publiés par la
            # source ou absents (audit en ligne du 21/12/2026, S4 : rang 0 et « Stable » pour les 199 pays du WGI)
            from Flask.security_governance import corruption_rows as _cr

            # CPI direct
            if not result and cpi_connector:
                try:
                    cpi_r = cpi_connector.get_cpi_data()
                    rows = _cr.cpi_rows(cpi_r.get('data')) if cpi_r.get('success') else []
                    if rows:
                        result = _cr.summary(rows, ['Transparency International CPI'], 'cpi_direct',
                                             datetime.now().isoformat())
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:CORRUPTION] CPI direct: {e}")

            # World Bank WGI (CC.EST)
            if not result and worldbank_corruption_connector:
                try:
                    wb_r = worldbank_corruption_connector.get_latest_data(limit=200)
                    rows = _cr.wgi_rows(wb_r.get('corruption_data')) if wb_r.get('success') else []
                    if len(rows) > 2:
                        result = _cr.summary(rows, ['World Bank WGI (CC.EST)'], 'worldbank_wgi',
                                             datetime.now().isoformat())
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:CORRUPTION] World Bank WGI: {e}")

            # PAS de fallback statique — donnees reelles ou N/A
            if not result:
                result = {
                    'success': False,               # échec déclaré, pas un succès vide (règle 4)
                    'timestamp': datetime.now().isoformat(),
                    'data': [],
                    'metrics': {'pays_surveilles': 0, 'score_moyen_corruption': None},
                    'sources': [],
                    'plugin_status': 'unavailable',
                    'status': 'unavailable',
                    'message': 'Aucune source de corruption disponible (CPI, World Bank, plugin)'
                }
                _redis_set('sec:corruption:summary', result, 1800)  # TTL court pour re-essai rapide
                logger.warning("[SEC:CELERY] corruption: aucune source disponible — N/A")
                return {'status': 'unavailable'}

            _redis_set('sec:corruption:summary', result, 86400)
            logger.info(f"[SEC:CELERY] corruption mis à jour — {len(result.get('data', []))} pays")
            return {'status': 'ok', 'count': len(result.get('data', []))}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_corruption erreur: {exc}")
        raise self.retry(exc=exc, countdown=300)


# ---------------------------------------------------------------------------
# Tâche 4a : référentiel MITRE ATT&CK (quotidien ; lot 8 de l'audit fonctionnel, 20/12/2026)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_attack_groups', bind=True, max_retries=0,
             time_limit=420, soft_time_limit=360)
@_task_dedup(lock_ttl=420)
def refresh_attack_groups(self):
    """Groupes, techniques et campagnes d'Enterprise ATT&CK ; ne retélécharge (55 Mo) qu'à une nouvelle version.
    Un échec le dit et laisse la version précédente en cache."""
    from Flask.security_governance import attack_groups as ag
    previous = _redis_get(ag.REDIS_KEY)
    res = ag.fetch_groups(previous=previous if isinstance(previous, dict) else None)
    if not res.get('success'):
        logger.warning(f"[SEC:CELERY] ATT&CK : {res.get('error')}")
        return {'success': False, 'error': res.get('error')}
    _redis_set(ag.REDIS_KEY, res, ag.REDIS_TTL)
    logger.info(f"[SEC:CELERY] ATT&CK {res.get('version')} : {len(res.get('groups') or [])} groupes")
    return {'success': True, 'version': res.get('version'), 'groups': len(res.get('groups') or [])}


# ---------------------------------------------------------------------------
# Tâche 4b : APT Threats (toutes les 4h)
# ---------------------------------------------------------------------------
OTX_MAX_GROUPS = 25        # interrogations OTX par passage (2 s d'écart), sur les groupes à l'indice daté le plus récent
PRESS_DAYS = 30


def _press_mentions(groups, days=PRESS_DAYS):
    """Mentions de chaque groupe dans les articles des `days` derniers jours (contexte cyber exigé). None si la base
    n'a pas pu être lue (l'échec n'est pas un zéro)."""
    from datetime import datetime, timedelta
    from flask import current_app
    from Flask.security_governance import attack_groups as ag
    db_manager = current_app.config.get('db_manager')
    if not db_manager:
        logger.warning("[SEC:CELERY:APT] db_manager absent : mentions de presse non comptées")
        return None
    conn = None
    try:
        conn = db_manager.get_connection()
        cur = conn.cursor()
        cur.execute(ag.MENTIONS_SQL.replace('%s', '?'), (datetime.now() - timedelta(days=days), ag.SQL_CONTEXT))
        return ag.count_mentions(cur.fetchall(), groups)
    except Exception as e:
        logger.warning(f"[SEC:CELERY:APT] mentions de presse : {e}")
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _otx_reports(groups, key):
    """Nombre de rapports (pulses) OTX et date du plus récent, pour les groupes donnés. {} sans clé."""
    import time
    import requests as _req
    out = {}
    if not key:
        return out
    for g in groups[:OTX_MAX_GROUPS]:
        try:
            resp = _req.get('https://otx.alienvault.com/api/v1/search/pulses',
                            params={'q': g['name'], 'sort': 'modified', 'limit': 10},
                            headers={'X-OTX-API-KEY': key}, timeout=20)
            if resp.status_code == 200:
                data = resp.json()
                dates = [(p.get(f) or '')[:10] for p in data.get('results', []) for f in ('modified', 'created')]
                dates = [d for d in dates if d]
                out[g['attack_id']] = {'count': data.get('count'), 'last': max(dates) if dates else None}
            else:
                logger.warning(f"[SEC:CELERY:APT] OTX {g['name']} : HTTP {resp.status_code}")
            time.sleep(2)
        except Exception as e:
            logger.debug(f"[SEC:CELERY:APT] OTX {g['name']}: {e}")
    return out


@celery.task(name='tasks.security.refresh_apt_threats', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_apt_threats(self):
    """Groupes APT en données réelles : référentiel MITRE ATT&CK (groupes, techniques, campagnes datées), rapports OTX
    si une clé existe, mentions dans la presse collectée (comptées comme mentions, pas comme activité).

    Avant le lot 8 (20/12/2026) : huit groupes écrits dans le code, sévérité et nombre de techniques inventés, ce nombre
    publié comme « IOCs ». Sans référentiel lisible, la tâche échoue et le dit (jamais de liste écrite à la place)."""
    try:
        app = _get_app()
        with app.app_context():
            import os
            from datetime import datetime
            from Flask.security_governance import attack_groups as ag

            attack = _redis_get(ag.REDIS_KEY)
            if not (isinstance(attack, dict) and attack.get('success')):
                attack = ag.fetch_groups()
                if attack.get('success'):
                    _redis_set(ag.REDIS_KEY, attack, ag.REDIS_TTL)
            if not attack.get('success'):
                logger.warning(f"[SEC:CELERY:APT] {attack.get('error')}")
                return {'status': 'error', 'error': attack.get('error')}

            groups = attack.get('groups') or []
            mentions = _press_mentions(groups)

            otx_key = os.environ.get('ALIENVAULT_OTX_API_KEY', '').strip()
            if not otx_key:
                logger.warning("[SEC] ALIENVAULT_OTX_API_KEY non définie — enrichissement OTX désactivé")
            # OTX sur les groupes à l'indice daté le plus récent (campagne, mise à jour ATT&CK)
            ranked = sorted(groups, key=lambda g: (((g.get('campaigns') or [{}])[0].get('last_seen') or ''),
                                                   g.get('modified') or ''), reverse=True)
            otx = _otx_reports(ranked, otx_key)

            today = datetime.now().strftime('%Y-%m-%d')
            records = ag.build_threat_records(attack, mentions, otx, today)
            sources = [attack.get('source')] + (['OTX'] if otx else []) + (['presse collectée'] if mentions is not None else [])
            result = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'data': records,
                'count': len(records),
                'source': ' + '.join(s for s in sources if s),
                'attack_version': attack.get('version'),
                'press_days': PRESS_DAYS if mentions is not None else None,
                'press_error': None if mentions is not None else 'mentions de presse non comptées (base illisible)',
                'groups_mentioned_30d': (sum(1 for r in records if r['mentions_presse_30j'])
                                         if mentions is not None else None),
                'groups_active_90d': sum(1 for r in records if r['derniere_activite'] and
                                         (datetime.now() - datetime.strptime(r['derniere_activite'], '%Y-%m-%d')).days <= 90),
            }
            _redis_set('sec:threats:apt', result, 21600)
            logger.info(f"[SEC:CELERY] apt_threats — {len(records)} groupes ATT&CK {attack.get('version')}, "
                        f"{result['groups_mentioned_30d']} cités dans la presse (30 j), "
                        f"{result['groups_active_90d']} avec activité documentée (90 j)")
            return {'status': 'ok', 'count': len(records)}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_apt_threats erreur: {exc}")
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 5 : Death Stats (toutes les 15 min)
# Pré-calcule compteurs décès jour / semaine / mois → Redis
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_death_stats', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_death_stats(self):
    """Pré-calcule les compteurs de décès (jour, semaine calendaire, mois calendaire)"""
    try:
        app = _get_app()
        with app.app_context():
            from flask import current_app
            from Flask.modules.geopolitical.conflict_detector import ConflictDetector

            db_manager = current_app.config.get('db_manager')
            if not db_manager:
                logger.error("[SEC:CELERY] db_manager absent dans config — death_stats impossible")
                return {'success': False, 'error': 'db_manager absent'}
            detector = ConflictDetector(db_manager=db_manager)

            # TTL = 3× la fréquence du task (*/15min=900s) pour éviter les gaps
            # entre expiry Redis et prochaine écriture (race condition → valeurs érratiques)
            variants = [
                ('sec:death:day1',      lambda: detector.get_death_stats(days=1),          2700),
                ('sec:death:days7',     lambda: detector.get_death_stats(days=7),          2700),
                ('sec:death:days30',    lambda: detector.get_death_stats(days=30),         5400),
                ('sec:death:cal_week',  lambda: detector.get_calendar_death_stats('week'),  2700),
                ('sec:death:cal_month', lambda: detector.get_calendar_death_stats('month'), 5400),
            ]

            computed = 0
            for key, fn, ttl in variants:
                try:
                    result = fn()
                    result['success'] = True
                    _redis_set(key, result, ttl)
                    computed += 1
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:DEATH] {key}: {e}")

            logger.info(f"[SEC:CELERY] death_stats mis à jour — {computed}/{len(variants)} variantes")
            return {'status': 'ok', 'computed': computed}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_death_stats erreur: {exc}")
        raise self.retry(exc=exc, countdown=60)


# ---------------------------------------------------------------------------
# Tâche 6 : Local Conflicts GeoJSON (toutes les 30 min)
# Pré-calcule ConflictDetector.detect() → Redis sec:local_conflicts:7_1
# Évite le calcul SpaCy NER live (10s+) sur les routes gunicorn
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_local_conflicts', bind=True, max_retries=2,
             time_limit=1500, soft_time_limit=1440)
@_task_dedup(lock_ttl=1500)
def refresh_local_conflicts(self):
    """Pré-calcule les conflits locaux (SpaCy NER RSS) → Redis cross-workers."""
    try:
        app = _get_app()
        with app.app_context():
            from flask import current_app
            from Flask.modules.geopolitical.conflict_detector import ConflictDetector
            import os

            db_manager = current_app.config.get('db_manager')
            entity_extractor = current_app.config.get('entity_extractor')

            if not db_manager:
                logger.error("[SEC:CELERY] db_manager absent dans config — local_conflicts impossible")
                return {'success': False, 'error': 'db_manager absent'}
            detector = ConflictDetector(entity_extractor=entity_extractor, db_manager=db_manager)

            # Calculer les deux variantes les plus demandées
            variants = [
                ('sec:local_conflicts:7_1',  lambda d=detector: d.detect(days=7,  min_articles=1), 1800),
                ('sec:local_conflicts:14_1', lambda d=detector: d.detect(days=14, min_articles=1), 1800),
            ]
            computed = 0
            for key, fn, ttl in variants:
                try:
                    result = fn()
                    _redis_set(key, result, ttl)
                    n_features = len(result.get('geojson', {}).get('features', []))
                    articles   = result.get('articles_analyzed', 0)
                    logger.info(
                        "[SEC:CELERY] local_conflicts %s — %d zones, %d articles analysés",
                        key, n_features, articles,
                    )
                    computed += 1
                except Exception as e:
                    logger.warning("[SEC:CELERY:CONFLICTS] %s: %s", key, e)

            # Liberer la memoire des structures NER intermediaires
            del detector
            import gc
            gc.collect()
            return {'status': 'ok', 'computed': computed}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_local_conflicts erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 7 : CVE/NVD (toutes les 4h)
# Pré-calcule CISA KEV + NVD critiques → Redis sec:threats:cve
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_cve_threats', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_cve_threats(self):
    """Pré-calcule les vulnérabilités CVE (CISA KEV + NVD) → Redis cross-workers."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import (
                threat_plugin,
                _fetch_cisa_kev_live,
                _fetch_nvd_critical_cves,
                _fetch_nvd_cvss_scores,
            )
            import re as _re
            from datetime import datetime

            # CISA KEV — source primaire (description + cibles toujours renseignés)
            cve_data = _fetch_cisa_kev_live(limit=20)
            nvd = _fetch_nvd_critical_cves(limit=10)

            # Construire lookup CVSS depuis NVD pour enrichir CISA KEV
            nvd_cvss_lookup = {}
            for n in nvd:
                nid = n.get('menace', '')
                sev = str(n.get('severite', ''))
                m_score = _re.search(r'(\d+\.?\d*)', sev)
                if nid and m_score:
                    nvd_cvss_lookup[nid] = float(m_score.group(1))

            # Enrichir CISA KEV avec scores CVSS du NVD (batch critique)
            for d in cve_data:
                cid = d.get('menace', '')
                if cid in nvd_cvss_lookup:
                    score = nvd_cvss_lookup[cid]
                    d['severite'] = f'CVSS {score}'

            # Lookup NVD individuel pour les CISA KEV sans score (max 5, rate-limited)
            missing_ids = [d.get('menace', '') for d in cve_data
                           if d.get('menace') and 'CVSS' not in str(d.get('severite', ''))]
            if missing_ids:
                extra_scores = _fetch_nvd_cvss_scores(missing_ids)
                for d in cve_data:
                    cid = d.get('menace', '')
                    if cid in extra_scores:
                        d['severite'] = f'CVSS {extra_scores[cid]}'
                logger.info(f"[SEC:CELERY:CVE] NVD lookup enrichi {len(extra_scores)}/{len(missing_ids)} CVE")

            # Ajouter les CVE NVD absentes de CISA KEV
            existing_ids = {d.get('menace', '') for d in cve_data}
            for n in nvd:
                if n.get('menace', '') not in existing_ids:
                    cve_data.append(n)
                    existing_ids.add(n.get('menace', ''))

            # Plugin newarchi (enrichissement uniquement — ajoute les IDs absents de CISA/NVD)
            if threat_plugin:
                try:
                    pr = threat_plugin.run({'threat_type': 'cve'})
                    plugin_cves = [d for d in pr.get('data', []) if d.get('type') == 'Vulnerabilité']
                    for pd in plugin_cves:
                        pid = pd.get('menace', '')
                        if pid and pid not in existing_ids:
                            cve_data.append(pd)
                            existing_ids.add(pid)
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:CVE] plugin: {e}")

            # Normaliser (même logique que la route)
            normalized = []
            for d in cve_data:
                sev_raw = str(d.get('severite', '') or '')
                cvss_score = 0.0
                m = _re.search(r'(\d+\.?\d*)', sev_raw)
                if m:
                    cvss_score = float(m.group(1))
                if 'critical' in sev_raw.lower() or cvss_score >= 9.0:
                    severity_label = 'CRITICAL'
                elif 'high' in sev_raw.lower() or cvss_score >= 7.0:
                    severity_label = 'HIGH'
                elif 'medium' in sev_raw.lower() or cvss_score >= 4.0:
                    severity_label = 'MEDIUM'
                elif sev_raw:
                    severity_label = 'LOW'
                else:
                    severity_label = 'UNKNOWN'
                normalized.append({
                    **d,
                    'cvss': cvss_score,
                    'cvss_score': cvss_score,
                    'severity': severity_label,
                    'severite': severity_label,
                    'affected_software': ([d['cibles']] if d.get('cibles') else d.get('affected_software', [])),
                    'publication_date': d.get('premiere_observation', d.get('publication_date', '')),
                    'cve_id': d.get('menace', d.get('cve_id', '')),
                })

            if not normalized:
                logger.warning("[SEC:CELERY] cve_threats: résultat vide — Redis non mis à jour (route fera calcul live)")
                return {'status': 'empty', 'count': 0}

            result = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'source': 'CISA KEV + NVD',
                'data': normalized,
                'count': len(normalized),
                'critical_count': sum(1 for d in normalized if d.get('severity') == 'CRITICAL'),
            }
            _redis_set('sec:threats:cve', result, 43200)   # 12h — refresh 4h → 3× marge
            logger.info(f"[SEC:CELERY] cve_threats mis à jour — {len(normalized)} CVE ({result['critical_count']} critiques)")
            return {'status': 'ok', 'count': len(normalized)}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_cve_threats erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 8 : OCHA/HDX (toutes les 6h) — consolidé en une seule clé
# Pré-calcule toutes les sections OCHA → Redis sec:ocha:data
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_ocha_data', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_ocha_data(self):
    """Pré-calcule toutes les sections OCHA/HDX → Redis sec:ocha:data (consolidated)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import ocha_connector, _fetch_ocha_hdx_conflicts
            from datetime import datetime
            import concurrent.futures

            sections = {}

            if ocha_connector:
                def _fetch(name, fn):
                    try:
                        return name, fn()
                    except Exception as e:
                        logger.warning(f"[SEC:CELERY:OCHA] {name}: {e}")
                        return name, None

                fetches = [
                    ('crisis',        ocha_connector.get_crisis_data),
                    ('conflicts',     ocha_connector.get_conflict_data),
                    ('displacement',  ocha_connector.get_displacement_data),
                    ('humanitarian',  ocha_connector.get_humanitarian_access),
                    ('summary',       ocha_connector.get_summary),
                ]
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
                    futs = [ex.submit(_fetch, name, fn) for name, fn in fetches]
                    for f in concurrent.futures.as_completed(futs, timeout=30):
                        try:
                            name, data = f.result()
                            if data:
                                sections[name] = data
                        except Exception as e:
                            logger.warning(f"[SEC:CELERY:OCHA] future: {e}")

            # PAS de fallback statique — donnees reelles ou N/A
            if 'crisis' not in sections:
                ocha_datasets = _fetch_ocha_hdx_conflicts()
                if ocha_datasets:
                    sections['crisis'] = {
                        'success': True,
                        'crises': [],
                        'ocha_datasets': ocha_datasets[:5],
                        'source': 'OCHA HDX (datasets uniquement)',
                        'status': 'partial',
                    }
                else:
                    sections['crisis'] = {
                        'success': True,
                        'crises': [],
                        'ocha_datasets': [],
                        'source': 'N/A',
                        'status': 'unavailable',
                        'message': 'Connecteur OCHA indisponible',
                    }

            result = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'sections': sections,
            }
            _redis_set('sec:ocha:data', result, 64800)   # 18h — refresh 6h → 3× marge
            logger.info(f"[SEC:CELERY] ocha_data mis à jour — {list(sections.keys())} sections")
            return {'status': 'ok', 'sections': list(sections.keys())}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_ocha_data erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=180)


# ---------------------------------------------------------------------------
# Tâche 9 : ACLED/UCDP (toutes les 2h)
# Pré-calcule recent events + summary → Redis sec:acled:recent + sec:acled:summary
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_acled_data', bind=True, max_retries=2,
             time_limit=1200, soft_time_limit=1140)
@_task_dedup(lock_ttl=300)
def refresh_acled_data(self):
    """Pré-calcule les données ACLED/UCDP (recent + summary) → Redis cross-workers."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import (
                conflict_service, acled_hdx_connector, acled_connector,
                _get_static_active_conflicts,
            )
            from datetime import datetime

            computed = 0

            # --- Recent events (days=7, limit=100 — paramètres par défaut) ---
            try:
                events = None
                if conflict_service and conflict_service.is_available():
                    events = conflict_service.get_recent_events(days=7, limit=100)
                    source = 'UCDP (ConflictService)'
                if not events and acled_connector:
                    events = acled_connector.get_recent_events(days=7, limit=100)
                    source = 'ACLED API'
                if not events:
                    events = []
                    source = 'N/A'
                recent_result = {
                    'success': True,
                    'events': events,
                    'count': len(events),
                    'period_days': 7,
                    'source': source,
                    'timestamp': datetime.now().isoformat(),
                }
                _redis_set('sec:acled:recent', recent_result, 21600)  # 6h — refresh 2h → 3× marge
                computed += 1
                logger.info(f"[SEC:CELERY] acled:recent — {len(events)} événements ({source})")
            except Exception as e:
                logger.warning(f"[SEC:CELERY:ACLED] recent: {e}")

            # --- Summary (months=1, 8 pays prioritaires) ---
            try:
                summary = None
                if acled_hdx_connector:
                    from Flask.security_governance.acled_hdx_connector import PRIORITY_HOTSPOTS
                    hdx_data = acled_hdx_connector.get_recent_conflicts(months=1, countries=PRIORITY_HOTSPOTS)
                    if hdx_data.get('success') and hdx_data.get('total_events', 0) > 0:
                        top = hdx_data.get('top_countries', [])
                        by_type = [{'type': f"Conflits — {tc['country']}", 'count': tc['count']}
                                   for tc in top[:6]] if top else \
                                  [{'type': 'Political Violence', 'count': hdx_data['total_events']}]
                        summary = {
                            'success': True,
                            'total_events': hdx_data['total_events'],
                            'total_fatalities': hdx_data.get('total_fatalities', 0),
                            'top_countries': top,
                            'by_country': hdx_data.get('by_country', {}),
                            'events_sample': hdx_data.get('events_sample', []),
                            'by_type': by_type,
                            'sources_used': ['ACLED'],
                            'by_source': {'ACLED': hdx_data['total_events']},
                            'source': hdx_data.get('source', 'ACLED via HDX'),
                            'timestamp': datetime.now().isoformat(),
                        }
                if not summary and conflict_service and conflict_service.is_available():
                    summary = conflict_service.get_security_summary(days=7)
                    summary['timestamp'] = datetime.now().isoformat()
                if summary:
                    _redis_set('sec:acled:summary', summary, 21600)  # 6h — refresh 2h → 3× marge
                    computed += 1
                    logger.info(f"[SEC:CELERY] acled:summary — {summary.get('total_events', 0)} événements")
            except Exception as e:
                logger.warning(f"[SEC:CELERY:ACLED] summary: {e}")

            return {'status': 'ok', 'computed': computed}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_acled_data erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 10 : OTX AlienVault (toutes les 6h) — consolidé en une seule clé
# Pré-calcule pulses + threats + summary → Redis sec:otx:data
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_otx_data', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_otx_data(self):
    """Pré-calcule les données OTX AlienVault → Redis sec:otx:data (consolidated)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance import alienvault_connector
            from datetime import datetime

            if not alienvault_connector:
                logger.info("[SEC:CELERY:OTX] Connecteur absent — skip")
                return {'status': 'skip', 'reason': 'connector_unavailable'}

            import concurrent.futures

            def _fetch(name, fn, *args, **kwargs):
                try:
                    return name, fn(*args, **kwargs)
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:OTX] {name}: {e}")
                    return name, None

            fetches = [
                ('pulses',  alienvault_connector.get_subscribed_pulses, [], {'limit': 50, 'days': 7}),
                ('threats', alienvault_connector.get_recent_threats,    [], {'days': 7, 'limit': 50}),
                ('summary', alienvault_connector.get_threat_summary,    [], {}),
            ]

            sections = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                futs = [ex.submit(_fetch, name, fn, *a, **kw) for name, fn, a, kw in fetches]
                for f in concurrent.futures.as_completed(futs, timeout=30):
                    try:
                        name, data = f.result()
                        if data:
                            sections[name] = data
                    except Exception as e:
                        logger.warning(f"[SEC:CELERY:OTX] future: {e}")

            if not sections:
                logger.warning("[SEC:CELERY:OTX] Aucune donnée récupérée")
                return {'status': 'empty'}

            result = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'sections': sections,
            }
            _redis_set('sec:otx:data', result, 64800)   # 18h — refresh 6h → 3× marge
            logger.info(f"[SEC:CELERY] otx_data mis à jour — {list(sections.keys())} sections")
            return {'status': 'ok', 'sections': list(sections.keys())}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_otx_data erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=180)


# ---------------------------------------------------------------------------
# Tâche 11 : GDELT Recent News (toutes les 30 min)
# Pré-calcule /api/acled/recent-news (48h, 30 events) → Redis sec:gdelt:recent_news:48_30
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_gdelt_recent_news', bind=True, max_retries=2,
             time_limit=1200, soft_time_limit=1140)
@_task_dedup(lock_ttl=300)
def refresh_gdelt_recent_news(self):
    """Rafraîchit la partie RSS de sec:gdelt:recent_news:48_30.

    NOTE (2026-05-23): la partie GDELT est désormais injectée par
    update_gdelt_conflicts (tâche unifiée */30min dans scheduled_tasks.py).
    Cette tâche ne fait AUCUN appel GDELT — elle ne rafraîchit que les RSS
    conflits et les fusionne avec les events GDELT existants dans Redis.
    """
    try:
        app = _get_app()
        with app.app_context():
            from datetime import datetime
            # Lire les events GDELT existants depuis Redis (tier-2 fallback)
            gdelt_events = []
            try:
                old = _redis_get('sec:gdelt:recent_news:48_30')
                if old:
                    gdelt_events = [
                        e for e in old.get('events', [])
                        if e.get('data_source') == 'GDELT'
                    ][:15]
            except Exception:
                pass

            # Rafraîchir uniquement les RSS conflits (pas d'appel GDELT)
            from Flask.security_governance import conflict_rss_analyzer
            rss_events = []
            rss_count = 0
            if conflict_rss_analyzer:
                try:
                    rss_result = conflict_rss_analyzer.extract_conflict_events(days=2)
                    if rss_result and rss_result.get('success'):
                        for ev in rss_result.get('events', [])[:15]:
                            rss_events.append({
                                'date': ev.get('date', '')[:10],
                                'country': ev.get('country', 'Unknown'),
                                'event_type': ev.get('event_type', 'Conflict'),
                                'description': ev.get('description', ev.get('title', '')),
                                'source_name': 'RSS Local',
                                'source_url': '',
                                'data_source': 'RSS',
                            })
                        rss_count = rss_result.get('total_events', 0)
                except Exception as e:
                    logger.warning(f"[SEC:CELERY:GDELT_NEWS] RSS: {e}")

            combined = sorted(
                gdelt_events + rss_events,
                key=lambda x: x.get('date', ''), reverse=True
            )[:30]

            if not combined:
                logger.warning("[SEC:CELERY] gdelt_recent_news: résultat vide — Redis non mis à jour")
                return {'status': 'empty'}

            result = {
                'success': True,
                'events': combined,
                'total': len(combined),
                'period_hours': 48,
                'sources': {'GDELT': len(gdelt_events), 'RSS': rss_count},
                'timestamp': datetime.now().isoformat(),
            }
            _redis_set('sec:gdelt:recent_news:48_30', result, 1800)
            logger.info(
                "[SEC:CELERY] gdelt_recent_news mis à jour — %d événements (GDELT:%d preserved, RSS:%d fresh)",
                len(combined), len(gdelt_events), len(rss_events)
            )
            return {'status': 'ok', 'count': len(combined)}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_gdelt_recent_news erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=120)


# ---------------------------------------------------------------------------
# Tâche 11 : Scan Cyber RSS (1x/jour à 3h30 UTC)
# Cherche CVE, APT, malware dans TOUS les articles — aucun filtre catégorie.
# Redis sec:cyber:rss TTL 90000s (25h)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.scan_cyber_rss', bind=True, max_retries=1,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=600)
def scan_cyber_rss(self):
    """Scanne les articles RSS pour l'intelligence cyber (CVE, APT, malware).
    Requête sur ALL articles par mots-clés — sans filtre catégorie.
    Résultat stocké Redis → route lit le cache sans calcul live."""
    try:
        app = _get_app()
        with app.app_context():
            import re
            import os
            import sqlite3
            from datetime import datetime, timedelta
            from flask import current_app

            # ── Connexion DB ──────────────────────────────────────────────
            db_manager = current_app.config.get('db_manager')
            if not db_manager:
                logger.error("[SEC:CELERY] db_manager absent dans config — scan_cyber_rss impossible")
                return {'success': False, 'error': 'db_manager absent'}
            conn = db_manager.get_connection()

            cursor = conn.cursor()

            # ── Mots-clés cyber FR + EN ───────────────────────────────────
            CYBER_KEYWORDS = [
                # Français
                'cyberattaque', 'piratage', 'rançongiciel', 'vulnérabilité',
                'logiciel malveillant', 'fuite de données', 'violation de données',
                'phishing', 'hameçonnage', 'cyberespionnage', 'sabotage informatique',
                'intrusion informatique', 'cybersécurité',
                # Anglais
                'ransomware', 'malware', 'data breach', 'zero-day', 'exploit',
                'phishing', 'backdoor', 'trojan', 'botnet', 'DDoS',
                'supply chain attack', 'cyberattack', 'hacking', 'spyware',
                'keylogger', 'rootkit', 'wiper', 'infostealer',
            ]

            APT_NAMES = [
                'APT28', 'APT29', 'APT41', 'APT10', 'APT32', 'APT33', 'APT38',
                'Lazarus', 'Sandworm', 'Cozy Bear', 'Fancy Bear', 'Kimsuky',
                'Turla', 'FIN7', 'REvil', 'LockBit', 'Cl0p', 'BlackCat', 'ALPHV',
                'Conti', 'Volt Typhoon', 'Salt Typhoon', 'Scattered Spider',
                'WannaCry', 'NotPetya', 'Emotet', 'TrickBot', 'Cobalt Strike',
            ]

            since = (datetime.now() - timedelta(days=3)).isoformat()

            # ── Construire WHERE clause ───────────────────────────────────
            kw_clauses = []
            kw_params = []

            for kw in CYBER_KEYWORDS:
                kw_clauses.append('(LOWER(a.title) LIKE ? OR LOWER(a.content) LIKE ?)')
                kw_params.extend([f'%{kw.lower()}%', f'%{kw.lower()}%'])

            # CVE pattern — paramétré (% dans litéraux SQL confond psycopg2)
            kw_clauses.append('(a.title LIKE ? OR a.content LIKE ?)')
            kw_params.extend(['%CVE-%', '%CVE-%'])

            for apt in APT_NAMES:
                kw_clauses.append('(a.title LIKE ? OR a.content LIKE ?)')
                kw_params.extend([f'%{apt}%', f'%{apt}%'])

            sql = f"""
                SELECT a.id, a.title, a.link, a.pub_date, a.feed_url,
                       SUBSTR(a.content, 1, 2000) as content
                FROM articles a
                WHERE a.pub_date > ?
                  AND ({' OR '.join(kw_clauses)})
                ORDER BY a.pub_date DESC
                LIMIT 500
            """
            cursor.execute(sql, [since] + kw_params)
            rows = cursor.fetchall()

            # ── Extraction ────────────────────────────────────────────────
            cve_pattern = re.compile(r'CVE-\d{4}-\d{4,7}', re.IGNORECASE)
            cves_found = {}
            apts_found = {}
            kw_freq = {}
            articles = []

            for row in rows:
                art_id, title, link, pub_date, feed_url, content = row
                text = f"{title or ''} {content or ''}"
                text_lower = text.lower()

                art_cves = list({c.upper() for c in cve_pattern.findall(text)})
                for cve in art_cves:
                    cves_found[cve] = cves_found.get(cve, 0) + 1

                art_apts = []
                for apt in APT_NAMES:
                    if apt.lower() in text_lower:
                        apts_found[apt] = apts_found.get(apt, 0) + 1
                        if apt not in art_apts:
                            art_apts.append(apt)

                art_kws = []
                for kw in CYBER_KEYWORDS:
                    if kw.lower() in text_lower:
                        kw_freq[kw] = kw_freq.get(kw, 0) + 1
                        if kw not in art_kws:
                            art_kws.append(kw)

                articles.append({
                    'title': title or '',
                    'link': link or '',
                    'pub_date': pub_date or '',
                    'feed_url': feed_url or '',
                    'cves': art_cves[:5],
                    'apts': art_apts[:5],
                    'keywords': art_kws[:5],
                })

            top_cves = dict(sorted(cves_found.items(), key=lambda x: x[1], reverse=True)[:20])
            top_apts = dict(sorted(apts_found.items(), key=lambda x: x[1], reverse=True)[:15])
            top_kws  = dict(sorted(kw_freq.items(),   key=lambda x: x[1], reverse=True)[:20])

            result = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'period_days': 3,
                'articles_found': len(articles),
                'articles': articles[:30],
                'cves_extracted': top_cves,
                'apts_extracted': top_apts,
                'keywords_freq': top_kws,
                'source': 'Scan RSS — tous flux, mots-clés cyber FR+EN',
            }
            _redis_set('sec:cyber:rss', result, 90000)
            logger.info(
                f"[SEC:CELERY] scan_cyber_rss — {len(articles)} articles, "
                f"{len(cves_found)} CVEs uniques, {len(apts_found)} APT/malware"
            )
            return {'status': 'ok', 'articles': len(articles), 'cves': len(cves_found)}

    except Exception as exc:
        logger.error(f"[SEC:CELERY] scan_cyber_rss erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=300)


# ---------------------------------------------------------------------------
# Tache 12 : abuse.ch Threat Intelligence (1x/jour)
# MalwareBazaar + ThreatFox + URLhaus → Redis sec:abuse_ch:overview
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_abuse_ch', bind=True, max_retries=2,
             time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def refresh_abuse_ch(self):
    """Pre-calcule la vue consolidee abuse.ch (malware + IOCs + URLs)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance.abuse_ch_connector import get_abuse_ch_connector
            connector = get_abuse_ch_connector()
            overview = connector.get_threat_overview()
            if overview.get('success'):
                _redis_set('sec:abuse_ch:overview', overview, 86400)
                stats = overview.get('stats', {})
                logger.info(
                    "[SEC:CELERY] abuse.ch — %d IOCs, %d familles malware, %d URLs, %d APTs",
                    stats.get('iocs_last_3_days', 0),
                    stats.get('malware_families_active', 0),
                    stats.get('malicious_urls_recent', 0),
                    stats.get('apt_groups_detected', 0),
                )
                return {'status': 'ok', **stats}
            else:
                logger.warning("[SEC:CELERY] abuse.ch — echec: %s", overview.get('error', '?'))
                return {'status': 'error'}
    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_abuse_ch erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=300)


# ---------------------------------------------------------------------------
# Tache 13 : ICC / CPI (1x/semaine)
# Situations + mandats → Redis sec:icc:overview
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_icc_data', bind=True, max_retries=2,
             time_limit=300, soft_time_limit=240)
@_task_dedup(lock_ttl=300)
def refresh_icc_data(self):
    """Pre-calcule la vue ICC/CPI (situations, mandats, fugitifs)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance.icc_connector import get_icc_connector
            connector = get_icc_connector()
            overview = connector.get_overview()
            if overview.get('success'):
                _redis_set('sec:icc:overview', overview, 604800)  # 7 jours
                stats = overview.get('stats', {})
                logger.info(
                    "[SEC:CELERY] ICC — %d situations actives, %d mandats, %d fugitifs",
                    stats.get('active_situations', 0),
                    stats.get('total_warrants', 0),
                    stats.get('at_large', 0),
                )
                # Enrichir l'indice de risque par pays (severity_multiplier)
                country_flags = connector.get_all_countries_flags()
                if country_flags:
                    _redis_set('sec:icc:country_flags', country_flags, 604800)
                return {'status': 'ok', **stats}
            else:
                logger.warning("[SEC:CELERY] ICC — echec")
                return {'status': 'error'}
    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_icc_data erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=300)


# ---------------------------------------------------------------------------
# Tache 14 : GDACS - Catastrophes naturelles (1x/heure)
# Seismes, inondations, cyclones, feux → Redis sec:gdacs:overview
# Source: https://www.gdacs.org/ (ONU / JRC)
# ---------------------------------------------------------------------------
@celery.task(name='tasks.security.refresh_gdacs', bind=True, max_retries=2,
             time_limit=300, soft_time_limit=240)
@_task_dedup(lock_ttl=300)
def refresh_gdacs(self):
    """Pre-calcule la vue GDACS (catastrophes naturelles mondiales)."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.security_governance.gdacs_connector import GDACSConnector
            connector = GDACSConnector()
            overview = connector.get_overview()
            if overview.get('success'):
                _redis_set('sec:gdacs:overview', overview, 3600)  # 1h
                stats = overview.get('stats', {})
                by_type = stats.get('by_type', {})
                logger.info(
                    "[SEC:CELERY] GDACS — %d evenements, %d pays, alertes R:%d O:%d G:%d",
                    overview.get('total_events', 0),
                    stats.get('countries_affected', 0),
                    stats.get('by_alert', {}).get('Red', 0),
                    stats.get('by_alert', {}).get('Orange', 0),
                    stats.get('by_alert', {}).get('Green', 0),
                )
                return {'status': 'ok', 'events': overview.get('total_events', 0)}
            else:
                logger.warning("[SEC:CELERY] GDACS — echec: %s", overview.get('error', '?'))
                return {'status': 'error'}
    except Exception as exc:
        logger.error(f"[SEC:CELERY] refresh_gdacs erreur: {exc}", exc_info=True)
        raise self.retry(exc=exc, countdown=300)

