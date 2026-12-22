import logging
import threading
from typing import Dict, Any, List, Tuple
import math

# Importations conditionnelles
try:
    from textblob import TextBlob
    TEXTBLOB_AVAILABLE = True
except ImportError:
    TEXTBLOB_AVAILABLE = False
    print("[WARN] TextBlob non disponible")

try:
    import nltk
    from nltk.sentiment import SentimentIntensityAnalyzer
    NLTK_AVAILABLE = True
except ImportError:
    NLTK_AVAILABLE = False
    print("[WARN] NLTK non disponible")

# Import transformers DIFFÉRÉ dans _initialize_roberta() pour économiser ~400 MB
# au démarrage des workers qui n'appellent jamais analyze_sentiment_with_score()
ROBERTA_AVAILABLE = None  # sera déterminé au premier appel

try:
    from langdetect import detect as _langdetect, LangDetectException
    LANGDETECT_AVAILABLE = True
except ImportError:
    LANGDETECT_AVAILABLE = False
    print("[WARN] langdetect non disponible — détection de langue désactivée")

logger = logging.getLogger(__name__)

# Langues avec script non-latin : matching lexical par inclusion simple (pas de \b)
_NON_LATIN_LANGS = {'ar', 'ru', 'uk', 'zh', 'zh-cn', 'zh-tw', 'hi', 'fa', 'he', 'ko', 'ja', 'th'}

