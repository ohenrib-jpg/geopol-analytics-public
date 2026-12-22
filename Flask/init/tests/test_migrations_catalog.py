"""Migrations de geopol.db : la 003 ne doit plus échouer sur une base où les tables d'autres modules n'existent pas.

Constat en production (partie 28) : sur un geopol.db neuf, la migration 003 échouait à chaque initialisation
(« no such table: main.alerts »), et l'ancien gestionnaire restaurait la base vivante après chaque échec.
"""
import sqlite3

from Flask.init.database_migrations import MigrationManager
from Flask.init import migrations_catalog as catalog

DB = 'geopol.db'
ORIGINAL_INDEX_NAMES = {
    'idx_alerts_active', 'idx_alerts_sensitivity', 'idx_corr_article', 'idx_corr_similar', 'idx_corr_score',
    'idx_kiwisdr_snapshot_timestamp', 'idx_sdr_spectrum_frequency', 'idx_sdr_spectrum_timestamp', 'idx_sdr_activity_stream',
    'idx_sdr_streams_active', 'idx_sdr_streams_frequency', 'idx_travel_advice_history_country', 'idx_travel_advice_scans_date',
    'idx_advisories_history_country', 'idx_advisories_history_changed'}


def manager(tmp_path):
    m = MigrationManager(instance_dir=str(tmp_path))
    catalog.register_all_migrations(m)
    return m


def indexes(path):
    conn = sqlite3.connect(path)
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'")}
    finally:
        conn.close()


def test_the_index_list_is_exactly_the_one_of_the_original_migration():
    assert {name for name, _, _ in catalog.GEOPOL_003_INDICES} == ORIGINAL_INDEX_NAMES
    assert len(catalog.GEOPOL_003_INDICES) == 15


def test_a_fresh_geopol_database_gets_all_three_migrations_and_then_nothing_more_happens(tmp_path):
    m = manager(tmp_path)
    assert m.run_migrations_for_database(DB) is True
    conn = sqlite3.connect(tmp_path / DB)
    assert [r[0] for r in conn.execute('SELECT name FROM migrations ORDER BY name')] == [
        '01_create_base_tables', '02_add_cache_metrics', '03_add_performance_indices']
    conn.close()
    before = (tmp_path / DB).read_bytes()
    for _ in range(3):                                                          # les initialisations suivantes : ni copie, ni écriture
        assert manager(tmp_path).run_migrations_for_database(DB) is True
    assert (tmp_path / DB).read_bytes() == before
    assert list((tmp_path / 'migration_backups').glob('*')) == []


def test_indexes_are_created_only_where_the_table_and_column_exist(tmp_path):
    conn = sqlite3.connect(tmp_path / DB)
    conn.execute('CREATE TABLE alerts (id INTEGER PRIMARY KEY, active INTEGER, sensitivity REAL)')
    conn.execute('CREATE TABLE sdr_streams (id INTEGER PRIMARY KEY, active INTEGER)')               # frequency_khz manque
    conn.execute('CREATE TABLE travel_advice_scans (id INTEGER PRIMARY KEY)')                       # scan_date manque
    conn.commit()
    conn.close()
    assert manager(tmp_path).run_migrations_for_database(DB) is True
    assert indexes(tmp_path / DB) & ORIGINAL_INDEX_NAMES == {'idx_alerts_active', 'idx_alerts_sensitivity', 'idx_sdr_streams_active'}


# Tables et colonnes de la migration d'origine, recopiées à la main (oracle indépendant de la liste du code)
TABLES = {
    'alerts': ['active', 'sensitivity'],
    'article_corroborations': ['article_id', 'similar_article_id', 'similarity_score'],
    'kiwisdr_server_snapshots': ['timestamp'],
    'sdr_spectrum_analysis': ['frequency_id', 'timestamp'],
    'sdr_stream_activity': ['stream_id'],
    'sdr_streams': ['active', 'frequency_khz'],
    'travel_advice_history': ['country'],
    'travel_advice_scans': ['scan_date'],
    'travel_advisories_history': ['country_code', 'changed_at'],
}
EXPECTED = {
    'idx_alerts_active': ('alerts', 'active'), 'idx_alerts_sensitivity': ('alerts', 'sensitivity'),
    'idx_corr_article': ('article_corroborations', 'article_id'), 'idx_corr_similar': ('article_corroborations', 'similar_article_id'),
    'idx_corr_score': ('article_corroborations', 'similarity_score'),
    'idx_kiwisdr_snapshot_timestamp': ('kiwisdr_server_snapshots', 'timestamp'),
    'idx_sdr_spectrum_frequency': ('sdr_spectrum_analysis', 'frequency_id'), 'idx_sdr_spectrum_timestamp': ('sdr_spectrum_analysis', 'timestamp'),
    'idx_sdr_activity_stream': ('sdr_stream_activity', 'stream_id'),
    'idx_sdr_streams_active': ('sdr_streams', 'active'), 'idx_sdr_streams_frequency': ('sdr_streams', 'frequency_khz'),
    'idx_travel_advice_history_country': ('travel_advice_history', 'country'), 'idx_travel_advice_scans_date': ('travel_advice_scans', 'scan_date'),
    'idx_advisories_history_country': ('travel_advisories_history', 'country_code'),
    'idx_advisories_history_changed': ('travel_advisories_history', 'changed_at'),
}


def test_when_every_table_exists_each_index_is_created_on_the_expected_table_and_column(tmp_path):
    conn = sqlite3.connect(tmp_path / DB)
    for table, columns in TABLES.items():
        conn.execute(f'CREATE TABLE {table} (id INTEGER PRIMARY KEY, ' + ', '.join(f'{c} INTEGER' for c in columns) + ')')
    conn.commit()
    conn.close()
    assert manager(tmp_path).run_migrations_for_database(DB) is True
    conn = sqlite3.connect(tmp_path / DB)
    found = {}
    for name, table in conn.execute("SELECT name, tbl_name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'").fetchall():
        if name in ORIGINAL_INDEX_NAMES:
            found[name] = (table, [r[2] for r in conn.execute(f'PRAGMA index_info({name})')])
    conn.close()
    assert found == {name: (table, [column]) for name, (table, column) in EXPECTED.items()}


def test_the_index_helper_reports_what_it_did():
    conn = sqlite3.connect(':memory:')
    cur = conn.cursor()
    cur.execute('CREATE TABLE t (a INTEGER, b INTEGER)')
    assert catalog.create_index_if_possible(cur, 'idx_t_a', 't', 'a') is True
    assert catalog.create_index_if_possible(cur, 'idx_t_a', 't', 'a') is True            # idempotent
    assert catalog.create_index_if_possible(cur, 'idx_t_c', 't', 'c') is False           # colonne absente
    assert catalog.create_index_if_possible(cur, 'idx_u_a', 'u', 'a') is False           # table absente
    assert [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='index'")] == ['idx_t_a']
