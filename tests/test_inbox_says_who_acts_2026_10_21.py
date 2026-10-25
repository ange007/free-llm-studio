"""2026-10-21, the owner: tasks sit in places where nothing happens to them and look like the rig's, so nobody acts. Measured on CT 109
(`/api/inbox`, `/api/now`, `/api/dash/tasks`, `/api/dash/rooms`, 21:30 Kyiv):

- `components/pie-js` s3 was parked for the owner (`attempts`: six rooms for this version of the file, the dispatcher said `task_parked`), and the inbox
  listed it in `rig` as `working`: its newest room, `fa6666f4`, was `idle` and had said nothing for 43 hours (Now called it stuck). A room that says it runs
  and is silent past the stuck limit does not speak for its task, so the park shows, as the owner's card with what was tried.
- 74 tasks were `rig`/`queued`; 64 were `free-llm`'s (the rig's own repository: the dispatcher never opens a room there, `own_repo`) and 9 two projects the owner
  paused (`project_paused`). None of them is the rig's work: they are `stopped`, with the true reason, and `queued` counts only what will be picked up.
- The umbrellas of a split (`blocked` "split into ...") were separate rig items; each is now listed with its stages, saying which stages it waits for.

Tier 1, no network; the rows have the shapes of the live ones."""
import calendar
import os
import time

import conftest
from rigcore.panel import inbox as ib
from rigcore.panel import now as pn
from rigcore.panel import projects as pj
from rigcore.panel import stages
from rigcore.panel import states as st

NOW = calendar.timegm((2026, 10, 21, 18, 30, 0))
PIE, OWN, KONTRL = "components/pie-js", "free-llm", "kontrl"
S3 = "pie-js-30-a-mixed-selection-has-a-style-panel-s3-shared-tool-fields"
PARK = {"kind": "attempts", "reason": "parked for the owner (attempts): 6 rooms were opened for this version of the task file; edit the task file: only a change of what the room is briefed with lifts it"}
HELD = {"kind": "held", "reason": "проєкт на паузі: owner, доки власник не відновить — kontrl робить зовнішній агент"}
OWN_REPO = {"code": "own_repo", "who": "", "why": ""}
PAUSED = {"code": "project_paused", "who": "owner", "why": "kontrl робить зовнішній агент"}
CLEAN = {"gate": "", "why": "", "kind": "", "next": "", "claim": "", "pending": False, "superseded": False, "stale_brief": False}


