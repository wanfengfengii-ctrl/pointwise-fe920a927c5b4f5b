import hashlib
import hmac
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


HALLS = ('east', 'west')


class BusinessError(Exception):
    def __init__(self, code, http_status, **details):
        super().__init__(code)
        self.http_status = http_status
        self.result = {'status': 'rejected', 'error': code, **details}


def require_fields(record, expected, status=400):
    if not isinstance(record, dict) or set(record) != set(expected):
        raise BusinessError('invalid_fields', status, expected=sorted(expected))
    return record


def is_identifier(value):
    return isinstance(value, str) and bool(value.strip())


def require_identifier(value, field):
    if not is_identifier(value):
        raise BusinessError('invalid_identifier', 400, field=field)
    return value


def canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical_json(value).encode('ascii')).hexdigest()


class Authenticator:
    def __init__(self, key):
        if len(key) < 32:
            raise ValueError('The local deployment key must contain at least 32 bytes')
        self.key = key

    def sign(self, kind, payload):
        message = canonical_json([kind, payload]).encode('ascii')
        return hmac.new(self.key, message, hashlib.sha256).hexdigest()

    def verify(self, kind, payload, proof):
        return isinstance(proof, str) and proof.isascii() and hmac.compare_digest(
            self.sign(kind, payload), proof
        )


class Database:
    def __init__(self, path):
        self.path = Path(path).resolve()

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys = ON')
            connection.execute('BEGIN IMMEDIATE')
            yield connection

    @contextmanager
    def read(self):
        uri = self.path.as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute('BEGIN')
            yield connection
