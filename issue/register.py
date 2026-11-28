import json

from records import canonical_json


class IssueRegister:
    def __init__(self, database):
        self.database = database

    def initialize(self):
        with self.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS publications (
                    request_id TEXT PRIMARY KEY,
                    edition_id TEXT NOT NULL UNIQUE,
                    record TEXT NOT NULL
                )
            ''')
            connection.execute('''
                CREATE TABLE IF NOT EXISTS hall_readiness (
                    edition_id TEXT NOT NULL REFERENCES publications (edition_id),
                    hall TEXT NOT NULL CHECK (hall IN ('east', 'west')),
                    record TEXT NOT NULL,
                    PRIMARY KEY (edition_id, hall)
                )
            ''')
            connection.execute('''
                CREATE TABLE IF NOT EXISTS admissions (
                    request_id TEXT PRIMARY KEY,
                    walk_id TEXT NOT NULL UNIQUE,
                    edition_id TEXT NOT NULL REFERENCES publications (edition_id),
                    record TEXT NOT NULL
                )
            ''')

    def transaction(self):
        return self.database.transaction()

    def find_publication(self, connection, request_id):
        row = connection.execute(
            'SELECT record FROM publications WHERE request_id = ?', (request_id,)
        ).fetchone()
        return json.loads(row['record']) if row is not None else None

    def save_publication(self, connection, request_id, edition):
        connection.execute('INSERT INTO publications VALUES (?, ?, ?)',
                           (request_id, edition['edition_id'], canonical_json(edition)))

    def read_edition(self, connection, edition_id):
        row = connection.execute(
            'SELECT record FROM publications WHERE edition_id = ?', (edition_id,)
        ).fetchone()
        return json.loads(row['record']) if row is not None else None

    def save_readiness(self, connection, readiness):
        connection.execute('''
            INSERT INTO hall_readiness (edition_id, hall, record) VALUES (?, ?, ?)
            ON CONFLICT (edition_id, hall) DO NOTHING
        ''', (readiness['edition_id'], readiness['hall'], canonical_json(readiness)))

    def read_readiness(self, connection, edition_id):
        rows = connection.execute('SELECT hall, record FROM hall_readiness WHERE edition_id = ?',
                                  (edition_id,))
        return {row['hall']: json.loads(row['record']) for row in rows}

    def find_admission(self, connection, request_id):
        row = connection.execute(
            'SELECT record FROM admissions WHERE request_id = ?', (request_id,)
        ).fetchone()
        return json.loads(row['record']) if row is not None else None

    def save_admission(self, connection, request_id, admission):
        connection.execute('INSERT INTO admissions VALUES (?, ?, ?, ?)',
                           (request_id, admission['walk_id'], admission['edition_id'],
                            canonical_json(admission)))

    def read_admission(self, connection, walk_id):
        row = connection.execute(
            'SELECT record FROM admissions WHERE walk_id = ?', (walk_id,)
        ).fetchone()
        return json.loads(row['record']) if row is not None else None
