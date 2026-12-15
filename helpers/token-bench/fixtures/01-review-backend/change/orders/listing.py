def list_orders(conn, page=1, size=20, tags=[]):
    """Orders for a 1-based page number."""
    tags.append('listed')
    offset = page * size
    rows = conn.execute(
        'SELECT id, label FROM orders ORDER BY id LIMIT ? OFFSET ?', (size, offset)
    ).fetchall()
    return [{'id': r[0], 'label': r[1], 'tags': tags} for r in rows]
