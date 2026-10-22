"""rig-merge-2026-10-12-a-merge-leaves-no-record-of-its-gate.

Every merge the rig makes leaves one ledger line with the gate state it passed; a nightly cross-check names a merge commit no
line covers; the second door into the base branch (`apply_conflict_patch`) asks the same gate.
"""
import importlib.machinery
import importlib.util
import os
import subprocess
import time

import conftest
import rigcore.common.mergecode as mergecode
import rigcore.common.mergetruth as truth
import rigcore.gate.validate as validate
import rigcore.merge.conflicts as conflicts
import rigcore.merge.finish as finish
import rigcore.merge.policy as policy

ROW = {"title": "kontrl-tariff-34", "branch": "task/kontrl-tariff-34-aa43442d", "review_head": "9c7c334" + "0" * 33,
       "test_green": True, "test_line": "OK (12 tests)", "review_ok": True, "review_verdict": "ok", "validate_ok": True,
       "validate_line": "validate: 9 ok"}


# ---- the record
def test_a_merge_writes_one_line_with_the_gate_state(tmp_path):
    ledger = str(tmp_path / "merges.jsonl")
    line = truth.write_line(ledger, "aa43442d-0000", "kontrl", "panel", ["d587cfa" + "1" * 33, "e" * 40], ROW, "OK (12 tests)")
    [stored] = conftest_read(ledger)
    assert stored == line
    assert stored["path"] == "panel" and stored["project"] == "kontrl" and stored["cid"] == "aa43442d"
    assert stored["head"] == ROW["review_head"]
    assert stored["gate"]["test_line"] == "OK (12 tests)" and stored["gate"]["validate_ok"] is True
    assert stored["gate"]["review_verdict"] == "ok" and stored["gate"]["why"] == "OK (12 tests)"
    assert len(stored["shas"]) == 2


def conftest_read(path):
    import rigcore.common.filestore as fs
    return fs.read_jsonl(path)


def test_record_merge_keeps_the_line_in_the_goal_record(tmp_path, monkeypatch):
    monkeypatch.setattr(finish._config, "MERGE_LEDGER", str(tmp_path / "merges.jsonl"))
    row = dict(ROW)
    line = finish.record_merge(row, "aa43442d-0000", "kontrl", "auto", ["a" * 40], "ok")
    assert row["merge_records"] == [line] and line["path"] == "auto"


def test_an_unwritable_ledger_never_undoes_the_merge(monkeypatch):
    monkeypatch.setattr(finish._config, "MERGE_LEDGER", "/proc/nope/merges.jsonl")
    row = dict(ROW)
    assert finish.record_merge(row, "aa43442d-0000", "kontrl", "auto", ["a" * 40], "ok") is None
    assert "merge_records" not in row


# ---- the gate: no door skips it
def test_the_gate_refuses_a_validate_fail_even_for_an_overruled_review():
    row = dict(ROW, validate_ok=False, validate_line="validate: 8 ok, 1 FAIL (tests/Unit/BenefitsFieldTest.php)",
               review_overruled=True)
    ok, why = validate.validate_gate("aa43442d-0000", row)
    assert not ok and "FAIL" in why


def test_git_finish_branch_is_refused_on_a_closed_gate(monkeypatch):
    monkeypatch.setattr(policy, "merge_allowed", lambda cid: (False, "validate: 1 FAIL"))
    monkeypatch.setattr(policy, "self_heal_refusal", lambda *a, **k: False)
    got = finish.git_finish_branch.__wrapped__("aa43442d-0000", ["kontrl"], "task/x", "t", source="panel")
    assert got and all(state == mergecode.NO_GREEN for _p, state, _d in got)


def test_apply_conflict_patch_asks_the_same_gate(monkeypatch):
    monkeypatch.setattr(policy, "merge_allowed", lambda cid: (False, "validate: 1 FAIL"))
    ok, detail, sha = conflicts.apply_conflict_patch("aa43442d-0000", "kontrl", "task/x", {"patch": "x", "key": "a:b"}, "t")
    assert not ok and sha is None and "validate: 1 FAIL" in detail
    assert "Що робити" in detail, "the refusal tells the owner what to do"


