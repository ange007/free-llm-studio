"""Tier 2: /api/dash/task-hold (rig-panel-2026-09-27-tasks-that-need-a-person) and the
"dispatch REFUSED" logging fix (rig-autodispatch-2026-09-27-a-refused-dispatch-should-not-hold-back-
a-task-nothing-was-wrong-with).

Covers, against the real review-server, in-process:
  * `action: "clear"` clears a room-outcome-audit mark for a task with no cid needed.
  * `action: "close"` moves the task file to done/ on the owner's own say-so.
  * an unknown action, and a missing project/task, both refuse with 400.
  * an unauthenticated call is refused with 403, the same as every other write.
  * a *refused* dispatch attempt (no such task file) logs "dispatch REFUSED ...", never the bare
    "dispatch ..." rig-autodispatch's own `recently_dispatched_tasks()` reads for the 24h same-task
    cool-off - the exact line that put pie-js-13 into a cool-off for a room that was never created.
"""
import json
import os
import subprocess
import urllib.error
import urllib.request

from conftest import get_json


def post_json(base_url, path, body, token=None):
    data = json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    req = urllib.request.Request(base_url + path, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _git(root, *args, timeout=30):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args,
                         capture_output=True, text=True, timeout=timeout)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout


def _write_task(tmp_path, project, task_id):
    """A real, committed task file - rig-panel-2026-09-28: `close_task_by_hand()` now moves the file
    through a scratch integration worktree cut from the project's own HEAD, which needs a real git
    repository with the file already committed, the same shape a live project has."""
    proj_root = tmp_path / "projects" / project
    root = proj_root / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    if not (proj_root / ".git").exists():
        _git(proj_root, "init", "-q", "-b", "master")
        _git(proj_root, "config", "user.email", "t@example.com")
        _git(proj_root, "config", "user.name", "t")
        (proj_root / "README.md").write_text("hi\n", encoding="utf-8")
        _git(proj_root, "add", "README.md")
        _git(proj_root, "commit", "-q", "-m", "init")
    (root / (task_id + ".md")).write_text(
        "---\nseverity: minor\nacceptance: \"it works\"\n---\n\n# %s\n" % task_id, encoding="utf-8")
    _git(proj_root, "add", "docs/TASKS/%s.md" % task_id)
    _git(proj_root, "commit", "-q", "-m", "task: %s" % task_id)
    return root


def test_task_hold_close_moves_the_file_to_done(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    root = _write_task(tmp_path, "demo-proj", "demo-a")
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "demo-a", "action": "close"}, token)
    assert status == 200
    assert body.get("ok") is True
    assert not (root / "demo-a.md").exists()
    assert (root / "done" / "demo-a.md").exists()


def test_task_hold_close_refuses_when_no_such_file(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "no-such-task", "action": "close"}, token)
    assert body.get("ok") is False
    assert "no such" in body.get("error", "")


def test_task_hold_clear_answers_ok_with_an_empty_list_when_nothing_was_marked(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "demo-a", "action": "clear"}, token)
    assert status == 200
    assert body.get("ok") is True
    assert body.get("cleared") == []


def test_task_hold_clear_actually_clears_a_told_mark(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    audit_path = tmp_path / "panel-state" / "room-audit.json"
    audit_path.write_text(json.dumps({"told": {"demo-a": {"cid": "aaaa1111", "at": 1000.0}}}),
                          encoding="utf-8")
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "demo-a", "action": "clear"}, token)
    assert status == 200
    assert body.get("ok") is True
    assert any(item.startswith("told") for item in body.get("cleared", []))
    data = json.loads(audit_path.read_text(encoding="utf-8"))
    assert "demo-a" not in (data.get("told") or {})


def test_task_hold_unknown_action_refuses_400(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "demo-a", "action": "delete-everything"},
                             token)
    assert status == 400
    assert body.get("ok") is False


def test_task_hold_needs_project_and_task(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task-hold", {"action": "close"}, token)
    assert status == 400
    assert body.get("ok") is False


def test_task_hold_unauthenticated_is_refused(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task-hold",
                             {"project": "demo-proj", "task": "demo-a", "action": "close"})
    assert status == 403
    assert body.get("ok") is False


# ───────────────────────────── the "dispatch REFUSED" logging fix ──────────────────────────────────

def test_a_refused_dispatch_logs_refused_not_a_bare_dispatch_line(review_server_live):
    """rig-autodispatch's own `recently_dispatched_tasks()` matches ` dispatch (\\S+) ->` in
    actions.log - a bare "dispatch project/task -> ..." line, exactly what a *successful* dispatch
    still logs. A refusal (here: no such open task file at all) must not produce that same shape."""
    base_url, token, rs, tmp_path = review_server_live
    status, body = post_json(base_url, "/api/dash/task",
                             {"action": "dispatch", "project": "demo-proj", "task": "no-such-task"},
                             token)
    assert body.get("ok") is False
    log_path = tmp_path / "panel-state" / "actions.log"
    text = log_path.read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if "demo-proj/no-such-task" in line]
    assert lines, "expected a logged line for the refused dispatch"
    assert all("dispatch REFUSED" in line for line in lines), lines
    assert not any(" dispatch demo-proj/no-such-task ->" in line for line in lines), lines
