"""The IDE key (`rigcore.panel.idekey`): one gateway virtual key for IDEs, kept on this host, with a limit and a reissue.

Against an in-memory gateway shaped like LiteLLM's admin routes (tests/idekey_gateway.py); nothing touches a real gateway or key. What it holds:
  - a key is made under the alias `rig-ide`, every model, a dollar limit per 24 h (the house 2.00 unless the owner names one), and its value is
    kept in a 0600 file - the status says it exists and shows only a mask;
  - a second create is refused; a limit that is not a sensible number of dollars is refused; a changed limit reaches the gateway;
  - a reissue kills the old key at the gateway before the new one exists, carries the limit across and spends from zero; when the gateway
    refuses the new key after the old one is gone there is no key and no stale value, never a half-state;
  - the value is never in a URL (the gateway is asked by its SHA-256) and never in a status;
  - a value on file the gateway no longer knows is not a key; a key the gateway has but this host holds no value for says so and cannot be shown.
"""
import os
import re
import stat
import sys

import pytest

import conftest  # noqa: F401  - puts the checkout's rigcore on the path
import idekey_gateway
import rigcore.panel.idekey as idekey

posix = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only")
NOW = lambda gap: None                                                                                  # noqa: E731 - a sleep that does not sleep


@pytest.fixture
def world(tmp_path):
    return idekey_gateway.Gateway(), str(tmp_path)


def _answer(world, action, **data):
    gateway, folder = world
    return idekey.key_answer(gateway.call, folder, action, data, sleep=NOW)


def test_no_key_yet_says_so(world):
    body, status = _answer(world, "status")
    assert status == 200 and body["ok"] and not body["exists"] and not body["stored"] and body["mask"] == "" and body["limit_default"] == 2.0


def test_create_makes_one_key_under_the_alias_with_the_house_limit_and_keeps_its_value_private(world):
    gateway, folder = world
    body, status = _answer(world, "create")
    assert status == 200 and body["exists"] and body["stored"] and body["limit"] == 2.0 and body["duration"] == "24h" and body["spent"] == 0
    made = [call for call in gateway.calls if call[0] == "/key/generate"][0][1]
    assert made["key_alias"] == "rig-ide" and made["models"] == [] and made["max_budget"] == 2.0 and made["budget_duration"] == "24h"
    value = idekey.stored(folder)
    assert value.startswith("sk-") and gateway.knows(value)
    assert re.fullmatch(r"sk-•{8}.{4}", body["mask"]) and value not in repr(body) and body["mask"].endswith(value[-4:])


@posix
def test_the_value_file_is_private_and_not_where_a_synced_tree_could_hold_it(world):
    gateway, folder = world
    _answer(world, "create")
    path = os.path.join(folder, idekey.KEY_FILE)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    _answer(world, "reissue")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert "/mnt/mega" not in path


def test_create_with_a_limit_of_the_owners_choosing(world):
    gateway, _folder = world
    body, status = _answer(world, "create", limit="5.5")
    assert status == 200 and body["limit"] == 5.5 and gateway.alias("rig-ide")["max_budget"] == 5.5


@pytest.mark.parametrize("bad", ["abc", "0", "-1", "1e9", "nan"])
def test_a_limit_that_is_not_a_sensible_number_of_dollars_is_refused(world, bad):
    gateway, _folder = world
    body, status = _answer(world, "create", limit=bad)
    assert status == 400 and body["code"] == "limit" and gateway.alias("rig-ide") is None
    assert not [c for c in gateway.calls if c[0] == "/key/generate"], "nothing was asked of the gateway"


def test_a_second_create_is_refused_and_leaves_the_key_alone(world):
    gateway, folder = world
    _answer(world, "create")
    before = idekey.stored(folder)
    body, status = _answer(world, "create")
    assert (status, body["code"]) == (409, "exists") and idekey.stored(folder) == before and gateway.knows(before)


def test_the_limit_can_be_changed_and_the_gateway_is_told_by_hash(world):
    gateway, folder = world
    _answer(world, "create")
    body, status = _answer(world, "limit", limit="7")
    assert status == 200 and body["limit"] == 7.0 and gateway.alias("rig-ide")["max_budget"] == 7.0
    update = [call for call in gateway.calls if call[0] == "/key/update"][0][1]
    assert update == {"key": idekey_gateway.sha(idekey.stored(folder)), "max_budget": 7.0}, "the hash, not the value, and no other field"
    assert _answer(world, "limit", limit="0")[1] == 400
    assert _answer(world, "limit")[1] == 400


