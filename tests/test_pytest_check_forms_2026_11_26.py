"""A task's `check:` written as `python3 -m pytest [-q|-x|-v] tests/<file>.py` is measurable (2026-11-26).

The planner knew only the pack's own form, `pytest <spec>`; `python3 -m pytest ...` was "no runner" whatever its flags. The module form and the flags that
change only how much is printed or whether the first failure stops are now the same step (the pack's `unit` suite sets its own flags); a flag that changes
what runs is still refused."""
import importlib

import pytest

import conftest


@pytest.fixture
def plan(monkeypatch):
    conftest._reassert_rigcore_path_priority()
    import os
    monkeypatch.setenv("RIG_TOOLCHAINS", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "toolchains"))
    return importlib.import_module("rigcore.common.checkplan").plan_check


@pytest.mark.parametrize("cmd", ["pytest tests/test_a.py", "python3 -m pytest tests/test_a.py", "python -m pytest tests/test_a.py", "python3 -m pytest -q tests/test_a.py",
                                 "python3 -m pytest -x -q tests/test_a.py", "python3 -m pytest -v --tb=short tests/test_a.py", "pytest -q tests/test_a.py"])
def test_the_module_form_and_the_harmless_flags_plan_the_same_step(plan, cmd):
    steps, why = plan(cmd)
    assert why == "" and [step["args"]["arg"] for step in steps] == ["tests/test_a.py"] and steps[0]["tool"] == "run_suite"


@pytest.mark.parametrize("cmd", ["python3 -m pytest -k name tests/test_a.py", "python3 -m pytest -p no:randomly tests/test_a.py", "python3 -m pytest --lf tests/test_a.py",
                                 "python3 -m pytest tests/test_a.py tests/test_b.py", "python3 -m pytest ../x.py", "python3 -m pip install x"])
def test_a_flag_that_changes_what_runs_or_another_module_is_still_refused(plan, cmd):
    steps, why = plan(cmd)
    assert not steps and why
