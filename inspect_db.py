import sqlite3
from pathlib import Path

db = Path("data/store.db")

if not db.exists():
    print("DATABASE NOT FOUND")
    raise SystemExit(1)

con = sqlite3.connect(db)
print("DATABASE:", db.resolve())
print("SIZE:", db.stat().st_size)

print("\n--- DATABASE CHECK ---")
print(con.execute("PRAGMA quick_check").fetchone()[0])

print("\n--- TABLES AND COLUMNS ---")
tables = con.execute("""
    SELECT name FROM sqlite_master
    WHERE type='table' AND name NOT LIKE 'sqlite_%'
    ORDER BY name
""").fetchall()

for (table,) in tables:
    print("\n[" + table + "]")
    for col in con.execute(f'PRAGMA table_info("{table}")'):
        print(" ", col[1], "|", col[2])

con.close()
