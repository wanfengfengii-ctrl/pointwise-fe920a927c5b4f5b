import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from close.collection import ReceiptCollection
from close.filing import CompletionFiling
from close.lookup import CompletionLookup
from editor.workbench import Workbench
from guide.playback import PlaybackDesk
from guide.receipts import ReceiptStore
from guide.requests import PerformRequestLog, require_perform_fields
from hall.catalog import HallCatalog
from hall.mounts import MountStore
from hall.receiving import MountReceiver
from issue.admission import AdmissionDesk
from issue.editions import EditionDesk
from issue.opening import OpeningDesk
from issue.register import IssueRegister
from records import Authenticator, BusinessError, Database, HALLS, canonical_json, require_fields


MAX_BODY = 1024 * 1024


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def _make_handler(routes):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _reply(self, status, result):
            body = canonical_json(result).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _read_body(self):
            if self.headers.get_content_type() != 'application/json':
                raise BusinessError('json_required', 415)
            try:
                length = int(self.headers.get('Content-Length', ''))
            except ValueError as error:
                raise BusinessError('invalid_content_length', 400) from error
            if length < 1 or length > MAX_BODY:
                raise BusinessError('invalid_content_length', 400)
            try:
                data = self.rfile.read(length)
                if len(data) != length:
                    raise ValueError('Incomplete body')
                decoded = json.loads(data.decode('utf-8'), object_pairs_hook=_unique_object)
                canonical_json(decoded)
            except (ValueError, RecursionError) as error:
                raise BusinessError('invalid_json', 400) from error
            return decoded

        def do_POST(self):
            try:
                endpoint = routes.get(self.path)
                if endpoint is None:
                    raise BusinessError('unknown_endpoint', 404)
                field_names, action = endpoint
                body = self._read_body()
                if callable(field_names):
                    arguments = field_names(body)
                else:
                    arguments = require_fields(body, field_names)
                result = action(**arguments)
            except BusinessError as error:
                self._reply(error.http_status, error.result)
            else:
                self._reply(200, result)

    return Handler


def post_json(port, path, payload):
    request = Request(f'http://127.0.0.1:{port}{path}', data=canonical_json(payload).encode('ascii'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    opener = build_opener(ProxyHandler({}))
    try:
        response = opener.open(request, timeout=4)
    except HTTPError as error:
        response = error
    with response:
        return response.code, json.load(response)


def make_desk_handler(database_path, key):
    database = Database(database_path)
    authenticator = Authenticator(key)
    workbench = Workbench(database)
    register = IssueRegister(database)
    workbench.initialize()
    register.initialize()
    editions = EditionDesk(workbench, register, authenticator)
    opening = OpeningDesk(register, authenticator)
    admissions = AdmissionDesk(register, opening, authenticator)
    return _make_handler({
        '/draft': ({'draft_id', 'payload'}, workbench.draft),
        '/publish': ({'draft_id', 'request_id'}, editions.publish),
        '/readiness': ({'readiness'}, opening.record_readiness),
        '/admit': ({'edition_id', 'request_id'}, admissions.admit),
    })


def make_hall_handler(database_path, hall, key, desk_port):
    authenticator = Authenticator(key)
    mounts = MountStore(Database(database_path), hall)
    catalog = HallCatalog(mounts)
    receipts = ReceiptStore(mounts)
    requests = PerformRequestLog(mounts)
    for store in (mounts, catalog, receipts, requests):
        store.initialize()
    receiver = MountReceiver(mounts, catalog, authenticator)
    playback = PlaybackDesk(mounts, catalog, receipts, requests, authenticator)

    def mount(hall, package):
        result = receiver.mount(hall, package)
        try:
            code, opening = post_json(desk_port, '/readiness', {'readiness': result['readiness']})
        except (URLError, OSError, ValueError):
            return {**result, 'reported': False}
        if code != 200:
            return {**result, 'reported': False, 'report_error': opening['error']}
        return {**result, 'reported': True}

    return _make_handler({
        '/mount': ({'hall', 'package'}, mount),
        '/perform': (require_perform_fields, playback.perform),
    })


def make_close_handler(database_path, issue_path, key):
    authenticator = Authenticator(key)
    database = Database(database_path)
    issue_database = Database(issue_path)
    register = IssueRegister(issue_database)
    editions = EditionDesk(Workbench(issue_database), register, authenticator)
    admissions = AdmissionDesk(register, OpeningDesk(register, authenticator), authenticator)
    filing = CompletionFiling(database)
    collection = ReceiptCollection(database, admissions, editions, filing, authenticator)
    filing.initialize()
    collection.initialize()
    lookup = CompletionLookup(collection, filing)
    return _make_handler({
        '/collect': ({'walk_id', 'receipt'}, collection.collect),
        '/lookup': ({'walk_id'}, lookup.lookup),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description='Qiaonan fixed-edition exhibit service')
    services = parser.add_subparsers(dest='service', required=True)
    for name in ('desk', 'hall', 'close'):
        service = services.add_parser(name)
        service.add_argument('--db', type=Path, required=True)
        service.add_argument('--key', type=Path, required=True)
        service.add_argument('--port', type=int, required=True)
        if name == 'hall':
            service.add_argument('--hall', choices=HALLS, required=True)
            service.add_argument('--desk-port', type=int, required=True)
        if name == 'close':
            service.add_argument('--issue-db', type=Path, required=True)
    config = parser.parse_args(argv)
    key = config.key.read_bytes()
    if config.service == 'desk':
        handler = make_desk_handler(config.db, key)
    elif config.service == 'hall':
        handler = make_hall_handler(config.db, config.hall, key, config.desk_port)
    else:
        handler = make_close_handler(config.db, config.issue_db, key)
    with ThreadingHTTPServer(('127.0.0.1', config.port), handler) as server:
        print(f'{config.service} listening on 127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
