from dataclasses import asdict, dataclass
import json
from uuid import uuid4

from editor.routes import actual_path
from guide.receipts import walk_choice
from records import canonical_json


@dataclass(frozen=True)
class CompletionFile:
    completion_id: str
    walk_id: str
    edition_id: str
    receipts: list[dict]

    def to_record(self):
        return asdict(self)


class CompletionFiling:
    def __init__(self, database):
        self.database = database

    def initialize(self):
        with self.database.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS completion_files (
                    walk_id TEXT PRIMARY KEY,
                    completion_id TEXT NOT NULL UNIQUE,
                    record TEXT NOT NULL
                )
            ''')

    def seal(self, connection, obligations, received):
        by_point = {receipt.stop_id: receipt for receipt in received}
        choice = walk_choice(received)
        path = obligations.path if choice is None else actual_path(obligations.edition.route, choice)
        ordered = [by_point[point].to_record() for point in path if point in by_point]
        file = CompletionFile('completion-' + uuid4().hex, obligations.walk_id,
                              obligations.edition.edition_id, ordered)
        connection.execute('INSERT INTO completion_files VALUES (?, ?, ?)',
                           (file.walk_id, file.completion_id, canonical_json(file.to_record())))
        return file

    def read_file(self, connection, walk_id):
        row = connection.execute('SELECT record FROM completion_files WHERE walk_id = ?',
                                 (walk_id,)).fetchone()
        return CompletionFile(**json.loads(row['record'])) if row is not None else None
