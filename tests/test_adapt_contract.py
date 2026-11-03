"""`model-plan --adapt` and `quota-replan` no longer share an exit code or a lanes line: a failing mark is a gateway hold at call time
(`quota_gate`), not an input of the planner, so no mark asks for a plan. `--adapt` always exits 0 and prints no lanes line; `quota-replan`
runs it and plans nothing for a mark (tests/test_quota_replan.py). These tests keep the old contract from coming back: no file defines
`ADAPT_REPLAN` or `ADAPT_LANES_LINE`.
"""
import ast

import conftest
from test_latency_plan import M, NOW, _adapt_env, _cfg, _plan, _read_cfg, _row, _stats, _write_cfg

GONE = {"ADAPT_REPLAN", "ADAPT_LANES_LINE"}


def _assigned_names(path):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    return {t.id for node in tree.body if isinstance(node, ast.Assign) for t in node.targets if isinstance(t, ast.Name)}


def _lanes_lines(capsys):
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("adapt: re-plan lanes")]


def test_no_file_defines_the_replan_exit_code_or_the_lanes_line():
    for name in ("latency_plan.py", "quota-replan", "model-plan"):
        assert not (GONE & _assigned_names(conftest.gateway_file(name))), name


def test_adapt_exits_zero_when_a_slow_mark_moves(tmp_path, monkeypatch, capsys):
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    _adapt_env(module, tmp_path, monkeypatch, _stats(M, timeouts=[NOW - 30, NOW - 90]))
    assert module.adapt_main(now=NOW) == 0
    assert not _lanes_lines(capsys)


def test_adapt_exits_zero_when_a_failing_mark_moves_and_the_mark_is_written(tmp_path, monkeypatch, capsys):
    """A head that answered under half of its recent calls on a lane is marked failing in the config at once; nothing asks for a plan."""
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    stats = _stats(M)
    stats[M]["lanes"] = {"code": {"ok": [], "fail": [NOW - 60 * i for i in range(1, 7)]}}
    lp = _adapt_env(module, tmp_path, monkeypatch, stats)
    assert module.adapt_main(now=NOW) == 0
    assert lp.failing(_read_cfg(module)) == {("code", M): True}
    assert not _lanes_lines(capsys)
