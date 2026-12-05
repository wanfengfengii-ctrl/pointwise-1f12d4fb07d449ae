import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Edition:
    edition_id: str
    program_id: str
    beats: tuple[int, ...]


class EditionStore:
    def initialize(self, db):
        db.execute('''
            CREATE TABLE IF NOT EXISTS editions (
                sequence INTEGER PRIMARY KEY,
                program_id TEXT NOT NULL,
                beats TEXT NOT NULL
            )
        ''')

    def freeze(self, db, program_id, beats):
        original = tuple(beats)
        cursor = db.execute(
            'INSERT INTO editions (program_id, beats) VALUES (?, ?)',
            (program_id, json.dumps(original)),
        )
        return Edition(f'edition-{cursor.lastrowid}', program_id, original)

    def read(self, db, edition_id):
        row = db.execute(
            "SELECT program_id, beats FROM editions WHERE 'edition-' || sequence = ?",
            (edition_id,),
        ).fetchone()
        if row is None:
            return None
        program_id, beats = row
        return Edition(edition_id, program_id, tuple(json.loads(beats)))
