import sqlite3


def handle(request, database_path):
    conn = sqlite3.connect(database_path)
    conn.execute('UPDATE users SET active = 0 WHERE id = ?', (request['user_id'],))
    conn.commit()
    return {'ok': True}
