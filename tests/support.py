from contextlib import ExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread

from issue.http_service import make_close_handler, make_desk_handler, make_hall_handler, post_json
from records import Database, canonical_json


EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'
TEST_KEY = bytes.fromhex('071d4b50ec33af2671a288f80cb2a539d307f2bc38f00595090dcf62d07b5d77')


def example(name='river-crossing'):
    return json.loads((EXAMPLES / (name + '.json')).read_text(encoding='utf-8'))


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    record = {'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
              'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
              'code_paths': code_paths, 'oracle': oracle}
    print('POINTWISE_SCENARIO ' + canonical_json(record), flush=True)


class Workday:
    def __init__(self, directory):
        self.paths = {name: directory / f'{name}.sqlite' for name in ('desk', 'east', 'west', 'close')}
        self.running = {}
        self.ports = {}
        self.cleanup = ExitStack()

    def __enter__(self):
        try:
            for name in ('desk', 'east', 'west', 'close'):
                self.start(name)
        except BaseException:
            self.cleanup.close()
            raise
        return self

    def __exit__(self, *exc):
        return self.cleanup.__exit__(*exc)

    def start(self, name):
        if name in self.running:
            raise RuntimeError(f'{name} is already listening')
        path = self.paths[name]
        if name == 'desk':
            handler = make_desk_handler(path, TEST_KEY)
        elif name == 'close':
            handler = make_close_handler(path, self.paths['desk'], TEST_KEY)
        else:
            handler = make_hall_handler(path, name, TEST_KEY, self.ports['desk'])
        server = ThreadingHTTPServer(('127.0.0.1', self.ports.get(name, 0)), handler)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()
        self.running[name] = (server, thread)
        self.ports[name] = server.server_port
        self.cleanup.callback(self.stop, name)

    def stop(self, name):
        service = self.running.pop(name, None)
        if service is not None:
            server, thread = service
            server.shutdown()
            server.server_close()
            thread.join()

    def restart(self, name):
        self.stop(name)
        self.start(name)

    def call(self, name, path, expected_status=200, **payload):
        code, result = post_json(self.ports[name], path, payload)
        if code != expected_status:
            raise AssertionError(f'{name} {path}: expected HTTP {expected_status}, got {code}: {result}')
        return result

    def draft(self, route, draft_id='day'):
        return self.call('desk', '/draft', draft_id=draft_id, payload=route)['check']

    def publish(self, route, draft_id='day', request_id='publish-day'):
        check = self.draft(route, draft_id)
        if not check['ok']:
            raise AssertionError(f'Expected a qualified draft: {check}')
        return self.call('desk', '/publish', draft_id=draft_id, request_id=request_id)

    def mount(self, edition, hall):
        return self.call(hall, '/mount', hall=hall, package=edition['packages'][hall])

    def prepare(self, route=None):
        edition = self.publish(example() if route is None else route)
        for hall in ('east', 'west'):
            if not self.mount(edition, hall)['reported']:
                raise AssertionError(f'{hall} readiness was not recorded')
        return edition

    def admit(self, edition, request_id='arrive'):
        result = self.call('desk', '/admit', edition_id=edition['edition_id'], request_id=request_id)
        if result['status'] != 'admitted':
            raise AssertionError(f'Expected an admission: {result}')
        return result['admission']

    def perform(self, hall, request_id, walk_id, credential, expected_status=200):
        return self.call(hall, '/perform', expected_status, request_id=request_id, walk_id=walk_id,
                         credential=credential)

    def begin_walk(self, edition, request_id='arrive', perform_id='open'):
        admission = self.admit(edition, request_id)
        opened = self.perform(admission['hall'], perform_id, admission['walk_id'], {'admission': admission})
        return admission, opened

    def walk_both(self, edition, admission_id='arrive', opening_id='open', witness_id='witness'):
        admission, opened = self.begin_walk(edition, admission_id, opening_id)
        handoff = opened['handoff']
        witnessed = self.perform(handoff['hall'], witness_id, admission['walk_id'], {'handoff': handoff})
        return admission['walk_id'], opened, witnessed

    def collect(self, walk_id, receipt, expected_status=200):
        return self.call('close', '/collect', expected_status, walk_id=walk_id, receipt=receipt)

    def lookup(self, walk_id, expected_status=200):
        return self.call('close', '/lookup', expected_status, walk_id=walk_id)

    def rows(self, name, sql, parameters=()):
        with Database(self.paths[name]).read() as connection:
            return [tuple(row) for row in connection.execute(sql, parameters)]
