"""auto_merge_pass: due rows first, closed-gate rows cost nothing, the time is read per row, the pass is bounded.

Measured 2026-10-15: a pass over ~55 auto-merge rows made one canvas call per row plus the full conditions for each
unscheduled row, took 20+ minutes, and posted a schedule backdated by the pass's own length. Every canvas-reaching
function is stubbed here; the test counts the calls.
"""
import itertools


def _wire(bridge, rows, keys, conds=None):
    b = bridge.module
    calls = {"ask": [], "cond": [], "merge": [], "cards": [], "notes": []}
    for cid, row in rows.items():
        b.save_goal(cid, row)
    b.row_projects = lambda row: ["p"]
    b.project_policy = lambda projects: "auto-merge"
    b.automerge_capped = lambda projects: False
    b.automerge_bump = lambda projects: None
    b.card_note = lambda cid, text: calls["notes"].append((cid, text))
    b.ask_merge = lambda *a, **kw: None

    def ask(cid, projects, branch):
        calls["ask"].append(cid)
        return keys[cid]

    def cond(cid):
        calls["cond"].append(cid)
        return (conds or {}).get(cid, True), [("gate", True, "ok")]

    def act(cid, action, source="panel", **kw):
        calls["merge"].append(cid)
        return "merged", ""

    b.merge_ask_key = ask
    b.automerge_conditions = cond
    b.card_act = act
    b.send_card = lambda cid, kind, text, kb, projects: calls["cards"].append((cid, text))
    return calls


def _row(**extra):
    row = {"branch": "task/x", "projects": ["p"]}
    row.update(extra)
    return row


def test_a_due_row_merges_before_unscheduled_rows_are_evaluated(bridge):
    rows = {"a-open": _row(), "z-due": _row(automerge_key="h1:ok", automerge_at=1.0)}
    calls = _wire(bridge, rows, {"a-open": "h2:ok", "z-due": "h1:ok"})
    bridge.module.auto_merge_pass()
    assert calls["merge"] == ["z-due"]
    assert calls["ask"][0] == "z-due" and calls["cond"][0] == "z-due"      # before the unscheduled row, though it sorts after


def test_closed_gate_rows_make_no_conditions_call(bridge):
    rows = {"a": _row(merge_ok=False), "b": _row(), "c": _row()}
    calls = _wire(bridge, rows, {"a": "h:no", "b": "h:no", "c": "h:ok"})
    bridge.module.auto_merge_pass()
    assert "a" not in calls["ask"]                  # the recorded gate is closed: not even the head is read
    assert calls["cond"] == ["c"]                   # `:no` stops before the conditions, only `:ok` goes on


def test_the_scheduled_time_is_read_per_row_and_the_card_agrees(bridge, monkeypatch):
    rows = {"a": _row(), "b": _row()}
    calls = _wire(bridge, rows, {"a": "h:ok", "b": "h:ok"})
    clock = itertools.count(1_000_000, 600)
    monkeypatch.setattr(bridge.module.time, "time", lambda: float(next(clock)))
    bridge.module.auto_merge_pass()
    at = {cid: bridge.module.recall_goal(cid)["automerge_at"] for cid in rows}
    assert at["b"] - at["a"] > 0 and at["a"] != at["b"]
    delay = bridge.module.AUTOMERGE_DELAY_MINUTES * 60
    assert at["a"] - delay < at["b"] - delay           # each is its own "now + delay", not one shared now
    for cid, text in calls["cards"]:
        assert bridge.module.time.strftime("%H:%M", bridge.module.time.gmtime(at[cid])) in text


def test_the_pass_stops_evaluating_at_its_budget_and_resumes_next_time(bridge, monkeypatch):
    rows = {"r%d" % i: _row() for i in range(4)}
    calls = _wire(bridge, rows, {cid: "h:no" for cid in rows})
    bridge.module._automerge_cursor = 0
    ticks = itertools.count(0, 100)                     # each monotonic() read is 100 s later
    monkeypatch.setattr(bridge.module.time, "monotonic", lambda: float(next(ticks)))
    bridge.module.auto_merge_pass()
    first = list(calls["ask"])
    assert 0 < len(first) < 4
    ticks = itertools.count(0, 1)
    monkeypatch.setattr(bridge.module.time, "monotonic", lambda: float(next(ticks)))
    bridge.module.auto_merge_pass()
    assert calls["ask"][len(first)] not in first          # the next pass went on from where this one stopped


def test_a_due_row_whose_head_moved_is_not_merged(bridge):
    rows = {"a": _row(automerge_key="old:ok", automerge_at=1.0)}
    calls = _wire(bridge, rows, {"a": "new:ok"})
    bridge.module.auto_merge_pass()
    assert calls["merge"] == []                        # a stale head never merges
    saved = bridge.module.recall_goal("a")
    assert saved["automerge_key"] == "new:ok" and saved["automerge_at"] > 1.0   # rescheduled for the new head
