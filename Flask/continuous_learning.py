# Geo/Flask/continuous_learning.py
"""
Système de Deep Learning Passif pour l'Amélioration Continue
Intégration avec l'architecture Flask existante
"""

import os
import json
import sqlite3
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import threading
import time

# Import LAZY de torch — chargé uniquement au premier appel réel
# Evite ~500M-1G de RAM dans chaque worker qui n'utilise pas le deep learning
TORCH_AVAILABLE = None  # None = pas encore vérifié
torch = None
nn = None
np = None
Dataset = object
DataLoader = None


def _ensure_torch():
    """Charge torch/numpy au premier appel. Retourne True si disponible."""
    global TORCH_AVAILABLE, torch, nn, np, Dataset, DataLoader
    if TORCH_AVAILABLE is not None:
        return TORCH_AVAILABLE
    try:
        import torch as _torch
        import torch.nn as _nn
        from torch.utils.data import Dataset as _Dataset, DataLoader as _DataLoader
        import numpy as _np
        torch = _torch
        nn = _nn
        np = _np
        Dataset = _Dataset
        DataLoader = _DataLoader
        TORCH_AVAILABLE = True
    except ImportError:
        TORCH_AVAILABLE = False
    return TORCH_AVAILABLE

try:
    from Flask.database import DatabaseManager
    from Flask.sentiment_analyzer import SentimentAnalyzer
except ImportError:
    from database import DatabaseManager  # type: ignore[import]
    from sentiment_analyzer import SentimentAnalyzer  # type: ignore[import]

logger = logging.getLogger(__name__)

# Classes factices par défaut — torch n'est PAS chargé au démarrage.
# Les vraies classes sont instanciées dans ContinuousLearningEngine.__init__
# uniquement quand _ensure_torch() confirme que PyTorch est disponible.


class ContinuousLearningModel:
    """Classe factice — remplacée par la vraie nn.Module si torch disponible."""
    def __init__(self, *args, **kwargs):
        self.available = False

    def forward(self, x):
        return None


