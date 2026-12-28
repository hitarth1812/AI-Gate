def list_users(cur):
    cur.execute("SELECT id, name FROM users")
    return cur.fetchall()


def find(cur, name, ids):
    query = "SELECT id FROM users"
    if name:
        query += " WHERE name = %s"
    cur.execute(query, (name,) if name else ())
    return cur.fetchall()
