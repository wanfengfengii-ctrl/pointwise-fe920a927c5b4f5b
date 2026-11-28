from dataclasses import dataclass

from editor.stops import index_stops
from records import BusinessError, HALLS, is_identifier, require_fields


@dataclass(frozen=True)
class Successor:
    order: int
    target: str


@dataclass(frozen=True)
class Route:
    start: str
    required: tuple[str, ...]
    halls: dict[str, str]
    edges: dict[str, tuple[Successor, ...]]

    def to_record(self):
        return {
            'start': self.start,
            'required': list(self.required),
            'halls': dict(self.halls),
            'edges': {
                point: [{'order': edge.order, 'to': edge.target} for edge in edges]
                for point, edges in self.edges.items()
            },
        }

    @classmethod
    def from_record(cls, record):
        require_fields(record, {'start', 'required', 'halls', 'edges'}, 422)
        halls, raw_edges = record['halls'], record['edges']
        if (not isinstance(halls, dict) or not halls or not isinstance(raw_edges, dict)
                or set(halls) != set(raw_edges)
                or any(not is_identifier(point) or hall not in HALLS for point, hall in halls.items())):
            raise BusinessError('invalid_route_points', 422)
        problems = []
        required = _required_points(record['start'], record['required'], problems)
        edges = {
            point: _parse_successors(raw_edges[point], f'edges[{point}]', problems)
            for point in sorted(halls)
        }
        if problems:
            raise BusinessError('invalid_route', 422, problems=problems)
        return cls(record['start'], required, dict(halls), edges)


def _required_points(start, required, problems):
    if not is_identifier(start):
        problems.append({'code': 'invalid_start', 'location': 'start'})
    if not isinstance(required, list) or not required:
        problems.append({'code': 'invalid_required', 'location': 'required'})
        return ()
    seen = set()
    for index, point in enumerate(required):
        if not is_identifier(point) or point in seen:
            problems.append({'code': 'invalid_required_point', 'location': f'required[{index}]'})
        else:
            seen.add(point)
    return tuple(required)


def _parse_successors(raw, location, problems):
    if not isinstance(raw, list):
        problems.append({'code': 'invalid_successors', 'location': location})
        return ()
    parsed = []
    for index, edge in enumerate(raw):
        edge_location = f'{location}[{index}]'
        if not isinstance(edge, dict) or set(edge) != {'order', 'to'}:
            problems.append({'code': 'invalid_successor', 'location': edge_location})
            continue
        order, target = edge['order'], edge['to']
        if type(order) is not int:
            problems.append({'code': 'invalid_order', 'location': edge_location + '.order'})
        if not is_identifier(target):
            problems.append({'code': 'invalid_target', 'location': edge_location + '.to'})
        if type(order) is int and is_identifier(target):
            parsed.append(Successor(order, target))
    return tuple(parsed)


def build_route(payload):
    if not isinstance(payload, dict) or set(payload) != {'start', 'required', 'stops'}:
        return None, {}, [{'code': 'invalid_draft_route', 'location': 'route'}]
    stops, problems = index_stops(payload['stops'])
    required = _required_points(payload['start'], payload['required'], problems)
    edges = {}
    if isinstance(payload['stops'], list):
        for index, row in enumerate(payload['stops']):
            if isinstance(row, dict):
                parsed = _parse_successors(row.get('next'), f'stops[{index}].next', problems)
                if is_identifier(row.get('id')) and row['id'] in stops:
                    edges[row['id']] = parsed
    if problems:
        return None, stops, problems
    halls = {point: stop.hall for point, stop in stops.items()}
    return Route(payload['start'], required, halls, edges), stops, []


def ordered_successors(route, point):
    return tuple(sorted(route.edges[point], key=lambda edge: (edge.order, edge.target)))


def selected_path(route):
    return actual_path(route)


def actual_path(route, choice=None):
    point = route.start
    path = []
    seen = set()
    while point is not None:
        if point in seen:
            raise ValueError('A fixed route cannot repeat a point')
        path.append(point)
        seen.add(point)
        successors = ordered_successors(route, point)
        if not successors:
            point = None
        elif len(path) == 1 and choice is not None:
            point = choice
        else:
            point = successors[0].target
    return tuple(path)
