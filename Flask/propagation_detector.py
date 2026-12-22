"""
Système de Détection de Propagation OSoME
Détecte et trace la propagation de narratives à travers les réseaux sociaux

Algorithmes:
- Hashing de contenu (SimHash)
- Détection de similarité
- Traçage de chaînes de propagation
- Calcul de métriques (vitesse, viralité, hop distance)
"""

import hashlib
import os
import re
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from collections import defaultdict
import json

logger = logging.getLogger(__name__)


# ── Réglages par variables d'environnement (audit OSoME, A7 : seuils documentés et réglables) ──────────────────────
# Lus au chargement du module, donc identiques sur la classe (page web) et sur les instances (workers) d'un même
# environnement ; un changement exige le redémarrage des services. Une valeur invalide est ignorée (défaut conservé).

def _env_float(name: str, default: float, lo: float = 0.0, hi: float = 1.0) -> float:
    raw = os.environ.get(name)
    if raw in (None, ''):
        return default
    try:
        value = float(raw)
        if lo <= value <= hi:
            return value
    except ValueError:
        pass
    logger.warning("[OSOME] %s=%r ignoré (attendu : nombre entre %s et %s) ; défaut %s conservé", name, raw, lo, hi, default)
    return default


def _env_int(name: str, default: int, lo: int = 1, hi: int = 1_000_000) -> int:
    raw = os.environ.get(name)
    if raw in (None, ''):
        return default
    try:
        value = int(raw)
        if lo <= value <= hi:
            return value
    except ValueError:
        pass
    logger.warning("[OSOME] %s=%r ignoré (attendu : entier entre %s et %s) ; défaut %s conservé", name, raw, lo, hi, default)
    return default


def _env_choice(name: str, default: str, choices: Tuple[str, ...]) -> str:
    raw = (os.environ.get(name) or '').strip().lower()
    if not raw:
        return default
    if raw in choices:
        return raw
    logger.warning("[OSOME] %s=%r ignoré (attendu : %s) ; défaut %s conservé", name, raw, ' ou '.join(choices), default)
    return default


