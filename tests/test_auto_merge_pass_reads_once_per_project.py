"""auto_merge_pass reads branch heads and task-file state once per PROJECT, and walks only rows that can merge.

Measured 2026-10-18 on 109: `pass rows=75 evaluated=71 head_calls=24 condition_runs=1 ... 120.9s (budget hit)` - every pass spent its
whole budget on one canvas call per row (1-4 s each), most of them for rooms that could never merge. Here `oh_post` is the one place the canvas is
reached; the stub answers the per-project probe and counts every call, so "one call per project" and "no per-row rev-parse" are asserted, not assumed.
"""
import re
import sys

import rigcore.merge.passfacts as passfacts


def _row(task, **extra):
    row = {"branch": "task/%s" % task, "projects": ["p"], "task": task}
    row.update(extra)
    return row


def _wire(bridge, rows, heads, verdicts=None, fail=False):
    """Rows saved, every canvas call counted. `heads` {project: {branch: sha}}; `verdicts` {slug: "done"|"open"|"merged"}."""
    b = bridge.module
    verdicts = verdicts or {}
    seen = {"calls": [], "cond": [], "merge": [], "cards": [], "keys": []}
    for cid, row in rows.items():
        b.save_goal(cid, row)
    b.row_projects = lambda row: list(row.get("projects") or [])
    b.project_policy = lambda projects: "auto-merge"
    b.automerge_capped = lambda projects: False
    b.automerge_bump = lambda projects: None
    b.card_note = lambda cid, text: None
    b.ask_merge = lambda *a, **kw: None
    b.merge_allowed = lambda cid: (True, "")

    def canvas(body):
        cmd = body["command"]
        seen["calls"].append(cmd)
        if fail:
            raise OSError("canvas down")
        if "for-each-ref" not in cmd:
            raise AssertionError("a per-row canvas call was made: %r" % cmd)
        project = re.search(r"git -C \S+/(\S+?) for-each-ref", cmd).group(1).strip("'")
        out = "".join("%s %s\n" % (name, sha) for name, sha in heads.get(project, {}).items())
        out = "".join("@@H %s %s\n" % tuple(l.split()) for l in out.splitlines()) + passfacts.HEADS_END + "\n"
        for n, slug in enumerate(re.findall(r"^R=\S+; S=(\S+)$", cmd, re.M)):
            state = verdicts.get(slug.strip("'"), "open")
            out += "@@T%d\n" % n
            out += {"done": "TASKFILE:done\n", "open": "TASKFILE:open\n",
                    "merged": "TASKFILE:done\nBRANCH:merged\n"}[state]
        return {"stdout": out}

    bridge.router.routes["oh_post:/bash/execute_bash_command"] = canvas

    def conds(cid):
        seen["cond"].append(cid)
        seen["during"] = sys.modules["rigcore.merge.passfacts"].cached_head("p", "task/x")
        return False, [("gate", False, "no")]

    b.automerge_conditions = conds
    b.card_act = lambda cid, action, source="panel", **kw: (seen["merge"].append(cid) or ("merged", ""))
    b.send_card = lambda cid, kind, text, kb, projects: seen["cards"].append(cid)
    return seen


def test_rows_that_cannot_merge_are_dropped_from_the_records_alone(bridge):
    rows = {
        "merged": _row("a", merged=True), "closed": _row("b", closed=True), "retired": _row("c", retired="1"),
        "parked": _row("d", parked="task/d"), "abandoned": _row("e", abandoned={"at": 1.0}),
        "review": _row("f", review_of="x"), "nobranch": {"projects": ["p"], "task": "g"},
        "live": _row("x"),
    }
    seen = _wire(bridge, rows, {"p": {"task/x": "abc1234"}})
    assert [item[0] for item in bridge.module._automerge_rows()] == ["live"]
    assert seen["calls"] == []                                  # no canvas call to know that


def test_heads_are_read_once_per_project_not_once_per_row(bridge):
    rows = {"r%d" % i: _row("t%d-x" % i) for i in range(6)}
    rows["q"] = _row("q-x", projects=["other"])
    heads = {"p": {"task/t%d-x" % i: "h%d" % i for i in range(6)}, "other": {"task/q-x": "hq"}}
    seen = _wire(bridge, rows, heads)
    bridge.module.auto_merge_pass()
    assert len(seen["calls"]) == 2                              # one per project, 7 rows
    assert all("for-each-ref" in c for c in seen["calls"])      # the stub refuses any other (per-row) call
    assert sorted(seen["cond"]) == sorted(rows)                 # every row still got its head from the listing (":ok" needs it)


