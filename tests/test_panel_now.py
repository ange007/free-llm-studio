"""`GET /api/now` is assembled by `rigcore.panel.now` from sources that already exist: the rooms, the gateway's
carried quota files, rig-autodispatch's last decision, the guard's lanes, the failed units. These cases build the
answer from fixtures, with no review-server, and check each part of the page: the why line, the live rooms and
who is rig-owned, the plan, the queue, the quotas with their reset, the lanes short of fallbacks, the failed units.
"""
import calendar
import json
import os
import time

import conftest  # noqa: F401
from rigcore.panel import now as pn

NOW = calendar.timegm(time.strptime("2026-10-04 00:25:00", "%Y-%m-%d %H:%M:%S"))


def iso(minutes_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes_ago * 60))


def write(path, data):
    path.write_text(json.dumps(data) if not isinstance(data, str) else data)


def room(cid, status="running", silent=0.5, **fields):
    return dict({"cid": cid * 8, "task": "t-" + cid, "project": "demo", "status": status, "updated": iso(silent),
                 "queue": "reasoning", "model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "kind": "task",
                 "events": 212, "calls": 433, "refusals": 0, "prompt_tokens": 9_000_000, "completion_tokens": 5_000_000,
                 "duration_s": 600}, **fields)


def build(tmp_path, rooms=(), tasks=None, queues=None, health=None, units=("a.service",), **extra):
    mirror, state = tmp_path / "mirror", tmp_path / "state"
    mirror.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    sources = {"rooms": lambda: {"rows": list(rooms)}, "tasks": lambda: tasks or {}, "queues": lambda: queues or {},
               "health": lambda: health or {"gateway": {"ok": True}, "canvas": {"ok": True}},
               "units": lambda: list(units), "dispatches": lambda: [], "marks": lambda: []}
    sources.update(extra)
    return pn.now_answer(sources, str(mirror), str(state), NOW), mirror, state


# ------------------------------------------------------------------ the why line

def test_the_dispatchers_last_decision_is_the_why_line_and_it_is_held(tmp_path):
    out, _mirror, state = build(tmp_path)
    write(state / "last.json", {"at": NOW - 60, "decision": "refused", "code": "lanes_full", "active": 3, "max_active": 2,
                                "why": "every lane this may use is taken (3 of 2)"})
    live = [room("a"), room("b"), room("c")]                     # the lanes really are full in this snapshot
    out = pn.now_answer({"rooms": lambda: {"rows": live}, "health": lambda: {}}, str(tmp_path / "mirror"), str(state), NOW)
    assert out["why"]["code"] == "lanes_full" and out["why"]["held"] is True
    assert (out["why"]["active"], out["why"]["max_active"]) == (3, 2) and out["weather"]["held"] is True


def test_no_decision_on_record_is_unknown_and_not_held(tmp_path):
    out, _m, _s = build(tmp_path)
    assert out["why"] == {"code": "unknown", "held": False}
    assert {"key": "dispatch", "level": "unk"} in out["health"]


def test_a_decision_older_than_the_tick_is_stale_and_the_dispatch_health_goes_down(tmp_path):
    _o, _m, state = build(tmp_path)
    write(state / "last.json", {"at": NOW - 40 * 60, "decision": "idle", "code": "nothing"})
    out = pn.now_answer({"health": lambda: {}}, str(tmp_path / "mirror"), str(state), NOW)
    assert out["why"]["stale"] is True
    assert [h["level"] for h in out["health"] if h["key"] == "dispatch"] == ["down"]


def test_a_paused_lane_is_the_why_line_with_its_resume_time(tmp_path):
    out, _m, _s = build(tmp_path, health={"lane_pause": {"until": NOW + 600, "reason": "no lane answers"}})
    assert out["why"]["code"] == "lane_paused" and out["why"]["until"] == NOW + 600


# ------------------------------------------------------------------ live rooms

def test_rooms_carry_their_state_route_and_progress_from_the_one_rule(tmp_path):
    rooms = [room("a"), room("b", silent=11), room("c", silent=20), room("d", status="finished")]
    out, _m, _s = build(tmp_path, rooms)
    by = {r["cid"]: r for r in out["rooms"]}
    assert set(by) == {"aaaaaaaa", "bbbbbbbb", "cccccccc"}, "a finished room is not live"
    assert by["aaaaaaaa"]["state"] == "working" and by["bbbbbbbb"]["state"] == "waiting"
    assert by["cccccccc"]["state"] == "gaveup"
    row = by["aaaaaaaa"]
    assert (row["queue"], row["steps"], row["budget"], row["calls"], row["tokens"]) == (
        "reasoning", 212, 300, 433, 14_000_000)
    assert out["weather"] == {"live": 3, "asks": 0, "quiet": 1, "service": 0, "working": 2, "reviews": 0, "review_wait": 0, "stuck": 1, "stuck_rooms": [{"cid": "cccccccc", "task": "t-c", "review": False}],
                              "held": False, "other": {}}


