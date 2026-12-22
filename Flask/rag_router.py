"""
RAG Router — Routage sémantique des requêtes vers les domaines FAISS pertinents
================================================================================
Approche keyword-based (pas de modèle ML supplémentaire — économie de RAM).

Logique :
  1. Normaliser la requête (lowercase, accents conservés)
  2. Compter les hits de mots-clés par domaine (match partiel via `keyword in query`)
  3. Pondérer par weight du domaine
  4. Seuil : domaine activé si score >= 1.0
  5. Toujours ajouter 'rss' si absent (corpus généraliste catch-all)
  6. Limiter à 3 domaines max
"""

import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


class RagRouter:
    """Classifie une requête en domaine(s) cibles pour la recherche FAISS."""

    DOMAIN_KEYWORDS = {
        'economic': {
            'keywords': [
                'économi', 'economi', 'prix', 'marché', 'bourse', 'pib', 'inflation',
                'pétrole', 'petrole', 'cuivre', 'or ', 'commodity', 'commodit',
                'trade', 'gdp', 'stock', 'finance', 'financ', 'dollar', 'euro',
                'dette', 'fmi', 'imf', 'banque centrale', 'taux', 'export', 'import',
                'croissance', 'récession', 'recession', 'monnaie', 'devises',
                'matières premières', 'matieres premieres', 'aluminium', 'lithium',
                'gaz', 'charbon', 'énergie', 'energie', 'opep', 'opec',
                'commerce', 'douane', 'tarif', 'pib', 'indice', 'cac', 'nasdaq',
                'dow jones', 's&p', 'nikkei', 'ftse',
            ],
            'weight': 1.0
        },
        'conflict': {
            'keywords': [
                'conflit', 'guerre', 'militaire', 'armée', 'armee', 'terroris',
                'frappe', 'missile', 'sanctions', 'otan', 'nato', 'arme',
                'invasion', 'occupation', 'cessez-le-feu', 'cessez le feu',
                'bombardement', 'drone', 'nucléaire', 'nucleaire', 'défense',
                'defense', 'géopoliti', 'geopoliti', 'tension', 'crise',
                'rebelle', 'insurrection', 'coup d\'état', 'coup d\'etat',
                'front', 'bataille', 'offensive', 'soldat', 'troupe',
                'déploiement', 'deploiement', 'embargo', 'blocus',
                'cyber', 'espionnage', 'renseignement', 'acled',
            ],
            'weight': 1.0
        },
        'social': {
            'keywords': [
                'twitter', 'reddit', 'social', 'viral', 'hashtag',
                'opinion', 'propagande', 'désinformation', 'desinformation',
                'fake news', 'influenc', 'tendance', 'buzz', 'tweet',
                'facebook', 'telegram', 'tiktok', 'youtube', 'média',
                'media', 'manifestation', 'protestation', 'sentiment',
                'polarisation', 'narratif', 'bot', 'troll',
            ],
            'weight': 0.8
        },
        'sdr': {
            'keywords': [
                'radio', 'fréquence', 'frequence', 'sdr', 'hf ', 'mhz', 'khz',
                'websdr', 'signal', 'émission', 'emission', 'bande',
                'ondes courtes', 'shortwave', 'antenne', 'récepteur',
                'recepteur', 'spectre', 'fft', 'modulation',
            ],
            'weight': 1.0
        },
        'archive': {
            'keywords': [
                'historique', 'archive', 'passé', 'passe', 'ancien',
                'mémoire', 'memoire', 'recherche précédente', 'recherche precedente',
                'il y a', 'avant', 'rétrospect', 'retrospect',
            ],
            'weight': 0.6
        },
        'demo': {
            'keywords': [
                'démograph', 'demograph', 'population', 'natalité', 'natalite',
                'mortalité', 'mortalite', 'migration', 'immigration',
                'espérance de vie', 'esperance de vie', 'fertilité', 'fertilite',
                'census', 'recensement', 'urbanisation', 'densité', 'densite',
                'pyramide des âges', 'pyramide des ages', 'vieillissement',
            ],
            'weight': 0.8
        },
        'security': {
            'keywords': [
                'sanction', 'ofac', 'apt', 'cyberattaque', 'cyber attaque',
                'ransomware', 'malware', 'cve', 'vulnérabilité', 'vulnerabilit',
                'corruption', 'cpi', 'indice de corruption',
                'humanitaire', 'ocha', 'crise humanitaire', 'réfugié', 'refugie',
                'acled', 'victime', 'attentat', 'terrorisme', 'menace cyber',
            ],
            'weight': 1.0
        },
        'relations': {
            'keywords': [
                'sanction', 'tarif', 'droits de douane', 'douane', 'embargo', 'interdiction d\'entrée',
                'interdiction d\'entree', 'restriction d\'entrée', 'contrôle à l\'export', 'controle a l\'export',
                'liste noire', 'gel des avoirs', 'gel d\'avoirs', 'guerre commerciale', 'relation bilatérale',
                'relations bilatérales', 'relations bilaterales', 'mesure commerciale', 'federal register',
                'ofac', 'entity list', 'tariff', 'export control', 'travel ban', 'asset freeze', 'trade war',
                'trade measure', 'restrictive measures', 'mesures restrictives',
                'bascule d\'alliance', 'bascule diplomatique', 'rapprochement diplomatique', 'rupture diplomatique',
                'avis aux voyageurs', 'travel advisory', 'diplomatic shift', 'alliance shift',
            ],
            'weight': 1.0
        },
        'intelligence': {
            'keywords': [
                'signal faible', 'facteur z', 'dissonance', 'narratif',
                'risque pays', 'risque géopolitique', 'risque geopolitique',
                'profil de risque', 'opportunité', 'opportunite',
                'cluster', 'co-occurrence', 'scénario', 'scenario', 'prospectif',
                'politico', 'politicien', 'personnalité politique', 'personnalite politique',
                'opinion publique', 'sentiment politique', 'élection', 'election',
                'macron', 'trump', 'poutine', 'xi jinping',
            ],
            'weight': 0.9
        },
        # Données calculées du système : notes datées et classées (rag_notes.py)
        'mesures': {
            'keywords': [
                'engrais', 'urée', 'uree', 'potasse', 'phosphat', 'azot', 'intrant', 'fertili', 'comtrade',
                'part russe', 'importations d', 'droit de douane', 'droits de douane', 'prélèvement', 'palier',
                'mesure datée', 'rendez-vous', 'omega', 'direction', 'gaz naturel', 'pink sheet', 'access2markets',
            ],
            'weight': 1.0
        },
        'actes': {
            'keywords': [
                'règlement (ue)', 'reglement (ue)', 'règlement', 'regulation (eu)', 'journal officiel', 'celex',
                'acte de l', 'article ', 'annexe', 'commission européenne', 'parlement européen', 'conseil de l',
            ],
            'weight': 1.0
        },
        'documentation': {
            'keywords': [
                'méthod', 'methodolog', 'comment est calcul', 'comment calcul', 'formule', 'seuil', 'définition',
                'pourquoi le système', 'audit', 'addendum', 'journal des méthodes', 'comment fonctionne',
            ],
            'weight': 1.0
        },
    }

    MAX_DOMAINS = 3

    def classify(self, query: str) -> List[str]:
        """
        Retourne les domaines pertinents pour la requête.
        Toujours inclut 'rss' comme fallback (corpus le plus large).
        Retourne au moins 1 domaine, au plus 3.
        """
        scores = self.classify_with_scores(query)

        # Filtrer les domaines avec score >= 1.0
        active = [
            domain for domain, score in scores.items()
            if score >= 1.0 and domain != 'rss'
        ]

        # Trier par score décroissant
        active.sort(key=lambda d: scores[d], reverse=True)

        # Limiter à MAX_DOMAINS - 1 (pour garder une place pour 'rss')
        active = active[:self.MAX_DOMAINS - 1]

        # Toujours ajouter 'rss' comme catch-all
        if 'rss' not in active:
            active.append('rss')

        return active

    def classify_with_scores(self, query: str) -> Dict[str, float]:
        """Retourne tous les domaines avec leur score de pertinence."""
        query_lower = query.lower()
        scores = {}

        for domain, config in self.DOMAIN_KEYWORDS.items():
            keywords = config['keywords']
            weight = config['weight']
            hits = sum(1 for kw in keywords if kw in query_lower)
            scores[domain] = hits * weight

        # 'rss' a toujours un score de base (catch-all)
        scores['rss'] = 0.5

        return scores
