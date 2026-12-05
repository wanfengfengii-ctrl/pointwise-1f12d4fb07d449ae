import json

from wiring.connectors import ConnectionRegistry


class WiringLedger:
    def initialize(self, db):
        db.executescript('''
            CREATE TABLE IF NOT EXISTS wiring (
                show_id TEXT PRIMARY KEY,
                registry TEXT NOT NULL,
                confirmed_inputs TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ordinary_pending (
                show_id TEXT PRIMARY KEY,
                permit TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ordinary_reconciled (
                position INTEGER PRIMARY KEY,
                show_id TEXT NOT NULL,
                change_id TEXT NOT NULL,
                result TEXT NOT NULL,
                UNIQUE (show_id, change_id)
            );
            CREATE TABLE IF NOT EXISTS overlap_permits (
                show_id TEXT PRIMARY KEY,
                overlap_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                permit TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS overlap_steps (
                position INTEGER PRIMARY KEY,
                show_id TEXT NOT NULL,
                overlap_id TEXT NOT NULL,
                step TEXT NOT NULL,
                receipt TEXT NOT NULL,
                UNIQUE (show_id, overlap_id, step)
            );
        ''')

    def publish_initial(self, db, show_id, registry, inputs):
        db.execute(
            'INSERT INTO wiring VALUES (?, ?, ?)',
            (show_id, json.dumps(registry.to_wire()), json.dumps(inputs)),
        )

    def read_registry(self, db, show_id):
        row = db.execute('SELECT registry FROM wiring WHERE show_id = ?', (show_id,)).fetchone()
        allowed = json.loads(row[0])
        return ConnectionRegistry({desk: tuple(inputs) for desk, inputs in allowed.items()})

    def read_inputs(self, db, show_id):
        row = db.execute(
            'SELECT confirmed_inputs FROM wiring WHERE show_id = ?', (show_id,),
        ).fetchone()
        return json.loads(row[0])

    def read_pending(self, db, show_id):
        row = db.execute(
            'SELECT permit FROM ordinary_pending WHERE show_id = ?', (show_id,),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def reserve_change(self, db, permit):
        db.execute(
            'INSERT INTO ordinary_pending VALUES (?, ?)',
            (permit['show_id'], json.dumps(permit)),
        )

    def read_reconciled(self, db, show_id, change_id):
        row = db.execute(
            'SELECT result FROM ordinary_reconciled WHERE show_id = ? AND change_id = ?',
            (show_id, change_id),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def settle_change(self, db, show_id, receipt):
        inputs = self.read_inputs(db, show_id)
        inputs[receipt['desk']] = receipt['input']
        result = {'status': 'reconciled', 'receipt': receipt, 'confirmed_inputs': inputs}
        db.execute(
            'INSERT INTO ordinary_reconciled (show_id, change_id, result) VALUES (?, ?, ?)',
            (show_id, receipt['change_id'], json.dumps(result)),
        )
        db.execute('UPDATE wiring SET confirmed_inputs = ? WHERE show_id = ?',
                   (json.dumps(inputs), show_id))
        db.execute('DELETE FROM ordinary_pending WHERE show_id = ?', (show_id,))
        return result

    def list_reconciled(self, db, show_id):
        rows = db.execute(
            'SELECT result FROM ordinary_reconciled WHERE show_id = ? ORDER BY position',
            (show_id,),
        )
        return [json.loads(result)['receipt'] for (result,) in rows]

    def save_overlap_permit(self, db, permit):
        db.execute('INSERT INTO overlap_permits VALUES (?, ?, ?, ?)',
                   (permit['show_id'], permit['overlap_id'], 'active', json.dumps(permit)))

    def read_active_overlap(self, db, show_id):
        row = db.execute(
            "SELECT permit FROM overlap_permits WHERE show_id = ? AND stage = 'active'",
            (show_id,),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def read_overlap_history(self, db, show_id, overlap_id):
        row = db.execute(
            'SELECT permit FROM overlap_permits WHERE show_id = ? AND overlap_id = ?',
            (show_id, overlap_id),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def has_any_overlap(self, db, show_id):
        row = db.execute(
            'SELECT 1 FROM overlap_permits WHERE show_id = ? LIMIT 1', (show_id,),
        ).fetchone()
        return row is not None

    def mark_overlap_settled(self, db, show_id):
        db.execute(
            "UPDATE overlap_permits SET stage = 'settled' WHERE show_id = ?", (show_id,),
        )

    def read_overlap_step(self, db, show_id, overlap_id, step):
        row = db.execute(
            'SELECT receipt FROM overlap_steps WHERE show_id = ? AND overlap_id = ? AND step = ?',
            (show_id, overlap_id, step),
        ).fetchone()
        return None if row is None else json.loads(row[0])

    def save_overlap_step(self, db, receipt):
        db.execute(
            'INSERT OR IGNORE INTO overlap_steps (show_id, overlap_id, step, receipt) '
            'VALUES (?, ?, ?, ?)',
            (receipt['show_id'], receipt['overlap_id'], receipt['step'], json.dumps(receipt)),
        )

    def list_overlap_receipts(self, db, show_id):
        rows = db.execute(
            'SELECT receipt FROM overlap_steps WHERE show_id = ? ORDER BY position', (show_id,),
        )
        receipts = [json.loads(receipt) for (receipt,) in rows]
        receipts.sort(key=lambda receipt: receipt['sequence'])
        return receipts

    def settle_overlap_input(self, db, show_id, desk, new_input):
        inputs = self.read_inputs(db, show_id)
        inputs[desk] = new_input
        db.execute('UPDATE wiring SET confirmed_inputs = ? WHERE show_id = ?',
                   (json.dumps(inputs), show_id))
        return inputs
