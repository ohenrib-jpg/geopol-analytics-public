import feedparser
import logging
import requests
import sys
import io
import time
from datetime import datetime
from typing import List, Dict, Any
from database import DatabaseManager
from theme_analyzer import ThemeAnalyzer
from article_dates import resolve_pub_date
try:
    from Flask import rss_health            # état de santé par flux (voir rss_health.py)
except ImportError:                          # lancé comme module à plat
    import rss_health

# Fix Windows console encoding for Unicode characters
# Note: We set error handlers instead of rewrapping to avoid I/O conflicts
if sys.platform == 'win32':
    try:
        sys.stdout.errors = 'replace'
        sys.stderr.errors = 'replace'
    except Exception:
        pass


try:
    from celery.exceptions import SoftTimeLimitExceeded
except ImportError:                       # hors de Celery (scripts, tests sans Celery)
    class SoftTimeLimitExceeded(Exception):
        """Signal de la limite souple de Celery (substitut hors de Celery)."""

logger = logging.getLogger(__name__)

# Résumé commun (décision de l'auteur du 29/11/2026, addendum 125) : un résumé que portent, dans un même relevé du flux,
# au moins trois articles de titres différents n'est pas le leur ; il reste absent (chaîne vide, comme un article que
# son flux publie sans résumé). Relevé du 29/11/2026 : NBC Washington, Chicago et Miami donnaient à tous leurs articles le
# résumé d'un seul (la météo, un Grand Prix), qui les typait et les situait (« Detained UMD student… » : Nouvelle-Zélande).
# Des articles de même titre (le même article repris) gardent leur résumé.
SHARED_SUMMARY_MIN_TITLES = 3


def _summary_key(text: str) -> str:
    import re
    return ' '.join(re.sub(r'<[^>]+>', ' ', text or '').split())


def shared_summaries(articles: List[Dict[str, Any]]) -> set:
    """Résumés (forme comparée) que portent au moins SHARED_SUMMARY_MIN_TITLES titres différents du relevé."""
    titles: Dict[str, set] = {}
    for a in articles:
        key = _summary_key(a.get('content'))
        if key:
            titles.setdefault(key, set()).add(' '.join((a.get('title') or '').split()).lower())
    return {k for k, t in titles.items() if len(t) >= SHARED_SUMMARY_MIN_TITLES}