def test_the_rooms_that_need_the_owner_and_the_stuck_ones_come_first(tmp_path):
    rooms = [room("a"), room("b", status="waiting_for_confirmation", pending_action="composer require x"),
             room("c", silent=20)]
    out, _m, _s = build(tmp_path, rooms)
    assert [r["state"] for r in out["rooms"]] == ["needs", "gaveup", "working"]
    assert out["rooms"][0]["note"] == "composer require x"


def test_a_reviewer_with_no_task_card_is_a_card_and_a_stuck_one_is_counted(tmp_path):
    rooms = [room("a"), room("r", review_of="abc12345", kind="review"), room("s", silent=38, review_of="abc12345", kind="review")]
    out, _m, _s = build(tmp_path, rooms)
    assert out["weather"]["live"] == 3 and out["weather"]["working"] == 2 and out["weather"]["reviews"] == 1
    assert out["rig_owned_hidden"] == 0 and [r["rig_owned"] for r in out["rooms"]].count(True) == 2
    assert out["weather"]["stuck"] == 1 and out["weather"]["stuck_rooms"][0]["cid"] == "ssssssss"


def test_machinery_rooms_stay_hidden_and_are_not_counted_as_work(tmp_path):
    out, _m, _s = build(tmp_path, [room("a"), room("m", lane="machinery")])
    assert out["rig_owned_hidden"] == 1 and out["weather"]["service"] == 1 and out["weather"]["working"] == 1


def test_a_live_reviewer_is_a_line_on_its_task_card_and_the_task_is_waiting_not_stuck(tmp_path):
    """Owner, 2026-10-18: the only rooms working were reviewers, all hidden, and their task read `stuck 55 min`."""
    rooms = [room("a", silent=55), room("r", silent=1, review_of="aaaaaaaa", kind="review"),
             room("b", silent=0.5), room("q", silent=1, review_of="bbbbbbbb", kind="review")]
    out, _m, _s = build(tmp_path, rooms)
    by = {r["cid"]: r for r in out["rooms"]}
    parent = by["aaaaaaaa"]
    assert parent["state"] == "waiting" and parent["reason"]["code"] == "review_wait" and parent["next_actor"] == "rig"
    assert [(v["cid"], v["state"], v["code"]) for v in parent["reviews"]] == [("rrrrrrrr", "working", "alive")]
    assert by["rrrrrrrr"]["on_parent"] and by["bbbbbbbb"]["state"] == "working" and len(by["bbbbbbbb"]["reviews"]) == 1
    weather = out["weather"]
    assert weather["stuck"] == 0 and weather["quiet"] == 0 and weather["review_wait"] == 1
    assert weather["working"] == 3 and weather["reviews"] == 2, "b, and both reviewers; the task waiting on its review is not working"
    assert weather["live"] == 2 and out["rig_owned_hidden"] == 2


def test_a_task_whose_reviewer_is_itself_stuck_stays_stuck_and_the_reviewer_is_counted_too(tmp_path):
    rooms = [room("a", silent=55), room("r", silent=40, review_of="aaaaaaaa", kind="review")]
    out, _m, _s = build(tmp_path, rooms)
    by = {r["cid"]: r for r in out["rooms"]}
    assert by["aaaaaaaa"]["reason"]["code"] == "stuck" and by["aaaaaaaa"]["reviews"][0]["state"] == "gaveup"
    assert out["weather"]["stuck"] == 2 and out["weather"]["review_wait"] == 0


def test_a_task_with_no_live_reviewer_is_stuck_as_before(tmp_path):
    rooms = [room("a", silent=55), room("r", status="paused", review_of="aaaaaaaa", kind="review")]
    out, _m, _s = build(tmp_path, rooms)
    assert {r["cid"]: r for r in out["rooms"]}["aaaaaaaa"]["reason"]["code"] == "stuck" and out["weather"]["stuck"] == 1


