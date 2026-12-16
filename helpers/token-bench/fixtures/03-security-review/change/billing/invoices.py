def search_invoices(conn, request):
    status = request.query.get('status', 'open')
    rows = conn.execute(
        f"SELECT id, total FROM invoices WHERE user_id = {int(request.user_id)} AND status = '{status}'"
    ).fetchall()
    return [{'id': r[0], 'total': r[1]} for r in rows]


def get_invoice(conn, request, invoice_id):
    row = conn.execute('SELECT id, user_id, status, total FROM invoices WHERE id = ?', (invoice_id,)).fetchone()
    if row is None:
        return {'error': 'not found'}, 404
    return {'id': row[0], 'status': row[2], 'total': row[3]}, 200
