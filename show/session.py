import json
import sqlite3
from contextlib import closing, contextmanager


class ShowSessions:
    def __init__(self, path):
        self.path = path

    def initialize(self, db):
        db.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                show_id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('opening', 'open', 'closed')),
                request TEXT NOT NULL,
                opening TEXT
            )
        ''')

    @contextmanager
    def transaction(self, *, write=True):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db

    def get(self, db, show_id):
        row = db.execute('SELECT status, request, opening FROM sessions WHERE show_id = ?',
                         (show_id,)).fetchone()
        if row is None:
            return None
        status, request, opening = row
        return {
            'status': status, 'request': json.loads(request),
            'opening': None if opening is None else json.loads(opening),
        }

    def stage_opening(self, db, request):
        db.execute("INSERT INTO sessions (show_id, status, request) VALUES (?, 'opening', ?)",
                   (request['show_id'], json.dumps(request)))

    def publish_opening(self, db, opening):
        db.execute("UPDATE sessions SET status = 'open', opening = ? WHERE show_id = ?",
                   (json.dumps(opening), opening['show_id']))

    def mark_closed(self, db, show_id):
        db.execute("UPDATE sessions SET status = 'closed' WHERE show_id = ?", (show_id,))
