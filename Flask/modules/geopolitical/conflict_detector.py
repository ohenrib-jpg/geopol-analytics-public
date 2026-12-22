"""
Conflict Detector — Détection de conflits locaux à partir de la base RSS.

Pipeline :
  1. SQL : filtre articles avec mots-clés conflictuels + sentiment négatif
  2. SpaCy NER : extraction lieux (GPE/LOC), acteurs (ORG/PER), événements (EVENT)
  3. RoBERTa (déjà en DB) : score sentiment pour pondérer la gravité
  4. Groupe par localité → scoring composite
  5. Géocodage pays → coordonnées GeoJSON

Utilise GeopoliticalEntityExtractor (SpaCy) pour le NER.
"""

import sqlite3
import os
import logging
import re
from datetime import datetime, timedelta
from collections import defaultdict
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)

# --- Mots-clés conflictuels (français + anglais) ---
CONFLICT_KEYWORDS = [
    # Conflits armés
    'guerre', 'war', 'conflit', 'conflict', 'conflit armé', 'armed conflict',
    'invasion', 'bombardement', 'bombing', 'airstrike', 'frappe aérienne',
    'attaque', 'attack', 'offensive', 'military operation', 'opération militaire',
    'siège', 'siege', 'assaut', 'assault',
    # Frappes / frappes aériennes (ajouté 'frappe' singulier et composés)
    'frappe', 'strikes', 'strike', 'frappes', 'roquette', 'rocket',
    'tir', 'tirs', 'lancement', 'tueur', 'killing',
    # Violences
    'violence', 'violences', 'massacre', 'mass killing', 'atrocité', 'atrocity',
    'crime de guerre', 'war crime', 'nettoyage ethnique', 'ethnic cleansing',
    'génocide', 'genocide', 'crimes contre l\'humanité',
    # Morts / victimes
    'mort', 'morts', 'tué', 'tués', 'tuée', 'tuées', 'killed', 'dead', 'décès',
    'victimes', 'victims', 'blessé', 'blessés', 'wounded', 'casualties',
    'bilan', 'death toll', 'décimé',
    # Tensions
    'tension', 'tensions', 'crise', 'crisis', 'escalade', 'escalation',
    'confrontation', 'standoff', 'bras de fer',
    # Humanitaire
    'réfugiés', 'refugees', 'déplacés', 'internally displaced', 'exode',
    'crise humanitaire', 'humanitarian crisis', 'famine', 'sanctions',
    # Armements
    'missile', 'rocket', 'roquette', 'nucléaire', 'nuclear', 'arme chimique',
    'chemical weapon', 'arme biologique', 'biological weapon',
    'drone', 'artillerie', 'artillery', 'char', 'tank',
    # Terrorisme / insurgence
    'terrorisme', 'terrorism', 'attentat', 'terrorist attack', 'djihadiste',
    'jihadist', 'insurgé', 'insurgent', 'rebel', 'rebelle',
    'milice', 'militia', 'paramilitaire', 'résistance', 'hezbollah', 'hamas',
    # Négociations / résolution
    'cessez-le-feu', 'ceasefire', 'accord de paix', 'peace agreement',
    'médiation', 'mediation', 'sanctions', 'embargo', 'blockade', 'blocus',
    # Coup d'état / instabilité
    'coup d\'état', 'coup', 'putsch', 'junta', 'instabilité politique',
    'political instability', 'renversement', 'overthrow',
]

# Seuil de sentiment : inclut articles négatifs ET neutres (jusqu'à +0.3)
# Les articles sur des conflits peuvent avoir un score légèrement positif
# (ex: "accord de cessez-le-feu signé" → positif mais pertinent)
NEGATIVE_SENTIMENT_THRESHOLD = 0.3

# Nombre minimum d'articles par localité pour générer un signal
# Abaissé de 2 → 1 pour capturer les zones moins couvertes (ex : conflits locaux rares)
MIN_ARTICLES_THRESHOLD = 1

