# Flask/influence_analyzer.py
"""
Influence Analyzer - Cartographie d'influence et centralité
Inspiré de OSoMe influence mapping
"""

import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
from collections import defaultdict
import re

logger = logging.getLogger(__name__)


class InfluenceAnalyzer:
    """
    Analyse l'influence des sources et auteurs dans le réseau d'information
    """

    def __init__(self):
        self.influence_scores = {}
        self.citation_network = defaultdict(list)

    def analyze_influence(self, posts: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyse complète d'influence

        Args:
            posts: Liste de posts

        Returns:
            Scores d'influence et classements
        """
        logger.info(f"[TARGET] Analyse d'influence ({len(posts)} posts)")

        # 1. Construire réseau de citations
        self._build_citation_network(posts)

        # 2. Calculer métriques d'influence
        self._calculate_influence_metrics(posts)

        # 3. Identifier influenceurs
        top_influencers = self._identify_top_influencers(limit=20)

        # 4. Détecter clusters d'influence
        clusters = self._detect_influence_clusters()

        result = {
            'top_influencers': top_influencers,
            'influence_clusters': clusters,
            'network_stats': self._get_network_stats(),
            'analyzed_at': datetime.now().isoformat()
        }

        return result

    def _build_citation_network(self, posts: List[Dict]):
        """
        Construit le réseau de citations/mentions

        Logique:
        - Détecte mentions (@username, citations, etc.)
        - Crée liens directed de celui qui mentionne vers mentionné
        """
        self.citation_network = defaultdict(list)

        for post in posts:
            author = post.get('author', 'unknown')
            content = post.get('content', '') or post.get('title', '')

            # Détecter mentions
            mentions = self._extract_mentions(content)

            for mentioned in mentions:
                self.citation_network[author].append({
                    'mentioned': mentioned,
                    'timestamp': post.get('pub_date', datetime.now()),
                    'engagement': post.get('engagement', {})
                })

    def _extract_mentions(self, text: str) -> List[str]:
        """
        Extrait mentions depuis texte

        Args:
            text: Texte à analyser

        Returns:
            Liste de usernames mentionnés
        """
        mentions = []

        # Pattern @username
        at_mentions = re.findall(r'@(\w+)', text)
        mentions.extend(at_mentions)

        # Pattern "according to X", "X says", etc.
        attribution_patterns = [
            r'according to ([A-Z][a-z]+ [A-Z][a-z]+)',
            r'([A-Z][a-z]+ [A-Z][a-z]+) says',
            r'([A-Z][a-z]+ [A-Z][a-z]+) reports',
            r'([A-Z][a-z]+ [A-Z][a-z]+) claims'
        ]

        for pattern in attribution_patterns:
            matches = re.findall(pattern, text)
            mentions.extend(matches)

        return list(set(mentions))

    def _calculate_influence_metrics(self, posts: List[Dict]):
        """
        Calcule métriques d'influence pour chaque source/auteur

        Métriques:
        - In-degree: Nombre de citations reçues
        - Out-degree: Nombre de citations faites
        - PageRank-like: Influence pondérée
        - Engagement: Total engagement
        """
        self.influence_scores = {}

        # Initialiser scores
        all_actors = set()
        for post in posts:
            all_actors.add(post.get('author', 'unknown'))
            all_actors.add(post.get('source', 'Unknown'))

        for actor in all_actors:
            self.influence_scores[actor] = {
                'in_degree': 0,
                'out_degree': 0,
                'total_posts': 0,
                'total_engagement': 0,
                'avg_engagement': 0.0,
                'pagerank': 0.0
            }

        # Compter citations (in-degree, out-degree)
        for author, citations in self.citation_network.items():
            if author in self.influence_scores:
                self.influence_scores[author]['out_degree'] = len(citations)

            for citation in citations:
                mentioned = citation['mentioned']
                if mentioned in self.influence_scores:
                    self.influence_scores[mentioned]['in_degree'] += 1

        # Calculer engagement
        for post in posts:
            author = post.get('author', 'unknown')
            source = post.get('source', 'Unknown')

            engagement = self._calculate_engagement(post.get('engagement', {}))

            for actor in [author, source]:
                if actor in self.influence_scores:
                    self.influence_scores[actor]['total_posts'] += 1
                    self.influence_scores[actor]['total_engagement'] += engagement

        # Calculer moyennes et PageRank
        for actor, scores in self.influence_scores.items():
            if scores['total_posts'] > 0:
                scores['avg_engagement'] = scores['total_engagement'] / scores['total_posts']

            # PageRank simplifié = (in_degree * 2 + out_degree + avg_engagement/100)
            scores['pagerank'] = (
                scores['in_degree'] * 2 +
                scores['out_degree'] +
                scores['avg_engagement'] / 100
            )

    def _calculate_engagement(self, engagement_data: Dict) -> int:
        """Calcule score d'engagement total"""
        score = 0
        score += engagement_data.get('likes', 0)
        score += engagement_data.get('retweets', 0) * 2
        score += engagement_data.get('comments', 0)
        score += engagement_data.get('upvotes', 0)
        score += engagement_data.get('score', 0)
        return score

    def _identify_top_influencers(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Identifie les top influenceurs

        Args:
            limit: Nombre d'influenceurs à retourner

        Returns:
            Liste triée par influence
        """
        # Trier par PageRank
        sorted_influencers = sorted(
            self.influence_scores.items(),
            key=lambda x: x[1]['pagerank'],
            reverse=True
        )

        top = []
        for actor, scores in sorted_influencers[:limit]:
            # Catégoriser type d'influenceur
            influencer_type = self._categorize_influencer(actor, scores)

            top.append({
                'name': actor,
                'type': influencer_type,
                'influence_score': round(scores['pagerank'], 2),
                'citations_received': scores['in_degree'],
                'citations_made': scores['out_degree'],
                'total_posts': scores['total_posts'],
                'avg_engagement': round(scores['avg_engagement'], 1)
            })

        return top

    def _categorize_influencer(self, actor: str, scores: Dict) -> str:
        """Catégorise le type d'influenceur"""
        in_deg = scores['in_degree']
        out_deg = scores['out_degree']

        if in_deg > out_deg * 2:
            return 'authority'  # Beaucoup cité, cite peu (expert)
        elif out_deg > in_deg * 2:
            return 'connector'  # Cite beaucoup, peu cité (curateur)
        elif in_deg > 10 and out_deg > 10:
            return 'hub'  # Beaucoup des deux (hub central)
        else:
            return 'participant'  # Participation standard

    def _detect_influence_clusters(self) -> List[Dict[str, Any]]:
        """
        Détecte clusters d'influence (communautés qui se citent)

        Returns:
            Liste de clusters
        """
        # Algorithme simple: grouper par citations mutuelles
        clusters = []
        visited = set()

        for actor, citations in self.citation_network.items():
            if actor in visited:
                continue

            # Trouver cluster autour de cet acteur
            cluster_members = {actor}
            to_explore = {actor}

            while to_explore:
                current = to_explore.pop()
                visited.add(current)

                # Ajouter ceux qu'il cite
                if current in self.citation_network:
                    for citation in self.citation_network[current]:
                        mentioned = citation['mentioned']
                        if mentioned not in visited and mentioned in self.influence_scores:
                            cluster_members.add(mentioned)
                            to_explore.add(mentioned)

            if len(cluster_members) >= 3:  # Minimum 3 membres
                # Calculer stats cluster
                cluster_influence = sum(
                    self.influence_scores.get(m, {}).get('pagerank', 0)
                    for m in cluster_members
                )

                clusters.append({
                    'members': list(cluster_members),
                    'size': len(cluster_members),
                    'total_influence': round(cluster_influence, 2),
                    'avg_influence': round(cluster_influence / len(cluster_members), 2)
                })

        # Trier par influence totale
        clusters.sort(key=lambda x: x['total_influence'], reverse=True)

        return clusters[:10]  # Top 10 clusters

    def _get_network_stats(self) -> Dict[str, Any]:
        """Statistiques globales du réseau"""
        total_actors = len(self.influence_scores)
        total_citations = sum(len(cites) for cites in self.citation_network.values())

        # Densité réseau
        max_possible_edges = total_actors * (total_actors - 1) if total_actors > 1 else 1
        density = total_citations / max_possible_edges if max_possible_edges > 0 else 0

        return {
            'total_actors': total_actors,
            'total_citations': total_citations,
            'network_density': round(density, 4),
            'avg_citations_per_actor': round(total_citations / total_actors, 2) if total_actors > 0 else 0
        }

    def export_influence_map(self) -> str:
        """
        Export carte d'influence en HTML interactif

        Returns:
            HTML avec visualisation
        """
        top_influencers = self._identify_top_influencers(limit=30)

        # Préparer données pour vis
        nodes = []
        for influencer in top_influencers:
            nodes.append({
                'id': influencer['name'],
                'label': influencer['name'],
                'value': influencer['influence_score'],
                'type': influencer['type'],
                'title': f"{influencer['name']}<br>Influence: {influencer['influence_score']}<br>Type: {influencer['type']}"
            })

        # Edges (citations)
        edges = []
        for actor, citations in list(self.citation_network.items())[:100]:  # Limit pour lisibilité
            for citation in citations[:5]:  # Max 5 citations par acteur
                edges.append({
                    'from': actor,
                    'to': citation['mentioned']
                })

        import json

        html = f"""
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>Influence Map - Geopol Analytics</title>
    <script type="text/javascript" src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <style>
        #influence-map {{
            width: 100%;
            height: 800px;
            border: 1px solid #ccc;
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
    <h1>Influence Map</h1>
    <div id="legend">
        <h3>Types d'influenceurs</h3>
        <p><span style="color: #e74c3c;">●</span> Authority (Expert)</p>
        <p><span style="color: #3498db;">●</span> Hub (Central)</p>
        <p><span style="color: #2ecc71;">●</span> Connector (Curateur)</p>
        <p><span style="color: #95a5a6;">●</span> Participant</p>
    </div>
    <div id="influence-map"></div>

    <script>
        const nodes = new vis.DataSet({json.dumps(nodes)});
        const edges = new vis.DataSet({json.dumps(edges)});

        const container = document.getElementById('influence-map');
        const data = {{nodes: nodes, edges: edges}};

        const options = {{
            nodes: {{
                shape: 'dot',
                scaling: {{
                    min: 10,
                    max: 50
                }},
                font: {{
                    size: 12
                }},
                color: {{
                    border: '#2B7CE9',
                    background: '#97C2FC',
                    highlight: {{
                        border: '#2B7CE9',
                        background: '#D2E5FF'
                    }}
                }}
            }},
            edges: {{
                arrows: 'to',
                color: {{opacity: 0.5}},
                smooth: {{type: 'continuous'}}
            }},
            physics: {{
                stabilization: false,
                barnesHut: {{
                    gravitationalConstant: -2000,
                    springConstant: 0.001,
                    springLength: 200
                }}
            }},
            interaction: {{
                hover: true,
                tooltipDelay: 100
            }}
        }};

        const network = new vis.Network(container, data, options);

        // Couleurs par type
        nodes.forEach(node => {{
            const typeColors = {{
                'authority': '#e74c3c',
                'hub': '#3498db',
                'connector': '#2ecc71',
                'participant': '#95a5a6'
            }};
            nodes.update({{
                id: node.id,
                color: typeColors[node.type] || '#95a5a6'
            }});
        }});
    </script>
</body>
</html>
"""
        return html


# Export
__all__ = ['InfluenceAnalyzer']
