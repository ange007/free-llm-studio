"""`rigcore.dispatcher.*` directly: the modules the `rig-autodispatch` script's decisions moved into (docs/research/2026-10-18-autodispatch-slim-map.md).

The script's own behaviour is pinned by the ~80 test files that drive `ad.judge_task`, `ad.pick_after_split`, `ad.budget_ok` and the rest through the
script; these call the moved functions on the module that owns them, with no script in between except where a function still reads a script global
(`_legacy_dispatcher`: `provider_map`, `write_state`), and they pin the two things the move added: the script re-exports exactly what each module
exports, and a patch set on the script's module reaches the module object the moved functions were imported with, even after rigcore was purged and
imported again (a test that does that is the reason the forwarding holds module objects, not dotted names).
"""
import importlib
import json
import os
import subprocess
import time

import pytest

import conftest


@pytest.fixture(autouse=True)
def _whole_first_off():
    """These tests hold the splitter's own path for a task large by the count of its named files (BIG names five). Since 2026-11-20 such a task gets
    one whole room first (`tasks.whole_first`, tests/test_split_rules_2026_11_20.py): the rule is off here."""
    conftest.pin_setting("tasks.whole_first", False)

NAMES = ("knobs", "explain", "panelio", "laneread", "branches", "taskstate", "rooms", "eligibility", "scouting", "picking", "optional")


def _load(tmp_path, env=None):
    """The script, and the dispatcher modules this load of rigcore holds: `{name: module}`."""
    ad = conftest.load_autodispatch(tmp_path, env=dict({"PANEL_STATE": str(tmp_path / "panel"), "PROJECTS_ROOT": str(tmp_path / "projects")}, **(env or {})))
    return ad, {name: importlib.import_module("rigcore.dispatcher." + name) for name in NAMES}


def _git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)] + list(args),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


# ------------------------------------------------------------------------------------------------ the move itself

def test_the_script_re_exports_every_name_a_dispatcher_module_exports(tmp_path):
    ad, mods = _load(tmp_path)
    for name, module in mods.items():
        for exported in module.__all__:
            assert getattr(ad, exported) is getattr(module, exported), "%s.%s is not the object ad.%s is" % (name, exported, exported)


def test_a_patch_on_the_script_reaches_the_module_that_owns_the_name_even_after_rigcore_was_purged(tmp_path):
    ad, mods = _load(tmp_path)
    scouting, optional = mods["scouting"], mods["optional"]
    conftest._purge_rigcore()
    again = importlib.import_module("rigcore.dispatcher.optional")
    assert again is not optional, "the purge made a second copy of the module (what a test that re-imports rigcore does)"
    ad.rig_split = None
    assert optional.rig_split is None and scouting.scout_on() is False, "the moved function reads the module it was imported with"
    ad.MAX_PER_DAY = 5
    assert mods["knobs"].MAX_PER_DAY == 5 and again.__dict__.get("MAX_PER_DAY") is None


def test_a_name_the_dispatcher_did_not_receive_is_never_forwarded(tmp_path):
    """`moves.json` is one file for the bridge, review-server and this script: `ad.STATE = path` must stay on the script (the bridge's `STATE`
    is `rigcore.common.state.STATE`)."""
    ad, _mods = _load(tmp_path)
    import rigcore.common.state as common_state
    before = common_state.STATE
    ad.STATE = "/nowhere/state.json"
    assert common_state.STATE is before


def test_what_the_script_keeps_it_still_defines_and_the_modules_read_it_through_legacy_dispatcher(tmp_path):
    ad, mods = _load(tmp_path)
    for name in ("run", "main", "read_state", "write_state", "write_last", "mode", "panel_token", "STATE", "STATE_DIR", "LAST", "LANE_STATES"):
        assert name in ad.__dict__, name
    ad.provider_map = type("P", (), {"basket_of_params": staticmethod(lambda params, bare=False: "stub-service")})
    cfg = tmp_path / "router.yaml"
    cfg.write_text("model_list:\n- model_name: code\n  litellm_params: {model: openai/x}\n", encoding="utf-8")
    ad.ROUTER_CONFIG = str(cfg)
    assert mods["laneread"].lane_chain("code")[0] == [("code", "stub-service")], "laneread.lane_chain reads `provider_map` from the script"


