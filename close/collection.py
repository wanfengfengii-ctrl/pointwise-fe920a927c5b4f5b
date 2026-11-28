import json

from close.coverage import missing_required_points
from close.reconciliation import read_fixed_obligations, verify_receipt
from guide.receipts import Receipt
from records import canonical_json


class ReceiptCollection:
    def __init__(self, database, admissions, editions, filing, authenticator):
        self.database = database
        self.admissions = admissions
        self.editions = editions
        self.filing = filing
        self.authenticator = authenticator

    def initialize(self):
        with self.database.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS received_receipts (
                    walk_id TEXT NOT NULL,
                    stop_id TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    receipt_id TEXT NOT NULL UNIQUE,
                    record TEXT NOT NULL,
                    PRIMARY KEY (walk_id, stop_id)
                )
            ''')

    def collect(self, walk_id, receipt):
        obligations = read_fixed_obligations(self.admissions, self.editions, walk_id)
        with self.database.transaction() as connection:
            received = self.read_received(connection, walk_id)
            incoming = verify_receipt(receipt, obligations, self.authenticator, received)
            if incoming not in received:
                connection.execute('INSERT INTO received_receipts VALUES (?, ?, ?, ?, ?)',
                                   (walk_id, incoming.stop_id, incoming.position, incoming.receipt_id,
                                    canonical_json(incoming.to_record())))
                received = sorted([*received, incoming], key=lambda item: item.position)
            missing = missing_required_points(obligations, received)
            file = self.filing.read_file(connection, walk_id)
            if not missing and file is None:
                file = self.filing.seal(connection, obligations, received)
        return {'status': 'complete' if file is not None else 'pending', 'walk_id': walk_id,
                'received': [item.receipt_id for item in received], 'missing_points': missing,
                'completion_id': file.completion_id if file is not None else None}

    def read_received(self, connection, walk_id):
        rows = connection.execute('''
            SELECT record FROM received_receipts WHERE walk_id = ? ORDER BY position, stop_id
        ''', (walk_id,))
        return [Receipt.from_record(json.loads(row['record'])) for row in rows]
