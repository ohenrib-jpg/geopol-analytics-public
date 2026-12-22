# -*- coding: utf-8 -*-
"""
RSS Material Enricher - Pont RSS → Flux Stratégiques

Exploite les articles déjà stockés dans rss_analyzer.db (table articles)
pour enrichir les scores de tension des matériaux stratégiques.
Utilise les scores de sentiment RoBERTa calculés lors de l'ingestion RSS.
"""

import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# Mots-clés par matériau pour filtrer les articles RSS
# Adaptés aux articles francophones/anglophones
MATERIAL_RSS_KEYWORDS = {
    # Terres Rares
    "NEODYMIUM": ["neodymium", "néodyme", "rare earth", "terre rare", "aimant permanent"],
    "DYSPROSIUM": ["dysprosium", "heavy rare earth", "terre rare lourde"],
    "TERBIUM": ["terbium", "terre rare", "rare earth"],
    "EUROPIUM": ["europium", "terre rare", "phosphore"],
    "LANTHANUM": ["lanthanum", "lanthane", "terre rare"],
    "CERIUM": ["cerium", "cérium", "terre rare"],
    "PRASEODYMIUM": ["praseodymium", "praséodyme", "terre rare"],

    # Semi-conducteurs
    "SILICON": ["silicon", "silicium", "semiconductor", "semi-conducteur", "wafer", "puce"],
    "GALLIUM": ["gallium", "gallium nitride", "nitrure de gallium", "GaN"],
    "GERMANIUM": ["germanium", "infrarouge", "optique"],
    "INDIUM": ["indium", "ITO", "écran tactile", "touchscreen"],
    "ARSENIC": ["gallium arsenide", "arséniure de gallium", "GaAs"],
    "SELENIUM": ["selenium", "sélénium", "photovoltaïque", "solaire"],
    "TELLURIUM": ["tellurium", "tellure", "CdTe"],

    # Métaux critiques
    "LITHIUM": ["lithium", "batterie", "battery", "véhicule électrique", "electric vehicle", "EV"],
    "COBALT": ["cobalt", "battery", "batterie", "Congo", "RDC", "DRC"],
    "NICKEL": ["nickel", "batterie", "battery", "acier inoxydable", "stainless"],
    "COPPER": ["copper", "cuivre", "câble", "électrique", "mining cuivre"],
    "GRAPHITE": ["graphite", "anode", "battery", "batterie"],
    "MANGANESE": ["manganese", "manganèse", "acier", "steel", "batterie"],
}

# Mots-clés supply-chain qui augmentent la pertinence
SUPPLY_CHAIN_KEYWORDS = [
    "supply", "approvisionnement", "pénurie", "shortage", "export",
    "import", "mining", "mine", "production", "sanction", "embargo",
    "tarif", "tariff", "trade war", "guerre commerciale", "stockpile",
    "stock stratégique", "raffinerie", "refining", "extraction",
]


