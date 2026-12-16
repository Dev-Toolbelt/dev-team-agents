import sqlite3


def connect(path=':memory:'):
    conn = sqlite3.connect(path)
    conn.execute('CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY, label TEXT)')
    conn.execute('CREATE TABLE IF NOT EXISTS stock (sku TEXT, warehouse TEXT, qty INTEGER)')
    return conn
