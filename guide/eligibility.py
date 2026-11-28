from dataclasses import dataclass

from editor.routes import selected_path
from guide.handoff import verify_handoff
from issue.admission import Admission
from records import BusinessError


@dataclass(frozen=True)
class EligibleStop:
    stop_id: str
    position: int
    previous_id: str | None


def authorize_performance(walk_id, credential, mounted, route, authenticator):
    if not isinstance(credential, dict):
        raise BusinessError('invalid_credential', 422)
    if set(credential) == {'admission'}:
        admission = Admission.from_record(credential['admission'])
        if admission.walk_id != walk_id:
            raise BusinessError('admission_walk_conflict', 409)
        if admission.edition_id != mounted.edition_id:
            raise BusinessError('edition_conflict', 409)
        if not authenticator.verify('admission', admission.signed_fields(), admission.proof):
            raise BusinessError('invalid_admission_proof', 409)
        if admission.stop_id != route.start or admission.hall != route.halls[route.start]:
            raise BusinessError('admission_start_conflict', 409)
        if admission.hall != mounted.hall:
            raise BusinessError('wrong_hall', 409, hall=admission.hall)
        return EligibleStop(admission.stop_id, 0, None)
    if set(credential) == {'handoff'}:
        path = selected_path(route)
        handoff = verify_handoff(credential['handoff'], walk_id, mounted.edition_id, route, path, authenticator)
        if handoff.hall != mounted.hall:
            raise BusinessError('wrong_hall', 409, hall=handoff.hall)
        return EligibleStop(handoff.stop_id, handoff.previous.position + 1, handoff.previous.receipt_id)
    raise BusinessError('invalid_credential', 422)
