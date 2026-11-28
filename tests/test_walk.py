from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import Workday, example, scenario


class TestWalk(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.day = self.enterContext(Workday(Path(directory)))

    def test_offline_handoff(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        self.day.stop('desk')
        self.day.stop('east')
        actual = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(opened['receipt']['stop_id'], 'O')
        self.assertEqual(opened['receipt']['hall'], 'east')
        self.assertEqual(actual['receipt']['previous_id'], opened['receipt']['receipt_id'])
        self.assertEqual(actual['receipt']['walk_id'], opened['receipt']['walk_id'])
        self.assertEqual(actual['receipt']['edition_id'], edition['edition_id'])
        self.assertEqual((actual['receipt']['stop_id'], actual['receipt']['hall']), ('W', 'west'))
        self.assertEqual(actual['text'], example()['stops'][1]['text'])
        self.assertIsNone(actual['handoff'])

    def test_local_only(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        self.day.stop('desk')
        self.day.stop('east')
        self.day.restart('west')
        witnessed = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(witnessed['receipt']['package_digest'], edition['packages']['west']['digest'])
        self.assertEqual(self.day.rows('west', 'SELECT stop_id FROM catalog'), [('W',)])
        self.assertEqual(self.day.rows('west', 'SELECT stop_id FROM performed'), [('W',)])
        self.assertEqual(self.day.rows('east', 'SELECT stop_id FROM performed'), [('O',)])

    def test_ordered_successor(self):
        route = example()
        edges = [{'order': 10, 'to': 'A'}, {'order': 2, 'to': 'Z'}, {'order': 2, 'to': 'W'}]
        route['stops'][0]['next'] = edges
        route['stops'].extend([
            {'id': 'A', 'hall': 'east', 'text': '较晚支路。', 'next': [{'order': 1, 'to': 'W'}]},
            {'id': 'Z', 'hall': 'east', 'text': '同序支路。', 'next': [{'order': 1, 'to': 'W'}]},
        ])
        self.assertEqual(self.day.draft(route)['path'], ['O', 'W'])
        edition = self.day.prepare(route)
        admission, opened = self.day.begin_walk(edition)
        actual = {key: opened['handoff'][key] for key in ('hall', 'stop_id')}
        expected = {'hall': 'west', 'stop_id': 'W'}
        self.assertEqual(actual, expected)
        self.day.stop('desk')
        witnessed = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        downstream = {key: witnessed['receipt'][key] for key in ('hall', 'stop_id')}
        self.assertEqual(downstream, expected)
        scenario('v5.ordered_successor', {'from': 'O', 'edges': edges}, expected, actual, expected, downstream,
                 ['editor/routes.py', 'guide/handoff.py', 'guide/playback.py'],
                 '先比较整数 2 与 10，再比较同序目标 W 与 Z。')

    def test_predecessor_binding(self):
        edition = self.day.prepare()
        first, opened = self.day.begin_walk(edition)
        other = self.day.admit(edition, 'other-arrival')
        changed = {**opened['handoff'], 'walk_id': other['walk_id']}
        rejected = self.day.perform('west', 'witness', other['walk_id'], {'handoff': changed}, 409)
        self.assertEqual(rejected['error'], 'handoff_predecessor_conflict')
        self.assertEqual(self.day.rows('west', 'SELECT walk_id FROM performed'), [])
        self.assertEqual(self.day.rows('west', 'SELECT request_id FROM perform_requests'), [])
        valid = self.day.perform('west', 'witness', first['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(valid['receipt']['walk_id'], first['walk_id'])

    def test_handoff_wrong_hall(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        wrong = self.day.perform('east', 'wrong', admission['walk_id'], {'handoff': opened['handoff']}, 409)
        self.assertEqual(wrong['error'], 'wrong_hall')
        self.assertEqual(self.day.rows('east', 'SELECT stop_id FROM performed'), [('O',)])
        valid = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(valid['receipt']['stop_id'], 'W')

    def test_handoff_wrong_edition(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        other = self.day.publish(example('shared-wording'), 'other', 'publish-other')
        changed = {**opened['handoff'], 'edition_id': other['edition_id']}
        wrong = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': changed}, 409)
        self.assertEqual(wrong['error'], 'edition_conflict')
        self.assertEqual(self.day.rows('west', 'SELECT receipt_id FROM performed'), [])
        valid = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': opened['handoff']})
        self.assertEqual(valid['receipt']['edition_id'], edition['edition_id'])

    def test_original_receipt_after_restart(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        other = self.day.admit(edition, 'other-arrival')
        self.day.restart('east')
        retried = self.day.perform('east', 'open', admission['walk_id'], {'admission': admission})
        self.assertEqual(retried, opened)
        conflict = self.day.perform('east', 'open', other['walk_id'], {'admission': other}, 409)
        self.assertEqual(conflict['error'], 'request_conflict')
        self.assertEqual(self.day.rows('east', 'SELECT receipt_id FROM performed'),
                         [(opened['receipt']['receipt_id'],)])

    def test_replay_full_result(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        self.day.stop('desk')
        self.day.restart('east')
        reordered = dict(reversed(tuple(admission.items())))
        retry = self.day.perform('east', 'open', admission['walk_id'], {'admission': reordered})
        self.assertEqual(retry['text'], opened['text'])
        self.assertEqual(retry['receipt'], opened['receipt'])
        self.assertEqual(retry['handoff'], opened['handoff'])
        first_w = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': retry['handoff']})
        self.day.restart('west')
        retry_w = self.day.perform('west', 'witness', admission['walk_id'], {'handoff': retry['handoff']})
        self.assertEqual(retry_w, first_w)
        self.assertEqual(self.day.rows('west', 'SELECT request_id FROM perform_requests'), [('witness',)])

    def test_point_once(self):
        edition = self.day.prepare()
        admission, opened = self.day.begin_walk(edition)
        again = self.day.perform('east', 'new-number', admission['walk_id'], {'admission': admission}, 409)
        self.assertEqual(again['error'], 'already_performed')
        self.assertEqual(again['receipt_id'], opened['receipt']['receipt_id'])
        self.assertEqual(self.day.rows('east', 'SELECT request_id FROM perform_requests'), [('open',)])
        self.assertEqual(self.day.rows('east', 'SELECT stop_id FROM performed'), [('O',)])
