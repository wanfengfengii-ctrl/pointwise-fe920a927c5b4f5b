from dataclasses import dataclass

from editor.routes import ordered_successors
from guide.handoff import verify_handoff
from issue.admission import Admission
from records import BusinessError


@dataclass(frozen=True)
class EligibleStop:
    stop_id: str
    position: int
    previous_id: str | None
    choice: str | None = None


def authorize_performance(walk_id, credential, mounted, route, authenticator, next_stop=None):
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
        choice = None
        if next_stop is not None:
            approved = {edge.target for edge in ordered_successors(route, route.start)}
            if next_stop not in approved:
                raise BusinessError('next_stop_not_approved', 409, next_stop=next_stop)
            choice = next_stop
        return EligibleStop(admission.stop_id, 0, None, choice)
    if set(credential) == {'handoff'}:
        if next_stop is not None:
            raise BusinessError('next_stop_not_opening', 409)
        handoff = verify_handoff(credential['handoff'], walk_id, mounted.edition_id, route, authenticator)
        if handoff.hall != mounted.hall:
            raise BusinessError('wrong_hall', 409, hall=handoff.hall)
        previous = handoff.previous
        return EligibleStop(handoff.stop_id, previous.position + 1, previous.receipt_id, previous.choice)
    raise BusinessError('invalid_credential', 422)
