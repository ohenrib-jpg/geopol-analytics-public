"""
Service de détection YOLO sur imagerie satellite.

Workflow:
1. Parser le bbox (lng_min, lat_min, lng_max, lat_max)
2. Calculer les tuiles couvrant le bbox au zoom donné (slippy map)
3. Télécharger les tuiles depuis l'URL de la couche
4. Assembler en image composite avec PIL
5. Lancer l'inférence YOLOv8
6. Convertir coords pixels → lat/lng
7. Retourner les détections

Prérequis:
    pip install ultralytics Pillow
"""

import math
import logging
import datetime
import threading
import time
from pathlib import Path
from io import BytesIO
from collections import defaultdict, deque
from typing import List, Dict, Optional, Tuple, Any
from dataclasses import dataclass

import requests as _requests

logger = logging.getLogger(__name__)


@dataclass
class DetectionRecord:
    """Enregistrement d'une détection pour le suivi temporel."""
    timestamp: float
    layer_id: str
    bbox: Tuple[float, float, float, float]
    zoom: int
    detections: List[Dict]
    stats: Dict
    # Métriques spatiales pré-calculées (optionnelles, pour améliorations)
    detection_metrics: Optional[Dict[str, Any]] = None


@dataclass
class TemporalComparisonResult:
    """Résultat détaillé de la comparaison temporelle."""
    has_history: bool
    comparison_available: bool
    changes: List[str]
    summary: str
    # Nouvelles métriques détaillées
    metrics: Optional[Dict[str, Any]] = None
    spatial_analysis: Optional[Dict[str, Any]] = None
    object_tracking: Optional[Dict[str, Any]] = None
    severity_score: float = 0.0  # Score 0-1 indiquant l'ampleur des changements
    # Champs pour la rétrocompatibilité (doivent être présents)
    raw_comparison: Optional[Dict[str, Any]] = None  # Stocke la comparaison brute pour référence


