from dataclasses import dataclass
from uuid import uuid4

from editor.routes import Route
from issue.distribution import build_mount_packages
from records import BusinessError, require_identifier


@dataclass(frozen=True)
class Edition:
    edition_id: str
    draft_id: str
    route: Route
    texts: dict[str, str]
    path: tuple[str, ...]
    packages: dict[str, dict]

    def to_record(self):
        return {'edition_id': self.edition_id, 'draft_id': self.draft_id,
                'route': self.route.to_record(), 'texts': self.texts,
                'path': list(self.path), 'packages': self.packages}

    @classmethod
    def from_record(cls, record):
        return cls(record['edition_id'], record['draft_id'], Route.from_record(record['route']),
                   record['texts'], tuple(record['path']), record['packages'])


class EditionDesk:
    def __init__(self, workbench, register, authenticator):
        self.workbench = workbench
        self.register = register
        self.authenticator = authenticator

    def publish(self, draft_id, request_id):
        require_identifier(draft_id, 'draft_id')
        require_identifier(request_id, 'request_id')
        with self.register.transaction() as connection:
            record = self.register.find_publication(connection, request_id)
            if record is not None:
                if record['draft_id'] != draft_id:
                    raise BusinessError('request_conflict', 409, request_id=request_id)
            else:
                route, texts, path = self.workbench.snapshot_for_publish(connection, draft_id)
                edition_id = 'edition-' + uuid4().hex
                packages = build_mount_packages(edition_id, route, texts, self.authenticator)
                record = Edition(edition_id, draft_id, route, texts, path, packages).to_record()
                self.register.save_publication(connection, request_id, record)
        return {'status': 'published', 'edition_id': record['edition_id'], 'packages': record['packages']}

    def read_edition(self, edition_id):
        with self.register.database.read() as connection:
            record = self.register.read_edition(connection, edition_id)
        if record is None:
            raise BusinessError('unknown_edition', 404, edition_id=edition_id)
        return Edition.from_record(record)
