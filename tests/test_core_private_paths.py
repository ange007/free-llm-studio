"""W7 of docs/research/2026-10-18-core-as-a-dependency-design.md: a core tool names no path that exists on this rig only.

`model-budget` reads the context-meter file from the setting FREE_LLM_CONTEXT_METER (environment, then hooks.env, then
`context-meter.tsv` in the gateway's etc dir); this rig's hooks.env carries the value it always had. `model-context-bench`
carried a `PROJECTS = "/mnt/mega"` that nothing read; it is gone. No host, no network."""
import importlib.machinery
import importlib.util
import os
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
RIG_METER = "/mnt/mega/free-llm-studio/measurements/context-meter.tsv"

if LITELLM not in sys.path:
    sys.path.insert(0, LITELLM)


def _load(name):
    path = conftest.gateway_file(name)
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_") + "_w7", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def budget(tmp_path, monkeypatch):
    etc = tmp_path / "etc"
    etc.mkdir()
    monkeypatch.setenv("FREE_LLM_ETC", str(etc))
    monkeypatch.delenv("FREE_LLM_CONTEXT_METER", raising=False)
    mod = _load("model-budget")
    mod.etc = etc
    return mod


def _meter(path, *sizes):
    rows = ["when\tx\ty\tcalls\tinput"] + ["t\t-\t-\t%d\t%d" % (3 + i, size) for i, size in enumerate(sizes)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def test_with_nothing_set_the_meter_is_in_the_etc_dir_and_a_missing_file_gives_the_built_in_size(budget):
    assert budget.meter_path() == os.path.join(str(budget.etc), "context-meter.tsv")
    assert budget.measured_input() == 21304
    assert budget.measured_input(default=5) == 5


def test_a_meter_file_in_the_default_place_is_read_and_its_last_sized_row_wins(budget):
    _meter(budget.etc / "context-meter.tsv", 11111, 22222)
    assert budget.measured_input() == 22222


def test_hooks_env_names_the_meter_file(budget, tmp_path):
    where = tmp_path / "elsewhere.tsv"
    _meter(where, 4242)
    (budget.etc / "hooks.env").write_text("FREE_LLM_CONTEXT_METER=%s\n" % where, encoding="utf-8")
    assert budget.meter_path() == str(where)
    assert budget.measured_input() == 4242


def test_the_environment_beats_hooks_env_and_an_empty_value_switches_the_meter_off(budget, tmp_path, monkeypatch):
    a, b = tmp_path / "a.tsv", tmp_path / "b.tsv"
    _meter(a, 1000)
    _meter(b, 2000)
    (budget.etc / "hooks.env").write_text("FREE_LLM_CONTEXT_METER=%s\n" % a, encoding="utf-8")
    monkeypatch.setenv("FREE_LLM_CONTEXT_METER", str(b))
    assert budget.measured_input() == 2000
    # core rule 11 (2026-10-23, `env.first_set`): an empty value is an unset one, so it falls through to hooks.env (it used to switch the meter off)
    monkeypatch.setenv("FREE_LLM_CONTEXT_METER", "")
    assert budget.measured_input() == 1000
    (budget.etc / "hooks.env").write_text("FREE_LLM_CONTEXT_METER=\n", encoding="utf-8")
    assert budget.measured_input() == 21304       # unset everywhere: the built-in size (to switch the meter off, name a file that does not exist)


def test_this_rigs_hooks_env_keeps_the_value_the_tool_used_to_hardcode():
    sys.path.insert(0, conftest.GATEWAY_LIB)
    import env
    with open(os.path.join(conftest.RIG_GATEWAY_DIR, "hooks.env"), encoding="utf-8") as fh:
        assert env.parse(fh.read())["FREE_LLM_CONTEXT_METER"] == RIG_METER


@pytest.mark.parametrize("tool", ["model-budget", "model-context-bench"])
def test_the_tool_names_no_path_that_exists_on_this_rig_only(tool):
    with open(conftest.gateway_file(tool), encoding="utf-8") as fh:
        text = fh.read()
    assert "/mnt/mega" not in text and "/opt/data/cloud/mega" not in text


def test_model_context_bench_no_longer_declares_a_projects_root_nothing_reads():
    with open(os.path.join(LITELLM, "model-context-bench"), encoding="utf-8") as fh:
        text = fh.read()
    assert "PROJECTS" not in text
