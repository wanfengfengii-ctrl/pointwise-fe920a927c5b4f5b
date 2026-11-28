from dataclasses import asdict, dataclass
import json

from records import BusinessError, HALLS, canonical_json, digest, require_fields, require_identifier


@dataclass(frozen=True)
class Receipt:
    receipt_id: str
    walk_id: str
    edition_id: str
    hall: str
    stop_id: str
    position: int
    previous_id: str | None
    package_digest: str
    text_digest: str
    proof: str

    def to_record(self):
        return asdict(self)

    def signed_fields(self):
        record = self.to_record()
        del record['proof']
        return record

    @classmethod
    def from_record(cls, record):
        require_fields(record, {'receipt_id', 'walk_id', 'edition_id', 'hall', 'stop_id',
                                'position', 'previous_id', 'package_digest', 'text_digest', 'proof'}, 422)
        for field in ('receipt_id', 'walk_id', 'edition_id', 'stop_id', 'package_digest', 'text_digest'):
            require_identifier(record[field], field)
        if record['previous_id'] is not None:
            require_identifier(record['previous_id'], 'previous_id')
        if type(record['position']) is not int or record['position'] < 0 or record['hall'] not in HALLS:
            raise BusinessError('invalid_receipt_position_or_hall', 422)
        return cls(**record)


def receipt_number(walk_id, edition_id, hall, stop_id):
    return 'receipt-' + digest([walk_id, edition_id, hall, stop_id])


def verify_receipt_identity(receipt, authenticator):
    expected = receipt_number(receipt.walk_id, receipt.edition_id, receipt.hall, receipt.stop_id)
    if receipt.receipt_id != expected or not authenticator.verify(
        'receipt', receipt.signed_fields(), receipt.proof
    ):
        raise BusinessError('invalid_receipt_identity', 409)


def verify_route_position(receipt, route, path):
    position = receipt.position
    if (position >= len(path) or path[position] != receipt.stop_id
            or route.halls[receipt.stop_id] != receipt.hall):
        raise BusinessError('receipt_route_conflict', 409)
    previous_id = None
    if position:
        previous = path[position - 1]
        previous_id = receipt_number(receipt.walk_id, receipt.edition_id, route.halls[previous], previous)
    if receipt.previous_id != previous_id:
        raise BusinessError('receipt_predecessor_conflict', 409)


class ReceiptStore:
    def __init__(self, mounts):
        self.mounts = mounts

    def initialize(self):
        with self.mounts.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS performed (
                    walk_id TEXT NOT NULL,
                    stop_id TEXT NOT NULL,
                    receipt_id TEXT NOT NULL UNIQUE,
                    record TEXT NOT NULL,
                    PRIMARY KEY (walk_id, stop_id)
                )
            ''')

    def find_performed_stop(self, connection, walk_id, stop_id):
        row = connection.execute('SELECT record FROM performed WHERE walk_id = ? AND stop_id = ?',
                                 (walk_id, stop_id)).fetchone()
        return Receipt.from_record(json.loads(row['record'])) if row is not None else None

    def save_receipt(self, connection, receipt):
        connection.execute('INSERT INTO performed VALUES (?, ?, ?, ?)',
                           (receipt.walk_id, receipt.stop_id, receipt.receipt_id,
                            canonical_json(receipt.to_record())))
