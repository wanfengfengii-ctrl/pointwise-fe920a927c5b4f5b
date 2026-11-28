from editor.routes import actual_path
from guide.receipts import walk_choice


def missing_required_points(obligations, received):
    completed = {receipt.stop_id for receipt in received}
    route = obligations.edition.route
    choice = walk_choice(received)
    if choice is None:
        remaining = set(route.required) - completed
        return [point for point in obligations.path if point in remaining]
    path = actual_path(route, choice)
    required = set(route.required)
    last = max(index for index, point in enumerate(path) if point in required)
    return [point for point in path[:last + 1] if point not in completed]
