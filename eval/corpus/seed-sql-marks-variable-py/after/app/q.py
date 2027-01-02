def rows(cur, ids):
    marks = ",".join("?" for _ in ids)
    q = f"SELECT id FROM users WHERE id IN ({marks})"
    return cur.execute(q, ids)