def iso(seconds_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000000Z", time.gmtime(NOW - seconds_ago))


def row(task_id, **fields):
    """An open task row as `/api/dash/tasks` gives it."""
    return dict({"id": task_id, "severity": "minor", "age": 1.0, "todo": 0, "boxes": 0, "words": 300, "parent_task": "", "depends_on": "", "carried_from": "",
                 "blocked_on": "", "kind": "", "assumptions": [], "cleared_on": "", "rooms_opened": 0, "empty_rooms": 0, "carried_by": [], "room": {},
                 "owner_hold": None, "cause": dict(CLEAN), "carried_deps": [], "recommended_cid": "", "stop": None}, **fields)


def room_row(cid, task, project=PIE, status="finished", seconds_ago=3600, **fields):
    """A room as `/api/dash/rooms` gives it."""
    return dict({"cid": cid, "room_id": cid, "kind": "task", "review_of": "", "status": status, "task": task, "project": project, "queue": "code",
                 "updated": iso(seconds_ago), "outcome": "", "outcome_note": "", "merge_why": "", "review_verdict": "", "review_rounds": 0,
                 "merged": False, "held": False, "fail_code": "", "auto_fix_rounds": 0}, **fields)


def by_task(lines):
    return {line["task"]: line for line in lines}


# ------------------------------------------------------------------ 1. a park is the owner's, even behind a room that says it runs and says nothing

def _s3_world(last_word_ago):
    """The live s3: parked (`attempts`), six rooms, the newest `idle` and silent for `last_word_ago` seconds; a reviewer's room is not an attempt."""
    quiet = "fa6666f4-4eba-4ac1-b183-112fe5bfdb79"
    rooms = [room_row("9b110f6a-0000-4000-8000-000000000001", S3, seconds_ago=48 * 3600, outcome="done", review_verdict="changes", review_rounds=1,
                      outcome_note="Implemented sharedProps in shared-values.ts with unit test coverage.", merge_why="рев'ю просило правки (кіл: 1)"),
             room_row("ef420d6f-0000-4000-8000-000000000002", S3, status="paused", seconds_ago=65 * 3600),
             room_row("aa000001-0000-4000-8000-000000000003", S3, status="error", seconds_ago=62 * 3600, fail_code="MaxIterationsReached"),
             room_row("aa000002-0000-4000-8000-000000000004", S3, status="paused", seconds_ago=55 * 3600),
             room_row("aa000003-0000-4000-8000-000000000005", S3, status="paused", seconds_ago=50 * 3600),
             room_row(quiet, S3, status="idle", seconds_ago=last_word_ago, events=8),
             room_row("cee2cbc0-0000-4000-8000-000000000006", "review of s3", status="finished", seconds_ago=41 * 3600, review_of="9b110f6a")]
    tasks = {PIE: {"open": [row(S3, depends_on="", owner_hold=PARK, room={"room_id": rooms[0]["cid"], "cid": "9b110f6a", "status": "finished",
                                                                        "updated": rooms[0]["updated"], "review_verdict": "changes"})]}}
    return tasks, rooms


def test_a_parked_task_behind_a_room_that_is_idle_since_yesterday_is_the_owners_card_with_what_was_tried():
    tasks, rooms = _s3_world(43 * 3600)
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    assert [line["task"] for line in out["rig"]] == [], "it was `rig`/`working`: the rig does not work on it"
    card = by_task(out["cards"])[S3]
    assert (card["kind"], card["state"], card["reason"]["code"], card["reason"]["vars"]["kind"]) == ("gaveup", "gaveup", "owner_park", "attempts")
    assert card["tried"]["rooms"] == 6, "five attempts and the idle room; the reviewer's room is not an attempt"
    assert [r["cid"] for r in card["tried"]["list"]] == ["fa6666f4", "9b110f6a", "aa000003", "aa000002"], "newest first, the newest few"
    done = card["tried"]["list"][1]
    assert (done["outcome"], done["verdict"], done["rounds"], done["status"]) == ("done", "changes", 1, "finished") and "sharedProps" in done["note"]
    on = {a["key"]: a["on"] for a in card["actions"]}
    assert on == {"scratch": True, "continue": True, "split": True, "open": True, "close": True}, \
        "try again, edit, split or close it; no 'clear': a cleared_on does not lift the attempts cap (`parked.NO_CLEAR`)"
    assert (out["count"], out["gaveup"]) == (0, 1) and out["open"] == {"gaveup": 1}
    assert ib.task_answers(out)[(PIE, S3)]["next_actor"] == "owner"


def test_now_says_the_same_of_that_task_and_counts_the_dead_room_as_stuck(tmp_path):
    tasks, rooms = _s3_world(43 * 3600)
    (tmp_path / "mirror").mkdir()
    (tmp_path / "state").mkdir()
    now = pn.now_answer({"rooms": lambda: {"rows": rooms}, "tasks": lambda: tasks, "health": lambda: {"gateway": {"ok": True}}},
                        str(tmp_path / "mirror"), str(tmp_path / "state"), NOW)
    dead = next(r for r in now["rooms"] if r["cid"] == "fa6666f4")
    assert (dead["state"], dead["next_actor"], dead["reason"]["code"]) == ("gaveup", "owner", "owner_park") and dead["dead"] is True
    assert (now["inbox"], now["inbox_gaveup"]) == (0, 1) and now["weather"]["stuck"] == 1
    assert now["weather"]["stuck_rooms"] == [{"cid": "fa6666f4", "task": S3, "review": False}]


def test_a_room_that_spoke_a_minute_ago_is_a_newer_attempt_and_the_park_waits_behind_it():
    tasks, rooms = _s3_world(60)
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    assert out["cards"] == [] and [(r["task"], r["state"]) for r in out["rig"]] == [(S3, "working")]


def test_a_dead_room_with_no_park_is_given_up_on_like_a_stuck_one_and_the_limit_is_the_lanes():
    quiet = "fa6666f4-4eba-4ac1-b183-112fe5bfdb79"
    tasks = {PIE: {"open": [row("t", room={"room_id": quiet, "status": "running", "updated": iso(40 * 60)})]}}
    rooms = [room_row(quiet, "t", status="running", seconds_ago=40 * 60)]
    card = by_task(ib.inbox_answer(tasks, rooms=rooms, now=NOW)["cards"])["t"]
    assert (card["state"], card["reason"]["code"]) == ("gaveup", "room_stuck")
    slow = {"quiet_min": 2, "stuck_min": 15, "lanes": {"code": {"quiet_min": 5, "stuck_min": 90}}}      # the lead lane is slow by design
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW, limits=slow)
    assert out["cards"] == [] and out["rig"][0]["state"] == "working"
    assert st.room_dead({"status": "finished", "updated": iso(10 ** 6)}, NOW) is False and st.room_dead({"status": "running"}, NOW) is False


