"""Tier 2: the settings API (`/api/dash/settings`), an autodispatch mode change, and the room limit read by every consumer.

rig-panel-2026-10-04-settings-s01/s02/s03. The real review-server, rig-autodispatch and bridge (rigcore.dispatch) run against
one scratch settings store - the registry's, which conftest points at the test's own tmp_path - so a write through the panel is
what the scheduler, the bridge and the dashboard each read back. Nothing here touches a host.
"""
import json
import os
import sys
import urllib.error
import urllib.request

import pytest

from conftest import get_json, root_conftest


def _post(base_url, body, token="", path="/api/dash/settings"):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _registry_path():
    import rigcore.common.settings as registry
    return registry.STORE


def _store():
    import rigcore.common.settings as registry
    with open(registry.STORE, encoding="utf-8") as handle:
        return json.load(handle)


def _item(answer, key):
    return next(item for item in answer["schema"] if item["key"] == key)


# ------------------------------------------------------------------------------------------------ the answer

def test_the_answer_carries_the_work_controls_with_their_rules_and_no_secret(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, answer = get_json(base_url, "/api/dash/settings")
    assert status == 200
    mode, limit = _item(answer, "dispatch.mode"), _item(answer, "rooms.max_running")
    assert (mode["section"], mode["widget"], mode["kind"], mode["default"]) == ("work", "segmented", "choice", "dry")
    assert [choice["value"] for choice in mode["choices"]] == ["off", "dry", "on"]
    assert [choice["uk"] for choice in mode["choices"]] == ["вимк", "пробно", "увімк"]
    assert mode["confirm_at"] == "on" and "витрачати квоту" in mode["confirm_uk"] and mode["uk"] == "Автозапуск задач"
    assert (limit["section"], limit["widget"], limit["kind"], limit["min"], limit["max"]) == ("work", "stepper", "number", 1, 4)
    assert limit["confirm_at"] == 2 and limit["uk"] == "Кімнат одночасно" and limit["hint_uk"]
    assert (answer["values"]["dispatch.mode"], answer["values"]["rooms.max_running"]) == ("dry", 2)
    assert answer["history"] == [] and set(answer["secrets"]) == {"token"}
    assert "dispatch.mode" in answer["reads"] and "rig-autodispatch" in answer["reads"]["dispatch.mode"]


def test_the_page_is_a_view_of_the_registry_and_keeps_the_fields_the_registry_does_not_own(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    (tmp_path / "projects" / "demo").mkdir(parents=True)
    _, answer = get_json(base_url, "/api/dash/settings")
    import rigcore.common.settings as registry
    shown = [item["key"] for item in answer["schema"]]
    assert all(item.key in shown for item in registry.SETTINGS if item.scope != "project")
    assert {"token", "chat", "allowed_users", "default_lang"} <= set(shown)
    assert {"policy__demo", "parallel__demo", "safe__demo"} <= set(shown)
    assert _item(answer, "parallel__demo")["policy_field"] == "parallel_rooms" and _item(answer, "policy__demo")["where"] == "project"
    assert not hasattr(rs, "SETTINGS_SCHEMA") and not hasattr(rs, "SETTINGS_FILE"), "the old schema and its file are gone"


# ------------------------------------------------------------------------------------------------ writing

def test_saving_the_mode_writes_the_store_once_and_the_history_keeps_the_old_value(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = _post(base_url, {"values": {"dispatch.mode": "on"}}, token)
    assert status == 200 and body == {"ok": True, "changed": {"dispatch.mode": "on"}, "refused": {}}
    stored = _store()
    assert stored["dispatch.mode"] == "on" and len(stored["history"]) == 1
    assert (stored["history"][0]["was"], stored["history"][0]["now"], stored["history"][0]["who"]) == ("dry", "on", "panel")
    _, answer = get_json(base_url, "/api/dash/settings")
    assert answer["values"]["dispatch.mode"] == "on" and answer["history"][0]["key"] == "dispatch.mode"


def test_an_unknown_key_an_out_of_range_number_and_a_bad_choice_are_refused_and_nothing_is_written(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = _post(base_url, {"values": {"no.such": 1, "rooms.max_running": 9, "dispatch.mode": "turbo"}}, token)
    assert status == 400 and body["changed"] == {} and set(body["refused"]) == {"no.such", "rooms.max_running", "dispatch.mode"}
    assert not os.path.exists(_registry_path())


def test_a_write_without_the_panel_token_is_refused(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, _body = _post(base_url, {"values": {"dispatch.mode": "off"}})
    assert status in (401, 403) and not os.path.exists(_registry_path())


def test_undo_puts_the_previous_value_back_and_says_who(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _post(base_url, {"values": {"dispatch.mode": "off"}}, token)
    _post(base_url, {"values": {"dispatch.mode": "on"}, "who": "MCP!"}, token)
    status, body = _post(base_url, {"undo": "dispatch.mode"}, token)
    assert status == 200 and body["changed"] == {"dispatch.mode": "off"}
    _, answer = get_json(base_url, "/api/dash/settings")
    assert answer["values"]["dispatch.mode"] == "off"
    assert [(entry["who"], entry["was"], entry["now"]) for entry in answer["history"]] == [
        ("panel", "on", "off"), ("mcp", "off", "on"), ("panel", "dry", "off")]
    assert _post(base_url, {"undo": "no.such"}, token)[0] == 400


def test_one_save_of_two_keys_is_one_write_and_two_history_lines(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    assert _post(base_url, {"values": {"dispatch.mode": "on", "rooms.max_running": 3, "quiet_from": "22:30"}}, token)[0] == 200
    stored = _store()
    assert [entry["key"] for entry in stored["history"]] == ["dispatch.mode", "rooms.max_running", "quiet_from"]
    assert (stored["rooms.max_running"], stored["quiet_from"]) == (3, "22:30")


def test_a_project_field_goes_through_the_same_door_into_the_same_store(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    (tmp_path / "projects" / "demo").mkdir(parents=True)
    status, body = _post(base_url, {"values": {"policy__demo": "auto-merge"}}, token)
    assert status == 200 and body["changed"] == {"policy__demo": "auto-merge"}
    assert _store()["projects"] == {"demo": "auto-merge"}
    assert _post(base_url, {"values": {"parallel__demo": 2, "safe__demo": True}}, token)[0] == 200
    assert _store()["projects"]["demo"] == {"level": "auto-merge", "parallel_rooms": 2, "parallel_safe": True}
    assert _post(base_url, {"values": {"parallel__demo": 7}}, token)[0] == 400
    _, answer = get_json(base_url, "/api/dash/settings")
    assert answer["values"]["policy__demo"] == "auto-merge" and answer["values"]["parallel__demo"] == 2
    assert tmp_path.joinpath("rig", "settings.json").exists()


def test_no_mirror_is_written_beside_the_store(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _post(base_url, {"values": {"starting_instruction": "пиши коротко", "dispatch.mode": "off"}}, token)
    written = sorted(os.path.relpath(os.path.join(root, name), str(tmp_path)).replace(os.sep, "/")
                     for root, _dirs, names in os.walk(str(tmp_path)) for name in names)
    assert "rig/settings.json" in written
    assert not [name for name in written if name.endswith(("panel-settings.json", "starting-instruction.txt", "project-policy.json"))]
    assert rs.starting_instruction() == "пиши коротко"


def test_the_messenger_save_goes_through_the_registry_too(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = _post(base_url, {"action": "save", "platform": "none", "events": {"rooms": False}}, token, "/api/dash/messenger")
    assert status == 200 and body["ok"]
    stored = _store()
    assert (stored["platform"], stored["notify_rooms"]) == ("none", False) and len(stored["history"]) == 2


# ---------------------------------------------------------------------------------- an autodispatch mode change

def _tick(ad, rows, capsys):
    """One scheduler tick with every outside call answered locally, up to the point a decision is made."""
    ad.last_dispatch_age_min = lambda: None
    ad.lane_paused = lambda: (False, "")
    ad.dispatch_lane = lambda: ("plan", "stubbed")
    ad.lane_chain = lambda lane: (["link"], "one link")
    ad.budget_ok = lambda lane, links: (True, "budget fine")
    ad.audit_verdicts = lambda: {}
    ad.tell = lambda *args, **kwargs: None
    ad.panel_get = lambda path, timeout=90: {"rows": rows} if path.endswith("/rooms") else {}
    capsys.readouterr()
    rc = ad.run(False)
    return rc, capsys.readouterr().out


@pytest.fixture
def scheduler(review_server_live, capsys):
    base_url, token, rs, tmp_path = review_server_live
    ad = root_conftest.load_autodispatch(tmp_path, env={"PANEL_STATE": str(tmp_path / "panel-state")})
    return ad, base_url, token


def test_the_switch_from_the_panel_is_what_the_next_tick_obeys(scheduler, capsys):
    ad, base_url, token = scheduler
    assert ad.mode()[0] == "dry", "a rig with no store watches and says what it would do"
    _post(base_url, {"values": {"dispatch.mode": "off"}}, token)
    assert ad.mode() == ("off", "settings: dispatch.mode = off")
    rc, out = _tick(ad, [], capsys)
    assert rc == 0 and "mode: off" in out and "the switch is off. Nothing else was read." in out and "lanes in use" not in out
    ad.write_last(0)
    with open(ad.LAST, encoding="utf-8") as handle:
        assert json.load(handle)["code"] == "switch_off"
    _post(base_url, {"values": {"dispatch.mode": "dry"}}, token)
    _, out = _tick(ad, [], capsys)
    assert "mode: dry (settings: dispatch.mode = dry)" in out and "Nothing else was read" not in out and "lanes in use" in out
    _post(base_url, {"values": {"dispatch.mode": "on"}}, token)
    _, out = _tick(ad, [], capsys)
    assert "mode: on (settings: dispatch.mode = on)" in out


def test_an_invalid_or_missing_mode_is_dry_and_the_conf_file_is_not_read(scheduler, tmp_path):
    ad, base_url, token = scheduler
    path = _registry_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"dispatch.mode": "sideways"}, handle)
    assert ad.mode()[0] == "dry"
    assert not hasattr(ad, "CONF"), "the conf file and its parser are gone"


def test_the_off_to_on_flip_still_clears_a_tripped_breaker(scheduler, capsys):
    ad, base_url, token = scheduler
    ad.write_state({"last_mode": "off", "breaker": {"tripped": True, "at": 1.0, "rooms": ["a"]}, "dispatched": []})
    ad.scheduler_failure_streak = lambda *args: []
    _post(base_url, {"values": {"dispatch.mode": "on"}}, token)
    _, out = _tick(ad, [], capsys)
    assert "dispatch.mode went off -> on; clearing the tripped failure breaker" in out


# ------------------------------------------------------------------------- the limit, read by every consumer

def _running(count):
    return [{"cid": "cid%d-aaaaaaaa" % number, "status": "running", "project": "proj%d" % number, "task": "t%d" % number,
             "updated": "2099-01-01T00:00:00Z", "calls": 5} for number in range(count)]


def test_one_value_is_the_limit_of_autodispatch_the_bridge_and_the_dashboard(scheduler, capsys, tmp_path, monkeypatch):
    ad, base_url, token = scheduler
    assert _post(base_url, {"values": {"dispatch.mode": "dry", "rooms.max_running": 1}}, token)[0] == 200

    # rig-autodispatch: one room running, a limit of one -> every lane is taken
    _, out = _tick(ad, _running(1), capsys)
    assert "lanes in use: 1 of 1" in out and "refusing: every lane this may use is taken (1 of 1)" in out
    # the dashboard's idle-lane count compares against the same number
    status, throughput = get_json(base_url, "/api/dash/throughput")
    assert status == 200 and throughput["max_active_lanes"] == 1
    # the bridge: a Telegram /task is queued with the limit named
    root_conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    import rigcore.common.quiescehold as quiescehold
    import rigcore.dispatch as dispatch
    # the gate answers a maintenance hold of THIS host (`rig-layout quiesce`, /var/lib/rig/quiesce-hold.json) before it looks at a lane: in a window the
    # refusal was the hold's sentence and nothing was queued with the limit named. This test is about the limit; the hold has its own test.
    monkeypatch.setattr(quiescehold, "QUIESCE_HOLD_FILE", str(tmp_path / "no-hold" / "quiesce-hold.json"))
    monkeypatch.setattr(quiescehold, "QUIESCE_HOLD_FILE_RO", str(tmp_path / "no-hold" / "ro" / "quiesce-hold.json"))
    queued = []
    monkeypatch.setattr(admission._canvas, "conversations",
                        lambda limit=10: [{"id": "cid0-aaaaaaaa", "execution_status": "running", "tags": {}}])
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: {})
    monkeypatch.setattr(dispatch, "queue_task", lambda text, title, projects, tier, why, **kw: queued.append(why))
    assert admission.may_start([], "", grant=False)[0] is False
    assert dispatch.start_conversation("do the thing", "a thing") is None
    assert queued == ["лейни зайняті: 1 з 1 (cid0-aaa)"]

    # raise it to 2: the scheduler has a free lane on the next tick, the bridge a free place
    assert _post(base_url, {"values": {"rooms.max_running": 2}}, token)[0] == 200
    _, out = _tick(ad, _running(1), capsys)
    assert "lanes in use: 1 of 2" in out and "every lane this may use is taken" not in out
    assert admission.may_start([], "", grant=False) == (True, "")
    # lowering it never stops a room that is running: two rooms under a limit of one are counted, not touched
    assert _post(base_url, {"values": {"rooms.max_running": 1}}, token)[0] == 200
    _, out = _tick(ad, _running(2), capsys)
    assert "lanes in use: 2 of 1" in out and "(2 of 1)" in out


def test_no_consumer_keeps_its_own_copy_of_the_limit(review_server_live):
    """The three copies (autodispatch 2, the bridge compose 4, the dashboard 2) are gone: nothing names them."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    stacks = os.path.join(root, "devtools-stacks")
    names = re.compile("MAX_ACTIVE_TASKS|AUTODISPATCH_MAX_ACTIVE|THROUGHPUT_MAX_ACTIVE")
    found = []
    for folder, dirs, files in os.walk(stacks):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__")]
        for name in files:
            path = os.path.join(folder, name)
            try:
                text = open(path, encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                continue
            if names.search(text):
                found.append(os.path.relpath(path, root))
    assert found == []
    assert "rigcore.common.config" not in sys.modules or not hasattr(sys.modules["rigcore.common.config"], "MAX_ACTIVE_TASKS")
