"""
Routes API OSoME
Analyse de propagation et cartographie de réseaux
"""

from flask import Blueprint, jsonify, request

from Flask import osome_cache, osome_topics
from Flask.osome_analyzer import truncate_graph
from Flask.utils.access import login_quota, login_required_json, superadmin_required
import logging
from datetime import datetime
from typing import Dict, Any, List
import json

from ...context import AppContext

logger = logging.getLogger(__name__)

# Nombre maximal de nœuds demandé par la page /osome (annoncé dans les « limites connues »)
DISPLAY_MAX_NODES = 800
PIPELINE_CACHE_KEY = 'osome:pipeline:status'


def create_osome_blueprint(ctx: AppContext) -> Blueprint:
    """
    Crée le blueprint OSoME

    Args:
        ctx: AppContext contenant les dépendances

    Returns:
        Blueprint configuré pour les routes OSoME
    """
    osome_bp = Blueprint('osome', __name__, url_prefix='/api/osome')

    # Récupérer les services depuis le contexte (getattr pour robustesse)
    db_manager = ctx.db_manager
    propagation_detector = getattr(ctx, 'propagation_detector', None)
    osome_analyzer = getattr(ctx, 'osome_analyzer', None)
    osome_scheduler = getattr(ctx, 'osome_scheduler', None)

    if not db_manager:
        logger.error("[OSOME] db_manager manquant — blueprint non créé")
        return None

    # Réponses du réseau (audit A5) : valables jusqu'à la fin de la prochaine analyse (voir osome_cache.py)
    network_cache = osome_cache.ResponseCache()

    if not osome_analyzer:
        logger.warning("[OSOME] osome_analyzer non disponible — /network retournera des données vides")
    if not propagation_detector:
        logger.warning("[OSOME] propagation_detector non disponible — /analyze désactivé")

    # ============================================================================
    # ANALYSE DE PROPAGATION
    # ============================================================================

    @osome_bp.route('/analyze', methods=['POST'])
    @login_quota('job')
    def analyze_propagation():
        """
        Dispatch l'analyse de propagation vers Celery (ne bloque plus gunicorn).
        L'avancement se suit avec GET /api/osome/tasks/<task_id>.
        """
        try:
            from Flask.tasks.scheduled_tasks import analyze_propagation as celery_task
            task = celery_task.delay(trigger='manual')
            logger.info(f"[OSOME] Propagation dispatchée → Celery task {task.id}")
            return jsonify({
                'success': True,
                'message': 'Analyse lancée en arrière-plan (Celery)',
                'task_id': task.id
            }), 202
        except Exception as e:
            logger.error(f"[ERROR] Dispatch propagation Celery: {e}")
            # Repli si Celery est injoignable : analyse bornée à 45 s pour ne pas bloquer gunicorn ;
            # le suivi d'avancement (en base) permet au prochain passage de reprendre.
            if propagation_detector:
                result = propagation_detector.analyze_recent_posts(max_seconds=45, trigger='web')
                return jsonify(result), 200
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/propagation/<post_id>', methods=['GET'])
    def get_propagation_chain(post_id: str):
        """
        Récupère la chaîne de propagation d'un post spécifique

        Returns:
            {
                "success": true,
                "post_id": "...",
                "propagations": [...]
            }
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # Chercher propagations où ce post est l'origine ou le node
            cursor.execute("""
                SELECT propagation_id, origin_post_id, origin_source, origin_timestamp,
                       node_post_id, node_source, node_timestamp, node_author,
                       hop_distance, propagation_speed_hours, engagement_score,
                       virality_coefficient, sentiment_shift, confidence
                FROM social_propagation
                WHERE origin_post_id = %s OR node_post_id = %s
                ORDER BY node_timestamp ASC
            """, (post_id, post_id))

            propagations = []
            for row in cursor.fetchall():
                propagations.append({
                    'propagation_id': row[0],
                    'origin_post_id': row[1],
                    'origin_source': row[2],
                    'origin_timestamp': row[3],
                    'node_post_id': row[4],
                    'node_source': row[5],
                    'node_timestamp': row[6],
                    'node_author': row[7],
                    'hop_distance': row[8],
                    'propagation_speed_hours': row[9],
                    'engagement_score': row[10],
                    'virality_coefficient': row[11],
                    'sentiment_shift': row[12],
                    'confidence': row[13]
                })

            conn.close()

            return jsonify({
                'success': True,
                'post_id': post_id,
                'propagations': propagations,
                'count': len(propagations)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_propagation_chain: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # RÉSEAUX OSoME
    # ============================================================================

    @osome_bp.route('/network', methods=['POST'])
    def create_network():
        """
        Construit le réseau OSoME d'une période.

        Body:
            topic (str): 'general' (défaut), 'geopolitique', 'economie', 'securite'
                         ou un mot-clé libre : sous-graphe des posts de ce sujet
            days (int): période en jours (défaut 7, bornée à 1..90)
            persist (bool): enregistrer le réseau en base (défaut : non). Consulter ne doit pas écrire.
            max_nodes (int): n'envoyer que N nœuds, en gardant des cascades entières (optionnel).
                             Les métriques portent sur le réseau complet ; `network.truncated`
                             vaut {shown, total} quand le graphe a été réduit, sinon null.

        Réponse : {"success": true, "network": {"graph_data": {"nodes", "edges"}, "metrics": {...},
                   "truncated": {"shown", "total"} | null, "topic_counts": {...}, ...}}
        Les nœuds ne figurent qu'une fois (dans graph_data).
        """
        try:
            data = request.get_json(silent=True) or {}
            topic = data.get('topic', 'general')
            try:
                days = max(1, min(int(data.get('days', 7)), 90))
            except (TypeError, ValueError):
                days = 7
            persist = data.get('persist', False) is True
            try:
                max_nodes = max(0, int(data.get('max_nodes') or 0))
            except (TypeError, ValueError):
                max_nodes = 0

            logger.info(f"[OSOME] Réseau - {topic} ({days} jours, persist={persist}, max_nodes={max_nodes})")

            # Consulter ne recalcule plus : la réponse est gardée jusqu'à la fin de la prochaine analyse (persist : toujours recalculé)
            cache_key = (osome_topics.normalize_topic(topic), days, max_nodes)
            use_cache = bool(osome_analyzer) and not persist
            version = osome_cache.get_version() if use_cache else None
            if use_cache:
                hit = network_cache.get(cache_key, version)
                if hit:
                    cached, age = hit
                    net = dict(cached['network'], from_cache=True, cache_age_seconds=int(age))
                    return jsonify(dict(cached, network=net)), 200

            if osome_analyzer:
                result = osome_analyzer.create_osome_network(topic=topic, days=days, persist=persist)
                if result.get('success') and result.get('network'):
                    net = result['network']
                    # Les nœuds sont DÉPLACÉS dans graph_data (et non copiés) : la réponse les
                    # contenait deux fois (≈1 Mo pour 570 nœuds)
                    if 'graph_data' not in net:
                        net['graph_data'] = {'nodes': net.pop('nodes', []), 'edges': net.pop('edges', [])}
                    else:
                        net.pop('nodes', None)
                        net.pop('edges', None)
                    if max_nodes > 0:
                        truncate_graph(net, max_nodes)
                    else:
                        net['truncated'] = None
                    for n in net['graph_data'].get('nodes', []):
                        n['degree'] = (n.get('in_degree') or 0) + (n.get('out_degree') or 0)
                    # Les liens portent from/to (analyseur) ET source/target : la carte (/carte) et D3 lisent
                    # source/target, le rendu 3D lit les deux
                    for e in net['graph_data'].get('edges', []):
                        e.setdefault('source', e.get('from'))
                        e.setdefault('target', e.get('to'))
                    net['computed_at'] = datetime.utcnow().isoformat() + 'Z'
                    net['from_cache'] = False
                    if use_cache:
                        network_cache.put(cache_key, version, result)
                return jsonify(result), 200 if result.get('success') else 500

            # Repli : réseau minimal lu directement dans social_propagation
            from datetime import timedelta
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            cursor.execute("""
                SELECT origin_post_id, origin_source, node_post_id, node_source,
                       node_author, hop_distance, virality_coefficient, engagement_score
                FROM social_propagation
                WHERE origin_timestamp >= %s OR node_timestamp >= %s
                ORDER BY virality_coefficient DESC
                LIMIT 2000
            """, (cutoff, cutoff))
            rows = cursor.fetchall()
            conn.close()

            if not rows:
                return jsonify({
                    'success': False,
                    'network': None,
                    'message': 'Aucune propagation dans la période — lancez un FETCH d\'abord'
                }), 200

            node_map = {}
            edges = []
            for r in rows:
                for nid, src in [(r[0], r[1]), (r[2], r[3])]:
                    if nid and nid not in node_map:
                        node_map[nid] = {'id': nid, 'source': src or 'unknown',
                                         'author': r[4] or nid[:12],
                                         'degree': 0, 'virality': 0.0}
                if r[0] and r[2]:
                    node_map[r[0]]['degree'] = node_map[r[0]].get('degree', 0) + 1
                    node_map[r[2]]['virality'] = max(node_map[r[2]].get('virality', 0), r[6] or 0)
                    edges.append({'source': r[0], 'target': r[2], 'value': r[7] or 1})

            nodes = list(node_map.values())
            total_nodes = len(nodes)
            cap = max_nodes or 500
            nodes.sort(key=lambda n: n.get('virality', 0), reverse=True)
            nodes = nodes[:cap]
            top_ids = {n['id'] for n in nodes}
            edges = [e for e in edges if e['source'] in top_ids and e['target'] in top_ids]

            metrics = {
                'node_count': total_nodes, 'edge_count': len(edges),
                'max_depth': max((r[5] or 0) for r in rows) if rows else 0,
                'avg_hop_time': 0, 'network_density': len(edges) / max(len(nodes), 1)
            }
            return jsonify({
                'success': True,
                'network': {
                    'topic': topic, 'metrics': metrics,
                    'graph_data': {'nodes': nodes, 'edges': edges},
                    'truncated': {'shown': len(nodes), 'total': total_nodes} if total_nodes > len(nodes) else None,
                    'source': 'db_fallback',
                }
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur create_network: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/network/<network_id>', methods=['GET'])
    def get_network(network_id: str):
        """
        Récupère un réseau OSoME sauvegardé

        Returns:
            {
                "success": true,
                "network": {...}
            }
        """
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT network_id, topic, start_date, end_date,
                       node_count, edge_count, max_depth, avg_hop_time,
                       network_density, propagation_pattern, cascade_type,
                       graph_data, analysis_metadata, created_at
                FROM osome_networks
                WHERE network_id = %s
            """, (network_id,))

            row = cursor.fetchone()

            if not row:
                return jsonify({
                    'success': False,
                    'error': 'Network not found'
                }), 404

            network = {
                'network_id': row[0],
                'topic': row[1],
                'start_date': row[2],
                'end_date': row[3],
                'metrics': {
                    'node_count': row[4],
                    'edge_count': row[5],
                    'max_depth': row[6],
                    'avg_hop_time': row[7],
                    'network_density': row[8]
                },
                'propagation_pattern': row[9],
                'cascade_type': row[10],
                'graph_data': json.loads(row[11]),
                'analysis_metadata': json.loads(row[12]),
                'created_at': row[13]
            }

            conn.close()

            return jsonify({
                'success': True,
                'network': network
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_network: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @osome_bp.route('/networks', methods=['GET'])
    def list_networks():
        """
        Liste tous les réseaux OSoME

        Query params:
            limit (int): Nombre max de résultats (défaut: 50)
            topic (str): Filtrer par topic (optionnel)

        Returns:
            {
                "success": true,
                "networks": [...]
            }
        """
        try:
            limit = request.args.get('limit', 50, type=int)
            topic = request.args.get('topic', None)

            conn = db_manager.get_connection()
            cursor = conn.cursor()

            if topic:
                cursor.execute("""
                    SELECT network_id, topic, node_count, edge_count,
                           network_density, propagation_pattern, created_at
                    FROM osome_networks
                    WHERE topic = %s
                    ORDER BY created_at DESC NULLS LAST
                    LIMIT %s
                """, (topic, limit))
            else:
                cursor.execute("""
                    SELECT network_id, topic, node_count, edge_count,
                           network_density, propagation_pattern, created_at
                    FROM osome_networks
                    ORDER BY created_at DESC NULLS LAST
                    LIMIT %s
                """, (limit,))

            networks = []
            for row in cursor.fetchall():
                networks.append({
                    'network_id': row[0],
                    'topic': row[1],
                    'node_count': row[2],
                    'edge_count': row[3],
                    'network_density': row[4],
                    'propagation_pattern': row[5],
                    'created_at': row[6]
                })

            conn.close()

            return jsonify({
                'success': True,
                'networks': networks,
                'count': len(networks)
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur list_networks: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # MÉTRIQUES ET ANALYSES
    # ============================================================================

    @osome_bp.route('/influencers', methods=['GET'])
    def get_influencers():
        """
        Identifie les influencers dans le réseau récent.
        Fallback DB : GROUP BY node_author, ORDER BY SUM(engagement_score) si osome_analyzer absent.
        """
        from datetime import timedelta
        days = request.args.get('days', 7, type=int)
        limit = request.args.get('limit', 10, type=int)
        try:
            if osome_analyzer:
                network = osome_analyzer.build_propagation_network_cached(days=days)
                if network.get('success'):
                    influencers = osome_analyzer.identify_influencers(network, top_n=limit)
                    return jsonify({'success': True, 'influencers': influencers, 'period_days': days}), 200

            # ── Fallback DB ──────────────────────────────────────────────────
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
            cursor.execute("""
                SELECT sp.node_author,
                       sp.node_source,
                       COUNT(*)                         AS propagation_count,
                       SUM(sp.engagement_score)         AS total_engagement,
                       AVG(sp.virality_coefficient)     AS avg_virality,
                       AVG(sp.hop_distance)             AS avg_hop
                FROM social_propagation sp
                WHERE (sp.node_timestamp >= %s OR sp.origin_timestamp >= %s)
                  AND sp.node_author IS NOT NULL
                  AND sp.node_author != ''
                GROUP BY sp.node_author, sp.node_source
                ORDER BY total_engagement DESC
                LIMIT %s
            """, (cutoff, cutoff, limit))
            rows = cursor.fetchall()
            conn.close()

            influencers = [
                {
                    'author':              r[0],
                    'platform':            r[1] or 'unknown',
                    'propagation_count':   r[2],
                    'total_engagement':    round(r[3] or 0, 2),
                    'avg_virality':        round(r[4] or 0, 4),
                    'avg_hop':             round(r[5] or 0, 2),
                    'influence_score':     round((r[3] or 0) * 0.6 + (r[2] or 0) * 0.4, 2),
                }
                for r in rows
            ]
            return jsonify({'success': True, 'influencers': influencers,
                            'period_days': days, 'source': 'db_fallback'}), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_influencers: {e}")
            return jsonify({'success': True, 'influencers': [], 'error': str(e)}), 200

    @osome_bp.route('/metrics', methods=['GET'])
    def get_network_metrics():
        """
        Métriques globales du réseau.
        Fallback DB : COUNT nodes/edges, AVG hop_distance, AVG speed si osome_analyzer absent.
        """
        from datetime import timedelta
        days = request.args.get('days', 7, type=int)
        try:
            if osome_analyzer:
                network = osome_analyzer.build_propagation_network_cached(days=days)
                if network.get('success'):
                    metrics = osome_analyzer.calculate_network_metrics(network)
                    return jsonify({'success': True, 'metrics': metrics, 'period_days': days}), 200

            # ── Fallback DB ──────────────────────────────────────────────────
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
            cursor.execute("""
                SELECT COUNT(*)                         AS edge_count,
                       COUNT(DISTINCT origin_post_id)   AS origin_count,
                       COUNT(DISTINCT node_post_id)     AS node_count,
                       AVG(hop_distance)                AS avg_hop,
                       MAX(hop_distance)                AS max_hop,
                       AVG(propagation_speed_hours)     AS avg_speed,
                       AVG(virality_coefficient)        AS avg_virality,
                       AVG(ABS(sentiment_shift))        AS avg_sentiment_shift
                FROM social_propagation
                WHERE node_timestamp >= %s OR origin_timestamp >= %s
            """, (cutoff, cutoff))
            r = cursor.fetchone()
            conn.close()

            edge_count  = r[0] or 0
            node_count  = (r[1] or 0) + (r[2] or 0)
            metrics = {
                'edge_count':            edge_count,
                'node_count':            node_count,
                'avg_hop_distance':      round(r[3] or 0, 2),
                'max_hop_distance':      int(r[4] or 0),
                'avg_propagation_speed_hours': round(r[5] or 0, 2),
                'avg_virality':          round(r[6] or 0, 4),
                'avg_sentiment_shift':   round(r[7] or 0, 4),
                'network_density':       round(edge_count / max(node_count, 1), 4),
            }
            return jsonify({'success': True, 'metrics': metrics,
                            'period_days': days, 'source': 'db_fallback'}), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_network_metrics: {e}")
            return jsonify({'success': True, 'metrics': {}, 'error': str(e)}), 200

    @osome_bp.route('/cascade-patterns', methods=['GET'])
    def get_cascade_patterns():
        """
        Patterns de cascade de propagation.
        Fallback DB : GROUP BY paires source_type (origin→node) si osome_analyzer absent.
        """
        from datetime import timedelta
        days = request.args.get('days', 7, type=int)
        try:
            if osome_analyzer:
                network = osome_analyzer.build_propagation_network_cached(days=days)
                if network.get('success'):
                    patterns = osome_analyzer.detect_cascade_patterns(network)
                    return jsonify({'success': True, 'patterns': patterns, 'period_days': days}), 200

            # ── Fallback DB ──────────────────────────────────────────────────
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            # Paires origin_source → node_source
            cursor.execute("""
                SELECT origin_source, node_source,
                       COUNT(*)                     AS occurrences,
                       AVG(hop_distance)            AS avg_hop,
                       AVG(propagation_speed_hours) AS avg_speed,
                       AVG(virality_coefficient)    AS avg_virality
                FROM social_propagation
                WHERE (node_timestamp >= %s OR origin_timestamp >= %s)
                  AND origin_source IS NOT NULL AND node_source IS NOT NULL
                GROUP BY origin_source, node_source
                ORDER BY occurrences DESC
                LIMIT 20
            """, (cutoff, cutoff))
            rows = cursor.fetchall()

            # Distribution par hop
            cursor.execute("""
                SELECT hop_distance, COUNT(*) AS cnt
                FROM social_propagation
                WHERE node_timestamp >= %s OR origin_timestamp >= %s
                GROUP BY hop_distance
                ORDER BY hop_distance
            """, (cutoff, cutoff))
            hop_dist = {str(r[0]): r[1] for r in cursor.fetchall()}

            conn.close()

            flow_pairs = [
                {
                    'from':       r[0], 'to': r[1],
                    'count':      r[2],
                    'avg_hop':    round(r[3] or 0, 2),
                    'avg_speed':  round(r[4] or 0, 2),
                    'avg_virality': round(r[5] or 0, 4),
                    'label':      f"{r[0]} → {r[1]}",
                }
                for r in rows
            ]
            patterns = {
                'cascade_flows':   flow_pairs,
                'hop_distribution': hop_dist,
                'total_pairs':     len(flow_pairs),
            }
            return jsonify({'success': True, 'patterns': patterns,
                            'period_days': days, 'source': 'db_fallback'}), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_cascade_patterns: {e}")
            return jsonify({'success': True, 'patterns': {}, 'error': str(e)}), 200

    @osome_bp.route('/cross-platform', methods=['GET'])
    def get_cross_platform_flows():
        """
        Flux cross-plateforme.
        Fallback DB : GROUP BY origin_source + node_source, COUNT si osome_analyzer absent.
        """
        from datetime import timedelta
        days = request.args.get('days', 7, type=int)
        try:
            if osome_analyzer:
                network = osome_analyzer.build_propagation_network_cached(days=days)
                if network.get('success'):
                    flows = osome_analyzer.analyze_cross_platform_propagation(network)
                    return jsonify({'success': True, 'flows': flows, 'period_days': days}), 200

            # ── Fallback DB ──────────────────────────────────────────────────
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

            # Flux par plateforme d'origine
            cursor.execute("""
                SELECT origin_source,
                       COUNT(DISTINCT origin_post_id)  AS posts_origines,
                       COUNT(*)                        AS propagations,
                       SUM(engagement_score)           AS total_engagement,
                       AVG(virality_coefficient)       AS avg_virality
                FROM social_propagation
                WHERE node_timestamp >= %s OR origin_timestamp >= %s
                GROUP BY origin_source
                ORDER BY propagations DESC
            """, (cutoff, cutoff))
            origin_rows = cursor.fetchall()

            # Matrice cross-platform (origine → destination)
            cursor.execute("""
                SELECT origin_source, node_source, COUNT(*) AS flow_count
                FROM social_propagation
                WHERE (node_timestamp >= %s OR origin_timestamp >= %s)
                  AND origin_source IS NOT NULL AND node_source IS NOT NULL
                  AND origin_source != node_source
                GROUP BY origin_source, node_source
                ORDER BY flow_count DESC
                LIMIT 30
            """, (cutoff, cutoff))
            cross_rows = cursor.fetchall()
            conn.close()

            by_platform = [
                {
                    'platform':         r[0] or 'unknown',
                    'posts_origines':   r[1],
                    'propagations':     r[2],
                    'total_engagement': round(r[3] or 0, 2),
                    'avg_virality':     round(r[4] or 0, 4),
                }
                for r in origin_rows
            ]
            cross_flows = [
                {'from': r[0], 'to': r[1], 'count': r[2]}
                for r in cross_rows
            ]
            flows = {
                'by_platform': by_platform,
                'cross_flows': cross_flows,
                'cross_flow_count': len(cross_flows),
            }
            return jsonify({'success': True, 'flows': flows,
                            'period_days': days, 'source': 'db_fallback'}), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_cross_platform_flows: {e}")
            return jsonify({'success': True, 'flows': {}, 'error': str(e)}), 200

    # ============================================================================
    # STATISTIQUES
    # ============================================================================

    @osome_bp.route('/stats', methods=['GET'])
    def get_osome_stats():
        """
        Statistiques globales OSoME — cache Redis TTL 2h
        """
        from Flask.utils.redis_cache import redis_get, redis_set
        cached = redis_get('osome:stats')
        if cached:
            return jsonify(cached), 200

        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("SELECT COUNT(*) FROM social_propagation")
            total_propagations = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM osome_networks")
            total_networks = cursor.fetchone()[0]

            cursor.execute("SELECT AVG(propagation_speed_hours) FROM social_propagation")
            avg_speed = cursor.fetchone()[0] or 0

            cursor.execute("""
                SELECT propagation_pattern, COUNT(*) as count
                FROM osome_networks
                GROUP BY propagation_pattern
                ORDER BY count DESC
                LIMIT 1
            """)
            pattern_row = cursor.fetchone()
            most_viral_pattern = pattern_row[0] if pattern_row else 'unknown'

            cursor.execute("""
                SELECT origin_source, COUNT(*) as count
                FROM social_propagation
                GROUP BY origin_source
                ORDER BY count DESC
                LIMIT 5
            """)
            top_sources = [{'source': row[0], 'count': row[1]} for row in cursor.fetchall()]

            conn.close()

            result = {
                'success': True,
                'stats': {
                    'total_propagations': total_propagations,
                    'total_networks': total_networks,
                    'avg_propagation_speed_hours': round(avg_speed, 2),
                    'most_viral_pattern': most_viral_pattern,
                    'top_sources': top_sources
                }
            }

            redis_set('osome:stats', result, 7200)

            return jsonify(result), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur get_osome_stats: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # PIPELINE : ÉTAT RÉEL, TÂCHES, RATTRAPAGE (transparence : rien n'est codé en dur)
    # ============================================================================

    def _beat_schedule():
        try:
            from Flask.celery_app import celery_app
            return celery_app.conf.beat_schedule
        except Exception as e:
            logger.warning("[OSOME] calendrier Celery illisible : %s", e)
            return {}

    @osome_bp.route('/pipeline/status', methods=['GET'])
    def pipeline_status():
        """
        État réel du pipeline pour la page : dernière collecte, dernière analyse, suivi d'avancement,
        posts en attente, couverture par jour (posts / nœuds en propagation, jours sans propagation),
        calendrier configuré, alertes et limites connues du système. Mis en cache 60 s.
        """
        from flask_login import current_user
        from Flask import osome_pipeline
        from Flask.utils.redis_cache import redis_get, redis_set
        try:
            # `refresh=1` (réservé aux membres : requêtes lourdes) contourne le cache de 60 s
            force = request.args.get('refresh') == '1' and getattr(current_user, 'is_authenticated', False)
            cached = None if force else redis_get(PIPELINE_CACHE_KEY)
            if cached:
                return jsonify(cached), 200
            status = osome_pipeline.pipeline_status(
                db_manager, beat_schedule=_beat_schedule(), detector=propagation_detector,
                display_max_nodes=DISPLAY_MAX_NODES)
            status['success'] = True
            redis_set(PIPELINE_CACHE_KEY, status, 60)
            return jsonify(status), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur pipeline_status: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/tasks/<task_id>', methods=['GET'])
    @login_required_json
    def task_state(task_id: str):
        """État d'une tâche Celery lancée depuis la page (analyse, collecte, rattrapage)."""
        import re
        if not re.fullmatch(r'[0-9A-Za-z-]{8,64}', task_id):
            return jsonify({'success': False, 'error': 'identifiant de tâche invalide'}), 400
        try:
            from Flask.celery_app import celery_app
            res = celery_app.AsyncResult(task_id)
            body = {'success': True, 'task_id': task_id, 'state': res.state, 'ready': res.ready()}
            if res.ready():
                if res.successful():
                    body['result'] = json.loads(json.dumps(res.result, default=str))
                else:
                    body['error'] = str(res.result)
            return jsonify(body), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur task_state: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/backfill', methods=['POST'])
    @superadmin_required
    def backfill():
        """
        Rattrape une période : analyse les posts PUBLIÉS entre `since` (inclus) et `until` (exclu),
        quel que soit leur date d'insertion. Body : {"since": "2026-09-04", "until": "2026-09-11",
        "dry_run": true}. Simulation par défaut : n'écrit rien et estime durée et propagations.
        """
        from Flask import osome_pipeline
        data = request.get_json(silent=True) or {}
        since, until = osome_pipeline.to_dt(data.get('since')), osome_pipeline.to_dt(data.get('until'))
        if not since or not until or not since < until:
            return jsonify({'success': False, 'error': "dates attendues au format AAAA-MM-JJ, 'since' avant 'until'"}), 400
        if (until - since).days > 31:
            return jsonify({'success': False, 'error': 'période limitée à 31 jours par rattrapage'}), 400
        dry_run = data.get('dry_run', True) is not False
        try:
            from Flask.tasks.scheduled_tasks import backfill_propagation
            task = backfill_propagation.delay(since.strftime('%Y-%m-%d'), until.strftime('%Y-%m-%d'), dry_run)
            return jsonify({'success': True, 'dry_run': dry_run, 'task_id': task.id,
                            'message': 'Simulation lancée' if dry_run else 'Rattrapage lancé en arrière-plan'}), 202
        except Exception as e:
            logger.error(f"[ERROR] Dispatch backfill Celery: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # SCHEDULER - AUTOMATISATION & CONTRÔLE MANUEL
    # ============================================================================

    def _dispatch(task_callable, label, *, chain_with=None, task_kwargs=None, chain_kwargs=None):
        """Lance une tâche (ou une chaîne) Celery et renvoie 202 avec les identifiants de suivi."""
        if chain_with is not None:
            from celery import chain
            result = chain(task_callable.si(**(task_kwargs or {})), chain_with.si(**(chain_kwargs or {}))).apply_async()
            parent = getattr(result, 'parent', None)
            body = {'task_id': result.id, 'fetch_task_id': parent.id if parent else None}
        else:
            task = task_callable.delay(**(task_kwargs or {}))
            body = {'task_id': task.id}
        logger.info(f"[OSOME] {label} → Celery {body}")
        return jsonify({'success': True, 'message': label, **body}), 202

    # Doublons de social/routes_scheduler.py (require_registered) : meme exigence
    # de connexion, quelle que soit la version enregistree en premier
    @osome_bp.route('/scheduler/trigger-fetch', methods=['POST'])
    @login_required_json
    def trigger_fetch_now():
        """Force une collecte immédiate des posts sociaux (tâche Celery, suivi par /tasks/<id>)."""
        try:
            from Flask.tasks.scheduled_tasks import fetch_social_auto
            return _dispatch(fetch_social_auto, 'Collecte lancée en arrière-plan (Celery)')
        except Exception as e:
            logger.error(f"[ERROR] Dispatch collecte Celery: {e}")
            if osome_scheduler:
                return jsonify(osome_scheduler.trigger_fetch_now()), 200
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/scheduler/trigger-analysis', methods=['POST'])
    @login_required_json
    def trigger_analysis_now():
        """Force une analyse de propagation immédiate → dispatch Celery"""
        try:
            from Flask.tasks.scheduled_tasks import analyze_propagation as celery_task
            return _dispatch(celery_task, 'Analyse lancée en arrière-plan (Celery)', task_kwargs={'trigger': 'manual'})
        except Exception as e:
            logger.error(f"[ERROR] Dispatch analyse Celery: {e}")
            if osome_scheduler:
                return jsonify(osome_scheduler.trigger_analysis_now()), 200
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/scheduler/trigger-full', methods=['POST'])
    @login_required_json
    def trigger_full_update():
        """Force collecte + analyse → dispatch Celery (2 tâches chaînées ; task_id = l'analyse)"""
        try:
            from Flask.tasks.scheduled_tasks import fetch_social_auto, analyze_propagation as celery_analysis
            return _dispatch(fetch_social_auto, 'Collecte + analyse lancées en arrière-plan (Celery)',
                             chain_with=celery_analysis, chain_kwargs={'trigger': 'manual'})
        except Exception as e:
            logger.error(f"[ERROR] Dispatch full update Celery: {e}")
            if osome_scheduler:
                return jsonify(osome_scheduler.trigger_full_update()), 200
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/scheduler/status', methods=['GET'])
    def get_scheduler_status():
        """Calendrier réellement configuré (Celery beat) et dernier passage de chaque étape."""
        from Flask import osome_pipeline
        try:
            legacy = osome_scheduler.get_status() if osome_scheduler else {}
            return jsonify({**legacy, 'success': True, 'mode': 'celery-beat',
                            'schedule': osome_pipeline.beat_schedule_info(_beat_schedule()),
                            'last_fetch': osome_pipeline.get_state(db_manager, osome_pipeline.LAST_FETCH_KEY),
                            'last_analysis': osome_pipeline.get_state(db_manager, osome_pipeline.LAST_ANALYSIS_KEY)}), 200
        except Exception as e:
            logger.error(f"[ERROR] Erreur get_scheduler_status: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @osome_bp.route('/scheduler/start', methods=['POST'])
    @superadmin_required
    def start_scheduler():
        """Démarre le scheduler"""
        try:
            if not osome_scheduler:
                return jsonify({'success': False, 'error': 'Pas de planificateur local : les passages sont gérés par Celery beat (voir /scheduler/status)'}), 503
            osome_scheduler.start()
            return jsonify({
                'success': True,
                'message': 'Scheduler démarré',
                'status': osome_scheduler.get_status()
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur start_scheduler: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @osome_bp.route('/scheduler/stop', methods=['POST'])
    @superadmin_required
    def stop_scheduler():
        """Arrête le scheduler"""
        try:
            if not osome_scheduler:
                return jsonify({'success': False, 'error': 'Pas de planificateur local : les passages sont gérés par Celery beat (voir /scheduler/status)'}), 503
            osome_scheduler.stop()
            return jsonify({
                'success': True,
                'message': 'Scheduler arrêté'
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur stop_scheduler: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @osome_bp.route('/scheduler/config', methods=['POST'])
    @superadmin_required
    def update_scheduler_config():
        """
        Met à jour la configuration du scheduler

        Body:
            {
                "fetch_interval_hours": 2,
                "analysis_interval_hours": 3,
                "fetch_enabled": true,
                "analysis_enabled": true
            }

        Returns:
            {
                "success": true,
                "message": "Configuration mise à jour",
                "config": {...}
            }
        """
        try:
            if not osome_scheduler:
                return jsonify({'success': False, 'error': 'Pas de planificateur local : les passages sont gérés par Celery beat (voir /scheduler/status)'}), 503
            data = request.get_json() or {}
            osome_scheduler.update_config(data)

            return jsonify({
                'success': True,
                'message': 'Configuration mise à jour',
                'config': osome_scheduler.config
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur update_scheduler_config: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # HEALTH CHECK
    # ============================================================================

    @osome_bp.route('/health', methods=['GET'])
    def health_check():
        """Vérification de santé du module OSoME"""
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            # Vérifier tables (compatible PostgreSQL + SQLite)
            tables = []
            for tbl in ('social_propagation', 'osome_networks'):
                try:
                    cursor.execute(f"SELECT 1 FROM {tbl} LIMIT 1")
                    tables.append(tbl)
                except Exception:
                    pass

            conn.close()

            return jsonify({
                'success': True,
                'status': 'healthy',
                'tables_present': tables,
                'propagation_detector': propagation_detector is not None,
                'osome_analyzer': osome_analyzer is not None
            }), 200

        except Exception as e:
            return jsonify({
                'success': False,
                'status': 'unhealthy',
                'error': str(e)
            }), 500

    return osome_bp