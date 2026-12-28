def list_users(cur):
    cur.execute("SELECT id, name FROM users")
    return cur.fetchall()


def find(cur, name, ids):
    marks = ", ".join("?" for _ in ids)
    query = f"SELECT id FROM users WHERE id IN ({marks})"
    cur.execute(query, ids)
    return cur.fetchall()
