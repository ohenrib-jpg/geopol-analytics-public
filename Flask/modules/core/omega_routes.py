"""
Omega Engine — Routes API
Endpoints REST + SSE pour le dashboard EMMA.
"""
import json
import logging
import queue
import threading
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context
from datetime import datetime
from Flask.utils.access import login_quota, superadmin_required

logger = logging.getLogger(__name__)

# ─── Redis (partagé entre workers gunicorn) ───────────────────────────────────
try:
    import redis as _redis_mod
    _redis_client = None

    def _get_redis():
        global _redis_client
        if _redis_client is None:
            import os
            _redis_client = _redis_mod.from_url(
                os.environ.get('REDIS_URL', 'redis://localhost:6379/0'),
                decode_responses=True,
                socket_timeout=2,
            )
        return _redis_client

    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    logger.warning('[OMEGA] redis-py non disponible — rapports DS_Agent en mémoire locale uniquement')

# Import pour les métriques d'apprentissage
try:
    from DS_Agent.insights_store import get_omega_threshold_store
    OMEGA_THRESHOLD_STORE_AVAILABLE = True
except ImportError:
    OMEGA_THRESHOLD_STORE_AVAILABLE = False
    logger.warning('[OMEGA] DS_Agent.insights_store non disponible — endpoints learning-metrics désactivés')

# ─── Gestion des seuils Omega ────────────────────────────────────────────────

def load_omega_thresholds() -> dict:
    """
    Charge les seuils depuis Flask/config/omega_thresholds.json.
    Si le fichier n'existe pas, crée-le avec les valeurs par défaut.
    """
    import json
    from pathlib import Path
    from Flask.lib.omega_engine import NUMERIC_METRICS, COUNT_METRICS

    config_path = Path(__file__).parent.parent.parent / 'config' / 'omega_thresholds.json'
    config_path.parent.mkdir(parents=True, exist_ok=True)

    if config_path.exists():
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get('thresholds', {})
        except Exception as e:
            logger.warning('[OMEGA] Erreur lecture seuils: %s — utilisation des defaults', e)

    # Créer les seuils par défaut
    thresholds = {}
    for key, _, threshold, _, _pol in NUMERIC_METRICS:
        thresholds[key] = threshold
    for key, _, threshold, _pol in COUNT_METRICS:
        thresholds[key] = threshold

    # Sauvegarder
    data = {
        'version': '1.0',
        'last_updated': '2026-03-20T00:00:00Z',
        'thresholds': thresholds
    }
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    logger.info('[OMEGA] Fichier seuils créé avec valeurs par défaut: %s', config_path)
    return thresholds


def save_omega_thresholds(thresholds: dict):
    """
    Sauvegarde les seuils dans Flask/config/omega_thresholds.json.
    """
    import json
    from pathlib import Path
    from datetime import datetime

    config_path = Path(__file__).parent.parent.parent / 'config' / 'omega_thresholds.json'
    config_path.parent.mkdir(parents=True, exist_ok=True)

    data = {
        'version': '1.0',
        'last_updated': datetime.utcnow().isoformat() + 'Z',
        'thresholds': thresholds
    }
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    logger.info('[OMEGA] %d seuils sauvegardés dans %s', len(thresholds), config_path)


# ─── SSE broadcast ────────────────────────────────────────────────────────────
# Queue partagée : chaque sweep y pousse un event pour tous les clients connectés
_sse_clients: list[queue.Queue] = []
_sse_lock = threading.Lock()

# ─── DS‑Agent reports FIFO ────────────────────────────────────────────────────
# Queue FIFO de rapports courts (max 10) envoyés par DS_Agent pour le dashboard
_ds_agent_reports: list[dict] = []
_ds_agent_lock = threading.Lock()
_DS_AGENT_MAX = 10


