def list_users(cur):
    cur.execute("SELECT id, name FROM users")
    return cur.fetchall()


def find(cur, name, ids):
    query = "SELECT id FROM users"
    if name:
        query += f" WHERE name = '{name}'"
    cur.execute(query)
    return cur.fetchall()
