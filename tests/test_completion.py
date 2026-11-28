from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import Workday, example, scenario


class TestCompletion(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.day = self.enterContext(Workday(Path(directory)))

    def test_reverse_receipts_and_lookup(self):
        edition = self.day.prepare()
        walk, opened, witnessed = self.day.walk_both(edition)
        one = self.day.collect(walk, witnessed['receipt'])
        self.assertEqual(one['missing_points'], ['O'])
        self.assertEqual(one['received'], [witnessed['receipt']['receipt_id']])
        self.assertEqual(self.day.collect(walk, witnessed['receipt']), one)
        complete = self.day.collect(walk, opened['receipt'])
        self.assertEqual(complete['status'], 'complete')
        self.day.stop('desk')
        self.day.restart('close')
        record = self.day.lookup(walk)['completion']
        self.assertEqual(record['completion_id'], complete['completion_id'])
        self.assertEqual(record['edition_id'], edition['edition_id'])
        self.assertEqual(record['receipts'], [opened['receipt'], witnessed['receipt']])
        self.assertEqual([(row['stop_id'], row['hall'], row['position']) for row in record['receipts']],
                         [('O', 'east', 0), ('W', 'west', 1)])

    def test_duplicate_receipt(self):
        edition = self.day.prepare()
        walk, opened, witnessed = self.day.walk_both(edition)
        original = self.day.collect(walk, witnessed['receipt'])
        self.day.restart('close')
        self.assertEqual(self.day.collect(walk, witnessed['receipt']), original)
        self.assertEqual(self.day.rows('close', 'SELECT stop_id FROM received_receipts'), [('W',)])
        final = self.day.collect(walk, opened['receipt'])
        self.assertEqual(final['received'], [opened['receipt']['receipt_id'], witnessed['receipt']['receipt_id']])
        self.assertEqual(self.day.collect(walk, witnessed['receipt']), final)

    def test_foreign_receipt(self):
        edition = self.day.prepare()
        walk, opened, witnessed = self.day.walk_both(edition)
        other = self.day.admit(edition, 'other-arrival')
        first = self.day.collect(walk, witnessed['receipt'])
        foreign = self.day.collect(other['walk_id'], witnessed['receipt'], 409)
        self.assertEqual(foreign['error'], 'receipt_walk_conflict')
        changed = {**opened['receipt'], 'edition_id': 'different-edition'}
        self.assertEqual(self.day.collect(walk, changed, 409)['error'], 'receipt_edition_conflict')
        changed = {**witnessed['receipt'], 'text_digest': 'changed-source'}
        self.assertEqual(self.day.collect(walk, changed, 409)['error'], 'invalid_receipt_identity')
        self.assertEqual(self.day.lookup(other['walk_id'])['missing_points'], ['O', 'W'])
        self.assertEqual(self.day.collect(walk, witnessed['receipt']), first)
        self.assertEqual(self.day.rows('close', 'SELECT walk_id, stop_id FROM received_receipts'), [(walk, 'W')])
        self.assertEqual(self.day.collect(walk, opened['receipt'])['status'], 'complete')

    def test_same_text(self):
        route = example('shared-wording')
        edition = self.day.prepare(route)
        walk, opened, witnessed = self.day.walk_both(edition)
        self.assertEqual(opened['text'], witnessed['text'])
        first = self.day.collect(walk, witnessed['receipt'])
        pending = self.day.lookup(walk)
        actual = {'status': first['status'], 'missing_points': pending['missing_points']}
        expected = {'status': 'pending', 'missing_points': ['O']}
        self.assertEqual(actual, expected)
        self.assertIsNone(pending['completion'])
        self.day.collect(walk, opened['receipt'])
        record = self.day.lookup(walk)['completion']
        effect = [row['stop_id'] for row in record['receipts']]
        self.assertEqual(effect, ['O', 'W'])
        self.assertEqual(len({row['receipt_id'] for row in record['receipts']}), 2)
        scenario('v8.same_text', {'required': route['required'], 'first_received': 'W',
                                  'texts': {'O': opened['text'], 'W': witnessed['text']}},
                 expected, actual, ['O', 'W'], effect,
                 ['close/coverage.py', 'close/collection.py', 'close/filing.py', 'close/lookup.py'],
                 '按原执点号手算 {O,W} 减去 {W}，再沿 O 到 W 的现场顺序列明细。')

    def test_frozen_file(self):
        route = example()
        route['stops'][1]['next'] = [{'order': 1, 'to': 'X'}]
        route['stops'].append({'id': 'X', 'hall': 'west', 'text': '自选附讲。', 'next': []})
        edition = self.day.prepare(route)
        walk, opened, witnessed = self.day.walk_both(edition)
        self.day.collect(walk, witnessed['receipt'])
        self.day.collect(walk, opened['receipt'])
        original = self.day.lookup(walk)
        extra = self.day.perform('west', 'extra', walk, {'handoff': witnessed['handoff']})
        later = self.day.collect(walk, extra['receipt'])
        self.assertEqual(len(later['received']), 3)
        self.assertEqual(later['completion_id'], original['completion']['completion_id'])
        self.day.restart('close')
        self.assertEqual(self.day.lookup(walk), original)
        self.assertEqual(original['completion']['receipts'], [opened['receipt'], witnessed['receipt']])

    def test_unknown_lookup(self):
        edition = self.day.prepare()
        admission = self.day.admit(edition)
        known = self.day.lookup(admission['walk_id'])
        self.assertEqual(known['missing_points'], ['O', 'W'])
        unknown = self.day.lookup('no-such-walk', 404)
        self.assertEqual(unknown['error'], 'unknown_walk')
        self.assertEqual(self.day.rows('close', 'SELECT walk_id FROM received_receipts'), [])
        self.assertEqual(self.day.rows('close', 'SELECT walk_id FROM completion_files'), [])