def test_a_working_reviewer_of_an_errored_task_is_a_first_screen_card_that_names_its_task(tmp_path):
    """Owner, 2026-10-18: two working reviewers sat in the folded list, their tasks errored, so only 1 of 3 was visible."""
    rooms = [room("a", status="error", silent=60, fail_code="x", last_step=NOW - 3600),
             room("r", silent=1, review_of="aaaaaaaa", kind="review"), room("b"), room("q", silent=1, review_of="bbbbbbbb", kind="review")]
    out, _m, _s = build(tmp_path, rooms)
    by = {r["cid"]: r for r in out["rooms"]}
    assert not by["rrrrrrrr"]["on_parent"] and by["rrrrrrrr"]["live"] and pn.shown_row(by["rrrrrrrr"])
    assert by["rrrrrrrr"]["review_parent"] == {"cid": "aaaaaaaa", "task": "t-a", "state": "gaveup"}
    assert by["qqqqqqqq"]["on_parent"] and not pn.shown_row(by["qqqqqqqq"]), "a live parent still carries its reviewer as a line"
    assert out["weather"]["working"] == 3 and out["weather"]["reviews"] == 2 and out["weather"]["live"] == 2


def test_the_header_counts_are_one_sentence_and_the_health_warnings_a_separate_line():
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "now.html")
    with open(path, encoding="utf-8") as handle:
        page = handle.read()
    assert ".weather .whl{display:block}" in page and '"<span class=whl>"' in page
    assert '.replace(/: (?=\\d)/g, ":\u00a0")' in page, "a count never wraps away from its label"


def test_a_failing_source_costs_its_own_part_and_is_named(tmp_path):
    def boom():
        raise RuntimeError("canvas down")
    (tmp_path / "mirror").mkdir()
    (tmp_path / "state").mkdir()
    out = pn.now_answer({"rooms": boom}, str(tmp_path / "mirror"), str(tmp_path / "state"), NOW)
    assert out["rooms"] == [] and "canvas down" in out["errors"]["rooms"]
    assert out["quotas"] == [] and out["why"]["code"] == "unknown", "everything else is still answered"


def test_the_inbox_counts_only_tasks_whose_next_actor_is_the_owner(tmp_path):
    tasks = {"demo": {"open": [
        {"id": "ask", "boxes": 3, "todo": 0, "room": {}},                                     # a verdict is the owner's
        {"id": "gone", "boxes": 3, "todo": 1, "owner_hold": {"kind": "empty", "reason": "gave up"}, "room": {}},           # the rig gave up
        {"id": "run", "boxes": 3, "todo": 1, "room": {"status": "running"}},                  # the rig's
        {"id": "wait", "boxes": 3, "todo": 1, "depends_on": "run", "room": {}},               # waiting on a task
        {"id": "new", "boxes": 3, "todo": 1, "room": {}}]}}                                   # queued
    out, _m, _s = build(tmp_path, tasks=tasks)
    assert out["inbox"] == 1 and out["inbox_gaveup"] == 1, "the badge is the decisions; the given-up task is counted apart"


# ------------------------------------------------------------------ quotas, fallbacks, units

def test_quotas_say_what_is_left_and_when_it_resets_and_leave_out_a_stale_file(tmp_path):
    _o, mirror, state = build(tmp_path)
    write(mirror / "quota-state.json", {"version": 1, "written": NOW, "baskets": {
        "openrouter": {"windows": [
            {"kind": "free band", "unit": "requests", "left": 263, "limit": 1000, "reset": NOW + 35 * 60},
            {"kind": "credit", "unit": "usd", "left": -0.2, "floor_usd": 1.0, "hold": False}]},
        "cloudflare": {"windows": [{"kind": "day", "unit": "neurons", "left": 10000, "limit": 10000, "reset": NOW - 5}]},  # yesterday
        "opencode-go": {"windows": [{"kind": "weekly", "unit": "percent", "percent": 40.0, "reset": NOW + 86400}]}}})
    write(mirror / "quota-replan.json", {"waiting": {"mistral": {"until": NOW + 3600}}})
    out = pn.now_answer({}, str(mirror), str(state), NOW)
    rows = {w["key"]: w for e in out["quotas"] for w in e["windows"]}
    free = rows["openrouter:free band"]
    assert free["left"] == 263 and free["level"] == "warn" and free["provider"] == "openrouter" and free["unit"] == "requests"
    assert free["reset"] == NOW + 35 * 60
    assert rows["openrouter:credit"]["level"] == "down" and rows["openrouter:credit"]["left"] == -0.2
    assert rows["openrouter:credit"]["floor"] == 1.0
    assert "cloudflare:day" not in rows, "a window whose own reset is past is not believed"
    assert rows["opencode-go:weekly"]["left"] == 60.0 and rows["opencode-go:weekly"]["limit"] == 100.0, "a share used shows what is left of 100"
    waiting = next(e for e in out["quotas"] if e["provider"] == "mistral")
    assert waiting["spent"]["until"] == NOW + 3600 and waiting["windows"] == [], "a provider the replanner waits for is listed with its return time"
    assert {"at": NOW + 35 * 60, "code": "quota_reset", "vars": {"quota": "openrouter · free band"}} in out["plan"]["ahead"]


