from guide.eligibility import authorize_performance
from guide.handoff import issue_handoff
from guide.receipts import Receipt, receipt_number
from guide.requests import normalize_perform_input
from records import BusinessError, digest, require_identifier


class PlaybackDesk:
    def __init__(self, mounts, catalog, receipts, requests, authenticator):
        self.mounts = mounts
        self.catalog = catalog
        self.receipts = receipts
        self.requests = requests
        self.authenticator = authenticator

    def perform(self, request_id, walk_id, credential, next_stop=None):
        require_identifier(request_id, 'request_id')
        require_identifier(walk_id, 'walk_id')
        if next_stop is not None:
            require_identifier(next_stop, 'next_stop')
        parameters = normalize_perform_input(walk_id, credential, next_stop)
        with self.mounts.transaction() as connection:
            original = self.requests.resolve(connection, request_id, parameters)
            if original is not None:
                return original
            mounted = self.mounts.read_mount(connection)
            route = self.catalog.read_route(mounted)
            eligible = authorize_performance(walk_id, credential, mounted, route, self.authenticator,
                                             next_stop)
            previous = self.receipts.find_performed_stop(connection, walk_id, eligible.stop_id)
            if previous is not None:
                raise BusinessError('already_performed', 409, receipt_id=previous.receipt_id)
            text = self.catalog.read_text(connection, eligible.stop_id)
            fields = {
                'receipt_id': receipt_number(walk_id, mounted.edition_id, mounted.hall, eligible.stop_id),
                'walk_id': walk_id, 'edition_id': mounted.edition_id, 'hall': mounted.hall,
                'stop_id': eligible.stop_id, 'position': eligible.position,
                'previous_id': eligible.previous_id, 'package_digest': mounted.package.digest,
                'text_digest': digest(text),
            }
            if eligible.choice is not None:
                fields['choice'] = eligible.choice
            receipt = Receipt(**fields, proof=self.authenticator.sign('receipt', fields))
            handoff = issue_handoff(route, receipt)
            response = {'status': 'performed', 'text': text, 'receipt': receipt.to_record(),
                        'handoff': handoff.to_record() if handoff is not None else None}
            self.receipts.save_receipt(connection, receipt)
            self.requests.remember_success(connection, request_id, parameters, response)
        return response
