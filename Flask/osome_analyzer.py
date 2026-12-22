"""
Analyseur de Réseaux OSoME
Construction et analyse de graphes de propagation

Fonctionnalités:
- Construction de graphes de propagation
- Analyse de centralité (degré, betweenness, closeness)
- Détection de communautés
- Identification d'influencers
- Métriques de réseau (densité, clustering)
"""

import logging
import time
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Set, Tuple
from collections import defaultdict, Counter
import json

try:
    from . import osome_topics
except ImportError:  # chargé comme module de premier niveau (voir Flask/init/services.py)
    import osome_topics

logger = logging.getLogger(__name__)

# Durée de vie du cache des mots-clés de sujets (les thèmes changent rarement)
_MATCHERS_TTL_SECONDS = 600


class OSoMEAnalyzer:
    """
    Analyseur de réseaux de propagation OSoME
    Construit et analyse les graphes de diffusion de narratives
    """

    def __init__(self, db_manager):
        self.db_manager = db_manager
        self._topic_matchers = None
        self._topic_matchers_at = 0.0

    def _get_topic_matchers(self):
        """Motifs de mots-clés des sujets du menu (thèmes de la plateforme, mis en cache)."""
        now = time.time()
        if self._topic_matchers is None or now - self._topic_matchers_at > _MATCHERS_TTL_SECONDS:
            themes = {}
            try:
                themes = self.db_manager.get_themes_weighted()
            except Exception as e:
                logger.warning(f"[WARN] Thèmes indisponibles pour les sujets OSoME (liste de secours): {e}")
            self._topic_matchers = osome_topics.build_topic_matchers(themes)
            self._topic_matchers_at = now
        return self._topic_matchers

    @staticmethod
    def _restrict_to_topic(nodes: Dict[str, Dict], edges: List[Dict], topic: str) -> Tuple[Dict, List]:
        """Sous-graphe d'un sujet : liens dont une extrémité parle du sujet (l'autre extrémité
        est conservée comme contexte). Les degrés sont recalculés sur le sous-graphe."""
        matched = {nid for nid, n in nodes.items() if topic in n.get('topics', ())}
        kept_edges = [e for e in edges if e['from'] in matched or e['to'] in matched]
        kept_ids = set()
        for e in kept_edges:
            kept_ids.add(e['from'])
            kept_ids.add(e['to'])
        kept_ids |= matched  # un post du sujet sans lien reste affiché (isolé)

        sub_nodes = {nid: dict(nodes[nid], in_degree=0, out_degree=0) for nid in kept_ids if nid in nodes}
        for e in kept_edges:
            if e['from'] in sub_nodes and e['to'] in sub_nodes:
                sub_nodes[e['from']]['out_degree'] += 1
                sub_nodes[e['to']]['in_degree'] += 1
        return sub_nodes, kept_edges

    # Réponses de lecture seule (influenceurs, patterns, flux, métriques) : valables jusqu'à la fin de la prochaine analyse
    _read_cache = None

    def build_propagation_network_cached(self, topic: str = None, days: int = 7) -> Dict[str, Any]:
        """Même résultat que `build_propagation_network`, sans reconstruire le réseau à chaque appel (osome_cache.py).
        Le résultat est partagé : à n'utiliser que pour LIRE (les calculs de métriques, d'influenceurs, de patterns et de flux
        ne le modifient pas) ; la route `/network`, qui remanie les nœuds, a son propre cache de réponses."""
        try:
            from Flask import osome_cache
        except ImportError:
            import osome_cache
        if self._read_cache is None:
            self._read_cache = osome_cache.ResponseCache(ttl=osome_cache.DEFAULT_TTL)
        key = (osome_topics.normalize_topic(topic), int(days))
        version = osome_cache.get_version()
        hit = self._read_cache.get(key, version)
        if hit:
            return hit[0]
        network = self.build_propagation_network(topic=topic, days=days)
        if network.get('success'):                       # un échec (base indisponible) ne doit pas être mémorisé
            self._read_cache.put(key, version, network)
        return network

    def build_propagation_network(self, topic: str = None, days: int = 7) -> Dict[str, Any]:
        """
        Construit un réseau de propagation

        topic : 'general' (ou vide) = tout le réseau ; 'geopolitique' / 'economie' /
        'securite' = sous-graphe des posts de ce sujet ; tout autre texte = mot-clé libre.

        Returns:
            Structure de graphe avec nodes et edges
            (+ topic_counts : nombre de posts par sujet du menu, avant filtrage)
        """
        try:
            topic = osome_topics.normalize_topic(topic)
            cutoff_date = datetime.now() - timedelta(days=days)

            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Récupérer propagations (social_propagation n'a pas de colonne sujet :
            # le filtrage par sujet se fait plus bas sur le texte des posts)
            cursor.execute("""
                SELECT propagation_id, origin_post_id, origin_source, origin_timestamp,
                       node_post_id, node_source, node_timestamp, node_author,
                       hop_distance, propagation_speed_hours, engagement_score,
                       virality_coefficient, sentiment_shift, confidence
                FROM social_propagation
                WHERE node_timestamp >= %s
                ORDER BY node_timestamp ASC
            """, (cutoff_date,))

            propagations = cursor.fetchall()
            conn.close()

            if not propagations:
                logger.warning("[WARN] Aucune propagation trouvée")
                return {
                    'success': False,
                    'error': 'No propagations found',
                    'nodes': [],
                    'edges': []
                }

            # Construire graphe
            nodes = {}  # post_id -> node_data
            edges = []  # Liste d'arêtes

            for prop in propagations:
                origin_id = prop[1]
                origin_source = prop[2]
                origin_time = prop[3]

                node_id = prop[4]
                node_source = prop[5]
                node_time = prop[6]
                node_author = prop[7]

                hop = prop[8]
                speed = prop[9]
                engagement = prop[10]
                virality = prop[11]
                sentiment_shift = prop[12]
                confidence = prop[13]

                # Ajouter nodes (origin et node)
                if origin_id not in nodes:
                    nodes[origin_id] = {
                        'id': origin_id,
                        'source': origin_source,
                        'timestamp': origin_time,
                        'engagement': 0,
                        'in_degree': 0,
                        'out_degree': 0,
                        'link': '',
                        'title': '',
                        'content': ''
                    }

                if node_id not in nodes:
                    nodes[node_id] = {
                        'id': node_id,
                        'source': node_source,
                        'timestamp': node_time,
                        'author': node_author,
                        'engagement': engagement,
                        'in_degree': 0,
                        'out_degree': 0,
                        'link': '',
                        'title': '',
                        'content': ''
                    }

                # Mettre à jour degrés
                nodes[origin_id]['out_degree'] += 1
                nodes[node_id]['in_degree'] += 1

                # Ajouter edge
                edges.append({
                    'from': origin_id,
                    'to': node_id,
                    'hop': hop,
                    'speed': speed,
                    'virality': virality,
                    'sentiment_shift': sentiment_shift,
                    'confidence': confidence
                })

            # Enrichir les nœuds avec link/content/title depuis social_posts
            # et déterminer le(s) sujet(s) de chaque post sur son texte complet
            topic_counts = {t: 0 for t in osome_topics.TOPIC_THEME_IDS}
            enriched = False
            if nodes:
                try:
                    matchers = self._get_topic_matchers()
                    free_topic = topic != osome_topics.GENERAL and not osome_topics.is_menu_topic(topic)
                    post_ids = list(nodes.keys())
                    placeholders = ','.join(['%s'] * len(post_ids))
                    conn2 = self.db_manager.get_connection()
                    cursor2 = conn2.cursor()
                    cursor2.execute(
                        f"SELECT id, title, content, link, author FROM social_posts WHERE id IN ({placeholders})",
                        post_ids
                    )
                    for row in cursor2.fetchall():
                        pid = row[0]
                        if pid in nodes:
                            text = f"{row[1] or ''} {row[2] or ''}"
                            topics = osome_topics.match_topics(text, matchers)
                            if free_topic and osome_topics.match_free_keyword(text, topic):
                                topics.append(topic)
                            nodes[pid]['topics'] = topics
                            for t in topics:
                                if t in topic_counts:
                                    topic_counts[t] += 1
                            nodes[pid]['title'] = (row[1] or '')[:120]
                            nodes[pid]['content'] = (row[2] or '')[:220]
                            nodes[pid]['link'] = row[3] or ''
                            if not nodes[pid].get('author'):
                                nodes[pid]['author'] = row[4] or ''
                    conn2.close()
                    enriched = True
                    logger.info(f"[OK] Enrichissement social_posts: {len(post_ids)} nœuds")
                except Exception as enrich_err:
                    logger.warning(f"[WARN] Enrichissement nœuds partiel: {enrich_err}")

            # Sujet demandé : sous-graphe des posts concernés
            if topic != osome_topics.GENERAL:
                if not enriched:
                    return {
                        'success': False,
                        'error': 'Topic filter unavailable (posts not readable)',
                        'nodes': [],
                        'edges': []
                    }
                nodes, edges = self._restrict_to_topic(nodes, edges, topic)
                if not nodes:
                    logger.info(f"[INFO] Aucune propagation sur le sujet '{topic}' ({days} j)")
                    return {
                        'success': False,
                        'error': f"No propagations for topic '{topic}'",
                        'nodes': [],
                        'edges': [],
                        'topic_counts': topic_counts
                    }

            logger.info(f"[OK] Réseau construit: {len(nodes)} nodes, {len(edges)} edges")

            return {
                'success': True,
                'nodes': list(nodes.values()),
                'edges': edges,
                'node_count': len(nodes),
                'edge_count': len(edges),
                'topic_counts': topic_counts
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur build_propagation_network: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'error': str(e),
                'nodes': [],
                'edges': []
            }

    def calculate_network_metrics(self, network: Dict) -> Dict[str, Any]:
        """
        Calcule les métriques du réseau

        Métriques:
        - Densité
        - Degré moyen
        - Max depth (profondeur max)
        - Vitesse moyenne de propagation
        """
        try:
            nodes = network.get('nodes', [])
            edges = network.get('edges', [])

            if not nodes or not edges:
                return {}

            n = len(nodes)
            e = len(edges)

            # Densité = degré moyen (edges/nodes) — plus lisible que e/(n*(n-1))
            # qui donne toujours ~0.000 pour les grands graphes
            density = e / n if n > 0 else 0

            # Degré moyen
            total_degree = sum(node['in_degree'] + node['out_degree'] for node in nodes)
            avg_degree = total_degree / n if n > 0 else 0

            # Max depth (max hop distance)
            max_depth = max((edge['hop'] for edge in edges), default=0)

            # Vitesse moyenne
            avg_speed = sum(edge['speed'] for edge in edges) / e if e > 0 else 0

            # Viralité moyenne
            avg_virality = sum(edge['virality'] for edge in edges) / e if e > 0 else 0

            return {
                'node_count': n,
                'edge_count': e,
                'density': round(density, 4),
                'avg_degree': round(avg_degree, 2),
                'max_depth': max_depth,
                'avg_propagation_speed': round(avg_speed, 2),
                'avg_virality': round(avg_virality, 4)
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur calculate_network_metrics: {e}")
            return {}

    def identify_influencers(self, network: Dict, top_n: int = 10) -> List[Dict[str, Any]]:
        """
        Identifie les influencers (nodes avec plus grande influence)

        Critères:
        - Out-degree élevé (beaucoup de propagations depuis ce node)
        - Engagement élevé
        - Centralité (position dans le réseau)
        """
        try:
            nodes = network.get('nodes', [])

            if not nodes:
                return []

            # Scorer chaque node
            scored_nodes = []

            for node in nodes:
                # Score basé sur out-degree et engagement
                influence_score = (
                    node.get('out_degree', 0) * 10 +  # Propagations sortantes
                    node.get('in_degree', 0) * 5 +    # Propagations entrantes
                    node.get('engagement', 0) / 100    # Engagement normalisé
                )

                scored_nodes.append({
                    'post_id': node['id'],
                    'source': node.get('source'),
                    'author': node.get('author'),
                    'influence_score': round(influence_score, 2),
                    'out_degree': node.get('out_degree', 0),
                    'in_degree': node.get('in_degree', 0),
                    'engagement': node.get('engagement', 0),
                    'timestamp': node.get('timestamp')
                })

            # Trier par score d'influence
            scored_nodes.sort(key=lambda x: x['influence_score'], reverse=True)

            logger.info(f"[OK] Top {top_n} influencers identifiés")

            return scored_nodes[:top_n]

        except Exception as e:
            logger.error(f"[ERROR] Erreur identify_influencers: {e}")
            return []

    def detect_cascade_patterns(self, network: Dict) -> Dict[str, Any]:
        """
        Détecte les patterns de cascade (types de propagation)

        Types:
        - Viral: propagation rapide et large
        - Linéaire: propagation séquentielle
        - Star: un node central diffuse à beaucoup
        """
        try:
            edges = network.get('edges', [])
            nodes = network.get('nodes', [])

            if not edges:
                return {}

            # Analyser vitesse de propagation
            speeds = [e['speed'] for e in edges if e['speed'] > 0]
            avg_speed = sum(speeds) / len(speeds) if speeds else 0

            # Analyser structure
            star_nodes = [n for n in nodes if n.get('out_degree', 0) >= 5]  # Nodes avec 5+ propagations

            # Déterminer pattern dominant
            pattern_type = 'unknown'

            if len(star_nodes) > 0 and avg_speed < 24:
                pattern_type = 'star_viral'  # Hub central + rapide
            elif avg_speed < 6:
                pattern_type = 'viral'  # Très rapide
            elif avg_speed < 48:
                pattern_type = 'cascade'  # Cascade normale
            else:
                pattern_type = 'slow_diffusion'  # Diffusion lente

            return {
                'pattern_type': pattern_type,
                'avg_speed_hours': round(avg_speed, 2),
                'star_nodes_count': len(star_nodes),
                'total_cascades': len(edges)
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur detect_cascade_patterns: {e}")
            return {}

    def analyze_cross_platform_propagation(self, network: Dict) -> Dict[str, Any]:
        """
        Analyse la propagation entre plateformes

        Identifie:
        - Quelles plateformes initient vs propagent
        - Flux de propagation entre plateformes
        """
        try:
            edges = network.get('edges', [])
            nodes = network.get('nodes', [])

            if not edges or not nodes:
                return {}

            # Mapper nodes par source
            node_sources = {n['id']: n.get('source', 'unknown') for n in nodes}

            # Analyser flux entre sources
            platform_flows = defaultdict(lambda: defaultdict(int))

            for edge in edges:
                from_source = node_sources.get(edge['from'], 'unknown')
                to_source = node_sources.get(edge['to'], 'unknown')

                # Ne compter que les flux INTER-plateformes (pas MASTODON→MASTODON)
                if from_source != to_source:
                    platform_flows[from_source][to_source] += 1

            # Convertir en liste
            flows = []
            for from_src, to_sources in platform_flows.items():
                for to_src, count in to_sources.items():
                    flows.append({
                        'from': from_src,
                        'to': to_src,
                        'count': count
                    })

            # Trier par count
            flows.sort(key=lambda x: x['count'], reverse=True)

            logger.info(f"[OK] {len(flows)} flux cross-platform identifiés")

            return {
                'platform_flows': flows[:20],  # Top 20
                'total_flow_types': len(flows)
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur analyze_cross_platform_propagation: {e}")
            return {}

    def create_osome_network(self, topic: str, days: int = 7, persist: bool = True) -> Dict[str, Any]:
        """
        Crée un réseau OSoME complet et le sauvegarde

        Pipeline:
        1. Construire réseau
        2. Calculer métriques
        3. Identifier influencers
        4. Détecter patterns
        5. Sauvegarder (sauf persist=False : consultation du dashboard, pas de trace en base)
        """
        try:
            topic = osome_topics.normalize_topic(topic)
            logger.info("=" * 70)
            logger.info(f"🕸 CRÉATION RÉSEAU OSoME - {topic}")
            logger.info("=" * 70)

            # 1. Construire réseau
            network = self.build_propagation_network(topic=topic, days=days)

            if not network.get('success'):
                return network

            # 2. Métriques
            metrics = self.calculate_network_metrics(network)

            # 3. Influencers
            influencers = self.identify_influencers(network, top_n=10)

            # 4. Patterns
            patterns = self.detect_cascade_patterns(network)

            # 5. Cross-platform
            cross_platform = self.analyze_cross_platform_propagation(network)

            # Assembler résultat complet
            osome_network = {
                # un réseau par sujet, par période et par jour : changer de période n'écrase plus
                # le réseau d'une autre période
                'network_id': f"osome_{topic}_{days}d_{datetime.now().strftime('%Y%m%d')}",
                'topic': topic,
                'period_days': days,
                'created_at': datetime.now().isoformat(),

                'nodes': network['nodes'],
                'edges': network['edges'],

                'metrics': metrics,
                'influencers': influencers,
                'cascade_patterns': patterns,
                'cross_platform_flows': cross_platform,
                'topic_counts': network.get('topic_counts', {})
            }

            # 6. Sauvegarder
            saved = self._save_osome_network(osome_network) if persist else False

            if saved:
                logger.info("=" * 70)
                logger.info("[OK] Réseau OSoME créé et sauvegardé")
                logger.info(f"   Nodes: {metrics.get('node_count', 0)}")
                logger.info(f"   Edges: {metrics.get('edge_count', 0)}")
                logger.info(f"   Densité: {metrics.get('density', 0):.4f}")
                logger.info(f"   Pattern: {patterns.get('pattern_type', 'unknown')}")
                logger.info("=" * 70)

            return {
                'success': True,
                'network': osome_network
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur create_osome_network: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'error': str(e)
            }

    def _save_osome_network(self, osome_network: Dict) -> bool:
        """Sauvegarde un réseau OSoME dans la base"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            metrics = osome_network.get('metrics', {})
            patterns = osome_network.get('cascade_patterns', {})

            # Préparer JSON
            graph_data = json.dumps({
                'nodes': osome_network.get('nodes', []),
                'edges': osome_network.get('edges', [])
            }, default=str)

            analysis_metadata = json.dumps({
                'influencers': osome_network.get('influencers', []),
                'cross_platform_flows': osome_network.get('cross_platform_flows', {}),
                'cascade_patterns': patterns
            }, default=str)

            cursor.execute("""
                INSERT INTO osome_networks
                (network_id, topic, start_date, end_date,
                 node_count, edge_count, max_depth, avg_hop_time,
                 network_density, propagation_pattern, cascade_type,
                 graph_data, analysis_metadata, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (network_id) DO UPDATE SET
                    created_at = EXCLUDED.created_at,
                    node_count = EXCLUDED.node_count,
                    edge_count = EXCLUDED.edge_count,
                    max_depth = EXCLUDED.max_depth,
                    avg_hop_time = EXCLUDED.avg_hop_time,
                    network_density = EXCLUDED.network_density,
                    propagation_pattern = EXCLUDED.propagation_pattern,
                    cascade_type = EXCLUDED.cascade_type,
                    graph_data = EXCLUDED.graph_data,
                    analysis_metadata = EXCLUDED.analysis_metadata
            """, (
                osome_network['network_id'],
                osome_network['topic'],
                datetime.now() - timedelta(days=osome_network['period_days']),
                datetime.now(),
                metrics.get('node_count', 0),
                metrics.get('edge_count', 0),
                metrics.get('max_depth', 0),
                metrics.get('avg_propagation_speed', 0),
                metrics.get('density', 0),
                patterns.get('pattern_type', 'unknown'),
                patterns.get('pattern_type', 'unknown'),
                graph_data,
                analysis_metadata,
                datetime.now()
            ))

            conn.commit()
            conn.close()

            logger.info(f"💾 Réseau OSoME sauvegardé: {osome_network['network_id']}")
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde OSoME network: {e}")
            return False


def truncate_graph(network: Dict[str, Any], max_nodes: int) -> None:
    """Réduit le réseau à `max_nodes` nœuds en gardant des composantes connexes entières.

    Allège la réponse (≈1,8 Ko par nœud avec titre, texte et lien) sans toucher aux
    métriques ni à ce qui a été sauvegardé. Les liens vers un nœud écarté sont retirés.

    Un réseau de propagation est surtout fait de petites cascades (graine + quelques relais).
    Couper « les N nœuds les plus connectés » laissait des nœuds privés de leur voisin : ils
    devenaient des points isolés, éparpillés autour des cascades, et le graphe paraissait vide.
    On garde donc des cascades complètes, les plus grandes d'abord (puis les plus engagées),
    jusqu'à remplir le budget ; seule une cascade plus grande que le budget à elle seule est
    coupée, en gardant ses nœuds les plus connectés.
    """
    graph = network['graph_data']
    nodes = graph.get('nodes', [])
    total = len(nodes)
    if total <= max_nodes:
        network['truncated'] = None
        return

    edges = graph.get('edges', [])
    ends = lambda e: (e.get('from', e.get('source')), e.get('to', e.get('target')))

    parent: Dict[Any, Any] = {n['id']: n['id'] for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        a, b = ends(e)
        if a in parent and b in parent:
            parent[find(a)] = find(b)

    def weight(n):
        return ((n.get('in_degree') or 0) + (n.get('out_degree') or 0), n.get('engagement') or 0)

    components: Dict[Any, list] = {}
    for n in nodes:
        components.setdefault(find(n['id']), []).append(n)
    ordered = sorted(
        components.values(),
        key=lambda c: (len(c), sum(weight(n)[1] for n in c)),
        reverse=True,
    )

    kept: list = []
    for comp in ordered:
        room = max_nodes - len(kept)
        if room <= 0:
            break
        if len(comp) <= room:
            kept.extend(comp)
        elif not kept:
            kept.extend(sorted(comp, key=weight, reverse=True)[:room])   # une seule cascade dépasse le budget

    kept.sort(key=weight, reverse=True)
    kept_ids = {n['id'] for n in kept}
    graph['nodes'] = kept
    graph['edges'] = [e for e in edges if ends(e)[0] in kept_ids and ends(e)[1] in kept_ids]
    network['truncated'] = {'shown': len(kept), 'total': total}


def get_osome_analyzer(db_manager):
    """Factory pour obtenir l'analyseur"""
    return OSoMEAnalyzer(db_manager)


__all__ = ['OSoMEAnalyzer', 'get_osome_analyzer', 'truncate_graph']
