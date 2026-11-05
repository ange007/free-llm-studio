"""The breaker does not trip on a test that is red on other recent base heads too (`breaker.ignore_flaky`, 2026-11-05).

Live, efi: merge af96b177 (base before cbf650a3 measured green, after 8fc8e4f9 red twice) tripped the breaker on `pack-smoke.spec.ts > the tarball >
holds the build and the three documents, nothing else`, the same test that was red on 9 of 16 recent base heads, merge or no merge (and on 11-03).
The store entries of those heads are replayed from tests/fixtures/gate_steps/base-failures-efi-2026-11-05.json (CT 109's base-failures.json, efi
keys only; no secret and no chat id in it). Only a failure id not seen red on the project's recent heads may trip.
"""
import importlib
import json
import os

import pytest

import conftest  # noqa: F401

PROJECT = "components/vue-edit-form-inputs"
BEFORE = "cbf650a3"
AFTER = "8fc8e4f9cb68dc7605e520a548d9607863f47396"
MERGE = "af96b177f452"
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gate_steps", "base-failures-efi-2026-11-05.json")
PACK_SMOKE = "vue3 unit/build/pack-smoke.spec.ts > the tarball > holds the build and the three documents, nothing else"
NEW_ID = "vue3 unit/inputs/wrapper-aria.spec.ts > the wrapper div > carries the aria label"


def _m(name):
    return importlib.import_module("rigcore." + name)


def _head_of(prefix):
    return [k.split("|")[1] for k in json.load(open(FIXTURE, encoding="utf-8")) if k.split("|")[1].startswith(prefix)][0]


@pytest.fixture
def world(bridge, tmp_path, monkeypatch):
    """The recorded store, the breaker's folder, a base whose head is the red one; `put_store(mutate)` rewrites the store before a settle."""
    breaker, config = _m("merge.breaker"), _m("common.config")
    monkeypatch.setattr(_m("common.i18n"), "lang", lambda: "en")
    said = []
    monkeypatch.setattr(_m("notify"), "say_all", said.append)
    store = str(tmp_path / "base-failures.json")
    monkeypatch.setattr(config, "BASE_FAILURES", store)
    monkeypatch.setattr(_m("git"), "branch_head", lambda cid, project: AFTER)
    monkeypatch.setattr(breaker, "_landed", lambda project, sha: True)
    before_head = _head_of(BEFORE)

    def put_store(mutate=None):
        data = json.load(open(FIXTURE, encoding="utf-8"))
        if mutate:
            mutate(data)
        json.dump(data, open(store, "w", encoding="utf-8"))
    put_store()
    folder = str(tmp_path / "snap")
    os.makedirs(folder)
    breaker.breaker_watch(PROJECT, "af96b177", "efi-a11y-aria-on-wrapper-div-s2", MERGE + "0" * 28, before_head, False, folder=folder)
    return breaker, folder, said, put_store


def _key(head):
    return "%s|%s" % (PROJECT, head)


def test_the_recorded_flaky_test_trips_nothing_and_is_named_once(world):
    breaker, folder, said, put_store = world
    assert breaker.breaker_settle(PROJECT, folder) == "green"
    assert breaker.breaker_tripped([PROJECT], folder) is None
    # the store names the test twice (its short title and the full id): one notice each
    assert len(said) == 2 and all("flaky" in text for text in said) and any(PACK_SMOKE in text for text in said)
    # a second merge on the same flaky test: judged green again, said no more
    breaker.breaker_watch(PROJECT, "bb", "another", MERGE + "1" * 28, _head_of(BEFORE), False, folder=folder)
    assert breaker.breaker_settle(PROJECT, folder) == "green"
    assert len(said) == 2


def test_a_new_id_next_to_the_flaky_one_still_trips_and_only_it_is_named(world):
    breaker, folder, said, put_store = world

    def add(data):
        data[_key(AFTER)]["ids"][NEW_ID] = 1
    put_store(add)
    assert breaker.breaker_settle(PROJECT, folder) == "tripped"
    assert breaker.breaker_tripped([PROJECT], folder)["failures"] == [NEW_ID]


def test_a_test_never_red_on_the_recent_heads_trips(world):
    """The same red at the same head with no history of it anywhere else: the old rule, still a trip."""
    breaker, folder, said, put_store = world

    def only_after(data):
        for key in [k for k in data if k != _key(AFTER) and data[k].get("state") == "red"]:
            data[key]["state"], data[key]["ids"] = "green", {}
    put_store(only_after)
    assert breaker.breaker_settle(PROJECT, folder) == "tripped"
    assert PACK_SMOKE in breaker.breaker_tripped([PROJECT], folder)["failures"]


def test_the_switch_off_is_the_old_rule(world, monkeypatch):
    breaker, folder, said, put_store = world
    settings = _m("common.settings")
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == "breaker.ignore_flaky" else real(key, project))
    assert breaker.breaker_settle(PROJECT, folder) == "tripped"
    assert said and "flaky" not in said[0]


def test_only_the_last_ten_heads_count_and_the_judged_head_never_does(world):
    breaker, folder, said, put_store = world
    config = _m("common.config")
    data = {}
    for n in range(12):                                           # head h0 (oldest) .. h11 (newest); only h0 is red on "old"
        data["p|h%d" % n] = {"state": "red" if n == 0 else "green", "ids": {"old": 1} if n == 0 else {}, "at": 1000.0 + n, "head": "h%d" % n}
    data["p|h5"] = {"state": "red", "ids": {"mid": 1}, "at": 1005.0, "head": "h5"}
    json.dump(data, open(config.BASE_FAILURES, "w", encoding="utf-8"))
    assert breaker.breaker_flaky_ids("p", "h11") == {"mid"}, "h0 is the 12th head back (11 others, 10 kept): out"
    assert breaker.breaker_flaky_ids("p", "h5") == set(), "the judged head's own red is not evidence against itself"
    assert breaker.breaker_flaky_ids("other", "h11") == set()
