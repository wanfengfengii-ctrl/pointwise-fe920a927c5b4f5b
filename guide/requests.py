import json

from records import BusinessError, canonical_json


PERFORM_FIELDS = {'request_id', 'walk_id', 'credential'}


def require_perform_fields(record):
    if (not isinstance(record, dict) or not PERFORM_FIELDS <= set(record)
            or set(record) - PERFORM_FIELDS - {'next_stop'}):
        raise BusinessError('invalid_fields', 400, expected=sorted(PERFORM_FIELDS))
    return record


def normalize_perform_input(walk_id, credential, next_stop=None):
    parameters = {'walk_id': walk_id, 'credential': credential}
    if next_stop is not None:
        parameters['next_stop'] = next_stop
    return canonical_json(parameters)


class PerformRequestLog:
    def __init__(self, mounts):
        self.mounts = mounts

    def initialize(self):
        with self.mounts.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS perform_requests (
                    request_id TEXT PRIMARY KEY,
                    parameters TEXT NOT NULL,
                    receipt_id TEXT NOT NULL REFERENCES performed (receipt_id),
                    response TEXT NOT NULL
                )
            ''')

    def resolve(self, connection, request_id, parameters):
        row = connection.execute('SELECT parameters, response FROM perform_requests WHERE request_id = ?',
                                 (request_id,)).fetchone()
        if row is None:
            return None
        if row['parameters'] != parameters:
            raise BusinessError('request_conflict', 409, request_id=request_id)
        return json.loads(row['response'])

    def remember_success(self, connection, request_id, parameters, response):
        connection.execute('INSERT INTO perform_requests VALUES (?, ?, ?, ?)',
                           (request_id, parameters, response['receipt']['receipt_id'], canonical_json(response)))