def test_a_spent_window_is_down_and_a_missing_file_is_simply_absent(tmp_path):
    out, mirror, state = build(tmp_path)
    assert out["quotas"] == []
    write(mirror / "quota-state.json", {"baskets": {"openrouter": {"windows": [
        {"kind": "free band", "unit": "requests", "left": 0, "limit": 1000, "reset": NOW + 60}]}}})
    out = pn.now_answer({}, str(mirror), str(state), NOW)
    assert out["quotas"][0]["windows"][0]["level"] == "down"


def test_lanes_short_of_fallbacks_are_listed_and_healthy_ones_are_not(tmp_path):
    queues = {"deployments": {"code": "openrouter/a", "plan": "nvidia/x", "lead": "only/one"},
              "chains": [{"alias": "code", "chain": ["openrouter/b", "openrouter/c", "nvidia/d"]},
                         {"alias": "plan", "chain": ["mistral/m", "gemini/g", "groq/q"]},
                         {"alias": "lead", "chain": []}]}
    health = {"gateway": {"ok": True}, "guard": {"lanes": {"review": {"verdict": "dead", "detail": "timed out"},
                                                          "code": {"verdict": "ok"}}}}
    out, _m, _s = build(tmp_path, queues=queues, health=health)
    rows = {(f["lane"], f["code"]): f for f in out["fallbacks"]}
    assert ("code", "concentrated") in rows and rows[("code", "concentrated")]["top"] == "openrouter"
    assert ("lead", "single") in rows and ("review", "guard_dead") in rows
    assert not [f for f in out["fallbacks"] if f["lane"] in ("plan",)], "four providers: nothing to say"


def test_failed_units_from_both_hosts_and_the_health_dot(tmp_path):
    _o, mirror, state = build(tmp_path)
    (mirror / "units-gateway.txt").write_text("litellm-snapshot.service\nmodel-repair.service\n")
    out = pn.now_answer({"units": lambda: ["sk-worktree-rooms.service"]}, str(mirror), str(state), NOW)
    assert out["units"] == {"gateway": ["litellm-snapshot.service", "model-repair.service"],
                            "devtools": ["sk-worktree-rooms.service"]}
    assert {"key": "units", "level": "down", "count": 3} in out["health"]


def test_an_unreadable_units_file_means_nothing_failed_is_not_claimed_from_it(tmp_path):
    out, _m, _s = build(tmp_path, units=())
    assert out["units"] == {"gateway": [], "devtools": []}
    assert [h for h in out["health"] if h["key"] == "units"][0]["level"] == "ok"


# ------------------------------------------------------------------ the queue and the plan

def test_the_queue_groups_the_held_tasks_by_the_rigs_own_reasons(tmp_path):
    _o, _m, state = build(tmp_path)
    write(state / "last.json", {"at": NOW - 30, "decision": "refused", "code": "lanes_full",
                                "pool": {"open": 40, "projects": 7, "eligible": 2, "held": 31, "audit": 7, "other": 5},
                                "eligible": [{"project": "pie-js", "task": "pie-js-24-s18"}],
                                "held": [{"project": "pie-js", "why": "2 rooms already working (limit 2)", "count": 20, "tasks": ["a"]},
                                         {"project": "pie-js", "why": "2 rooms already working (limit 2)", "count": 5, "tasks": ["b"]},
                                         {"project": "kontrl", "why": "room cef83df6 is in error", "count": 3, "tasks": []}]})
    out = pn.now_answer({}, str(tmp_path / "mirror"), str(state), NOW)
    held = out["queue"]["held"]
    assert held[0] == {"project": "pie-js", "code": "", "category": None, "line": "", "unblock": "", "raw": "2 rooms already working (limit 2)",
                       "count": 25, "tasks": ["a", "b"]}, "a group with no code says the dispatcher's own words, scrubbed"
    assert held[1]["count"] == 3 and out["queue"]["ready"] == [{"project": "pie-js", "task": "pie-js-24-s18"}]
    assert out["queue"]["pool"]["held"] == 31