# ------------------------------------------------------------------ 2. what the rig does not act on is not the rig's

def _projects_world():
    """free-llm (the rig's own repository), kontrl (paused by the owner) and pie-js (normal), with the tasks of each kind the live lists had."""
    review = dict(CLEAN, gate="review_changes", why="рев'ю просило правки", fix_pending=True)
    sent_back = {"room_id": "fde3d222-0000-4000-8000-000000000009", "cid": "fde3d222", "status": "finished", "review_verdict": "changes", "auto_fix_rounds": 1,
                 "updated": iso(5 * 3600)}
    live_room = "bbbbbbbb-0000-4000-8000-00000000000a"
    refused = dict(CLEAN, gate="merge_refused_other", why="рев'ю просило правки (кіл: 1) і схвалення не давало")
    umbrella = ("split into k-umb-s1-first, k-umb-s2-second (rig-autodispatch 2026-10-12)")
    return {
        OWN: {"open": [row("backlog", stop=OWN_REPO), row("dep", depends_on="backlog", stop=OWN_REPO),
                       row("fix", stop=OWN_REPO, room=sent_back, cause=review),
                       row("run", stop=OWN_REPO, room={"room_id": live_room, "status": "running", "updated": iso(30)}),
                       row("parked", stop=OWN_REPO, owner_hold={"kind": "ladder", "reason": "parked for the owner (ladder): the last rung was rejected"})]},
        KONTRL: {"open": [row("k-queued", stop=PAUSED, owner_hold=HELD), row("k-fix", stop=PAUSED, owner_hold=HELD, room=sent_back, cause=review),
                          row("k-umb", stop=PAUSED, owner_hold=HELD, blocked_on=umbrella),
                          row("k-umb-s1-first", stop=PAUSED, owner_hold=HELD, parent_task="k-umb"),
                          row("k-umb-s2-second", stop=PAUSED, owner_hold=HELD, parent_task="k-umb", depends_on="k-umb-s1-first"),
                          row("k-merge", stop=PAUSED, owner_hold=HELD, room=dict(sent_back, review_verdict="ok", merge_ok=False), cause=refused)]},
        PIE: {"open": [row("p-queued"), row("p-taken", owner_hold={"kind": "held", "reason": "taken by claude until 20:00 UTC - doing it by hand"})]},
    }, [room_row(live_room, "run", project=OWN, status="running", seconds_ago=30),
        room_row(sent_back["room_id"], "k-fix", project=KONTRL, seconds_ago=5 * 3600, review_verdict="changes", review_rounds=1, auto_fix_rounds=1)]


