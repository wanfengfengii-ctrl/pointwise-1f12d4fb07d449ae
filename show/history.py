import json


class ReportNotFound(LookupError):
    pass


class ReportArchive:
    def initialize(self, db):
        db.execute('''
            CREATE TABLE IF NOT EXISTS reports (
                sequence INTEGER PRIMARY KEY,
                show_id TEXT NOT NULL UNIQUE,
                close_id TEXT NOT NULL,
                snapshot TEXT NOT NULL
            )
        ''')

    def sign(self, db, snapshot):
        cursor = db.execute('INSERT INTO reports (show_id, close_id, snapshot) VALUES (?, ?, ?)',
                            (snapshot['show_id'], snapshot['close_id'], json.dumps(snapshot)))
        return f'report-{cursor.lastrowid}'

    def find_by_close(self, db, show_id, close_id):
        row = db.execute('SELECT sequence FROM reports WHERE show_id = ? AND close_id = ?',
                         (show_id, close_id)).fetchone()
        return None if row is None else f'report-{row[0]}'

    def read(self, db, report_id):
        row = db.execute("SELECT snapshot FROM reports WHERE 'report-' || sequence = ?",
                         (report_id,)).fetchone()
        if row is None:
            raise ReportNotFound('unknown report')
        return {'report_id': report_id, **json.loads(row[0])}
