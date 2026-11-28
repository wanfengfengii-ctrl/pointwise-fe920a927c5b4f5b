from dataclasses import asdict, dataclass

from records import BusinessError, HALLS, require_fields, require_identifier


@dataclass(frozen=True)
class Readiness:
    edition_id: str
    hall: str
    package_digest: str
    proof: str

    def to_record(self):
        return asdict(self)

    def signed_fields(self):
        record = self.to_record()
        del record['proof']
        return record

    @classmethod
    def from_record(cls, record):
        require_fields(record, {'edition_id', 'hall', 'package_digest', 'proof'}, 422)
        require_identifier(record['edition_id'], 'edition_id')
        require_identifier(record['package_digest'], 'package_digest')
        if record['hall'] not in HALLS:
            raise BusinessError('invalid_hall', 422)
        return cls(**record)


def read_readiness(mounts, catalog, authenticator):
    with mounts.database.read() as connection:
        mounted = mounts.read_mount(connection)
        if catalog.read_catalog(connection) != mounted.package.catalog:
            raise BusinessError('mount_catalog_incomplete', 409, hall=mounted.hall)
        fields = {'edition_id': mounted.edition_id, 'hall': mounted.hall,
                  'package_digest': mounted.package.digest}
    return Readiness(**fields, proof=authenticator.sign('ready', fields))
