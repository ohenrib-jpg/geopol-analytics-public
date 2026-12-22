"""Une donnée périmée servie par le cache économique est étiquetée, et journalisée au niveau INFO (audit fonctionnel,
lot 5).

Journal du serveur (A18) : environ 40 000 « [CACHE] HIT (stale) … » en avertissement en 30 jours dans geopol.service.
La donnée rendue porte déjà `is_fresh: False` et sa date (règle 2) : ce n'est pas une anomalie, et le message noyait les
vrais avertissements. Le test vérifie l'étiquette et le niveau.

Doublure : une base SQLite avec la table `economic_cache` du schéma (Flask/database_pg.py).
"""
import json
import logging
import sqlite3
from datetime import datetime, timedelta

from Flask.economic.utils.cache_manager import CacheManager


class _Db:
    def __init__(self, path):
        self.path = path

    def get_connection(self):
        return sqlite3.connect(self.path)


def test_a_stale_hit_is_labelled_and_logged_as_info(tmp_path, caplog):
    db = _Db(str(tmp_path / 'cache.db'))
    c = db.get_connection()
    c.execute("""CREATE TABLE economic_cache (id INTEGER PRIMARY KEY, cache_key TEXT UNIQUE NOT NULL, data_source TEXT NOT NULL,
                 data_type TEXT NOT NULL, data_value TEXT NOT NULL, metadata TEXT, timestamp TIMESTAMP, expiry_datetime TIMESTAMP NOT NULL,
                 is_fresh INTEGER DEFAULT 1, created_at TIMESTAMP, updated_at TIMESTAMP)""")
    now = datetime.now()
    c.execute("INSERT INTO economic_cache (cache_key, data_source, data_type, data_value, metadata, timestamp, expiry_datetime, created_at) "
              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
              ('index_^FCHI', 'yfinance', 'index', json.dumps({'price': 8352.0}), '{}',
               (now - timedelta(hours=30)).isoformat(sep=' '), (now - timedelta(hours=6)).isoformat(sep=' '), now.isoformat(sep=' ')))
    c.commit()
    c.close()
    caplog.set_level(logging.DEBUG, logger='Flask.economic.utils.cache_manager')
    out = CacheManager(db).get_cached_data('index_^FCHI')
    assert out is not None and out['is_fresh'] is False and out['cached_at']
    stale = [r for r in caplog.records if 'HIT (stale)' in r.getMessage()]
    assert stale and all(r.levelno == logging.INFO for r in stale)