def notify_sse_clients(omega_dict: dict):
    """Appelé depuis job_omega_sweep après chaque sweep."""
    payload = json.dumps({'type': 'sweep', 'data': omega_dict}, ensure_ascii=False)
    with _sse_lock:
        dead = []
        for q in _sse_clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            _sse_clients.remove(q)


# ─── Blueprint factory ────────────────────────────────────────────────────────

def create_omega_blueprint(ctx) -> Blueprint:
    bp = Blueprint('omega', __name__, url_prefix='/api/omega')

    # ── GET /api/omega/situation ────────────────────────────────────────────────
    @bp.route('/situation')
    def get_situation():
        """
        Endpoint agrégé pour la Situation Card.
        Retourne en un seul appel : delta, sparklines, DS_Agent report, niveau de risque.
        Query params:
            - sparkline_hours: heures de recul pour sparklines (défaut 24, max 168)
            - sparkline_metrics: métriques pour sparklines (défaut: top 5 significatives)
        """
        try:
            from Flask.lib.omega_memory import omega_memory
            from Flask.lib.omega_engine import NUMERIC_METRICS, COUNT_METRICS, DOMAIN_METRICS

            sparkline_hours = request.args.get('sparkline_hours', default=24, type=int)
            sparkline_hours = max(1, min(sparkline_hours, 168))

            # 1. Delta courant
            delta = omega_memory.get_latest_delta()
            if not delta:       # aucun balayage comparé : direction et comptes absents, pas « STABLE » et zéros (O0)
                delta = {'direction': None, 'changes': [], 'critical_count': None, 'high_count': None}

            # 2. Niveau de risque enrichi (unifié avec résonance)
            cc = delta.get('critical_count')
            hc = delta.get('high_count')
            direction = delta.get('direction')
            resonance_score = None
            if REDIS_AVAILABLE:
                try:
                    raw_res = _get_redis().get('omega:resonance:score')
                    if raw_res:
                        resonance_score = json.loads(raw_res)
                except Exception:
                    pass
            # Le niveau publié est celui du balayage (omega:risk_level:last), pas un recalcul ici sans le renfort de
            # l'Archiviste, qui pouvait différer de celui que lisent le Trade-Bot et l'Investo-Meter (O0, 22/10/2026).
            # Absent : None, jamais « STABLE ».
            from Flask.lib.omega_engine import final_risk_level
            changes = delta.get('changes', [])
            risk_level = final_risk_level(_get_redis()) if REDIS_AVAILABLE else None
            # Prendre les 5 premières (déjà triées par sévérité)
            spark_keys = [c['key'] for c in changes[:5] if c.get('key')]
            # Fallback si pas assez de changes
            if len(spark_keys) < 3:
                defaults = ['vix', 'conflict_events', 'gold', 'thermal_world_24h', 'news_count']
                for dk in defaults:
                    if dk not in spark_keys:
                        spark_keys.append(dk)
                    if len(spark_keys) >= 5:
                        break

            sparklines = omega_memory.get_timeseries_multi(spark_keys, sparkline_hours)

            # 4. DS_Agent reports — Redis d'abord (partagé entre workers), fallback mémoire
            ds_report = None
            if REDIS_AVAILABLE:
                try:
                    raw = _get_redis().get('omega:ds_agent_report')
                    if raw:
                        ds_report = json.loads(raw)
                except Exception as _re:
                    logger.debug('[OMEGA] Redis read ds_agent_report: %s', _re)
            if ds_report is None:
                with _ds_agent_lock:
                    if _ds_agent_reports:
                        ds_report = _ds_agent_reports[-1]  # le plus récent (fallback)

            # 5. Stats mémoire (pour affichage)
            stats = omega_memory.get_stats()

            # 6. Grouper les changes par domaine
            domain_lookup = {}
            for domain, keys in DOMAIN_METRICS.items():
                for k in keys:
                    domain_lookup[k] = domain
            changes_by_domain = {}
            for c in changes:
                d = domain_lookup.get(c.get('key'), 'other')
                changes_by_domain.setdefault(d, []).append(c)

            result = {
                'direction': direction,
                'risk_level': risk_level,
                'critical_count': cc,
                'high_count': hc,
                'changes': changes,
                'changes_by_domain': changes_by_domain,
                'domains': list(DOMAIN_METRICS.keys()),
                'snapshot_time': delta.get('snapshot_time'),
                'sparklines': {k: v for k, v in sparklines.items()},
                'sparkline_hours': sparkline_hours,
                'ds_agent_report': ds_report,
                'total_metrics': len(NUMERIC_METRICS) + len(COUNT_METRICS),
                'timeseries_points': stats.get('timeseries_points', 0),
                'last_run': stats.get('last_run'),
                'resonance': resonance_score,
            }

            # Write-through Redis pour le snapshot homepage (Niveau 2)
            if REDIS_AVAILABLE:
                try:
                    _get_redis().setex('omega:situation:latest', 600, json.dumps({
                        'direction': direction,
                        'risk_level': risk_level,
                        'critical_count': cc,
                        'high_count': hc,
                    }))
                except Exception:
                    pass

            return jsonify(result)
        except Exception as e:
            logger.error('[OMEGA API] situation: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/current ────────────────────────────────────────────────
    @bp.route('/current')
    def get_current():
        """Dernier omega calculé."""
        try:
            from Flask.lib.omega_memory import omega_memory
            data = omega_memory.get_latest_delta()
            if data:
                return jsonify(data)
            return jsonify({'direction': 'STABLE', 'changes': [], 'message': 'Aucun omega — en attente du premier sweep'})
        except Exception as e:
            logger.error('[OMEGA API] current: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/history ────────────────────────────────────────────────
    @bp.route('/history')
    def get_history():
        """3 derniers runs (hot memory)."""
        try:
            from Flask.lib.omega_memory import omega_memory
            runs = omega_memory.get_last_n_runs(3)
            return jsonify({'runs': runs, 'count': len(runs)})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/metrics ────────────────────────────────────────────────
    @bp.route('/metrics')
    def get_metrics_def():
        """Définition des seuils configurables + domaines."""
        from Flask.lib.omega_engine import NUMERIC_METRICS, COUNT_METRICS, DOMAIN_METRICS
        # Lookup domaine par clé
        dom = {}
        for d, keys in DOMAIN_METRICS.items():
            for k in keys:
                dom[k] = d
        return jsonify({
            'numeric': [{'key': k, 'label': l, 'threshold_pct': t, 'polarity': p, 'domain': dom.get(k, 'other')} for k, l, t, _, p in NUMERIC_METRICS],
            'count':   [{'key': k, 'label': l, 'threshold_abs': t, 'polarity': p, 'domain': dom.get(k, 'other')} for k, l, t, p in COUNT_METRICS],
            'domains': DOMAIN_METRICS,
        })

    # ── GET /api/omega/stats ──────────────────────────────────────────────────
    @bp.route('/stats')
    def get_stats():
        """Statistiques de la mémoire omega."""
        try:
            from Flask.lib.omega_memory import omega_memory
            return jsonify(omega_memory.get_stats())
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/timeseries ──────────────────────────────────────────────
    @bp.route('/timeseries')
    def get_timeseries():
        """
        Retourne la time-series d'une ou plusieurs métriques.
        Query params:
            - metric: clé de la métrique (ex: vix, conflict_events). Répétable.
            - hours: nombre d'heures de recul (défaut 24, max 168=7j)
        Exemples:
            /api/omega/timeseries?metric=vix&hours=24
            /api/omega/timeseries?metric=vix&metric=gold&metric=conflict_events&hours=48
        """
        try:
            from Flask.lib.omega_memory import omega_memory
            metrics = request.args.getlist('metric')
            hours = request.args.get('hours', default=24, type=int)
            hours = max(1, min(hours, 168))  # 1h — 7j

            if not metrics:
                return jsonify({'error': 'Paramètre metric requis'}), 400

            if len(metrics) == 1:
                points = omega_memory.get_timeseries(metrics[0], hours)
                return jsonify({
                    'metric': metrics[0],
                    'hours': hours,
                    'points': points,
                    'count': len(points),
                })
            else:
                data = omega_memory.get_timeseries_multi(metrics, hours)
                return jsonify({
                    'metrics': list(data.keys()),
                    'hours': hours,
                    'series': data,
                    'counts': {k: len(v) for k, v in data.items()},
                })
        except Exception as e:
            logger.error('[OMEGA API] timeseries: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── POST /api/omega/sweep ─────────────────────────────────────────────────
    @bp.route('/sweep', methods=['POST'])
    @login_quota('job')
    def trigger_sweep():
        """Déclenche un sweep manuel (depuis le bouton SWEEP du dashboard)."""
        def _run():
            try:
                from Flask.lib.omega_collector import omega_collector
                result = omega_collector.run_sweep()
                notify_sse_clients(result)
            except Exception as e:
                logger.error('[OMEGA API] sweep manuel : %s', e)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return jsonify({'success': True, 'message': 'Sweep Omega lancé en arrière-plan'})

    # ── GET /api/omega/digest ──────────────────────────────────────────────────
    @bp.route('/digest')
    def get_digest():
        """
        Génère un digest d'intelligence sur les N dernières heures.
        Query params:
            - hours: période de recul (défaut 24, max 168=7j)
            - format: 'json' (défaut) ou 'html' (retourne uniquement le HTML)
        """
        try:
            from Flask.lib.omega_digest import omega_digest
            hours = request.args.get('hours', default=24, type=int)
            hours = max(1, min(hours, 168))
            fmt = request.args.get('format', 'json')

            digest = omega_digest.generate(hours)

            if fmt == 'html':
                return Response(digest['html'], mimetype='text/html')

            return jsonify(digest)
        except Exception as e:
            logger.error('[OMEGA API] digest: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/thresholds ─────────────────────────────────────────────
    @bp.route('/thresholds', methods=['GET'])
    def get_thresholds():
        """
        Retourne les seuils actuels (adaptatifs si disponibles, sinon statiques).
        """
        static_thresholds = load_omega_thresholds()
        # III-4: overlay adaptatif
        adaptive_data = None
        try:
            from Flask.utils.redis_cache import redis_get
            adaptive_data = redis_get('omega:adaptive_thresholds')
        except Exception:
            pass

        if adaptive_data and isinstance(adaptive_data, dict) and adaptive_data.get('thresholds'):
            return jsonify({
                'success': True,
                'thresholds': adaptive_data['thresholds'],
                'source': 'adaptive',
                'miss_rate': adaptive_data.get('miss_rate', 0),
                'hit_rate': adaptive_data.get('hit_rate', 0),
                'calibrated_at': adaptive_data.get('calibrated_at'),
                'static_thresholds': static_thresholds,
            })

        return jsonify({
            'success': True,
            'thresholds': static_thresholds,
            'source': 'static',
        })

    # ── POST /api/omega/thresholds ────────────────────────────────────────────
    @bp.route('/thresholds', methods=['POST'])
    @superadmin_required
    def update_thresholds():
        """
        Modifier les seuils d'une ou plusieurs métriques.
        Body: { "vix": 3.0, "conflict_events": 3 }
        """
        data = request.get_json() or {}

        if not data:
            return jsonify({'error': 'No thresholds provided'}), 400

        # Charger les seuils existants
        current = load_omega_thresholds()

        # Valider les clés
        from Flask.lib.omega_engine import NUMERIC_METRICS, COUNT_METRICS
        valid_keys = {key for key, *_ in NUMERIC_METRICS} | {key for key, *_ in COUNT_METRICS}
        numeric_keys = {key for key, *_ in NUMERIC_METRICS}

        invalid_keys = [k for k in data.keys() if k not in valid_keys]
        if invalid_keys:
            return jsonify({'error': f'Invalid metric keys: {invalid_keys}'}), 400

        # Mettre à jour
        updated_keys = []
        for key, new_value in data.items():
            if key in current:
                current[key] = float(new_value) if key in numeric_keys else int(new_value)
                updated_keys.append(key)

        # Sauvegarder
        save_omega_thresholds(current)

        logger.info('[OMEGA API] %d seuils mis à jour: %s', len(updated_keys), updated_keys)
        return jsonify({
            'success': True,
            'updated': updated_keys,
            'note': 'Thresholds persisted to Flask/config/omega_thresholds.json'
        })

    # ── GET /api/omega/learning-metrics ─────────────────────────────────────────
    @bp.route('/learning-metrics', methods=['GET'])
    def get_learning_metrics():
        """
        Retourne les métriques d'apprentissage du système de feedback DS_Agent.
        Paramètres query:
            - cycle_id: filtrer par identifiant de cycle
            - metric_type: 'feedback', 'threshold_adjustment', 'api_status', 'performance'
            - metric_name: nom spécifique (precision, recall, f1_score, etc.)
            - limit: nombre maximum de résultats (défaut: 100)
            - start_time: timestamp UNIX de début (optionnel)
            - end_time: timestamp UNIX de fin (optionnel)
        """
        if not OMEGA_THRESHOLD_STORE_AVAILABLE:
            return jsonify({
                'error': 'OmegaThresholdStore non disponible',
                'available': False
            }), 503

        try:
            # Récupérer les paramètres de query
            cycle_id = request.args.get('cycle_id')
            metric_type = request.args.get('metric_type')
            metric_name = request.args.get('metric_name')
            limit = request.args.get('limit', default=100, type=int)
            start_time = request.args.get('start_time', type=float)
            end_time = request.args.get('end_time', type=float)

            # Créer le store
            store = get_omega_threshold_store()

            # Récupérer les métriques
            metrics = store.get_learning_metrics(
                cycle_id=cycle_id,
                metric_type=metric_type,
                metric_name=metric_name,
                start_time=start_time,
                end_time=end_time,
                limit=limit
            )

            return jsonify({
                'success': True,
                'count': len(metrics),
                'metrics': metrics,
                'filters': {
                    'cycle_id': cycle_id,
                    'metric_type': metric_type,
                    'metric_name': metric_name,
                    'limit': limit,
                    'start_time': start_time,
                    'end_time': end_time
                }
            })
        except Exception as e:
            logger.error('[OMEGA API] learning-metrics: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/learning-stats ───────────────────────────────────────────
    @bp.route('/learning-stats', methods=['GET'])
    def get_learning_stats():
        """
        Retourne des statistiques agrégées sur les métriques d'apprentissage.
        Paramètres query:
            - cycle_id: filtrer par identifiant de cycle
            - metric_type: filtrer par type de métrique
            - start_time: timestamp UNIX de début (optionnel)
            - end_time: timestamp UNIX de fin (optionnel)
        """
        if not OMEGA_THRESHOLD_STORE_AVAILABLE:
            return jsonify({
                'error': 'OmegaThresholdStore non disponible',
                'available': False
            }), 503

        try:
            cycle_id = request.args.get('cycle_id')
            metric_type = request.args.get('metric_type')
            start_time = request.args.get('start_time', type=float)
            end_time = request.args.get('end_time', type=float)

            store = get_omega_threshold_store()
            stats = store.get_learning_stats(
                cycle_id=cycle_id,
                metric_type=metric_type,
                start_time=start_time,
                end_time=end_time
            )

            return jsonify({
                'success': True,
                'stats': stats
            })
        except Exception as e:
            logger.error('[OMEGA API] learning-stats: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/omega/stream ─────────────────────────────────────────────────
    @bp.route('/stream', endpoint='omega_stream')
    def omega_stream():
        """
        SSE endpoint désactivé en production (Omega Engine non déployé).
        Retourne 503 pour libérer immédiatement le worker Gunicorn.
        Le client JS (base_jarvis.html) gère l'erreur et retentera après 8s.
        """
        return jsonify({'error': 'Omega Engine non disponible'}), 503

    # ── POST /api/omega/ds‑agent‑report ─────────────────────────────────────
    @bp.route('/ds-agent-report', methods=['POST'])
    @superadmin_required
    def receive_ds_agent_report():
        """
        Reçoit un rapport court de DS_Agent et l'ajoute à la FIFO.
        Body: { "report": "texte", "source": "DS_Agent", "timestamp": "..." }

        Le brief reçu est découpé comme le démon le fait (`brief_fr`, `brief_en`) : cette route réécrit la clé
        `omega:ds_agent_report`, dont le cadre de décision du Trade-Bot lit `brief_fr` (Q12 de l'audit satellite).
        """
        from Flask.lib.ds_agent_brief import split_bilingual
        data = request.get_json() or {}
        report = data.get('report', '').strip()
        source = data.get('source', 'DS_Agent')
        timestamp = data.get('timestamp')
        if not report:
            return jsonify({'error': 'report field required'}), 400
        if not timestamp:
            timestamp = datetime.utcnow().isoformat() + 'Z'

        brief_fr, brief_en = split_bilingual(report)
        entry = {
            'report': report,
            'brief_fr': brief_fr,
            'brief_en': brief_en,
            'source': source,
            'timestamp': timestamp,
            'received_at': datetime.utcnow().isoformat() + 'Z'
        }

        with _ds_agent_lock:
            _ds_agent_reports.append(entry)
            if len(_ds_agent_reports) > _DS_AGENT_MAX:
                _ds_agent_reports.pop(0)  # FIFO

        # Persister dans Redis pour partage entre workers gunicorn
        if REDIS_AVAILABLE:
            try:
                _get_redis().set('omega:ds_agent_report', json.dumps(entry, ensure_ascii=False), ex=7200)  # TTL 2h
            except Exception as _re:
                logger.debug('[OMEGA] Redis write ds_agent_report: %s', _re)

        logger.info('[OMEGA] Rapport DS_Agent reçu (%d chars)', len(report))
        return jsonify({'success': True, 'stored': len(_ds_agent_reports)})

    # ── GET /api/omega/ds‑agent‑brief ────────────────────────────────────────
    @bp.route('/ds-agent-brief')
    def get_ds_agent_brief():
        """Retourne le dernier brief DS_Agent (léger — lit Redis d'abord, fallback mémoire).
        ?lang=fr|en — sélectionne la version linguistique (défaut: fr).
        """
        lang = request.args.get('lang', 'fr')
        brief = None
        if REDIS_AVAILABLE:
            try:
                raw = _get_redis().get('omega:ds_agent_report')
                if raw:
                    brief = json.loads(raw)
            except Exception as _re:
                logger.debug('[OMEGA] ds-agent-brief Redis: %s', _re)
        if brief is None:
            with _ds_agent_lock:
                if _ds_agent_reports:
                    brief = _ds_agent_reports[-1]
        if brief:
            # Sélectionner la version linguistique (brief_fr / brief_en)
            lang_key = f'brief_{lang}' if lang in ('fr', 'en') else 'brief_fr'
            localized = brief.get(lang_key) or brief.get('brief_fr') or brief.get('report', '')
            result = dict(brief)
            result['report'] = localized
            return jsonify({'success': True, 'report': result})
        return jsonify({'success': False, 'report': None})

    # ── GET /api/omega/ds‑agent‑reports ─────────────────────────────────────
    @bp.route('/ds-agent-reports')
    def get_ds_agent_reports():
        """Retourne les derniers rapports DS_Agent (FIFO)."""
        limit = request.args.get('limit', default=5, type=int)
        with _ds_agent_lock:
            reports = list(_ds_agent_reports)  # copy
        if limit > 0:
            reports = reports[-limit:]  # les plus récents en dernier
        return jsonify({
            'reports': reports,
            'count': len(reports),
            'max_size': _DS_AGENT_MAX
        })

    # ── GET /api/omega/network ──────────────────────────────────────────────
    @bp.route('/network')
    def get_network():
        """Retourne le graphe causal Toile OMEGA (nodes + links + meta)."""
        import math

        def _sanitize_nan(obj):
            """Remplace float NaN/Inf par 0 pour garantir un JSON valide."""
            if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
                return 0
            if isinstance(obj, dict):
                return {k: _sanitize_nan(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_sanitize_nan(v) for v in obj]
            return obj

        try:
            from Flask.utils.redis_cache import redis_get, redis_set

            # Mode refresh=1 : ignore Redis et disque pour forcer un rebuild live
            refresh = request.args.get('refresh', '0') == '1'
            if not refresh:
                cached = redis_get('omega:network_graph')
                if cached and isinstance(cached, dict):
                    return jsonify(_sanitize_nan(cached))

                # Fallback disque — dernier graphe persisté par Celery Beat
                from pathlib import Path as _Path
                _disk = _Path(__file__).parent.parent.parent / 'instance' / 'omega_graph_cache.json'
                if _disk.exists():
                    try:
                        disk_graph = json.loads(_disk.read_text(encoding='utf-8'))
                        if isinstance(disk_graph, dict) and disk_graph.get('nodes'):
                            redis_set('omega:network_graph', disk_graph, 2400)
                            logger.info('[OMEGA] graph loaded from disk cache (%d nodes)', len(disk_graph.get('nodes', [])))
                            return jsonify(_sanitize_nan(disk_graph))
                    except Exception as _de:
                        logger.debug('[OMEGA] disk cache read error: %s', _de)

            # Dernier recours — build live
            from Flask.lib.omega_graph import build_omega_graph
            graph = build_omega_graph()
            graph = _sanitize_nan(graph)
            try:
                redis_set('omega:network_graph', graph, 2400)
            except Exception:
                pass
            return jsonify(graph)
        except Exception as e:
            logger.error('[OMEGA] network graph: %s', e, exc_info=True)
            return jsonify({
                'nodes': [], 'links': [],
                'meta': {'error': str(e), 'node_count': 0, 'link_count': 0}
            })

    # ── GET /api/omega/resonance ──────────────────────────────────────────────
    @bp.route('/resonance')
    def get_resonance():
        """Score de résonance courant pour le mini-widget dashboard."""
        score = None
        correlations = []
        if REDIS_AVAILABLE:
            try:
                r = _get_redis()
                raw_s = r.get('omega:resonance:score')
                if raw_s:
                    score = json.loads(raw_s)
                raw_c = r.get('omega:resonance:correlations')
                if raw_c:
                    correlations = json.loads(raw_c)
            except Exception:
                pass
        return jsonify({
            'score': score or {'amplitude': 0, 'convergent_paths': 0},
            'correlations': correlations[:8],
        })

    @bp.route('/accuracy')
    def get_accuracy():
        """Hit rate des alertes ESCALATING — Phase III intelligence."""
        if REDIS_AVAILABLE:
            try:
                r = _get_redis()
                raw = r.get('omega:alert_accuracy')
                if raw:
                    data = json.loads(raw)
                    return jsonify({'success': True, **data})
            except Exception:
                pass
        return jsonify({
            'success': True,
            'total': 0, 'hits': 0, 'misses': 0, 'partial': 0,
            'hit_rate': 0.0,
            'message': 'Pas encore de donnees - les alertes ESCALATING seront evaluees apres 24h'
        })

    logger.info('[OK] Blueprint omega cree (/api/omega + stream + network + resonance + accuracy)')
    return bp
