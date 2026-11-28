import json
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.support import Workday, example, scenario


def require_equal(actual, expected):
    if actual != expected:
        raise AssertionError(f'Expected {expected!r}, got {actual!r}')


def main():
    with TemporaryDirectory(prefix='qiaonan-workday-') as directory, Workday(Path(directory)) as day:
        route = example()
        edition = day.publish(route)
        day.mount(edition, 'east')
        pending = day.call('desk', '/admit', edition_id=edition['edition_id'], request_id='visitor')
        require_equal(pending, {'status': 'pending', 'edition_id': edition['edition_id'],
                                'missing_halls': ['west']})
        day.mount(edition, 'west')
        admission, opened = day.begin_walk(edition, request_id='visitor')
        walk_id = admission['walk_id']
        day.stop('desk')
        day.stop('east')
        witnessed = day.perform('west', 'witness', walk_id, {'handoff': opened['handoff']})
        require_equal(witnessed['text'], route['stops'][1]['text'])
        require_equal(witnessed['receipt']['previous_id'], opened['receipt']['receipt_id'])
        require_equal(witnessed['handoff'], None)
        day.restart('west')
        require_equal(day.perform('west', 'witness', walk_id, {'handoff': opened['handoff']}), witnessed)
        partial = day.collect(walk_id, witnessed['receipt'])
        require_equal(partial['missing_points'], ['O'])
        require_equal(day.collect(walk_id, witnessed['receipt']), partial)
        closed = day.collect(walk_id, opened['receipt'])
        day.restart('close')
        completion = day.lookup(walk_id)['completion']
        require_equal(completion['completion_id'], closed['completion_id'])
        require_equal(completion['receipts'], [opened['receipt'], witnessed['receipt']])
        require_equal([row['edition_id'] for row in completion['receipts']], [edition['edition_id']] * 2)
        actual = [{'hall': row['hall'], 'stop': row['stop_id']} for row in completion['receipts']]
        expected = [{'hall': 'east', 'stop': 'O'}, {'hall': 'west', 'stop': 'W'}]
        require_equal(actual, expected)
        effect = {'missing_at_first_collection': partial['missing_points'], 'status': closed['status']}
        expected_effect = {'missing_at_first_collection': ['O'], 'status': 'complete'}
        require_equal(effect, expected_effect)
        scenario('v8', {'collected_in_order': ['W', 'W', 'O'], 'route': ['O', 'W']},
                 expected, actual, expected_effect, effect,
                 ['guide/playback.py', 'close/collection.py', 'close/filing.py', 'close/lookup.py'],
                 '按手工列出的 O、W 路序核对逆序收件重开后的两份原执，重复 W 仍只清偿 W。')
        print(json.dumps({'first_admission_missing': pending['missing_halls'],
                          'offline_witness_text': witnessed['text'],
                          'first_collection_missing': partial['missing_points'],
                          'completion_route': actual}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
