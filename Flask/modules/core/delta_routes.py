"""
Delta Engine — Routes API
Endpoints REST + SSE pour le EMMA Dashboard.
"""
import json
import logging
import queue
import threading
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context

logger = logging.getLogger(__name__)

# ─── SSE broadcast ────────────────────────────────────────────────────────────
# Queue partagée : chaque sweep y pousse un event pour tous les clients connectés
_sse_clients: list[queue.Queue] = []
_sse_lock = threading.Lock()


def notify_sse_clients(delta_dict: dict):
    """Appelé depuis job_delta_sweep après chaque sweep."""
    payload = json.dumps({'type': 'sweep', 'data': delta_dict}, ensure_ascii=False)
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

def create_delta_blueprint(ctx) -> Blueprint:
    bp = Blueprint('delta', __name__, url_prefix='/api/delta')

    # ── GET /api/delta/current ────────────────────────────────────────────────
    @bp.route('/current')
    def get_current():
        """Dernier delta calculé."""
        try:
            from Flask.lib.delta_memory import delta_memory
            data = delta_memory.get_latest_delta()
            if data:
                return jsonify(data)
            return jsonify({'direction': 'STABLE', 'changes': [], 'message': 'Aucun delta — en attente du premier sweep'})
        except Exception as e:
            logger.error('[DELTA API] current: %s', e)
            return jsonify({'error': str(e)}), 500

    # ── GET /api/delta/history ────────────────────────────────────────────────
    @bp.route('/history')
    def get_history():
        """3 derniers runs (hot memory)."""
        try:
            from Flask.lib.delta_memory import delta_memory
            runs = delta_memory.get_last_n_runs(3)
            return jsonify({'runs': runs, 'count': len(runs)})
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    # ── GET /api/delta/metrics ────────────────────────────────────────────────
    @bp.route('/metrics')
    def get_metrics_def():
        """Définition des seuils configurables."""
        from Flask.lib.delta_engine import NUMERIC_METRICS, COUNT_METRICS
        return jsonify({
            'numeric': [{'key': k, 'label': l, 'threshold_pct': t} for k, l, t, _ in NUMERIC_METRICS],
            'count':   [{'key': k, 'label': l, 'threshold_abs': t} for k, l, t in COUNT_METRICS],
        })

    # ── GET /api/delta/stats ──────────────────────────────────────────────────
    @bp.route('/stats')
    def get_stats():
        """Statistiques de la mémoire delta."""
        try:
            from Flask.lib.delta_memory import delta_memory
            return jsonify(delta_memory.get_stats())
        except Exception as e:
            return jsonify({'error': str(e)}), 500

    # ── POST /api/delta/sweep ─────────────────────────────────────────────────
    @bp.route('/sweep', methods=['POST'])
    def trigger_sweep():
        """Déclenche un sweep manuel (depuis le bouton SWEEP du dashboard)."""
        def _run():
            try:
                from Flask.lib.delta_collector import delta_collector
                result = delta_collector.run_sweep()
                notify_sse_clients(result)
            except Exception as e:
                logger.error('[DELTA API] sweep manuel : %s', e)

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        return jsonify({'success': True, 'message': 'Sweep lancé en arrière-plan'})

    # ── POST /api/delta/thresholds ────────────────────────────────────────────
    @bp.route('/thresholds', methods=['POST'])
    def update_thresholds():
        """
        Modifier les seuils d'une ou plusieurs métriques.
        Body: { "vix": 3.0, "conflict_events": 3 }
        """
        # TODO Phase P2 : persistance des seuils dans Flask/config/delta_thresholds.json
        data = request.get_json() or {}
        return jsonify({'success': True, 'updated': list(data.keys()), 'note': 'Persistance P2'})

    # ── GET /api/dashboard/stream ─────────────────────────────────────────────
    @bp.route('/stream', endpoint='dashboard_stream')
    def dashboard_stream():
        """
        SSE endpoint pour le EMMA Dashboard.
        Envoie un event 'sweep' à chaque sweep du Delta Engine.
        Envoie aussi un heartbeat toutes les 30s pour garder la connexion.
        """
        q: queue.Queue = queue.Queue(maxsize=10)
        with _sse_lock:
            _sse_clients.append(q)

        def generate():
            try:
                # Event de connexion immédiat
                yield 'event: connected\ndata: {"status":"ok"}\n\n'
                while True:
                    try:
                        payload = q.get(timeout=30)
                        yield f'event: sweep\ndata: {payload}\n\n'
                    except queue.Empty:
                        # Heartbeat
                        yield f'event: heartbeat\ndata: {{"ts":{int(time.time())}}}\n\n'
            except GeneratorExit:
                pass
            finally:
                with _sse_lock:
                    try:
                        _sse_clients.remove(q)
                    except ValueError:
                        pass

        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Cache-Control':  'no-cache',
                'X-Accel-Buffering': 'no',
                'Connection':     'keep-alive',
            }
        )

    logger.info('[OK] Blueprint delta créé (/api/delta + /api/delta/stream)')
    return bp