def test_the_optional_parts_are_bound_and_say_nothing_when_they_imported(tmp_path):
    _ad, mods = _load(tmp_path)
    optional = mods["optional"]
    assert optional.rig_split is not None and optional.SPLIT_WHY == "" and optional.rig_scout is not None and optional.SCOUT_WHY == ""


def test_the_settings_are_read_from_the_environment_when_the_script_is_loaded(tmp_path):
    ad, mods = _load(tmp_path, env={"AUTODISPATCH_MAX_PER_DAY": "7", "AUTODISPATCH_DENY": "a,b", "AUTODISPATCH_SPLIT": "off"})
    knobs = mods["knobs"]
    assert knobs.MAX_PER_DAY == 7 and ad.MAX_PER_DAY == 7 and knobs.DENY_PROJECTS == {"a", "b"} and knobs.SPLIT_MODE == "off"
    assert knobs.ACTIONS_LOG == os.path.join(str(tmp_path / "panel"), "actions.log") and knobs.PROJECTS_ROOT == str(tmp_path / "projects")


# ------------------------------------------------------------------------------------------------ explain

def test_a_refusal_and_a_hold_are_coded_by_the_first_needle_found(tmp_path):
    _ad, mods = _load(tmp_path)
    explain = mods["explain"]
    explain._LAST.clear()
    explain.note_decision("mode: dry (settings)")
    explain.note_decision("refusing: every lane this may use is taken (3 of 2)")
    explain.note_decision("refusing: a later refusal does not replace the first")
    assert explain._LAST["mode"] == "dry" and explain._LAST["code"] == "lanes_full" and explain._LAST["decision"] == "refused"
    assert explain.hold_code("room 1234abcd is on it") == "room_on_it" and explain.hold_code("its base is broken (x)") == "base_broken"
    assert explain.hold_code("a sentence nobody coded") == ""
    codes = [code for _needle, code in explain.HOLD_CODES]
    assert len(codes) == len(set(codes)), "two needles for one code"


def test_hold_task_names_the_task_in_the_held_list_and_drops_it_from_the_eligible_one(tmp_path, capsys):
    _ad, mods = _load(tmp_path)
    explain = mods["explain"]
    explain._LAST.clear()
    explain._LAST["eligible"] = [{"project": "p", "task": "t-1"}, {"project": "p", "task": "t-2"}]
    explain.hold_task("p", "t-1", "the file says it is blocked: x")
    assert explain._LAST["held"][0]["code"] == "blocked" and explain._LAST["held"][0]["tasks"] == ["t-1"]
    assert [e["task"] for e in explain._LAST["eligible"]] == ["t-2"] and "p/t-1: held" in capsys.readouterr().out


def test_the_skip_table_is_printed_when_it_changed_or_once_an_hour_and_ignores_what_ticks_by_itself(tmp_path):
    _ad, mods = _load(tmp_path)
    explain = mods["explain"]
    one = ["  p   t-1   room(s) 4fa9bb5f, 0c11aa22 working there, 13.9 h ago"]
    same = ["  p   t-1   room(s) 0c11aa22, 4fa9bb5f working there, 14.4 h ago"]
    state = {}
    assert explain.skip_table_due(state, one, now=1000.0) is True
    assert explain.skip_table_due(state, same, now=1100.0) is False, "ages and the order of a room list are not a change"
    assert explain.skip_table_due(state, same + ["  p   t-2   new"], now=1200.0) is True
    assert explain.skip_table_due(state, same + ["  p   t-2   new"], now=1200.0 + explain.SKIP_TABLE_EVERY_S) is True, "once an hour"
    assert explain.skip_table_due({}, one, force=True) is True


# ------------------------------------------------------------------------------------------------ panelio

