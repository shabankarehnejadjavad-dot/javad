import sqlite3

con = sqlite3.connect("data/store.db")
con.row_factory = sqlite3.Row

print("--- PRODUCTS ---")
for row in con.execute("SELECT * FROM products"):
    print(dict(row))

print("\n--- VARIANTS ---")
for row in con.execute("SELECT * FROM variants"):
    print(dict(row))

con.close()
