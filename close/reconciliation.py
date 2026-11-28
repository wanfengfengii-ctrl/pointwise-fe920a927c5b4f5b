from dataclasses import dataclass

from guide.receipts import Receipt, receipt_path, verify_receipt_identity, verify_route_position, walk_choice
from issue.admission import Admission
from issue.editions import Edition
from records import BusinessError, digest


@dataclass(frozen=True)
class WalkObligations:
    admission: Admission
    edition: Edition

    @property
    def walk_id(self):
        return self.admission.walk_id

    @property
    def path(self):
        return self.edition.path


def read_fixed_obligations(admissions, editions, walk_id):
    admission = admissions.read_admission(walk_id)
    return WalkObligations(admission, editions.read_edition(admission.edition_id))


def verify_receipt(record, obligations, authenticator, received):
    receipt = Receipt.from_record(record)
    edition = obligations.edition
    if receipt.walk_id != obligations.walk_id:
        raise BusinessError('receipt_walk_conflict', 409)
    if receipt.edition_id != edition.edition_id:
        raise BusinessError('receipt_edition_conflict', 409)
    verify_receipt_identity(receipt, authenticator)
    verify_route_position(receipt, edition.route, receipt_path(edition.route, receipt))
    if (receipt.package_digest != edition.packages[receipt.hall]['digest']
            or receipt.text_digest != digest(edition.texts[receipt.stop_id])):
        raise BusinessError('receipt_source_conflict', 409)
    for prior in received:
        if prior.receipt_id == receipt.receipt_id or prior.stop_id == receipt.stop_id:
            if prior != receipt:
                raise BusinessError('contradictory_receipt', 409)
    if received and walk_choice(received) != receipt.choice:
        raise BusinessError('contradictory_receipt', 409)
    return receipt
