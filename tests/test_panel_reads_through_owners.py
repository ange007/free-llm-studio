"""Step 10 of rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point: the panel reads through the owners, and a derived value
is computed once. The readers added to `filestore`, the lane pause read both the panel and the dispatcher use, the lane heads, and
"ready to merge" as the bridge, the dispatcher, the panel's states and the task page all see it."""
import os

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
import rigcore.common.filestore as fs
import rigcore.common.lanepause as lanepause
import rigcore.common.parked as parked
from rigcore.panel import models as pm
from rigcore.panel import states, taskpage

NOW = 1_800_000_000.0


def test_filestore_readers_say_what_they_found(tmp_path):
    path = str(tmp_path / "a.md")
    open(path, "w", encoding="utf-8").write("line one\nline two\n")
    assert fs.read_text(path, 8) == "line one\n"[:8]
    assert fs.read_text(str(tmp_path / "none"), None, None) is None and fs.read_text(str(tmp_path / "none")) == ""
    assert fs.read_bytes(path) == b"line one\nline two\n" and fs.read_bytes(str(tmp_path / "none")) is None
    assert fs.names(str(tmp_path), ".md") == ["a.md"] and fs.names(str(tmp_path / "none"), ".md") == []
    rows = str(tmp_path / "rows.jsonl")
    open(rows, "w", encoding="utf-8").write('{"a": 1}\nnot json\n[1]\n{"a": 2}\n')
    assert fs.read_jsonl(rows) == [{"a": 1}, {"a": 2}]
    big = str(tmp_path / "big.log")
    open(big, "w", encoding="utf-8").write("".join("row %02d\n" % n for n in range(50)))
    tail = fs.read_tail(big, 30)
    assert tail.endswith("row 49\n") and tail.startswith("row ") and len(tail) <= 30
    assert fs.read_tail(str(tmp_path / "none"), 30) == ""
    assert fs.read_json(str(tmp_path / "none"), {"x": 1}, dict) == {"x": 1}


def test_a_yaml_that_is_missing_or_the_wrong_shape_is_the_default(tmp_path):
    good, bad = str(tmp_path / "good.yaml"), str(tmp_path / "bad.yaml")
    open(good, "w", encoding="utf-8").write("deny:\n  - a\n")
    open(bad, "w", encoding="utf-8").write("- just\n- a list\n")
    assert fs.read_yaml(good, {}) == {"deny": ["a"]}
    assert fs.read_yaml(bad, {}) == {} and fs.read_yaml(str(tmp_path / "none"), {"d": 1}) == {"d": 1}


def test_the_lane_pause_is_read_one_way(tmp_path):
    path = str(tmp_path / "lane-pause.json")
    assert lanepause.current(path, NOW) == {}                                     # no file: no pause
    open(path, "w", encoding="utf-8").write('{"until": %d, "reason": "no lane answers"}' % (NOW + 600))
    assert lanepause.current(path, NOW)["until"] == NOW + 600
    assert lanepause.current(path, NOW + 601) == {}                               # over
    open(path, "w", encoding="utf-8").write('{"until": 99')
    held = lanepause.current(path, NOW)
    assert held["until"] > NOW and "corrupt" in held["reason"]                 # not knowing is not "no pause"


def test_lane_heads_and_deployments_come_from_one_scan():
    text = ("model_list:\n- model_name: code\n  litellm_params:\n    model: acme/big\n    api_base: https://x/v1\n"
            "- model_name: code-fb2\n  litellm_params:\n    model: acme/small\n- model_name: code\n  litellm_params:\n    model: other/second\n"
            "- model_name: empty\n  litellm_params:\n    api_base: https://y\nrouter_settings:\n  num_retries: 1\n")
    assert pm.heads_of(text) == {"code": "acme/big", "code-fb2": "acme/small"}
    assert [(d["lane"], d["route"]) for d in pm.deployments_of(text)] == [
        ("code", "acme/big"), ("code", "acme/small"), ("code", "other/second")]
    assert pm.heads_of(None) == {}


def test_ready_to_merge_is_one_reading_for_every_caller():
    shut = {"merge_ok": False, "test_green": True, "review_ok": True, "merge_asked": True}      # the gate says no: nobody calls it ready
    open_ = {"merge_ok": True}
    unpublished = {"test_green": True, "review_ok": True, "merge_asked": True}                  # the gate never answered: its three facts
    assert not parked.waits_for_merge(shut) and parked.waits_for_merge(open_) and parked.waits_for_merge(unpublished)
    task = {"id": "t", "kind": "", "blocked_on": ""}
    assert states.task_state(task, dict(shut, status="finished"))["state"] != "mergeable"
    assert states.task_state(task, dict(open_, status="finished"))["state"] == "mergeable"
    assert states.task_state(task, dict(unpublished, status="finished"))["state"] == "mergeable"
    for room, want in ((shut, False), (open_, True)):
        assert taskpage.checklist(room, {}, {}, False, True)["gate"]["open"] is want


def test_the_dispatcher_and_the_bridge_agree_with_the_gate_on_a_waiting_task():
    import rigcore.handover as handover
    shut = {"merge_ok": False, "test_green": True, "review_ok": True, "merge_asked": True}
    docs_only = {"merge_ok": True, "merge_asked": True}              # no run to be green: the gate still opened it
    unasked = {"merge_ok": True, "test_green": True, "review_ok": True}
    assert handover.waits_for_person("c1", dict(shut)) is False      # a shut gate is machine work still, not a person's turn
    assert handover.waits_for_person("c2", dict(docs_only)) is True
    assert handover.waits_for_person("c3", dict(unasked)) is False   # asking is itself the machine's work