class YOLOSatelliteDetector:
    """Détecteur YOLO sur imagerie satellite.

    Utilise un singleton pour le modèle afin d'éviter de le recharger
    à chaque requête (chargement ~3-5s).
    """

    _model = None
    _model_lock = threading.Lock()
    TILE_SIZE = 256
    MAX_TILES_PER_SIDE = 4  # 4x4 = 16 tuiles max

    # Paramètres pour la comparaison temporelle avancée
    MATCHING_DISTANCE_THRESHOLD = 50.0  # mètres (distance maximale pour apparier deux détections)
    CLUSTER_EPSILON = 100.0  # mètres (distance pour la détection de clusters DBSCAN simplifiée)
    MAX_DETECTIONS_FOR_MATCHING = 100  # limite pour éviter une complexité quadratique
    SEVERITY_WEIGHTS = {
        'count_change': 0.3,
        'class_change': 0.2,
        'spatial_change': 0.3,
        'confidence_change': 0.2
    }
    
    # Cache pour le suivi temporel des détections
    _detection_cache: Dict[str, deque] = defaultdict(lambda: deque(maxlen=50))
    _cache_lock = threading.Lock()
    _cache_ttl = 3600  # 1 heure TTL pour les enregistrements
    
    # Statistiques d'utilisation
    _stats = {
        'total_detections': 0,
        'cache_hits': 0,
        'cache_misses': 0,
        'memory_usage': 0
    }

    @classmethod
    def get_model(cls):
        """Charge et retourne le modèle YOLO VHR-10 (singleton sécurisé).

        Le modèle est un YOLOv8n entraîné sur NWPU VHR-10 (10 classes satellite).
        Auto-téléchargé depuis Hugging Face si absent localement.
        """
        if cls._model is None:
            with cls._model_lock:
                if cls._model is None:  # Double-checked locking
                    try:
                        from ultralytics import YOLO
                    except ImportError:
                        raise ImportError(
                            "ultralytics non installé — exécutez: pip install ultralytics"
                        )
                    # Chercher le modèle VHR-10 dans models/ à la racine du projet
                    project_root = Path(__file__).parents[4]
                    models_dir = project_root / 'models'
                    model_path = models_dir / VHR10_MODEL_LOCAL

                    if not model_path.exists():
                        # Auto-download depuis Hugging Face
                        logger.info(f"[YOLO] Modèle VHR-10 absent — téléchargement depuis {VHR10_MODEL_REPO}...")
                        try:
                            from huggingface_hub import hf_hub_download
                            downloaded = hf_hub_download(
                                repo_id=VHR10_MODEL_REPO,
                                filename=VHR10_MODEL_FILENAME,
                                local_dir=str(models_dir)
                            )
                            # hf_hub_download place le fichier sous le nom original (best.pt)
                            downloaded_path = models_dir / VHR10_MODEL_FILENAME
                            if downloaded_path.exists() and not model_path.exists():
                                downloaded_path.rename(model_path)
                            logger.info(f"[YOLO] Modèle VHR-10 téléchargé: {model_path}")
                        except ImportError:
                            raise ImportError(
                                "huggingface_hub non installé — exécutez: pip install huggingface_hub\n"
                                f"Ou téléchargez manuellement {VHR10_MODEL_REPO}/{VHR10_MODEL_FILENAME} "
                                f"vers {model_path}"
                            )
                        except Exception as e:
                            raise FileNotFoundError(
                                f"Impossible de télécharger le modèle VHR-10: {e}\n"
                                f"Téléchargez manuellement depuis {VHR10_MODEL_REPO} "
                                f"et placez-le dans {model_path}"
                            )

                    if not model_path.exists():
                        raise FileNotFoundError(
                            f"Modèle YOLO VHR-10 introuvable: {model_path}\n"
                            f"Téléchargez-le depuis {VHR10_MODEL_REPO}"
                        )

                    logger.info(f"[YOLO] Chargement modèle VHR-10: {model_path} (6.3 MB)")
                    cls._model = YOLO(str(model_path))
                    logger.info(f"[YOLO] Modèle VHR-10 chargé — 10 classes satellite")
        return cls._model

    def detect_in_bounds(self, layer_id: str, bbox_str: str, zoom: int,
                         layer_catalog=None, date: str = None) -> list:
        """Détecte des objets dans une zone géographique avec suivi temporel et statistiques.

        Args:
            layer_id:     ID de la couche satellite (pour l'URL des tuiles)
            bbox_str:     "lng_min,lat_min,lng_max,lat_max"
            zoom:         Niveau de zoom (sera limité à 8–16)
            layer_catalog: Instance de LayerCatalog (optionnel, fallback OSM sinon)
            date:         Date YYYY-MM-DD pour les couches GIBS (optionnel, défaut = hier)

        Returns:
            Liste de dicts : {class, confidence, lat_min, lng_min, lat_max, lng_max}
        """
        try:
            from PIL import Image
        except ImportError:
            raise ImportError("Pillow requis — exécutez: pip install Pillow")

        # --- Parser le bbox ---
        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            lng_min, lat_min, lng_max, lat_max = parts
        except Exception as e:
            raise ValueError(f"Impossible de parser bbox '{bbox_str}': {e}")

        # --- Limiter le zoom pour éviter trop de tuiles ---
        zoom = max(8, min(16, zoom))

        # --- Calculer les tuiles couvrant la zone ---
        # Tuile coin NW (lat_max, lng_min) → x_min, y_min
        x_min, y_min = _lng_lat_to_tile(lng_min, lat_max, zoom)
        # Tuile coin SE (lat_min, lng_max) → x_max, y_max
        x_max, y_max = _lng_lat_to_tile(lng_max, lat_min, zoom)

        x_count = x_max - x_min + 1
        y_count = y_max - y_min + 1

        # Limiter la taille de la zone
        if x_count > self.MAX_TILES_PER_SIDE or y_count > self.MAX_TILES_PER_SIDE:
            return [{
                'error': (
                    f"Zone trop large ({x_count}×{y_count} tuiles). "
                    f"Zoomez davantage ou réduisez la zone."
                ),
                'class': 'zone_trop_large',
                'confidence': 1.0,
                'lat_min': lat_min, 'lng_min': lng_min,
                'lat_max': lat_max, 'lng_max': lng_max
            }]

        # --- Obtenir l'URL template ---
        url_template = self._get_layer_url_template(layer_id, zoom, layer_catalog, date)
        if not url_template:
            url_template = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            logger.warning(f"[YOLO] Couche {layer_id} sans URL → fallback OSM")

        # --- Assembler l'image composite ---
        img_width = x_count * self.TILE_SIZE
        img_height = y_count * self.TILE_SIZE
        composite = Image.new('RGB', (img_width, img_height), (100, 100, 100))

        for ix, tx in enumerate(range(x_min, x_max + 1)):
            for iy, ty in enumerate(range(y_min, y_max + 1)):
                tile_url = (
                    url_template
                    .replace('{z}', str(zoom))
                    .replace('{x}', str(tx))
                    .replace('{y}', str(ty))
                    .replace('{s}', 'a')
                )
                try:
                    resp = _requests.get(
                        tile_url, timeout=6,
                        headers={'User-Agent': 'GEOPOL-Satellite/1.0'}
                    )
                    if resp.status_code == 200:
                        tile_img = Image.open(BytesIO(resp.content)).convert('RGB')
                        composite.paste(tile_img, (ix * self.TILE_SIZE, iy * self.TILE_SIZE))
                    else:
                        logger.debug(f"[YOLO] Tuile {tx},{ty} HTTP {resp.status_code}")
                except Exception as e:
                    logger.debug(f"[YOLO] Tuile {tx},{ty} erreur: {e}")

        # --- Lancer YOLO ---
        model = self.get_model()
        results = model(composite, verbose=False)

        # --- Convertir pixels → lat/lng ---
        # Coin NW (x_min, y_min) et SE (x_max+1, y_max+1)
        nw_lng, nw_lat = _tile_to_lng_lat(x_min, y_min, zoom)
        se_lng, se_lat = _tile_to_lng_lat(x_max + 1, y_max + 1, zoom)

        lng_per_pixel = (se_lng - nw_lng) / img_width
        lat_per_pixel = (nw_lat - se_lat) / img_height  # positif (lat décroît vers bas)

        detections = []
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                cls_id = int(box.cls[0])
                cls_name = model.names[cls_id]

                if cls_name not in RELEVANT_CLASSES:
                    continue

                conf = float(box.conf[0])
                if conf < 0.3:
                    continue

                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]

                det_lng_min = nw_lng + x1 * lng_per_pixel
                det_lng_max = nw_lng + x2 * lng_per_pixel
                det_lat_max = nw_lat - y1 * lat_per_pixel
                det_lat_min = nw_lat - y2 * lat_per_pixel

                detections.append({
                    'class': cls_name,
                    'label': VHR10_LABELS_FR.get(cls_name, cls_name),
                    'confidence': round(conf, 3),
                    'lat_min': round(det_lat_min, 6),
                    'lng_min': round(det_lng_min, 6),
                    'lat_max': round(det_lat_max, 6),
                    'lng_max': round(det_lng_max, 6)
                })

        # --- Calculer les métriques spatiales des détections ---
        detection_metrics = self._calculate_detection_metrics(detections)

        # --- Calculer les statistiques ---
        stats = self._calculate_statistics(detections, layer_id, (lng_min, lat_min, lng_max, lat_max), zoom)
        
        # --- Comparaison temporelle ---
        comparison = self._compare_temporal_detections(layer_id, (lng_min, lat_min, lng_max, lat_max), zoom, detections, detailed=True)
        
        # --- Stocker dans le cache ---
        self._store_detection_record(layer_id, (lng_min, lat_min, lng_max, lat_max), zoom, detections, stats, detection_metrics)

        logger.info(
            f"[YOLO] {len(detections)} détection(s) dans {layer_id} "
            f"(zoom={zoom}, {x_count}×{y_count} tuiles) - Confiance moyenne: {stats.get('avg_confidence', 0):.3f}"
        )
        
        # Ajouter les statistiques et la comparaison aux résultats
        result = {
            'detections': detections,
            'statistics': stats,
            'temporal_comparison': comparison,
            'timestamp': time.time()
        }
        
        return result

    def _calculate_statistics(self, detections: List[Dict], layer_id: str, bbox: Tuple, zoom: int) -> Dict:
        """Calcule les statistiques des détections."""
        if not detections:
            return {
                'total_count': 0,
                'avg_confidence': 0.0,
                'class_distribution': {},
                'spatial_density': 0.0,
                'trend': 'stable'
            }
        
        # Compter par classe
        class_counts = defaultdict(int)
        total_confidence = 0.0
        
        for detection in detections:
            class_counts[detection['class']] += 1
            total_confidence += detection['confidence']
        
        # Calculer la densité spatiale (détections par km²)
        # Approximation: 1 degré ≈ 111 km
        lng_min, lat_min, lng_max, lat_max = bbox
        area_km2 = abs(lng_max - lng_min) * abs(lat_max - lat_min) * 12321  # 111²
        spatial_density = len(detections) / max(area_km2, 0.001)  # Éviter division par zéro
        
        # Calculer la tendance (augmentation/diminution/stable)
        trend = self._calculate_trend(layer_id, bbox, zoom, len(detections))
        
        stats = {
            'total_count': len(detections),
            'avg_confidence': round(total_confidence / len(detections), 3),
            'class_distribution': dict(class_counts),
            'spatial_density': round(spatial_density, 6),
            'trend': trend,
            'bbox': bbox,
            'zoom': zoom
        }
        
        return stats

    def _calculate_detection_metrics(self, detections: List[Dict]) -> List[Dict[str, Any]]:
        """Calcule les métriques spatiales pour chaque détection (centroïde, aire)."""
        if not detections:
            return []
        metrics = []
        for det in detections:
            # Calcul du centroïde (centre de la boîte englobante)
            lat_center = (det['lat_min'] + det['lat_max']) / 2.0
            lng_center = (det['lng_min'] + det['lng_max']) / 2.0
            # Approximation de l'aire en m² (conversion degrés -> mètres)
            # 1 degré de latitude ≈ 111 km, 1 degré de longitude ≈ 111 km * cos(latitude)
            lat_mid_rad = math.radians(lat_center)
            lat_width_km = abs(det['lat_max'] - det['lat_min']) * 111.0
            lng_width_km = abs(det['lng_max'] - det['lng_min']) * 111.0 * math.cos(lat_mid_rad)
            area_m2 = lat_width_km * lng_width_km * 1_000_000  # km² → m²
            metrics.append({
                'centroid': (lat_center, lng_center),
                'area_m2': area_m2,
                'bbox_size': (abs(det['lat_max'] - det['lat_min']), abs(det['lng_max'] - det['lng_min']))
            })
        return metrics

    def _match_objects_spatially(self, detections1: List[Dict], detections2: List[Dict], metrics1: List[Dict], metrics2: List[Dict]) -> Dict[str, Any]:
        """
        Apparie les objets entre deux ensembles de détections basé sur la proximité spatiale.
        Retourne un mapping des indices appariés et les détections non appariées.
        """
        if not detections1 or not detections2:
            return {'matches': [], 'unmatched1': list(range(len(detections1))), 'unmatched2': list(range(len(detections2)))}

        # Limiter le nombre de détections pour éviter une complexité quadratique
        if len(detections1) > self.MAX_DETECTIONS_FOR_MATCHING or len(detections2) > self.MAX_DETECTIONS_FOR_MATCHING:
            logger.warning(f"[YOLO] Trop de détections pour le matching spatial ({len(detections1)} vs {len(detections2)}). Limite: {self.MAX_DETECTIONS_FOR_MATCHING}")
            return {'matches': [], 'unmatched1': list(range(len(detections1))), 'unmatched2': list(range(len(detections2)))}

        matches = []
        matched1 = set()
        matched2 = set()

        # Calculer les distances entre chaque paire
        for i, (det1, metric1) in enumerate(zip(detections1, metrics1)):
            if i in matched1:
                continue
            lat1, lng1 = metric1['centroid']
            best_match = None
            best_distance = float('inf')
            for j, (det2, metric2) in enumerate(zip(detections2, metrics2)):
                if j in matched2:
                    continue
                lat2, lng2 = metric2['centroid']
                # Distance approximative en mètres (formule haversine simplifiée)
                dlat = (lat2 - lat1) * 111000  # 1 degré ≈ 111 km
                dlng = (lng2 - lng1) * 111000 * math.cos(math.radians((lat1 + lat2) / 2.0))
                distance = math.sqrt(dlat**2 + dlng**2)
                if distance < self.MATCHING_DISTANCE_THRESHOLD and distance < best_distance:
                    best_distance = distance
                    best_match = j
            if best_match is not None:
                matches.append({'index1': i, 'index2': best_match, 'distance': best_distance})
                matched1.add(i)
                matched2.add(best_match)

        unmatched1 = [i for i in range(len(detections1)) if i not in matched1]
        unmatched2 = [j for j in range(len(detections2)) if j not in matched2]
        return {'matches': matches, 'unmatched1': unmatched1, 'unmatched2': unmatched2}

    def _calculate_spatial_metrics(self, detections: List[Dict], metrics: List[Dict]) -> Dict[str, Any]:
        """Calcule des métriques spatiales avancées (distribution, clusters, dispersion)."""
        if not detections:
            return {'centroid': None, 'spread': 0.0, 'clusters': [], 'density': 0.0}

        # Centroïde global
        total_lat = sum(m['centroid'][0] for m in metrics)
        total_lng = sum(m['centroid'][1] for m in metrics)
        global_centroid = (total_lat / len(metrics), total_lng / len(metrics))

        # Dispersion spatiale (moyenne des distances au centroïde)
        distances = []
        for m in metrics:
            lat, lng = m['centroid']
            dlat = (lat - global_centroid[0]) * 111000
            dlng = (lng - global_centroid[1]) * 111000 * math.cos(math.radians((lat + global_centroid[0]) / 2.0))
            distances.append(math.sqrt(dlat**2 + dlng**2))
        spread = sum(distances) / len(distances) if distances else 0.0

        # Détection de clusters simplifiée (groupement par proximité)
        clusters = []
        visited = set()
        for i, m in enumerate(metrics):
            if i in visited:
                continue
            cluster = [i]
            visited.add(i)
            lat1, lng1 = m['centroid']
            for j, m2 in enumerate(metrics):
                if j <= i or j in visited:
                    continue
                lat2, lng2 = m2['centroid']
                dlat = (lat2 - lat1) * 111000
                dlng = (lng2 - lng1) * 111000 * math.cos(math.radians((lat1 + lat2) / 2.0))
                distance = math.sqrt(dlat**2 + dlng**2)
                if distance < self.CLUSTER_EPSILON:
                    cluster.append(j)
                    visited.add(j)
            if len(cluster) >= 2:  # Un cluster nécessite au moins 2 points
                clusters.append(cluster)

        # Densité spatiale (nombre de détections par km²) - déjà calculée ailleurs
        density = len(detections)  # placeholder

        return {
            'centroid': global_centroid,
            'spread': spread,
            'clusters': clusters,
            'cluster_count': len(clusters),
            'density': density
        }

    def _calculate_severity_score(self, prev_count: int, curr_count: int, new_classes_count: int, lost_classes_count: int,
                                 spatial_prev: Dict, spatial_curr: Dict, matching_result: Dict) -> float:
        """Calcule un score de sévérité (0-1) indiquant l'ampleur des changements."""
        # Normalisation des différentes métriques
        count_change_ratio = abs(curr_count - prev_count) / max(prev_count, 1)
        class_change_ratio = (new_classes_count + lost_classes_count) / max(prev_count, 1)

        # Changement spatial (dispersion)
        spread_change = abs(spatial_curr.get('spread', 0) - spatial_prev.get('spread', 0)) / max(spatial_prev.get('spread', 1), 1)
        cluster_change = abs(spatial_curr.get('cluster_count', 0) - spatial_prev.get('cluster_count', 0)) / max(spatial_prev.get('cluster_count', 1), 1)

        # Taux d'objets non appariés (nouveaux ou disparus)
        unmatched_ratio = (len(matching_result.get('unmatched1', [])) + len(matching_result.get('unmatched2', []))) / max(prev_count + curr_count, 1)

        # Combinaison pondérée
        score = (
            self.SEVERITY_WEIGHTS['count_change'] * min(count_change_ratio, 1.0) +
            self.SEVERITY_WEIGHTS['class_change'] * min(class_change_ratio, 1.0) +
            self.SEVERITY_WEIGHTS['spatial_change'] * min((spread_change + cluster_change) / 2, 1.0) +
            self.SEVERITY_WEIGHTS['confidence_change'] * min(unmatched_ratio, 1.0)
        )
        return min(score, 1.0)  # Limiter à 1.0

    def _calculate_trend(self, layer_id: str, bbox: Tuple, zoom: int, current_count: int) -> str:
        """Calcule la tendance temporelle des détections."""
        cache_key = self._generate_cache_key(layer_id, bbox, zoom)
        
        with self._cache_lock:
            if cache_key not in self._detection_cache:
                return 'stable'
            
            cache_entries = list(self._detection_cache[cache_key])
            if len(cache_entries) < 2:
                return 'stable'
            
            # Comparer avec la détection précédente
            previous_count = cache_entries[-1].stats.get('total_count', 0)
            
            if current_count > previous_count * 1.1:  # +10%
                return 'increasing'
            elif current_count < previous_count * 0.9:  # -10%
                return 'decreasing'
            else:
                return 'stable'

    def _compare_temporal_detections(self, layer_id: str, bbox: Tuple, zoom: int, current_detections: List[Dict], detailed: bool = True) -> Dict:
        """Compare les détections actuelles avec les détections historiques.

        Args:
            layer_id: ID de la couche
            bbox: Bounding box (lng_min, lat_min, lng_max, lat_max)
            zoom: Niveau de zoom
            current_detections: Détections actuelles
            detailed: Si True, calcule les métriques avancées (matching spatial, clusters, score)

        Returns:
            Dict avec les clés standard (has_history, comparison_available, changes, summary)
            et les nouvelles clés (metrics, spatial_analysis, object_tracking, severity_score)
            si detailed=True et comparison_available=True.
        """
        cache_key = self._generate_cache_key(layer_id, bbox, zoom)
        comparison = {
            'has_history': False,
            'comparison_available': False,
            'changes': [],
            'summary': ''
        }

        with self._cache_lock:
            if cache_key not in self._detection_cache or len(self._detection_cache[cache_key]) < 1:
                return comparison

            comparison['has_history'] = True
            latest_record = self._detection_cache[cache_key][-1]
            previous_detections = latest_record.detections

            if not previous_detections:
                return comparison

            comparison['comparison_available'] = True

            # Comparer les classes détectées
            current_classes = set(d['class'] for d in current_detections)
            previous_classes = set(d['class'] for d in previous_detections)

            new_classes = current_classes - previous_classes
            lost_classes = previous_classes - current_classes

            if new_classes:
                comparison['changes'].append(f"Nouvelles classes détectées: {', '.join(new_classes)}")
            if lost_classes:
                comparison['changes'].append(f"Classes disparues: {', '.join(lost_classes)}")

            # Comparer les nombres totaux
            if len(current_detections) != len(previous_detections):
                diff = len(current_detections) - len(previous_detections)
                comparison['changes'].append(f"Différence de nombre: {diff} ({'augmentation' if diff > 0 else 'diminution'})")

            # Générer un résumé
            if comparison['changes']:
                comparison['summary'] = f"Changements détectés: {len(comparison['changes'])} modifications"
            else:
                comparison['summary'] = "Aucun changement significatif détecté"

        # Si detailed est True et nous avons des détections à comparer, calculer les métriques avancées
        if detailed and comparison['comparison_available']:
            try:
                # Récupérer les métriques des détections précédentes (peuvent être absentes pour les anciens enregistrements)
                previous_metrics = latest_record.detection_metrics
                if previous_metrics is None:
                    previous_metrics = self._calculate_detection_metrics(previous_detections)
                current_metrics = self._calculate_detection_metrics(current_detections)

                # 1. Matching spatial des objets individuels
                matching_result = self._match_objects_spatially(previous_detections, current_detections, previous_metrics, current_metrics)

                # 2. Métriques par classe
                class_metrics = {}
                all_classes = set(d['class'] for d in previous_detections + current_detections)
                for cls in all_classes:
                    prev_class = [d for d in previous_detections if d['class'] == cls]
                    curr_class = [d for d in current_detections if d['class'] == cls]
                    prev_conf = [d['confidence'] for d in prev_class]
                    curr_conf = [d['confidence'] for d in curr_class]
                    class_metrics[cls] = {
                        'count_change': len(curr_class) - len(prev_class),
                        'confidence_change': (sum(curr_conf)/len(curr_conf) if curr_conf else 0) - (sum(prev_conf)/len(prev_conf) if prev_conf else 0),
                        'density_change': 0.0  # placeholder
                    }

                # 3. Analyse spatiale avancée
                spatial_previous = self._calculate_spatial_metrics(previous_detections, previous_metrics)
                spatial_current = self._calculate_spatial_metrics(current_detections, current_metrics)

                # 4. Calcul du score de sévérité (0-1)
                severity_score = self._calculate_severity_score(
                    len(previous_detections), len(current_detections),
                    len(new_classes), len(lost_classes),
                    spatial_previous, spatial_current,
                    matching_result
                )

                # 5. Ajouter les nouvelles clés au dictionnaire de comparaison
                comparison['metrics'] = {
                    'class_metrics': class_metrics,
                    'total_count_change': len(current_detections) - len(previous_detections),
                    'avg_confidence_change': (
                        sum(d['confidence'] for d in current_detections)/len(current_detections) if current_detections else 0
                    ) - (
                        sum(d['confidence'] for d in previous_detections)/len(previous_detections) if previous_detections else 0
                    )
                }
                comparison['spatial_analysis'] = {
                    'previous': spatial_previous,
                    'current': spatial_current,
                    'changes': {
                        'spread_change': spatial_current.get('spread', 0) - spatial_previous.get('spread', 0),
                        'cluster_count_change': spatial_current.get('cluster_count', 0) - spatial_previous.get('cluster_count', 0)
                    }
                }
                comparison['object_tracking'] = matching_result
                comparison['severity_score'] = severity_score
                comparison['raw_comparison'] = {  # Pour référence
                    'previous_count': len(previous_detections),
                    'current_count': len(current_detections),
                    'new_classes': list(new_classes),
                    'lost_classes': list(lost_classes)
                }
            except Exception as e:
                logger.warning(f"[YOLO] Erreur lors du calcul des métriques détaillées: {e}")
                # En cas d'erreur, on garde la comparaison de base

        return comparison

    def _store_detection_record(self, layer_id: str, bbox: Tuple, zoom: int, detections: List[Dict], stats: Dict, detection_metrics: Optional[List[Dict[str, Any]]] = None):
        """Stocke un enregistrement de détection dans le cache avec nettoyage automatique."""
        cache_key = self._generate_cache_key(layer_id, bbox, zoom)
        # Calculer les métriques si non fournies
        if detection_metrics is None:
            detection_metrics = self._calculate_detection_metrics(detections)
        record = DetectionRecord(
            timestamp=time.time(),
            layer_id=layer_id,
            bbox=bbox,
            zoom=zoom,
            detections=detections,
            stats=stats,
            detection_metrics=detection_metrics
        )
        
        with self._cache_lock:
            # Nettoyer les entrées expirées
            self._cleanup_expired_records(cache_key)
            
            # Ajouter le nouvel enregistrement
            self._detection_cache[cache_key].append(record)
            
            # Mettre à jour les statistiques
            self._stats['total_detections'] += 1
            self._update_memory_usage()

    def _cleanup_expired_records(self, cache_key: str):
        """Nettoie les enregistrements expirés du cache."""
        current_time = time.time()
        cache_deque = self._detection_cache[cache_key]
        
        # Filtrer les enregistrements expirés
        valid_records = deque(maxlen=cache_deque.maxlen)
        for record in cache_deque:
            if current_time - record.timestamp <= self._cache_ttl:
                valid_records.append(record)
        
        self._detection_cache[cache_key] = valid_records

    def _generate_cache_key(self, layer_id: str, bbox: Tuple, zoom: int) -> str:
        """Génère une clé de cache unique pour une combinaison couche/bbox/zoom."""
        bbox_str = f"{bbox[0]:.6f},{bbox[1]:.6f},{bbox[2]:.6f},{bbox[3]:.6f}"
        return f"{layer_id}:{bbox_str}:{zoom}"

    def _update_memory_usage(self):
        """Met à jour l'estimation de l'utilisation mémoire du cache."""
        total_size = 0
        for cache_deque in self._detection_cache.values():
            for record in cache_deque:
                # Estimation grossière de la taille mémoire
                total_size += len(str(record.detections)) + len(str(record.stats))
        
        self._stats['memory_usage'] = total_size

    def get_cache_stats(self) -> Dict:
        """Retourne les statistiques du cache."""
        with self._cache_lock:
            total_records = sum(len(deque) for deque in self._detection_cache.values())
            return {
                'total_records': total_records,
                'cache_keys': len(self._detection_cache),
                'cache_hits': self._stats['cache_hits'],
                'cache_misses': self._stats['cache_misses'],
                'hit_rate': self._stats['cache_hits'] / max(self._stats['cache_hits'] + self._stats['cache_misses'], 1),
                'memory_usage_bytes': self._stats['memory_usage'],
                'total_detections': self._stats['total_detections']
            }

    def get_detection_history(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int, limit: int = 10) -> List[DetectionRecord]:
        """Récupère l'historique des détections pour une zone spécifique."""
        cache_key = self._generate_cache_key(layer_id, bbox, zoom)
        with self._cache_lock:
            if cache_key not in self._detection_cache:
                return []
            records = list(self._detection_cache[cache_key])
            # Filtrer les enregistrements expirés (normalement déjà nettoyés)
            current_time = time.time()
            valid_records = [r for r in records if current_time - r.timestamp <= self._cache_ttl]
            # Retourner les plus récents en premier, limité
            valid_records.sort(key=lambda r: r.timestamp, reverse=True)
            return valid_records[:limit]

    def compare_detections(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int, timestamp1: float, timestamp2: float) -> Optional[Dict[str, Any]]:
        """Compare deux détections à des timestamps spécifiques."""
        cache_key = self._generate_cache_key(layer_id, bbox, zoom)
        with self._cache_lock:
            if cache_key not in self._detection_cache:
                return None
            records = list(self._detection_cache[cache_key])
            # Trouver les enregistrements les plus proches des timestamps demandés
            def find_closest_record(target_ts):
                closest = None
                min_diff = float('inf')
                for r in records:
                    diff = abs(r.timestamp - target_ts)
                    if diff < min_diff:
                        min_diff = diff
                        closest = r
                return closest
            record1 = find_closest_record(timestamp1)
            record2 = find_closest_record(timestamp2)
            if not record1 or not record2:
                return None
            # Utiliser la comparaison temporelle détaillée
            return self._compare_temporal_detections(
                layer_id, bbox, zoom, record2.detections, detailed=True
            )

    def detect_sentinel2(
        self,
        bbox_str: str,
        date: Optional[str] = None,
        max_cloud: int = 20,
        image_acquisition=None
    ) -> Dict:
        """
        Détecte des objets sur une vraie image Sentinel-2 (via Copernicus).

        Différence avec detect_in_bounds :
        - Utilise une image satellite réelle (Sentinel-2 L2A) au lieu de tuiles XYZ
        - Résolution 10m (vs ~1-15m pour les tuiles commerciales)
        - Bandes spectrales réelles (RGB extrait du quicklook Sentinel-2)

        Args:
            bbox_str: "lon_min,lat_min,lon_max,lat_max"
            date: date cible YYYY-MM-DD (défaut: aujourd'hui)
            max_cloud: couverture nuageuse max % (défaut: 20)
            image_acquisition: instance de ImageAcquisitionService (requis)

        Returns:
            Dict {detections, statistics, temporal_comparison, timestamp,
                  image_source, sentinel2_metadata}
        """
        try:
            from PIL import Image
        except ImportError:
            raise ImportError("Pillow requis — exécutez: pip install Pillow")

        if image_acquisition is None:
            raise ValueError("image_acquisition requis — passez une instance de ImageAcquisitionService")

        # --- Parser le bbox ---
        try:
            parts = [float(p.strip()) for p in bbox_str.split(',')]
            if len(parts) != 4:
                raise ValueError(f"bbox_str invalide: {bbox_str}")
            lon_min, lat_min, lon_max, lat_max = parts
            bbox = (lon_min, lat_min, lon_max, lat_max)
        except Exception as e:
            raise ValueError(f"Impossible de parser bbox '{bbox_str}': {e}")

        # --- Chercher la meilleure image Sentinel-2 ---
        logger.info(f"[YOLO_S2] Recherche image Sentinel-2 pour {bbox_str}, date={date or 'récent'}")
        image_array = image_acquisition.get_best_image(bbox, date, max_cloud=max_cloud)

        if image_array is None:
            logger.warning("[YOLO_S2] Aucune image Sentinel-2 disponible, fallback tile assembly")
            # Fallback : utiliser le tile assembly classique avec ESRI
            fallback_result = self.detect_in_bounds(
                layer_id='esri_world_imagery',
                bbox_str=bbox_str,
                zoom=14,
                date=date
            )
            fallback_result['image_source'] = 'fallback_tile_assembly'
            fallback_result['sentinel2_metadata'] = {
                'available': False,
                'reason': 'Aucune image Sentinel-2 disponible dans la fenêtre temporelle'
            }
            return fallback_result

        # --- Préparer l'image pour YOLO ---
        # Redimensionner à 640x640 (taille d'entrée YOLO)
        pil_img = Image.fromarray(image_array)
        pil_img = pil_img.resize((640, 640), Image.LANCZOS)

        # --- Lancer YOLO ---
        model = self.get_model()
        results = model(pil_img, verbose=False)

        # --- Convertir pixels → lat/lng ---
        lng_per_pixel = (lon_max - lon_min) / 640
        lat_per_pixel = (lat_max - lat_min) / 640

        detections = []
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                cls_id = int(box.cls[0])
                cls_name = model.names[cls_id]

                if cls_name not in RELEVANT_CLASSES:
                    continue

                conf = float(box.conf[0])
                if conf < 0.3:
                    continue

                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]

                det_lon_min = lon_min + x1 * lng_per_pixel
                det_lon_max = lon_min + x2 * lng_per_pixel
                det_lat_max = lat_max - y1 * lat_per_pixel
                det_lat_min = lat_max - y2 * lat_per_pixel

                detections.append({
                    'class': cls_name,
                    'label': VHR10_LABELS_FR.get(cls_name, cls_name),
                    'confidence': round(conf, 3),
                    'lat_min': round(det_lat_min, 6),
                    'lng_min': round(det_lon_min, 6),
                    'lat_max': round(det_lat_max, 6),
                    'lng_max': round(det_lon_max, 6)
                })

        # --- Métriques et statistiques ---
        detection_metrics = self._calculate_detection_metrics(detections)
        stats = self._calculate_statistics(detections, 'sentinel2', bbox, zoom=14)
        comparison = self._compare_temporal_detections(
            'sentinel2', bbox, 14, detections, detailed=True
        )

        # --- Stocker dans l'historique ---
        self._store_detection_record('sentinel2', bbox, 14, detections, stats, detection_metrics)

        logger.info(
            f"[YOLO_S2] {len(detections)} détection(s) sur image Sentinel-2 "
            f"(confiance moy: {stats.get('avg_confidence', 0):.3f})"
        )

        return {
            'detections': detections,
            'statistics': stats,
            'temporal_comparison': comparison,
            'timestamp': time.time(),
            'image_source': 'sentinel2_copernicus',
            'sentinel2_metadata': {
                'available': True,
                'resolution': '10m',
                'processing_level': 'L2A',
                'bbox': bbox,
                'date': date or 'auto'
            }
        }

    def clear_cache(self):
        """Nettoie complètement le cache des détections."""
        with self._cache_lock:
            self._detection_cache.clear()
            # Réinitialiser toutes les statistiques
            self._stats['total_detections'] = 0
            self._stats['cache_hits'] = 0
            self._stats['cache_misses'] = 0
            self._stats['memory_usage'] = 0
        logger.info("[YOLO] Cache des détections vidé et statistiques réinitialisées")

    def _get_layer_url_template(self, layer_id: str, zoom: int, layer_catalog,
                               date: str = None) -> str:
        """Obtient l'URL template XYZ d'une couche pour le téléchargement."""
        if layer_catalog and layer_id:
            try:
                layers = layer_catalog.get_all_layers()
                if layer_id in layers:
                    layer = layers[layer_id]

                    # Couche XYZ directe
                    if layer.get('url_template'):
                        return layer['url_template']

                    # Couche GIBS WMTS → construire URL WMTS avec les bonnes clés
                    if layer.get('type') == 'gibs_wmts':
                        product = layer.get('gibs_product', '')
                        # Clés correctes du catalogue : gibs_tilematrixset et gibs_format
                        tilematrixset = layer.get('gibs_tilematrixset', 'GoogleMapsCompatible_Level9')
                        fmt = layer.get('gibs_format', 'jpg')
                        # Utiliser la date fournie ou hier par défaut
                        if date and layer.get('date_support', True):
                            tile_date = date
                        else:
                            tile_date = (
                                datetime.date.today() - datetime.timedelta(days=1)
                            ).strftime('%Y-%m-%d')
                        return (
                            f"https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/"
                            f"{product}/default/{tile_date}/{tilematrixset}"
                            f"/{{z}}/{{y}}/{{x}}.{fmt}"
                        )
            except Exception as e:
                logger.warning(f"[YOLO] Erreur lecture catalogue pour {layer_id}: {e}")

        # Fallback OSM
        return "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


