"""a-model-capacity-entry-may-be-a-mapping.

2026-09-29: `model_capacity.kimi-k3` became `{value: 16, providers: [opencode-go]}` (a25edbf), and
model-usage-json died with TypeError float / dict. usage.json stayed frozen for 2 h 20 min, and so did
every dispatch. model_cap_for() is nested inside allowances(), so this test lifts it out of the source
and runs it against both shapes.
"""
import ast
import os
import textwrap

import conftest

SRC = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-usage-json")


def _model_cap_for(model_caps):
    text = open(SRC, encoding="utf-8").read()
    fn = next(n for n in ast.walk(ast.parse(text))
              if isinstance(n, ast.FunctionDef) and n.name == "model_cap_for")
    scope = {"model_caps": model_caps}
    exec(textwrap.dedent(ast.get_source_segment(text, fn)), scope)
    return scope["model_cap_for"]


CAPS = {"kimi-k3": {"value": 16, "providers": ["opencode-go"]}, "qwen3.8-max": 27, "gemini": 1500}


def test_a_mapping_entry_caps_only_its_named_provider():
    f = _model_cap_for(CAPS)
    assert f("kimi-k3", "opencode-go") == ("kimi-k3", 16)
    assert f("moonshotai/kimi-k3", "nim") == (None, None)


def test_a_plain_number_behaves_as_before():
    f = _model_cap_for(CAPS)
    assert f("qwen3.8-max", "opencode-go") == ("qwen3.8-max", 27)
    assert f("gemini/gemini-3.5-flash", "google") == ("gemini", 1500)
    assert f("unknown-model", "x") == (None, None)


def test_a_mapping_without_providers_applies_to_everyone():
    f = _model_cap_for({"m": {"value": 5}})
    assert f("m-large", "any") == ("m", 5)
