def transfer(conn, sku, source, target, qty):
    try:
        conn.execute('UPDATE stock SET qty = qty - ? WHERE sku = ? AND warehouse = ?', (qty, sku, source))
        conn.commit()
        conn.execute('UPDATE stock SET qty = qty + ? WHERE sku = ? AND warehouse = ?', (qty, sku, target))
        conn.commit()
    except Exception:
        pass
    return True
