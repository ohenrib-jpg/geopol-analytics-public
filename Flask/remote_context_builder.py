"""
remote_context_builder.py
Construit le corpus de données complet depuis les bases SQLite locales
pour alimenter les IA distantes (GPT-4, Claude, etc.)
Sans dépendance FAISS (contournement du RAG non fonctionnel).
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Chemins des bases de données
import os
_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_INSTANCE = os.path.join(_BASE, 'instance')
DB_RSS      = os.path.join(_INSTANCE, 'rss_analyzer.db')
DB_GEOPOL   = os.path.join(_INSTANCE, 'geopol.db')


def _safe_query(db_path: str, sql: str, params: tuple = ()) -> list:
    """Exécute une requête SQLite en lecture seule, retourne [] en cas d'erreur."""
    try:
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        logger.warning(f"[CTX] DB query failed ({db_path}): {e}")
        return []


class RemoteContextBuilder:
    """
    Assemble un contexte multi-source riche pour les IA distantes.
    Collecte : articles RSS, thèmes, sentiments sociaux, marchés, entités géo.
    """

    def __init__(self, db_manager=None, days: int = 7):
        self.db_manager = db_manager
        self.days = days
        self.cutoff = (datetime.now() - timedelta(days=days)).isoformat()

    # ── 1. Articles RSS ───────────────────────────────────────────────────────

    def _get_articles(self, max_articles: int = 50, query_filter: str = '') -> list:
        """Retourne les articles les plus marquants (triés par |sentiment_score|)."""
        like = f'%{query_filter}%' if query_filter else '%'
        rows = _safe_query(DB_RSS, """
            SELECT title, content, pub_date, feed_url,
                   sentiment_score, sentiment_type, detailed_sentiment
            FROM articles
            WHERE pub_date >= ? AND (title LIKE ? OR content LIKE ?)
            ORDER BY ABS(COALESCE(sentiment_score, 0)) DESC
            LIMIT ?
        """, (self.cutoff, like, like, max_articles))

        articles = []
        for r in rows:
            content = (r.get('content') or '')[:800].strip()
            articles.append({
                'title':     r.get('title', ''),
                'date':      str(r.get('pub_date') or '')[:10],
                'source':    r.get('feed_url', ''),
                'sentiment': r.get('sentiment_type', 'neutral'),
                'score':     round(r.get('sentiment_score') or 0.0, 3),
                'content':   content,
            })
        return articles

    # ── 2. Thèmes dominants ───────────────────────────────────────────────────

    def _get_themes(self) -> list:
        rows = _safe_query(DB_RSS, """
            SELECT name, keywords, article_count, avg_sentiment
            FROM themes
            ORDER BY article_count DESC
            LIMIT 12
        """)
        return [{'name': r.get('name',''), 'articles': r.get('article_count',0),
                 'avg_sentiment': round(r.get('avg_sentiment') or 0.0, 3),
                 'keywords': r.get('keywords','')} for r in rows]

    # ── 3. Sentiment social (Facteur Z) ───────────────────────────────────────

    def _get_social_signal(self) -> dict:
        dist = _safe_query(DB_RSS, """
            SELECT
                COUNT(CASE WHEN sentiment_type='positive' THEN 1 END) as pos,
                COUNT(CASE WHEN sentiment_type='neutral_positive' THEN 1 END) as npos,
                COUNT(CASE WHEN sentiment_type='neutral_negative' OR sentiment_type='neutral' THEN 1 END) as nneg,
                COUNT(CASE WHEN sentiment_type='negative' THEN 1 END) as neg,
                COUNT(*) as total
            FROM social_posts WHERE pub_date >= ?
        """, (self.cutoff,))

        fz = _safe_query(DB_RSS, """
            SELECT factor_z, interpretation, rss_count, social_count, timestamp
            FROM comparison_history
            ORDER BY timestamp DESC LIMIT 1
        """)

        d = dist[0] if dist else {}
        total = d.get('total', 0) or 1
        fz_row = fz[0] if fz else {}
        return {
            'total_posts': d.get('total', 0),
            'positive_pct':  round((d.get('pos',0)/total)*100, 1),
            'neutrepos_pct': round((d.get('npos',0)/total)*100, 1),
            'neutreneg_pct': round((d.get('nneg',0)/total)*100, 1),
            'negative_pct':  round((d.get('neg',0)/total)*100, 1),
            'facteur_z':     round(fz_row.get('factor_z') or 0.0, 3),
            'fz_interpretation': fz_row.get('interpretation', 'N/A'),
            'rss_corpus':    fz_row.get('rss_count', 0),
            'social_corpus': fz_row.get('social_count', 0),
        }

    # ── 4. Données marchés ────────────────────────────────────────────────────

    def _get_markets(self) -> dict:
        indices = _safe_query(DB_GEOPOL, """
            SELECT name, value, change_pct, currency, updated_at
            FROM market_indices ORDER BY updated_at DESC LIMIT 12
        """)
        commodities = _safe_query(DB_GEOPOL, """
            SELECT name, value, change_pct, unit, updated_at
            FROM commodities ORDER BY updated_at DESC LIMIT 8
        """)
        return {
            'indices':     [{'name': r.get('name',''), 'value': r.get('value'),
                             'change': r.get('change_pct'), 'currency': r.get('currency','')} for r in indices],
            'commodities': [{'name': r.get('name',''), 'value': r.get('value'),
                             'change': r.get('change_pct'), 'unit': r.get('unit','')} for r in commodities],
        }

    # ── 5. Entités géopolitiques mentionnées ──────────────────────────────────

    def _get_geo_entities(self) -> list:
        rows = _safe_query(DB_RSS, """
            SELECT entity_name, entity_type, mention_count, avg_sentiment
            FROM geopolitical_entities
            WHERE last_seen >= ?
            ORDER BY mention_count DESC LIMIT 20
        """, (self.cutoff,))
        return [{'name': r.get('entity_name',''), 'type': r.get('entity_type',''),
                 'mentions': r.get('mention_count',0), 'sentiment': round(r.get('avg_sentiment') or 0.0, 2)}
                for r in rows]

    # ── 6. Analyse technique (Phase 3 — trendlines, fibonacci, S/R) ─────────

    def _get_technical_analysis(self) -> dict:
        """Récupère le résumé technique pré-calculé depuis Redis (ta:summary)."""
        try:
            from Flask.utils.redis_cache import redis_get
            summary = redis_get('ta:summary')
            if not summary or not isinstance(summary, dict):
                return {'assets': {}, 'count': 0}
            return summary
        except Exception as e:
            logger.warning(f"[CTX] Technical analysis Redis error: {e}")
            return {'assets': {}, 'count': 0}

    # ── 7. Précédents causaux (Pattern Engine concordance) ───────────────────

    def _get_pattern_concordance(self) -> dict:
        """Récupère la concordance Pattern Engine depuis Redis."""
        try:
            from Flask.utils.redis_cache import redis_get
            conc = redis_get('pattern:concordance:latest')
            if not conc or not isinstance(conc, dict):
                return {}
            if not conc.get('injection_ready'):
                return {}
            return conc
        except Exception as e:
            logger.warning(f"[CTX] Pattern concordance Redis error: {e}")
            return {}

    # ── Assemblage final ──────────────────────────────────────────────────────

    def build(self, query_filter: str = '', max_articles: int = 50) -> Dict[str, Any]:
        """Assemble tout le corpus. Retourne un dict structuré."""
        articles   = self._get_articles(max_articles, query_filter)
        themes     = self._get_themes()
        social     = self._get_social_signal()
        markets    = self._get_markets()
        entities   = self._get_geo_entities()
        technical  = self._get_technical_analysis()
        patterns   = self._get_pattern_concordance()

        logger.info(f"[CTX] Corpus: {len(articles)} articles, {len(themes)} thèmes, "
                    f"Fz={social.get('facteur_z','?')}, {len(entities)} entités, "
                    f"{technical.get('count', 0)} signaux tech., "
                    f"patterns={'oui' if patterns else 'non'}")

        return {
            'generated_at': datetime.now().isoformat(),
            'period_days':  self.days,
            'articles':     articles,
            'themes':       themes,
            'social':       social,
            'markets':      markets,
            'geo_entities': entities,
            'technical':    technical,
            'pattern_concordance': patterns,
        }

    def format_for_prompt(self, corpus: Dict[str, Any]) -> str:
        """
        Sérialise le corpus en texte structuré pour injection dans le prompt LLM.
        Optimisé pour la compréhension LLM (pas JSON brut).
        """
        lines = []

        lines.append(f"═══ CORPUS DE DONNÉES GEOPOL — {corpus['period_days']} DERNIERS JOURS ═══")
        lines.append(f"Généré le : {corpus['generated_at'][:19]}\n")

        # Signal social
        s = corpus.get('social', {})
        if s.get('total_posts', 0) > 0:
            lines.append("── SIGNAL SOCIAL (Veille Réseaux) ──")
            lines.append(f"  Posts analysés : {s['total_posts']}")
            lines.append(f"  Sentiment : {s['positive_pct']}% positif | {s['neutrepos_pct']}% neutre+ | "
                         f"{s['neutreneg_pct']}% neutre− | {s['negative_pct']}% négatif")
            lines.append(f"  Facteur Z (dissonance RSS↔Social) : {s['facteur_z']} — {s['fz_interpretation']}")
            lines.append(f"  Corpus comparé : {s['rss_corpus']} articles RSS vs {s['social_corpus']} posts sociaux\n")

        # Thèmes dominants
        themes = corpus.get('themes', [])
        if themes:
            lines.append("── THÈMES DOMINANTS ──")
            for t in themes:
                lines.append(f"  • {t['name']} ({t['articles']} articles, sentiment moy. {t['avg_sentiment']}) — mots-clés: {t['keywords'][:80]}")
            lines.append("")

        # Entités géopolitiques
        entities = corpus.get('geo_entities', [])
        if entities:
            lines.append("── ENTITÉS GÉOPOLITIQUES (par fréquence) ──")
            for e in entities[:12]:
                lines.append(f"  • {e['name']} [{e['type']}] — {e['mentions']} mentions, sentiment {e['sentiment']}")
            lines.append("")

        # Marchés
        markets = corpus.get('markets', {})
        indices = markets.get('indices', [])
        commodities = markets.get('commodities', [])
        if indices or commodities:
            lines.append("── MARCHÉS FINANCIERS ──")
            for idx in indices:
                chg = f"{idx['change']:+.2f}%" if idx.get('change') is not None else "N/A"
                lines.append(f"  • {idx['name']} : {idx['value']} {idx.get('currency','')} ({chg})")
            for c in commodities:
                chg = f"{c['change']:+.2f}%" if c.get('change') is not None else "N/A"
                lines.append(f"  • {c['name']} : {c['value']} {c.get('unit','')} ({chg})")
            lines.append("")

        # Analyse technique (Phase 3)
        technical = corpus.get('technical', {})
        assets = technical.get('assets', {})
        if assets:
            lines.append("── ANALYSE TECHNIQUE (Trendlines · Fibonacci · S/R) ──")
            lines.append(f"  Calculé le : {technical.get('computed_at', 'N/A')[:19]}")
            for sym, data in assets.items():
                name = data.get('name', sym)
                score = data.get('score', 0)
                severity = data.get('severity', 'info')
                # Tendance non mesurable ou silence (aucune ligne de tendance) : dit comme tel, jamais « Latéral » par défaut
                trend = data.get('trend_label') or {'silent': 'Tendance : silence (aucune ligne)',
                                                    'not_measurable': 'Tendance non mesurable'}.get(
                    data.get('trend_status'), 'Tendance inconnue')
                fib = data.get('fib_current', 'N/A')
                triangle = data.get('triangle')

                line = f"  • {name} ({sym}) — Score: {score}/100 ({severity}) | {trend}"
                if fib:
                    line += f" | Fib: {fib}"
                if triangle:
                    line += f" | {triangle}"
                lines.append(line)

                # Support/Résistance
                sr_s = data.get('sr_support')
                sr_r = data.get('sr_resistance')
                if sr_s or sr_r:
                    sr_parts = []
                    if sr_s:
                        sr_parts.append(f"S={sr_s['price']:,.0f} ({sr_s['distance_pct']:+.1f}%)")
                    if sr_r:
                        sr_parts.append(f"R={sr_r['price']:,.0f} ({sr_r['distance_pct']:+.1f}%)")
                    lines.append(f"    S/R: {' | '.join(sr_parts)}")

                # Volume
                vol_5 = data.get('volume_avg_5', 0)
                vol_20 = data.get('volume_avg_20', 0)
                vol_ratio = data.get('volume_ratio', 0)
                vol_trend = data.get('volume_trend', '')
                if vol_5 > 0:
                    lines.append(f"    Vol: {vol_5/1e6:.1f}M/j (5j) vs {vol_20/1e6:.1f}M/j (20j) — ratio {vol_ratio}x — {vol_trend}")

                # Narratif interprétatif (Phase 4)
                narrative = data.get('narrative', '')
                if narrative:
                    lines.append(f"    📊 {narrative}")

                # Signaux clés (max 3)
                signals = data.get('signals', [])
                if signals:
                    for sig in signals[:3]:
                        lines.append(f"    → {sig}")
            lines.append("")

        # Précédents causaux (Pattern Engine)
        patterns = corpus.get('pattern_concordance', {})
        if patterns and patterns.get('matches'):
            lines.append("── PRÉCÉDENTS CAUSAUX (Pattern Engine) ──")
            lines.append(f"  Risque actuel : {patterns.get('current_risk_level', 'N/A')}")
            for m in patterns['matches'][:3]:
                ptype = m.get('pattern_type', '?')
                score = m.get('concordance_score', 0)
                chains = m.get('chain_count', 0)
                avg_out = m.get('avg_outcome', {})
                spy = avg_out.get('spy_change', '?')
                vix = avg_out.get('vix_change', '?')
                gold = avg_out.get('gold_change', '?')
                horizon = m.get('avg_horizon', '?')
                lines.append(
                    f"  • {ptype} (concordance {score:.0%}, {chains} chaînes validées, horizon ~{horizon}j)"
                )
                lines.append(
                    f"    Outcome historique moyen : S&P {spy}% | VIX {vix} | Or {gold}%"
                )
            lines.append("")

        # Articles (corpus principal)
        articles = corpus.get('articles', [])
        if articles:
            lines.append(f"── ARTICLES ({len(articles)} — triés par impact sentiment) ──")
            for i, a in enumerate(articles, 1):
                sentiment_flag = {'positive': '▲', 'negative': '▼', 'neutral_positive': '△',
                                  'neutral_negative': '▽'}.get(a['sentiment'], '─')
                lines.append(f"\n[{i:02d}] {sentiment_flag} {a['title']}")
                lines.append(f"     Date: {a['date']} | Sentiment: {a['sentiment']} ({a['score']:+.3f})")
                if a['content']:
                    lines.append(f"     {a['content']}")

        return "\n".join(lines)
