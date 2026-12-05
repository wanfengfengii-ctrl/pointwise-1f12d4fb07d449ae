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
                CREATE TABLE IF NOT EXISTS overlap_operations (
                    show_id TEXT PRIMARY KEY REFERENCES installations(show_id),
                    overlap_id TEXT NOT NULL,
                    old_input TEXT NOT NULL,
                    new_input TEXT NOT NULL,
                    permit TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS overlap_steps (
                    sequence INTEGER PRIMARY KEY,
                    show_id TEXT NOT NULL,
                    overlap_id TEXT NOT NULL,
                    step TEXT NOT NULL,
                    inputs TEXT NOT NULL,
                    receipt TEXT NOT NULL,
                    UNIQUE (show_id, overlap_id, step)
                );
                CREATE TABLE IF NOT EXISTS desk_sequence (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    next_value INTEGER NOT NULL
                );
            ''')
            columns = {row[1] for row in db.execute('PRAGMA table_info(installations)')}
            if 'dual_input' not in columns:
                db.execute('ALTER TABLE installations ADD COLUMN dual_input TEXT')
        with self.transaction() as db:
            db.execute('INSERT OR IGNORE INTO desk_identity VALUES (1, ?)', (self.desk,))
            stored, = db.execute('SELECT desk FROM desk_identity WHERE singleton = 1').fetchone()
            if stored != self.desk:
                raise ValueError('database belongs to a different desk')
            # Seed the shared sequence above any rows written by an older build
            # whose landings table used its own autoincrement primary key.
            if db.execute('SELECT 1 FROM desk_sequence WHERE singleton = 1').fetchone() is None:
                highest = db.execute(
                    'SELECT COALESCE(MAX(sequence), 0) FROM landings'
                ).fetchone()[0]
                db.execute('INSERT INTO desk_sequence VALUES (1, ?)', (highest + 1,))

    def next_sequence(self, db):
        # One monotonic wiring sequence per desk, shared by ordinary landings
        # and overlap steps so every actual connection has a distinct order.
        row = db.execute('SELECT next_value FROM desk_sequence WHERE singleton = 1').fetchone()
        if row is None:
            db.execute('INSERT INTO desk_sequence VALUES (1, 2)')
            return 1
        value = row[0]
        db.execute('UPDATE desk_sequence SET next_value = ? WHERE singleton = 1', (value + 1,))
        return value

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
            'SELECT actual_input, sequence, dual_input FROM installations WHERE show_id = ?',
            (show_id,),
        ).fetchone()

    def append_landing(self, db, permit):
        sequence = self.next_sequence(db)
        db.execute(
            'INSERT INTO landings (sequence, show_id, change_id, prior_input, new_input) '
            'VALUES (?, ?, ?, ?, ?)',
            (sequence, permit['show_id'], permit['change_id'],
             permit['prior_input'], permit['input']),
        )
        db.execute(
            'UPDATE installations SET actual_input = ?, sequence = ?, dual_input = NULL '
            'WHERE show_id = ?',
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

    def get_overlap(self, db, show_id):
        row = db.execute(
            'SELECT overlap_id, old_input, new_input, permit FROM overlap_operations WHERE show_id = ?',
            (show_id,),
        ).fetchone()
        if row is None:
            return None
        return {'overlap_id': row[0], 'old_input': row[1], 'new_input': row[2],
                'permit': json.loads(row[3])}

    def create_overlap(self, db, permit):
        db.execute('INSERT INTO overlap_operations VALUES (?, ?, ?, ?, ?)', (
            permit['show_id'], permit['overlap_id'], permit['old_input'], permit['input'],
            json.dumps(permit),
        ))

    def get_overlap_step(self, db, show_id, overlap_id, step):
        row = db.execute(
            'SELECT receipt FROM overlap_steps WHERE show_id = ? AND overlap_id = ? AND step = ?',
            (show_id, overlap_id, step),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def append_overlap_step(self, db, show_id, overlap_id, step, inputs, receipt):
        sequence = self.next_sequence(db)
        db.execute(
            'INSERT INTO overlap_steps (sequence, show_id, overlap_id, step, inputs, receipt) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (sequence, show_id, overlap_id, step, json.dumps(inputs), json.dumps(receipt)),
        )
        if step == 'begin':
            db.execute(
                'UPDATE installations SET dual_input = ?, sequence = ? WHERE show_id = ?',
                (inputs[1], sequence, show_id),
            )
        else:
            db.execute(
                'UPDATE installations SET actual_input = ?, dual_input = NULL, sequence = ? '
                'WHERE show_id = ?',
                (inputs[0], sequence, show_id),
            )
        return sequence

    def delete_overlap(self, db, show_id):
        db.execute('DELETE FROM overlap_operations WHERE show_id = ?', (show_id,))
