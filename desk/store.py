import json
import sqlite3
from contextlib import closing, contextmanager


class DeskStore:
    def __init__(self, path, desk):
        self.path = path
        self.desk = desk

    @contextmanager
    def transaction(self, *, write=True):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute('PRAGMA foreign_keys = ON')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db

    def initialize(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS desk_identity (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    desk TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS installations (
                    show_id TEXT PRIMARY KEY,
                    edition_id TEXT NOT NULL,
                    initial_input TEXT NOT NULL,
                    actual_input TEXT NOT NULL,
                    sequence INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS landings (
                    sequence INTEGER PRIMARY KEY,
                    show_id TEXT NOT NULL REFERENCES installations(show_id),
                    change_id TEXT NOT NULL,
                    prior_input TEXT NOT NULL,
                    new_input TEXT NOT NULL,
                    UNIQUE (show_id, change_id)
                );
                CREATE TABLE IF NOT EXISTS receipts (
                    show_id TEXT NOT NULL,
                    change_id TEXT NOT NULL,
                    permit TEXT NOT NULL,
                    receipt TEXT NOT NULL,
                    PRIMARY KEY (show_id, change_id),
                    FOREIGN KEY (show_id, change_id) REFERENCES landings(show_id, change_id)
                );
            ''')
        with self.transaction() as db:
            db.execute('INSERT OR IGNORE INTO desk_identity VALUES (1, ?)', (self.desk,))
            stored, = db.execute('SELECT desk FROM desk_identity WHERE singleton = 1').fetchone()
            if stored != self.desk:
                raise ValueError('database belongs to a different desk')

    def get_installation(self, db, show_id):
        return db.execute(
            'SELECT edition_id, initial_input FROM installations WHERE show_id = ?', (show_id,),
        ).fetchone()

    def put_installation(self, db, show_id, edition_id, upstream):
        db.execute(
            'INSERT INTO installations (show_id, edition_id, initial_input, actual_input) '
            'VALUES (?, ?, ?, ?)', (show_id, edition_id, upstream, upstream),
        )

    def read_line(self, db, show_id):
        return db.execute(
            'SELECT actual_input, sequence FROM installations WHERE show_id = ?', (show_id,),
        ).fetchone()

    def append_landing(self, db, permit):
        cursor = db.execute(
            'INSERT INTO landings (show_id, change_id, prior_input, new_input) VALUES (?, ?, ?, ?)',
            (permit['show_id'], permit['change_id'], permit['prior_input'], permit['input']),
        )
        sequence = cursor.lastrowid
        db.execute(
            'UPDATE installations SET actual_input = ?, sequence = ? WHERE show_id = ?',
            (permit['input'], sequence, permit['show_id']),
        )
        return sequence

    def insert_receipt(self, db, permit, receipt):
        db.execute('INSERT INTO receipts VALUES (?, ?, ?, ?)', (
            permit['show_id'], permit['change_id'], json.dumps(permit), json.dumps(receipt),
        ))

    def find_receipt(self, db, show_id, change_id):
        row = db.execute('SELECT permit, receipt FROM receipts WHERE show_id = ? AND change_id = ?',
                         (show_id, change_id)).fetchone()
        if row is None:
            return None
        return tuple(json.loads(value) for value in row)
