# Flask/network_mapper.py
"""
Network Mapper - Cartographies de propagation d'information
Inspiré de OSoMe (Indiana University Observatory on Social Media)
"""

import logging
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from collections import defaultdict
import re

logger = logging.getLogger(__name__)


class NetworkMapper:
    """
    Créateur de graphes de réseau pour visualiser propagation d'info
    """

    def __init__(self):
        self.nodes = {}
        self.edges = []
        self.communities = {}

    def build_propagation_network(self, posts: List[Dict[str, Any]],
                                  time_window_hours: int = 24) -> Dict[str, Any]:
        """
        Construit un graphe de propagation d'information

        Args:
            posts: Liste de posts
            time_window_hours: Fenêtre temporelle pour détecter propagation

        Returns:
            Graphe au format NetworkX-compatible
        """
        logger.info(f"🕸 Construction réseau de propagation ({len(posts)} posts)")

        self.nodes = {}
        self.edges = []

        # 1. Créer nœuds (sources + auteurs)
        for post in posts:
            source = post.get('source', 'Unknown')
            author = post.get('author', 'unknown')

            # Nœud source
            if source not in self.nodes:
                self.nodes[source] = {
                    'id': source,
                    'type': 'source',
                    'label': source,
                    'posts_count': 0,
                    'total_engagement': 0
                }

            # Nœud auteur
            author_id = f"{source}_{author}"
            if author_id not in self.nodes:
                self.nodes[author_id] = {
                    'id': author_id,
                    'type': 'user',
                    'label': author,
                    'source': source,
                    'posts_count': 0,
                    'total_engagement': 0
                }

            # Incrémenter compteurs
            self.nodes[source]['posts_count'] += 1
            self.nodes[author_id]['posts_count'] += 1

            engagement = self._calculate_engagement(post.get('engagement', {}))
            self.nodes[source]['total_engagement'] += engagement
            self.nodes[author_id]['total_engagement'] += engagement

        # 2. Créer arêtes (partage d'info similaire)
        self._detect_information_flow(posts, time_window_hours)

        # 3. Détecter communautés
        self._detect_communities()

        logger.info(f"[OK] Réseau: {len(self.nodes)} nœuds, {len(self.edges)} arêtes")

        return self._export_network()

    def _calculate_engagement(self, engagement_data: Dict) -> int:
        """Calcule score d'engagement total"""
        score = 0
        score += engagement_data.get('likes', 0)
        score += engagement_data.get('retweets', 0) * 2
        score += engagement_data.get('comments', 0)
        score += engagement_data.get('shares', 0) * 2
        score += engagement_data.get('upvotes', 0)
        score += engagement_data.get('score', 0)
        return score

    def _detect_information_flow(self, posts: List[Dict], time_window_hours: int):
        """
        Détecte le flux d'information entre sources

        Logique:
        - Si 2 posts parlent du même sujet dans une fenêtre temporelle → lien
        - Direction: du plus ancien au plus récent (propagation)
        """
        # Grouper par topics
        posts_by_topic = self._group_by_topic(posts)

        for topic, topic_posts in posts_by_topic.items():
            # Trier par date
            sorted_posts = sorted(topic_posts, key=lambda x: x.get('pub_date', datetime.now()))

            # Créer arêtes entre posts proches temporellement
            for i, post1 in enumerate(sorted_posts):
                for post2 in sorted_posts[i+1:]:
                    time_diff = (post2['pub_date'] - post1['pub_date']).total_seconds() / 3600

                    if time_diff > time_window_hours:
                        break

                    # Créer arête
                    source1 = post1.get('source', 'Unknown')
                    source2 = post2.get('source', 'Unknown')

                    if source1 != source2:  # Pas de self-loop
                        self._add_edge(source1, source2, weight=1, topic=topic)

    def _group_by_topic(self, posts: List[Dict]) -> Dict[str, List[Dict]]:
        """
        Groupe posts par topic (extraction mots-clés)

        Returns:
            {topic: [posts]}
        """
        topics = defaultdict(list)

        for post in posts:
            # Extraire keywords du contenu
            keywords = self._extract_keywords(post.get('content', '') or post.get('title', ''))

            # Utiliser top keyword comme topic
            if keywords:
                main_topic = keywords[0]
                topics[main_topic].append(post)

        return topics

    def _extract_keywords(self, text: str, top_n: int = 3) -> List[str]:
        """
        Extraction simple de mots-clés

        Args:
            text: Texte à analyser
            top_n: Nombre de keywords

        Returns:
            Liste de keywords
        """
        # Nettoyer texte
        text = text.lower()
        text = re.sub(r'[^\w\s]', ' ', text)

        # Stop words
        stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
                     'of', 'with', 'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been',
                     'be', 'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
                     'should', 'could', 'may', 'might', 'must', 'can', 'this', 'that',
                     'these', 'those', 'i', 'you', 'he', 'she', 'it', 'we', 'they'}

        # Compter mots
        words = text.split()
        word_counts = defaultdict(int)

        for word in words:
            if len(word) > 3 and word not in stop_words:
                word_counts[word] += 1

        # Top keywords
        sorted_words = sorted(word_counts.items(), key=lambda x: x[1], reverse=True)
        return [word for word, count in sorted_words[:top_n]]

    def _add_edge(self, source_id: str, target_id: str, weight: int = 1, topic: str = ''):
        """Ajoute une arête au graphe"""
        # Chercher si arête existe déjà
        for edge in self.edges:
            if edge['source'] == source_id and edge['target'] == target_id:
                edge['weight'] += weight
                return

        # Créer nouvelle arête
        self.edges.append({
            'source': source_id,
            'target': target_id,
            'weight': weight,
            'topic': topic
        })

    def _detect_communities(self):
        """
        Détection simple de communautés (par source_type)
        """
        communities = defaultdict(list)

        for node_id, node_data in self.nodes.items():
            if node_data['type'] == 'source':
                # Grouper par type de source
                source_type = self._get_source_type(node_id)
                communities[source_type].append(node_id)

        self.communities = dict(communities)

    def _get_source_type(self, source_name: str) -> str:
        """Détermine le type de source"""
        source_lower = source_name.lower()

        if 'reddit' in source_lower:
            return 'social'
        elif any(x in source_lower for x in ['council', 'carnegie', 'rand', 'chatham', 'brookings']):
            return 'thinktank'
        elif 'hacker news' in source_lower:
            return 'forum'
        elif any(x in source_lower for x in ['youtube', 'invidious']):
            return 'video'
        elif 'nitter' in source_lower or 'twitter' in source_lower:
            return 'microblog'
        elif 'google news' in source_lower:
            return 'news_aggregator'
        else:
            return 'media'

    def _export_network(self) -> Dict[str, Any]:
        """
        Export au format standard (compatible D3.js, Plotly, NetworkX)

        Returns:
            Graphe au format JSON
        """
        # Enrichir nœuds avec community
        for community_type, node_ids in self.communities.items():
            for node_id in node_ids:
                if node_id in self.nodes:
                    self.nodes[node_id]['community'] = community_type

        return {
            'nodes': list(self.nodes.values()),
            'edges': self.edges,
            'communities': self.communities,
            'metadata': {
                'nodes_count': len(self.nodes),
                'edges_count': len(self.edges),
                'communities_count': len(self.communities),
                'created_at': datetime.now().isoformat()
            }
        }

    def export_to_json(self, filepath: str):
        """Export vers fichier JSON"""
        network = self._export_network()

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(network, f, indent=2, ensure_ascii=False)

        logger.info(f"💾 Réseau exporté: {filepath}")

    def export_to_d3js(self) -> str:
        """
        Export au format D3.js force-directed graph

        Returns:
            HTML avec visualisation interactive
        """
        network = self._export_network()

        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Network Propagation - Geopol Analytics</title>
    <script src="https://d3js.org/d3.v7.min.js"></script>
    <style>
        body {{
            margin: 0;
            font-family: Arial, sans-serif;
        }}
        #network {{
            width: 100vw;
            height: 100vh;
        }}
        .node {{
            stroke: #fff;
            stroke-width: 2px;
        }}
        .link {{
            stroke: #999;
            stroke-opacity: 0.6;
        }}
        .label {{
            font-size: 10px;
            pointer-events: none;
        }}
        #legend {{
            position: absolute;
            top: 20px;
            right: 20px;
            background: white;
            padding: 15px;
            border: 1px solid #ccc;
            border-radius: 5px;
        }}
    </style>
