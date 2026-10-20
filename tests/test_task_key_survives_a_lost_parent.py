"""A room whose lineage parent lost its record keeps its own task, and so its topic (2026-10-08: 9 rooms of two tasks
with live topics spoke into General, because `task_key` stepped onto the missing parent's empty row)."""
import sys

import conftest


def _records(tmp_path, monkeypatch, store):
    conftest.load_bridge(tmp_path)
    rec = sys.modules["rigcore.records"]
    monkeypatch.setattr(rec, "recall_goal", lambda cid: dict(store.get(cid) or {}))
    return rec


def test_a_missing_parent_leaves_the_child_its_own_task(tmp_path, monkeypatch):
    rec = _records(tmp_path, monkeypatch, {
        "child": {"task": "pie-js-24-s15", "inherit_of": "mid"},
        "mid": {"task": "pie-js-24-s15", "inherit_of": "gone"}})
    assert rec.task_key("child") == ("mid", "pie-js-24-s15")


def test_a_full_lineage_still_resolves_to_the_root(tmp_path, monkeypatch):
    rec = _records(tmp_path, monkeypatch, {
        "rev": {"review_of": "root"},
        "root": {"task": "t-1"}})
    assert rec.task_key("rev") == ("root", "t-1")


def test_no_record_at_all_is_still_a_side_conversation(tmp_path, monkeypatch):
    rec = _records(tmp_path, monkeypatch, {})
    assert rec.task_key("probe") == ("probe", None)