def test_a_failed_dispatch_is_classified_and_only_a_project_refusal_backs_the_project_off(tmp_path):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    assert panelio.classify_dispatch_failure(None, "timed out")[0] == "infra"
    assert panelio.classify_dispatch_failure(502, "bad gateway")[0] == "infra"
    assert panelio.classify_dispatch_failure(409, "room already working in x")[0] == "occupied"
    assert panelio.classify_dispatch_failure(409, "no open task file", code="")[0] == "project"
    assert panelio.classify_dispatch_failure(409, "x", code="fix_first")[0] == "occupied"
    state = {"last_attempt": 5}
    assert panelio.apply_dispatch_refusal(state, "p", 502, "boom")[0] == "infra" and "project_backoff" not in state
    assert panelio.apply_dispatch_refusal(state, "p", 409, "no open task file")[0] == "project"
    steps = [state["project_backoff"]["p"]["minutes"]]
    for _ in range(5):
        panelio.apply_dispatch_refusal(state, "p", 409, "no open task file")
        steps.append(state["project_backoff"]["p"]["minutes"])
    assert steps == [30.0, 60.0, 120.0, 240.0, 240.0, 240.0] and state["project_backoff"]["p"]["level"] == 4
    panelio.apply_dispatch_refusal(state, "p", 409, "room already working in p")
    assert "last_attempt" not in state, "taken places are no failure of this scheduler"


def test_only_a_dispatch_that_made_a_room_counts_in_the_actions_log(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio, knobs = mods["panelio"], mods["knobs"]
    stamp = lambda age_s: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() - age_s))      # noqa: E731
    log = tmp_path / "actions.log"
    log.write_text("\n".join([
        "%s dispatch demo/t-made -> {'ok': True, 'cid': 'abc'} caller=rig-autodispatch" % stamp(3600),
        "%s dispatch demo/t-refused -> {'ok': False, 'error': 'no profile'} caller=rig-autodispatch" % stamp(1800),
        "%s dispatch demo/t-old -> {'ok': True, 'cid': 'old'} caller=x" % stamp(40 * 3600),
        "%s dispatch demo/t-made -> {'ok': True, 'cid': 'def'} caller=person" % stamp(600),
        "%s note demo/t-note -> {'ok': True, 'cid': 'zzz'}" % stamp(10)]) + "\n", encoding="utf-8")
    monkeypatch.setattr(knobs, "ACTIONS_LOG", str(log))
    got = panelio.recently_dispatched_tasks(24)
    assert sorted(got) == ["t-made"] and 0.1 < got["t-made"] < 0.2, "the newest dispatch of a task, a refused or old one is nobody's"
    assert 9 < panelio.last_dispatch_age_min() < 11
    monkeypatch.setattr(knobs, "ACTIONS_LOG", str(tmp_path / "missing.log"))
    assert panelio.recently_dispatched_tasks(24) == {} and panelio.last_dispatch_age_min() is None


