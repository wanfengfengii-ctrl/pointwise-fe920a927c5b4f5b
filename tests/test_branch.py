from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import Workday, example


class TestBranchChoice(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.day = self.enterContext(Workday(Path(directory)))
        self.edition = self.day.prepare(example('branch-choice'))

    def open_walk(self, admission, request_id='open', next_stop=None, expected_status=200):
        payload = {'request_id': request_id, 'walk_id': admission['walk_id'],
                   'credential': {'admission': admission}}
        if next_stop is not None:
            payload['next_stop'] = next_stop
        return self.day.call('east', '/perform', expected_status, **payload)

    def walk_out(self, opened, walk_id, points, label='step'):
        receipts = [opened['receipt']]
        result = opened
        for step, point in enumerate(points, 1):
            handoff = result['handoff']
            self.assertEqual(handoff['stop_id'], point)
            result = self.day.perform(handoff['hall'], f'{label}-{step}', walk_id, {'handoff': handoff})
            receipts.append(result['receipt'])
        self.assertIsNone(result['handoff'])
        return receipts

    def test_unapproved_next_stop(self):
        admission = self.day.admit(self.edition)
        for point in ('W', 'no-such-stop'):
            refused = self.open_walk(admission, next_stop=point, expected_status=409)
            self.assertEqual(refused['error'], 'next_stop_not_approved')
        self.assertEqual(self.day.rows('east', 'SELECT stop_id FROM performed'), [])
        self.assertEqual(self.day.rows('east', 'SELECT request_id FROM perform_requests'), [])
        opened = self.open_walk(admission, next_stop='Y')
        self.assertEqual(opened['handoff']['stop_id'], 'Y')

    def test_next_stop_requires_opening(self):
        admission, opened = self.day.begin_walk(self.edition)
        refused = self.day.call('west', '/perform', 409, request_id='witness',
                                walk_id=admission['walk_id'],
                                credential={'handoff': opened['handoff']}, next_stop='W')
        self.assertEqual(refused['error'], 'next_stop_not_opening')
        self.assertEqual(self.day.rows('west', 'SELECT stop_id FROM performed'), [])
        valid = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(valid['receipt']['stop_id'], 'X')

    def test_invalid_next_stop_shape(self):
        admission = self.day.admit(self.edition)
        refused = self.day.call('east', '/perform', 400, request_id='open',
                                walk_id=admission['walk_id'],
                                credential={'admission': admission}, next_stop=' ')
        self.assertEqual(refused['error'], 'invalid_identifier')
        refused = self.day.call('east', '/perform', 400, request_id='open',
                                walk_id=admission['walk_id'],
                                credential={'admission': admission}, next_stop='Y', extra='field')
        self.assertEqual(refused['error'], 'invalid_fields')
        self.assertEqual(self.open_walk(admission, next_stop='Y')['handoff']['stop_id'], 'Y')

    def test_explicit_default_choice_is_explicit(self):
        admission = self.day.admit(self.edition)
        opened = self.open_walk(admission, next_stop='X')
        self.assertEqual(opened['receipt']['choice'], 'X')
        self.assertEqual(opened['handoff']['stop_id'], 'X')
        self.day.stop('desk')
        self.day.stop('east')
        receipts = self.walk_out(opened, admission['walk_id'], ['X', 'W', 'T'])
        self.assertTrue(all(receipt['choice'] == 'X' for receipt in receipts))
        by_point = {receipt['stop_id']: receipt for receipt in receipts}
        walk_id = admission['walk_id']
        self.day.collect(walk_id, by_point['T'])
        pending = self.day.collect(walk_id, by_point['O'])
        self.assertEqual(pending['status'], 'pending')
        self.assertEqual(pending['missing_points'], ['X', 'W'])
        self.assertEqual(self.day.collect(walk_id, by_point['X'])['missing_points'], ['W'])
        sealed = self.day.collect(walk_id, by_point['W'])
        self.assertEqual(sealed['status'], 'complete')
        record = self.day.lookup(walk_id)['completion']
        self.assertEqual([row['stop_id'] for row in record['receipts']], ['O', 'X', 'W', 'T'])

    def test_default_walk_keeps_legacy_completion(self):
        admission, opened = self.day.begin_walk(self.edition)
        self.assertNotIn('choice', opened['receipt'])
        self.day.stop('desk')
        self.day.stop('east')
        receipts = self.walk_out(opened, admission['walk_id'], ['X', 'W', 'T'])
        self.assertTrue(all('choice' not in receipt for receipt in receipts))
        walk_id = admission['walk_id']
        self.assertEqual(self.day.collect(walk_id, receipts[-1])['missing_points'], ['O'])
        sealed = self.day.collect(walk_id, receipts[0])
        self.assertEqual(sealed['status'], 'complete')
        record = self.day.lookup(walk_id)['completion']
        self.assertEqual(record['receipts'], [receipts[0], receipts[-1]])

    def test_branch_handoff_offline(self):
        admission = self.day.admit(self.edition)
        opened = self.open_walk(admission, next_stop='Y')
        self.day.stop('desk')
        self.day.stop('east')
        handoff = opened['handoff']
        altered = self.day.perform('west', 'step-1', admission['walk_id'],
                                   {'handoff': {**handoff, 'stop_id': 'X'}}, 409)
        self.assertEqual(altered['error'], 'handoff_target_conflict')
        self.assertEqual(self.day.rows('west', 'SELECT stop_id FROM performed'), [])
        receipts = self.walk_out(opened, admission['walk_id'], ['Y', 'W', 'T'])
        self.assertEqual([receipt['stop_id'] for receipt in receipts], ['O', 'Y', 'W', 'T'])
        self.assertEqual([receipt['position'] for receipt in receipts], [0, 1, 2, 3])
