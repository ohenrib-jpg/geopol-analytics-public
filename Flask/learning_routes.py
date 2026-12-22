# Geo/Flask/learning_routes.py
"""
Routes pour le système d'apprentissage continu
"""

import sqlite3
from datetime import date
from flask import Blueprint, jsonify, request
import logging

from .database import DatabaseManager
from .continuous_learning import get_learning_engine
from Flask.utils.access import login_quota

logger = logging.getLogger(__name__)

try:
    from Flask.modules.auth.decorators import require_registered
except ImportError:
    def require_registered(f): return f

MAX_CORRECTIONS_PER_DAY = 5


def _count_user_corrections_today(db_manager, user_id: int) -> int:
    """Compte les corrections sentiment de l'utilisateur pour aujourd'hui."""
    today = date.today().isoformat()
    try:
        conn = db_manager.get_connection()
        # Créer la table de suivi si absente (migration non-destructive)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sentiment_corrections_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                correction_date TEXT NOT NULL,
                article_id INTEGER,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scl_user_date ON sentiment_corrections_log(user_id, correction_date)")
        conn.commit()
        cursor = conn.execute(
            "SELECT COUNT(*) FROM sentiment_corrections_log WHERE user_id=? AND correction_date=?",
            (user_id, today)
        )
        count = cursor.fetchone()[0]
        conn.close()
        return count
    except Exception as e:
        logger.warning(f"[CORRECTIONS] Erreur comptage: {e}")
        return 0


