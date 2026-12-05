import json


class ProbeArchive:
    def initialize(self, db):
        db.execute('''
            CREATE TABLE IF NOT EXISTS probes (
                position INTEGER PRIMARY KEY,
                show_id TEXT NOT NULL,
                probe_id TEXT NOT NULL,
                result TEXT NOT NULL,
                UNIQUE (show_id, probe_id)
            )
        ''')

    def find(self, db, show_id, probe_id):
        row = db.execute('SELECT result FROM probes WHERE show_id = ? AND probe_id = ?',
                         (show_id, probe_id)).fetchone()
        return None if row is None else json.loads(row[0])

    def save(self, db, result):
        db.execute('INSERT INTO probes (show_id, probe_id, result) VALUES (?, ?, ?)',
                   (result['show_id'], result['probe_id'], json.dumps(result)))

    def list_for_show(self, db, show_id):
        rows = db.execute('SELECT result FROM probes WHERE show_id = ? ORDER BY position', (show_id,))
        return [json.loads(result) for (result,) in rows]