# --- Géocodage simple : pays → centre géographique ---
# Format : 'nom_pays' : (lat, lon)
COUNTRY_COORDS = {
    'ukraine': (49.0, 32.0),
    'russia': (55.75, 37.62),
    'russie': (55.75, 37.62),
    'israel': (31.0, 34.75),
    'israël': (31.0, 34.75),
    'palestine': (31.9, 35.2),
    'gaza': (31.5, 34.47),
    'syria': (35.0, 38.0),
    'syrie': (35.0, 38.0),
    'yemen': (15.5, 48.0),
    'yémen': (15.5, 48.0),
    'iran': (35.7, 51.4),
    'iraq': (33.3, 44.3),
    'libya': (32.9, 13.2),
    'libye': (32.9, 13.2),
    'afghanistan': (34.5, 69.2),
    'somalia': (5.0, 46.0),
    'somalie': (5.0, 46.0),
    'sudan': (15.6, 32.5),
    'soudan': (15.6, 32.5),
    'ethiopia': (9.0, 38.7),
    'éthiopie': (9.0, 38.7),
    'mali': (17.6, -4.0),
    'burkina faso': (12.4, -1.5),
    'niger': (17.6, 8.0),
    'nigeria': (9.1, 7.5),
    'drc': (-4.3, 23.6),
    'rdc': (-4.3, 23.6),
    'democratic republic of congo': (-4.3, 23.6),
    'république démocratique du congo': (-4.3, 23.6),
    'myanmar': (21.9, 96.0),
    'birmanie': (21.9, 96.0),
    'taiwan': (25.0, 121.5),
    'taïwan': (25.0, 121.5),
    'china': (39.9, 116.4),
    'chine': (39.9, 116.4),
    'north korea': (39.0, 125.7),
    'corée du nord': (39.0, 125.7),
    'south korea': (37.6, 127.0),
    'corée du sud': (37.6, 127.0),
    'tunisia': (36.8, 10.2),
    'tunisie': (36.8, 10.2),
    'algeria': (36.8, 3.0),
    'algérie': (36.8, 3.0),
    'morocco': (34.0, -6.8),
    'maroc': (34.0, -6.8),
    'lebanon': (33.9, 35.5),
    'liban': (33.9, 35.5),
    'jordan': (31.9, 35.9),
    'jordanie': (31.9, 35.9),
    'egypt': (30.0, 31.2),
    'egypte': (30.0, 31.2),
    'turkey': (39.9, 32.9),
    'turquie': (39.9, 32.9),
    'armenia': (40.2, 44.5),
    'arménie': (40.2, 44.5),
    'azerbaijan': (40.4, 49.9),
    'azerbaïdjan': (40.4, 49.9),
    'georgia': (41.7, 44.8),
    'géorgie': (41.7, 44.8),
    'belarus': (53.9, 27.6),
    'biélorussie': (53.9, 27.6),
    'moldova': (47.0, 28.9),
    'moldavie': (47.0, 28.9),
    'haiti': (18.5, -72.3),
    'haïti': (18.5, -72.3),
    'venezuela': (10.5, -66.9),
    'colombia': (4.7, -74.1),
    'colombie': (4.7, -74.1),
    'bosnia': (43.9, 17.7),
    'bosnie': (43.9, 17.7),
    'serbia': (44.8, 20.5),
    'serbie': (44.8, 20.5),
    'kosovo': (42.6, 21.1),
    'france': (48.86, 2.35),
    'germany': (52.52, 13.41),
    'allemagne': (52.52, 13.41),
    'united kingdom': (51.51, -0.13),
    'royaume-uni': (51.51, -0.13),
    'usa': (38.9, -77.0),
    'united states': (38.9, -77.0),
    'états-unis': (38.9, -77.0),
    'india': (28.6, 77.2),
    'inde': (28.6, 77.2),
    'pakistan': (33.7, 73.1),
    'brazil': (-15.8, -47.9),
    'brésil': (-15.8, -47.9),
    'mexico': (19.4, -99.1),
    'mexique': (19.4, -99.1),
    'dr congo': (-4.3, 23.6),
    'cameroon': (7.4, 12.3),
    'cameroun': (7.4, 12.3),
    'mozambique': (-25.9, 32.6),
    'mozambique': (-25.9, 32.6),
    'south africa': (-25.7, 28.2),
    'afrique du sud': (-25.7, 28.2),
    'vietnam': (21.0, 105.8),
    'philippines': (14.6, 121.0),
    'thailand': (13.8, 100.5),
    'thaïlande': (13.8, 100.5),
    'cuba': (23.1, -82.4),
    'sri lanka': (6.9, 79.9),
    # ── Pays Afrique subsaharienne ────────────────────────────────────────────
    'kenya': (-0.02, 37.9),
    'tanzania': (-6.4, 34.9), 'tanzanie': (-6.4, 34.9),
    'uganda': (1.4, 32.3), 'ouganda': (1.4, 32.3),
    'rwanda': (-1.9, 29.9),
    'burundi': (-3.4, 29.9),
    'zambia': (-13.1, 27.8), 'zambie': (-13.1, 27.8),
    'zimbabwe': (-20.0, 30.0),
    'angola': (-11.2, 17.9),
    'gabon': (-0.8, 11.6),
    'congo': (-4.3, 15.3),
    'chad': (15.5, 18.7), 'tchad': (15.5, 18.7),
    'central african republic': (6.6, 20.9),
    'centrafrique': (6.6, 20.9), 'rca': (6.6, 20.9),
    'south sudan': (4.9, 31.3), 'soudan du sud': (4.9, 31.3),
    'eritrea': (15.2, 39.8), 'érythrée': (15.2, 39.8),
    'djibouti': (11.8, 42.6),
    'senegal': (14.5, -14.5), 'sénégal': (14.5, -14.5),
    'guinea': (11.0, -10.5), 'guinée': (11.0, -10.5),
    'sierra leone': (8.5, -11.8),
    'liberia': (6.4, -9.4), 'libéria': (6.4, -9.4),
    'ivory coast': (7.5, -5.5), 'côte d\'ivoire': (7.5, -5.5),
    'ghana': (8.0, -1.2),
    'togo': (8.6, 0.8),
    'benin': (9.3, 2.3), 'bénin': (9.3, 2.3),
    'burkina': (12.4, -1.5),
    'mauritania': (18.1, -15.9), 'mauritanie': (18.1, -15.9),
    # ── Pays Asie ────────────────────────────────────────────────────────────
    'indonesia': (-0.8, 113.9), 'indonésie': (-0.8, 113.9),
    'malaysia': (4.2, 101.9), 'malaisie': (4.2, 101.9),
    'cambodia': (12.6, 104.9), 'cambodge': (12.6, 104.9),
    'laos': (17.9, 102.5),
    'bangladesh': (23.7, 90.4),
    'nepal': (28.4, 84.1), 'népal': (28.4, 84.1),
    'mongolia': (46.9, 103.8), 'mongolie': (46.9, 103.8),
    'uzbekistan': (41.4, 64.6), 'ouzbékistan': (41.4, 64.6),
    'kazakhstan': (48.0, 68.0),
    'kyrgyzstan': (41.2, 74.8), 'kirghizstan': (41.2, 74.8),
    'tajikistan': (38.9, 71.3), 'tadjikistan': (38.9, 71.3),
    'turkmenistan': (38.9, 59.6), 'turkménistan': (38.9, 59.6),
    # ── Pays Amérique Latine ─────────────────────────────────────────────────
    'ecuador': (-1.8, -78.2), 'équateur': (-1.8, -78.2),
    'peru': (-9.2, -75.0), 'pérou': (-9.2, -75.0),
    'bolivia': (-16.3, -63.6), 'bolivie': (-16.3, -63.6),
    'paraguay': (-23.4, -58.4),
    'uruguay': (-32.5, -55.8),
    'chile': (-35.7, -71.5), 'chili': (-35.7, -71.5),
    'el salvador': (13.8, -88.9),
    'honduras': (15.2, -86.2),
    'guatemala': (15.8, -90.2),
    'nicaragua': (12.9, -85.2),
    'panama': (8.5, -80.8),
    'argentina': (-34.6, -58.4), 'argentine': (-34.6, -58.4),
    # ── Villes géopolitiques clés ────────────────────────────────────────────
    'kyiv': (50.45, 30.52), 'kiev': (50.45, 30.52),
    'moscow': (55.75, 37.62), 'moscou': (55.75, 37.62),
    'baghdad': (33.34, 44.40), 'bagdad': (33.34, 44.40), 'bagdad': (33.34, 44.40),
    'damascus': (33.51, 36.29), 'damas': (33.51, 36.29),
    'tehran': (35.69, 51.39), 'téhéran': (35.69, 51.39),
    'kabul': (34.52, 69.18), 'kaboul': (34.52, 69.18),
    'beirut': (33.89, 35.50), 'beyrouth': (33.89, 35.50),
    'khartoum': (15.55, 32.53),
    'mogadishu': (2.05, 45.34), 'mogadiscio': (2.05, 45.34),
    'tripoli': (32.90, 13.18),
    'benghazi': (32.12, 20.07),
    "sana'a": (15.35, 44.21), 'sanaa': (15.35, 44.21), 'sana': (15.35, 44.21),
    'jerusalem': (31.78, 35.22), 'jérusalem': (31.78, 35.22),
    'ramallah': (31.90, 35.20),
    'nairobi': (-1.29, 36.82),
    'addis ababa': (9.03, 38.74), 'addis-abeba': (9.03, 38.74),
    'kigali': (-1.94, 30.06),
    'bujumbura': (-3.38, 29.36),
    'ndjamena': (12.11, 15.04), "n'djamena": (12.11, 15.04),
    'bangui': (4.36, 18.56),
    'juba': (4.86, 31.57),
    'asmara': (15.34, 38.93),
    'kharkiv': (49.99, 36.23),
    'mariupol': (47.10, 37.54),
    'bakhmut': (48.60, 38.00),
    'zaporizhzhia': (47.84, 35.14), 'zaporijjia': (47.84, 35.14),
    'beijing': (39.91, 116.38), 'pékin': (39.91, 116.38),
    'hong kong': (22.32, 114.17), 'hongkong': (22.32, 114.17),
    'pyongyang': (39.02, 125.75),
    # ── Régions géopolitiques ────────────────────────────────────────────────
    'donbass': (48.0, 37.8), 'donbas': (48.0, 37.8), 'donbass': (48.0, 37.8),
    'crimea': (45.3, 34.0), 'crimée': (45.3, 34.0),
    'sahel': (15.0, 0.0),
    'kashmir': (34.0, 76.0), 'cachemire': (34.0, 76.0),
    'xinjiang': (41.0, 88.0),
    'darfur': (13.0, 25.0), 'darfour': (13.0, 25.0),
    'tigray': (14.0, 38.0),
    'nagorno-karabakh': (40.1, 46.8), 'haut-karabakh': (40.1, 46.8),
    'idlib': (35.93, 36.63),
    'mosul': (36.34, 43.14), 'mossoul': (36.34, 43.14),
    'raqqa': (35.95, 39.00),
    'fallujah': (33.35, 43.78), 'falloujah': (33.35, 43.78),
    'west bank': (32.0, 35.3), 'cisjordanie': (32.0, 35.3),
    'sinai': (29.5, 34.0), 'sinaï': (29.5, 34.0),
    'gulf of aden': (12.5, 47.0), 'golfe d\'aden': (12.5, 47.0),
    'red sea': (20.0, 38.0), 'mer rouge': (20.0, 38.0),
    'strait of hormuz': (26.5, 56.5), 'détroit d\'ormuz': (26.5, 56.5),
    'south china sea': (15.0, 115.0), 'mer de chine méridionale': (15.0, 115.0),
    # ── Variantes NER fréquentes (articles, abréviations) ───────────────────
    'la france': (48.86, 2.35), 'de france': (48.86, 2.35),
    'la russie': (55.75, 37.62), 'russian': (55.75, 37.62),
    'la chine': (39.9, 116.4), "l'iran": (35.7, 51.4),
    'la turquie': (39.9, 32.9), 'la syrie': (35.0, 38.0),
    "l'ukraine": (49.0, 32.0), 'ukrainian': (49.0, 32.0),
    'israeli': (31.0, 34.75), 'iranian': (35.7, 51.4),
    'indian': (28.6, 77.2), 'chinese': (39.9, 116.4),
    'saudi arabia': (24.7, 46.7), 'arabie saoudite': (24.7, 46.7),
    'saudi': (24.7, 46.7),
    'north korean': (39.0, 125.7), 'south korean': (37.6, 127.0),
    "east china'": (39.9, 116.4),
    'taiwan strait': (24.5, 119.5), 'détroit de taïwan': (24.5, 119.5),
    'bab el-mandeb': (12.6, 43.3), 'bab el mandeb': (12.6, 43.3),
}

