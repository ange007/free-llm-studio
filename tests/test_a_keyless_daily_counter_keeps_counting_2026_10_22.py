"""`rigcore.common.counters.daily_bump` with no key (the arbiter's one rig-wide count) kept the count it was given.

Found by the F4 clock test (2026-10-22): with no `key` the slot read from the file IS the file's own dict, and `data.clear()` in the writer emptied it
before it was copied back. The first bump of a day wrote `{date, count: 1}`; the second cleared the file to `{}` and answered 0; the third started
again at 1. So `arbiter_daily_count()` never passed 1 and `ARBITER_DAILY_CAP` never held. A counter with a key (the auto-merge cap, per project) was fine.
"""
import json

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)

import rigcore.common.counters as counters


def test_a_keyless_counter_counts_past_one(tmp_path):
    path = str(tmp_path / "arbiter-daily.json")
    assert [counters.daily_bump(path) for _ in range(4)] == [1, 2, 3, 4]
    assert counters.daily_count(path) == 4
    assert json.load(open(path))["count"] == 4


def test_a_keyed_counter_still_counts_per_key(tmp_path):
    path = str(tmp_path / "automerge-daily.json")
    assert [counters.daily_bump(path, "vicus") for _ in range(3)] == [1, 2, 3]
    assert counters.daily_bump(path, "kontrl") == 1
    assert counters.daily_count(path, "vicus") == 3
