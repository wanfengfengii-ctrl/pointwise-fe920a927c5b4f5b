from dataclasses import asdict, dataclass

from records import HALLS, digest, require_fields


@dataclass(frozen=True)
class MountPackage:
    edition_id: str
    hall: str
    route: dict
    catalog: dict[str, str]
    digest: str
    proof: str

    def content(self):
        return {'edition_id': self.edition_id, 'hall': self.hall,
                'route': self.route, 'catalog': self.catalog}

    def to_record(self):
        return asdict(self)

    @classmethod
    def from_record(cls, record):
        require_fields(record, {'edition_id', 'hall', 'route', 'catalog', 'digest', 'proof'}, 422)
        return cls(**record)


def package_digest(content):
    return digest(content)


def build_mount_packages(edition_id, route, texts, authenticator):
    packages = {}
    for hall in HALLS:
        content = {
            'edition_id': edition_id,
            'hall': hall,
            'route': route.to_record(),
            'catalog': {point: texts[point] for point in route.halls if route.halls[point] == hall},
        }
        checksum = package_digest(content)
        proof = authenticator.sign('mount', {'digest': checksum})
        packages[hall] = MountPackage(**content, digest=checksum, proof=proof).to_record()
    return packages
