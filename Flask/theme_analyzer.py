# Flask/theme_analyzer.py - VERSION NORMALISÉE (PostgreSQL, keywords pondérés)

import re
import logging
from typing import List, Dict, Any, Tuple

logger = logging.getLogger(__name__)


class ThemeAnalyzer:
    """
    Analyse thématique des articles avec keywords pondérés.
    Lit depuis theme_keywords_weighted (normalisé) avec fallback JSON.
    """

    def __init__(self, db_manager):
        self.db_manager = db_manager
        self.themes_cache = None
        self._patterns_cache = None

    def _get_themes_with_keywords(self) -> Dict[str, Dict[str, Any]]:
        """Charge les thèmes avec keywords pondérés (cache en mémoire).

        Un chargement vide n'est PAS mis en cache : si la base est momentanément
        indisponible au premier appel, un {} mémorisé rendait l'étiquetage muet
        jusqu'au redémarrage du processus (aucun article n'était plus classé).
        """
        if not self.themes_cache:
            themes = self.db_manager.get_themes_weighted()
            if not themes:
                logger.warning("[THEMES] Aucun theme charge depuis la base : "
                               "etiquetage impossible (nouvel essai au prochain appel)")
                return {}
            self.themes_cache = themes
            self._patterns_cache = None
            logger.info(f"[THEMES] {len(self.themes_cache)} theme(s) charges en cache")
        return self.themes_cache

    def _get_patterns(self) -> Dict[str, List[Tuple[str, Any, float]]]:
        """Mots-clés précompilés par thème : {theme_id: [(mot, regex, poids)]}.

        Le cache de `re` ne garde que 512 motifs ; avec plusieurs centaines de
        mots-clés la compilation était refaite pour chaque article.
        """
        themes = self._get_themes_with_keywords()
        if self._patterns_cache is None:
            self._patterns_cache = {
                theme_id: [
                    (kw['word'].lower(),
                     re.compile(r'\b' + re.escape(kw['word'].lower()) + r'\b'),
                     kw.get('weight', 1.0))
                    for kw in info['keywords']
                ]
                for theme_id, info in themes.items() if info['keywords']
            }
        return self._patterns_cache

    def clear_cache(self):
        """Vide le cache des thèmes (utile après modification)."""
        self.themes_cache = None
        self._patterns_cache = None
        logger.info("[THEMES] Cache vide")

    def analyze_article(self, article_text: str, article_title: str = "") -> Dict[str, float]:
        """
        Analyse un article et retourne les thèmes détectés avec score de confiance.

        Scoring pondéré :
        - Chaque keyword a un poids (weight) entre 0.0 et 5.0
        - Un match de keyword pondéré à 2.0 compte double vs un keyword à 1.0
        - Formule : (weighted_score / max_possible_score + keyword_ratio) / 2
        """
        if not article_text and not article_title:
            return {}

        full_text = f"{article_title} {article_text}".lower()
        patterns = self._get_patterns()
        results = {}

        for theme_id, keywords in patterns.items():
            weighted_score = 0.0
            matches_found = 0

            for word, regex, weight in keywords:
                # Pré-filtre : la regex exige la sous-chaîne littérale, inutile de
                # la lancer quand elle est absente (cas de loin le plus fréquent)
                if word not in full_text:
                    continue
                occurrences = len(regex.findall(full_text))

                if occurrences > 0:
                    matches_found += 1
                    # Score pondéré : occurrences plafonnées × poids du keyword
                    weighted_score += min(occurrences * 0.3, 1.0) * weight

            if weighted_score > 0:
                # Normalisation réaliste : 2 pts pondérés = max, 3 matches = max
                score_contribution = min(weighted_score / 2.0, 1.0)
                match_contribution = min(matches_found / 3.0, 1.0)
                # Pondérer le score plus que le nombre de matches
                confidence = min(score_contribution * 0.6 + match_contribution * 0.4, 1.0)

                results[theme_id] = round(confidence, 4)
                logger.debug(
                    f"Theme '{theme_id}': {matches_found}/{len(keywords)} kw, "
                    f"weighted={weighted_score:.2f}, conf={confidence:.3f}"
                )

        if results:
            logger.debug(f"[THEMES] {len(results)} theme(s) detecte(s)")
        return results

    def save_theme_analysis(self, article_id: int, theme_scores: Dict[str, float]):
        """Sauvegarde l'analyse des thèmes pour un article."""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        try:
            # Vérifier que l'article existe (PostgreSQL enforce FK constraint)
            cursor.execute("SELECT 1 FROM articles WHERE id = ?", (article_id,))
            if not cursor.fetchone():
                conn.close()
                return

            valid_ids = set(self._get_themes_with_keywords().keys())
            cursor.execute("DELETE FROM theme_analyses WHERE article_id = ?", (article_id,))

            saved = 0
            for theme_id, confidence in theme_scores.items():
                if theme_id not in valid_ids:
                    continue
                if confidence >= 0.15:
                    cursor.execute(
                        "INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, ?, ?)",
                        (article_id, theme_id, confidence)
                    )
                    saved += 1

            conn.commit()
            if saved:
                logger.debug(f"[THEMES] {saved} analyse(s) sauvegardee(s) pour article {article_id}")
        except Exception as e:
            logger.error(f"[THEMES] Erreur sauvegarde: {e}")
            conn.rollback()
        finally:
            conn.close()

    def tag_articles_batch(self, after_id: int, batch_size: int = 1000) -> Dict[str, int]:
        """Classe par thèmes un lot d'articles d'id > after_id (ordre croissant).

        Sert au rattrapage et à l'étiquetage incrémental (tâche Celery
        `tag_recent_articles_themes`) : un seul aller-retour base par lot et une
        insertion groupée, là où `save_theme_analysis` rouvre une connexion par
        article. Idempotent : les articles déjà classés sont ignorés.

        Returns:
            {'scanned': n, 'tagged': n, 'last_id': dernier id examiné}
            (+ 'error' si aucun thème n'a pu être chargé)
        """
        result = {'scanned': 0, 'tagged': 0, 'last_id': after_id}
        patterns = self._get_patterns()
        if not patterns:
            result['error'] = 'no_themes'
            return result

        conn = self.db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, title, content FROM articles WHERE id > ? ORDER BY id ASC LIMIT ?",
                (after_id, batch_size)
            )
            rows = cursor.fetchall()
            if not rows:
                return result

            ids = [r[0] for r in rows]
            placeholders = ','.join('?' for _ in ids)
            cursor.execute(
                f"SELECT DISTINCT article_id FROM theme_analyses WHERE article_id IN ({placeholders})",
                ids
            )
            already = {r[0] for r in cursor.fetchall()}

            to_insert = []
            tagged = 0
            for article_id, title, content in rows:
                if article_id in already:
                    continue
                scores = self.analyze_article(content or '', title or '')
                kept = [(article_id, tid, conf) for tid, conf in scores.items()
                        if tid in patterns and conf >= 0.15]
                if kept:
                    to_insert.extend(kept)
                    tagged += 1

            if to_insert:
                cursor.executemany(
                    "INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, ?, ?)",
                    to_insert
                )
            conn.commit()

            result.update(scanned=len(rows), tagged=tagged, last_id=ids[-1])
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def repair_misattributed_tags(self, since, dry_run: bool = True, chunk: int = 500) -> Dict[str, Any]:
        """Remet d'équerre les étiquettes posées sur de mauvais articles par le bug `lastrowid`.

        Entre l'arrivée du trigger RAG et le correctif, `save_theme_analysis` écrivait les thèmes
        d'un article récent sur l'article **ancien** dont l'id coïncidait avec celui de la file
        RAG : ses propres étiquettes étaient effacées et remplacées par celles d'un autre.

        Cibles : les articles ingérés *avant* `since` (`created_at`) qui portent des étiquettes
        écrites *depuis* `since`. Chacun est reclassé d'après son propre texte ; si l'ensemble de
        thèmes diffère de l'actuel, il est remplacé (supprimé sans remplacement si aucun thème
        ne correspond, ce que `reanalyze_themes_batch` ne fait pas). Idempotent : un article déjà
        correct n'est pas touché, y compris ceux réétiquetés légitimement après `since`.

        `dry_run=True` (défaut) compte sans rien écrire.
        Returns: {'candidates': n, 'wrong': n (étiquettes à remplacer), 'fixed': n, 'dry_run': bool}
        """
        result = {'candidates': 0, 'wrong': 0, 'fixed': 0, 'dry_run': bool(dry_run)}
        patterns = self._get_patterns()
        if not patterns:
            result['error'] = 'no_themes'
            return result

        conn = self.db_manager.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT ta.article_id FROM theme_analyses ta "
                "JOIN articles a ON a.id = ta.article_id "
                "WHERE ta.created_at >= ? AND a.created_at < ? ORDER BY ta.article_id",
                (since, since))
            candidates = [r[0] for r in cursor.fetchall()]
            result['candidates'] = len(candidates)

            for start in range(0, len(candidates), chunk):
                ids = candidates[start:start + chunk]
                marks = ','.join('?' for _ in ids)
                cursor.execute(f"SELECT id, title, content FROM articles WHERE id IN ({marks})", ids)
                articles = cursor.fetchall()
                cursor.execute(f"SELECT article_id, theme_id FROM theme_analyses WHERE article_id IN ({marks})", ids)
                current: Dict[int, set] = {}
                for article_id, theme_id in cursor.fetchall():
                    current.setdefault(article_id, set()).add(theme_id)

                replace_ids, inserts = [], []
                for article_id, title, content in articles:
                    scores = self.analyze_article(content or '', title or '')
                    kept = {tid: conf for tid, conf in scores.items() if tid in patterns and conf >= 0.15}
                    if set(kept) != current.get(article_id, set()):
                        replace_ids.append(article_id)
                        inserts.extend((article_id, tid, conf) for tid, conf in kept.items())
                result['wrong'] += len(replace_ids)

                if replace_ids and not dry_run:
                    rmarks = ','.join('?' for _ in replace_ids)
                    cursor.execute(f"DELETE FROM theme_analyses WHERE article_id IN ({rmarks})", replace_ids)
                    if inserts:
                        cursor.executemany(
                            "INSERT INTO theme_analyses (article_id, theme_id, confidence) VALUES (?, ?, ?)", inserts)
                    conn.commit()
                    result['fixed'] += len(replace_ids)
            return result
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def reanalyze_all_articles(self, batch_size: int = 200):
        """Re-analyse tous les articles avec les thèmes actuels (par batch)."""
        self.clear_cache()
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM articles")
            total = cursor.fetchone()[0]
            logger.info(f"[THEMES] Re-analyse de {total} articles...")

            offset = 0
            analyzed = 0
            while offset < total:
                cursor.execute(
                    "SELECT id, title, content FROM articles ORDER BY id LIMIT ? OFFSET ?",
                    (batch_size, offset)
                )
                rows = cursor.fetchall()
                if not rows:
                    break
                for row in rows:
                    scores = self.analyze_article(row[2] or '', row[1] or '')
                    if scores:
                        self.save_theme_analysis(row[0], scores)
                        analyzed += 1
                offset += batch_size

            logger.info(f"[THEMES] Re-analyse terminee: {analyzed}/{total} articles avec themes")
        except Exception as e:
            logger.error(f"[THEMES] Erreur re-analyse: {e}")
        finally:
            conn.close()

    def get_articles_by_theme(self, theme_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Recupere les articles pour un theme donne."""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.id, a.title, a.content, a.link, a.pub_date, a.sentiment_type, ta.confidence
            FROM articles a
            JOIN theme_analyses ta ON a.id = ta.article_id
            WHERE ta.theme_id = ? AND ta.confidence >= 0.15
            ORDER BY ta.confidence DESC, a.pub_date DESC
            LIMIT ?
        """, (theme_id, limit))
        articles = []
        for row in cursor.fetchall():
            articles.append({
                'id': row[0], 'title': row[1], 'content': row[2],
                'link': row[3], 'pub_date': row[4], 'sentiment': row[5],
                'confidence': row[6]
            })
        conn.close()
        return articles

    def get_theme_statistics(self) -> Dict[str, int]:
        """Retourne le nombre d'articles par theme."""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT theme_id, COUNT(DISTINCT article_id) as count
            FROM theme_analyses WHERE confidence >= 0.15
            GROUP BY theme_id
        """)
        stats = {row[0]: row[1] for row in cursor.fetchall()}
        conn.close()
        return stats
