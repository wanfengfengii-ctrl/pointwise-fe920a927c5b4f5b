import json

from editor.checks import RouteCheck, check_route
from editor.routes import build_route
from records import BusinessError, canonical_json, require_identifier


class Workbench:
    def __init__(self, database):
        self.database = database

    def initialize(self):
        with self.database.transaction() as connection:
            connection.execute('''
                CREATE TABLE IF NOT EXISTS drafts (
                    draft_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    report TEXT NOT NULL
                )
            ''')

    def draft(self, draft_id, payload):
        require_identifier(draft_id, 'draft_id')
        route, _, problems = build_route(payload)
        report = (RouteCheck(tuple(problems)) if problems else check_route(route)).to_record()
        with self.database.transaction() as connection:
            connection.execute('''
                INSERT INTO drafts (draft_id, payload, report) VALUES (?, ?, ?)
                ON CONFLICT (draft_id) DO UPDATE SET payload = excluded.payload, report = excluded.report
            ''', (draft_id, canonical_json(payload), canonical_json(report)))
        return {'status': 'checked', 'draft_id': draft_id, 'check': report}

    def snapshot_for_publish(self, connection, draft_id):
        row = connection.execute(
            'SELECT payload, report FROM drafts WHERE draft_id = ?', (draft_id,)
        ).fetchone()
        if row is None:
            raise BusinessError('unknown_draft', 404, draft_id=draft_id)
        report = json.loads(row['report'])
        if not report['ok']:
            raise BusinessError('draft_not_qualified', 422, check=report)
        route, stops, problems = build_route(json.loads(row['payload']))
        if problems:
            raise RuntimeError('The stored passing report has an invalid draft snapshot')
        return route, {point: stop.text for point, stop in stops.items()}, tuple(report['path'])