def _build_real_model_class():
    """Construit la vraie classe ContinuousLearningModel basée sur nn.Module."""
    class _RealModel(nn.Module):
        def __init__(self, input_size=4, hidden_size=64, num_classes=4):
            super().__init__()
            self.network = nn.Sequential(
                nn.Linear(input_size, hidden_size),
                nn.ReLU(),
                nn.Dropout(0.3),
                nn.Linear(hidden_size, hidden_size // 2),
                nn.ReLU(),
                nn.Dropout(0.2),
                nn.Linear(hidden_size // 2, num_classes)
            )

        def forward(self, x):
            return self.network(x)
    return _RealModel


def _build_feedback_dataset(feedback_data, sentiment_analyzer):
    """Construit un FeedbackDataset réel (nécessite torch)."""
    class _FeedbackDataset(Dataset):
        def __init__(self, data, analyzer):
            self.feedback_data = data
            self.sentiment_analyzer = analyzer
            self.label_mapping = {
                'positive': 0, 'neutral_positive': 1,
                'neutral_negative': 2, 'negative': 3
            }

        def __len__(self):
            return len(self.feedback_data)

        def __getitem__(self, idx):
            item = self.feedback_data[idx]
            text = f"{item.get('title', '')} {item.get('content', '')}"
            sentiment_result = self.sentiment_analyzer.analyze_sentiment_with_score(text)
            features = [
                sentiment_result['score'],
                sentiment_result['confidence'],
                len(text.split()),
                len([w for w in text.split() if len(w) > 5]),
            ]
            features_tensor = torch.FloatTensor(features)
            label_tensor = torch.LongTensor([self.label_mapping.get(item['corrected_sentiment'], 1)])
            return features_tensor, label_tensor

    return _FeedbackDataset(feedback_data, sentiment_analyzer)

class ContinuousLearningEngine:
    """Moteur d'apprentissage continu passif"""

    def __init__(self, db_manager: DatabaseManager, sentiment_analyzer: SentimentAnalyzer):
        _ensure_torch()
        if not TORCH_AVAILABLE:
            logger.warning("[WARN] PyTorch non disponible - ContinuousLearningEngine désactivé")
            self.available = False
            self.db_manager = db_manager
            self.sentiment_analyzer = sentiment_analyzer
            return

        self.db_manager = db_manager
        self.sentiment_analyzer = sentiment_analyzer
        RealModel = _build_real_model_class()
        self.model = RealModel()
        self.optimizer = torch.optim.Adam(self.model.parameters(), lr=1e-4)
        self.criterion = nn.CrossEntropyLoss()
        self.feedback_buffer = []
        self.min_feedback_threshold = 20
        self.learning_rate = 1e-5  # Très faible pour fine-tuning
        self.model_path = os.path.join('instance', 'continuous_learning_model.pth')
        self.available = True
        
        # Créer la table de feedback si elle n'existe pas
        self._create_feedback_table()
        
        # Charger le modèle existant
        self._load_model()
        
    def _create_feedback_table(self):
        """Créer la table de feedback dans la base de données"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS learning_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    article_id INTEGER,
                    predicted_sentiment TEXT,
                    corrected_sentiment TEXT,
                    confidence REAL,
                    text_content TEXT,
                    processed BOOLEAN DEFAULT FALSE,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (article_id) REFERENCES articles(id)
                )
            """)
            
            # Index pour performance
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_feedback_processed 
                ON learning_feedback(processed)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_feedback_article 
                ON learning_feedback(article_id)
            """)
            
            conn.commit()
            logger.info("[OK] Table learning_feedback créée")
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur création table feedback: {e}")
        finally:
            conn.close()
    
    def collect_feedback(self, article_id: int, predicted_sentiment: str, 
                        corrected_sentiment: str, text_content: str, confidence: float = 0.5):
        """Collecter le feedback utilisateur"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                INSERT INTO learning_feedback 
                (article_id, predicted_sentiment, corrected_sentiment, text_content, confidence)
                VALUES (?, ?, ?, ?, ?)
            """, (article_id, predicted_sentiment, corrected_sentiment, text_content, confidence))
            
            conn.commit()
            logger.info(f"[OK] Feedback collecté pour article {article_id}")
            
            # Vérifier si on doit déclencher l'apprentissage - CORRECTION CRITIQUE
            self._check_and_trigger_learning()
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur collecte feedback: {e}")
        finally:
            conn.close()
    
    def _check_and_trigger_learning(self):
        """Vérifier si on doit déclencher l'apprentissage"""
        unprocessed_count = self._get_unprocessed_feedback_count()

        if unprocessed_count >= self.min_feedback_threshold:
            logger.info(f"[TARGET] {unprocessed_count} feedbacks non traités - Déclenchement apprentissage")

            # En mode Celery, déléguer la tâche PyTorch pour ne pas bloquer gunicorn
            import os
            if os.environ.get('USE_CELERY') == '1':
                try:
                    from Flask.tasks.learning_tasks import trigger_continuous_learning
                    trigger_continuous_learning.apply_async(queue='data')
                    logger.info("[LEARNING] Tâche Celery lancée (apprentissage différé)")
                    return
                except Exception as e:
                    logger.warning("[LEARNING] Celery indisponible, fallback inline : %s", e)

            self._trigger_learning()
    
    def _get_unprocessed_feedback_count(self) -> int:
        """Obtenir le nombre de feedbacks non traités"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                SELECT COUNT(*) FROM learning_feedback 
                WHERE processed = FALSE
            """)
            return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"[ERROR] Erreur comptage feedbacks: {e}")
            return 0
        finally:
            conn.close()
    
    def _get_unprocessed_feedback(self) -> List[Dict]:
        """Obtenir les feedbacks non traités"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                SELECT id, article_id, predicted_sentiment, corrected_sentiment, 
                       text_content, confidence
                FROM learning_feedback 
                WHERE processed = FALSE
                ORDER BY created_at ASC
            """)
            
            feedbacks = []
            for row in cursor.fetchall():
                feedbacks.append({
                    'id': row[0],
                    'article_id': row[1],
                    'predicted_sentiment': row[2],
                    'corrected_sentiment': row[3],
                    'text_content': row[4],
                    'confidence': row[5]
                })
            
            return feedbacks
        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération feedbacks: {e}")
            return []
        finally:
            conn.close()
    
    def _trigger_learning(self):
        """Déclencher l'apprentissage avec les feedbacks"""
        feedback_data = self._get_unprocessed_feedback()
        
        if not feedback_data:
            return
        
        logger.info(f"[LAUNCH] Début apprentissage avec {len(feedback_data)} feedbacks")
        
        try:
            # Créer le dataset
            dataset = _build_feedback_dataset(feedback_data, self.sentiment_analyzer)
            dataloader = DataLoader(dataset, batch_size=8, shuffle=True)  # DataLoader chargé par _ensure_torch()
            
            # Fine-tuning avec learning rate très faible
            optimizer = torch.optim.Adam(self.model.parameters(), lr=self.learning_rate)
            
            self.model.train()
            total_loss = 0
            batch_count = 0
            
            for batch_features, batch_labels in dataloader:
                optimizer.zero_grad()
                
                outputs = self.model(batch_features)
                loss = self.criterion(outputs, batch_labels.squeeze())
                
                loss.backward()
                optimizer.step()
                
                total_loss += loss.item()
                batch_count += 1
            
            avg_loss = total_loss / batch_count if batch_count > 0 else 0
            logger.info(f"[OK] Apprentissage terminé - Loss moyen: {avg_loss:.4f}")
            
            # Sauvegarder le modèle
            self._save_model()
            
            # Marquer les feedbacks comme traités
            self._mark_feedbacks_as_processed([f['id'] for f in feedback_data])
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur apprentissage: {e}")
    
    def _mark_feedbacks_as_processed(self, feedback_ids: List[int]):
        """Marquer les feedbacks comme traités"""
        if not feedback_ids:
            return
            
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()
        
        try:
            placeholders = ','.join('?' * len(feedback_ids))
            cursor.execute(f"""
                UPDATE learning_feedback 
                SET processed = TRUE 
                WHERE id IN ({placeholders})
            """, feedback_ids)
            
            conn.commit()
            logger.info(f"[OK] {len(feedback_ids)} feedbacks marqués comme traités")
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur mise à jour feedbacks: {e}")
        finally:
            conn.close()
    
    def _save_model(self):
        """Sauvegarder le modèle"""
        try:
            torch.save({
                'model_state_dict': self.model.state_dict(),
                'optimizer_state_dict': self.optimizer.state_dict(),
                'timestamp': datetime.now().isoformat()
            }, self.model_path)
            logger.info("[OK] Modèle sauvegardé")
        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde modèle: {e}")
    
    def _load_model(self):
        """Charger le modèle existant"""
        try:
            if os.path.exists(self.model_path):
                checkpoint = torch.load(self.model_path)
                self.model.load_state_dict(checkpoint['model_state_dict'])
                self.optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
                logger.info("[OK] Modèle chargé")
            else:
                logger.info("🆕 Nouveau modèle créé")
        except Exception as e:
            logger.error(f"[ERROR] Erreur chargement modèle: {e}")
    
    def predict_sentiment(self, text: str) -> Dict[str, Any]:
        """Prédiction avec le modèle continu"""
        try:
            # Analyse avec sentiment analyzer existant
            base_result = self.sentiment_analyzer.analyze_sentiment_with_score(text)
            
            # Features pour le modèle continu
            features = [
                base_result['score'],
                base_result['confidence'],
                len(text.split()),
                len([w for w in text.split() if len(w) > 5])
            ]
            
            # Prédiction avec modèle continu
            features_tensor = torch.FloatTensor(features).unsqueeze(0)
            self.model.eval()
            
            with torch.no_grad():
                outputs = self.model(features_tensor)
                probabilities = torch.softmax(outputs, dim=1)
                predicted_class = torch.argmax(probabilities, dim=1).item()
                
                # Mapping inverse
                class_mapping = {
                    0: 'positive',
                    1: 'neutral_positive', 
                    2: 'neutral_negative',
                    3: 'negative'
                }
                
                continuous_prediction = class_mapping[predicted_class]
                confidence = probabilities[0][predicted_class].item()
                
                # Fusion des résultats
                final_sentiment = continuous_prediction if confidence > 0.7 else base_result['type']
                
                return {
                    'sentiment': final_sentiment,
                    'confidence': max(confidence, base_result['confidence']),
                    'base_sentiment': base_result['type'],
                    'continuous_model_used': True
                }
                
        except Exception as e:
            logger.error(f"[ERROR] Erreur prédiction continue: {e}")
            # Fallback sur analyseur classique
            return self.sentiment_analyzer.analyze_sentiment_with_score(text)