def _log_user_correction(db_manager, user_id: int, article_id) -> None:
    """Enregistre une correction pour le rate-limit."""
    today = date.today().isoformat()
    try:
        conn = db_manager.get_connection()
        conn.execute(
            "INSERT INTO sentiment_corrections_log (user_id, correction_date, article_id) VALUES (?,?,?)",
            (user_id, today, article_id)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.warning(f"[CORRECTIONS] Erreur log: {e}")


def create_learning_blueprint(db_manager: DatabaseManager) -> Blueprint:
    """Créer le blueprint pour l'apprentissage continu"""

    learning_bp = Blueprint('continuous_learning', __name__, url_prefix='/api/learning')

    @learning_bp.route('/feedback', methods=['POST'])
    @require_registered
    def submit_feedback():
        """Soumettre un feedback de correction de sentiment RoBERTa (membres uniquement, 5/jour max)"""
        try:
            from flask_login import current_user
            user_id = current_user.id

            # Rate-limit : 5 corrections/jour/utilisateur
            today_count = _count_user_corrections_today(db_manager, user_id)
            if today_count >= MAX_CORRECTIONS_PER_DAY:
                return jsonify({
                    'error': f'Limite atteinte : vous avez déjà effectué {MAX_CORRECTIONS_PER_DAY} corrections aujourd\'hui.',
                    'limit': MAX_CORRECTIONS_PER_DAY,
                    'used': today_count,
                    'remaining': 0
                }), 429

            data = request.get_json()

            if not data:
                return jsonify({'error': 'Données manquantes'}), 400

            required_fields = ['article_id', 'predicted_sentiment', 'corrected_sentiment', 'text_content']
            for field in required_fields:
                if field not in data:
                    return jsonify({'error': f'Champ manquant: {field}'}), 400

            # Obtenir le learning engine
            from .sentiment_analyzer import SentimentAnalyzer
            sentiment_analyzer = SentimentAnalyzer()
            learning_engine = get_learning_engine(db_manager, sentiment_analyzer)

            # Collecter le feedback
            learning_engine.collect_feedback(
                article_id=data['article_id'],
                predicted_sentiment=data['predicted_sentiment'],
                corrected_sentiment=data['corrected_sentiment'],
                text_content=data['text_content'],
                confidence=data.get('confidence', 0.5)
            )

            # Enregistrer dans le log de rate-limit
            _log_user_correction(db_manager, user_id, data['article_id'])
            remaining = MAX_CORRECTIONS_PER_DAY - today_count - 1

            return jsonify({
                'status': 'success',
                'message': 'Correction enregistrée avec succès.',
                'remaining_today': remaining,
                'limit': MAX_CORRECTIONS_PER_DAY
            }), 200

        except Exception as e:
            logger.error(f"[ERROR] Erreur feedback: {e}")
            return jsonify({'error': str(e)}), 500
    
    @learning_bp.route('/feedback/stats', methods=['GET'])
    def get_feedback_stats():
        """Obtenir les statistiques des feedbacks"""
        try:
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            
            # Stats générales
            cursor.execute("""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN processed = TRUE THEN 1 ELSE 0 END) as processed,
                    SUM(CASE WHEN processed = FALSE THEN 1 ELSE 0 END) as pending
                FROM learning_feedback
            """)
            
            stats = cursor.fetchone()
            
            # Distribution par sentiment corrigé
            cursor.execute("""
                SELECT corrected_sentiment, COUNT(*) as count
                FROM learning_feedback
                GROUP BY corrected_sentiment
                ORDER BY count DESC
            """)
            
            sentiment_distribution = []
            for row in cursor.fetchall():
                sentiment_distribution.append({
                    'sentiment': row[0],
                    'count': row[1]
                })
            
            conn.close()
            
            return jsonify({
                'total_feedbacks': stats[0] if stats else 0,
                'processed_feedbacks': stats[1] if stats else 0,
                'pending_feedbacks': stats[2] if stats else 0,
                'sentiment_distribution': sentiment_distribution
            }), 200
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur stats feedback: {e}")
            return jsonify({'error': str(e)}), 500
    
    @learning_bp.route('/model/status', methods=['GET'])
    def get_model_status():
        """Obtenir le statut du modèle d'apprentissage"""
        try:
            from .sentiment_analyzer import SentimentAnalyzer
            sentiment_analyzer = SentimentAnalyzer()
            learning_engine = get_learning_engine(db_manager, sentiment_analyzer)
            
            # Vérifier si le modèle existe
            import os
            model_path = os.path.join('instance', 'continuous_learning_model.pth')
            model_exists = os.path.exists(model_path)
            
            # Obtenir les stats de feedback
            conn = db_manager.get_connection()
            cursor = conn.cursor()
            
            cursor.execute("SELECT COUNT(*) FROM learning_feedback WHERE processed = 0")
            pending_feedbacks = cursor.fetchone()[0]
            
            conn.close()
            
            return jsonify({
                'model_exists': model_exists,
                'pending_feedbacks': pending_feedbacks,
                'min_feedback_threshold': learning_engine.min_feedback_threshold,
                'learning_rate': learning_engine.learning_rate
            }), 200
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur statut modèle: {e}")
            return jsonify({'error': str(e)}), 500
    
    @learning_bp.route('/test-prediction', methods=['POST'])
    @login_quota('query')
    def test_prediction():
        """Tester une prédiction avec le modèle continu"""
        try:
            data = request.get_json()
            
            if not data or 'text' not in data:
                return jsonify({'error': 'Texte manquant'}), 400
            
            from .sentiment_analyzer import SentimentAnalyzer
            sentiment_analyzer = SentimentAnalyzer()
            learning_engine = get_learning_engine(db_manager, sentiment_analyzer)
            
            result = learning_engine.predict_sentiment(data['text'])
            
            return jsonify(result), 200
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur test prédiction: {e}")
            return jsonify({'error': str(e)}), 500
    
    # NOUVELLE ROUTE POUR DÉCLENCHEMENT MANUEL
    @learning_bp.route('/trigger-learning', methods=['POST'])
    @login_quota('job')
    def trigger_learning():
        """Déclencher manuellement une session d'apprentissage"""
        try:
            from .sentiment_analyzer import SentimentAnalyzer
            sentiment_analyzer = SentimentAnalyzer()
            learning_engine = get_learning_engine(db_manager, sentiment_analyzer)
            
            # Déclencher l'apprentissage
            learning_engine._check_and_trigger_learning()
            
            return jsonify({
                'status': 'success',
                'message': 'Apprentissage déclenché'
            }), 200
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur déclenchement apprentissage: {e}")
            return jsonify({'error': str(e)}), 500
    
    return learning_bp
