"""Tier 2: the panel's controls on the project list (2026-10-19), through the real review-server: a new project (`/api/dash/new-project`), "run now" with a
lane and "start anyway" (`/api/dash/run-options`, `/api/dash/task` dispatch), editing and moving a task file (`/api/dash/task-edit`), and the pause and
resume of a task or a project. Real scratch git repositories under the fixture's projects root, the canvas a stub; nothing touches a host.

Like `test_settings_api.py`: every write needs the panel token, every action is logged to actions.log without the text of a task or a secret, and the
store behind it is the one the rest of the rig reads.
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

import pytest

import rigconf
from conftest import add_conversation, get_json

CID = "aaaaaaaa-1111-2222-3333-444444444444"
FIRST, SECOND, IDEA, DRAFT = "demo-1-first", "demo-2-second", "demo-3-idea", "demo-4-draft"
FILES = {
    "docs/TASKS/%s.md" % FIRST: "---\nid: %s\nproject: demo\nseverity: minor\nacceptance: \"it works\"\ngenerated_by: owner\n---\n\n# First\n\nDo the first thing.\n\n- [ ] one\n- [x] two\n\n## Notes\n\nkept\n" % FIRST,
    "docs/TASKS/%s.md" % SECOND: "---\nid: %s\nproject: demo\nseverity: major\nacceptance: \"second works\"\ndepends_on: %s\n---\n\n# Second\n\n- [ ] only\n" % (SECOND, FIRST),
    "docs/TASKS/proposed/%s.md" % IDEA: "---\nid: %s\nproject: demo\nseverity: moderate\nacceptance: \"the idea works: tests/test_idea.py::test_idea passes\"\n---\n\n# An idea\n\nMaybe.\n" % IDEA,
    "docs/TASKS/proposed/%s.md" % DRAFT: "---\nid: %s\nproject: demo\nseverity: bogus\n---\n\n# A draft\n\nNo acceptance yet.\n" % DRAFT,
}


def _post(base_url, path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _git(root, *args):
    out = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _world(rs, tmp_path):
    """The `demo` project: a real repository on `main` with two queued and two proposed task files, all committed."""
    root = tmp_path / "projects" / "demo"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    snaps = tmp_path / "run-snapshots"
    snaps.mkdir(exist_ok=True)
    rs.SNAP_DIR = str(snaps)
    rs._CACHE.clear()
    return root


def _log(tmp_path):
    return (tmp_path / "panel-state" / "actions.log").read_text(encoding="utf-8")


def _commits(root):
    return int(_git(root, "rev-list", "--count", "HEAD").strip())


# ------------------------------------------------------------------ a new project

def test_a_new_project_is_previewed_then_confirmed_and_needs_the_token(review_server_live, monkeypatch):
    base_url, token, rs, tmp_path = review_server_live
    root = tmp_path / "projects"
    conf = tmp_path / "rig.conf"                       # a new project starts on the task store, and the store-projects setting goes through this one
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    import rigcore.common.taskfile as _taskfile
    for key in (_taskfile.STORE_PROJECTS_KEY, _taskfile.HISTORY_PROJECTS_KEY):
        monkeypatch.delenv(key, raising=False)
    assert _post(base_url, "/api/dash/new-project", {"action": "preview", "name": "shop-api"})[0] == 403 and os.listdir(str(root)) == []
    status, shown = _post(base_url, "/api/dash/new-project", {"action": "preview", "name": "Shop-Api"}, token)
    assert status == 200 and shown["ok"] and shown["plan"]["name"] == "shop-api" and shown["automation"] == "off"
    assert [f["path"] for f in shown["plan"]["files"]] == ["README.md", ".gitignore", ".freellm/taskstore"] and shown["plan"]["store"] is True and shown["not_done"] == ["hooks", "suite", "stack", "automation"]
    assert os.listdir(str(root)) == [], "a preview writes nothing"
    status, body = _post(base_url, "/api/dash/new-project", {"action": "create", "name": "shop-api"}, token)
    assert status == 409 and body["code"] == "stale" and os.listdir(str(root)) == [], "no confirm, no project"
    status, made = _post(base_url, "/api/dash/new-project", {"action": "create", "name": "shop-api", "confirm": shown["plan"]["digest"]}, token)
    assert status == 200 and made["ok"] and made["path"] == str(root / "shop-api") and made["sentence"] and made["store"] is True
    assert _git(root / "shop-api", "log", "--format=%an|%s").strip() == "owner|project: shop-api" and _git(root / "shop-api", "remote").strip() == ""
    assert _git(root / "shop-api", "rev-list", "--count", "refs/rig/tasks").strip() == "1", "the store's init is the one commit the create adds"
    assert ".freellm/taskstore" in _git(root / "shop-api", "ls-files").split() and (root / "shop-api" / ".freellm" / "taskstore").read_text(encoding="utf-8") == "store\n", "the project declares the store itself, in its first commit"
    assert rigconf.get("RIG_TASKS_STORE_PROJECTS") == "" and conf.read_text(encoding="utf-8") == "", "no name is written in the rig's list and the rig's own file is left alone: the project's own declaration is the door"
    assert "shop-api" in rs.known_projects(), "the rest of the panel sees the new project at once"
    log = _log(tmp_path)
    assert "new-project create shop-api" in log and token not in log


def test_a_name_that_exists_is_reserved_or_is_not_one_word_is_refused_and_nothing_is_made(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    (tmp_path / "projects" / "kontrl").mkdir()
    before = sorted(os.listdir(str(tmp_path / "projects")))
    for name, code, status in (("kontrl", "exists", 409), ("KONTRL", "exists", 409), ("libs", "reserved", 400), ("a/b", "invalid", 400), ("..", "invalid", 400),
                               ("has space", "invalid", 400), ("", "invalid", 400)):
        got, body = _post(base_url, "/api/dash/new-project", {"action": "preview", "name": name}, token)
        assert (got, body["ok"], body["code"]) == (status, False, code), (name, body)
        assert _post(base_url, "/api/dash/new-project", {"action": "create", "name": name, "confirm": "x"}, token)[0] == status
    assert sorted(os.listdir(str(tmp_path / "projects"))) == before, "nothing was created, here or outside the root"
    assert not os.path.exists(str(tmp_path / "a")) and _post(base_url, "/api/dash/new-project", {"action": "wipe", "name": "x"}, token)[0] == 400
    assert "new-project preview" in _log(tmp_path) and "REFUSED" in _log(tmp_path)


# ------------------------------------------------------------------ editing and moving a task file

def test_the_form_reads_the_task_as_the_file_has_it(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, form = get_json(base_url, "/api/dash/task-edit?project=demo&task=" + SECOND)
    assert status == 200 and (form["state"], form["title"], form["acceptance"], form["severity"], form["depends_on"]) == ("queue", "Second", "second works", "major", [FIRST])
    assert form["goal"] == "- [ ] only" and form["states"] == ["queue", "proposed", "done", "rejected"] and FIRST in form["others"] and SECOND not in form["others"]
    assert get_json(base_url, "/api/dash/task-edit?project=demo&task=" + IDEA)[1]["state"] == "proposed"
    assert get_json(base_url, "/api/dash/task-edit?project=demo&task=nope")[0] == 404 and get_json(base_url, "/api/dash/task-edit?project=nowhere&task=x")[0] == 400


def test_an_edit_is_one_owner_commit_that_keeps_the_front_matter_the_boxes_and_the_sections(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    before = _commits(root)
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "title": "First, renamed", "acceptance": "it works and is shown",
                                                          "severity": "critical", "depends_on": ""}, token)
    assert status == 200 and body["ok"] and body["state"] == "queue" and body["moved"] is False and body["changed"] == ["acceptance", "severity", "title"], body
    text = (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8")
    assert text.startswith("---\nid: %s\nproject: demo\nseverity: critical\nacceptance: it works and is shown\ngenerated_by: owner\n---\n" % FIRST), "same keys, same order, edited in place"
    assert "# First, renamed\n\nDo the first thing.\n\n- [ ] one\n- [x] two\n\n## Notes\n\nkept\n" in text, "the boxes and the sections under the title are as they were"
    assert _commits(root) == before + 1 and _git(root, "log", "-1", "--format=%an <%ae>|%s").strip() == "owner <owner@panel>|task: %s edited by the owner" % FIRST
    assert _git(root, "status", "--porcelain").strip() == "" and _git(root, "remote").strip() == "", "committed in the project's own tree, never pushed"
    rewritten = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "goal": "A new goal.\n\n- [ ] fresh\n"}, token)
    assert rewritten[0] == 200 and "# First, renamed\n\nA new goal.\n\n- [ ] fresh\n" in (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8")


def test_an_edit_needs_the_token_and_the_log_names_the_outcome_but_not_the_text(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    secret = "a sentence nobody else should read in a log"
    assert _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "title": secret})[0] == 403 and _commits(root) == 1
    assert _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "title": secret, "goal": secret}, token)[0] == 200
    log = _log(tmp_path)
    assert "task-edit demo/%s" % FIRST in log and secret not in log and token not in log


def test_nothing_is_edited_or_moved_while_a_room_works_the_task(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    now = time.time()
    add_conversation(CID, "running", tags={"task": FIRST, "project": "demo", "branch": "task/x"}, created_at=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - 600)) + ".000000Z")
    for body in ({"title": "x"}, {"to": "rejected", "note": "no"}):
        status, answer = _post(base_url, "/api/dash/task-edit", dict(body, project="demo", task=FIRST), token)
        assert (status, answer["ok"], answer["code"]) == (409, False, "working"), answer
    assert _commits(root) == 1 and "Do the first thing." in (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8")
    assert _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": SECOND, "title": "Second, renamed"}, token)[0] == 200, "another task of the project is free"


def test_a_task_moves_between_proposed_the_queue_done_and_rejected_in_one_commit_each(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    tasks = root / "docs" / "TASKS"
    before = _commits(root)
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "queue"}, token)
    assert status == 200 and body["moved"] and body["state"] == "queue" and (tasks / (IDEA + ".md")).is_file() and not (tasks / "proposed" / (IDEA + ".md")).exists()
    assert _commits(root) == before + 1 and "moved proposed -> queue" in _git(root, "log", "-1", "--format=%s")
    assert _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "rejected"}, token)[1]["code"] == "need_reason", "a rejection says why"
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "rejected", "note": "measured: the idea does not hold"}, token)
    assert status == 200 and body["path"] == "docs/TASKS/rejected/%s.md" % IDEA and not (tasks / (IDEA + ".md")).exists()
    meta = (tasks / "rejected" / (IDEA + ".md")).read_text(encoding="utf-8")
    assert "status: rejected" in meta and "outcome: " in meta and "does not hold" in meta and "severity: moderate" in meta
    assert get_json(base_url, "/api/dash/task-edit?project=demo&task=" + IDEA)[1]["state"] == "rejected"
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "proposed"}, token)
    reopened = (tasks / "proposed" / (IDEA + ".md")).read_text(encoding="utf-8")
    assert status == 200 and "status:" not in reopened and "outcome:" not in reopened and "# An idea" in reopened, "taken back out of its closing"
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": SECOND, "to": "done", "note": "done by hand"}, token)
    assert status == 200 and "status: done" in (tasks / "done" / (SECOND + ".md")).read_text(encoding="utf-8") and not (tasks / (SECOND + ".md")).exists()
    assert _git(root, "status", "--porcelain").strip() == "" and _commits(root) == before + 4


def test_a_move_into_the_queue_needs_an_acceptance_and_a_known_priority_and_never_overwrites(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "queue"}, token)
    assert (status, body["code"]) == (400, "no_acceptance"), "the dispatcher would hold it for this: it is said here"
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "queue", "acceptance": "the draft is a task: tests/test_draft.py::test_draft passes"}, token)
    assert (status, body["code"]) == (400, "bad_severity")
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": DRAFT, "to": "queue", "acceptance": "the draft is a task: tests/test_draft.py::test_draft passes", "severity": "minor"}, token)
    assert status == 200 and (root / "docs" / "TASKS" / (DRAFT + ".md")).is_file()
    (root / "docs" / "TASKS" / "done" / (IDEA + ".md")).parent.mkdir(exist_ok=True)
    (root / "docs" / "TASKS" / "done" / (IDEA + ".md")).write_text("---\nstatus: done\n---\n\n# old\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "an old one")
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": IDEA, "to": "done"}, token)
    assert (status, body["code"]) == (409, "duplicate"), "the same id in two places is said, not guessed at"


def test_depends_on_refuses_an_unknown_task_itself_and_a_loop_and_keeps_the_shape_it_had(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    codes = lambda value, task=FIRST: _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": task, "depends_on": value}, token)[1].get("code")   # noqa: E731
    assert codes("no-such-task") == "unknown_depends" and codes(FIRST) == "self_depends"
    assert codes(SECOND) == "cycle", "first would wait for second, which already waits for first"
    assert _commits(root) == 1
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": SECOND, "depends_on": "%s, %s" % (FIRST, IDEA)}, token)
    assert status == 200 and "depends_on: %s, %s\n" % (FIRST, IDEA) in (root / "docs" / "TASKS" / (SECOND + ".md")).read_text(encoding="utf-8")
    assert get_json(base_url, "/api/dash/task-edit?project=demo&task=" + SECOND)[1]["depends_on"] == [FIRST, IDEA]


def test_an_unchanged_form_and_a_dirty_file_are_refused(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    form = get_json(base_url, "/api/dash/task-edit?project=demo&task=" + FIRST)[1]
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "title": form["title"], "goal": form["goal"], "acceptance": form["acceptance"],
                                                          "severity": form["severity"], "depends_on": ",".join(form["depends_on"]), "to": form["state"]}, token)
    assert (status, body["code"]) == (400, "unchanged") and _commits(root) == 1, "what the form sends back as it came is not a commit"
    path = root / "docs" / "TASKS" / (FIRST + ".md")
    path.write_text(path.read_text(encoding="utf-8") + "\nsomebody's uncommitted line\n", encoding="utf-8")
    status, body = _post(base_url, "/api/dash/task-edit", {"project": "demo", "task": FIRST, "title": "x"}, token)
    assert (status, body["code"]) == (409, "commit") and "uncommitted" in body["values"]["why"] and _commits(root) == 1, "the owner's own edit is never written over"


# ------------------------------------------------------------------ run now: the gates, the lanes and "start anyway"

@pytest.fixture
def dispatch_world(review_server_live, monkeypatch):
    """The project, the lanes this rig offers, and a room builder that stops after every gate has been asked (no canvas to start a room on)."""
    base_url, token, rs, tmp_path = review_server_live
    root = _world(rs, tmp_path)
    real_get = rs.rigconf.get
    monkeypatch.setattr(rs.rigconf, "get", lambda name, fallback="": "code strong fast plan-paid" if name == "CANVAS_LANES" else real_get(name, fallback))
    monkeypatch.setattr(rs, "litellm_key", lambda: "shared")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": a, "costs": a == "plan-paid"} for a in ("code", "strong", "fast", "plan-paid")])
    monkeypatch.setattr(rs, "_onbase", None)
    monkeypatch.setattr(rs, "rig_origin", None)
    monkeypatch.setattr(rs, "refresh_shapes", lambda why: (True, ""))
    monkeypatch.setattr(rs, "published_shape", lambda project: ())
    monkeypatch.setattr(rs, "serverkit_serves", lambda project: ((), ""))
    monkeypatch.setattr(rs._dispatch, "profile_for", lambda *a, **k: ("default", "test"))
    monkeypatch.setattr(rs._dispatch, "resolve_agent_profile", lambda name, fresh=True: ("", "", "no profile in this test"))
    return base_url, token, rs, tmp_path, root


def _park(rs, tmp_path, kind="empty"):
    (tmp_path / "run-snapshots" / "task-parks.json").write_text(json.dumps({"demo/" + FIRST: {
        "kind": kind, "why": "rooms aaaaaaaa, zzzzzzzz left nothing in the tree", "cid": CID[:8], "branch": "task/" + FIRST, "at": time.time() - 600, "sig": "v0"}}), encoding="utf-8")
    rs._CACHE.clear()


def test_the_options_say_every_gate_the_lanes_a_room_may_use_and_the_default(dispatch_world):
    base_url, token, rs, tmp_path, root = dispatch_world
    status, body = get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)
    assert status == 200 and body["ok"] and body["lanes"] == ["code", "strong", "fast"], "the paid lane is never offered to a click"
    assert [g["gate"] for g in body["gates"]] == ["paused", "task", "basepin", "hold", "ticked", "check", "room", "preflight"] and body["blocked"] is None
    assert all(g["ok"] and g["override"] == "" for g in body["gates"])
    gone = get_json(base_url, "/api/dash/run-options?project=demo&task=nope")[1]
    assert gone["blocked"]["gate"] == "task" and [g["gate"] for g in gone["gates"]] == ["paused", "task"]


def test_a_parked_task_is_refused_by_the_hold_gate_and_start_anyway_is_the_dispatchers_own_clear(dispatch_world):
    base_url, token, rs, tmp_path, root = dispatch_world
    _park(rs, tmp_path)
    blocked = get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)[1]["blocked"]
    assert (blocked["gate"], blocked["kind"], blocked["override"]) == ("hold", "empty", "clear") and "parked for the owner" in blocked["why"]
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST}, token)
    assert (status, body["gate"], body["kind"], body["override"], body["code"]) == (409, "hold", "empty", "clear", "held"), "a plain run never lifts it"
    assert "cleared_on" not in (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8") and _commits(root) == 1
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "override": "clear", "lane": "strong"}, token)
    assert body.get("gate") is None and "no profile to start with" in body["error"], "the hold is lifted and every later gate was asked: it stops at the room builder"
    assert body["cleared_on"] and "cleared_on:" in (root / "docs" / "TASKS" / (FIRST + ".md")).read_text(encoding="utf-8") and _commits(root) == 2
    log = _log(tmp_path)
    assert "run now choice demo/%s" % FIRST in log and "lane=strong override=clear" in log and "task cleared (start anyway) demo/%s" % FIRST in log and token not in log
    assert "dispatch REFUSED demo/%s" % FIRST in log, "the refusal after it is logged as one, never as a room opened"


def test_start_anyway_is_refused_for_a_hold_a_clear_does_not_lift(dispatch_world):
    base_url, token, rs, tmp_path, root = dispatch_world
    assert _post(base_url, "/api/dash/task", {"action": "hold", "project": "demo", "task": FIRST, "who": "claude", "hours": 2, "why": "by hand"}, token)[0] == 200
    blocked = get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)[1]["blocked"]
    assert (blocked["gate"], blocked["kind"], blocked["override"]) == ("hold", "held", ""), "a hold taken by hand has no override: it is given back, not overridden"
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "override": "clear"}, token)
    assert (status, body["gate"]) == (409, "override") and _commits(root) == 1, "the clear is not written for a hold it would not lift"
    assert _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "override": "anything"}, token)[1]["gate"] == "override"


def test_a_gate_with_no_override_refuses_and_offers_none(dispatch_world, monkeypatch):
    base_url, token, rs, tmp_path, root = dispatch_world
    ticked = root / "docs" / "TASKS" / (SECOND + ".md")
    ticked.write_text(ticked.read_text(encoding="utf-8").replace("- [ ] only", "- [x] only"), encoding="utf-8")
    rs._CACHE.clear()
    blocked = get_json(base_url, "/api/dash/run-options?project=demo&task=" + SECOND)[1]["blocked"]
    assert (blocked["gate"], blocked["override"]) == ("ticked", "")
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": SECOND, "override": "owner"}, token)
    assert (status, body["gate"], body["override"]) == (409, "ticked", ""), "`owner` lifts only the fix rounds waiting for a lane"
    monkeypatch.setattr(rs, "lane_pause", lambda: {"until": time.time() + 3600, "reason": "x"})
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST}, token)
    assert (status, body["gate"], body["override"]) == (409, "paused", "")


def test_a_lane_that_is_not_offered_is_refused_before_anything_starts(dispatch_world):
    base_url, token, rs, tmp_path, root = dispatch_world
    for lane in ("plan-paid", "last-chance", "no-such-lane"):
        status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "lane": lane}, token)
        assert (status, body["gate"]) == (409, "lane") and "not one a room may be started on" in body["error"], (lane, body)
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "lane": "fast"}, token)
    assert body.get("gate") is None and "no profile to start with" in body["error"], "an offered lane passes every gate up to the room builder"
    assert _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "lane": "fast"})[0] == 403, "the token, as for every write"


def test_waiting_fix_rounds_are_the_one_refusal_the_owners_start_goes_ahead_of(dispatch_world, monkeypatch):
    base_url, token, rs, tmp_path, root = dispatch_world
    asked = []

    def admit(projects, task, replaces="", reviewer=False, owner=False, recommended_cid="", items=None, branch="", merged=False):
        asked.append(owner)
        return None if owner else {"code": "fix_first", "rooms": [{"cid": CID, "status": "waiting for a lane"}], "limit": 2, "project": "",
                                   "error": "the free lane is needed by the fix round(s) waiting for it (aaaaaaaa)"}
    monkeypatch.setattr(rs, "admit_room", admit)               # forwarded to rigcore.panel.roomadmission, the module the guard asks
    blocked = get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)[1]["blocked"]
    assert (blocked["gate"], blocked["code"], blocked["override"]) == ("room", "fix_first", "owner")
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST}, token)
    assert (status, body["gate"], body["override"]) == (409, "room", "owner")
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "override": "owner"}, token)
    assert body.get("gate") is None and "no profile to start with" in body["error"] and asked[-1] is True
    monkeypatch.setattr(rs, "admit_room", lambda *a, **k: {"code": "limit", "rooms": [{"cid": CID, "status": "running"}], "limit": 1, "project": "demo", "error": "full"})
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST, "override": "owner"}, token)
    assert (status, body["gate"], body["override"]) == (409, "room", ""), "the project's room limit has no override"


# ------------------------------------------------------------------ pause and resume, and what the project list shows of it

def test_a_task_hold_and_a_project_hold_show_on_the_project_list_and_the_task_page_and_resume_clears_them(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _world(rs, tmp_path)
    status, body = _post(base_url, "/api/dash/task", {"action": "hold", "project": "demo", "task": FIRST, "who": "owner", "why": "fixing it myself", "hours": 3}, token)
    assert status == 200 and body["ok"]
    status, body = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "owner", "why": "release freeze", "hours": 5, "pause_rooms": True}, token)
    assert status == 200 and body["ok"]
    rs._CACHE.clear()
    status, listed = get_json(base_url, "/api/projects")
    demo = next(p for p in listed["projects"] if p["project"] == "demo")
    row = next(t for t in demo["tasks"] if t["id"] == FIRST)
    assert (row["held"]["who"], row["held"]["why"]) == ("owner", "fixing it myself") and row["held"]["until"] - row["held"]["since"] == 3 * 3600 and "owner" in row["held"]["text"]
    assert next(t for t in demo["tasks"] if t["id"] == SECOND)["held"] is None
    assert (demo["held"]["who"], demo["held"]["why"], demo["held"]["pause_rooms"]) == ("owner", "release freeze", True) and "UTC" in demo["held"]["text"]
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + FIRST)
    assert status == 200 and (page["held"]["scope"], page["held"]["who"], page["held"]["why"]) == ("task", "owner", "fixing it myself") and "owner" in page["held"]["text"]
    status, other = get_json(base_url, "/api/dash/task-page?project=demo&task=" + SECOND)
    assert other["held"]["scope"] == "project" and other["held"]["why"] == "release freeze", "a task of a held project says the project is what holds it"
    assert _post(base_url, "/api/dash/task", {"action": "release", "project": "demo", "task": FIRST}, token)[1]["released"] is True
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[1]["released"] is True
    rs._CACHE.clear()
    demo = next(p for p in get_json(base_url, "/api/projects")[1]["projects"] if p["project"] == "demo")
    assert demo["held"] is None and all(t["held"] is None for t in demo["tasks"])
    assert get_json(base_url, "/api/dash/task-page?project=demo&task=" + FIRST)[1]["held"] is None


def test_the_buttons_call_the_hold_endpoints_with_the_fields_the_api_takes():
    panel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "devtools-stacks", "review-panel")
    script = open(os.path.join(panel, "taskctl.js"), encoding="utf-8").read()
    pause = script[script.index("async function pause("):script.index("async function resume(")]
    assert '"/api/dash/task" : "/api/dash/project"' in pause and 'action: "hold", project, who: WHO' in pause and "why:" in pause and "hours:" in pause and "pause_rooms:" in pause
    assert "indefinite: true" in pause and "value=open" in pause, "the other kind of pause: no hours, `indefinite`"
    assert "project.level" not in script and "policy__" not in script and "/api/dash/settings" not in script, "Pause and Resume never write the automation level"
    resume = script[script.index("async function resume("):script.index("// ----", script.index("async function resume("))]
    assert '"/api/dash/task" : "/api/dash/project"' in resume and 'action: "release", project' in resume
    page = open(os.path.join(panel, "pages", "projects.html"), encoding="utf-8").read()
    assert "TaskCtl.projectButtons(p.project, p.held)" in page and "k.held" in page, "a project row and a task row each draw their pause or resume from the answer"


def _holds_module():
    import importlib
    return importlib.import_module("rigcore.common.holds")


def test_an_indefinite_pause_is_its_own_state_survives_the_sweep_and_never_touches_the_automation_level(dispatch_world):
    base_url, token, rs, tmp_path, root = dispatch_world
    holds = _holds_module()
    assert _post(base_url, "/api/dash/settings", {"values": {"policy__demo": "auto-merge"}}, token)[0] == 200
    import rigcore.common.settings as registry
    with open(registry.STORE, "rb") as handle:
        before = handle.read()
    level = lambda: get_json(base_url, "/api/dash/settings")[1]["values"]["policy__demo"]       # noqa: E731
    assert level() == "auto-merge"
    status, paused = _post(base_url, "/api/dash/project", {"action": "hold", "project": "demo", "who": "owner", "why": "release freeze", "indefinite": True}, token)
    assert status == 200 and paused["hold"]["indefinite"] is True and paused["until_text"] == "", paused
    assert paused["hold"]["until"] - paused["hold"]["since"] == holds.OPEN_S > 72 * 3600 * 100, "no end of its own, and not the 72 h cap"
    assert _post(base_url, "/api/dash/task", {"action": "hold", "project": "demo", "task": FIRST, "who": "owner", "hours": 1000}, token)[1]["hold"]["until"] - time.time() < 72 * 3600 + 60
    assert _post(base_url, "/api/dash/task", {"action": "hold", "project": "demo", "task": SECOND, "who": "owner", "why": "by hand", "indefinite": "true"}, token)[1]["hold"]["indefinite"] is True
    rs._CACHE.clear()
    demo = next(p for p in get_json(base_url, "/api/projects")[1]["projects"] if p["project"] == "demo")
    assert (demo["held"]["indefinite"], demo["held"]["who"], demo["held"]["why"]) == (True, "owner", "release freeze") and "UTC" not in demo["held"]["text"]
    rows = {t["id"]: t for t in demo["tasks"]}
    assert (rows[FIRST]["held"].get("indefinite"), rows[SECOND]["held"]["indefinite"], rows[SECOND]["held"]["why"]) == (None, True, "by hand") and "UTC" in rows[FIRST]["held"]["text"]
    page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + SECOND)[1]["held"]
    assert (page["scope"], page["who"], page["why"], page["indefinite"]) == ("task", "owner", "by hand", True)
    listed = get_json(base_url, "/api/dash/task-holds")[1]["holds"]
    assert sorted((h["task"], bool(h.get("indefinite"))) for h in listed) == [("*", True), (FIRST, False), (SECOND, True)]
    assert holds.clean(rs.SNAP_DIR, now=time.time() + 100 * 86400) == 1, "a hundred days on, only the timed task hold has lapsed"
    assert sorted(h["task"] for h in get_json(base_url, "/api/dash/task-holds")[1]["holds"]) == ["*", SECOND]
    blocked = get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)[1]["blocked"]
    assert (blocked["gate"], blocked["kind"], blocked["override"]) == ("hold", "held", "") and "owner" in blocked["why"], "a paused project is skipped like a held one, with its reason"
    status, body = _post(base_url, "/api/dash/task", {"action": "dispatch", "project": "demo", "task": FIRST}, token)
    assert (status, body["gate"], body["code"]) == (409, "hold", "held") and "owner" in body["error"]
    assert _post(base_url, "/api/dash/project", {"action": "release", "project": "demo"}, token)[1]["released"] is True
    assert _post(base_url, "/api/dash/task", {"action": "release", "project": "demo", "task": SECOND}, token)[1]["released"] is True
    rs._CACHE.clear()
    assert get_json(base_url, "/api/dash/task-holds")[1]["holds"] == [], "resume clears it"
    assert get_json(base_url, "/api/dash/run-options?project=demo&task=" + FIRST)[1]["blocked"] is None
    with open(registry.STORE, "rb") as handle:
        assert handle.read() == before and level() == "auto-merge", "Pause and Resume never wrote the project's automation level"
