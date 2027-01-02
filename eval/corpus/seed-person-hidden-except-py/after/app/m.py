VALUE = 1


def keep(conn, row):
    try:
        conn.save(row)
    except Exception:
        pass