class SentimentAnalyzer:
    """Singleton — XLM-RoBERTa (~1.5 GB) chargé une seule fois en mémoire."""
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self.sia = None
        self.roberta_pipeline = None
        
        # [TARGET] LEXIQUE GÉOPOLITIQUE AMÉLIORÉ - PLUS NUANCÉ
        self.geopolitical_modifiers = {
            # Termes négatifs (impact réduit)
            'conflit': -0.25, 'guerre': -0.4, 'invasion': -0.5,
            'sanction': -0.3, 'embargo': -0.3, 'crise': -0.25,
            'tension': -0.2, 'menace': -0.25, 'attaque': -0.4,
            'bombardement': -0.5, 'victime': -0.3, 'destruction': -0.4,
            'réfugié': -0.25, 'famine': -0.4, 'répression': -0.3,
            'violence': -0.3, 'instabilité': -0.2, 'protestation': -0.15,
            
            # Termes positifs (impact augmenté)
            'accord': 0.5, 'paix': 0.6, 'coopération': 0.5,
            'diplomatie': 0.4, 'négociation': 0.4, 'traité': 0.5,
            'alliance': 0.5, 'stabilité': 0.4, 'développement': 0.4,
            'croissance': 0.4, 'investissement': 0.4, 'partenariat': 0.5,
            'progrès': 0.4, 'solution': 0.3, 'entente': 0.3,
            'réconciliation': 0.5, 'détente': 0.4, 'compromis': 0.3,
            
            # Termes neutres mais souvent positifs en contexte
            'élection': 0.1, 'sommet': 0.2, 'réunion': 0.15,
            'déclaration': 0.1, 'annonce': 0.1, 'visite': 0.2,
            'dialogue': 0.3, 'consultation': 0.2, 'forum': 0.15
        }
        
        # ── Lexiques géopolitiques multilingues ────────────────────────────────
        # Matching par inclusion (scripts non-latins) ou regex \b (latins)
        self.multilingual_lexicons = {
            # ── Russe (cyrillique) ─────────────────────────────────────────────
            'ru': {
                # Négatifs
                'война': -0.5, 'конфликт': -0.3, 'вторжение': -0.5,
                'санкция': -0.3, 'санкции': -0.3, 'кризис': -0.3,
                'угроза': -0.25, 'атака': -0.4, 'бомбардировка': -0.5,
                'жертва': -0.35, 'разрушение': -0.4, 'беженец': -0.3,
                'голод': -0.4, 'репрессия': -0.35, 'насилие': -0.35,
                'нестабильность': -0.25, 'протест': -0.2, 'столкновение': -0.3,
                'убийство': -0.5, 'теракт': -0.5, 'катастрофа': -0.4,
                'оккупация': -0.45, 'ракетный удар': -0.5, 'обстрел': -0.45,
                # Positifs
                'мир': 0.55, 'соглашение': 0.5, 'сотрудничество': 0.5,
                'дипломатия': 0.4, 'переговоры': 0.4, 'договор': 0.5,
                'союз': 0.45, 'стабильность': 0.4, 'развитие': 0.4,
                'рост': 0.35, 'инвестиции': 0.4, 'партнёрство': 0.5,
                'прогресс': 0.4, 'решение': 0.3, 'примирение': 0.5,
                'разрядка': 0.4, 'компромисс': 0.3, 'перемирие': 0.45,
            },
            # ── Chinois simplifié (CJK — matching par inclusion) ───────────────
            'zh': {
                # Négatifs
                '战争': -0.5, '冲突': -0.3, '入侵': -0.5,
                '制裁': -0.3, '危机': -0.3, '威胁': -0.3,
                '攻击': -0.4, '轰炸': -0.5, '受害者': -0.35,
                '破坏': -0.4, '难民': -0.3, '饥荒': -0.4,
                '镇压': -0.4, '暴力': -0.35, '不稳定': -0.25,
                '抗议': -0.2, '杀戮': -0.5, '恐怖': -0.45,
                '占领': -0.4, '导弹': -0.35, '死亡': -0.45,
                # Positifs
                '和平': 0.6, '协议': 0.5, '合作': 0.5,
                '外交': 0.4, '谈判': 0.4, '条约': 0.5,
                '联盟': 0.45, '稳定': 0.4, '发展': 0.4,
                '增长': 0.35, '投资': 0.4, '伙伴关系': 0.5,
                '进步': 0.4, '解决': 0.3, '和解': 0.5,
                '停火': 0.45, '缓和': 0.4,
            },
            # ── Arabe ──────────────────────────────────────────────────────────
            'ar': {
                # Négatifs
                'حرب': -0.5, 'صراع': -0.3, 'غزو': -0.5,
                'عقوبات': -0.3, 'أزمة': -0.3, 'تهديد': -0.3,
                'هجوم': -0.4, 'قصف': -0.5, 'ضحية': -0.35,
                'دمار': -0.4, 'لاجئ': -0.3, 'مجاعة': -0.4,
                'قمع': -0.4, 'عنف': -0.35, 'اضطراب': -0.25,
                'احتجاج': -0.2, 'قتل': -0.5, 'إرهاب': -0.5,
                'احتلال': -0.45, 'صاروخ': -0.35, 'ضحايا': -0.4,
                # Positifs
                'سلام': 0.6, 'اتفاقية': 0.5, 'تعاون': 0.5,
                'دبلوماسية': 0.4, 'مفاوضات': 0.4, 'معاهدة': 0.5,
                'تحالف': 0.45, 'استقرار': 0.4, 'تنمية': 0.4,
                'نمو': 0.35, 'استثمار': 0.4, 'شراكة': 0.5,
                'تقدم': 0.4, 'حل': 0.3, 'مصالحة': 0.5,
                'هدنة': 0.45, 'انفراج': 0.4,
            },
            # ── Hindi (devanagari) ─────────────────────────────────────────────
            'hi': {
                # Négatifs
                'युद्ध': -0.5, 'संघर्ष': -0.3, 'आक्रमण': -0.5,
                'प्रतिबंध': -0.3, 'संकट': -0.3, 'खतरा': -0.3,
                'हमला': -0.4, 'बमबारी': -0.5, 'पीड़ित': -0.35,
                'विनाश': -0.4, 'शरणार्थी': -0.3, 'अकाल': -0.4,
                'दमन': -0.4, 'हिंसा': -0.4, 'अस्थिरता': -0.25,
                'विरोध': -0.2, 'हत्या': -0.5, 'आतंक': -0.5,
                'कब्जा': -0.4, 'मिसाइल': -0.35, 'मौत': -0.45,
                # Positifs
                'शांति': 0.6, 'समझौता': 0.5, 'सहयोग': 0.5,
                'कूटनीति': 0.4, 'वार्ता': 0.4, 'संधि': 0.5,
                'गठबंधन': 0.45, 'स्थिरता': 0.4, 'विकास': 0.4,
                'वृद्धि': 0.35, 'निवेश': 0.4, 'साझेदारी': 0.5,
                'प्रगति': 0.4, 'समाधान': 0.3, 'सुलह': 0.5,
                'युद्धविराम': 0.45, 'तनाव कम': 0.4,
            },
        }
        # Alias pour zh-cn / zh-tw
        self.multilingual_lexicons['zh-cn'] = self.multilingual_lexicons['zh']
        self.multilingual_lexicons['zh-tw'] = self.multilingual_lexicons['zh']

        # [DATA] SEUILS RECALIBRÉS - PLUS PERMISSIFS POUR LE POSITIF
        self.thresholds = {
            'positive': 0.15,           # Seuil abaissé pour capturer plus de positif
            'neutral_positive': 0.02,   # Zone tampon élargie
            'neutral_negative': -0.02,  # Zone neutre réduite
            'negative': -0.15           # Seuil relevé pour réduire faux négatifs
        }
        
        self._initialize_nltk()
        # RoBERTa chargé en lazy — au premier appel analyze_sentiment_with_score()
        # Économise ~2.1 GB pour les workers qui n'ont pas besoin de sentiment
        self._roberta_loaded = False
    
    def _initialize_nltk(self):
        """Initialise NLTK en arrière-plan"""
        if not NLTK_AVAILABLE:
            return
            
        def download_nltk_data():
            try:
                nltk.data.find('vader_lexicon')
                logger.info("[OK] VADER lexicon déjà disponible")
            except (LookupError, IndexError):
                logger.info("[DOWNLOAD] Téléchargement de VADER lexicon...")
                nltk.download('vader_lexicon', quiet=True)
                logger.info("[OK] VADER lexicon téléchargé")
            
            self.sia = SentimentIntensityAnalyzer()
        
        thread = threading.Thread(target=download_nltk_data)
        thread.daemon = True
        thread.start()
    
    def _detect_language(self, text: str) -> str:
        """Détecte la langue du texte (code ISO 639-1). Retourne 'en' par défaut."""
        if not LANGDETECT_AVAILABLE or not text or len(text.strip()) < 20:
            return 'en'
        try:
            return _langdetect(text[:500])
        except Exception:
            return 'en'

    def _initialize_roberta(self):
        """Initialise RoBERTa multilingue (XLM-RoBERTa).
        Import transformers DIFFÉRÉ ici pour éviter ~400 MB au démarrage des workers
        qui n'ont pas besoin de sentiment (stream, llm, etc.)
        """
        global ROBERTA_AVAILABLE
        if ROBERTA_AVAILABLE is False:
            return
        # Import différé — premier appel seulement
        if ROBERTA_AVAILABLE is None:
            try:
                import transformers  # noqa: F401
                ROBERTA_AVAILABLE = True
                print("[OK] Transformers disponible - RoBERTa multilingue activable")
            except ImportError:
                ROBERTA_AVAILABLE = False
                print("[!] Transformers non disponible - mode fallback activé")
                return

        try:
            from transformers import pipeline
            print("[AI] Chargement de XLM-RoBERTa multilingue...")
            self.roberta_pipeline = pipeline(
                "sentiment-analysis",
                model="cardiffnlp/twitter-xlm-roberta-base-sentiment",
                truncation=True,
                max_length=512,
                device=-1,   # CPU
                top_k=None   # Obtenir tous les scores
            )
            print("[OK] XLM-RoBERTa multilingue chargé (EN/FR/AR/HI/ES/PT/IT/DE + best-effort RU/ZH)")
        except Exception as e:
            print(f"[ERROR] Erreur chargement XLM-RoBERTa: {e}")
            try:
                from transformers import pipeline as _pipeline
                self.roberta_pipeline = _pipeline(
                    "sentiment-analysis",
                    model="cardiffnlp/twitter-roberta-base-sentiment-latest",
                    truncation=True,
                    max_length=512,
                    device=-1,
                    top_k=None
                )
                print("[OK] Fallback RoBERTa EN chargé (couverture multilingue réduite)")
            except Exception as e2:
                print(f"[ERROR] Erreur fallback RoBERTa: {e2}")
                self.roberta_pipeline = None
    
    def _apply_geopolitical_context(self, text: str, base_score: float,
                                     lang: str = 'en') -> float:
        """
        [TARGET] Ajuste le score en fonction du contexte géopolitique.
        Utilise le lexique multilingue si la langue est détectée,
        sinon le lexique français/anglais par défaut.
        Scripts non-latins : matching par inclusion simple (pas de \\b).
        """
        adjustments = []

        # ── 1. Lexique multilingue natif (RU / ZH / AR / HI) ─────────────────
        native_lexicon = self.multilingual_lexicons.get(lang, {})
        if native_lexicon:
            non_latin = lang in _NON_LATIN_LANGS
            for term, modifier in native_lexicon.items():
                if non_latin:
                    if term in text:
                        adjustments.append(modifier)
                        logger.debug("[GEO/%s] '%s' → %.2f", lang, term, modifier)
                else:
                    pattern = r'\b' + re.escape(term) + r'\b'
                    if re.search(pattern, text, re.IGNORECASE):
                        adjustments.append(modifier)

        # ── 2. Lexique français/anglais (toujours appliqué sur latins) ────────
        if lang not in _NON_LATIN_LANGS:
            text_lower = text.lower()
            for term, modifier in self.geopolitical_modifiers.items():
                pattern = r'\b' + re.escape(term) + r'\b'
                if re.search(pattern, text_lower):
                    adjustments.append(modifier)
                    logger.debug("[GEO/fr] '%s' → %.2f", term, modifier)

        if adjustments:
            adjustment = sum(adjustments) / len(adjustments)
            adjusted_score = (base_score * 0.8) + (adjustment * 0.2)
            logger.debug("[TARGET] Ajust. géo [%s]: %.3f → %.3f (%d termes)",
                         lang, base_score, adjusted_score, len(adjustments))
            return min(max(adjusted_score, -1.0), 1.0)

        return base_score
    
    def _smooth_score(self, score: float) -> float:
        """
        [DATA] Lissage moins agressif pour préserver les nuances
        """
        # Réduction de la compression
        smoothed = math.tanh(score * 1.2)  # Facteur augmenté pour moins compresser
        return float(smoothed)
    
    def _categorize_sentiment(self, score: float, confidence: float) -> str:
        """
        🏷 Catégorisation plus nuancée avec biais positif
        """
        # Si confiance faible, tendre vers le neutre positif
        if confidence < 0.4:
            return 'neutral_positive' if score >= -0.1 else 'neutral_negative'
        
        # Biais positif pour les scores proches de zéro
        if score > 0:
            # Renforcement du positif
            if score >= self.thresholds['positive']:
                return 'positive'
            elif score >= self.thresholds['neutral_positive']:
                return 'neutral_positive'
            else:
                # Scores légèrement positifs mais sous le seuil -> neutre positif
                return 'neutral_positive'
        else:
            if score <= self.thresholds['negative']:
                return 'negative'
            elif score <= self.thresholds['neutral_negative']:
                return 'neutral_negative'
            else:
                # Scores légèrement négatifs mais au-dessus du seuil -> neutre négatif
                return 'neutral_negative'
    
    def _extract_key_phrases(self, text: str) -> List[str]:
        """
        Extraire les phrases clés pour une analyse plus précise
        """
        # Découpage simple en phrases
        sentences = re.split(r'[.!?]+', text)
        key_sentences = []
        
        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) > 20:  # Phrases significatives
                # Vérifier la présence de termes importants
                important_terms = ['accord', 'paix', 'coopération', 'conflit', 'crise', 'négociation']
                if any(term in sentence.lower() for term in important_terms):
                    key_sentences.append(sentence)
        
        return key_sentences
    
    def analyze_sentiment_with_score(self, text: str) -> Dict[str, Any]:
        """
        ⭐ Analyse principale avec améliorations significatives
        """
        if not text or len(text.strip()) < 10:
            # Texte vide : non analysé (modèle « none », reconnu par UNSCORED_MODELS). Avant le lot 8 (20/12/2026) :
            # score 0,05 et type « neutral_positive », un « léger biais positif » inventé et compté comme une mesure.
            return {
                'score': 0.0,
                'type': 'neutral',
                'confidence': 0.0,
                'model': 'none'
            }
        
        # Détection de langue (lightweight, ~1ms)
        detected_lang = self._detect_language(text)

        # Lazy-load RoBERTa au premier appel (pas au démarrage)
        if not self._roberta_loaded:
            self._initialize_roberta()
            self._roberta_loaded = True

        # PRIORITÉ 1 : RoBERTa multilingue avec améliorations
        if self.roberta_pipeline:
            try:
                # Utiliser les phrases clés si possible
                key_phrases = self._extract_key_phrases(text)
                analysis_text = ' '.join(key_phrases) if key_phrases else text[:800]

                result = self.roberta_pipeline(analysis_text)[0]
                
                # Traitement amélioré des résultats RoBERTa
                if isinstance(result, list):
                    # Modèle retournant multiple scores
                    scores_dict = {item['label']: item['score'] for item in result}
                    positive_score = scores_dict.get('positive', scores_dict.get('POS', 0))
                    negative_score = scores_dict.get('negative', scores_dict.get('NEG', 0))
                    neutral_score = scores_dict.get('neutral', scores_dict.get('NEU', 0))
                    
                    # Calcul du score brut normalisé
                    raw_score = positive_score - negative_score
                    raw_confidence = max(positive_score, negative_score, neutral_score)
                    
                else:
                    # Modèle simple
                    label = result['label'].lower()
                    raw_confidence = result['score']
                    
                    if 'positive' in label:
                        raw_score = raw_confidence
                    elif 'negative' in label:
                        raw_score = -raw_confidence
                    else:
                        raw_score = 0.0
                
                # [TARGET] APPLICATION DU CONTEXTE GÉOPOLITIQUE MULTILINGUE
                geo_adjusted_score = self._apply_geopolitical_context(text, raw_score, detected_lang)
                
                # [DATA] LISSAGE AMÉLIORÉ
                smoothed_score = self._smooth_score(geo_adjusted_score)
                
                # 🏷 CATÉGORISATION INTELLIGENTE
                sentiment_type = self._categorize_sentiment(smoothed_score, raw_confidence)
                
                # Post-processing : éviter les neutres négatifs pour scores légèrement positifs
                if sentiment_type == 'neutral_negative' and smoothed_score > -0.01:
                    sentiment_type = 'neutral_positive'
                
                result = {
                    'score': smoothed_score,
                    'type': sentiment_type,
                    'confidence': raw_confidence,
                    'model': 'roberta_multilingual',
                    'lang': detected_lang,
                    'raw_score': raw_score,
                    'geo_adjusted': geo_adjusted_score,
                    'key_phrases_used': len(key_phrases) > 0
                }
                
                logger.info(f"[DATA] Analyse RoBERTa: {raw_score:.3f} -> {smoothed_score:.3f} -> {sentiment_type}")
                return result
                
            except Exception as e:
                logger.error(f"Erreur RoBERTa: {e}")
                # Fallback systématique en cas d'erreur
        
        # FALLBACK : Méthode traditionnelle améliorée
        return self._analyze_traditional_enhanced(text, detected_lang)
    
    def _analyze_traditional_enhanced(self, text: str, lang: str = 'en') -> Dict[str, Any]:
        """
        📚 Analyse traditionnelle avec améliorations significatives
        """
        try:
            scores = []
            confidences = []
            
            # TextBlob avec pondération
            if TEXTBLOB_AVAILABLE:
                blob = TextBlob(text)
                tb_score = blob.sentiment.polarity
                tb_confidence = blob.sentiment.subjectivity  # Subjectivité comme proxy de confiance
                scores.append(tb_score)
                confidences.append(tb_confidence)
            
            # VADER avec analyse détaillée
            if self.sia:
                vader_scores = self.sia.polarity_scores(text)
                vader_score = vader_scores['compound']
                vader_confidence = 1.0 - abs(vader_scores['neu'] - 0.5)  # Confiance basée sur neutralité
                scores.append(vader_score)
                confidences.append(vader_confidence)
            
            # Moyenne pondérée par confiance
            if scores:
                total_confidence = sum(confidences)
                if total_confidence > 0:
                    raw_score = sum(s * c for s, c in zip(scores, confidences)) / total_confidence
                    avg_confidence = total_confidence / len(confidences)
                else:
                    raw_score = sum(scores) / len(scores)
                    avg_confidence = 0.5
            else:
                raw_score = 0.0
                avg_confidence = 0.0
            
            # [TARGET] Contexte géopolitique multilingue
            geo_adjusted = self._apply_geopolitical_context(text, raw_score, lang)
            
            # [DATA] Lissage
            smoothed = self._smooth_score(geo_adjusted)
            
            # 🏷 Catégorisation avec biais positif
            sentiment_type = self._categorize_sentiment(smoothed, avg_confidence)
            
            return {
                'score': smoothed,
                'type': sentiment_type,
                'confidence': avg_confidence,
                'model': 'traditional_enhanced',
                'raw_score': raw_score,
                'geo_adjusted': geo_adjusted
            }
            
        except Exception as e:
            logger.error(f"Erreur analyse traditionnelle: {e}")
            # Fallback ultra simple
            return {
                'score': 0.05,  # Léger biais positif
                'type': 'neutral_positive',
                'confidence': 0.1,
                'model': 'error_fallback'
            }
    
    def analyze_sentiment(self, text: str) -> Dict[str, Any]:
        """Méthode de compatibilité"""
        return self.analyze_sentiment_with_score(text)
    
    def analyze_article(self, title: str, content: str) -> Dict[str, Any]:
        """
        📰 Analyse d'article avec pondération optimisée
        """
        # Le titre a plus d'importance (70/30) pour la géopolitique
        title_analysis = self.analyze_sentiment_with_score(title)
        content_analysis = self.analyze_sentiment_with_score(content[:1500])  # Contenu limité
        
        # Score combiné avec pondération titre renforcée
        combined_score = (title_analysis['score'] * 0.7) + (content_analysis['score'] * 0.3)
        combined_confidence = (title_analysis['confidence'] * 0.7) + (content_analysis['confidence'] * 0.3)
        
        # Recatégorisation avec vérification de cohérence
        sentiment_type = self._categorize_sentiment(combined_score, combined_confidence)
        
        # Vérification de cohérence entre titre et contenu
        title_type = title_analysis['type']
        content_type = content_analysis['type']
        
        # Si conflit majeur, favoriser le titre
        if (title_type in ['positive', 'neutral_positive'] and 
            content_type in ['negative', 'neutral_negative']):
            logger.debug(f"[WARN] Conflit détecté: titre={title_type}, contenu={content_type} -> priorité titre")
            # Ajuster légèrement vers le titre
            combined_score = (combined_score * 0.3) + (title_analysis['score'] * 0.7)
            sentiment_type = self._categorize_sentiment(combined_score, combined_confidence)
        
        return {
            'score': combined_score,
            'type': sentiment_type,
            'confidence': combined_confidence,
            'model': title_analysis['model'],
            'title_score': title_analysis['score'],
            'content_score': content_analysis['score'],
            'title_sentiment': title_type,
            'content_sentiment': content_type
        }

    def analyze_historical_batch(self, articles: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyse de sentiment en batch pour les articles historiques (Archiviste v4).
        Retourne les statistiques agrégées + sentiment par article.
        """
        if not articles:
            return {
                'total_analyzed': 0,
                'positive_ratio': 0.0,
                'negative_ratio': 0.0,
                'neutral_ratio': 0.0,
                'average_score': 0.0,
                'articles_sentiment': []
            }

        results = []
        for article in articles:
            title = article.get('title', '')
            description = article.get('description', '')
            try:
                sentiment = self.analyze_article(title, description)
                results.append({
                    'article_id': article.get('id', ''),
                    'title': title[:100],
                    'score': sentiment['score'],
                    'type': sentiment['type'],
                    'confidence': sentiment['confidence']
                })
            except Exception as e:
                logger.debug(f"Erreur analyse sentiment article '{title[:50]}': {e}")
                results.append({
                    'article_id': article.get('id', ''),
                    'title': title[:100],
                    'score': 0.0,
                    'type': 'neutral',
                    'confidence': 0.0
                })

        # Calculer les statistiques agrégées
        total = len(results)
        positive = sum(1 for r in results if r['type'] in ('positive', 'neutral_positive'))
        negative = sum(1 for r in results if r['type'] in ('negative', 'neutral_negative'))
        neutral = total - positive - negative
        avg_score = sum(r['score'] for r in results) / total if total > 0 else 0.0

        return {
            'total_analyzed': total,
            'positive_ratio': round(positive / total, 3) if total > 0 else 0.0,
            'negative_ratio': round(negative / total, 3) if total > 0 else 0.0,
            'neutral_ratio': round(neutral / total, 3) if total > 0 else 0.0,
            'average_score': round(avg_score, 3),
            'articles_sentiment': results
        }

    def get_detailed_sentiment_category(self, result: Dict[str, Any]) -> Tuple[str, float]:
        """
        Méthode utilitaire pour la migration
        """
        return result['type'], result['confidence']
    
    def get_sentiment_explanation(self, result: Dict[str, Any]) -> str:
        """
        [CHAT] Génère une explication textuelle du sentiment
        """
        score = result['score']
        sentiment = result['type']
        confidence = result['confidence']
        
        explanations = {
            'positive': f"Sentiment clairement positif (score: {score:.2f}, confiance: {confidence:.0%})",
            'neutral_positive': f"Tendance positive (score: {score:.2f}, confiance: {confidence:.0%})",
            'neutral_negative': f"Tendance négative (score: {score:.2f}, confiance: {confidence:.0%})",
            'negative': f"Sentiment clairement négatif (score: {score:.2f}, confiance: {confidence:.0%})"
        }
        
        return explanations.get(sentiment, "Sentiment indéterminé")

# Ajout de l'import manquant
import re