class PassiveLearningScheduler:
    """Planificateur d'apprentissage passif"""
    
    def __init__(self, learning_engine: ContinuousLearningEngine):
        self.learning_engine = learning_engine
        self.running = False
        self.thread = None
        
    def start(self):
        """Démarrer le planificateur"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._scheduler_loop, daemon=True)
            self.thread.start()
            logger.info("[OK] Planificateur d'apprentissage passif démarré")
    
    def stop(self):
        """Arrêter le planificateur"""
        self.running = False
        if self.thread:
            self.thread.join()
        logger.info("🛑 Planificateur d'apprentissage passif arrêté")
    
    def _scheduler_loop(self):
        """Boucle principale du planificateur - CORRIGÉE"""
        while self.running:
            try:
                # Vérifier les feedbacks
                self.learning_engine._check_and_trigger_learning()
                
                # Attendre 30 minutes avec interruption possible
                wait_time = 30 * 60  # 30 minutes
                for _ in range(wait_time):
                    if not self.running:
                        return
                    time.sleep(1)
                    
            except Exception as e:
                logger.error(f"[ERROR] Erreur planificateur: {e}")
                time.sleep(60)  # Attendre 1 minute en cas d'erreur

# Singleton pour l'engine d'apprentissage
_learning_engine = None
_scheduler = None

def get_learning_engine(db_manager: DatabaseManager, sentiment_analyzer: SentimentAnalyzer) -> ContinuousLearningEngine:
    """Obtenir l'instance singleton du learning engine"""
    if not _ensure_torch():
        logger.warning("[WARN] PyTorch non disponible - learning engine désactivé")
        return None

    global _learning_engine

    if _learning_engine is None:
        _learning_engine = ContinuousLearningEngine(db_manager, sentiment_analyzer)

    return _learning_engine

def start_passive_learning(db_manager: DatabaseManager, sentiment_analyzer: SentimentAnalyzer):
    """Démarrer l'apprentissage passif"""
    if not _ensure_torch():
        logger.warning("[WARN] PyTorch non disponible - apprentissage passif désactivé")
        return None

    global _scheduler

    learning_engine = get_learning_engine(db_manager, sentiment_analyzer)
    _scheduler = PassiveLearningScheduler(learning_engine)
    _scheduler.start()

    return learning_engine

def stop_passive_learning():
    """Arrêter l'apprentissage passif"""
    global _scheduler
    
    if _scheduler:
        _scheduler.stop()
        _scheduler = None
