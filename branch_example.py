"""Run the public branching example using the service's HTTP interfaces."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_project import main as check_original_suite
from tests.support import Workday, example


def require_equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"Expected {expected!r}, got {actual!r}")


def points(receipts):
    return [receipt["stop_id"] for receipt in receipts]


def walk_after_opening(day, opening, label, expected):
    result = opening
    receipts = [opening["receipt"]]
    walk_id = receipts[0]["walk_id"]
    for step, point in enumerate(expected[1:], 1):
        handoff = result["handoff"]
        require_equal(handoff["stop_id"], point)
        result = day.perform(handoff["hall"], f"{label}-{step}", walk_id, {"handoff": handoff})
        receipt = result["receipt"]
        require_equal(receipt["previous_id"], receipts[-1]["receipt_id"])
        receipts.append(receipt)
    require_equal(points(receipts), expected)
    require_equal(result["handoff"], None)
    return receipts


def legacy_completion(day, receipts):
    first, last = receipts[0], receipts[-1]
    walk_id = first["walk_id"]
    require_equal(day.collect(walk_id, last)["status"], "pending")
    sealed = day.collect(walk_id, first)
    require_equal(sealed["status"], "complete")
    record = day.lookup(walk_id)["completion"]
    require_equal(record["completion_id"], sealed["completion_id"])
    require_equal(record["receipts"], [first, last])
    return points(record["receipts"])


def run_legacy(day, edition):
    _, opened = day.begin_walk(edition, request_id="visitor-b", perform_id="open-b")
    day.stop("desk")
    day.stop("east")
    receipts = walk_after_opening(day, opened, "b", ["O", "X", "W", "T"])
    return {"legacy_walk": points(receipts), "legacy_filed": legacy_completion(day, receipts)}


def selected_opening(day, admission):
    request = {"request_id": "open-a", "walk_id": admission["walk_id"],
               "credential": {"admission": admission}, "next_stop": "Y"}
    opened = day.call("east", "/perform", **request)
    require_equal(opened["handoff"]["stop_id"], "Y")
    day.restart("east")
    require_equal(day.call("east", "/perform", **request), opened)
    changed = dict(request, next_stop="X")
    day.call("east", "/perform", 409, **changed)
    day.call("east", "/perform", 409, **dict(changed, request_id="new-open-a"))
    require_equal(day.call("east", "/perform", **request), opened)
    return opened


def selected_completion(day, receipts):
    first, branch, merge, last = receipts
    walk_id = first["walk_id"]
    received = day.collect(walk_id, last)
    require_equal(received["received"], [last["receipt_id"]])
    require_equal(day.collect(walk_id, last), received)
    progress = [received["status"]]
    require_equal(received["status"], "pending")
    for receipt in (first, merge):
        partial = day.collect(walk_id, receipt)
        require_equal(partial["status"], "pending")
        require_equal(partial["completion_id"], None)
        lookup = day.lookup(walk_id)
        require_equal(lookup["status"], "pending")
        require_equal(lookup["completion"], None)
        progress.append(partial["status"])
    day.restart("close")
    require_equal(day.lookup(walk_id)["status"], "pending")
    sealed = day.collect(walk_id, branch)
    require_equal(sealed["status"], "complete")
    progress.append(sealed["status"])
    before_restart = day.lookup(walk_id)
    require_equal(before_restart["completion"]["completion_id"], sealed["completion_id"])
    require_equal(before_restart["completion"]["receipts"], receipts)
    day.restart("close")
    after_restart = day.lookup(walk_id)
    require_equal(after_restart, before_restart)
    return {"status_after_distinct_receipts": progress,
            "selected_filed": points(after_restart["completion"]["receipts"])}


def run_selected(day, edition):
    first = day.admit(edition, "visitor-a")
    opened_a = selected_opening(day, first)
    second, opened_b = day.begin_walk(edition, request_id="visitor-b", perform_id="open-b")
    day.stop("desk")
    day.stop("east")

    handoff = opened_a["handoff"]
    altered = dict(handoff, stop_id="X")
    day.perform("west", "a-1", first["walk_id"], {"handoff": altered}, 409)
    day.perform("west", "b-1", second["walk_id"], {"handoff": handoff}, 409)
    receipts_a = walk_after_opening(day, opened_a, "a", ["O", "Y", "W", "T"])
    receipts_b = walk_after_opening(day, opened_b, "b", ["O", "X", "W", "T"])
    result = selected_completion(day, receipts_a)
    return {"selected_walk": points(receipts_a), "legacy_walk": points(receipts_b),
            **result, "legacy_filed": legacy_completion(day, receipts_b)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("legacy", "verify", "demo"))
    mode = parser.parse_args().mode
    if mode == "verify":
        status = check_original_suite()
        if status:
            return status
    with TemporaryDirectory(prefix="qiaonan-branch-") as directory, Workday(Path(directory)) as day:
        edition = day.prepare(example("branch-choice"))
        result = run_legacy(day, edition) if mode == "legacy" else run_selected(day, edition)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
