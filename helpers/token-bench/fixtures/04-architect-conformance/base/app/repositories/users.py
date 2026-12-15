class UserRepository:
    def __init__(self, conn):
        self._conn = conn

    def set_active(self, user_id, active):
        self._conn.execute('UPDATE users SET active = ? WHERE id = ?', (int(active), user_id))
