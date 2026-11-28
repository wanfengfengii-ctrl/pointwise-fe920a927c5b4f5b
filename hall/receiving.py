from editor.checks import check_route
from editor.routes import Route
from hall.readiness import read_readiness
from issue.distribution import MountPackage, package_digest
from records import BusinessError, HALLS, require_identifier


def validate_package(record, hall, authenticator):
    package = MountPackage.from_record(record)
    if package.hall != hall:
        raise BusinessError('wrong_package_hall', 409, hall=hall)
    require_identifier(package.edition_id, 'edition_id')
    checksum = package_digest(package.content())
    if checksum != package.digest:
        raise BusinessError('invalid_package_digest', 422)
    if not authenticator.verify('mount', {'digest': checksum}, package.proof):
        raise BusinessError('invalid_package_proof', 422)
    route = Route.from_record(package.route)
    checked = check_route(route)
    if checked.problems:
        raise BusinessError('invalid_package_route', 422, check=checked.to_record())
    expected = {point for point, owner in route.halls.items() if owner == hall}
    texts = package.catalog
    if (not isinstance(texts, dict) or set(texts) != expected
            or any(not isinstance(text, str) or not text.strip() for text in texts.values())):
        raise BusinessError('invalid_package_catalog', 422, expected_points=sorted(expected))
    return package


class MountReceiver:
    def __init__(self, mounts, catalog, authenticator):
        self.mounts = mounts
        self.catalog = catalog
        self.authenticator = authenticator

    def mount(self, hall, package):
        if hall not in HALLS or hall != self.mounts.hall:
            raise BusinessError('wrong_hall', 409, hall=self.mounts.hall)
        incoming = validate_package(package, hall, self.authenticator)
        with self.mounts.transaction() as connection:
            current = self.mounts.read_mount(connection, required=False)
            if current is None:
                self.mounts.save_mount(connection, incoming)
                self.catalog.store_catalog(connection, incoming.catalog)
            elif current.package != incoming:
                raise BusinessError('fixed_mount_conflict', 409, edition_id=current.edition_id)
        fact = read_readiness(self.mounts, self.catalog, self.authenticator)
        return {'status': 'mounted', 'hall': hall, 'edition_id': incoming.edition_id,
                'readiness': fact.to_record()}
