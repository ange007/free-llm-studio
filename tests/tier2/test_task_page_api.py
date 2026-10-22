"""Tier 2: the task page (`/task`, `GET /api/dash/task-page`) and the owner's edits (`POST /api/dash/task`), against the
real review-server, a stub canvas, task files and goal records on disk, and a scratch git repository for the project.

The page's answer is `rigcore.panel.taskpage`'s; here it is proved to be assembled from the real sources (the task file,
the room's tags, the goal record, the card). The edits land as one commit on the project's working branch, through the same
`rigcore.split.commit_files` the scout uses. Nothing is sent to a real room: the dispatch and the model call are stubbed.
`/review` and `/?cid=` only redirect: a Telegram link still lands on the room's task.
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

from conftest import add_conversation, get_json, list_project

CID = "aaaaaaaa-1111-2222-3333-444444444444"
OLD = "bbbbbbbb-1111-2222-3333-444444444444"
TASK = "demo-1-fix-the-thing"
FRONT = "about: fix the thing\nassumptions:\n  - \"a -> b\"\n  - \"c -> d\"\n"


def _post(base_url, path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _location(base_url, path):
    try:
        urllib.request.build_opener(_NoRedirect).open(base_url + path, timeout=10)
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Location")
    return 200, None


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _project(tmp_path, front=FRONT, body="- [ ] one\n- [ ] two\n"):
    """A real git repository standing in for the project, on its working branch, with one task file."""
    list_project("demo")
    root = tmp_path / "projects" / "demo"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / ".freellm").mkdir()
    (root / ".freellm" / "branch").write_text("main\n")
    (root / "docs" / "TASKS" / (TASK + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n%s" % (front, TASK, body),
                                                          encoding="utf-8", newline="\n")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", str(root)] + cmd, check=True, env=env, capture_output=True)
    return root


def _room(tmp_path, cid=CID, ago=600, **tags):
    now = time.time()
    add_conversation(cid, "finished", tags=dict({"task": TASK, "project": "demo", "branch": "task/x", "mergeok": "false",
                                                  "mergewhy": "останній прогін червоний: 3 failed", "reviewok": "false"}, **tags),
                     created_at=_iso(now - 3 * 3600), updated_at=_iso(now - ago))
    snap = tmp_path / "run-snapshots"
    snap.mkdir(exist_ok=True)
    (snap / "cards").mkdir(exist_ok=True)
    goal = {"task": TASK, "projects": ["demo"], "branch": "task/x", "review_rounds": 3, "review_verdict": "changes",
            "review_findings": [{"severity": "blocker", "where": "app/C.php:188", "what": "ACTIVE before checkout"}],
            "review_rounds_history": [{"round": 3, "model": "nemotron", "author_model": "gemini/g", "reviewer_model": "nemotron",
                                       "same_model": False, "verdict": "changes",
                                       "findings": [{"severity": "blocker", "where": "app/C.php:188", "what": "ACTIVE before checkout"}]}],
            "review_round_log": [[1, "changes", False], [2, "changes", True], [3, "changes", False]],
            "test_green": False, "test_line": "3 failed / 446 passed",
            "model_switches": [{"at": now - 100, "from": "reasoning", "to": "plan-paid", "why": "4 failed rounds"}]}
    (snap / (cid + ".goal.json")).write_text(json.dumps(goal), encoding="utf-8")
    (snap / "cards" / (cid + ".json")).write_text(json.dumps({
        "facts": {"gate": {"open": False, "why": "прогін червоний"}}, "actions": ["fix", "overrule", "reviewer"],
        "hygiene": {"ok": True, "line": "чисто", "items": []}, "validate": {"ok": True, "line": "0 errors"}}), encoding="utf-8")


def test_a_telegram_link_lands_on_the_rooms_task_page_and_the_old_list_is_the_inbox(review_server_live):
    base_url, _token, _rs, _tmp = review_server_live
    assert _location(base_url, "/?cid=abcd1234") == (302, "/task?cid=abcd1234")
    assert _location(base_url, "/review?cid=abcd1234") == (302, "/task?cid=abcd1234")
    assert _location(base_url, "/review") == (302, "/inbox")
    assert _location(base_url, "/?cid=../x%20y")[1] == "/task?cid=..%2Fx+y", "the room id is encoded, never trusted"
    with urllib.request.urlopen(base_url + "/task?cid=abcd1234", timeout=10) as answer:
        page = answer.read().decode("utf-8")
    assert answer.status == 200 and "<title>задача</title>" in page and "/api/dash/task-page" in page


def test_the_page_answer_is_assembled_from_the_task_file_the_room_the_goal_record_and_the_card(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _project(tmp_path)
    _room(tmp_path)
    status, page = get_json(base_url, "/api/dash/task-page?cid=" + CID[:8])
    assert status == 200 and page["task"] == TASK and page["project"] == "demo" and page["cid"] == CID, page
    assert page["assumptions"] == ["a -> b", "c -> d"] and page["about"], "the task file's own opening line"
    codes = {i["key"]: (i["status"], i["code"]) for i in page["why"]["items"]}
    assert codes["review"] == ("no", "changes") and codes["run"] == ("no", "red") and codes["gate"] == ("no", "shut")
    assert page["why"]["gate"] == {"open": False, "why": "останній прогін червоний: 3 failed"}
    assert page["why"]["merge"]["code"] == "need" and page["why"]["merge"]["need"][0]["key"] == "review", "one line: what would merge it"
    assert len(page["review"]["findings"]) == next(i for i in page["why"]["items"] if i["key"] == "review")["vars"]["findings"]
    review = page["review"]
    assert review["findings"][0]["anchor"] == {"file": "app/C.php", "line": 188}
    assert [r["round"] for r in review["rounds"]] == [3, 2, 1] and review["rounds"][0]["reviewer"] == "nemotron"
    assert review["decide"]["merge"] == {"on": False, "off": "gate"} and review["card"]["actions"] == ["fix", "overrule", "reviewer"]
    assert page["attempts"][0]["switches"][0]["to"] == "plan-paid"


def test_a_task_with_no_room_is_asked_by_its_own_name_and_a_bad_name_is_refused(review_server_live):
    base_url, _token, _rs, tmp_path = review_server_live
    _project(tmp_path)
    status, page = get_json(base_url, "/api/dash/task-page?project=demo&task=" + TASK)
    assert status == 200 and page["cid"] == "" and page["state"] == "queued" and page["why"]["items"] == []
    assert all(not d["on"] for d in page["review"]["decide"].values())
    assert get_json(base_url, "/api/dash/task-page?project=../x&task=" + TASK)[0] == 400
    assert get_json(base_url, "/api/dash/task-page?cid=not-a-room!")[0] == 400
    assert get_json(base_url, "/api/dash/task-page")[0] == 400


def test_an_assumption_is_changed_in_the_file_and_committed_on_the_working_branch(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _project(tmp_path)
    status, body = _post(base_url, "/api/dash/task", {"action": "assume", "project": "demo", "task": TASK, "index": 1, "text": "c -> e"}, token)
    assert status == 200 and body["ok"] and body["commit"], body
    text = (root / "docs" / "TASKS" / (TASK + ".md")).read_text(encoding="utf-8")
    assert '  - "c -> e"' in text and '"c -> d"' not in text
    log = subprocess.run(["git", "-C", str(root), "log", "--format=%s"], capture_output=True, text=True).stdout.splitlines()
    assert len(log) == 2 and "assumption 1 changed by the owner" in log[0]
    status, body = _post(base_url, "/api/dash/task", {"action": "assume", "project": "demo", "task": TASK, "index": 9, "text": "x"}, token)
    assert status == 409 and body["error"] == "no such assumption"


def test_a_decision_is_recorded_and_a_sent_back_task_gets_an_open_box(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _project(tmp_path, body="- [x] one\n- [x] two\n")
    status, body = _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "Use manual."}, token)
    assert status == 200 and body["ok"], body
    status, body = _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "Not done: cancel.", "reopen": True}, token)
    assert status == 200 and body["ok"], body
    text = (root / "docs" / "TASKS" / (TASK + ".md")).read_text(encoding="utf-8")
    assert "## Owner's note" in text and "Use manual." in text and text.rstrip().endswith("- [ ] Not done: cancel.")
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "  "}, token)[0] == 409


def test_run_whole_clears_the_split_mark_then_dispatches_and_a_refused_dispatch_says_the_mark_is_gone(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _project(tmp_path, front=FRONT + "blocked_on: \"wants a split by a person: too big\"\n")
    asked = []
    rs.dispatch_task = lambda task, project, from_scratch=False: (asked.append((task, project)) or {"ok": True}, 200)
    status, body = _post(base_url, "/api/dash/task", {"action": "whole", "project": "demo", "task": TASK}, token)
    assert status == 200 and body["ok"] and body["dispatched"] is True and asked == [(TASK, "demo")], body
    assert "blocked_on" not in (root / "docs" / "TASKS" / (TASK + ".md")).read_text(encoding="utf-8")
    status, body = _post(base_url, "/api/dash/task", {"action": "whole", "project": "demo", "task": TASK}, token)
    assert status == 409 and body["error"] == "the task is not waiting for a split by a person", "nothing is dispatched without the mark"
    assert len(asked) == 1


def test_split_again_runs_in_the_background_and_the_job_says_how_it_ended(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _project(tmp_path)
    rs._rigcore_taskfile.resplit = lambda root, project, task, complete, scratch, date="": {"status": "split", "stages": [task + "-s1", task + "-s2"], "why": ""}
    status, body = _post(base_url, "/api/dash/task", {"action": "split", "project": "demo", "task": TASK}, token)
    assert status == 200 and body["ok"] and body["pending"]
    for _ in range(50):
        _status, job = get_json(base_url, "/api/dash/task-job?project=demo&task=" + TASK)
        if job["state"] != "running":
            break
        time.sleep(0.1)
    assert job["state"] == "done" and job["status"] == "split" and len(job["stages"]) == 2
    assert get_json(base_url, "/api/dash/task-job?project=demo&task=none")[1] == {"state": "none"}


def test_the_edits_need_the_panel_token_a_known_action_and_a_task_that_cannot_climb_out(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _project(tmp_path)
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": TASK, "text": "x"})[0] == 403
    assert _post(base_url, "/api/dash/task", {"action": "delete", "project": "demo", "task": TASK}, token)[0] == 400
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "../demo", "task": TASK, "text": "x"}, token)[0] == 400
    assert _post(base_url, "/api/dash/task", {"action": "note", "project": "demo", "task": "../x", "text": "x"}, token)[0] == 400


def test_the_card_actions_the_old_page_offered_all_reach_the_bridge(review_server_live):
    """buildfix was offered by the card and refused by `/api/decide` until now."""
    base_url, token, rs, tmp_path = review_server_live
    _project(tmp_path)
    _room(tmp_path)
    for action in ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview", "automerge_stop", "revert", "buildfix"):
        status, body = _post(base_url, "/api/decide", {"cid": CID, "action": action}, token)
        assert status == 200 and body["ok"] and body["pending"], (action, body)
        written = json.loads(open(os.path.join(rs.REVIEW_DIR, CID + ".decision.json"), encoding="utf-8").read())
        assert written["action"] == action and written["id"] == body["pending"]
        os.remove(os.path.join(rs.REVIEW_DIR, CID + ".decision.json"))       # the bridge took it: one decision at a time per room
    assert _post(base_url, "/api/decide", {"cid": CID, "action": "nope"}, token)[1]["ok"] is False
