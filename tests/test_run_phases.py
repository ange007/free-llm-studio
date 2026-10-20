"""One run of the planner by phase (S10 of docs/research/2026-10-12-model-plan-split-design.md). `main()` was one function of ~1100 lines whose locals flowed from each
part to the next; it is `cli.main` (the arguments and the order) over `preview.*` (read-only phases) and `write.assemble`/`write.commit`, and what a phase hands
on is a field of `state.Run`. The golden and the differential run prove the split changed nothing; these hold the contract each phase now has:
a phase returns None to go on or an exit code to stop, and the run stops at the first code.
"""
import dataclasses
import sys

import pytest

import conftest


def _modules(tmp_path):
    conftest.load_model_plan(tmp_path)
    return {name: sys.modules["modelplan." + name] for name in ("cli", "preview", "write", "state")}


def _argv(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["model-plan"] + list(args))


def _record(monkeypatch, mods, results=None):
    """Replace every phase by a recorder that returns what `results` says (default None); returns the list of calls."""
    calls, results = [], dict(results or {})

    def make(module, name):
        def phase(*a, **k):
            calls.append(name)
            return results.get(name)
        monkeypatch.setattr(mods[module], name, phase)
    for name in ("gather", "build_pool", "prepare_plan", "plan_lanes", "plan_marked", "lane_report", "check", "dry_run"):
        make("preview", name)
    for name in ("assemble", "commit"):
        make("write", name)
    return calls


READ_PHASES = ["gather", "build_pool", "prepare_plan", "plan_lanes", "plan_marked", "lane_report"]


def test_a_run_by_default_is_a_proposal_that_writes_nothing(tmp_path, monkeypatch, capsys):
    mods = _modules(tmp_path)
    calls = _record(monkeypatch, mods)
    _argv(monkeypatch)
    assert mods["cli"].main() == 0
    assert calls == READ_PHASES
    assert "This is a proposal" in capsys.readouterr().out


def test_check_runs_the_read_phases_and_then_check_and_returns_its_code(tmp_path, monkeypatch):
    mods = _modules(tmp_path)
    calls = _record(monkeypatch, mods, {"check": 1})
    _argv(monkeypatch, "--check")
    assert mods["cli"].main() == 1
    assert calls == READ_PHASES + ["check"]


def test_a_phase_that_returns_a_code_ends_the_run_there(tmp_path, monkeypatch):
    mods = _modules(tmp_path)
    calls = _record(monkeypatch, mods, {"prepare_plan": 3})
    _argv(monkeypatch, "--apply")
    assert mods["cli"].main() == 3
    assert calls == ["gather", "build_pool", "prepare_plan"]


def test_apply_runs_assemble_then_commit_and_a_refusal_in_assemble_stops_before_commit(tmp_path, monkeypatch):
    mods = _modules(tmp_path)
    calls = _record(monkeypatch, mods, {"commit": 5})
    _argv(monkeypatch, "--apply")
    assert mods["cli"].main() == 5
    assert calls == READ_PHASES + ["assemble", "commit"]
    calls = _record(monkeypatch, mods, {"assemble": 7})
    assert mods["cli"].main() == 7
    assert calls == READ_PHASES + ["assemble"]


def test_dry_run_reads_two_files_and_runs_no_phase(tmp_path, monkeypatch):
    mods = _modules(tmp_path)
    calls = _record(monkeypatch, mods, {"dry_run": 2})
    _argv(monkeypatch, "--dry-run", str(tmp_path / "config.yaml"))
    assert mods["cli"].main() == 2
    assert calls == ["dry_run"]


def test_the_phases_share_one_run_and_read_what_the_run_was_asked(tmp_path, monkeypatch):
    mods = _modules(tmp_path)
    seen = []
    for name in READ_PHASES:
        monkeypatch.setattr(mods["preview"], name, lambda run, _n=name: seen.append((_n, id(run), sorted(run.only), run.args.tier)))
    _argv(monkeypatch, "--lanes", "code, fast")
    assert mods["cli"].main() == 0
    assert len({row[1] for row in seen}) == 1, "one Run for every phase"
    assert {row[2] and tuple(row[2]) for row in seen} == {("code", "fast")}
    assert [row[0] for row in seen] == READ_PHASES


def test_a_missing_catalogue_stops_gather_with_exit_1_and_says_what_to_run(tmp_path, monkeypatch, capsys):
    mods = _modules(tmp_path)
    run = mods["state"].Run(args=type("A", (), {"write": False, "verify": False, "no_verify": False, "adapt": False})(), only=set())
    assert mods["preview"].gather(run) == 1
    assert "model-catalog" in capsys.readouterr().out


def test_the_run_names_the_fields_of_each_phase(tmp_path):
    """A field is added with the phase that makes it; a stray assignment to the wrong group shows here, not in a run that reads a stale None."""
    state = _modules(tmp_path)["state"]
    fields = {cls.__name__: {f.name for f in dataclasses.fields(cls)} for cls in (state.Run, state.Inputs, state.Pool, state.Plan, state.Draft)}
    assert fields["Run"] == {"args", "only", "inputs", "pool", "plan", "draft"}
    assert fields["Inputs"] >= {"cat", "pol", "lp", "tiers", "enabled", "on_pause", "scarce"}
    assert fields["Pool"] == {"models", "lc_models", "lead_pool", "scarce_pool", "lead_tail", "queue_tail", "have"}
    assert fields["Plan"] == {"prober", "store", "scorer", "usage_now", "ordered_tiers", "plan", "leads", "pooled"}
    assert fields["Draft"] == {"cfg", "before", "lock"}
    run = state.Run()
    assert run.inputs.pol is None and run.draft.lock is None


def test_the_launcher_has_no_rule_left_in_it_and_main_is_the_clis():
    """After S10 the launcher is its header, the re-exports and the `__main__` line: `main` lives in `cli`."""
    import ast
    text = open(conftest.MODEL_PLAN_PATH, encoding="utf-8").read()
    names = [node.name for node in ast.parse(text).body if isinstance(node, (ast.FunctionDef, ast.ClassDef))]
    assert names == [], "the launcher still defines %s" % names
