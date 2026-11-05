"""Merge-gate plan step 1: the breaker does not trip on a flapping base test (`breaker.remeasure_red`).

Live, 2026-11-03 21:14 UTC: the efi breaker tripped after merge 37243fdb on `pack-smoke.spec.ts > the tarball > holds the build and the three
documents, nothing else`. The store's entry for the base BEFORE the merge (da509fb3) was green when the watch began and red with the same id one
second later (`remeasured: true, was: green`); 9 of 16 efi base heads were red on that one test. A flap is not a merge.

Replayed from the recorded entries (tests/fixtures/gate_steps/base-failures-efi.json, read-only copies of CT 109's base-failures.json): the baseline the
watch took was green, the store now says red on both heads. The first look says "new failure"; the second look (after measured once more, the baseline read
again) says it is not the merge's.
"""
import importlib
import json
import shutil
import os

import pytest

import conftest  # noqa: F401

PROJECT = "components/vue-edit-form-inputs"
BEFORE = "da509fb3fec5c3e721575ea48b1d98f96e7a1729"
AFTER = "8e6ca8748fade3ed992fb25e0909bbd211edf1fe"
MERGE = "a54a5192c30a"
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gate_steps", "base-failures-efi.json")
PACK_SMOKE = "vue3 unit/build/pack-smoke.spec.ts > the tarball > holds the build and the three documents, nothing else"


def _m(name):
    return importlib.import_module("rigcore." + name)


@pytest.fixture
def world(bridge, tmp_path, monkeypatch):
    """The recorded base-failures store, the breaker's folder, and a base whose suite answers are the test's to choose."""
    breaker, onbase, config = _m("merge.breaker"), _m("onbase"), _m("common.config")
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    monkeypatch.setattr(_m("notify"), "say_all", lambda text: None)
    store = str(tmp_path / "base-failures.json")
    recorded = json.load(open(FIXTURE, encoding="utf-8"))
    # the store as it stood when the watch began: the base before the merge was measured green
    green = json.loads(json.dumps(recorded))
    green["%s|%s" % (PROJECT, BEFORE)] = {"state": "green", "ids": {}, "line": "", "at": 1793740000.0, "head": BEFORE}
    json.dump(green, open(store, "w", encoding="utf-8"))
    monkeypatch.setattr(config, "BASE_FAILURES", store)
    monkeypatch.setattr(_m("git"), "branch_head", lambda cid, project: AFTER)
    monkeypatch.setattr(breaker, "_landed", lambda project, sha: True)
    answers = {"runs": 0, "state": "red", "ids": {PACK_SMOKE: 1}}

    def run_steps(steps, app, **kw):
        answers["runs"] += 1
        return answers["state"], "`npm test`: code 1" if answers["state"] == "red" else "", "said"
    monkeypatch.setattr(onbase, "run_steps", run_steps)
    monkeypatch.setattr(onbase._result, "failing_ids", lambda said: dict(answers["ids"]) if answers["state"] == "red" else {})
    monkeypatch.setattr(onbase, "_broken_of", lambda state, line, said: "")
    folder = str(tmp_path / "snap")
    os.makedirs(folder)
    breaker.breaker_watch(PROJECT, "37243fdb", "efi-i18n-hardcoded-strings", MERGE + "0" * 28, BEFORE, False, folder=folder)

    def now_store(**entries):
        """The store as it is when the settle runs: the recorded entries (red base before, red base after), minus what a test removes."""
        data = json.load(open(FIXTURE, encoding="utf-8"))
        for key in entries.get("drop", ()):
            data.pop("%s|%s" % (PROJECT, key), None)
        json.dump(data, open(store, "w", encoding="utf-8"))
    return breaker, folder, answers, now_store


def test_the_recorded_flap_trips_nothing(world):
    """da509fb3 now red with the same id (the live store), 8e6ca874 red: the same test is red before and after - not the merge's."""
    breaker, folder, answers, now_store = world
    now_store()
    assert breaker.breaker_settle(PROJECT, folder) == "green"
    assert breaker.breaker_tripped([PROJECT], folder) is None
    assert answers["runs"] == 0, "the id is red on the base before the merge too: flaky by the store alone (2026-11-05), no second suite run"


def test_a_red_that_is_green_on_the_second_look_trips_nothing(world):
    breaker, folder, answers, now_store = world
    now_store(drop=[BEFORE])                                      # the base before the merge: green as the watch took it
    answers["state"] = "green"                                    # the second measurement of the after head
    assert breaker.breaker_settle(PROJECT, folder) == "green"
    assert breaker.breaker_tripped([PROJECT], folder) is None


def test_the_same_new_failure_red_twice_with_a_green_before_still_trips(world):
    breaker, folder, answers, now_store = world
    now_store(drop=[BEFORE])
    assert breaker.breaker_settle(PROJECT, folder) == "tripped"
    trip = breaker.breaker_tripped([PROJECT], folder)
    assert trip["failures"] == [PACK_SMOKE] or PACK_SMOKE in trip["failures"]
    assert trip["kind"] == "red" and answers["runs"] == 1


def test_a_second_measurement_with_no_verdict_is_asked_again_not_a_trip(world):
    breaker, folder, answers, now_store = world
    now_store(drop=[BEFORE])
    answers["state"] = "unmeasured"
    assert breaker.breaker_settle(PROJECT, folder) == "unmeasured"
    assert breaker.breaker_tripped([PROJECT], folder) is None and breaker.breaker_settling([PROJECT], folder) is True


def test_a_baseline_the_store_does_not_know_stays_no_trip(world):
    """`before` unknown behind a red-only-where-the-base-is-red gate (vs_base) says nothing, as before."""
    breaker, folder, answers, now_store = world
    entry = breaker.breaker_read(folder)["watch"][PROJECT][0]
    assert breaker.breaker_new_failures({"known": False, "ids": {}, "vs_base": True}, {"state": "red", "ids": {PACK_SMOKE: 1}}) is None
    assert entry["before"]["known"] is True


def test_the_switch_off_is_the_old_rule_the_first_look_trips(world, monkeypatch):
    breaker, folder, answers, now_store = world
    settings = _m("common.settings")
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key in ("breaker.remeasure_red", "breaker.ignore_flaky") else real(key, project))
    now_store()
    assert breaker.breaker_settle(PROJECT, folder) == "tripped"
    assert answers["runs"] == 0, "no second measurement with the switch off"