# --- Seuils de gravité ---
def _compute_tension_score(article_count: int, avg_sentiment: float,
                           days_since_newest: float, actor_count: int) -> float:
    """
    Calcule un score de tension composite (0-100).

    article_count  : nombre d'articles mentionnant le lieu
    avg_sentiment  : sentiment moyen (négatif = plus grave)
    days_since_newest : récence du dernier article (0 = aujourd'hui)
    actor_count    : nombre d'acteurs distincts impliqués
    """
    # Composante volume (0-30 pts)
    volume_score = min(article_count * 3, 30)

    # Composante sentiment (0-25 pts) — plus c'est négatif, plus c'est grave
    sentiment_score = min(abs(avg_sentiment) * 50, 25)

    # Composante récence (0-25 pts) — articles récents = plus pertinent
    recency_score = max(25 - days_since_newest * 5, 0)

    # Composante multi-acteurs (0-20 pts) — conflit impliquant plusieurs acteurs
    actor_score = min(actor_count * 5, 20)

    total = volume_score + sentiment_score + recency_score + actor_score
    return round(min(total, 100), 1)


def _severity_from_score(score: float) -> str:
    """Convertit le score tension en niveau de gravité."""
    if score >= 75: return 'critical'
    if score >= 55: return 'high'
    if score >= 35: return 'medium'
    if score >= 15: return 'low'
    return 'info'


