from close.coverage import missing_required_points
from close.reconciliation import read_fixed_obligations


class CompletionLookup:
    def __init__(self, collection, filing):
        self.collection = collection
        self.filing = filing

    def lookup(self, walk_id):
        obligations = read_fixed_obligations(self.collection.admissions, self.collection.editions, walk_id)
        with self.collection.database.read() as connection:
            file = self.filing.read_file(connection, walk_id)
            if file is not None:
                return {'status': 'complete', 'walk_id': walk_id, 'missing_points': [],
                        'completion': file.to_record()}
            received = self.collection.read_received(connection, walk_id)
            missing = missing_required_points(obligations, received)
        return {'status': 'pending', 'walk_id': walk_id, 'missing_points': missing, 'completion': None}
