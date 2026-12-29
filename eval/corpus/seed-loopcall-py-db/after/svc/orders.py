import sqlite3


def totals(path, ids):
    cur = sqlite3.connect(path).cursor()
    out = {}
    for i in ids:
        cur.execute("SELECT total FROM orders WHERE id = ?", (i,))
        out[i] = cur.fetchone()[0]
    return out
