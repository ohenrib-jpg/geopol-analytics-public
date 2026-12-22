"""
Flask/modules/auth/map_profiles_service.py
Profils de carte personnalisés d'un compte : un profil = un nom + l'ensemble des couches cochées.

Décision (audit /map, chantier « profils réservés aux comptes ») : les lots intégrés de /map (Veille,
Sécurité, …) restent ouverts à tous ; enregistrer SA sélection est une fonction de compte. Les profils
sont donc stockés PAR UTILISATEUR (table user_map_profiles, créée avec les autres tables de comptes dans
models.py) et non plus dans le fichier partagé du serveur, où n'importe quel visiteur pouvait écrire.

Les couches sont les clés LOGIQUES de static/js/layer_batches.js (`LayerBatches.LAYERS`), pas des identifiants
de cases à cocher : un profil enregistré en 2D s'applique aussi en 3D. MAP_LAYER_KEYS doit rester identique à
cette table (un test le vérifie).
"""

import json
import logging
import re
import sqlite3
from datetime import datetime
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_PROFILES_PER_USER = 10
MAX_NAME_LEN = 40

# Miroir de LayerBatches.LAYERS (static/js/layer_batches.js) — vérifié par test_map_profiles.py
MAP_LAYER_KEYS = (
    'entities', 'narratives', 'osome', 'conflicts', 'local_conflicts', 'rss_geo', 'market', 'climate',
    'earthquakes', 'lightning', 'sdr', 'air', 'maritime', 'cables', 'fires', 'nightlights', 'modis',
)

_CONTROL_CHARS = re.compile(r'[\x00-\x1f\x7f]')


def validate_profile(name, layers) -> Tuple[bool, object]:
    """Valide et normalise un profil. Retourne (True, (nom, [couches])) ou (False, message d'erreur)."""
    if not isinstance(name, str):
        return False, 'Nom de profil requis'
    clean = ' '.join(_CONTROL_CHARS.sub(' ', name).split())
    if not clean:
        return False, 'Nom de profil requis'
    if len(clean) > MAX_NAME_LEN:
        return False, f'Nom trop long ({MAX_NAME_LEN} caractères maximum)'
    if not isinstance(layers, list):
        return False, "Champ 'layers' : liste de couches attendue"
    unknown = [l for l in layers if not isinstance(l, str) or l not in MAP_LAYER_KEYS]
    if unknown:
        return False, f"Couche inconnue : {unknown[0] if isinstance(unknown[0], str) else '?'}"
    ordered = [k for k in MAP_LAYER_KEYS if k in layers]          # ordre stable, sans doublon
    if not ordered:
        return False, 'Aucune couche sélectionnée : cochez au moins une couche avant d\'enregistrer'
    return True, (clean, ordered)


class UserMapProfilesService:
    """CRUD des profils de carte d'un compte. PostgreSQL-aware : db_manager ou db_path (SQLite)."""

    def __init__(self, db_path: str = None, db_manager=None):
        self._db_manager = db_manager
        self.db_path = db_path
        self._is_pg = bool(db_manager and getattr(db_manager, 'db_path', 'x') is None)

    def _connect(self):
        if self._db_manager:
            return self._db_manager.get_connection()
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _exec(self, conn, sql, params=()):
        if self._is_pg:
            cur = conn.cursor()
            cur.execute(sql.replace('?', '%s'), params)
            return cur
        return conn.execute(sql, params)

    def _rows(self, cur) -> List[dict]:
        if self._is_pg:
            cols = [d[0] for d in cur.description] if cur.description else []
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def _to_profile(row: dict) -> dict:
        try:
            layers = json.loads(row.get('layers_json') or '[]')
        except (TypeError, ValueError):
            layers = []
        return {'id': row['id'], 'name': row['name'], 'layers': [l for l in layers if l in MAP_LAYER_KEYS],
                'created_at': str(row.get('created_at') or ''), 'updated_at': str(row.get('updated_at') or '')}

    def list_profiles(self, user_id: int) -> List[dict]:
        try:
            conn = self._connect()
            cur = self._exec(conn, "SELECT * FROM user_map_profiles WHERE user_id = ? ORDER BY name", (user_id,))
            rows = self._rows(cur)
            conn.close()
            return [self._to_profile(r) for r in rows]
        except Exception as e:
            logger.error(f"[MAP-PROFILES] list_profiles({user_id}): {e}")
            return []

    def save_profile(self, user_id: int, name, layers) -> dict:
        """Crée ou remplace (même nom) un profil. {'ok': True, 'profile': {...}, 'created': bool} ou {'ok': False, 'error', 'status'}."""
        ok, res = validate_profile(name, layers)
        if not ok:
            return {'ok': False, 'error': res, 'status': 400}
        clean, ordered = res
        now = datetime.utcnow().isoformat()
        try:
            conn = self._connect()
            cur = self._exec(conn, "SELECT id FROM user_map_profiles WHERE user_id = ? AND name = ?", (user_id, clean))
            existing = self._rows(cur)
            if existing:
                pid = existing[0]['id']
                self._exec(conn, "UPDATE user_map_profiles SET layers_json = ?, updated_at = ? WHERE id = ? AND user_id = ?",
                           (json.dumps(ordered), now, pid, user_id))
                created = False
            else:
                cur = self._exec(conn, "SELECT COUNT(*) AS n FROM user_map_profiles WHERE user_id = ?", (user_id,))
                if self._rows(cur)[0]['n'] >= MAX_PROFILES_PER_USER:
                    conn.close()
                    return {'ok': False, 'status': 409,
                            'error': f"Trop de profils enregistrés (limite : {MAX_PROFILES_PER_USER}) — supprimez-en un"}
                self._exec(conn, "INSERT INTO user_map_profiles (user_id, name, layers_json, created_at, updated_at) "
                                 "VALUES (?, ?, ?, ?, ?)", (user_id, clean, json.dumps(ordered), now, now))
                cur = self._exec(conn, "SELECT id FROM user_map_profiles WHERE user_id = ? AND name = ?", (user_id, clean))
                pid = self._rows(cur)[0]['id']
                created = True
            conn.commit()
            conn.close()
            return {'ok': True, 'created': created,
                    'profile': {'id': pid, 'name': clean, 'layers': ordered, 'updated_at': now}}
        except Exception as e:
            logger.error(f"[MAP-PROFILES] save_profile({user_id}): {e}")
            return {'ok': False, 'error': 'Erreur base de données', 'status': 500}

    def delete_profile(self, user_id: int, profile_id: int) -> bool:
        """Supprime un profil (vérifie l'appartenance). False si absent ou appartenant à un autre compte."""
        try:
            conn = self._connect()
            cur = self._exec(conn, "SELECT id FROM user_map_profiles WHERE id = ? AND user_id = ?", (profile_id, user_id))
            if not self._rows(cur):
                conn.close()
                return False
            self._exec(conn, "DELETE FROM user_map_profiles WHERE id = ? AND user_id = ?", (profile_id, user_id))
            conn.commit()
            conn.close()
            return True
        except Exception as e:
            logger.error(f"[MAP-PROFILES] delete_profile({user_id}, {profile_id}): {e}")
            return False
