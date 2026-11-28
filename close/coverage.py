def missing_required_points(obligations, received):
    completed = {receipt.stop_id for receipt in received}
    remaining = set(obligations.edition.route.required) - completed
    return [point for point in obligations.path if point in remaining]
