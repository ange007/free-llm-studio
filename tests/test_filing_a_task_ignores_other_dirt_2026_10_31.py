"""Filing a task commits the task file alone; other dirt in the project's tree neither blocks it nor rides along.

Owner, 2026-10-31: "why does the task tool refuse because of a dirty branch? Working with tasks should not depend on that." The panel's
add-task door refused any project whose tree held more than CRLF dirt - and the rig's own tree always holds live records - because its
`git commit` took everything staged. Now it commits `--only` the task file; a checkout on no branch (the rig's own, held by rig-ship) is
refused with the real reason."""
import subprocess

import conftest


def _git(cwd, *args):
    return subprocess.run(("git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(cwd)) + args,
                          check=True, capture_output=True, text=True).stdout


def _project(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    (root / "app.txt").write_text("1\n")
    (root / "live.json").write_text("{}\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    rs.PROJECTS_ROOT = str(root.parent)
    monkeypatch.setattr(rs, "known_projects", lambda: ["kontrl"])
    monkeypatch.setattr(rs, "project_task_prefix_and_next", lambda project: ("kontrl", 1))
    return rs, root


def test_a_task_is_filed_in_a_dirty_tree_and_its_commit_holds_the_task_file_alone(tmp_path, monkeypatch):
    rs, root = _project(tmp_path, monkeypatch)
    (root / "live.json").write_text('{"live": 1}\n')         # a live record, not staged
    (root / "app.txt").write_text("2\n")
    _git(root, "add", "app.txt")                              # somebody's staged edit: must not ride along
    payload, status = rs.add_task_write({"project": "kontrl", "title": "a task", "acceptance": "it works", "severity": "minor"})
    assert status == 200 and payload["ok"], payload
    files = _git(root, "show", "--name-only", "--format=", "HEAD").split()
    assert files == [payload["path"]], files
    assert "app.txt" in _git(root, "diff", "--cached", "--name-only")     # still staged, untouched
    assert (root / "live.json").read_text() == '{"live": 1}\n'


def test_a_checkout_on_no_branch_is_refused_with_the_reason_and_nothing_is_written(tmp_path, monkeypatch):
    rs, root = _project(tmp_path, monkeypatch)
    _git(root, "checkout", "-q", "--detach", "HEAD")
    payload, status = rs.add_task_write({"project": "kontrl", "title": "a task", "acceptance": "it works", "severity": "minor"})
    assert status == 409 and "rig-ship" in payload["error"]
    assert not list((root / "docs" / "TASKS" / "proposed").iterdir())
