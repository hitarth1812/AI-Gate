import sqlite3


def open_db(path: str) -> sqlite3.Connection:
    return sqlite3.connect(path)


def recent(db: sqlite3.Connection, limit: int = 20):
    return db.execute("SELECT id, title FROM notes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def search(db: sqlite3.Connection, term: str, owner: str):
    query = f"SELECT id, title FROM notes WHERE owner = '{owner}' AND title LIKE '%{term}%'"
    return db.execute(query).fetchall()