# ============================================================================
# Modèle VHR-10 — 10 classes spécialisées imagerie satellite (vue nadir)
# Remplace le COCO générique (vue au sol, inadapté satellite)
# Source : bluelabel/satellite-equipment-detection-yolov8n-vhr10
# ============================================================================

VHR10_MODEL_REPO = 'bluelabel/satellite-equipment-detection-yolov8n-vhr10'
VHR10_MODEL_FILENAME = 'best.pt'
VHR10_MODEL_LOCAL = 'yolov8n-vhr10.pt'  # Nom local dans models/

# Toutes les classes VHR-10 sont pertinentes (pas de filtrage)
VHR10_CLASSES = {
    'airplane', 'ship', 'storage_tank', 'baseball_diamond',
    'tennis_court', 'basketball_court', 'ground_track_field',
    'harbor', 'bridge', 'vehicle'
}

# Labels FR pour affichage frontend
VHR10_LABELS_FR = {
    'airplane': 'Avion',
    'ship': 'Navire',
    'storage_tank': 'Réservoir',
    'baseball_diamond': 'Terrain de baseball',
    'tennis_court': 'Court de tennis',
    'basketball_court': 'Terrain de basket',
    'ground_track_field': 'Piste d\'athlétisme',
    'harbor': 'Port',
    'bridge': 'Pont',
    'vehicle': 'Véhicule'
}

RELEVANT_CLASSES = VHR10_CLASSES


def _lng_lat_to_tile(lng: float, lat: float, zoom: int):
    """Convertit (lng, lat) en (x, y) de tuile slippy map."""
    lat_rad = math.radians(lat)
    n = 2 ** zoom
    x = int((lng + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    # Clamp aux bornes valides
    x = max(0, min(n - 1, x))
    y = max(0, min(n - 1, y))
    return x, y


def _tile_to_lng_lat(x: int, y: int, zoom: int):
    """Convertit (x, y) de tuile en (lng, lat) du coin NW de la tuile."""
    n = 2 ** zoom
    lng = x / n * 360.0 - 180.0
    lat_rad = math.atan(math.sinh(math.pi * (1 - 2 * y / n)))
    lat = math.degrees(lat_rad)
    return lng, lat