from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from issue.distribution import package_digest
from records import Authenticator
from tests.support import TEST_KEY, Workday, example, scenario


class TestPreparation(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.day = self.enterContext(Workday(Path(directory)))

    def test_freeze_and_admit(self):
        route = example()
        original = route['stops'][0]['text']
        edition = self.day.prepare(route)
        route['stops'][0]['text'] = '修订只供下一次发行。'
        self.assertTrue(self.day.draft(route)['ok'])
        admission, opened = self.day.begin_walk(edition)
        self.assertEqual((admission['edition_id'], admission['hall'], admission['stop_id']),
                         (edition['edition_id'], 'east', 'O'))
        self.assertEqual(edition['packages']['east']['catalog'], {'O': original})
        self.assertEqual(opened['text'], original)
        self.assertEqual(opened['receipt']['edition_id'], edition['edition_id'])
        self.assertEqual(self.day.admit(edition), admission)

    def test_publish_replay(self):
        edition = self.day.publish(example())
        route = example()
        route['stops'][0]['text'] = ' '
        self.assertFalse(self.day.draft(route)['ok'])
        self.day.restart('desk')
        self.assertEqual(self.day.call('desk', '/publish', draft_id='day', request_id='publish-day'), edition)
        rejected = self.day.call('desk', '/publish', 409, draft_id='other', request_id='publish-day')
        self.assertEqual(rejected['error'], 'request_conflict')
        self.assertEqual(self.day.rows('desk', 'SELECT edition_id FROM publications'), [(edition['edition_id'],)])

    def test_init_preserves_edits(self):
        old = self.day.prepare()
        route = example()
        route['stops'][0]['text'] = '保存的编排修订。'
        self.assertTrue(self.day.draft(route)['ok'])
        self.day.restart('desk')
        revised = self.day.call('desk', '/publish', draft_id='day', request_id='publish-revision')
        self.assertNotEqual(revised['edition_id'], old['edition_id'])
        self.assertEqual(revised['packages']['east']['catalog']['O'], '保存的编排修订。')
        self.assertEqual(self.day.call('desk', '/publish', draft_id='day', request_id='publish-day'), old)
        self.assertEqual(self.day.begin_walk(old)[1]['text'], example()['stops'][0]['text'])
        conflict = self.day.call('desk', '/admit', 409, edition_id=revised['edition_id'], request_id='arrive')
        self.assertEqual(conflict['error'], 'request_conflict')

    def test_cycle_rejected(self):
        route = example()
        route['stops'][1]['next'] = [{'order': 1, 'to': 'O'}]
        checked = self.day.draft(route)
        self.assertFalse(checked['ok'])
        self.assertEqual(checked['problems'], [{'code': 'cycle', 'point': 'W', 'target': 'O'}])
        rejected = self.day.call('desk', '/publish', 422, draft_id='day', request_id='cycle')
        self.assertEqual(rejected['check'], checked)
        self.assertEqual(self.day.rows('desk', 'SELECT edition_id FROM publications'), [])

    def test_invalid_points(self):
        route = example()
        route['stops'][0]['next'][0]['order'] = True
        route['stops'][1]['text'] = '\t '
        route['stops'].append({'id': 'O', 'hall': 'east', 'text': '重复', 'next': []})
        errors = self.day.draft(route)['problems']
        self.assertEqual({(e['code'], e['location']) for e in errors}, {
            ('invalid_order', 'stops[0].next[0].order'), ('blank_text', 'stops[1].text'),
            ('duplicate_stop', 'stops[2].id'),
        })
        route = example()
        route['start'] = 'Z'
        route['required'][1] = 'M'
        route['stops'][0]['next'][0]['to'] = 'Q'
        errors = self.day.draft(route)['problems']
        self.assertEqual([(e['code'], e['point']) for e in errors],
                         [('unknown_start', 'Z'), ('unknown_required', 'M'), ('unknown_target', 'O')])
        self.assertEqual(errors[2]['target'], 'Q')

    def test_branch_coverage(self):
        route = example()
        route['stops'][0]['next'].append({'order': 2, 'to': 'X'})
        route['stops'].append({'id': 'X', 'hall': 'east', 'text': '偏厅终点。', 'next': []})
        check = self.day.draft(route)
        expected = {'ok': False, 'guaranteed': ['O'],
                    'problems': [{'code': 'missing_required', 'point': 'W', 'path': ['O', 'X']}]}
        actual = {key: check[key] for key in expected}
        self.assertEqual(actual, expected)
        self.assertEqual(check['reachable'], ['O', 'W', 'X'])
        refused = self.day.call('desk', '/publish', 422, draft_id='day', request_id='branches')
        effect = {'error': refused['error'], 'issuances': len(self.day.rows('desk', 'SELECT * FROM publications'))}
        expected_effect = {'error': 'draft_not_qualified', 'issuances': 0}
        self.assertEqual(effect, expected_effect)
        scenario('v2.branch_coverage', {'paths': [['O', 'W'], ['O', 'X']], 'required': ['O', 'W']},
                 expected, actual, expected_effect, effect,
                 ['editor/checks.py', 'editor/workbench.py', 'issue/editions.py'],
                 '分别沿两条边走到终点，手算两条路径点集的交集只有 O。')

    def test_foreign_mount_keeps_local(self):
        edition = self.day.prepare()
        original = self.day.mount(edition, 'east')
        refused = self.day.call('east', '/mount', 409, hall='east', package=edition['packages']['west'])
        self.assertEqual(refused['error'], 'wrong_package_hall')
        self.assertEqual(self.day.mount(edition, 'east'), original)
        self.assertEqual(self.day.begin_walk(edition)[1]['text'], example()['stops'][0]['text'])

    def test_incomplete_payload_keeps_local(self):
        edition = self.day.prepare()
        original = self.day.mount(edition, 'east')
        package = {**edition['packages']['east'], 'catalog': {}}
        bad_digest = self.day.call('east', '/mount', 422, hall='east', package=package)
        self.assertEqual(bad_digest['error'], 'invalid_package_digest')
        content = {field: package[field] for field in ('edition_id', 'hall', 'route', 'catalog')}
        package['digest'] = package_digest(content)
        package['proof'] = Authenticator(TEST_KEY).sign('mount', {'digest': package['digest']})
        incomplete = self.day.call('east', '/mount', 422, hall='east', package=package)
        self.assertEqual(incomplete['error'], 'invalid_package_catalog')
        self.day.restart('east')
        self.assertEqual(self.day.mount(edition, 'east'), original)
        self.assertEqual(self.day.rows('east', 'SELECT stop_id, text FROM catalog'),
                         [('O', example()['stops'][0]['text'])])

    def test_durable_mount_replay(self):
        edition = self.day.publish(example())
        self.day.stop('desk')
        offline = self.day.mount(edition, 'east')
        self.assertFalse(offline['reported'])
        self.day.restart('east')
        self.day.start('desk')
        pending = self.day.call('desk', '/admit', edition_id=edition['edition_id'], request_id='arrive')
        self.assertEqual(pending['missing_halls'], ['east', 'west'])
        reported = self.day.mount(edition, 'east')
        self.assertEqual(reported, {**offline, 'reported': True})
        self.assertEqual(self.day.rows('east', 'SELECT slot FROM mounted_edition'), [(1,)])

    def test_missing_mount_blocks_admission(self):
        edition = self.day.publish(example())
        self.day.mount(edition, 'east')
        pending = self.day.call('desk', '/admit', edition_id=edition['edition_id'], request_id='arrive')
        self.assertEqual(pending, {'status': 'pending', 'edition_id': edition['edition_id'],
                                   'missing_halls': ['west']})
        self.assertEqual(self.day.rows('desk', 'SELECT walk_id FROM admissions'), [])
        self.day.mount(edition, 'west')
        self.assertEqual(self.day.admit(edition)['stop_id'], 'O')

    def test_distinct_hall_ready(self):
        edition = self.day.publish(example())
        east = self.day.mount(edition, 'east')
        self.assertEqual(self.day.mount(edition, 'east'), east)
        self.assertEqual(self.day.rows('desk', 'SELECT hall FROM hall_readiness'), [('east',)])
        pending = self.day.call('desk', '/admit', edition_id=edition['edition_id'], request_id='arrive')
        self.assertEqual(pending['missing_halls'], ['west'])
        self.assertEqual(self.day.rows('desk', 'SELECT walk_id FROM admissions'), [])
        self.day.mount(edition, 'west')
        self.assertEqual(self.day.admit(edition)['hall'], 'east')

    def test_edition_readiness(self):
        first = self.day.publish(example())
        old = self.day.mount(first, 'west')
        second = self.day.publish(example('shared-wording'), 'second', 'publish-second')
        self.day.mount(second, 'east')
        fields = {'edition_id': second['edition_id'], 'hall': 'west',
                  'package_digest': old['readiness']['package_digest']}
        refusal = self.day.call('desk', '/readiness', 409, readiness={**fields,
                                'proof': Authenticator(TEST_KEY).sign('ready', fields)})
        self.assertEqual(refusal['error'], 'readiness_package_conflict')
        for edition, missing in ((first, ['east']), (second, ['west'])):
            result = self.day.call('desk', '/admit', edition_id=edition['edition_id'], request_id='arrive')
            self.assertEqual(result['missing_halls'], missing)
        self.assertEqual(self.day.rows('desk', 'SELECT walk_id FROM admissions'), [])
        refusal = self.day.call('west', '/mount', 409, hall='west', package=second['packages']['west'])
        self.assertEqual(refusal['error'], 'fixed_mount_conflict')
        self.assertEqual(self.day.mount(first, 'west'), old)
