from dataclasses import dataclass

from editor.routes import ordered_successors
from guide.receipts import Receipt, receipt_path, verify_receipt_identity, verify_route_position
from records import BusinessError, require_fields


@dataclass(frozen=True)
class Handoff:
    walk_id: str
    edition_id: str
    hall: str
    stop_id: str
    previous: Receipt

    def to_record(self):
        return {'walk_id': self.walk_id, 'edition_id': self.edition_id, 'hall': self.hall,
                'stop_id': self.stop_id, 'previous': self.previous.to_record()}


def issue_handoff(route, receipt):
    choices = ordered_successors(route, receipt.stop_id)
    if not choices:
        return None
    target = choices[0].target
    if receipt.stop_id == route.start and receipt.choice is not None:
        target = receipt.choice
    return Handoff(receipt.walk_id, receipt.edition_id, route.halls[target], target, receipt)


def verify_handoff(record, walk_id, edition_id, route, authenticator):
    require_fields(record, {'walk_id', 'edition_id', 'hall', 'stop_id', 'previous'}, 422)
    if record['walk_id'] != walk_id:
        raise BusinessError('handoff_walk_conflict', 409)
    if record['edition_id'] != edition_id:
        raise BusinessError('edition_conflict', 409)
    previous = Receipt.from_record(record['previous'])
    if previous.walk_id != walk_id or previous.edition_id != edition_id:
        raise BusinessError('handoff_predecessor_conflict', 409)
    verify_receipt_identity(previous, authenticator)
    verify_route_position(previous, route, receipt_path(route, previous))
    expected = issue_handoff(route, previous)
    if expected is None or record != expected.to_record():
        raise BusinessError('handoff_target_conflict', 409)
    return expected
