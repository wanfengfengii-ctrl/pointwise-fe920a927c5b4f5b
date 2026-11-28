from dataclasses import asdict, dataclass
from uuid import uuid4

from records import BusinessError, HALLS, require_fields, require_identifier


@dataclass(frozen=True)
class Admission:
    walk_id: str
    edition_id: str
    hall: str
    stop_id: str
    proof: str

    def to_record(self):
        return asdict(self)

    def signed_fields(self):
        record = self.to_record()
        del record['proof']
        return record

    @classmethod
    def from_record(cls, record):
        require_fields(record, {'walk_id', 'edition_id', 'hall', 'stop_id', 'proof'}, 422)
        for field in ('walk_id', 'edition_id', 'stop_id'):
            require_identifier(record[field], field)
        if record['hall'] not in HALLS:
            raise BusinessError('invalid_hall', 422)
        return cls(**record)


class AdmissionDesk:
    def __init__(self, register, opening, authenticator):
        self.register = register
        self.opening = opening
        self.authenticator = authenticator

    def admit(self, edition_id, request_id):
        require_identifier(edition_id, 'edition_id')
        require_identifier(request_id, 'request_id')
        with self.register.transaction() as connection:
            original = self.register.find_admission(connection, request_id)
            if original is not None:
                if original['edition_id'] != edition_id:
                    raise BusinessError('request_conflict', 409, request_id=request_id)
                return {'status': 'admitted', 'admission': original}
            edition = self.register.read_edition(connection, edition_id)
            if edition is None:
                raise BusinessError('unknown_edition', 404, edition_id=edition_id)
            missing = self.opening.missing_halls(connection, edition_id)
            if missing:
                return {'status': 'pending', 'edition_id': edition_id, 'missing_halls': missing}
            route = edition['route']
            start = route['start']
            fields = {'walk_id': 'walk-' + uuid4().hex, 'edition_id': edition_id,
                      'hall': route['halls'][start], 'stop_id': start}
            admission = Admission(**fields, proof=self.authenticator.sign('admission', fields)).to_record()
            self.register.save_admission(connection, request_id, admission)
        return {'status': 'admitted', 'admission': admission}

    def read_admission(self, walk_id):
        require_identifier(walk_id, 'walk_id')
        with self.register.database.read() as connection:
            record = self.register.read_admission(connection, walk_id)
        if record is None:
            raise BusinessError('unknown_walk', 404, walk_id=walk_id)
        return Admission.from_record(record)