class RSSMaterialEnricher:
    """
    Enrichit les scores de tension des matériaux en exploitant
    les articles RSS stockés dans rss_analyzer.db.
    """

    def __init__(self, db_manager=None, db_path: Optional[str] = None):
        """
        Args:
            db_manager: Database manager GEOPOL (pour accéder à rss_analyzer.db)
            db_path: Chemin direct vers rss_analyzer.db (fallback)
        """
        self.db_manager = db_manager
        self.db_path = db_path
        self._cache = {}
        self._cache_ttl = 600  # 10 minutes

    def _get_db_path(self) -> Optional[str]:
        """Résout le chemin vers rss_analyzer.db"""
        if self.db_path:
            return self.db_path
        if self.db_manager and hasattr(self.db_manager, 'db_path'):
            return self.db_manager.db_path
        # Fallback: chemin standard
        import os
        default_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
            'instance', 'rss_analyzer.db'
        )
        if os.path.exists(default_path):
            return default_path
        return None

    def get_material_rss_signal(
        self,
        material_code: str,
        days: int = 30
    ) -> Optional[Dict[str, Any]]:
        """
        Calcule un signal de risque basé sur les articles RSS pour un matériau.

        Args:
            material_code: Code du matériau (ex: "LITHIUM")
            days: Nombre de jours en arrière

        Returns:
            Dict compatible avec _calculate_news_metrics() du GDELT connector
        """
        cache_key = f"rss_{material_code}_{days}"
        if cache_key in self._cache:
            cached, ts = self._cache[cache_key]
            if (datetime.now() - ts).total_seconds() < self._cache_ttl:
                return cached

        # Vérifier qu'on a un accès DB (PostgreSQL via db_manager OU SQLite via db_path)
        db_mgr = self._resolve_db_manager()
        db_path = self._get_db_path()
        if not db_mgr and not db_path:
            logger.warning("[RSS_ENRICHER] Aucun accès DB (ni PostgreSQL ni SQLite)")
            return None

        keywords = MATERIAL_RSS_KEYWORDS.get(material_code.upper())
        if not keywords:
            logger.debug(f"[RSS_ENRICHER] Pas de mots-clés RSS pour {material_code}")
            return None

        try:
            rows = self._query_articles(keywords, days)

            if not rows:
                logger.debug(f"[RSS_ENRICHER] Aucun article RSS pour {material_code} ({days}j)")
                return None

            # Calculer les métriques
            result = self._compute_rss_metrics(material_code, rows, days)

            # Cache
            self._cache[cache_key] = (result, datetime.now())
            logger.info(
                f"[RSS_ENRICHER] {len(rows)} articles RSS pour {material_code} "
                f"→ risk_indicator={result['metrics']['risk_indicator']}"
            )
            return result

        except Exception as e:
            logger.error(f"[RSS_ENRICHER] Erreur pour {material_code}: {e}")
            return None

    def _resolve_db_manager(self):
        """
        Retourne le db_manager disponible : self.db_manager en priorité,
        sinon current_app.config['db_manager'] (résolution lazy en contexte Flask/Celery).
        """
        if self.db_manager:
            return self.db_manager
        try:
            from flask import current_app
            return current_app.config.get('db_manager')
        except RuntimeError:
            return None

    def _query_articles(self, keywords: list, days: int) -> list:
        """
        Exécute la requête articles RSS soit via PostgreSQL (db_manager sans db_path)
        soit via SQLite direct.
        Retourne une liste de dicts avec les champs attendus.
        """
        cutoff_date = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d')

        # Résoudre le db_manager (lazy — supporte Celery worker sans injection directe)
        db_mgr = self._resolve_db_manager()

        # PostgreSQL : db_manager disponible et db_path absent (prod)
        if db_mgr and not getattr(db_mgr, 'db_path', None):
            return self._query_articles_pg(keywords, cutoff_date, db_mgr)

        # SQLite : chemin direct
        db_path = self._get_db_path()
        if not db_path:
            logger.warning("[RSS_ENRICHER] rss_analyzer.db introuvable (db_manager=None et SQLite absent)")
            return []

        return self._query_articles_sqlite(keywords, cutoff_date, db_path)

    def _query_articles_pg(self, keywords: list, cutoff_date: str, db_mgr=None) -> list:
        """Requête PostgreSQL via db_manager.get_connection()."""
        if db_mgr is None:
            db_mgr = self.db_manager
        try:
            conn = db_mgr.get_connection()
            cursor = conn.cursor()

            like_clauses = []
            params = []
            for kw in keywords:
                like_clauses.append("(title ILIKE %s OR content ILIKE %s)")
                params.extend([f'%{kw}%', f'%{kw}%'])

            where_keywords = " OR ".join(like_clauses)
            params.append(cutoff_date)

            query = f"""
                SELECT title, content, sentiment_score, sentiment_type,
                       pub_date, feed_url
                FROM articles
                WHERE ({where_keywords})
                  AND pub_date >= %s
                ORDER BY pub_date DESC
                LIMIT 200
            """
            cursor.execute(query, params)
            col_names = [desc[0] for desc in cursor.description]
            rows = [dict(zip(col_names, row)) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception as e:
            logger.debug(f"[RSS_ENRICHER] Erreur PostgreSQL: {e}")
            return []

    def _query_articles_sqlite(self, keywords: list, cutoff_date: str, db_path: str) -> list:
        """Requête SQLite directe."""
        try:
            conn = sqlite3.connect(db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='articles'"
            )
            if not cursor.fetchone():
                conn.close()
                logger.warning("[RSS_ENRICHER] Table 'articles' absente de rss_analyzer.db")
                return []

            like_clauses = []
            params = []
            for kw in keywords:
                like_clauses.append("(title LIKE ? OR content LIKE ?)")
                params.extend([f'%{kw}%', f'%{kw}%'])

            where_keywords = " OR ".join(like_clauses)
            params.append(cutoff_date)

            query = f"""
                SELECT title, content, sentiment_score, sentiment_type,
                       pub_date, feed_url
                FROM articles
                WHERE ({where_keywords})
                  AND pub_date >= ?
                ORDER BY pub_date DESC
                LIMIT 200
            """
            cursor.execute(query, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception as e:
            logger.debug(f"[RSS_ENRICHER] Erreur SQLite: {e}")
            return []

    def _compute_rss_metrics(
        self,
        material_code: str,
        rows: list,
        days: int
    ) -> Dict[str, Any]:
        """Calcule les métriques à partir des articles RSS trouvés."""
        sentiments = []
        negative_count = 0
        source_counts: Dict[str, int] = {}
        supply_chain_hits = 0

        for row in rows:
            # Sentiment RoBERTa
            score = row['sentiment_score']
            if score is not None:
                sentiments.append(float(score))
                if float(score) < -0.2:
                    negative_count += 1

            # Source tracking
            feed_url = row['feed_url'] or 'unknown'
            source_counts[feed_url] = source_counts.get(feed_url, 0) + 1

            # Détection supply-chain dans le texte
            text = f"{row['title'] or ''} {row['content'] or ''}".lower()
            if any(kw in text for kw in SUPPLY_CHAIN_KEYWORDS):
                supply_chain_hits += 1

        total = len(rows)

        # Score de sentiment moyen (de -1 à +1 → convertir en 0-100 où 100=négatif)
        if sentiments:
            avg_sentiment = sum(sentiments) / len(sentiments)
            # -1 (très négatif) → 100, +1 (très positif) → 0
            sentiment_risk = max(0, min(100, (1 - avg_sentiment) * 50))
        else:
            avg_sentiment = 0
            sentiment_risk = 50

        # Proportion d'articles négatifs (0-100)
        neg_ratio_score = min(100, (negative_count / max(total, 1)) * 150)

        # Volume ajusté (plus d'articles = plus de signal)
        volume_score = min(100, total * 3)

        # Bonus supply-chain (articles mentionnant la chaîne d'appro)
        supply_chain_ratio = supply_chain_hits / max(total, 1)
        supply_chain_bonus = supply_chain_ratio * 20

        # Score composite RSS
        risk_indicator = round(
            sentiment_risk * 0.40 +
            neg_ratio_score * 0.25 +
            volume_score * 0.15 +
            supply_chain_bonus * 0.20,
            1
        )
        risk_indicator = max(0, min(100, risk_indicator))

        # Format compatible avec GDELT _calculate_news_metrics()
        metrics = {
            'avg_tone': round(-avg_sentiment * 5, 2),  # Convertir en échelle GDELT-like
            'sentiment_score': round(50 - (avg_sentiment * 25), 1),
            'country_distribution': {},  # RSS n'a pas cette info directement
            'source_distribution': dict(
                sorted(source_counts.items(), key=lambda x: x[1], reverse=True)[:5]
            ),
            'risk_indicator': risk_indicator,
            'article_count': total,
            'negative_count': negative_count,
            'supply_chain_mentions': supply_chain_hits,
            'timespan_days': days,
        }

        return {
            'material': material_code,
            'total_articles': total,
            'articles': [],  # Pas de détail article pour économiser la mémoire
            'metrics': metrics,
            'timeframe': {
                'days': days,
                'start': (datetime.now() - timedelta(days=days)).isoformat(),
                'end': datetime.now().isoformat(),
            },
            'data_source': 'RSS_INTERNAL',
        }

    def get_all_materials_signals(
        self, days: int = 30
    ) -> Dict[str, Optional[Dict[str, Any]]]:
        """Calcule les signaux RSS pour tous les matériaux connus."""
        results = {}
        for material_code in MATERIAL_RSS_KEYWORDS:
            results[material_code] = self.get_material_rss_signal(material_code, days)
        return results