def test_a_done_task_a_merged_branch_and_a_missing_branch_cost_no_condition_run(bridge):
    rows = {"done": _row("done-x"), "merged": _row("merged-x"), "gone": _row("gone-x"), "open": _row("open-x")}
    heads = {"p": {"task/done-x": "h1", "task/merged-x": "h2", "task/open-x": "h4"}}   # no task/gone-x
    seen = _wire(bridge, rows, heads, {"done-x": "done", "merged-x": "merged"})
    bridge.module.auto_merge_pass()
    assert seen["cond"] == ["open"]


def test_a_row_with_a_closed_recorded_gate_does_not_make_its_project_probed(bridge):
    rows = {"a": _row("a-x", merge_ok=False)}
    seen = _wire(bridge, rows, {"p": {}})
    bridge.module.auto_merge_pass()
    assert seen["calls"] == [] and seen["cond"] == []


def test_the_head_comes_from_the_listing_and_matches_the_scheduling_key(bridge):
    rows = {"a": _row("a-x")}
    seen = _wire(bridge, rows, {"p": {"task/a-x": "abc1234"}})
    seen["during"] = None
    key = []
    real = bridge.module.merge_ask_key
    bridge.module.merge_ask_key = lambda cid, projects, branch: key.append(real(cid, projects, branch)) or key[-1]
    bridge.module.auto_merge_pass()
    assert key == ["abc1234:ok"]


def test_the_cache_never_outlives_a_pass(bridge):
    rows = {"a": _row("x")}
    seen = _wire(bridge, rows, {"p": {"task/x": "abc1234"}})
    bridge.module.auto_merge_pass()
    assert seen["during"] == "abc1234"                           # inside the pass the head was there
    assert sys.modules["rigcore.merge.passfacts"].cached_head("p", "task/x") is None          # afterwards nothing is remembered
    seen["calls"].clear()
    bridge.router.routes["oh_post:/bash/execute_bash_command"] = lambda body: {"stdout": "feed123\n"}
    assert bridge.module.merge_ask_key("a", ["p"], "task/x") == "feed123:ok"   # a read outside a pass is live


def test_the_cache_is_dropped_even_when_the_pass_raises(bridge):
    rows = {"a": _row("x")}
    _wire(bridge, rows, {"p": {"task/x": "abc1234"}})

    def boom(cid):
        raise RuntimeError("conditions died")

    bridge.module.automerge_conditions = boom
    try:
        bridge.module.auto_merge_pass()
    except RuntimeError:
        pass
    assert sys.modules["rigcore.merge.passfacts"].cached_head("p", "task/x") is None


def test_a_failed_project_probe_keeps_its_rows_and_reads_heads_live(bridge):
    rows = {"a": _row("x")}
    seen = _wire(bridge, rows, {}, fail=True)
    bridge.router.routes["oh_post:/bash/execute_bash_command"] = lambda body: (_ for _ in ()).throw(OSError("down"))
    bridge.module.auto_merge_pass()                              # the live read raises too: "?" head, the row is still walked, not dropped
    assert seen["cond"] == ["a"]
    assert bridge.module.recall_goal("a")                        # nothing was dropped or lost


def test_a_cache_hit_is_the_empty_head_for_a_branch_the_listing_lacks_and_none_when_unread():
    passfacts.begin_pass()
    try:
        passfacts.remember("p", {"task/x": "abc"})
        assert passfacts.cached_head("p", "task/x") == "abc"
        assert passfacts.cached_head("p", "task/none") == ""
        assert passfacts.cached_head("other", "task/x") is None
        passfacts.remember("failed", None)
        assert passfacts.cached_head("failed", "task/x") is None
    finally:
        passfacts.end_pass()
    assert passfacts.cached_head("p", "task/x") is None


def test_due_rows_are_still_merged_first(bridge):
    rows = {"a-open": _row("open-x"), "z-due": _row("due-x", automerge_key="h9:ok", automerge_at=1.0)}
    seen = _wire(bridge, rows, {"p": {"task/open-x": "h1", "task/due-x": "h9"}})
    bridge.module.automerge_conditions = lambda cid: (seen["cond"].append(cid) or True, [("gate", True, "ok")])
    bridge.module.auto_merge_pass()
    assert seen["merge"] == ["z-due"] and seen["cond"][0] == "z-due"


def test_an_incomplete_listing_is_not_trusted_and_a_missing_branch_is_not_dropped():
    heads, dead = passfacts.parse_probe("@@H task/x abc\n", [])
    assert heads is None and dead == {}                         # no end marker: read live instead
