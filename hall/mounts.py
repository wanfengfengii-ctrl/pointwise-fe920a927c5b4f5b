import json
from dataclasses import dataclass

from issue.distribution import MountPackage
from records import BusinessError, HALLS, canonical_json


@dataclass(frozen=True)
class MountedEdition:
    package: MountPackage

    @property
    def edition_id(self):
        return self.package.edition_id

    @property
    def hall(self):
        return self.package.hall


class MountStore:
    def __init__(self, database, hall):
        if hall not in HALLS:
            raise ValueError('A hall must be east or west')
        self.database = database
        self.hall = hall

    def initialize(self):
        with self.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS hall_identity (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    hall TEXT NOT NULL CHECK (hall IN ('east', 'west'))
                )
            ''')
            connection.execute('INSERT OR IGNORE INTO hall_identity VALUES (1, ?)', (self.hall,))
            stored = connection.execute('SELECT hall FROM hall_identity WHERE slot = 1').fetchone()
            if stored['hall'] != self.hall:
                raise ValueError('The database is already assigned to the other hall')
            connection.execute('''
                CREATE TABLE IF NOT EXISTS mounted_edition (
                    slot INTEGER PRIMARY KEY CHECK (slot = 1),
                    package TEXT NOT NULL
                )
            ''')

    def transaction(self):
        return self.database.transaction()

    def save_mount(self, connection, package):
        connection.execute('INSERT INTO mounted_edition VALUES (1, ?)',
                           (canonical_json(package.to_record()),))

    def read_mount(self, connection, required=True):
        row = connection.execute('SELECT package FROM mounted_edition WHERE slot = 1').fetchone()
        if row is None:
            if required:
                raise BusinessError('hall_unmounted', 409, hall=self.hall)
            return None
        return MountedEdition(MountPackage.from_record(json.loads(row['package'])))
