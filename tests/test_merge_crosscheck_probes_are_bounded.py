"""merge-crosscheck finished no run since 2026-11-08: `reconcile` probed every unmerged room each night, and a "no" on a large history
costs 10-50 s (measured on CT 109: 166 rooms, 19 probed in 240 s). A room whose "no" for the same heads is already on its record is
skipped, a fresh "no" is written back with --apply, and the probes stop at a budget.
"""
import time

from test_a_merge_leaves_a_record_of_its_gate import _crosscheck, _repo


def _row(project, **extra):
    row = {"projects": [project], "branch": "task/never-merged", "created": "2026-10-01T10:00:00"}
    row.update(extra)
    return row


def _count_probes(module, monkeypatch):
    calls = []

    def probe(row, root, run, base_cmd, slug="", cid=""):
        calls.append(cid)
        return False, "no"
    monkeypatch.setattr(module._truth, "merged_in_git", probe)
    return calls


def test_a_recent_no_on_the_record_is_not_asked_again(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = _count_probes(module, monkeypatch)
    now = time.time()
    fresh = _row(root.name)
    fresh.update(merged_git_key=module._seen.check_key(fresh), merged_git_at=now - 3600)
    old = _row(root.name)
    old.update(merged_git_key=module._seen.check_key(old), merged_git_at=now - 3 * 86400)
    moved = _row(root.name, merged_git_key="another-head", merged_git_at=now - 60)
    goals = {"fresh": fresh, "old": old, "moved": moved, "none": _row(root.name)}
    assert module.reconcile(goals, False, now=now) == []
    assert sorted(calls) == ["moved", "none", "old"]


def test_apply_writes_a_no_back_so_the_next_run_skips_it(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = _count_probes(module, monkeypatch)
    written = {}
    monkeypatch.setattr(module._records, "update_goal", lambda cid, fn, **kw: written.setdefault(cid, (fn, kw)))
    row = _row(root.name)
    module.reconcile({"cid-1": row}, True)
    fn, kw = written["cid-1"]
    fn(row)
    assert kw.get("light") is True and row["merged_git_key"] == module._seen.check_key(row)
    assert module.reconcile({"cid-1": row}, True) == [] and calls == ["cid-1"]


def test_the_probes_stop_at_the_budget(tmp_path, monkeypatch, capsys):
    root = _repo(tmp_path)
    module = _crosscheck(tmp_path, monkeypatch, root, [])
    calls = _count_probes(module, monkeypatch)
    module.reconcile({"a": _row(root.name), "b": _row(root.name)}, False, budget=-1)
    assert calls == [] and "probe budget" in capsys.readouterr().out