def test_a_limit_with_no_key_is_a_404(world):
    assert _answer(world, "limit", limit="3")[1] == 404 and _answer(world, "reissue")[1] == 404


def test_reissue_kills_the_old_key_and_carries_the_limit_across(world):
    gateway, folder = world
    _answer(world, "create", limit="4")
    old = idekey.stored(folder)
    gateway.alias("rig-ide")["spend"] = 1.25
    assert _answer(world, "status")[0]["spent"] == 1.25
    body, status = _answer(world, "reissue")
    new = idekey.stored(folder)
    assert status == 200 and new != old and new.startswith("sk-")
    assert not gateway.knows(old), "the old key stops working at once"
    assert gateway.knows(new) and body["limit"] == 4.0 and body["spent"] == 0
    paths = [call[0].split("?")[0] for call in gateway.calls]
    assert paths.index("/key/delete") < len(paths) - 1 - paths[::-1].index("/key/generate"), "the old key is gone before the new one is made"


def test_a_refused_new_key_after_the_old_one_is_gone_leaves_no_key_and_no_stale_value(world):
    gateway, folder = world
    _answer(world, "create")
    gateway.refuse["/key/generate"] = "POST /key/generate -> 500 the gateway is restarting"
    body, status = _answer(world, "reissue")
    assert status == 502 and body["code"] == "gateway" and "restarting" in body["error"]
    del gateway.refuse["/key/generate"]
    assert idekey.stored(folder) == "" and gateway.alias("rig-ide") is None
    status_now = _answer(world, "status")[0]
    assert not status_now["exists"] and not status_now["stored"], "the page offers `create`"
    assert _answer(world, "create")[1] == 200


def test_a_key_the_gateway_does_not_find_right_after_the_mint_is_an_error_but_the_value_is_kept(world):
    gateway, folder = world
    gateway.hide_after_generate = 99
    body, status = _answer(world, "create")
    assert status == 502 and body["code"] == "unverified"
    assert gateway.knows(idekey.stored(folder)), "a live key's only copy is on disk"
    gateway.hide_after_generate = 0
    assert _answer(world, "status")[0]["stored"]


def test_a_mint_that_lands_a_moment_late_is_waited_for(world):
    gateway, folder = world
    gateway.hide_after_generate = 2
    assert _answer(world, "create")[1] == 200


def test_a_value_on_file_that_the_gateway_no_longer_knows_is_not_a_key(world):
    gateway, folder = world
    _answer(world, "create")
    gateway.rows.clear()
    body, _status = _answer(world, "status")
    assert not body["exists"] and not body["stored"] and body["mask"] == ""


def test_a_key_the_gateway_has_but_this_host_holds_no_value_for_cannot_be_shown(world):
    gateway, folder = world
    gateway.add("rig-ide", max_budget=3.0)
    body, status = _answer(world, "status")
    assert status == 200 and body["exists"] and not body["stored"] and body["mask"] == "" and body["limit"] == 3.0
    shown, code = _answer(world, "reveal")
    assert code == 409 and shown["code"] == "unkept"
    assert _answer(world, "reissue")[1] == 200 and _answer(world, "reveal")[1] == 200, "a reissue is the way to get a value"
    assert gateway.alias("rig-ide")["max_budget"] == 3.0


def test_reveal_gives_the_value_and_only_reveal_does(world):
    gateway, folder = world
    _answer(world, "create")
    value = idekey.stored(folder)
    assert _answer(world, "reveal") == ({"ok": True, "key": value}, 200)
    for action in ("status", "create", "limit", "reissue"):
        body = _answer(world, action, limit="3")[0]
        assert idekey.stored(folder) not in repr(body), action
    assert _answer(world, "what")[1] == 400


def test_the_value_is_never_sent_in_a_url(world):
    gateway, folder = world
    _answer(world, "create")
    _answer(world, "status")
    _answer(world, "limit", limit="3")
    _answer(world, "reissue")
    _answer(world, "status")
    value = idekey.stored(folder)
    assert not [call for call in gateway.calls if value in call[0] or value in repr(call[1])]


def test_a_gateway_that_does_not_answer_is_a_502_with_its_words(world):
    gateway, _folder = world
    gateway.refuse["/key/list"] = "GET /key/list -> connection refused"
    body, status = _answer(world, "status")
    assert status == 502 and "connection refused" in body["error"]


def test_a_mask_shows_a_prefix_and_four_characters_and_nothing_for_a_short_value():
    assert idekey.mask("sk-abcdefghijklmnop1234") == "sk-" + "•" * 8 + "1234"
    assert idekey.mask("short") == "" and idekey.mask("") == ""
