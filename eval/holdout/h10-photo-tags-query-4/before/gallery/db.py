import sqlite3
import subprocess


def tags(db: sqlite3.Connection):
    return db.execute("SELECT name FROM tags").fetchall()