def test_the_audit_is_read_as_marks_judged_rooms_and_retries_and_an_unreadable_file_is_none(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio, knobs = mods["panelio"], mods["knobs"]
    audit = tmp_path / "room-audit.json"
    audit.write_text(json.dumps({"told": {"t-1": {"kind": "empty", "cid": "c1", "at": 5, "lane": "code"}, "t-2": {"kind": "wrote"}, "t-3": "junk"},
                                 "judged": {"t-1": {"cid": "c1"}, "t-4": "x"}, "retries": {"abcdef123456": 1}}), encoding="utf-8")
    monkeypatch.setattr(knobs, "ROOM_AUDIT", str(audit))
    got = panelio.audit_verdicts()
    assert list(got["marks"]) == ["t-1"] and got["marks"]["t-1"]["lane"] == "code" and got["judged"] == {"t-1": {"cid": "c1"}}
    assert got["retries"] == {"abcdef12"}
    audit.write_text("{", encoding="utf-8")
    assert panelio.audit_verdicts() is None


# ------------------------------------------------------------------------------------------------ laneread

def test_a_lane_is_its_deployments_and_their_fallbacks_in_router_order(tmp_path, monkeypatch):
    ad, mods = _load(tmp_path)
    laneread, knobs = mods["laneread"], mods["knobs"]
    ad.provider_map = type("P", (), {"basket_of_params": staticmethod(lambda params, bare=False: params["model"].split("/")[1])})
    cfg = tmp_path / "router.yaml"
    cfg.write_text("model_list:\n- {model_name: code, litellm_params: {model: openai/groq}}\n- {model_name: code-fb1, litellm_params: {model: openai/zen}}\n"
                   "router_settings:\n  fallbacks:\n  - {code: [code-fb1]}\n", encoding="utf-8")
    monkeypatch.setattr(knobs, "ROUTER_CONFIG", str(cfg))
    links, why = laneread.lane_chain("code")
    assert links == [("code", "groq"), ("code-fb1", "zen")] and "2 deployment(s) over 2 alias(es)" in why
    assert laneread.lane_chain("nope")[0] == [] and "knows no lane" in laneread.lane_chain("nope")[1]
    monkeypatch.setattr(knobs, "ROUTER_CONFIG", str(tmp_path / "gone.yaml"))
    assert laneread.lane_chain("code")[0] == []


def test_a_link_held_longer_than_a_request_waits_is_blocked_and_a_short_hold_or_a_free_one_is_not(tmp_path):
    _ad, mods = _load(tmp_path)
    laneread = mods["laneread"]
    now = 1000.0
    data = {"cooldowns": {"holds": {"known": True, "aliases": {"code": [{"model": "m1", "until": now + 5000, "kind": "429", "why": "quota"},
                                                                    {"model": "m2", "until": now + 30}]}}},
            "allowances": [{"provider": "groq", "free": True}, {"provider": "zen", "free": True}]}
    free, blocked, unknown = laneread.lane_links_free(data, "code", [("code", "groq"), ("code", "zen"), ("code", "third")], "", now)
    assert free == ["m2 (zen)"] and [b["model"] for b in blocked] == ["m1"] and blocked[0]["kind"] == "429"
    assert len(unknown) == 1 and "third" in unknown[0], "a link the gateway lists no deployment for is unknown, not free"
    paid = {"cooldowns": data["cooldowns"], "allowances": [{"provider": "groq", "free": False}, {"provider": "zen", "free": True}]}
    free, blocked, _ = laneread.lane_links_free(paid, "code", [("code", "groq"), ("code", "zen")], "", now)
    assert blocked[0]["kind"] == "paid_off", "a paid link needs its lane switched on"


# ------------------------------------------------------------------------------------------------ branches

def test_two_paths_overlap_when_one_is_the_other_or_a_folder_above_it(tmp_path):
    _ad, mods = _load(tmp_path)
    overlap = mods["branches"].paths_overlap
    assert overlap("src/a.js", "src/a.js") and overlap("src", "src/a.js") and overlap("src/a.js", "src/")
    assert not overlap("src/a.js", "src/b.js") and not overlap("", "src") and not overlap("src", "srcs/a.js")


def test_what_a_room_branch_changed_is_read_from_git_and_a_missing_branch_is_none(tmp_path):
    _ad, mods = _load(tmp_path)
    branches = mods["branches"]
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "checkout", "-q", "-b", "task/room-a")
    (root / "b.txt").write_text("b\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "work")
    _git(root, "checkout", "-q", "main")
    assert branches.commits_ahead("demo", "task/room-a") == 1 and branches.room_branch_files("demo", "task/room-a") == ["b.txt"]
    assert branches.commits_ahead("demo", "task/gone") is None and branches.room_branch_files("demo", "task/gone") is None
    assert branches.commits_ahead("", "task/room-a") is None and branches.room_branch_files("nope", "task/room-a") is None


def test_a_task_names_its_evidence_paths_and_an_overlap_with_a_running_room_is_a_sentence(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    branches = mods["branches"]
    tasks = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    (tasks / "t-1.md").write_text("---\nseverity: major\nfiles: src/a.js, src/lib/\n---\n# t\n", encoding="utf-8")
    (tasks / "t-2.md").write_text("---\nseverity: major\n---\n# no paths named\n", encoding="utf-8")
    assert "src/a.js" in branches.task_named_paths("demo", "t-1") and branches.task_named_paths("demo", "t-2") == []
    assert "an unknown overlap counts" in branches.holding_overlap("demo", "t-2", [{"cid": "aaaaaaaa11"}])
    assert branches.holding_overlap("demo", "t-2", [{"cid": "aaaaaaaa11", "reviewer": True}]) == "", "a reviewer writes nothing"
    monkeypatch.setattr(branches, "room_branch_files", lambda project, branch, workdir="": ["src/lib/x.js"])
    assert branches.holding_overlap("demo", "t-1", [{"cid": "aaaaaaaa11", "branch": "b"}]).startswith("room aaaaaaaa already changes src/lib/x.js")
    monkeypatch.setattr(branches, "room_branch_files", lambda project, branch, workdir="": ["docs/x.md"])
    assert branches.holding_overlap("demo", "t-1", [{"cid": "aaaaaaaa11", "branch": "b"}]) == ""
    monkeypatch.setattr(branches, "room_branch_files", lambda project, branch, workdir="": None)
    assert "could not be read" in branches.holding_overlap("demo", "t-1", [{"cid": "aaaaaaaa11", "branch": "b"}])


# ------------------------------------------------------------------------------------------------ rooms

def test_a_room_is_stale_only_when_its_own_numbers_say_so(tmp_path):
    _ad, mods = _load(tmp_path)
    rooms = mods["rooms"]
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3 * 3600))
    new = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))
    assert rooms.stale_room({"status": "idle", "calls": 0, "created": old})[0] is True
    assert rooms.stale_room({"status": "idle", "calls": 0, "created": new}) == (False, "")
    assert rooms.stale_room({"status": "idle", "calls": 3, "created": old}) == (False, "")
    assert rooms.stale_room({"status": "running", "calls": rooms.RUNAWAY_CALLS + 1, "created": new})[0] is True
    assert rooms.stale_room({"status": "paused", "calls": 99999, "created": old}) == (False, "")
    assert rooms.stale_room({"status": "idle", "calls": 0, "created": "not a date"}) == (False, "")