def test_a_task_in_a_project_the_rig_opens_no_room_in_is_stopped_with_its_reason_and_not_the_rigs():
    tasks, rooms = _projects_world()
    out = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    assert sorted(l["task"] for l in out["rig"]) == ["fix", "p-queued", "run"], "queued for a room, a fix round the bridge sends, a room that runs"
    stopped = {l["task"]: (l["stop"], l["state"], l["next_actor"]) for l in out["stopped"]}
    assert stopped == {"backlog": ("own_repo", "paused", "nobody"), "dep": ("own_repo", "paused", "nobody"),
                       "k-queued": ("project_paused", "paused", "nobody"), "k-fix": ("project_paused", "paused", "nobody"),
                       "k-umb": ("project_paused", "waiting", "rig"), "k-umb-s1-first": ("project_paused", "paused", "nobody"),
                       "k-umb-s2-second": ("project_paused", "paused", "nobody"), "p-taken": ("taken", "paused", "nobody")}, stopped
    assert {l["task"]: l["reason"]["code"] for l in out["stopped"] if l["state"] == "paused"} == {
        "backlog": "own_repo", "dep": "own_repo", "k-queued": "project_paused", "k-fix": "project_paused", "k-umb-s1-first": "project_paused",
        "k-umb-s2-second": "project_paused", "p-taken": "taken"}, "the reason is the true one, in the line"
    assert next(l for l in out["stopped"] if l["task"] == "p-taken")["reason"]["vars"]["why"].startswith("taken by claude")
    cards = {c["task"]: (c["kind"], c["reason"]["code"]) for c in out["cards"]}
    assert cards == {"parked": ("gaveup", "owner_park"), "k-merge": ("merge", "merge_refused")}, "a park and a refused merge stay the owner's, in any project"
    assert out["open"] == {"queued": 2, "working": 1, "waiting": 1, "paused": 7, "needs": 1, "gaveup": 1}, "queued is what the dispatcher will pick up"
    assert (out["count"], out["gaveup"]) == (1, 1)
    assert not [l for l in out["rig"] if l["task"] in stopped] and len(out["rig"]) + len(out["stopped"]) + len(out["cards"]) == 13


def test_a_stopped_task_is_never_ready_and_every_page_asks_the_same_answer(tmp_path):
    tasks, rooms = _projects_world()
    inbox = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    last = {"at": NOW - 30, "decision": "idle", "code": "nothing", "pool": {"eligible": 3}, "held": [],
            "eligible": [{"project": OWN, "task": "backlog"}, {"project": KONTRL, "task": "k-queued"}, {"project": PIE, "task": "p-queued"}]}
    assert [e["task"] for e in pn.dispatch_queue(last, inbox)["ready"]] == ["p-queued"]
    (tmp_path / "mirror").mkdir()
    (tmp_path / "state").mkdir()
    now = pn.now_answer({"rooms": lambda: {"rows": rooms}, "tasks": lambda: tasks, "health": lambda: {"gateway": {"ok": True}}},
                        str(tmp_path / "mirror"), str(tmp_path / "state"), NOW)
    assert now["queue"]["open"] == inbox["open"] and (now["inbox"], now["inbox_gaveup"]) == (inbox["count"], inbox["gaveup"]), "the Now header is the inbox's"
    answers = ib.task_answers(inbox)
    assert answers[(OWN, "backlog")] == {"state": "paused", "next_actor": "nobody", "reason": {"code": "own_repo", "vars": {"who": "", "why": ""}}}
    by_room = {r["task"]: r for r in now["rooms"]}
    assert by_room["run"]["state"] == "working" and by_room["k-fix"]["state"] == "paused" and by_room["k-fix"]["reason"]["code"] == "project_paused"
    projects = pj.projects_answer(tasks, rooms=rooms, now=NOW)
    assert projects["open"] == inbox["open"], "the Projects page counts the same tasks the same way"
    own = next(p for p in projects["projects"] if p["project"] == OWN)
    assert {t["id"]: t["stop"] for t in own["tasks"]} == {"backlog": "own_repo", "dep": "own_repo", "fix": "", "run": "", "parked": ""}


def test_the_state_of_one_task_asks_for_a_stop_the_same_way_whoever_asks():
    plain = st.task_state(row("t"))
    assert (plain["state"], plain["reason"]["code"]) == ("queued", "queued")
    own = st.task_state(row("t", stop=OWN_REPO))
    assert (own["state"], own["next_actor"], own["reason"]["code"]) == ("paused", "nobody", "own_repo") and st.is_stopped(own) and not st.is_stopped(plain)
    taken = st.task_state(row("t", owner_hold={"kind": "held", "reason": "taken by me"}))
    assert (taken["reason"]["code"], taken["reason"]["vars"]["why"]) == ("taken", "taken by me")
    live = st.task_state(row("t", stop=OWN_REPO), {"status": "running"})
    assert live["state"] == "working", "a room a person started there works, whatever the dispatcher would have done"
    parked = st.task_state(row("t", stop=PAUSED, owner_hold={"kind": "rejected", "reason": "three rooms were rejected"}))
    assert (parked["state"], parked["next_actor"]) == ("gaveup", "owner"), "a park is the owner's"
    red_here = st.task_state(row("t", stop=OWN_REPO, cause=dict(CLEAN, gate="red", why="the run is red")))
    assert red_here["reason"]["code"] == "gate_failing", "the bridge hands a red room its fix round even in the rig's own repository"
    assert st.task_state(row("t", stop=PAUSED, cause=dict(CLEAN, gate="red", why="the run is red")))["reason"]["code"] == "project_paused"


