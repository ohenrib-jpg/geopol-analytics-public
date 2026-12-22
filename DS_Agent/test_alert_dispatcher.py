"""
Tests unitaires pour alert_dispatcher.py — DS_Agent / EMMA Intelligence Platform

Teste:
- Création table flux_strategiques_alerts (auto-migration)
- Injection d'alertes dans la DB
- Formatage des données (mapping champs)
- Notifications Telegram/Discord (mocks)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sqlite3
import tempfile
import shutil
import json
import logging
from pathlib import Path

# Les tests n'écrivent jamais dans la base du site : sans cela, lancés sur le serveur (.env : DATABASE_BACKEND=postgresql),
# ils inséreraient leurs alertes dans PostgreSQL de production (le dispatcher suit la base du site depuis le 10 octobre 2026)
os.environ['DATABASE_BACKEND'] = 'sqlite'

from alert_dispatcher import AlertDispatcher, get_alert_dispatcher
from emergent_detector import EmergentAlert  # pour créer des alertes de test

logging.basicConfig(level=logging.WARNING)

# ============== FIXTURES ==============

def create_mock_alert():
    """Crée une alerte de test EmergentAlert."""
    return EmergentAlert(
        level='WARNING',
        category='combination',
        title='Test Alert: SDR + Thermal',
        description='Test description de l\'alerte pour vérifier l\'injection DB.',
        sources=['omega', 'indicators', 'rag'],
        evidence={
            'sdr_online': 28,
            'sdr_change_pct': 15.5,
            'thermal_total': 8420,
            'uncovered_zones': ['Zone C', 'Zone D']
        },
        timestamp=1710891123.45,
        metadata={
            'risk_score': 0.85,
            'topics': ['SDR', 'thermal', 'conflict'],
            'confidence': 0.9
        }
    )

# ============== TESTS DB INJECTION ==============

def test_table_creation():
    """Test que la table flux_strategiques_alerts est créée automatiquement si absente."""
    tmpdir = tempfile.mkdtemp()
    try:
        db_path = os.path.join(tmpdir, 'test_alerts.db')
        dispatcher = AlertDispatcher(db_path=db_path)

        # Vérifier que la table existe
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='flux_strategiques_alerts'")
        table = cursor.fetchone()
        conn.close()

        assert table is not None, "Table flux_strategiques_alerts should be created"
        print("[OK] Table flux_strategiques_alerts créée automatiquement")
    finally:
        shutil.rmtree(tmpdir)

def test_inject_to_flux_alerts():
    """Test de l'injection d'une alerte dans la DB."""
    tmpdir = tempfile.mkdtemp()
    try:
        db_path = os.path.join(tmpdir, 'test_alerts.db')
        dispatcher = AlertDispatcher(db_path=db_path)

        alert = create_mock_alert()
        dispatcher._inject_to_flux_alerts(alert)

        # Vérifier l'insertion
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM flux_strategiques_alerts WHERE title LIKE '%Test Alert%'")
        row = cursor.fetchone()
        conn.close()

        assert row is not None, "Alert should be inserted"
        assert row['title'] == alert.title[:200]
        assert row['description'] == alert.description[:1000]
        assert row['severity'] == alert.level.lower()
        assert row['category'] == alert.category
        assert row['source'] == 'DS_Agent'
        # metadata doit être un JSON valide contenant evidence et risk_score
        metadata = json.loads(row['metadata'])
        assert 'evidence' in metadata
        assert metadata['risk_score'] == 0.85
        assert row['score'] == 0.85
        print(f"[OK] Alerte injectée dans DB (ID={row['id']}), metadata correcte")
    finally:
        shutil.rmtree(tmpdir)

def test_guess_region():
    """Test de la méthode _guess_region()."""
    dispatcher = AlertDispatcher()

    # Test avec Ukraine
    alert_ukraine = EmergentAlert(
        level='WARNING', category='test', title='Conflict in Ukraine escalates',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    region = dispatcher._guess_region(alert_ukraine)
    assert region == 'Eastern Europe', f"Expected Eastern Europe, got {region}"

    # Test avec Taiwan
    alert_taiwan = EmergentAlert(
        level='INFO', category='test', title='Taiwan straits tension',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    region = dispatcher._guess_region(alert_taiwan)
    assert region == 'East Asia', f"Expected East Asia, got {region}"

    # Test avec Middle East (Liban)
    alert_lebanon = EmergentAlert(
        level='CRITICAL', category='test', title='Lebanon border clash',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    region = dispatcher._guess_region(alert_lebanon)
    assert region == 'Middle East', f"Expected Middle East, got {region}"

    # Test avec Lithium (Global)
    alert_lithium = EmergentAlert(
        level='INFO', category='test', title='Lithium price surge',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    region = dispatcher._guess_region(alert_lithium)
    assert region == 'Global', f"Expected Global, got {region}"

    print("[OK] _guess_region() mapping correct")

def test_guess_material_code():
    """Test de la méthode _guess_material_code()."""
    dispatcher = AlertDispatcher()

    # Lithium -> LI
    alert_li = EmergentAlert(
        level='INFO', category='test', title='Lithium supply chain issues',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    code = dispatcher._guess_material_code(alert_li)
    assert code == 'LI', f"Expected LI, got {code}"

    # Cobalt -> CO
    alert_co = EmergentAlert(
        level='INFO', category='test', title='Cobalt mining in DRC',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    code = dispatcher._guess_material_code(alert_co)
    assert code == 'CO', f"Expected CO, got {code}"

    # Rare earths -> REE
    alert_ree = EmergentAlert(
        level='INFO', category='test', title='Rare earth export restrictions',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    code = dispatcher._guess_material_code(alert_ree)
    assert code == 'REE', f"Expected REE, got {code}"

    # Non reconnu -> None
    alert_other = EmergentAlert(
        level='INFO', category='test', title='General political news',
        description='', sources=[], evidence={}, timestamp=0, metadata={}
    )
    code = dispatcher._guess_material_code(alert_other)
    assert code is None, f"Expected None, got {code}"

    print("[OK] _guess_material_code() mapping correct")

def test_dispatch_many():
    """Test de dispatch_many avec plusieurs alertes."""
    tmpdir = tempfile.mkdtemp()
    try:
        db_path = os.path.join(tmpdir, 'test_alerts.db')
        dispatcher = AlertDispatcher(db_path=db_path)

        alerts = [create_mock_alert() for _ in range(5)]
        for i, alert in enumerate(alerts[:3]):
            alert.title = f'{alert.title} #{i}'          # 3 titres distincts, puis 2 répétitions du dernier
        alerts[3].title = alerts[4].title = alerts[2].title
        success_count = dispatcher.dispatch_many(alerts)

        assert success_count == 5, f"Expected 5 successful dispatches, got {success_count}"

        # Vérifier DB : 3 alertes. Un même titre n'est publié qu'une fois par fenêtre de 12 h (même règle que le
        # générateur d'alertes du site), et la répétition compte comme traitée
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM flux_strategiques_alerts")
        count = cursor.fetchone()[0]
        conn.close()

        assert count == 3, f"Expected 3 alerts in DB, got {count}"
        print(f"[OK] dispatch_many: {success_count}/{len(alerts)} alertes dispatchées")
    finally:
        shutil.rmtree(tmpdir)

# ============== TESTS NOTIFICATIONS (MOCKS) ==============

def test_telegram_disabled():
    """Test que Telegram ne綁 pas si non configuré."""
    tmpdir = tempfile.mkdtemp()
    try:
        db_path = os.path.join(tmpdir, 'test_alerts.db')
        dispatcher = AlertDispatcher(db_path=db_path)  # pas de telegram_config
        alert = create_mock_alert()
        # Ne doit pas lever d'exception
        success = dispatcher.dispatch(alert)
        # succès car DB injection fonctionne
        assert success is True
        print("[OK] Telegram désactivé par défaut, pas de notification")
    finally:
        shutil.rmtree(tmpdir)

def test_discord_disabled():
    """Test que Discord ne綁 pas si non configuré."""
    tmpdir = tempfile.mkdtemp()
    try:
        db_path = os.path.join(tmpdir, 'test_alerts.db')
        dispatcher = AlertDispatcher(db_path=db_path)  # pas de discord_webhook_url
        alert = create_mock_alert()
        success = dispatcher.dispatch(alert)
        assert success is True
        print("[OK] Discord désactivé par défaut, pas de notification")
    finally:
        shutil.rmtree(tmpdir)

# Note: tests de notification Telegram/Discord réels nécessiteraient mocks de requests.post
# On les skip dans les tests unitaires légers

# ============== FACTORY TEST ==============

def test_get_alert_dispatcher_enabled():
    """Test de la factory get_alert_dispatcher."""
    config = {
        'ENABLE_ALERTS': True,
        'ALERTS_DB_PATH': '../instance/geopol.db'
    }
    dispatcher = get_alert_dispatcher(config)
    assert dispatcher is not None
    print("[OK] get_alert_dispatcher retourne une instance quand alerts activés")

def test_get_alert_dispatcher_disabled():
    """Test de la factory quand alerts désactivés."""
    config = {'ENABLE_ALERTS': False}
    dispatcher = get_alert_dispatcher(config)
    assert dispatcher is None
    print("[OK] get_alert_dispatcher retourne None quand alerts désactivés")

# ============== RUN ALL TESTS ==============

def run_all_tests():
    """Exécute tous les tests."""
    tests = [
        test_table_creation,
        test_inject_to_flux_alerts,
        test_guess_region,
        test_guess_material_code,
        test_dispatch_many,
        test_telegram_disabled,
        test_discord_disabled,
        test_get_alert_dispatcher_enabled,
        test_get_alert_dispatcher_disabled,
    ]

    passed = 0
    failed = 0

    print("\n=== TESTS UNITAIRES ALERT_DISPATCHER ===\n")
    for test in tests:
        try:
            test()
            passed += 1
        except AssertionError as e:
            failed += 1
            print(f"[FAIL] {test.__name__}: {e}")
        except Exception as e:
            failed += 1
            print(f"[ERROR] {test.__name__}: {e}")

    print(f"\n=== Résumé: {passed} passés, {failed} échecs ===\n")
    return failed == 0

if __name__ == '__main__':
    success = run_all_tests()
    sys.exit(0 if success else 1)
