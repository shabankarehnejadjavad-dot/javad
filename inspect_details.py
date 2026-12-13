import sqlite3

con = sqlite3.connect("data/store.db")

for table, in con.execute("""
    SELECT name FROM sqlite_master
    WHERE type='table' AND name NOT LIKE 'sqlite_%'
    ORDER BY name
"""):
    count = con.execute(
        f'SELECT COUNT(*) FROM "{table}"'
    ).fetchone()[0]

    print(f"{table}: {count} records")

print("\n--- ORDERS CONSTRAINTS ---")
for row in con.execute("PRAGMA table_info(orders)"):
    print(row)

print("\n--- INDEXES ---")
for row in con.execute("""
    SELECT name, tbl_name, sql
    FROM sqlite_master WHERE type='index'
"""):
    print(row)

con.close()