def test_a_stuck_room_counts_as_using_its_lane_until_a_later_tick_proves_it_idle(tmp_path):
    _ad, mods = _load(tmp_path)
    stuck = mods["rooms"].stuck_still_calling
    watch = {}
    assert stuck("c1", 10, "u1", watch)[0] is True and "first seen" in stuck("c2", 1, "u", watch)[1]
    assert stuck("c1", 11, "u1", watch)[0] is True, "calls moved"
    assert stuck("c1", 11, "u1", watch)[0] is False, "nothing moved across a tick"


def test_three_bad_rooms_in_a_row_are_a_streak_and_a_retry_on_the_next_rung_is_not_bad(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    rooms = mods["rooms"]
    assert rooms.streak_all_bad([("c", "p", "t", True, "x")] * 3) is True
    assert rooms.streak_all_bad([("c", "p", "t", True, "x")] * 2) is False
    assert rooms.streak_all_bad([("c", "p", "t", True, "x"), ("c", "p", "t", False, "x"), ("c", "p", "t", True, "x")]) is False
    monkeypatch.setattr(rooms, "room_ended_badly", lambda project, row: (True, "status error"))
    monkeypatch.setattr(rooms, "retried_empties", lambda: {"cccccccc"})
    dispatched = [{"cid": "aaaaaaaa11", "project": "p", "task": "t1", "at": 1}, {"cid": "bbbbbbbb22", "project": "p", "task": "t2", "at": 2},
                  {"cid": "cccccccc33", "project": "p", "task": "t3", "at": 3}, {"cid": "dddddddd44", "project": "p", "task": "t4", "at": 4}]
    by_cid = {d["cid"]: {"cid": d["cid"], "status": "error"} for d in dispatched}
    by_cid["dddddddd44"]["status"] = "running"
    judged = rooms.scheduler_failure_streak(dispatched, by_cid)
    assert [(j[0][:8], j[3]) for j in judged] == [("aaaaaaaa", True), ("bbbbbbbb", True), ("cccccccc", False)], "a running room is skipped, a retry is policy"
    assert rooms.streak_all_bad(judged) is False
    assert rooms.scheduler_failure_streak(dispatched, by_cid, floor=3.5) == []


def test_project_locks_hold_a_project_for_a_working_room_and_release_one_nothing_can_resume(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    rooms = mods["rooms"]
    monkeypatch.setattr(rooms, "room_holds_nothing", lambda room, project: "")
    monkeypatch.setattr(rooms._stale, "error_hold_left_h", lambda room: 0.0 if room["cid"].startswith("ee") else 2.5)
    monkeypatch.setattr(rooms._records, "peek_goal", lambda cid, folder=None: {})
    rows = [{"cid": "aaaaaaaa11", "status": "running", "project": "p", "branch": "task/a", "task": "t-a"},
            {"cid": "bbbbbbbb22", "status": "running", "project": "p", "review_of": "aaaaaaaa11", "task": "t-a"},
            {"cid": "cccccccc33", "status": "error", "project": "q", "task": "t-c"},
            {"cid": "eeeeeeee55", "status": "error", "project": "r", "task": "t-e"},
            {"cid": "ffffffff66", "status": "finished", "project": "s", "task": "t-f"}]
    busy, troubled, released_pauses, released_errors = rooms.project_locks(rows)
    assert [(h["cid"], h["reviewer"]) for h in busy["p"]] == [("aaaaaaaa", False), ("bbbbbbbb", True)] and "s" not in busy
    assert troubled["q"]["cid"] == "cccccccc" and troubled["q"]["left"] == 2.5 and "r" not in troubled
    assert released_errors == ["eeeeeeee on r"] and released_pauses == []
    assert [r["cid"] for r in rooms.place_rows(busy)] == ["aaaaaaaa"], "a reviewer holds no place"


# ------------------------------------------------------------------------------------------------ eligibility

def test_the_own_repository_is_never_a_usable_project_and_a_backed_off_one_waits(tmp_path):
    _ad, mods = _load(tmp_path)
    eligibility = mods["eligibility"]
    assert eligibility.project_usable("free-llm", {}, {}, {}, policy={})[2] == "other"
    state = {"project_backoff": {"demo": {"level": 2, "at": time.time() - 60, "minutes": 60.0}}}
    usable, why, category = eligibility.project_usable("demo", {}, {}, state, policy={})
    assert usable is False and category == "held" and "backed off 60 min" in why and "step 2" in why


def test_the_pool_is_ranked_by_priority_then_severity_source_and_age(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    eligibility = mods["eligibility"]
    monkeypatch.setattr(eligibility, "project_priority", lambda project: {"hi": 5}.get(project, 0))
    rows = [("lo", {"severity": "critical", "source": "analysis", "age": 9}), ("hi", {"severity": "minor", "source": "analysis", "age": 1}),
            ("lo", {"severity": "major", "source": "measurement", "age": 1}), ("lo", {"severity": "major", "source": "measurement", "age": 7})]
    ranked = sorted(rows, key=lambda r: eligibility.rank(r[0], r[1]))
    assert ranked[0][0] == "hi" and ranked[1][1]["severity"] == "critical" and ranked[2][1]["age"] == 7 and ranked[3][1]["age"] == 1


# ------------------------------------------------------------------------------------------------ one time budget for a tick

class _Clock:
    now = 1000.0

    def time(self):
        return self.now


def _tick_modules(monkeypatch, clock, ad=None, budget=400):
    """The dispatcher modules a tick budget is read by (the ones the script's own functions hold, when it is given), on a fake clock."""
    holder = ad.pick_after_split.__globals__ if ad is not None else None
    scouting = holder["_scouting"] if holder else importlib.import_module("rigcore.dispatcher.scouting")
    knobs = holder["_knobs"] if holder else importlib.import_module("rigcore.dispatcher.knobs")
    monkeypatch.setattr(scouting, "time", clock)
    monkeypatch.setattr(knobs, "TICK_BUDGET_S", budget)
    monkeypatch.setattr(knobs, "SPLIT_DEADLINE_S", 300.0)
    return scouting, knobs


def test_a_tick_does_not_start_a_step_it_cannot_finish_before_its_budget(tmp_path, monkeypatch, capsys):
    from test_task_split import BIG, _ad, _candidates, _repo
    _repo(tmp_path, {"big-1": BIG})
    ad = _ad(tmp_path)
    clock = _Clock()
    scouting, _knobs = _tick_modules(monkeypatch, clock, ad)
    asked = []
    ad.split_complete_for = lambda task: asked.append(task) or (lambda system, user: "nonsense")
    state = {}
    scouting.begin_tick(clock.now - 250)                      # 150 s of 400 left, a split's deadline is 300
    try:
        assert ad.pick_after_split(_candidates("big-1"), state, True) is None
        assert asked == [] and not state.get("split"), "the split was not started and nothing was recorded"
        assert "left for the next tick" in capsys.readouterr().out
        scouting.begin_tick(clock.now - 90)                   # 310 s left: it starts
        ad.pick_after_split(_candidates("big-1"), state, True)
        assert asked == ["big-1"]
    finally:
        scouting.end_tick()


def test_a_step_that_starts_is_given_the_time_left_and_a_call_outside_a_tick_is_unbounded(monkeypatch):
    clock = _Clock()
    scouting, _knobs = _tick_modules(monkeypatch, clock)
    scouting.begin_tick(clock.now - 250)
    try:
        assert scouting.tick_left() == 150
        assert scouting.step_deadline(300) == clock.now + 150 and scouting.step_deadline(100) == clock.now + 100
        assert scouting.step_fits("x", 100) and not scouting.step_fits("x", 151)
        assert not scouting.step_fits("x", 5000), "a step longer than the whole budget needs the whole budget, which is not what is left"
        clock.now += 500
        assert scouting.tick_left() < 0 and not scouting.step_fits("x", 30)
    finally:
        scouting.end_tick()
    assert scouting.tick_left() is None and scouting.step_deadline(300) is None and scouting.step_fits("x", 5000)
    assert scouting._bounded(None) == {} and scouting._bounded(5.0) == {"deadline": 5.0}


def test_the_gateway_call_ends_by_its_deadline_and_cuts_each_attempt_to_what_is_left(monkeypatch):
    import urllib.request
    import pytest
    split = importlib.import_module("rigcore.split")
    clock = _Clock()
    monkeypatch.setattr(split, "time", clock)
    seen = []

    class _Reply:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}).encode()

    def urlopen(request, timeout=None):
        seen.append(timeout)
        return _Reply()
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert split.gateway_complete("http://g", "k", "s", "u", deadline=clock.now + 100) == "{}" and seen == [100]
    seen.clear()
    with pytest.raises(TimeoutError):
        split.gateway_complete("http://g", "k", "s", "u", deadline=clock.now + 10)
    assert seen == [], "under MIN_ATTEMPT_S left no request is made"


def test_the_unit_timeout_is_read_from_the_unit_file_and_the_budget_is_under_it(tmp_path):
    _ad, mods = _load(tmp_path)
    knobs = mods["knobs"]
    unit = tmp_path / "x.service"
    for text, want in (("[Service]\nTimeoutStartSec=420\n", 420), ("[Service]\n# TimeoutStartSec=1\nTimeoutStartSec=7min\n", 420), ("[Service]\nTimeoutSec=1h 30s\n", 3630),
                       ("[Service]\nTimeoutStartSec=infinity\n", None), ("[Service]\nExecStart=/x\n", None)):
        unit.write_text(text, encoding="utf-8")
        assert knobs.unit_timeout_s([str(unit)]) == want, text
    assert knobs.unit_timeout_s([str(tmp_path / "missing.service")]) is None
    shipped = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "systemd", "rig-autodispatch.service")
    assert knobs.unit_timeout_s([shipped]) == 420, "the number comes out of the unit the rig ships, not out of a copy"
    assert knobs.TICK_BUDGET_S == max(60.0, knobs.UNIT_TIMEOUT_S - knobs.TICK_MARGIN_S) and knobs.TICK_BUDGET_S < knobs.UNIT_TIMEOUT_S