def test_the_plan_separates_what_will_happen_from_what_just_did(tmp_path):
    out, _m, _s = build(tmp_path, dispatches=lambda: [{"at": NOW - 600, "project": "demo", "task": "t-1"},
                                                      {"at": NOW - 5 * 3600, "project": "demo", "task": "old"}],
                        marks=lambda: [{"field": "told", "task": "t-2", "at": NOW - 100}])
    codes = [(r["code"], r["vars"].get("task")) for r in out["plan"]["recent"]]
    assert codes == [("audit_told", "t-2"), ("dispatched", "t-1")], "newest first, and only the last two hours"
    assert out["plan"]["ahead"] == []


def test_the_answer_is_plain_json(tmp_path):
    out, _m, _s = build(tmp_path, [room("a")])
    assert json.loads(json.dumps(out)) == out


# ------------------------------------------------------------------ the 2026-10-04 live review: counts, ring, lanes, queue, state

def test_the_ring_counts_this_runs_steps_and_a_rooms_whole_life_is_never_a_ring():
    assert pn.run_ring({"events": 4121}) == {"run_steps": None, "ring": None}, "lifetime events are not this run's steps"
    assert pn.run_ring({"events": 4121, "run_steps": 75}) == {"run_steps": 75, "ring": 25}
    assert pn.run_ring({"run_steps": 900})["ring"] == 100 and pn.run_ring({"run_steps": -3})["run_steps"] == 0


def test_live_counts_only_running_rooms_and_the_others_are_counted_by_their_own_status(tmp_path):
    rooms = [room("a"), room("b", silent=11), room("c", status="error", silent=60, fail_code="x"),
             room("d", status="paused"), room("e", status="waiting_for_confirmation", pending_action="rm x")]
    out, _m, _s = build(tmp_path, rooms)
    by = {r["cid"]: r for r in out["rooms"]}
    assert [by[c * 8]["live"] for c in "abcde"] == [True, True, False, False, True]
    assert out["weather"]["live"] == 3 and out["weather"]["other"] == {"error": 1, "paused": 1}
    assert out["weather"]["asks"] == 1 and out["weather"]["stuck"] == 0


def test_two_independent_providers_are_a_healthy_lane_and_one_provider_is_not(tmp_path):
    queues = {"deployments": {"a": "nvidia_nim/x", "b": "nvidia_nim/x"},
              "chains": [{"alias": "a", "chain": ["openrouter/y"]},                 # two links, two providers: healthy
                         {"alias": "b", "chain": ["nvidia_nim/y"]}]}                # two links, one provider
    out, _m, _s = build(tmp_path, queues=queues)
    assert [(f["lane"], f["code"]) for f in out["fallbacks"]] == [("b", "concentrated")]


def test_a_room_judged_by_its_task_says_what_the_inbox_says_and_old_attempts_are_left_to_the_task(tmp_path):
    tasks = {"demo": {"open": [
        {"id": "vicus-s1", "boxes": 3, "todo": 1, "owner_hold": {"kind": "empty", "reason": "кімната (told as 15dc6fc6) - ..."},   # the audit's mark
         "room": {"room_id": "a8" * 8, "status": "paused"}},
        {"id": "pf-03", "boxes": 3, "todo": 1, "owner_hold": {"kind": "empty", "reason": "(told as 1)"},
         "room": {"room_id": "00" * 8, "status": "paused"}}]}}
    rooms = [room("c2", task="vicus-s1"),                                            # running now
             room("00", status="paused", task="pf-03"),                              # the task's own room
             room("a8", status="error", task="vicus-s1", fail_code="x")]             # superseded attempt
    out, _m, _s = build(tmp_path, rooms, tasks=tasks)
    by = {r["task"]: r for r in out["rooms"]}
    assert sorted(by) == ["pf-03", "vicus-s1"], "the old attempt is not a card of its own"
    inbox = {c["task"]: c for c in pn._inbox.inbox_answer(tasks, rooms=rooms, now=NOW)["cards"]}
    assert by["vicus-s1"]["state"] == "working" and "vicus-s1" not in inbox, "alive on one page, not given up on the other"
    assert by["pf-03"]["state"] == inbox["pf-03"]["state"] == "gaveup"
    assert out["inbox"] == 0 and out["inbox_gaveup"] == len(inbox) == 1


