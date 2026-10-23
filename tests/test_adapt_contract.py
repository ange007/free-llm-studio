"""`model-plan --adapt` and `quota-replan` agree on two things: the exit code of a run in which a slow mark moved (the caller then plans the
lanes holding it), and the line `--adapt` prints to name those lanes. Each side used to write both down; they are `latency_plan`'s now,
and these tests keep it so: neither file may define them again, and what `--adapt` answers is what `quota-replan` reads.
"""
import ast
import os

import conftest
from test_latency_plan import M, NOW, _adapt_env, _cfg, _plan, _read_cfg, _row, _stats, _write_cfg

LITELLM = conftest.GATEWAY_DIR


def _assigned_names(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    return {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}


def test_the_contract_is_written_in_latency_plan_alone():
    owner = _assigned_names(os.path.join(LITELLM, "latency_plan.py"))
    assert {"ADAPT_REPLAN", "ADAPT_LANES_LINE"} <= owner
    for name in ("model-plan", "quota-replan"):
        assert not ({"ADAPT_REPLAN", "ADAPT_LANES_LINE"} & _assigned_names(conftest.gateway_file(name))), name


def test_the_exit_code_and_the_lanes_line_quota_replan_reads_are_the_ones_the_planner_answers(tmp_path, monkeypatch, capsys):
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    lp = _adapt_env(module, tmp_path, monkeypatch, _stats(M, timeouts=[NOW - 30, NOW - 90]))
    assert module.adapt_main(now=NOW) == lp.ADAPT_REPLAN
    printed = capsys.readouterr().out.splitlines()
    assert printed[-1] == lp.ADAPT_LANES_LINE + "code"
    timer = conftest._load_module_from_path(os.path.join(LITELLM, "quota-replan"), "quota_replan_contract", {})
    assert timer.latency_plan.ADAPT_REPLAN == lp.ADAPT_REPLAN == 10
    assert timer.latency_plan.ADAPT_LANES_LINE == lp.ADAPT_LANES_LINE


def test_a_failing_mark_that_moves_is_answered_the_same_way_with_its_lane(tmp_path, monkeypatch, capsys):
    """The core's failing mark (a head that answered under half of its recent calls on a lane) is a second reason for the exit code and the lanes line:
    quota-replan reads the same two things for it, and the lane named is the lane of the mark."""
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    stats = _stats(M)
    stats[M]["lanes"] = {"code": {"ok": [], "fail": [NOW - 60 * i for i in range(1, 7)]}}
    lp = _adapt_env(module, tmp_path, monkeypatch, stats)
    assert module.adapt_main(now=NOW) == lp.ADAPT_REPLAN
    assert lp.failing(_read_cfg(module)) == {("code", M): True}
    assert capsys.readouterr().out.splitlines()[-1] == lp.ADAPT_LANES_LINE + "code"
