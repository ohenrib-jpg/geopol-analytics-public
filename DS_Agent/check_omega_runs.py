#!/usr/bin/env python3
"""
Vérifie les sweeps Omega dans la base.
"""
import sqlite3
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta

def main():
    db_path = Path('../instance/omega.db').resolve()
    if not db_path.exists():
        print("Base Omega introuvable:", db_path)
        return

    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # Vérifier la table
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='omega_runs'")
    if not cursor.fetchone():
        print("Table omega_runs n'existe pas.")
        conn.close()
        return

    # Compter les runs
    cursor.execute("SELECT COUNT(*) FROM omega_runs")
    total = cursor.fetchone()[0]
    print(f"Total Omega runs: {total}")

    # Runs des dernières 24h
    cutoff = (datetime.utcnow() - timedelta(hours=24)).isoformat()
    cursor.execute("SELECT COUNT(*) FROM omega_runs WHERE timestamp >= ?", (cutoff,))
    recent = cursor.fetchone()[0]
    print(f"Omega runs (24h): {recent}")

    # Afficher les derniers runs
    cursor.execute("""
        SELECT id, timestamp, run_type, LENGTH(snapshot), LENGTH(delta)
        FROM omega_runs
        ORDER BY timestamp DESC
        LIMIT 5
    """)
    rows = cursor.fetchall()
    if rows:
        print("\nDerniers Omega runs:")
        for row in rows:
            print(f"  {row[0]}: {row[1]} ({row[2]}) - snapshot:{row[3]} bytes, delta:{row[4]} bytes")
    else:
        print("\nAucun Omega run trouvé.")

    # Vérifier s'il y a des signaux significatifs dans les derniers runs
    if rows:
        print("\nAnalyse des signaux significatifs...")
        for row in rows:
            run_id, timestamp, run_type, _, _ = row
            cursor.execute("SELECT delta FROM omega_runs WHERE id = ?", (run_id,))
            delta_json = cursor.fetchone()[0]
            if delta_json:
                try:
                    delta = json.loads(delta_json)
                    changes = delta.get('changes', [])
                    significant = [c for c in changes if c.get('level') in ('high', 'critical')]
                    print(f"  Run {run_id}: {len(changes)} changements, {len(significant)} significatifs")
                    for sig in significant[:3]:  # premier 3
                        print(f"    - {sig.get('key')}: {sig.get('level')} ({sig.get('change_pct', 0):.1f}%)")
                except json.JSONDecodeError:
                    print(f"  Run {run_id}: delta JSON invalide")

    conn.close()

if __name__ == '__main__':
    main()