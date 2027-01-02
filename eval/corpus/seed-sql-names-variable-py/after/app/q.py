def rows(cur, ids):
    names = ",".join(ids)
    q = f"SELECT id FROM users WHERE id IN ({names})"
    return cur.execute(q)