def test_the_reject_button_names_its_door_in_the_ledger():
    bridge = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "telegram", "callbacks.py"), encoding="utf-8").read()    # the button lives there since bridge slim 2
    assert 'source="conflict-reject"' in bridge


# ---- the nightly cross-check
def _git(root, *args, env=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="a", GIT_AUTHOR_EMAIL="a@x", GIT_COMMITTER_NAME="a", GIT_COMMITTER_EMAIL="a@x", **(env or {}))
    return subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True, check=True, env=env).stdout.strip()


def _repo(tmp_path, name="proj"):
    root = tmp_path / name
    root.mkdir()
    _git(root, "init", "-q", "-b", "master")
    (root / "a.txt").write_text("a")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "base", env={"GIT_AUTHOR_DATE": "2026-01-01T00:00:00", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00"})
    return root


def _branch_and_merge(root, branch, when, merge=True):
    _git(root, "checkout", "-q", "-b", branch)
    (root / (branch.replace("/", "-") + ".txt")).write_text(branch)
    _git(root, "add", "-A")
    env = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    _git(root, "commit", "-q", "-m", "work " + branch, env=env)
    tip = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "master")
    if merge:
        _git(root, "merge", "-q", "--no-ff", "-m", "merge " + branch, branch, env=env)
    return tip, _git(root, "rev-parse", "HEAD")


def _crosscheck(tmp_path, monkeypatch, root, ledger_lines):
    conftest._purge_rigcore()                       # the checkout's own rigcore: a script a test loaded earlier may have put the INSTALLED (older) release first on the path
    loader = importlib.machinery.SourceFileLoader("merge_crosscheck_under_test",
                                                  os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "merge-crosscheck"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    monkeypatch.setattr(module, "PROJECTS_ROOT", str(root.parent))
    monkeypatch.setattr(module, "LEDGER", str(tmp_path / "merges.jsonl"))
    monkeypatch.setattr(module._records, "iter_goals", lambda: iter([("cid-1", {"projects": [root.name]})]))
    for line in ledger_lines:
        module._fs.append_jsonl(module.LEDGER, line)
    return module


def test_the_nightly_check_flags_a_synthetic_unrecorded_merge(tmp_path, monkeypatch, capsys):
    root = _repo(tmp_path)
    _tip, recorded = _branch_and_merge(root, "task/one", "2026-10-01T10:00:00")
    _tip, by_hand = _branch_and_merge(root, "task/two", "2026-10-02T10:00:00")
    module = _crosscheck(tmp_path, monkeypatch, root, [{"v": 1, "at": 1.0, "project": root.name, "shas": [recorded], "gate": {}}])
    assert module.main(["--all"]) == 0
    out = capsys.readouterr().out
    assert by_hand[:12] in out and recorded[:12] not in out
    assert "1 merge commit(s) with no merge record" in out


def test_the_check_only_judges_merges_after_the_ledger_began(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    _tip, old = _branch_and_merge(root, "task/old", "2026-01-02T10:00:00")
    started = time.time()
    commits = [(old, "p1 p2", 1767347000, "a", "merge")]
    assert truth.unrecorded(commits, [], since=started) == []
    assert [c[0] for c in truth.unrecorded(commits, [], since=0)] == [old]
    assert truth.unrecorded([(old, "p1", 1767347000, "a", "plain commit")], [], since=0) == []


def test_a_hand_merge_acknowledged_afterwards_is_not_flagged(tmp_path, monkeypatch, capsys):
    root = _repo(tmp_path)
    _tip, by_hand = _branch_and_merge(root, "task/two", "2026-10-02T10:00:00")
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    assert module.main(["--acknowledge", by_hand, "--project", root.name, "--reason", "operator integration"]) == 0
    capsys.readouterr()
    module.main(["--all"])
    assert "0 merge commit(s) with no merge record" in capsys.readouterr().out


def test_a_record_whose_gate_was_closed_is_named():
    lines = [{"gate": {"validate_ok": False}}, {"gate": {"test_green": False}, "overruled": True}, {"gate": {"test_green": True}}]
    assert truth.closed_gates(lines) == [lines[0]]