class PropagationDetector:
    """
    Détecteur de propagation de contenu
    Identifie et trace la diffusion de narratives
    """

    def __init__(self, db_manager):
        self.db_manager = db_manager

        # Configuration
        self.SIMILARITY_THRESHOLD = 0.55  # Abaissé (était 0.7) — compensé par le bonus entités
        self.MIN_CONTENT_LENGTH = 50      # Longueur min pour analyse

        self.TIME_WINDOW_HOURS = 72   # Valeur par défaut (rétrocompatibilité)

    def normalize_text(self, text: str) -> str:
        """
        Normalise le texte pour comparaison

        Étapes:
        1. Minuscules
        2. Suppression ponctuation excessive
        3. Normalisation espaces
        4. Suppression stopwords basiques
        """
        if not text:
            return ""

        # Minuscules
        text = text.lower()

        # Supprimer URLs
        text = re.sub(r'http\S+|www.\S+', '', text)

        # Supprimer mentions/hashtags (garder le contenu)
        text = re.sub(r'[@#]\w+', '', text)

        # Normaliser ponctuation
        text = re.sub(r'[^\w\s]', ' ', text)

        # Normaliser espaces
        text = re.sub(r'\s+', ' ', text).strip()

        return text

    def generate_content_hash(self, text: str) -> str:
        """
        Génère un hash du contenu normalisé

        Utilise MD5 pour vitesse (pas besoin de crypto sécurité)
        """
        normalized = self.normalize_text(text)

        if len(normalized) < self.MIN_CONTENT_LENGTH:
            # Texte trop court, utiliser hash du texte original
            # pour éviter les erreurs NOT NULL
            normalized = text or "empty_content"

        # MD5 hash
        return hashlib.md5(normalized.encode('utf-8')).hexdigest()

    _GEO_ENTITIES = {
        # Pays courants
        'ukraine', 'russie', 'russia', 'france', 'chine', 'china', 'états-unis', 'usa', 'etats-unis',
        'allemagne', 'germany', 'israel', 'palestine', 'iran', 'syrie', 'syria', 'turquie', 'turkey',
        'taïwan', 'taiwan', 'corée', 'korea', 'inde', 'india', 'pakistan', 'afghanistan', 'irak', 'iraq',
        'sahel', 'afrique', 'europe', 'asie', 'otan', 'nato', 'onu', 'un', 'ue', 'eu',
        # Acteurs
        'biden', 'trump', 'macron', 'poutine', 'putin', 'xi', 'zelensky', 'netanyahu',
        # Concepts géopo
        'sanction', 'sanctions', 'diplomatie', 'diplomacy', 'conflit', 'conflict', 'guerre', 'war',
        'traité', 'treaty', 'alliance', 'nucléaire', 'nuclear', 'énergie', 'energy',
        'migration', 'immigration', 'économie', 'economy', 'inflation',
    }

    def _extract_entities(self, text: str) -> set:
        """
        Extraction légère d'entités nommées sans dépendance spaCy.
        Stratégie : noms propres (mot capitalisé ≥ 4 chars) + termes géopolitiques clés.
        """
        if not text:
            return set()

        # 1. Noms propres simples : mots capitalisés, longueur ≥ 4, pas en début de phrase
        #    On supprime d'abord les URLs et mentions
        clean = re.sub(r'http\S+|www\.\S+|[@#]\w+', '', text)
        # Noms propres hors début de phrase : précédés d'un espace et commençant par majuscule
        proper = set(re.findall(r'(?<=\s)[A-ZÁÉÈÊÀÔÙÛÎÏÇŒÆ][a-záéèêàôùûîïçœæA-ZÁÉÈÊÀÔÙÛÎÏÇŒÆ]{3,}', clean))

        # 2. Entités géopolitiques clés (pays, organisations, concepts)
        GEO_ENTITIES = self._GEO_ENTITIES
        if self.ENTITY_MATCH == 'word':
            return proper | self._geo_entities_by_word(text)
        text_lower = text.lower()
        found_geo = {ent for ent in GEO_ENTITIES if ent in text_lower}

        return proper | found_geo

    # Sigles courts : en minuscules ce sont des mots ordinaires (« un », « eu » du verbe avoir, « ue »), on exige donc les majuscules
    _AMBIGUOUS_ACRONYMS = {'un', 'eu', 'ue'}
    _geo_word_regex = None
    _acronym_regex = re.compile(r'(?<!\w)(?:UN|EU|UE)(?!\w)')

    def _geo_entities_by_word(self, text: str) -> set:
        """Entités géopolitiques en MOTS ENTIERS (mode OSOME_ENTITY_MATCH=word)."""
        cls = type(self)
        if cls._geo_word_regex is None:
            names = sorted((e for e in self._GEO_ENTITIES if e not in self._AMBIGUOUS_ACRONYMS), key=len, reverse=True)
            cls._geo_word_regex = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(n) for n in names) + r')(?!\w)')
        found = set(cls._geo_word_regex.findall(text.lower()))
        found |= {m.lower() for m in self._acronym_regex.findall(text)}
        return found

    def calculate_similarity(self, text1: str, text2: str) -> float:
        """
        Calcule la similarité entre deux textes.
        Combine Jaccard sur les mots (70%) + overlap d'entités nommées (30%).
        """
        norm1 = self.normalize_text(text1)
        norm2 = self.normalize_text(text2)

        if not norm1 or not norm2:
            return 0.0

        words1 = set(norm1.split())
        words2 = set(norm2.split())

        if not words1 or not words2:
            return 0.0

        # Score Jaccard (mots)
        intersection = len(words1 & words2)
        union = len(words1 | words2)
        jaccard = intersection / union if union > 0 else 0.0
        if jaccard < self.MIN_LEXICAL_OVERLAP:
            return 0.0                                  # OSOME_MIN_LEXICAL : sans assez de mots communs, pas de lien

        # Score overlap entités
        entities1 = self._extract_entities(text1)
        entities2 = self._extract_entities(text2)
        if entities1 and entities2:
            ent_inter = len(entities1 & entities2)
            ent_union = len(entities1 | entities2)
            entity_score = ent_inter / ent_union if ent_union > 0 else 0.0
        else:
            entity_score = 0.0

        # Score combiné (pondération 70/30)
        combined = self.SIMILARITY_WORD_WEIGHT * jaccard + self.SIMILARITY_ENTITY_WEIGHT * entity_score

        return round(combined, 4)

    # ── Seuils de similarite par niveau de propagation ──────────────────
    # Cross-platform : seuil bas (posts multilingues, formulations variees) — OSOME_THRESHOLD_CROSS
    THRESHOLD_CROSS_PLATFORM = _env_float('OSOME_THRESHOLD_CROSS', 0.30)
    # Intra-platform, contenu different : seuil standard (meme langue) — OSOME_THRESHOLD_INTRA
    THRESHOLD_INTRA_DIFFERENT = _env_float('OSOME_THRESHOLD_INTRA', 0.50)
    # Nombre maximal de posts antérieurs comparés à chaque post (affiché tel quel dans la page OSoME)
    # Fenêtres temporelles (heures) par type de source : les think tanks / médias institutionnels
    # diffusent sur des cycles plus longs. Constante de classe : la page OSoME l'affiche telle quelle.
    TIME_WINDOW_BY_SOURCE = {
        'thinktank':       168,   # 7 jours
        'media':           120,   # 5 jours
        'rss_institutional': 168,
        'reddit':           72,   # 3 jours (défaut originel)
        'mastodon':         48,
        'youtube':          96,   # 4 jours
        'default':          72
    }
    # Poids de la similarité lexicale (mots communs) et des entités nommées (somme = 1)
    SIMILARITY_WORD_WEIGHT = 0.7
    SIMILARITY_ENTITY_WEIGHT = 0.3
    # Recherche des candidats (audit OSoME, C15) — OSOME_CANDIDATE_MODE :
    #   'window' (défaut) : tous les posts de la fenêtre temporelle de la source, comparés en mémoire (candidate_index.py), avec le
    #              même score et les mêmes seuils. Simulation en production du 5 octobre 2026 : 18 % des posts trouvent une origine
    #              (400 posts), contre 1 % avec le plafond, sans en perdre aucune et à moindre coût par post ;
    #   'recent' : les MAX_CANDIDATES posts antérieurs les plus récents (autres plateformes d'abord, puis par date, SANS tenir
    #              compte de l'engagement ni des thèmes) : méthode d'origine, qui ne remonte que de 2 à 3 h au rythme actuel
    #              (~190 posts/h). Retour arrière : OSOME_CANDIDATE_MODE=recent.
    CANDIDATE_MODES = ('recent', 'window')
    CANDIDATE_MODE = _env_choice('OSOME_CANDIDATE_MODE', 'window', CANDIDATE_MODES)
    # Qualité de la similarité (audit OSoME, A7). Mesuré sur les réseaux de production du 4 octobre : 85 % des liens affichés ont une
    # confiance faible (< 0,50), souvent sans aucun mot en commun, et 23 % d'entre eux ne partagent que « un », « eu » ou « ue »,
    # trouvés comme SOUS-CHAÎNES (dans « jeune », « neutral », « queue »…). Les deux réglages ci-dessous, inactifs par défaut
    # (comportement d'origine), permettent de les corriger après simulation (tâche compare_candidate_modes) :
    #   OSOME_ENTITY_MATCH = 'substring' (origine) | 'word' : entités géopolitiques en mots entiers ; « UN », « EU », « UE » seulement
    #                        en majuscules (le « un » minuscule est un article) ;
    #   OSOME_MIN_LEXICAL  = part minimale de mots communs (Jaccard, 0 à 1) pour qu'une paire soit retenue ; 0 : aucune exigence.
    ENTITY_MATCHES = ('substring', 'word')
    ENTITY_MATCH = _env_choice('OSOME_ENTITY_MATCH', 'substring', ENTITY_MATCHES)
    MIN_LEXICAL_OVERLAP = _env_float('OSOME_MIN_LEXICAL', 0.0)
    MAX_CANDIDATES = _env_int('OSOME_MAX_CANDIDATES', 500)          # mode 'recent' seulement
    # Intra-platform, meme thread : filtre (conversation, pas propagation)
    # → pas de seuil, on l'exclut directement
    # Types de source dont `_is_same_thread` examine les identifiants (l'index n'appelle la fonction que pour eux)
    THREAD_FILTERED_TYPES = ('youtube', 'mastodon')

    def _is_same_thread(self, post_id: str, candidate_id: str,
                        post_source_type: str, candidate_source_type: str) -> bool:
        """Detecte si deux posts appartiennent au meme thread/conversation.
        YouTube : meme video ID (yt_{videoId}_{commentId})
        Mastodon/Bluesky : meme racine de thread
        Telegram : meme channel + reponse
        """
        if post_source_type != candidate_source_type:
            return False  # cross-platform = jamais meme thread

        # YouTube : video ID = 2e segment apres 'yt_'
        if post_source_type == 'youtube':
            vid1 = self._extract_yt_video_id(post_id)
            vid2 = self._extract_yt_video_id(candidate_id)
            if vid1 and vid2 and vid1 == vid2:
                return True

        # Mastodon : meme racine (format masto_{instance}_{id})
        if post_source_type == 'mastodon':
            # Si meme auteur sur meme instance → probable thread
            pass  # pas de detection fiable sans in_reply_to, on laisse passer

        return False

    @staticmethod
    def _extract_yt_video_id(post_id: str) -> str:
        """Extrait le video ID d'un post YouTube.
        Format : yt_{videoId}_{commentId} ou yt_{videoId}_{commentId}.{replyId}
        """
        if not post_id or not post_id.startswith('yt_'):
            return ''
        parts = post_id.split('_', 2)  # ['yt', videoId, commentId...]
        return parts[1] if len(parts) >= 2 else ''

    def new_candidate_index(self):
        """Index de candidats en mémoire (mode 'window'), à créer une fois par analyse ; None en mode 'recent'."""
        if self.CANDIDATE_MODE != 'window':
            return None
        try:
            from Flask.candidate_index import CandidateIndex, SqlLoader
        except ImportError:
            from candidate_index import CandidateIndex, SqlLoader
        return CandidateIndex(self, SqlLoader(self.db_manager))

    def find_similar_posts(self, post: Dict, cutoff_date: datetime = None, index=None) -> List[Tuple[Dict, float]]:
        """
        Trouve les posts similaires ANTERIEURS a un post donne.
        Filtre 3 niveaux (seuils : THRESHOLD_CROSS_PLATFORM, THRESHOLD_INTRA_DIFFERENT) :
        - Cross-platform : seuil bas (vraie propagation)
        - Intra-platform, contenu different : seuil haut (propagation organique)
        - Intra-platform, meme thread : FILTRE (conversation, pas propagation)

        Avec `index` (mode 'window'), la recherche porte sur toute la fenêtre temporelle, en mémoire.

        Returns:
            Liste de (post_similaire, score_similarite)
        """
        if index is not None:
            return index.find(post, cutoff_date)
        conn = None
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            post_source_type = post.get('source_type', '')

            # Date du post
            post_date = post.get('pub_date')
            if isinstance(post_date, str):
                post_date = datetime.fromisoformat(post_date)

            # Fenetre temporelle RELATIVE AU POST (pas a now())
            # Bug fix: datetime.now() - 72h donnait un cutoff APRES post_date
            # quand le pipeline etait en retard, rendant la requete impossible.
            if cutoff_date is None:
                hours = self.TIME_WINDOW_BY_SOURCE.get(post_source_type,
                            self.TIME_WINDOW_BY_SOURCE['default'])
                cutoff_date = post_date - timedelta(hours=hours) if post_date else datetime.now() - timedelta(hours=hours)

            # Priorite cross-platform : chercher d'abord sur les AUTRES plateformes
            # puis completer avec intra-platform si besoin
            cursor.execute("""
                SELECT id, title, content, pub_date, source, source_type, author, sentiment_score
                FROM social_posts
                WHERE pub_date >= %s
                AND pub_date < %s
                AND id != %s
                ORDER BY
                    CASE WHEN source_type != %s THEN 0 ELSE 1 END,
                    pub_date DESC
                LIMIT %s
            """, (cutoff_date, post_date, post.get('id'), post_source_type, self.MAX_CANDIDATES))

            similar_posts = []
            post_content = f"{post.get('title', '')} {post.get('content', '')}"
            post_id = post.get('id', '')

            for row in cursor.fetchall():
                candidate = {
                    'id': row[0],
                    'title': row[1],
                    'content': row[2],
                    'pub_date': row[3],
                    'source': row[4],
                    'source_type': row[5],
                    'author': row[6],
                    'sentiment_score': row[7]      # sans lui, « sentiment_shift » valait le sentiment du nœud (origine à 0)
                }

                candidate_source_type = candidate.get('source_type', '')
                is_cross = (candidate_source_type != post_source_type)

                # Niveau 3 : meme thread intra-platform → SKIP
                if not is_cross and self._is_same_thread(
                        post_id, candidate['id'],
                        post_source_type, candidate_source_type):
                    continue

                candidate_content = f"{candidate.get('title', '')} {candidate.get('content', '')}"
                similarity = self.calculate_similarity(post_content, candidate_content)

                # Niveau 1 : cross-platform → seuil bas
                if is_cross:
                    if similarity >= self.THRESHOLD_CROSS_PLATFORM:
                        similar_posts.append((candidate, similarity))
                # Niveau 2 : intra-platform, contenu different → seuil haut
                else:
                    if similarity >= self.THRESHOLD_INTRA_DIFFERENT:
                        similar_posts.append((candidate, similarity))

            conn.close()
            conn = None

            # Trier : cross-platform d'abord, puis par similarite
            similar_posts.sort(key=lambda x: (
                0 if x[0].get('source_type') != post_source_type else 1,
                -x[1]
            ))

            if similar_posts:
                best = similar_posts[0]
                level = 'CROSS' if best[0].get('source_type') != post_source_type else 'INTRA'
                logger.debug("[FILTER] Post %s: %d matchs (%s best=%.2f %s→%s)",
                             post_id[:30], len(similar_posts), level, best[1],
                             post_source_type, best[0].get('source_type'))

            return similar_posts

        except Exception as e:
            if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                raise                           # la limite de temps de Celery ne doit pas être avalée
            logger.error(f"Erreur find_similar_posts: {e}")
            return []
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    def calculate_propagation_metrics(self, origin_post: Dict, propagated_post: Dict,
                                     hop_distance: int = 0) -> Dict[str, Any]:
        """
        Calcule les métriques de propagation entre deux posts

        Métriques:
        - Vitesse de propagation (heures)
        - Coefficient de viralité
        - Shift de sentiment
        - Score d'engagement
        """
        try:
            # Timestamps
            origin_time = origin_post.get('pub_date')
            prop_time = propagated_post.get('pub_date')

            if isinstance(origin_time, str):
                origin_time = datetime.fromisoformat(origin_time)
            if isinstance(prop_time, str):
                prop_time = datetime.fromisoformat(prop_time)

            # Vitesse (heures)
            time_diff = (prop_time - origin_time).total_seconds() / 3600
            propagation_speed = time_diff

            # Engagement (si disponible)
            origin_eng = self._extract_engagement(origin_post)
            prop_eng = self._extract_engagement(propagated_post)

            engagement_score = prop_eng

            # Viralité (engagement / temps)
            virality = prop_eng / max(time_diff, 1.0) if time_diff > 0 else 0

            # Shift de sentiment
            # Un sentiment absent (NULL) compte pour 0 : sans cela, `None - float` faisait échouer tout le calcul
            origin_sent = origin_post.get('sentiment_score') or 0.0
            prop_sent = propagated_post.get('sentiment_score') or 0.0
            sentiment_shift = prop_sent - origin_sent

            return {
                'hop_distance': hop_distance,
                'propagation_speed_hours': round(propagation_speed, 2),
                'engagement_score': engagement_score,
                'virality_coefficient': round(virality, 4),
                'sentiment_shift': round(sentiment_shift, 3),
                'time_delta_hours': round(time_diff, 2)
            }

        except Exception as e:
            logger.error(f"Erreur calcul métriques: {e}")
            return {
                'hop_distance': hop_distance,
                'propagation_speed_hours': 0,
                'engagement_score': 0,
                'virality_coefficient': 0,
                'sentiment_shift': 0
            }

    def _extract_engagement(self, post: Dict) -> int:
        """Extrait le score d'engagement total d'un post"""
        try:
            engagement = post.get('engagement', {})

            if isinstance(engagement, str):
                engagement = json.loads(engagement)

            # Calculer score total
            score = 0
            score += engagement.get('likes', 0)
            score += engagement.get('upvotes', 0)
            score += engagement.get('retweets', 0) * 2  # Poids plus élevé
            score += engagement.get('replies', 0)
            score += engagement.get('comments', 0)
            score += engagement.get('shares', 0) * 2

            return score

        except Exception as e:
            logger.debug(f"Erreur extraction engagement: {e}")
            return 0

    def _get_existing_hop(self, post_id) -> int:
        """
        Retourne le hop_distance déjà enregistré pour un post dans social_propagation.
        Retourne 0 si le post est une origine (pas de parent connu).
        Utilisé pour construire des cascades multi-hop sans recalculer la similarité.
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT hop_distance FROM social_propagation
                WHERE node_post_id = %s
                ORDER BY hop_distance ASC LIMIT 1
            """, (post_id,))
            row = cursor.fetchone()
            conn.close()
            return int(row[0]) if row else 0
        except Exception:
            return 0

    def _load_rss_themes(self) -> Dict[str, List[str]]:
        """
        Charge les thèmes actifs et leurs mots-clés depuis la DB.
        Retourne {nom_theme: [kw1, kw2, ...]} pour matching rapide.
        """
        themes = {}
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT name, keywords FROM themes WHERE active = 1 LIMIT 20")
            for row in cursor.fetchall():
                name, kw_raw = row[0], row[1]
                if isinstance(kw_raw, str):
                    try:
                        kws = json.loads(kw_raw)
                    except Exception:
                        kws = [k.strip() for k in kw_raw.split(',') if k.strip()]
                elif isinstance(kw_raw, list):
                    kws = kw_raw
                else:
                    kws = []
                themes[name] = [k.lower() for k in kws if k]
            conn.close()
        except Exception as e:
            logger.warning('[PropagationDetector] _load_rss_themes: %s', e)
        return themes

    def _match_themes(self, text: str, themes: Dict[str, List[str]]) -> List[str]:
        """Retourne la liste des thèmes dont au moins 1 mot-clé est présent dans text."""
        text_lower = text.lower()
        return [name for name, kws in themes.items() if any(kw in text_lower for kw in kws)]

    def detect_propagation_chain(self, post: Dict,
                                 rss_themes: Optional[Dict[str, List[str]]] = None,
                                 index=None
                                 ) -> Optional[Dict[str, Any]]:
        """
        Détecte si un post fait partie d'une chaîne de propagation.
        Calcule le hop_distance réel en consultant social_propagation (multi-hop).
        Injecte les thèmes RSS matchés dans les métadonnées.

        Returns:
            Données de propagation si détectée, None sinon
        """
        try:
            # Chercher posts similaires antérieurs
            similar = self.find_similar_posts(post, index=index)

            if not similar:
                return None

            # Prendre le plus similaire comme origine directe
            origin_post, similarity = similar[0]

            # ── Multi-hop : hop réel = hop de l'origine + 1 (max 4) ──────────
            origin_hop = self._get_existing_hop(origin_post['id'])
            hop_distance = min(origin_hop + 1, 4)

            # Calculer métriques
            metrics = self.calculate_propagation_metrics(
                origin_post, post, hop_distance=hop_distance
            )

            # Générer hash de contenu
            content_hash = self.generate_content_hash(post.get('content', ''))

            # ── Thèmes RSS matchés ────────────────────────────────────────────
            post_text = f"{post.get('title', '')} {post.get('content', '')}"
            matched_themes = self._match_themes(post_text, rss_themes or {})

            # Créer entrée de propagation
            propagation_data = {
                'origin_post_id':    origin_post['id'],
                'origin_source':     origin_post['source_type'],
                'origin_timestamp':  origin_post['pub_date'],
                'origin_author':     origin_post.get('author'),

                'node_post_id':   post['id'],
                'node_source':    post['source_type'],
                'node_timestamp': post['pub_date'],
                'node_author':    post.get('author'),

                'content_hash':   content_hash,
                'similarity_score': similarity,
                'rss_themes':     matched_themes,   # thèmes RSS matchés

                **metrics
            }

            logger.info(
                "[OK] Propagation hop=%d: %s → %s (sim=%.2f, thèmes=%s)",
                hop_distance, origin_post['id'], post['id'],
                similarity, matched_themes or 'aucun'
            )

            return propagation_data

        except Exception as e:
            if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                raise
            logger.error(f"Erreur detect_propagation_chain: {e}")
            return None

    def save_propagation(self, propagation_data: Dict) -> bool:
        """
        Sauvegarde une propagation détectée dans la base de données
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Générer ID unique
            prop_id = f"prop_{propagation_data['origin_post_id']}_{propagation_data['node_post_id']}"

            # Upsert compatible PostgreSQL + SQLite (via PgCursor._translate)
            cursor.execute("""
                INSERT INTO social_propagation
                (propagation_id, origin_post_id, origin_source, origin_timestamp,
                 node_post_id, node_source, node_timestamp, node_author,
                 hop_distance, propagation_speed_hours,
                 engagement_score, virality_coefficient, sentiment_shift,
                 confidence)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (propagation_id) DO UPDATE SET
                    engagement_score = EXCLUDED.engagement_score,
                    virality_coefficient = EXCLUDED.virality_coefficient,
                    sentiment_shift = EXCLUDED.sentiment_shift,
                    confidence = EXCLUDED.confidence
            """, (
                prop_id,
                propagation_data['origin_post_id'],
                propagation_data['origin_source'],
                propagation_data['origin_timestamp'],
                propagation_data['node_post_id'],
                propagation_data['node_source'],
                propagation_data['node_timestamp'],
                propagation_data.get('node_author'),
                propagation_data.get('hop_distance', 1),
                propagation_data.get('propagation_speed_hours', 0),
                propagation_data.get('engagement_score', 0),
                propagation_data.get('virality_coefficient', 0),
                propagation_data.get('sentiment_shift', 0),
                propagation_data.get('similarity_score', 0.7)  # confidence = similarity_score
            ))

            conn.commit()
            conn.close()

            logger.debug(f"💾 Propagation sauvegardée: {prop_id}")
            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde propagation: {e}")
            return False

    def analyze_recent_posts(self, days: int = 7, batch_size: int = 500, max_seconds: float = 1500,
                             max_posts: Optional[int] = None, trigger: str = 'beat') -> Dict[str, Any]:
        """
        Analyse les posts insérés depuis le dernier passage (mode incrémental, par lots).

        Le suivi d'avancement porte sur la date d'**insertion** des posts (`created_at`), enregistré en
        base (voir Flask/osome_pipeline.py) : un post inséré après coup avec une date de publication
        ancienne est analysé comme les autres. Avant, le suivi était le `pub_date` du dernier post
        analysé : les posts récupérés après la panne de septembre n'étaient jamais analysés.

        `days` n'est conservé que pour la compatibilité des appels existants.
        Returns:
            Statistiques d'analyse (clés historiques + 'caught_up', 'backlog', 'status', 'seconds')
        """
        try:
            from Flask import osome_pipeline
        except ImportError:                                  # lancé comme module à plat
            import osome_pipeline

        legacy = None
        try:
            from Flask.utils.redis_cache import redis_conn as _rc
            _r = _rc()
            raw = _r.get('osome:watermark:last_analyzed') if _r else None
            if raw:
                legacy = osome_pipeline.to_dt(raw if isinstance(raw, str) else raw.decode())
        except Exception:
            legacy = None            # sans Redis : le curseur démarre sur les dernières 24 h

        try:
            summary = osome_pipeline.run_incremental(
                self, self.db_manager, batch_size=batch_size, max_seconds=max_seconds,
                max_posts=max_posts, trigger=trigger, legacy_watermark=legacy)
            return {
                'success': True,
                'posts_analyzed': summary['posts'],
                'propagations_detected': summary['detected'],
                'propagations_saved': summary['saved'],
                'period_days': days,
                'timestamp': datetime.now().isoformat(),
                'caught_up': summary['caught_up'], 'backlog': summary['backlog'],
                'status': summary['status'], 'seconds': summary['seconds'], 'errors': summary['errors'],
            }
        except Exception as e:
            if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
                raise
            logger.error(f"[ERROR] Erreur analyse de propagation: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}


def get_propagation_detector(db_manager):
    """Factory pour obtenir le détecteur"""
    return PropagationDetector(db_manager)


__all__ = ['PropagationDetector', 'get_propagation_detector']
