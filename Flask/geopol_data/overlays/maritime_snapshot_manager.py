# Flask/geopol_data/overlays/maritime_snapshot_manager.py
"""
Gestionnaire de snapshots pour les données de trafic maritime
Permet de capturer et stocker des instantanés de trafic maritime
"""

import os
import json
import sqlite3
from datetime import datetime
from typing import List, Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)


class MaritimeSnapshotManager:
    """
    Gestionnaire de snapshots pour le trafic maritime
    """

    def __init__(self, db_path: str = None):
        """
        Initialise le gestionnaire de snapshots

        Args:
            db_path: Chemin vers la base de données SQLite
                    Si None, utilise un fichier par défaut
        """
        if db_path is None:
            # Chemin par défaut dans le dossier de données
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            data_dir = os.path.join(base_dir, 'static', 'data')
            os.makedirs(data_dir, exist_ok=True)
            db_path = os.path.join(data_dir, 'maritime_snapshots.db')

        self.db_path = db_path
        self._initialize_database()

        logger.info(f"MaritimeSnapshotManager initialized with DB: {self.db_path}")

    def _initialize_database(self):
        """Initialise la base de données SQLite"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # Créer la table des snapshots
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS maritime_snapshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        description TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        bbox TEXT,
                        source TEXT,
                        metadata TEXT,
                        file_path TEXT UNIQUE NOT NULL
                    )
                ''')

                # Créer la table des données (optionnelle - pour les métadonnées)
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS snapshot_data (
                        snapshot_id INTEGER,
                        ship_name TEXT,
                        mmsi TEXT,
                        ship_type TEXT,
                        latitude REAL,
                        longitude REAL,
                        speed REAL,
                        course REAL,
                        destination TEXT,
                        flag TEXT,
                        FOREIGN KEY (snapshot_id) REFERENCES maritime_snapshots (id)
                    )
                ''')

                conn.commit()

            logger.info("Database initialized successfully")
        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            raise

    def create_snapshot(self, geojson_data: Dict[str, Any],
                       name: str = None,
                       description: str = None,
                       bbox: str = None,
                       source: str = "manual") -> Dict[str, Any]:
        """
        Crée un nouveau snapshot de trafic maritime

        Args:
            geojson_data: Données GeoJSON à sauvegarder
            name: Nom du snapshot (optionnel)
            description: Description du snapshot (optionnel)
            bbox: Bounding box utilisée (optionnel)
            source: Source des données (ex: "marinetraffic", "manual", "user_upload")

        Returns:
            Dict avec les métadonnées du snapshot créé
        """
        try:
            # Générer un nom par défaut si non fourni
            if name is None:
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                name = f"Maritime Snapshot - {timestamp}"

            # Préparer les métadonnées
            metadata = {
                'feature_count': len(geojson_data.get('features', [])),
                'timestamp': geojson_data.get('timestamp', datetime.utcnow().isoformat()),
                'source': source,
                'user_agent': 'Geopol-Data Snapshot Manager'
            }

            # Sauvegarder le GeoJSON dans un fichier
            file_name = f"snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.geojson"
            file_path = self._save_geojson_file(file_name, geojson_data)

            # Sauvegarder dans la base de données
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                cursor.execute('''
                    INSERT INTO maritime_snapshots
                    (name, description, bbox, source, metadata, file_path)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (
                    name,
                    description,
                    bbox,
                    source,
                    json.dumps(metadata),
                    file_path
                ))

                snapshot_id = cursor.lastrowid

                # Sauvegarder les données dans la table snapshot_data
                self._save_snapshot_data(cursor, snapshot_id, geojson_data)

                conn.commit()

            logger.info(f"Snapshot created: {name} (ID: {snapshot_id})")

            return {
                'success': True,
                'snapshot_id': snapshot_id,
                'name': name,
                'file_path': file_path,
                'feature_count': metadata['feature_count'],
                'created_at': datetime.utcnow().isoformat()
            }
        except Exception as e:
            logger.error(f"Error creating snapshot: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'error': str(e)
            }

    def _save_geojson_file(self, file_name: str, geojson_data: Dict[str, Any]) -> str:
        """
        Sauvegarde les données GeoJSON dans un fichier

        Args:
            file_name: Nom du fichier
            geojson_data: Données à sauvegarder

        Returns:
            Chemin complet vers le fichier sauvegardé
        """
        try:
            # Créer le dossier si nécessaire
            base_dir = os.path.dirname(self.db_path)
            snapshots_dir = os.path.join(base_dir, 'maritime_snapshots')
            os.makedirs(snapshots_dir, exist_ok=True)

            file_path = os.path.join(snapshots_dir, file_name)

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(geojson_data, f, ensure_ascii=False, indent=2)

            logger.info(f"GeoJSON saved to: {file_path}")
            return file_path
        except Exception as e:
            logger.error(f"Error saving GeoJSON file: {e}")
            raise

    def _save_snapshot_data(self, cursor, snapshot_id: int, geojson_data: Dict[str, Any]):
        """
        Sauvegarde les données des navires dans la base de données

        Args:
            cursor: Curseur SQLite
            snapshot_id: ID du snapshot
            geojson_data: Données GeoJSON
        """
        try:
            features = geojson_data.get('features', [])

            for feature in features:
                props = feature.get('properties', {})
                geom = feature.get('geometry', {})
                coords = geom.get('coordinates', []) if geom.get('type') == 'Point' else []

                cursor.execute('''
                    INSERT INTO snapshot_data
                    (snapshot_id, ship_name, mmsi, ship_type, latitude, longitude,
                     speed, course, destination, flag)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    snapshot_id,
                    props.get('name'),
                    props.get('mmsi'),
                    props.get('ship_type'),
                    coords[1] if len(coords) >= 2 else None,  # latitude
                    coords[0] if len(coords) >= 2 else None,  # longitude
                    self._parse_speed(props.get('speed')),
                    self._parse_course(props.get('course')),
                    props.get('destination'),
                    props.get('flag')
                ))
        except Exception as e:
            logger.error(f"Error saving snapshot data: {e}")
            raise

    def _parse_speed(self, speed_str: str) -> Optional[float]:
        """Parse la vitesse depuis une chaîne"""
        if not speed_str:
            return None
        try:
            # Extraire le nombre (ex: "15.5 knots" -> 15.5)
            return float(speed_str.split()[0])
        except:
            return None

    def _parse_course(self, course_str: str) -> Optional[float]:
        """Parse le cap depuis une chaîne"""
        if not course_str:
            return None
        try:
            # Extraire le nombre (ex: "270.0°" -> 270.0)
            return float(course_str.split('°')[0])
        except:
            return None

    def list_snapshots(self, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Liste tous les snapshots sauvegardés

        Args:
            limit: Nombre maximum de snapshots à retourner

        Returns:
            Liste de dictionnaires avec les métadonnées des snapshots
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row  # Pour accéder par nom de colonne
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT * FROM maritime_snapshots
                    ORDER BY created_at DESC
                    LIMIT ?
                ''', (limit,))

                snapshots = []
                for row in cursor.fetchall():
                    metadata = json.loads(row['metadata']) if row['metadata'] else {}

                    snapshots.append({
                        'id': row['id'],
                        'name': row['name'],
                        'description': row['description'],
                        'created_at': row['created_at'],
                        'bbox': row['bbox'],
                        'source': row['source'],
                        'feature_count': metadata.get('feature_count', 0),
                        'file_path': row['file_path'],
                        'metadata': metadata
                    })

                return snapshots
        except Exception as e:
            logger.error(f"Error listing snapshots: {e}")
            return []

    def get_snapshot(self, snapshot_id: int) -> Optional[Dict[str, Any]]:
        """
        Récupère un snapshot spécifique

        Args:
            snapshot_id: ID du snapshot

        Returns:
            Dict avec les données du snapshot ou None si non trouvé
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT * FROM maritime_snapshots
                    WHERE id = ?
                ''', (snapshot_id,))

                row = cursor.fetchone()
                if not row:
                    return None

                # Charger les données GeoJSON depuis le fichier
                geojson_data = self._load_geojson_file(row['file_path'])

                metadata = json.loads(row['metadata']) if row['metadata'] else {}

                return {
                    'id': row['id'],
                    'name': row['name'],
                    'description': row['description'],
                    'created_at': row['created_at'],
                    'bbox': row['bbox'],
                    'source': row['source'],
                    'geojson': geojson_data,
                    'metadata': metadata
                }
        except Exception as e:
            logger.error(f"Error getting snapshot {snapshot_id}: {e}")
            return None

    def _load_geojson_file(self, file_path: str) -> Dict[str, Any]:
        """
        Charge les données GeoJSON depuis un fichier

        Args:
            file_path: Chemin vers le fichier

        Returns:
            Données GeoJSON
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading GeoJSON file {file_path}: {e}")
            raise

    def delete_snapshot(self, snapshot_id: int) -> bool:
        """
        Supprime un snapshot

        Args:
            snapshot_id: ID du snapshot à supprimer

        Returns:
            True si succès, False sinon
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # Récupérer le chemin du fichier
                cursor.execute('''
                    SELECT file_path FROM maritime_snapshots
                    WHERE id = ?
                ''', (snapshot_id,))

                row = cursor.fetchone()
                if not row:
                    return False

                # row est un tuple, pas un dict
                file_path = row[0]

                # Supprimer de la base de données
                cursor.execute('''
                    DELETE FROM snapshot_data
                    WHERE snapshot_id = ?
                ''', (snapshot_id,))

                cursor.execute('''
                    DELETE FROM maritime_snapshots
                    WHERE id = ?
                ''', (snapshot_id,))

                # Supprimer le fichier
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logger.info(f"Deleted file: {file_path}")

                conn.commit()

                logger.info(f"Snapshot deleted: {snapshot_id}")
                return True
        except Exception as e:
            logger.error(f"Error deleting snapshot {snapshot_id}: {e}")
            import traceback
            traceback.print_exc()
            conn.rollback()
            return False

    def get_snapshot_count(self) -> int:
        """
        Retourne le nombre total de snapshots

        Returns:
            Nombre de snapshots
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM maritime_snapshots')
                return cursor.fetchone()[0]
        except Exception as e:
            logger.error(f"Error getting snapshot count: {e}")
            return 0

    def search_snapshots(self, query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """
        Recherche des snapshots par nom ou description

        Args:
            query: Terme de recherche
            limit: Nombre maximum de résultats

        Returns:
            Liste de snapshots correspondants
        """
        try:
            search_term = f"%{query}%"

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                cursor.execute('''
                    SELECT * FROM maritime_snapshots
                    WHERE name LIKE ? OR description LIKE ?
                    ORDER BY created_at DESC
                    LIMIT ?
                ''', (search_term, search_term, limit))

                snapshots = []
                for row in cursor.fetchall():
                    metadata = json.loads(row['metadata']) if row['metadata'] else {}

                    snapshots.append({
                        'id': row['id'],
                        'name': row['name'],
                        'description': row['description'],
                        'created_at': row['created_at'],
                        'feature_count': metadata.get('feature_count', 0)
                    })

                return snapshots
        except Exception as e:
            logger.error(f"Error searching snapshots: {e}")
            return []

    def get_snapshot_stats(self) -> Dict[str, Any]:
        """
        Retourne des statistiques sur les snapshots

        Returns:
            Dictionnaire de statistiques
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                # Nombre total
                cursor.execute('SELECT COUNT(*) FROM maritime_snapshots')
                total_count = cursor.fetchone()[0]

                # Nombre par source
                cursor.execute('SELECT source, COUNT(*) as count FROM maritime_snapshots GROUP BY source')
                sources = {}
                for row in cursor.fetchall():
                    if row[0] and row[1]:
                        sources[row[0]] = row[1]

                # Nombre total de navires
                cursor.execute('SELECT COUNT(*) FROM snapshot_data')
                ships_row = cursor.fetchone()
                total_ships = ships_row[0] if ships_row else 0

                return {
                    'total_snapshots': total_count,
                    'total_ships': total_ships,
                    'sources': sources,
                    'last_updated': datetime.utcnow().isoformat()
                }
        except Exception as e:
            logger.error(f"Error getting snapshot stats: {e}")
            import traceback
            traceback.print_exc()
            return {}


def get_maritime_snapshot_manager(db_path: str = None) -> MaritimeSnapshotManager:
    """
    Factory pour créer une instance du gestionnaire de snapshots

    Args:
        db_path: Chemin personnalisé vers la base de données

    Returns:
        Instance de MaritimeSnapshotManager
    """
    return MaritimeSnapshotManager(db_path)


if __name__ == '__main__':
    # Test du gestionnaire
    print("Testing MaritimeSnapshotManager...")

    manager = get_maritime_snapshot_manager()

    # Créer un snapshot de test
    test_data = {
        'type': 'FeatureCollection',
        'features': [
            {
                'type': 'Feature',
                'geometry': {
                    'type': 'Point',
                    'coordinates': [5.0, 43.0]
                },
                'properties': {
                    'name': 'Test Ship',
                    'mmsi': '123456789',
                    'ship_type': 'Cargo',
                    'speed': '12.5 knots',
                    'course': '270.0°',
                    'destination': 'Marseille',
                    'flag': 'France'
                }
            }
        ],
        'timestamp': datetime.utcnow().isoformat()
    }

    result = manager.create_snapshot(test_data, name="Test Snapshot")
    print(f"Created snapshot: {result}")

    # Lister les snapshots
    snapshots = manager.list_snapshots()
    print(f"Snapshots count: {len(snapshots)}")

    # Récupérer un snapshot
    if snapshots:
        snapshot = manager.get_snapshot(snapshots[0]['id'])
        print(f"Retrieved snapshot: {snapshot['name']} with {len(snapshot['geojson']['features'])} features")

    print("All tests passed!")
