"""Tier 2: what the live-review-3 fixes change in the panel's API answers, against the real review-server, a stub canvas and task
files on disk: the queue on Зараз agrees with the inbox, a held group carries a Ukrainian line and the dispatcher's own sentence,
an umbrella is judged by its stages on every page, and the headline's lanes come from the same snapshot as its live rooms.
"""
import json
import time

from conftest import add_conversation, get_json, list_project

CID = "aaaaaaaa-1111-2222-3333-444444444444"


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, project, task_id, front="", body="- [ ] one\n- [ ] two\n"):
    list_project(project)
    root = tmp_path / "projects" / project / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n%s" % (front, task_id, body), encoding="utf-8")


def _dispatcher(rs, tmp_path, last):
    mirror, state = tmp_path / "mirror", tmp_path / "autodispatch"
    mirror.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    rs.MIRROR, rs.AUTODISPATCH_STATE = str(mirror), str(state)
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")
    (state / "last.json").write_text(json.dumps(dict({"at": time.time() - 30}, **last)))


def test_the_queue_lists_a_task_only_when_the_inbox_calls_it_queued(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-verdict", body="- [x] one\n- [x] two\n")          # every box ticked: a verdict, the owner's
    _task(tmp_path, "demo", "demo-split", front="blocked_on: \"wants a split by a person: too big\"\n")
    _task(tmp_path, "demo", "demo-plain")
    _dispatcher(rs, tmp_path, {"decision": "idle", "code": "nothing", "pool": {"open": 3, "projects": 1, "eligible": 3, "held": 0, "audit": 0, "other": 0},
                               "eligible": [{"project": "demo", "task": t} for t in ("demo-verdict", "demo-split", "demo-plain")], "held": []})
    _status, now = get_json(base_url, "/api/now")
    _status, inbox = get_json(base_url, "/api/inbox")
    assert {c["task"] for c in inbox["cards"]} == {"demo-verdict", "demo-split"}
    assert now["queue"]["ready"] == [{"project": "demo", "task": "demo-plain"}], "what the inbox calls the owner's is never ready"
    assert now["queue"]["pool"]["eligible"] == 1 and now["queue"]["open"] == inbox["open"]


def test_a_held_group_carries_the_ukrainian_line_and_the_dispatchers_own_sentence_scrubbed(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _dispatcher(rs, tmp_path, {"decision": "idle", "code": "nothing", "pool": {"held": 3}, "eligible": [], "held": [
        {"project": "demo", "why": "room(s) 4fa9bb5f, 9a484c74 working there (limit 2)", "category": "held", "count": 3, "tasks": [], "code": "project_busy"},
        {"project": "demo", "why": "dispatched 8.7 h ago (cool-off 24 h) - a machine does not re-send it. sk-" + "a1b2c3d4" * 4, "category": "held",
         "count": 1, "tasks": ["demo-1"], "code": "cooloff"},
        {"project": "demo", "why": "a sentence from a newer dispatcher", "category": "other", "count": 1, "tasks": []}]})
    _status, now = get_json(base_url, "/api/now")
    first, second, third = now["queue"]["held"]
    assert first["line"] == "у проєкті зайнято місць: 2 при ліміті 2 (кімната в паузі теж тримає місце): чекає, поки звільниться" and first["raw"].startswith("room(s) 4fa9bb5f")
    assert second["line"].startswith("ту саму спробу (та сама лінія, той самий текст задачі) щойно запущено") and "sk-" not in second["raw"] and "•••" in second["raw"]
    assert third["line"] == "" and third["raw"] == "a sentence from a newer dispatcher", "no code: the sentence, never a blank"
    assert not any("why" in g for g in now["queue"]["held"])


def test_an_umbrella_is_judged_by_its_stages_on_every_page(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-7-big-thing", front="blocked_on: \"split into stages, see below - do not dispatch this file itself\"\n")
    _task(tmp_path, "demo", "demo-7-s1-first")                       # the older splits carry no `parent:`
    _task(tmp_path, "demo", "demo-7-s2-second", front="depends_on: demo-7-s1-first\n")
    _task(tmp_path, "demo", "demo-8-solo")
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")
    _status, projects = get_json(base_url, "/api/projects")
    tasks = {t["id"]: t for t in projects["projects"][0]["tasks"]}
    assert tasks["demo-7-big-thing"]["umbrella"] is True and tasks["demo-7-big-thing"]["stages"] == 2, "not 'етапів: 0'"
    assert tasks["demo-7-s1-first"]["depth"] == 1 and tasks["demo-7-s1-first"]["parent"] == "demo-7-big-thing"
    assert tasks["demo-7-big-thing"]["state"] == "waiting" and tasks["demo-7-big-thing"]["reason"]["code"] == "umbrella"
    _status, inbox = get_json(base_url, "/api/inbox")
    assert "demo-7-big-thing" not in {c["task"] for c in inbox["cards"]}
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=demo-7-big-thing")
    assert status == 200 and page["umbrella"] is True and page["next"] is None
    assert page["why"]["merge"]["code"] == "stages" and page["why"]["merge"]["vars"]["total"] == 2
    assert not any(d["on"] for d in page["review"]["decide"].values()), "no 'merge despite review' on an umbrella"
    status, stage = get_json(base_url, "/api/dash/task-page?project=demo&task=demo-7-s1-first")
    assert status == 200 and stage["parent"] == "demo-7-big-thing"


def test_a_verdict_task_says_it_closes_when_its_boxes_are_decided(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-verdict", body="- [x] one\n- [x] two\n- [x] three\n")
    rs.BRIDGE_STATE = str(tmp_path / "no-bridge-state.json")
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=demo-verdict")
    assert status == 200 and page["why"]["merge"] == {"code": "verdict", "vars": {"boxes": 3}, "need": []}, "not an empty template"
    assert page["review"]["cid"] == ""


def test_the_headline_does_not_say_all_lanes_are_taken_beside_no_live_rooms(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _dispatcher(rs, tmp_path, {"decision": "refused", "code": "lanes_full", "active": 2, "max_active": 2,
                               "why": "every lane this may use is taken (2 of 2)"})
    _status, now = get_json(base_url, "/api/now")
    assert now["weather"]["live"] == 0 and now["why"]["held"] is False, "no 'all lanes taken' beside '0 live rooms'"


def test_the_headline_keeps_the_lanes_line_when_the_live_rooms_fill_them(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _dispatcher(rs, tmp_path, {"decision": "refused", "code": "lanes_full", "active": 2, "max_active": 2,
                               "why": "every lane this may use is taken (2 of 2)"})
    t = time.time()
    for cid, task in (("aaaaaaaa-1111-2222-3333-444444444444", "demo-1"), ("bbbbbbbb-1111-2222-3333-444444444444", "demo-2")):
        add_conversation(cid, "running", tags={"task": task, "project": "demo"}, created_at=_iso(t - 600), updated_at=_iso(t - 10))
    _status, now = get_json(base_url, "/api/now")
    assert now["weather"]["live"] == 2 and now["why"]["held"] is True and now["why"]["active"] == 2
