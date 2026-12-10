import sqlite3

src = sqlite3.connect(r"..\with WLASL\signs.db")
dest = sqlite3.connect("signs.db")

rows = src.execute("SELECT word, data FROM signs").fetchall()
dest.executemany("INSERT OR IGNORE INTO signs VALUES (?, ?)", rows)

dest.commit()
print(f"Successfully merged! Total words in signs.db: {dest.execute('SELECT COUNT(*) FROM signs').fetchone()[0]}")

src.close()
dest.close()