from dataclasses import dataclass

from records import HALLS, is_identifier


@dataclass(frozen=True)
class Stop:
    id: str
    hall: str
    text: str


def index_stops(rows):
    if not isinstance(rows, list) or not rows:
        return {}, [{'code': 'invalid_stops', 'location': 'stops'}]

    indexed = {}
    seen = set()
    problems = []
    for index, row in enumerate(rows):
        location = f'stops[{index}]'
        if not isinstance(row, dict):
            problems.append({'code': 'invalid_stop', 'location': location})
            continue
        point, hall, text = row.get('id'), row.get('hall'), row.get('text')
        valid_id = is_identifier(point)
        duplicate = valid_id and point in seen
        valid_hall = hall in HALLS
        valid_text = isinstance(text, str) and bool(text.strip())
        if not valid_id:
            problems.append({'code': 'invalid_stop_id', 'location': location + '.id'})
        elif duplicate:
            problems.append({'code': 'duplicate_stop', 'location': location + '.id', 'point': point})
        if not valid_hall:
            problems.append({'code': 'invalid_hall', 'location': location + '.hall', 'point': point})
        if not valid_text:
            problems.append({'code': 'blank_text', 'location': location + '.text', 'point': point})
        if valid_id:
            seen.add(point)
        if valid_id and not duplicate and valid_hall and valid_text:
            indexed[point] = Stop(point, hall, text)
    return indexed, problems