class RSSManager:
    def __init__(self, db_manager: DatabaseManager, sentiment_analyzer=None, theme_analyzer=None):
        self.db_manager = db_manager
        self.sentiment_analyzer = sentiment_analyzer
        # Utiliser le theme_analyzer injecté, ou créer une instance locale si non fourni
        self.theme_analyzer = theme_analyzer if theme_analyzer else ThemeAnalyzer(db_manager)
        # Message simple sans caractères spéciaux
        init_message = f"[RSS] RSSManager initialise avec analyseur: {type(sentiment_analyzer).__name__ if sentiment_analyzer else 'Aucun'}"
        print(init_message)

    def analyze_article_sentiment(self, title: str, content: str) -> Dict[str, Any]:
        """Analyse le sentiment avec RoBERTa si disponible, sinon neutral."""
        if self.sentiment_analyzer:
            try:
                result = self.sentiment_analyzer.analyze_sentiment_with_score(f"{title} {content}")
                return result
            except SoftTimeLimitExceeded:
                raise               # voir save_article : 187 « Erreur RoBERTa: SoftTimeLimitExceeded() » en 30 jours (A18)
            except Exception as e:
                logger.warning(f"[RSS] Erreur RoBERTa: {e}")

        # Pas de SentimentAnalyzer injecté → neutral (sera ré-analysé par slow-worker)
        return {'type': 'neutral', 'score': 0.0, 'confidence': 0.0, 'model': 'deferred'}

    def save_article(self, article_data: Dict[str, Any], feed_url: str) -> int:
        """Sauvegarde un article avec analyse de sentiment"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            link = article_data.get('link', '')

            # Vérifier l'existence AVANT d'analyser le sentiment (évite RoBERTa inutile sur doublons)
            if link:
                cursor.execute("SELECT id FROM articles WHERE link = ? LIMIT 1", (link,))
                existing = cursor.fetchone()
                if existing:
                    conn.close()
                    return None  # Doublon — pas de sentiment ni thème à re-analyser

            # Nouvel article — analyser le sentiment
            sentiment_result = self.analyze_article_sentiment(
                article_data.get('title', ''),
                article_data.get('content', '')
            )

            # Insérer l'article
            cursor.execute("""
                INSERT OR IGNORE INTO articles
                (title, content, link, pub_date, feed_url,
                 sentiment_score, sentiment_type, detailed_sentiment,
                 sentiment_confidence, analysis_model, roberta_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                article_data.get('title'),
                article_data.get('content'),
                link,
                article_data.get('pub_date'),
                feed_url,
                # Pas de valeur de repli (lot 8, 20/12/2026 ; avant : score 0, confiance 0,5, modèle « traditional »
                # si la clé manquait). L'analyseur rend toujours ces clés ; une clé absente reste absente (NULL).
                sentiment_result.get('score'),
                sentiment_result.get('type'),
                sentiment_result.get('type'),  # detailed_sentiment
                sentiment_result.get('confidence'),
                sentiment_result.get('model'),
                sentiment_result.get('score')  # roberta_score : le score, quel que soit le modèle (76 lecteurs, laissé)
            ))

            article_id = cursor.lastrowid
            conn.commit()

            if cursor.rowcount == 0:
                # Lien inséré par un autre passage entre la vérification ci-dessus et l'insertion (ON CONFLICT DO
                # NOTHING). Journal du serveur (A18, 17/12/2026) : 89 759 « Nouvel article (ID: None) » en 30 jours
                # étaient ces doublons écartés.
                print(f"[INFO] Lien déjà enregistré par un autre passage, article ignoré : {(link or '')[:160]}")
                return None
            print(f"[INFO] Nouvel article (ID: {article_id}) modele: {sentiment_result.get('model')}")
            return article_id

        except SoftTimeLimitExceeded:
            conn.rollback()
            raise                   # signal de la limite souple : il arrête le passage (update_feeds), pas l'article seul
        except Exception as e:
            print(f"[ERROR] Erreur sauvegarde article: {e}")
            conn.rollback()
            return None
        finally:
            conn.close()
    
    # Collecte par paquets (audit fonctionnel du 17/12/2026, lot 2) : chaque paquet est téléchargé, traité et consigné
    # avant le suivant. Le relevé A15 du 16/12 : 24 passages sur 24 tués à 1 800 s ; les flux étaient tous téléchargés
    # d'abord, puis traités dans le même ordre à chaque passage, si bien que ceux de la fin de la liste risquaient de
    # n'être jamais lus.
    FEED_CHUNK = 64

    def update_feeds(self, feed_urls: List[str], force: bool = False, budget_s: float = None,
                     chunk_size: int = None, clock=time.monotonic, deadline_s: float = None) -> Dict[str, Any]:
        """Met à jour les flux RSS.

        Les flux sont téléchargés en parallèle (une source morte ne retient plus les autres) puis traités un à
        un. Ce qui s'est passé pour chaque flux est consigné (rss_health) : un flux en échec est mis en
        quarantaine, puis passé en inactif s'il échoue depuis longtemps ; les flux en quarantaine sont sautés
        jusqu'à leur prochain essai (`force=True` interroge tout, quel que soit l'état).

        Ordre et budget : les flux interrogés le moins récemment passent d'abord (jamais interrogés en tête) ; ils sont
        traités par paquets de `chunk_size`. Avec `budget_s`, aucun paquet ne commence une fois ce temps écoulé : le
        passage s'arrête proprement, l'état des flux traités est enregistré, et les flux reportés passeront en tête au
        passage suivant (`deferred` dans le résultat).

        Échéance (`deadline_s`, audit fonctionnel du 20/12/2026, lot 5) : aucun article n'est plus traité une fois ce
        temps écoulé, même au milieu d'un paquet. Le journal du 19/12 montre un seul paquet traité en 1 534 à 1 674 s :
        le budget, contrôlé entre deux paquets seulement, ne bornait pas le passage, tué 10 fois sur 12 à 1 800 s.
        Un flux interrompu n'est pas consigné (il repasse en tête, ses articles déjà enregistrés sont reconnus comme
        doublons) ; les flux non traités sont reportés. La limite souple de Celery (`SoftTimeLimitExceeded`), si elle
        tombe malgré tout, arrête aussi le passage proprement au lieu d'être avalée article par article.
        """
        results = {'total_articles': 0, 'new_articles': 0, 'errors': [], 'skipped': 0, 'failed': 0,
                   'auto_disabled': [], 'quarantined': [], 'due': 0, 'processed': 0, 'deferred': 0}
        started = clock()
        chunk_size = max(1, int(chunk_size or self.FEED_CHUNK))
        now = rss_health.utc_now()
        states = rss_health.load_states(self.db_manager)
        try:
            feeds_by_url = {f['url']: f for f in self.db_manager.get_rss_feeds()}
        except Exception as e:
            logger.warning(f"[RSS] liste des flux illisible pour le suivi de santé : {e}")
            feeds_by_url = {}

        due = []
        for feed_url in feed_urls:
            state = states.get(feed_url)
            feed = feeds_by_url.get(feed_url)
            if state and state.get('status') == rss_health.STATUS_DISABLED and feed and feed.get('enabled'):
                states[feed_url] = state = rss_health.new_state()      # réactivé à la main : on repart de zéro
            if not force and state and not rss_health.is_due(state, now):
                results['skipped'] += 1
                continue
            due.append(feed_url)

        due.sort(key=lambda url: self._last_attempt_key(states.get(url)))
        results['due'] = len(due)

        def past_deadline():
            return deadline_s is not None and clock() - started >= deadline_s

        stopped = None                  # raison d'un arrêt au milieu d'un paquet
        for start in range(0, len(due), chunk_size):
            if budget_s is not None and clock() - started >= budget_s:
                break
            chunk = due[start:start + chunk_size]
            t0 = clock()
            fetched = rss_health.fetch_many(chunk)
            t1 = clock()
            for feed_url in chunk:
                if past_deadline():
                    stopped = 'échéance'
                    break
                result = fetched[feed_url]
                new_count = 0
                try:
                    if result.ok:
                        articles = self._articles_from_entries(result.entries, feed_url)
                        results['total_articles'] += len(articles)
                        for article in articles:
                            if past_deadline():
                                stopped = 'échéance'
                                break
                            article_id = self.process_article(article, feed_url)      # Passer feed_url
                            if article_id > 0:
                                results['new_articles'] += 1
                                new_count += 1
                    else:
                        results['failed'] += 1
                        error_msg = f"Erreur flux {feed_url}: {result.outcome}" + (f" ({result.error})" if result.error else "")
                        logger.warning(error_msg)
                        results['errors'].append(error_msg)
                except SoftTimeLimitExceeded:
                    stopped = 'limite souple'
                if stopped:
                    break                   # flux interrompu : non consigné, il repasse en tête
                self._record_feed_health(feed_url, states.get(feed_url), result, new_count, now,
                                         feeds_by_url.get(feed_url), results)
                results['processed'] += 1
            logger.info("[RSS] paquet de %d flux : téléchargement %.0f s, traitement %.0f s (%d/%d flux traités)%s",
                        len(chunk), t1 - t0, clock() - t1, results['processed'], len(due),
                        f" ; arrêt au milieu du paquet ({stopped})" if stopped else '')
            if stopped:
                break
        results['deferred'] = len(due) - results['processed']
        results['stopped'] = stopped

        logger.info("[RSS] %d flux dus, %d traités, %d reportés au passage suivant ; %d en échec, %d sautés (quarantaine), "
                    "%d désactivés automatiquement ; %.0f s", len(due), results['processed'], results['deferred'],
                    results['failed'], results['skipped'], len(results['auto_disabled']), clock() - started)
        return results

    @staticmethod
    def _last_attempt_key(state):
        """Clé de tri : jamais interrogé d'abord, puis du plus ancien essai au plus récent."""
        when = rss_health._dt((state or {}).get('last_attempt_at'))
        if when is None:
            return (0, 0.0)
        try:
            return (1, when.timestamp())
        except (OverflowError, OSError, ValueError):
            return (0, 0.0)

    def _record_feed_health(self, feed_url, state, result, new_count, now, feed, results) -> None:
        """Consigne le passage et applique la suite (quarantaine, inactif). Ne doit jamais faire échouer la collecte."""
        try:
            new_state, events = rss_health.apply_outcome(state or rss_health.new_state(), result, new_count, now)
            rss_health.save_state(self.db_manager, feed_url, new_state)
            if 'quarantined' in events:
                results['quarantined'].append(feed_url)
                logger.warning(f"[RSS] Flux mis en quarantaine ({new_state['last_error']}) : {feed_url}")
            if 'recovered' in events:
                logger.info(f"[RSS] Flux de nouveau joignable : {feed_url}")
            if 'auto_disabled' in events:
                results['auto_disabled'].append(feed_url)
                if feed and feed.get('id') is not None:
                    self.db_manager.update_rss_feed(feed['id'], enabled=False)
                logger.warning(f"[RSS] Flux passé en inactif automatiquement ({new_state['disabled_reason']}) : {feed_url}")
        except Exception as e:
            logger.warning(f"[RSS] suivi de santé non enregistré pour {feed_url} : {e}")

    def parse_feed(self, feed_url: str) -> List[Dict[str, Any]]:
        """Parse un flux RSS et retourne les articles (liste vide si le flux est injoignable)."""
        result = rss_health.fetch_feed(feed_url)
        if not result.ok:
            logger.error(f"Erreur parsing flux {feed_url}: {result.outcome} {result.error or ''}")
            return []
        return self._articles_from_entries(result.entries, feed_url)

    def _articles_from_entries(self, entries, feed_url: str) -> List[Dict[str, Any]]:
        articles = []
        fixed = {}
        for entry in entries:
            # Date de publication : règle unique (voir article_dates.py) — date du flux si elle
            # est plausible, sinon heure d'ingestion ; la raison est comptée pour le journal.
            pub_date, fix = resolve_pub_date(entry)
            if fix:
                fixed[fix] = fixed.get(fix, 0) + 1
            articles.append({
                'title': getattr(entry, 'title', ''),
                'content': getattr(entry, 'summary', '') or getattr(entry, 'content', [{'value': ''}])[0].get('value', ''),
                'link': getattr(entry, 'link', ''),
                'pub_date': pub_date
            })

        # « missing » est banal (flux sans date) ; « future », « invalid » et « misparsed » désignent un flux fautif
        if fixed.get('future') or fixed.get('invalid') or fixed.get('misparsed'):
            logger.warning("[RSS] Dates incohérentes corrigées dans %s : %s", feed_url, fixed)
        shared = shared_summaries(articles)
        if shared:
            dropped = 0
            for a in articles:
                if _summary_key(a.get('content')) in shared:
                    a['content'] = ''                      # pas le résumé de cet article (addendum 125)
                    dropped += 1
            logger.warning("[RSS] %d résumé(s) commun(s) à des articles de titres différents écarté(s) (%d articles) : "
                           "%s", len(shared), dropped, feed_url)
        return articles

    def process_article(self, article_data: Dict[str, Any], feed_url: str) -> int:
        """Traite un article individuel"""
        try:
            article_data['feed_url'] = feed_url
            article_id = self.save_article(article_data, feed_url)

            if article_id:
                # Analyser les themes
                theme_scores = self.theme_analyzer.analyze_article(
                    article_data.get('content', ''),
                    article_data.get('title', '')
                )

                if theme_scores:
                    self.theme_analyzer.save_theme_analysis(article_id, theme_scores)

                # Calculer et stocker le global_score
                global_score = self._compute_global_score(article_id, theme_scores, feed_url)
                if global_score > 0:
                    try:
                        conn = self.db_manager.get_connection()
                        conn.execute(
                            "UPDATE articles SET global_score = ? WHERE id = ?",
                            (global_score, article_id)
                        )
                        conn.commit()
                        conn.close()
                    except Exception as e:
                        logger.debug(f"[RSS] global_score update: {e}")

                return article_id
            return 0

        except SoftTimeLimitExceeded:
            raise                   # voir save_article
        except Exception as e:
            logger.error(f"Erreur traitement article: {e}")
            return 0

    def _compute_global_score(self, article_id: int, theme_scores: Dict[str, float], feed_url: str) -> float:
        """
        Score global composite :
          global = theme_relevance * 0.5 + sentiment_intensity * 0.3 + source_credibility * 0.2

        - theme_relevance  : max des scores thematiques (0-1)
        - sentiment_intensity : abs(sentiment_score) — un article tres positif ou negatif est plus pertinent
        - source_credibility : depuis rss_sources.credibility (defaut 0.7)
        """
        # Theme relevance = meilleur score thematique
        theme_relevance = max(theme_scores.values()) if theme_scores else 0.0

        # Sentiment intensity
        sentiment_intensity = 0.5
        try:
            conn = self.db_manager.get_connection()
            row = conn.execute(
                "SELECT sentiment_score FROM articles WHERE id = ?", (article_id,)
            ).fetchone()
            if row and row[0] is not None:
                sentiment_intensity = min(abs(row[0]), 1.0)
            conn.close()
        except Exception:
            pass

        # Source credibility
        source_credibility = self._get_source_credibility(feed_url)

        global_score = round(
            theme_relevance * 0.5 + sentiment_intensity * 0.3 + source_credibility * 0.2,
            4
        )
        return global_score

    def _get_source_credibility(self, feed_url: str) -> float:
        """Retourne la credibilite de la source (depuis rss_sources ou defaut 0.7)."""
        try:
            conn = self.db_manager.get_connection()
            row = conn.execute(
                "SELECT credibility FROM rss_sources WHERE url = ?", (feed_url,)
            ).fetchone()
            conn.close()
            if row and row[0] is not None:
                return row[0]
        except Exception:
            pass
        return 0.7