</head>
<body>
    <div id="legend">
        <h3>Légende</h3>
        <p><span style="color: #1f77b4;">●</span> Think Tanks</p>
        <p><span style="color: #ff7f0e;">●</span> Médias</p>
        <p><span style="color: #2ca02c;">●</span> Social</p>
        <p><span style="color: #d62728;">●</span> Forums</p>
        <p><span style="color: #9467bd;">●</span> Vidéo</p>
    </div>
    <svg id="network"></svg>

    <script>
        const data = {json.dumps(network, ensure_ascii=False)};

        const width = window.innerWidth;
        const height = window.innerHeight;

        const svg = d3.select("#network")
            .attr("width", width)
            .attr("height", height);

        // Couleurs par communauté
        const color = d3.scaleOrdinal()
            .domain(['thinktank', 'media', 'social', 'forum', 'video'])
            .range(['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd']);

        // Simulation force
        const simulation = d3.forceSimulation(data.nodes)
            .force("link", d3.forceLink(data.edges)
                .id(d => d.id)
                .distance(100))
            .force("charge", d3.forceManyBody().strength(-300))
            .force("center", d3.forceCenter(width / 2, height / 2));

        // Links
        const link = svg.append("g")
            .selectAll("line")
            .data(data.edges)
            .enter().append("line")
            .attr("class", "link")
            .attr("stroke-width", d => Math.sqrt(d.weight));

        // Nodes
        const node = svg.append("g")
            .selectAll("circle")
            .data(data.nodes)
            .enter().append("circle")
            .attr("class", "node")
            .attr("r", d => Math.sqrt(d.posts_count) * 3 + 5)
            .attr("fill", d => color(d.community || 'media'))
            .call(d3.drag()
                .on("start", dragstarted)
                .on("drag", dragged)
                .on("end", dragended));

        // Labels
        const label = svg.append("g")
            .selectAll("text")
            .data(data.nodes.filter(d => d.posts_count > 5))
            .enter().append("text")
            .attr("class", "label")
            .text(d => d.label);

        // Tooltips
        node.append("title")
            .text(d => `${{d.label}}\\nPosts: ${{d.posts_count}}\\nEngagement: ${{d.total_engagement}}`);

        simulation.on("tick", () => {{
            link
                .attr("x1", d => d.source.x)
                .attr("y1", d => d.source.y)
                .attr("x2", d => d.target.x)
                .attr("y2", d => d.target.y);

            node
                .attr("cx", d => d.x)
                .attr("cy", d => d.y);

            label
                .attr("x", d => d.x + 10)
                .attr("y", d => d.y + 3);
        }});

        function dragstarted(event, d) {{
            if (!event.active) simulation.alphaTarget(0.3).restart();
            d.fx = d.x;
            d.fy = d.y;
        }}

        function dragged(event, d) {{
            d.fx = event.x;
            d.fy = event.y;
        }}

        function dragended(event, d) {{
            if (!event.active) simulation.alphaTarget(0);
            d.fx = null;
            d.fy = null;
        }}
    </script>
</body>
</html>
"""
        return html


# Export
__all__ = ['NetworkMapper']