def _severity_color(score: float) -> str:
    """Couleur selon le score tension."""
    if score >= 75: return '#ff0000'  # Rouge vif
    if score >= 55: return '#ff4500'  # Orange-rouge
    if score >= 35: return '#ffa500'  # Orange
    if score >= 15: return '#ffd700'  # Jaune
    return '#90ee90'                  # Vert


class ConflictDetector:
    """
    Détecte les conflits locaux à partir des articles RSS.

    Utilise SpaCy NER pour extraire les lieux et acteurs,
    et les scores RoBERTa déjà présents dans la base.
    """

    def __init__(self, db_path: str = None, entity_extractor=None, db_manager=None):
        """
        Args:
            db_path: Chemin vers instance/rss_analyzer.db (legacy SQLite)
            entity_extractor: Instance de GeopoliticalEntityExtractor (SpaCy NER)
            db_manager: DatabaseManager ou PostgresDatabaseManager (prioritaire sur db_path)
        """
        self.db_path = db_path
        self._db_manager = db_manager
        self.entity_extractor = entity_extractor
        self._geo_cache = {}

    def _get_connection(self):
        """Retourne une connexion DB (PostgreSQL si db_manager, sinon SQLite)."""
        if self._db_manager:
            return self._db_manager.get_connection()
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _to_str(val) -> str:
        """Convertit une valeur (datetime ou str) en string ISO."""
        if val is None:
            return ''
        if isinstance(val, datetime):
            return val.strftime('%Y-%m-%d %H:%M:%S')
        return str(val)

    def detect(self, days: int = 7, min_articles: int = MIN_ARTICLES_THRESHOLD) -> Dict[str, Any]:
        """
        Détecte les zones de conflit à partir des articles récents.

        Args:
            days: Nombre de jours d'historique à analyser
            min_articles: Nombre minimum d'articles par localité

        Returns:
            Dict avec GeoJSON FeatureCollection + metadata
        """
        # 1. Récupérer les articles conflictuels
        articles = self._fetch_conflict_articles(days)
        if not articles:
            logger.info(f"[CONFLICT] Aucun article conflictuel trouvé sur {days} jours")
            return self._empty_result(days)

        logger.info(f"[CONFLICT] {len(articles)} articles conflictuels trouvés")

        # 2. Extraire entités avec SpaCy NER
        enriched = self._enrich_with_ner(articles)

        # 3. Grouper par localité
        locations = self._group_by_location(enriched)

        # 4. Scoring et filtrage
        scored_locations = self._score_locations(locations, days)

        # 5. Convertir en GeoJSON
        geojson = self._to_geojson(scored_locations, min_articles)

        # 6. Compter les décès mentionnés
        deaths = self._count_deaths(articles)

        return {
            'success': True,
            'geojson': geojson,
            'count': len(geojson['features']),
            'articles_analyzed': len(articles),
            'deaths': deaths,
            'days': days,
            'timestamp': datetime.utcnow().isoformat(),
        }

    def _fetch_conflict_articles(self, days: int) -> List[Dict[str, Any]]:
        """Récupère les articles avec mots-clés conflictuels et sentiment négatif."""
        cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()

        # Construire le filtre LIKE pour les mots-clés
        keyword_clauses = []
        params = []
        for kw in CONFLICT_KEYWORDS:
            keyword_clauses.append("(LOWER(a.title) LIKE ? OR LOWER(a.content) LIKE ?)")
            params.extend([f'%{kw}%', f'%{kw}%'])

        where_keywords = ' OR '.join(keyword_clauses)

        sql = f"""
            SELECT
                a.id, a.title, a.content, a.link,
                a.pub_date, a.feed_url,
                a.sentiment_score, a.sentiment_confidence
            FROM articles a
            WHERE a.pub_date > ?
              AND ({where_keywords})
              AND (a.sentiment_score IS NULL OR a.sentiment_score <= ?)
            ORDER BY a.pub_date DESC
            LIMIT 1000
        """

        params = [cutoff] + params + [NEGATIVE_SENTIMENT_THRESHOLD]

        articles = []
        try:
            conn = self._get_connection()
            cursor = conn.execute(sql, params)
            for row in cursor:
                articles.append({
                    'id': row['id'],
                    'title': row['title'],
                    'description': (row['content'] or '')[:500],
                    'link': row['link'],
                    'published_date': self._to_str(row['pub_date']),
                    'source': self._extract_source_name(row['feed_url']),
                    'theme': '',
                    'sentiment_score': row['sentiment_score'],
                    'confidence': row['sentiment_confidence'],
                })
            conn.close()
        except Exception as e:
            logger.error(f"[CONFLICT] Erreur lecture DB: {e}")

        return articles

    def _enrich_with_ner(self, articles: List[Dict]) -> List[Dict]:
        """Enrichit chaque article avec les entités SpaCy (lieux, acteurs)."""
        if not self.entity_extractor:
            logger.warning("[CONFLICT] EntityExtractor non disponible — extraction basique par mots-clés")
            return self._enrich_basic(articles)

        from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

        enriched = []
        for article in articles:
            # Concaténer titre + description pour l'analyse NER
            text = f"{article['title']}. {article['description']}"

            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    future = pool.submit(self.entity_extractor.extract_entities, text)
                    entities = future.result(timeout=5)

                article['locations'] = list(set(
                    e['text'] for e in entities.get('locations', [])
                    if e.get('text')
                ))
                article['actors'] = list(set(
                    e['text']
                    for lst in (
                        entities.get('organizations', []),
                        entities.get('persons', []),
                        entities.get('groups', []),
                    )
                    for e in lst
                    if e.get('text')
                ))
                article['events'] = list(set(
                    e['text'] for e in entities.get('events', [])
                    if e.get('text')
                ))
            except FutureTimeout:
                logger.debug(f"[CONFLICT] NER timeout (5s) on article {article['id']}")
                article['locations'] = []
                article['actors'] = []
                article['events'] = []
            except Exception as e:
                logger.debug(f"[CONFLICT] NER error on article {article['id']}: {e}")
                article['locations'] = []
                article['actors'] = []
                article['events'] = []

            enriched.append(article)

        total_loc = sum(len(a.get('locations', [])) for a in enriched)
        total_act = sum(len(a.get('actors', [])) for a in enriched)
        logger.info(f"[CONFLICT] NER : {total_loc} lieux, {total_act} acteurs extraits")

        return enriched

    # Patterns regex compilés une seule fois (word boundary, case-insensitive)
    # Noms < 3 chars ignorés pour éviter les faux positifs ("uk", "us"...)
    _BASIC_PATTERNS: Optional[List[Tuple[str, Any]]] = None

    @classmethod
    def _get_basic_patterns(cls) -> List[Tuple[str, Any]]:
        """Compile (lazy) les regex pour la détection basique de pays."""
        if cls._BASIC_PATTERNS is None:
            cls._BASIC_PATTERNS = [
                (name, re.compile(r'\b' + re.escape(name) + r'\b', re.IGNORECASE))
                for name in COUNTRY_COORDS
                if len(name) >= 3
            ]
        return cls._BASIC_PATTERNS

    def _enrich_basic(self, articles: List[Dict]) -> List[Dict]:
        """Fallback sans SpaCy : détection par regex avec limites de mots.

        Améliorations vs v1 :
        - Limites de mots (\\b) → pas de faux positifs ("mali" ≠ "malice")
        - Dédoublonnage via _normalize_location → "russie"+"russia" → "russia"
        - Case-insensitive
        """
        patterns = self._get_basic_patterns()

        for article in articles:
            text = f"{article['title']} {article['description']}"
            seen_norms: set = set()
            found: List[str] = []

            for name, pattern in patterns:
                if pattern.search(text):
                    norm = self._normalize_location(name)
                    if norm not in seen_norms:
                        seen_norms.add(norm)
                        found.append(norm)

            article['locations'] = found
            article['actors'] = []
            article['events'] = []

        return articles

    def _group_by_location(self, articles: List[Dict]) -> Dict[str, List[Dict]]:
        """Groupe les articles par localité géographique (normalisé FR/EN)."""
        locations = defaultdict(list)

        for article in articles:
            locs = article.get('locations', [])
            if not locs:
                # Fallback : essayer de détecter le pays depuis la source ou le thème
                locs = self._guess_location(article)

            for loc in locs:
                norm = self._normalize_location(loc)
                locations[norm].append(article)

        return dict(locations)

    def _guess_location(self, article: Dict) -> List[str]:
        """Devine le pays quand SpaCy n'a rien trouvé."""
        text = f"{article['title']} {article['description']} {article.get('source', '')}".lower()

        found = []
        for country in COUNTRY_COORDS:
            if country in text:
                found.append(country)
                if len(found) >= 2:
                    break
        return found

    def _score_locations(self, locations: Dict[str, List[Dict]], days: int) -> List[Dict]:
        """Calcule le score de tension pour chaque localité."""
        now = datetime.utcnow()
        scored = []

        for location, articles in locations.items():
            # Sentiment moyen
            sentiments = [a['sentiment_score'] for a in articles if a['sentiment_score'] is not None]
            avg_sentiment = sum(sentiments) / len(sentiments) if sentiments else -0.3

            # Récence (jours depuis le plus récent)
            dates = []
            for a in articles:
                try:
                    dt = datetime.fromisoformat(a['published_date'].replace('Z', '+00:00'))
                    dates.append(dt)
                except (ValueError, AttributeError):
                    pass
            # Normalize all dates to naive for comparison
            dates = [d.replace(tzinfo=None) if d.tzinfo else d for d in dates]
            if dates:
                newest = max(dates)
                days_ago = (now - newest).total_seconds() / 86400
            else:
                days_ago = days / 2  # Pénalité modérée si pas de date

            # Acteurs distincts
            all_actors = set()
            for a in articles:
                all_actors.update(a.get('actors', []))

            # Score composite
            tension = _compute_tension_score(
                article_count=len(articles),
                avg_sentiment=avg_sentiment,
                days_since_newest=days_ago,
                actor_count=len(all_actors),
            )

            # Géocodage
            coords = self._geocode(location)

            scored.append({
                'location': location,
                'article_count': len(articles),
                'avg_sentiment': round(avg_sentiment, 3),
                'tension_score': tension,
                'severity': _severity_from_score(tension),
                'color': _severity_color(tension),
                'actors': list(all_actors),
                'events': list(set(
                    e for a in articles for e in a.get('events', [])
                )),
                'lat': coords[0],
                'lon': coords[1],
                'sample_articles': [
                    {
                        'title': a['title'],
                        'source': a['source'],
                        'sentiment': a['sentiment_score'],
                        'published': a['published_date'],
                    }
                    for a in sorted(
                        articles,
                        key=lambda x: x.get('sentiment_score') or 0
                    )[:5]
                ],
            })

        # Filtrer les locations sans coordonnées valides (null island)
        scored = [s for s in scored if abs(s['lat']) > 0.01 or abs(s['lon']) > 0.01]
        # Trier par score décroissant
        scored.sort(key=lambda x: x['tension_score'], reverse=True)
        return scored

    def _geocode(self, location: str) -> Tuple[float, float]:
        """Convertit un nom de lieu en coordonnées (lat, lon)."""
        loc_lower = location.lower().strip()

        # Filtrer les locations trop courtes ou manifestement invalides
        # (mais accepter les espaces/apostrophes pour "south sudan", "côte d'ivoire")
        if len(loc_lower) < 3 or not all(c.isalpha() or c in " '-éèêëàâäùûüôöïîçñ" for c in loc_lower):
            return (0.0, 0.0)

        # Cache
        if loc_lower in self._geo_cache:
            return self._geo_cache[loc_lower]

        # Chercher dans la table de géocodage (match exact)
        coords = COUNTRY_COORDS.get(loc_lower)
        if not coords:
            # Correspondances partielles — seulement si le terme recherché
            # a au moins 4 caractères ET constitue un mot entier dans le nom
            # (évite "us" → "russia", "i" → "ukraine", "dc" → "rdc")
            if len(loc_lower) >= 4:
                for country, c in COUNTRY_COORDS.items():
                    # Le terme doit être un préfixe ou contenir le nom complet du pays
                    if country in loc_lower and len(country) >= 4:
                        coords = c
                        break

        if not coords:
            coords = (0.0, 0.0)  # Coordonnées par défaut
            logger.debug(f"[CONFLICT] Géocodage introuvable pour: {location}")

        self._geo_cache[loc_lower] = coords
        return coords

    # Normalisation des noms de pays FR/EN → forme canonique (EN)
    # But : fusionner les variantes dans _group_by_location pour éviter doublons
    _LOCATION_NORMALIZE = {
        # ── Grandes puissances ───────────────────────────────────────────────
        'russie': 'russia',
        'israël': 'israel',
        'états-unis': 'usa', 'etats-unis': 'usa', 'united states': 'usa',
        'syrie': 'syria',
        'libye': 'libya',
        'éthiopie': 'ethiopia', 'ethiopie': 'ethiopia',
        'soudan': 'sudan',
        'somalie': 'somalia',
        'yémen': 'yemen', 'yemen': 'yemen',
        'birmanie': 'myanmar',
        'taïwan': 'taiwan',
        'chine': 'china',
        'inde': 'india',
        'corée du nord': 'north korea', 'coree du nord': 'north korea',
        'corée du sud': 'south korea', 'coree du sud': 'south korea',
        'rdc': 'drc', 'dr congo': 'drc', 'dr. congo': 'drc',
        'dem. rep. congo': 'drc',
        'république démocratique du congo': 'drc',
        'republique democratique du congo': 'drc',
        'democratic republic of congo': 'drc',
        'congo': 'drc',
        'royaume-uni': 'united kingdom', 'uk': 'united kingdom',
        'gb': 'united kingdom', 'great britain': 'united kingdom',
        'maroc': 'morocco',
        # ── Moyen-Orient / Levant ────────────────────────────────────────────
        'liban': 'lebanon',
        'béirut': 'beirut', 'beyrouth': 'beirut',
        'cisjordanie': 'west bank',
        "golfe d'aden": 'gulf of aden',
        'mer rouge': 'red sea',
        "détroit d'ormuz": 'strait of hormuz', 'ormuz': 'strait of hormuz',
        'mer de chine méridionale': 'south china sea',
        'mer de chine meridionale': 'south china sea',
        'jordanie': 'jordan',
        'egypte': 'egypt', 'égypte': 'egypt',
        'turquie': 'turkey',
        'irak': 'iraq',
        # ── Caucase / Asie centrale ──────────────────────────────────────────
        'arménie': 'armenia', 'armenie': 'armenia',
        'azerbaïdjan': 'azerbaijan', 'azerbaidjan': 'azerbaijan',
        'géorgie': 'georgia', 'georgie': 'georgia',
        'biélorussie': 'belarus', 'bielorussie': 'belarus',
        'moldavie': 'moldova',
        'haut-karabakh': 'nagorno-karabakh',
        'ouzbékistan': 'uzbekistan', 'ouzbekistan': 'uzbekistan',
        'kirghizstan': 'kyrgyzstan',
        'tadjikistan': 'tajikistan',
        'turkménistan': 'turkmenistan', 'turkmenie': 'turkmenistan',
        # ── Asie du Sud / Sud-Est ────────────────────────────────────────────
        'népal': 'nepal',
        'mongolie': 'mongolia',
        'indonésie': 'indonesia', 'indonesie': 'indonesia',
        'malaisie': 'malaysia',
        'cambodge': 'cambodia',
        'thaïlande': 'thailand', 'thailande': 'thailand',
        # ── Europe balkanique / Méditerranée ────────────────────────────────
        'bosnie': 'bosnia',
        'serbie': 'serbia',
        'tunisie': 'tunisia',
        'algérie': 'algeria', 'algerie': 'algeria',
        'allemagne': 'germany',
        # ── Afrique subsaharienne ────────────────────────────────────────────
        'tanzanie': 'tanzania',
        'ouganda': 'uganda',
        'zambie': 'zambia',
        'tchad': 'chad',
        'centrafrique': 'central african republic',
        'rca': 'central african republic', 'car': 'central african republic',
        'soudan du sud': 'south sudan',
        'érythrée': 'eritrea', 'erythree': 'eritrea',
        'sénégal': 'senegal',
        'guinée': 'guinea', 'guinee': 'guinea',
        'libéria': 'liberia',
        "côte d'ivoire": 'ivory coast', "cote d'ivoire": 'ivory coast',
        'bénin': 'benin',
        'mauritanie': 'mauritania',
        'cameroun': 'cameroon',
        'afrique du sud': 'south africa',
        # ── Amériques ────────────────────────────────────────────────────────
        'haïti': 'haiti',
        'colombie': 'colombia',
        'équateur': 'ecuador', 'equateur': 'ecuador',
        'pérou': 'peru', 'perou': 'peru',
        'bolivie': 'bolivia',
        'chili': 'chile',
        'argentine': 'argentina',
        'brésil': 'brazil', 'bresil': 'brazil',
        'mexique': 'mexico',
        # ── Villes / capitales (FR → EN) ─────────────────────────────────────
        'moscou': 'moscow',
        'bagdad': 'baghdad',
        'damas': 'damascus',
        'téhéran': 'tehran', 'teheran': 'tehran',
        'kaboul': 'kabul',
        'mogadiscio': 'mogadishu',
        'jérusalem': 'jerusalem',
        'addis-abeba': 'addis ababa',
        "n'djamena": 'ndjamena',
        'mossoul': 'mosul',
        'falloujah': 'fallujah',
        'sinaï': 'sinai',
        'cachemire': 'kashmir',
        'darfour': 'darfur',
        'crimée': 'crimea', 'crimee': 'crimea',
        'pékin': 'beijing', 'pekin': 'beijing',
        'zaporijjia': 'zaporizhzhia',
        'donbas': 'donbass',
    }

    def _normalize_location(self, loc: str) -> str:
        """Normalise un nom de lieu pour fusionner les variantes FR/EN."""
        return self._LOCATION_NORMALIZE.get(loc.lower(), loc.lower())

    def _to_geojson(self, scored_locations: List[Dict], min_articles: int) -> Dict:
        """Convertit les localités scorées en GeoJSON FeatureCollection."""
        features = []

        for loc in scored_locations:
            if loc['article_count'] < min_articles:
                continue

            if loc['lat'] == 0.0 and loc['lon'] == 0.0:
                continue  # Pas de coordonnées valides

            feature = {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [loc['lon'], loc['lat']],
                },
                'properties': {
                    'location': loc['location'],
                    'tension_score': loc['tension_score'],
                    'severity': loc['severity'],
                    'color': loc['color'],
                    'article_count': loc['article_count'],
                    'avg_sentiment': loc['avg_sentiment'],
                    'actors': loc['actors'][:10],  # Max 10 acteurs
                    'events': loc['events'][:5],
                    'sample_articles': loc['sample_articles'],
                    'marker_size': min(8 + loc['tension_score'] / 10, 25),
                },
            }
            features.append(feature)

        return {
            'type': 'FeatureCollection',
            'features': features,
        }

    @staticmethod
    def _extract_source_name(feed_url: str) -> str:
        """Extrait un nom lisible depuis l'URL du flux RSS."""
        if not feed_url:
            return 'unknown'
        # Enlever protocole et www
        name = feed_url.replace('https://', '').replace('http://', '').replace('www.', '')
        # Prendre juste le domaine
        name = name.split('/')[0]
        # Limiter la longueur
        return name[:40]

    def _empty_result(self, days: int) -> Dict[str, Any]:
        """Résultat vide mais valide."""
        return {
            'success': True,
            'geojson': {'type': 'FeatureCollection', 'features': []},
            'count': 0,
            'articles_analyzed': 0,
            'days': days,
            'timestamp': datetime.utcnow().isoformat(),
        }

    # Regex pour extraire les nombres de décès des titres/contenus
    _DEATH_PATTERNS = [
        # Nombre AVANT le mot de décès (mots explicites de mort uniquement)
        re.compile(r'(\d[\d\s,.]*)\s*(?:morts?|tués?|tuée[s]?|personnes?\s+tuées?|killed|dead|décès|civils?\s+tués?|soldats?\s+tués?|manifestants?\s+tués?|abattus?|exécutés?|fusillés?|noyés?)', re.I),
        # Mot de décès AVANT le nombre
        re.compile(r'(?:mort[s]?|tué[s]?|killed|dead|décès|abattus?)\s*(?:de\s*|:\s*|s\'élève\s+à\s*|s\'élèvent\s+à\s*)?(\d[\d\s,.]*)', re.I),
        # Bilan — exiger un mot de mort après le chiffre
        re.compile(r'bilan\s*:?\s*(\d[\d\s,.]*)\s*(?:morts?|tués?|décès|killed|dead)', re.I),
        # Au moins — mots de mort uniquement (pas "victimes" ni "personnes")
        re.compile(r'au\s+moins\s+(\d[\d\s,.]*)\s*(?:morts?|tués?|décès)', re.I),
        # Anglais complémentaires — mots de mort uniquement (pas "victims" ni "casualties")
        re.compile(r'(?:at\s+least|more\s+than|nearly|over)\s+(\d[\d\s,.]*)\s*(?:killed|dead|deaths?)', re.I),
        # "X personnes ont péri / sont mortes"
        re.compile(r'(\d[\d\s,.]*)\s*personnes?\s+(?:ont\s+péri|sont\s+mortes?|ont\s+été\s+tuées?)', re.I),
        # Massacre / frappe + chiffre
        re.compile(r'(?:massacre|frappe|bombardement|attentat)\s+(?:fait|tue|a\s+tué)\s+(\d[\d\s,.]*)', re.I),
    ]

    _YEAR_RANGE = range(1800, 2101)  # Filtrer les nombres ressemblant à des années
    _MAX_DEATHS_PER_ARTICLE = 2000   # Cap par article — événements > 2000 morts/jour rarissimes

    def _dedup_articles(self, articles: List[Dict]) -> List[Dict]:
        """Déduplique les articles par empreinte de titre (évite de compter 50× la même news RSS)."""
        seen = set()
        deduped = []
        for a in articles:
            title = (a.get('title') or '').lower()
            # Empreinte = 8 premiers mots significatifs (> 3 chars)
            # 8 mots discriminent mieux les variantes entre 170+ feeds RSS
            words = [w for w in re.sub(r'[^\w\s]', '', title).split() if len(w) > 3][:8]
            fp = ' '.join(words)
            if fp and fp not in seen:
                seen.add(fp)
                deduped.append(a)
            elif not fp:
                deduped.append(a)
        return deduped

    def _parse_death_number(self, raw: str) -> int:
        """Parse un nombre extrait par regex, avec filtres anti-faux-positifs."""
        try:
            num = int(raw.replace(' ', '').replace(',', '').replace('.', ''))
            if num in self._YEAR_RANGE:
                return 0  # Probablement une année
            return min(num, self._MAX_DEATHS_PER_ARTICLE)
        except ValueError:
            return 1

    def _count_deaths(self, articles: List[Dict]) -> Dict[str, int]:
        """Extrait le nombre de décès mentionnés dans les articles (dédupliqués)."""
        articles = self._dedup_articles(articles)
        total = 0
        articles_with_deaths = 0
        for a in articles:
            text = f"{a.get('title', '')} {a.get('description', '')}"
            for pattern in self._DEATH_PATTERNS:
                m = pattern.search(text)
                if m:
                    num = self._parse_death_number(m.group(1))
                    if num > 0:
                        total += num
                        articles_with_deaths += 1
                    break  # Un match par article suffit
        return {'total': total, 'articles_with_deaths': articles_with_deaths}

    def get_death_stats(self, days: int = 7) -> Dict[str, Any]:
        """Statistiques de décès sur les articles récents (fenêtre glissante)."""
        return self._get_death_stats(window_type='sliding', days=days)

    def get_calendar_death_stats(self, period: str = 'month') -> Dict[str, Any]:
        """
        Stats de décès sur des bornes CALENDAIRES réelles (se remet à zéro en début de période).
        period='week' → depuis lundi 00h ; period='month' → depuis le 1er du mois.
        """
        return self._get_death_stats(window_type='calendar', period=period)

    def _get_death_stats(self, window_type: str = 'sliding', days: int = 7, period: str = 'month') -> Dict[str, Any]:
        """Calcule les stats décès selon le type de fenêtre."""
        now = datetime.utcnow()
        daily_cutoff = None  # Pour le mode calendaire, cutoff = minuit du jour en cours
        if window_type == 'calendar':
            if period == 'week':
                # Lundi de la semaine courante à 00:00
                start = now - timedelta(days=now.weekday())
                cutoff = start.replace(hour=0, minute=0, second=0, microsecond=0)
                period_days = (now - cutoff).days
                period_label = f"Semaine (lun {cutoff.strftime('%d/%m')})"
            else:  # month
                cutoff = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                period_days = now.day
                period_label = f"Mois (depuis le 01/{now.strftime('%m/%Y')})"
            daily_cutoff = cutoff.replace(hour=0, minute=0, second=0, microsecond=0)
        else:
            cutoff = now - timedelta(days=days)
            period_days = days
            period_label = f"{days} derniers jours"
            daily_cutoff = cutoff
        death_kw = ['mort', 'morts', 'tué', 'tués', 'tuée', 'tuées', 'killed', 'dead', 'décès',
                     'victimes', 'victims', 'casualties', 'bilan', 'massacre', 'mass killing',
                     'frappe', 'frappes', 'bombardement', 'strike', 'attaque', 'attack',
                     'abattu', 'exécuté', 'fusillé', 'péri', 'périr', 'assassiné',
                     'deaths', 'fatalities', 'noyé', 'écrasé', 'au moins', 'at least',
                     'shooting', 'fusillade', 'explosion', 'attentat']

        keyword_clauses = []
        params = []
        for kw in death_kw:
            keyword_clauses.append("(LOWER(title) LIKE ? OR LOWER(content) LIKE ?)")
            params.extend([f'%{kw}%', f'%{kw}%'])

        # Limite adaptée à la fenêtre : sliding 7j→2000, sliding 30j→6000, calendaire mois→10000
        if window_type == 'calendar' and period == 'month':
            _limit = 10000
        elif days >= 30:
            _limit = 6000
        else:
            _limit = 2000

        sql = f"""SELECT id, title, content, pub_date, sentiment_score
            FROM articles
            WHERE pub_date > ? AND ({' OR '.join(keyword_clauses)})
            ORDER BY pub_date DESC
            LIMIT {_limit}"""

        articles = []
        try:
            conn = self._get_connection()
            cursor = conn.execute(sql, [cutoff] + params)
            for row in cursor:
                articles.append({
                    'title': row['title'],
                    'description': (row['content'] or '')[:500],
                    'published_date': self._to_str(row['pub_date']),
                })
            conn.close()
        except Exception as e:
            logger.error(f"[CONFLICT] Erreur death stats: {e}")

        deaths = self._count_deaths(articles)

        # Répartition par jour — sur les articles dédupliqués
        deduped = self._dedup_articles(articles)
        daily = defaultdict(int)
        for a in deduped:
            day = (a.get('published_date', '')[:10])
            if day:
                text = f"{a.get('title', '')} {a.get('description', '')}"
                for pattern in self._DEATH_PATTERNS:
                    m = pattern.search(text)
                    if m:
                        num = self._parse_death_number(m.group(1))
                        if num > 0:
                            daily[day] += num
                        break

        return {
            'total_deaths_mentioned': deaths['total'],
            'articles_count': len(articles),
            'articles_with_deaths': deaths['articles_with_deaths'],
            # daily trié chronologiquement (ascendant) pour la timeline
            'daily': dict(sorted(daily.items())),
            'period_days': period_days,
            'period_label': period_label,
        }

    def get_conflict_summary(self, days: int = 7) -> Dict[str, Any]:
        """Retourne un résumé textuel des conflits détectés (pour RAG)."""
        result = self.detect(days, min_articles=1)

        if result['count'] == 0:
            return {
                'summary': f"Aucun conflit détecté dans les articles des {days} derniers jours.",
                'zones': [],
            }

        zones = []
        for feature in result['geojson']['features']:
            p = feature['properties']
            zone = (
                f"{p['location']} : tension {p['tension_score']}/100 "
                f"({p['severity']}), {p['article_count']} articles, "
                f"sentiment moyen {p['avg_sentiment']:.2f}"
            )
            if p['actors']:
                zone += f", acteurs: {', '.join(p['actors'][:5])}"
            zones.append(zone)

        summary = f"Zones de conflit détectées ({len(zones)}) sur {days} jours :\n"
        summary += "\n".join(f"  - {z}" for z in zones[:20])

        return {
            'summary': summary,
            'zones': zones,
            'total': result['count'],
        }
