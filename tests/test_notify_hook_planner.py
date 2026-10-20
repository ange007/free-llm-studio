"""W5 of docs/research/2026-10-18-core-as-a-dependency-design.md: the planner's one warning (`modelplan.stores.notify_warn`,
the door of every "model-plan refused / no free model for lane" notice) goes through `lib/notify.py` - the hook
`FREE_LLM_NOTIFY` names - and never through `/usr/local/bin/rig-notify` itself.
"""
import os

import conftest
import hookstub

STORES = os.path.join(conftest.REPO_ROOT, "core", "litellm", "modelplan", "stores.py")
TEXT = "model-plan: no free model for lane code: check the catalogue/probe."
EXPECTED = [["--quiet", "--source", "model-plan", "--severity", "warning", "--kind", "lane-short-code", "--category", "models", TEXT]]


def _warn(tmp_path):
    conftest.load_model_plan(tmp_path).notify_warn(TEXT, "lane-short-code")
    return EXPECTED


def test_the_warning_reaches_the_hook_with_severity_kind_and_the_planners_source(tmp_path, monkeypatch):
    hookstub.expect_hook(tmp_path, monkeypatch, lambda: _warn(tmp_path))


def test_with_no_hook_the_warning_is_recorded_locally_and_nothing_else_happens(tmp_path, monkeypatch):
    hookstub.expect_local(tmp_path, monkeypatch, lambda: _warn(tmp_path))


def test_the_planners_store_module_no_longer_names_the_rig_notify_path():
    with open(STORES, encoding="utf-8") as fh:
        assert "rig-notify" not in fh.read()


def test_a_planner_without_lib_notify_says_so_on_stderr_and_goes_on(tmp_path, monkeypatch, capsys):
    import sys
    module = conftest.load_model_plan(tmp_path)
    monkeypatch.setitem(sys.modules, "notify", None)             # `import notify` raises ImportError
    module.notify_warn(TEXT, "lane-short-code")
    assert "lib/notify.py is not installed" in capsys.readouterr().err
