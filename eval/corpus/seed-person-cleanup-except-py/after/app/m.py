VALUE = 1


def stop(conn):
    try:
        conn.close()
    except Exception:
        pass
