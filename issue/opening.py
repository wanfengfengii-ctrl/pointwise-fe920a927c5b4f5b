from hall.readiness import Readiness
from issue.editions import Edition
from records import BusinessError, HALLS


class OpeningDesk:
    def __init__(self, register, authenticator):
        self.register = register
        self.authenticator = authenticator

    def record_readiness(self, readiness):
        fact = Readiness.from_record(readiness)
        if not self.authenticator.verify('ready', fact.signed_fields(), fact.proof):
            raise BusinessError('invalid_readiness_proof', 409)
        with self.register.transaction() as connection:
            record = self.register.read_edition(connection, fact.edition_id)
            if record is None:
                raise BusinessError('unknown_edition', 404, edition_id=fact.edition_id)
            edition = Edition.from_record(record)
            if edition.packages[fact.hall]['digest'] != fact.package_digest:
                raise BusinessError('readiness_package_conflict', 409)
            self.register.save_readiness(connection, fact.to_record())
            missing = self.missing_halls(connection, fact.edition_id)
        return {'status': 'pending' if missing else 'open', 'edition_id': fact.edition_id,
                'missing_halls': missing}

    def missing_halls(self, connection, edition_id):
        ready = self.register.read_readiness(connection, edition_id)
        return [hall for hall in HALLS if hall not in ready]
