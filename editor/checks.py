from dataclasses import dataclass

from editor.routes import ordered_successors, selected_path


@dataclass(frozen=True)
class RouteCheck:
    problems: tuple[dict, ...]
    reachable: tuple[str, ...] = ()
    guaranteed: tuple[str, ...] = ()
    path: tuple[str, ...] = ()

    def to_record(self):
        return {
            'ok': not self.problems,
            'problems': list(self.problems),
            'reachable': list(self.reachable),
            'guaranteed': list(self.guaranteed),
            'path': list(self.path),
        }


def _bad_references(route):
    if route.start not in route.halls:
        yield {'code': 'unknown_start', 'location': 'start', 'point': route.start}
    for index, point in enumerate(route.required):
        if point not in route.halls:
            yield {'code': 'unknown_required', 'location': f'required[{index}]', 'point': point}
    for point in sorted(route.halls):
        for index, edge in enumerate(route.edges[point]):
            if edge.target not in route.halls:
                yield {'code': 'unknown_target', 'location': f'edges[{point}][{index}]',
                       'point': point, 'target': edge.target}


def _walk_reachable(route):
    active = {route.start}
    finished = set()
    postorder = []
    back_edges = []
    stack = [(route.start, iter(ordered_successors(route, route.start)))]
    while stack:
        point, successors = stack[-1]
        edge = next(successors, None)
        if edge is None:
            stack.pop()
            active.remove(point)
            finished.add(point)
            postorder.append(point)
        elif edge.target in active:
            back_edges.append({'code': 'cycle', 'point': point, 'target': edge.target})
        elif edge.target not in finished:
            active.add(edge.target)
            stack.append((edge.target, iter(ordered_successors(route, edge.target))))
    return postorder, tuple(back_edges)


def _coverage(route, postorder):
    required = set(route.required)
    guaranteed = {}
    for point in postorder:
        successors = ordered_successors(route, point)
        common = set()
        if successors:
            common = guaranteed[successors[0].target].copy()
            for edge in successors[1:]:
                common.intersection_update(guaranteed[edge.target])
        if point in required:
            common.add(point)
        guaranteed[point] = common
    return guaranteed


def _omission_path(route, guaranteed, omitted):
    point = route.start
    path = [point]
    while successors := ordered_successors(route, point):
        point = next(edge.target for edge in successors if omitted not in guaranteed[edge.target])
        path.append(point)
    return path


def check_route(route):
    problems = tuple(_bad_references(route))
    if problems:
        return RouteCheck(problems)
    postorder, back_edges = _walk_reachable(route)
    reachable = tuple(sorted(postorder))
    if back_edges:
        return RouteCheck(back_edges, reachable)
    guaranteed = _coverage(route, postorder)
    covered = tuple(point for point in route.required if point in guaranteed[route.start])
    omissions = tuple(
        {'code': 'missing_required', 'point': point,
         'path': _omission_path(route, guaranteed, point)}
        for point in route.required if point not in guaranteed[route.start]
    )
    return RouteCheck(omissions, reachable, covered, () if omissions else selected_path(route))