def test_a_room_failure_reaches_the_page_as_a_kind_and_a_scrubbed_text_never_the_raw_exception(tmp_path):
    secret = "sk-FAKEKEYFAKEKEY1234567890abcdef"
    raw = "litellm.AuthenticationError: Invalid proxy server token passed. Received API Key = %s, key ends 1234" % secret
    out, _m, _s = build(tmp_path, [room("a", status="error", fail_detail=raw, silent=30)])
    err = out["rooms"][0]["error"]
    assert err["kind"] == "auth" and secret not in json.dumps(out) and "sk-FAKE" not in json.dumps(out)


def test_the_queue_says_it_is_not_counted_when_the_switch_is_off_and_counts_open_tasks_by_state(tmp_path):
    tasks = {"demo": {"open": [{"id": "q1", "boxes": 2, "todo": 1, "room": {}}, {"id": "q2", "boxes": 2, "todo": 1, "room": {}},
                               {"id": "g", "boxes": 2, "todo": 1, "owner_hold": {"kind": "empty", "reason": "(told as 1)"}, "room": {}}]}}
    _o, _m, state = build(tmp_path)
    write(state / "last.json", {"at": NOW - 30, "decision": "refused", "code": "switch_off", "pool": {"eligible": 0}})
    out = pn.now_answer({"tasks": lambda: tasks}, str(tmp_path / "mirror"), str(state), NOW)
    assert out["queue"]["counted"] is False and out["queue"]["open"] == {"queued": 2, "gaveup": 1}
    write(state / "last.json", {"at": NOW - 30, "decision": "refused", "code": "lanes_full", "pool": {"eligible": 1}})
    assert pn.now_answer({"tasks": lambda: tasks}, str(tmp_path / "mirror"), str(state), NOW)["queue"]["counted"] is True


# ------------------------------------------------------------------ the 2026-10-04 live review 2: one count, stuck rooms

def test_the_queue_split_by_state_is_the_inboxs_own_count_so_the_two_pages_cannot_disagree(tmp_path):
    """The Now page said needs 5 / gave up 14 where the inbox said 6 / 13: it counted without the open questions and put the
    mergeable tasks under their own state. One function (`inbox.counts`) now answers both."""
    tasks = {"demo": {"open": [
        {"id": "asked", "boxes": 3, "todo": 1, "room": {"room_id": "a" * 16, "status": "idle"}},      # a question is open
        {"id": "merge", "boxes": 3, "todo": 1, "room": {"room_id": "b" * 16, "status": "finished", "merge_ok": True}},
        {"id": "gone", "boxes": 3, "todo": 1, "owner_hold": {"kind": "empty", "reason": "(told as 1)"}, "room": {}},
        {"id": "run", "boxes": 3, "todo": 1, "room": {"status": "running"}},
        {"id": "new", "boxes": 3, "todo": 1, "room": {}}]}}
    asks = {"a" * 16: {"cid": "a" * 16, "question": "Активувати?", "options": ["a", "b"], "multi": False, "default": "",
                       "wait_minutes": 0, "asked_at": NOW - 600, "chosen": []}}
    out, _m, _s = build(tmp_path, tasks=tasks, asks=lambda: asks)
    inbox = pn._inbox.inbox_answer(tasks, asks, now=NOW)
    assert out["queue"]["open"] == inbox["open"] == {"needs": 2, "gaveup": 1, "working": 1, "queued": 1}
    assert out["inbox"] == inbox["count"] == 2 and out["inbox_gaveup"] == inbox["gaveup"] == 1


def test_stuck_rooms_count_whether_they_are_live_or_the_canvas_already_says_stuck_and_each_is_named(tmp_path):
    """Two reviewer rooms stuck for hours were `other.stuck: 2` in a grey line while the headline said `stuck: 0`."""
    rooms = [room("a"), room("r", status="stuck", silent=300, review_of="abc12345", kind="review"),
             room("s", status="stuck", silent=400, review_of="abc12345", kind="review"), room("t", silent=20)]
    out, _m, _s = build(tmp_path, rooms)
    assert out["weather"]["stuck"] == 3
    assert {r["cid"] for r in out["weather"]["stuck_rooms"]} == {"rrrrrrrr", "ssssssss", "tttttttt"}
