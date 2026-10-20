"""`GET /api/projects` is assembled by `rigcore.panel.projects`: one row per project, the open tasks under it, and no
state or count of its own - every one is the inbox's (`rigcore.panel.inbox`, which is `rigcore.panel.states`), so the
Projects page, the Now page and the inbox's badge cannot disagree.
"""
import calendar
import time

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import inbox as ib
from rigcore.panel import now as pn
from rigcore.panel import projects as pj

NOW = calendar.timegm(time.strptime("2026-10-04 12:00:00", "%Y-%m-%d %H:%M:%S"))
CID_A = "aaaaaaaa-1111-2222-3333-444444444444"
CID_B = "bbbbbbbb-1111-2222-3333-444444444444"
CID_C = "cccccccc-1111-2222-3333-444444444444"
CID_D = "ffffffff-1111-2222-3333-444444444444"


def iso(minutes_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - minutes_ago * 60))


def row(task_id, room=None, **fields):
    return dict({"id": task_id, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5},
                room=room or {}, **fields)


def done(task_id, days_ago, how="merged", sha="0123456789abcdef", summary="сталося"):
    return {"id": task_id, "closed_at": time.strftime("%Y-%m-%d", time.localtime(NOW - days_ago * 86400)), "how": how,
            "merged_sha": sha, "rooms": [], "summary": summary}


def fleet():
    """Three projects: one with everything in it, one the rig works alone, one with only closed work."""
    return {
        "vicus": {"open": [
            row("v-verdict", todo=0),
            row("v-gone", owner_hold={"kind": "empty", "reason": "(told as 1)"}, room={"room_id": CID_B, "status": "finished", "updated": iso(3 * 24 * 60)}),
            row("v-merge", room={"room_id": CID_C, "status": "finished", "merge_ok": True, "updated": iso(200)}),
            row("v-run", room={"room_id": CID_A, "status": "running"}),
            row("v-queued"),
        ], "done": 31, "done_recent": [done("v-old", 1), done("v-hand", 2, how="closed by hand", sha=""), done("v-older", 20)]},
        "pie-js": {"open": [
            row("pie-umb", blocked_on="split into pie-umb-s1, pie-umb-s2", about="**a** `big` umbrella"),
            row("pie-umb-s1", parent_task="pie-umb", room={"room_id": "dddddddd-1", "status": "running"}),
            row("pie-umb-s2", parent_task="pie-umb", depends_on="pie-umb-s1"),
            row("pie-solo", about="x" * 300),
        ], "done": 0, "done_recent": []},
        "libs/foundation": {"open": [], "done": 2, "done_recent": [done("f-1", 0)]},
    }


def answer(tasks=None, **kw):
    return pj.projects_answer(tasks or fleet(), kw.pop("asks", None), kw.pop("rooms", None), kw.pop("automerge", ()), NOW)


def by_project(out):
    return {p["project"]: p for p in out["projects"]}


def tasks_of(project):
    return {t["id"]: t for t in project["tasks"]}


# ------------------------------------------------------------------ the one count

def test_the_counts_of_the_projects_are_the_inboxs_own_and_sum_to_it():
    tasks = fleet()
    rooms = [{"cid": CID_A, "project": "vicus", "task": "v-run", "status": "running", "updated": iso(1)},
             {"cid": "dddddddd-1", "project": "pie-js", "task": "pie-umb-s1", "status": "running", "updated": iso(1)}]
    out = answer(tasks, rooms=rooms)
    inbox = ib.inbox_answer(tasks, rooms=rooms, now=NOW)
    assert (out["count"], out["gaveup"], out["open"]) == (inbox["count"], inbox["gaveup"], inbox["open"])
    assert out["open"] == ib.counts(inbox["cards"], inbox["rig"])["open"], "the function the other pages use"
    summed = {}
    for p in out["projects"]:
        for state, n in p["open"].items():
            summed[state] = summed.get(state, 0) + n
        assert sum(p["open"].values()) == p["total"] == len(p["tasks"]), p["project"]
    assert summed == out["open"] and out["tasks"] == sum(out["open"].values()) == 9


def test_the_projects_total_is_what_the_now_page_calls_the_queue(tmp_path):
    tasks = fleet()
    (tmp_path / "mirror").mkdir()
    (tmp_path / "state").mkdir()
    now = pn.now_answer({"tasks": lambda: tasks}, str(tmp_path / "mirror"), str(tmp_path / "state"), NOW)
    out = answer(tasks)
    assert now["queue"]["open"] == out["open"] and now["inbox"] == out["count"] and now["inbox_gaveup"] == out["gaveup"]


def test_a_mergeable_task_is_a_decision_unless_the_project_merges_by_itself():
    tasks = {"vicus": {"open": [row("m", room={"room_id": CID_C, "status": "finished", "merge_ok": True})]}}
    mine = by_project(answer(tasks))["vicus"]
    assert mine["open"] == {"needs": 1} and mine["tasks"][0]["state"] == "mergeable" and mine["tasks"][0]["mine"] is True
    auto = by_project(answer(tasks, automerge={"vicus"}))["vicus"]
    assert auto["open"] == {"mergeable": 1} and auto["automerge"] is True and auto["tasks"][0]["mine"] is False


