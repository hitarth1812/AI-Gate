def list_users(cur):
    cur.execute("SELECT id, name FROM users")
    return cur.fetchall()
