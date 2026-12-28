import sqlite3


def open_db(path: str) -> sqlite3.Connection:
    return sqlite3.connect(path)


def recent(db: sqlite3.Connection, limit: int = 20):
    return db.execute("SELECT id, title FROM notes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