# ------------------------------------------------------------------ 3. an umbrella is listed with its stages

def _split_world(stage_state):
    s1, s2, s3 = (("pie-js-30-a-mixed-selection-has-a-style-panel-s%d-%s" % (n, name)) for n, name in
                  ((1, "opacity-button-reads-mixed"), (2, "style-for-several-objects"), (3, "shared-tool-fields")))
    umbrella = "pie-js-30-a-mixed-selection-has-a-style-panel"
    rows = [row(umbrella, blocked_on="split into %s, %s, %s (re-scoped by the operator 2026-10-15)" % (s1, s2, s3)),
            row(s1, parent_task=umbrella, owner_hold=stage_state), row(s2, parent_task=umbrella, depends_on=s1), row(s3, parent_task=umbrella, depends_on=s2)]
    return umbrella, (s1, s2, s3), {PIE: {"open": rows}}


def test_an_umbrella_names_its_stages_and_each_stage_names_its_umbrella():
    umbrella, (s1, s2, s3), tasks = _split_world(None)
    out = ib.inbox_answer(tasks, now=NOW)
    lines = by_task(out["rig"])
    assert lines[umbrella]["stages"] == [s1, s2, s3] and lines[umbrella]["parent"] == ""
    assert lines[umbrella]["reason"] == {"code": "umbrella", "vars": {"n": 3, "stuck": 0, "first": "", "stages": "s1, s2, s3"}}
    assert [lines[s]["parent"] for s in (s1, s2, s3)] == [umbrella] * 3 and "stages" not in lines[s1]
    _u, _s, stuck = _split_world({"kind": "check_green_on_base", "reason": "its check is green on the base before any work"})
    out = ib.inbox_answer(stuck, now=NOW)
    assert by_task(out["rig"])[umbrella]["reason"]["code"] == "umbrella_stuck" and by_task(out["rig"])[umbrella]["reason"]["vars"]["first"] == s1
    assert [c["task"] for c in out["cards"]] == [s1], "the stage the rig gave up on is the card; the umbrella says so and is not a second item"


def test_a_big_umbrella_lists_a_few_stage_numbers_in_order():
    ids = ["x-s%d-part" % n for n in (10, 2, 1, 3, 11, 4, 5, 6, 7, 8)]
    assert stages.labels(ids) == "s1, s2, s3, s4, s5, s6, s7, s8, …" and stages.label("no-marker") == "no-marker"


# ------------------------------------------------------------------ the pages word it, in both languages

def _page(*parts):
    return conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", *parts))


def test_the_pages_have_a_place_and_words_for_the_stopped_tasks_the_tried_rooms_and_the_waiting_umbrella():
    inbox, cards, now_page, task_page = _page("pages", "inbox.html"), _page("cards.js"), _page("pages", "now.html"), _page("pages", "task.html")
    assert "id=stopped" in inbox and "stoppedHtml(stopped)" in inbox and "d.stopped" in inbox and inbox.count("i_stopped:") == 2
    assert "kid" in inbox and "r.parent" in inbox, "a stage stands under its umbrella"
    for key in ("tr_own_repo", "tr_project_paused", "tr_project_held", "tr_taken", "i_tried", "i_tried_rev", "i_triedMore", "tr_umbrella", "tr_umbrella_stuck"):
        assert cards.count(key + ":") == 2, key
    assert "{stages}" in cards and "triedHtml(c)" in cards
    for key in ("n_own_repo", "n_project_paused", "n_project_held", "n_taken"):
        assert now_page.count(key + ":") == 2, key
    assert task_page.count("k_next_idle:") == 2
