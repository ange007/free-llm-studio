"""The Changelog page (owner, 2026-11-02: "is there a changelog for the projects on the panel, to see what was done?"): `GET /api/dash/changelog`.

A task lands as ONE squashed commit (`rigcore.merge.squash.message`); the changelog maps a commit to its task from that message and lists older commits too,
marked as not a task. Tier 1: a throwaway git repo with two squashed task commits and one plain commit, no host.
"""
import os
import subprocess
import time

import conftest
from rigcore.merge import squash

DAY = 86400
T0 = 1793000000 - 1793000000 % DAY + 12 * 3600             # noon UTC, so no zone moves a commit to another day


def _git(root, *args, at=None):
    env = dict(os.environ, GIT_AUTHOR_DATE="@%d +0000" % at, GIT_COMMITTER_DATE="@%d +0000" % at) if at else None
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(root)] + list(args),
                          capture_output=True, text=True, timeout=30, env=env)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _commit(root, message, at, files=None):
    for rel, text in (files or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", message, at=at)


def _world(tmp_path):
    root = tmp_path / "projects" / "demo"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "main")
    _commit(root, "plain work before the squash era", T0)
    outcome = "## Outcome (rig, 2026-10-27)\n\n- how: merged\n- merged commit: `abc1234`\n\nThe widget now survives a restart.\n"
    one = squash.message("demo-1-widget", "Widget survives a restart", ["aaaaaaaa11"], "task/demo-1-widget", "deadbeefcafe", "refs/rig/merged/demo-1-widget/deadbeef", "")
    two = squash.message("demo-2-gadget", "demo-2-gadget", ["bbbbbbbb22"], "task/demo-2-gadget", "feedfacec0de", "refs/rig/merged/demo-2-gadget/feedface", "tests passed")
    _commit(root, one, T0 + 2 * DAY, {"docs/TASKS/done/demo-1-widget.md": "---\nid: demo-1-widget\n---\n\n# Widget\n\n" + outcome})
    _commit(root, two, T0 + 4 * DAY)
    return root


def _ask(rs, **query):
    return rs._rigcore_changelog.changelog_answer({k: [v] for k, v in query.items()})


def test_the_api_lists_two_task_commits_and_a_plain_one_newest_first(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _world(tmp_path)
    body, status = _ask(rs, project="demo")
    assert status == 200
    rows = body["rows"]
    assert [r["kind"] for r in rows] == ["task", "task", "plain"], "newest first: the two squashed tasks, then the plain commit"
    assert [r["task"] for r in rows] == ["demo-2-gadget", "demo-1-widget", ""], "a squashed commit maps to its task id by its subject, a plain one to none"
    assert rows[1]["title"] == "Widget survives a restart" and rows[2]["title"] == "plain work before the squash era"
    assert "survives a restart" in rows[1]["summary"] and rows[0]["summary"] == "", "the done file's Outcome is the summary; a task with no file has none"
    assert all(len(r["sha"]) == 40 and r["date"] for r in rows) and body["count"] == 3 and body["projects"] == ["demo"]


def test_a_task_id_shaped_subject_without_the_squash_body_is_not_a_task(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    root = _world(tmp_path)
    _commit(root, "fix", T0 + 5 * DAY)
    rows = _ask(rs, project="demo")[0]["rows"]
    assert rows[0]["kind"] == "plain" and rows[0]["task"] == ""


def test_the_dates_and_the_limit_filter_the_rows_and_the_whole_day_counts(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _world(tmp_path)
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(T0 + n * DAY))     # noqa: E731
    only = _ask(rs, project="demo", since=day(2), until=day(2))[0]["rows"]
    assert [r["task"] for r in only] == ["demo-1-widget"], "since and until on one day: that day's commit, the whole day"
    assert [r["task"] for r in _ask(rs, project="demo", limit="1")[0]["rows"]] == ["demo-2-gadget"]
    assert len(_ask(rs, since=day(3))[0]["rows"]) == 1, "no project: every project, one git log each"


def test_a_bad_date_limit_or_project_is_a_400(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    _world(tmp_path)
    assert _ask(rs, since="yesterday")[1] == 400 and _ask(rs, limit="-1")[1] == 400 and _ask(rs, project="nope")[1] == 400


def test_the_page_is_served_and_linked_and_has_both_languages():
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")
    page = open(os.path.join(root, "pages", "changelog.html"), encoding="utf-8").read()
    assert "/api/dash/changelog" in page and "cl_title" in page and page.count("cl_notTask") >= 3
    assert "/changelog#project=" in open(os.path.join(root, "pages", "projects.html"), encoding="utf-8").read()