def test_a_question_whose_task_has_no_file_still_counts_in_its_project():
    asks = {CID_D: {"cid": CID_D, "question": "Так чи ні?", "options": ["Так", "Ні"], "multi": False, "default": "", "wait_minutes": 0,
                    "asked_at": NOW - 600, "chosen": []}}
    rooms = [{"cid": CID_D, "project": "kontrl", "task": "k-gone", "status": "idle", "updated": iso(5)}]
    out = answer(asks=asks, rooms=rooms)
    assert by_project(out)["kontrl"]["open"] == {"needs": 1}
    assert out["open"]["needs"] == ib.inbox_answer(fleet(), asks, rooms, now=NOW)["open"]["needs"]


# ------------------------------------------------------------------ what a row says

def test_a_row_names_what_runs_the_last_merge_and_the_oldest_wait_for_the_owner():
    rooms = [{"cid": CID_A, "project": "vicus", "task": "v-run", "status": "running", "updated": iso(1)}]
    vicus = by_project(answer(rooms=rooms))["vicus"]
    assert vicus["running"] == ["v-run"]
    assert vicus["last_merge"] == {"id": "v-old", "at": time.strftime("%Y-%m-%d", time.localtime(NOW - 86400)), "sha": "0123456789"}
    oldest = vicus["oldest"]
    assert oldest["task"] == "v-gone" and oldest["kind"] == "gaveup" and oldest["minutes"] >= 3 * 24 * 60 - 1, "three days beats the rest"
    assert by_project(answer())["pie-js"]["oldest"] is None and by_project(answer())["pie-js"]["last_merge"] is None


def test_a_task_closed_by_hand_is_not_a_merge():
    tasks = {"p": {"open": [], "done": 1, "done_recent": [done("only-hand", 0, how="closed by hand", sha="")]}}
    assert by_project(answer(tasks))["p"]["last_merge"] is None


def test_the_closed_list_counts_the_week_and_says_how_many_are_not_in_it():
    closed = by_project(answer())["vicus"]["closed"]
    assert [r["id"] for r in closed["rows"]] == ["v-old", "v-hand", "v-older"]
    assert closed["week"] == 2 and closed["total"] == 31, "20 days ago is not this week; the other 28 are counted, not listed"
    assert by_project(answer())["libs/foundation"]["closed"]["total"] == 2


def test_stages_stand_under_their_umbrella_and_the_umbrella_says_how_many():
    pie = tasks_of(by_project(answer())["pie-js"])
    order = [t["id"] for t in by_project(answer())["pie-js"]["tasks"]]
    assert order.index("pie-umb-s1") == order.index("pie-umb") + 1 and order.index("pie-umb-s2") == order.index("pie-umb") + 2
    assert (pie["pie-umb"]["depth"], pie["pie-umb-s1"]["depth"], pie["pie-umb-s2"]["depth"]) == (0, 1, 1)
    assert pie["pie-umb"]["umbrella"] is True and pie["pie-umb"]["stages"] == 2 and pie["pie-solo"]["umbrella"] is False


def test_a_stage_whose_umbrella_is_not_open_stands_alone():
    tasks = {"p": {"open": [row("s1", parent_task="gone")]}}
    assert by_project(answer(tasks))["p"]["tasks"][0]["depth"] == 0


def test_tasks_go_in_the_order_the_owner_needs_them():
    ids = [t["id"] for t in by_project(answer())["vicus"]["tasks"]]
    assert ids[0] in ("v-verdict",) and ids.index("v-gone") < ids.index("v-run") < ids.index("v-queued"), ids
    assert [p["project"] for p in answer()["projects"]] == ["vicus", "pie-js", "libs/foundation"], "most for the owner, then what works, then by name"


def test_a_tasks_state_and_reason_are_the_inboxs_codes_and_text_is_scrubbed():
    secret = "sk-" + "a1b2c3d4" * 4
    tasks = {"p": {"open": [row("t", about="**bold** `code` [link](http://x) " + secret + " " + "слово " * 80, depends_on="u"), row("u")]}}
    t = tasks_of(by_project(answer(tasks))["p"])
    assert t["t"]["state"] == "waiting" and t["t"]["reason"] == {"code": "depends_on", "vars": {"on": "u"}} and t["t"]["mine"] is False
    assert secret not in str(t) and "**" not in t["t"]["about"] and "`" not in t["t"]["about"] and "](" not in t["t"]["about"]
    assert len(t["t"]["about"]) <= pj.ABOUT_LIMIT + 1 and t["t"]["about"].endswith("…")


def test_a_given_up_task_carries_how_its_last_attempt_really_ended():
    rooms = [{"cid": CID_B, "project": "vicus", "task": "v-gone", "status": "error", "updated": iso(10), "fail_detail": "Invalid model name passed in model=reasoning"}]
    gone = tasks_of(by_project(answer(rooms=rooms))["vicus"])["v-gone"]
    assert gone["state"] == "gaveup" and gone["ended"]["code"] == "error" and gone["mine"] is True


def test_every_open_task_is_one_row_with_a_link_target():
    out = answer()
    for p in out["projects"]:
        for t in p["tasks"]:
            assert t["id"] and t["state"] in out["order"], t
    assert set(out["order"]) <= {"queued", "waiting", "working", "reviewing", "mergeable", "needs", "gaveup", "paused", "deciding"}
    assert tasks_of(by_project(answer())["vicus"])["v-merge"]["room"] == CID_C, "a task with a room links to the room's page"
