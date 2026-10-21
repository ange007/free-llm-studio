"""The IDE key after an independent security review (2026-10-21): a request rate beside the dollar limit, and writes that cannot race or double up.

  6. `max_budget` bounds PRICED spend only: a free model costs nothing however often it is asked, and the free-tier quotas are shared with the
     rooms. So the key also carries `rpm_limit` (default 30 a minute), editable beside the dollar limit, carried across a reissue, validated
     as a whole number of requests; the models stay unrestricted.
  7. Create, reissue and a limit change run one at a time; and a `/key/generate` is not blindly asked twice: after a failed one the alias is
     looked up first, because a key that landed with its answer lost has a value nobody holds.
"""
import threading

import pytest

import conftest  # noqa: F401  - puts the checkout's rigcore on the path
import idekey_gateway
import rigcore.panel.idekey as idekey

NOSLEEP = lambda gap: None                                                                              # noqa: E731


@pytest.fixture
def world(tmp_path):
    return idekey_gateway.Gateway(), str(tmp_path)


def _answer(world, action, **data):
    gateway, folder = world
    return idekey.key_answer(gateway.call, folder, action, data, sleep=NOSLEEP)


def test_a_new_key_has_a_rate_of_thirty_a_minute_and_every_model(world):
    gateway, _folder = world
    body, status = _answer(world, "create")
    made = [call for call in gateway.calls if call[0] == "/key/generate"][0][1]
    assert status == 200 and made["rpm_limit"] == 30 and made["models"] == [] and body["rpm"] == 30 and body["rpm_default"] == 30
    assert "tpm_limit" not in made, "no token-per-minute limit: one long-context step is 128k tokens"


def test_the_owner_chooses_the_rate_at_create_and_changes_it_beside_the_dollar_limit(world):
    gateway, folder = world
    assert _answer(world, "create", limit="3", rpm="12")[0]["rpm"] == 12
    assert gateway.alias("rig-ide")["rpm_limit"] == 12 and gateway.alias("rig-ide")["max_budget"] == 3.0
    body, status = _answer(world, "limit", rpm="45")
    assert status == 200 and body["rpm"] == 45 and body["limit"] == 3.0
    update = [call for call in gateway.calls if call[0] == "/key/update"][-1][1]
    assert update == {"rpm_limit": 45, "key": idekey_gateway.sha(idekey.stored(folder))}, "only what was named, by hash"
    body, status = _answer(world, "limit", limit="5", rpm="60")
    assert (status, body["limit"], body["rpm"]) == (200, 5.0, 60)


@pytest.mark.parametrize("bad", ["abc", "0", "-3", "1.5", "99999", "nan", "inf"])
def test_a_rate_that_is_not_a_whole_number_of_requests_a_minute_is_refused(world, bad):
    gateway, _folder = world
    _answer(world, "create")
    before = dict(gateway.alias("rig-ide"))
    body, status = _answer(world, "limit", rpm=bad)
    assert (status, body["code"]) == (400, "rpm") and gateway.alias("rig-ide") == before
    assert _answer(world, "create", rpm=bad)[1] in (400, 409)


def test_a_limit_call_that_names_nothing_is_refused(world):
    _answer(world, "create")
    assert _answer(world, "limit")[1] == 400 and _answer(world, "limit", limit="", rpm="")[1] == 400


def test_a_reissue_carries_the_rate_and_the_limit(world):
    gateway, folder = world
    _answer(world, "create", limit="4", rpm="7")
    old = idekey.stored(folder)
    body, status = _answer(world, "reissue")
    assert status == 200 and idekey.stored(folder) != old and (body["limit"], body["rpm"]) == (4.0, 7)
    gateway.alias("rig-ide")["rpm_limit"] = None                      # a key made before the rate existed
    assert _answer(world, "reissue")[0]["rpm"] == 30, "it gets the default, not no limit"


def test_a_generate_whose_answer_was_lost_is_not_asked_again_blindly(world):
    gateway, folder = world
    gateway.lose_answer = 1                          # the key is made, the connection drops before the answer arrives
    body, status = _answer(world, "create")
    assert status == 200, body
    paths = [call[0].split("?")[0] for call in gateway.calls]
    assert paths.count("/key/generate") == 2 and paths.count("/key/delete") == 1
    first_generate = paths.index("/key/generate")
    assert "/key/list" in paths[first_generate + 1:paths.index("/key/delete")], "the alias is looked up before anything is asked again"
    assert len([r for r in gateway.rows.values() if r["key_alias"] == "rig-ide"]) == 1
    assert gateway.knows(idekey.stored(folder)), "the key kept here is the one the gateway holds, not the lost one"


def test_a_gateway_that_keeps_failing_ends_with_no_key_and_the_reason(world):
    gateway, folder = world
    gateway.refuse["/key/generate"] = "POST /key/generate -> 500 the gateway is restarting"
    body, status = _answer(world, "create")
    assert status == 502 and "restarting" in body["error"]
    assert gateway.alias("rig-ide") is None and idekey.stored(folder) == ""
    assert len([c for c in gateway.calls if c[0] == "/key/generate"]) == 1 + len(idekey.VERIFY_BACKOFF), "bounded"


def test_two_creates_at_once_make_one_key(world):
    gateway, folder = world
    results, start = [], threading.Barrier(2)

    def one():
        start.wait()
        results.append(_answer(world, "create")[1])
    threads = [threading.Thread(target=one) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(results) == [200, 409]
    assert len([r for r in gateway.rows.values() if r["key_alias"] == "rig-ide"]) == 1 and gateway.knows(idekey.stored(folder))


def test_a_create_and_a_reissue_at_once_do_not_leave_two_keys_or_a_stale_value(world):
    gateway, folder = world
    _answer(world, "create")
    results, start = [], threading.Barrier(3)

    def one(action):
        start.wait()
        results.append(_answer(world, action)[1])
    threads = [threading.Thread(target=one, args=(action,)) for action in ("reissue", "reissue", "create")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert results.count(409) == 1, "the create finds the key there"
    assert len([r for r in gateway.rows.values() if r["key_alias"] == "rig-ide"]) == 1
    assert gateway.knows(idekey.stored(folder)), "what is kept here is the key the gateway holds"
