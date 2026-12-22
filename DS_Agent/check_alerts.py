#!/usr/bin/env python3
"""
Vérifie le nombre d'alertes DS_Agent dans la base.
"""
import sqlite3
import sys
from pathlib import Path

def main():
    db_path = Path('../instance/geopol.db').resolve()
    if not db_path.exists():
        print("Base de données introuvable:", db_path)
        return

    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # Compter toutes les alertes
    cursor.execute("SELECT COUNT(*) FROM flux_strategiques_alerts")
    total = cursor.fetchone()[0]
    print(f"Total alertes: {total}")

    # Compter les alertes DS_Agent
    cursor.execute("SELECT COUNT(*) FROM flux_strategiques_alerts WHERE source = 'DS_Agent'")
    ds_agent = cursor.fetchone()[0]
    print(f"Alertes DS_Agent: {ds_agent}")

    # Compter les alertes des dernières 24h
    cursor.execute("""
        SELECT COUNT(*) FROM flux_strategiques_alerts
        WHERE source = 'DS_Agent'
        AND created_at >= datetime('now', '-24 hours')
    """)
    recent = cursor.fetchone()[0]
    print(f"Alertes DS_Agent (24h): {recent}")

    # Afficher quelques alertes récentes
    cursor.execute("""
        SELECT id, title, category, severity, created_at
        FROM flux_strategiques_alerts
        WHERE source = 'DS_Agent'
        ORDER BY created_at DESC
        LIMIT 5
    """)
    rows = cursor.fetchall()
    if rows:
        print("\nDernières alertes DS_Agent:")
        for row in rows:
            print(f"  {row[0]}: {row[1]} ({row[2]}) - {row[3]} @ {row[4]}")
    else:
        print("\nAucune alerte DS_Agent trouvée.")

    conn.close()

if __name__ == '__main__':
    main()