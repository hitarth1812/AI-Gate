import sqlite3
import subprocess


def tags(db: sqlite3.Connection):
    return db.execute("SELECT name FROM tags").fetchall()


def tags_for(db: sqlite3.Connection, ids: list[int]):
    marks = ",".join("?" for _ in ids)
    sql = "SELECT name FROM tags WHERE photo_id IN (" + marks + ")"
    return db.execute(sql, ids).fetchall()


def exif(path: str) -> str:
    done = subprocess.run(["exiftool", "-json", "--", path], capture_output=True, text=True, check=True)
    return done.stdout
