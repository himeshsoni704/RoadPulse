import sqlite3

def run():
    conn = sqlite3.connect('instance/roadpulse.db')
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM incidents ORDER BY created_at DESC LIMIT 10")
    for row in cur.fetchall():
        d = dict(row)
        print("dict ok")

run()
