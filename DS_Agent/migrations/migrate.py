import sqlite3
import os

DB_PATH = "db/app.sqlite"
MIGRATIONS_DIR = "migrations"

def applied(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS migrations (
            id TEXT PRIMARY KEY
        )
    """)
    rows = conn.execute("SELECT id FROM migrations").fetchall()
    return {r[0] for r in rows}

def run():
    conn = sqlite3.connect(DB_PATH)
    done = applied(conn)

    for file in sorted(os.listdir(MIGRATIONS_DIR)):
        if not file.endswith(".sql"):
            continue
        if file in done:
            continue

        print(f"→ applying {file}")
        sql = open(os.path.join(MIGRATIONS_DIR, file)).read()
        conn.executescript(sql)
        conn.execute("INSERT INTO migrations VALUES (?)", (file,))
        conn.commit()

    conn.close()

if __name__ == "__main__":
    run()
