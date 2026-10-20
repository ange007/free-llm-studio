"""Which lane is this deployment row? `plan_gate.lane_of` answers (`code` for `code` and `code-fb3`); `model-plan` used to carry its own
answer at five places - four regexes and one `split("-fb")[0]`. They are `lane_of` now, and this pins both halves: the four that were the
same rule still give what they gave, and the fifth, which was not, gives the rule's answer.

The one that differed cut a row's name at the FIRST "-fb" anywhere in it, so a hand-written alias such as `code-fbx` counted as a link of
`code`, and a deny scoped to the lane `code` removed its deployment. A name is a link only with the suffix `-fb<digits>` at its end.
That is a behaviour change of the planner, stated here: such an alias is no lane of any policy and a lane-scoped deny leaves it alone.
"""
import copy
import json

import yaml

import conftest
from test_last_chance import _catalogue, _policy, _world, _written


def test_a_link_names_its_lane_and_a_hand_written_alias_with_fb_inside_it_names_itself(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    gate = module.plan_gate
    assert [gate.lane_of(name) for name in ("code", "code-fb3", "lead-fb12", "gpt-fbx", "a-fb1x", "x-fb2-fb3", None)] == [
        "code", "code", "lead", "gpt-fbx", "a-fb1x", "x-fb2", ""]
    cfg = {"model_list": [{"model_name": "code-fb3", "litellm_params": {"model": "openai/m1"}},
                          {"model_name": "lead", "litellm_params": {"model": "openai/m1"}},
                          {"model_name": "gpt-fbx", "litellm_params": {"model": "openai/m2"}},
                          {"model_name": "other", "litellm_params": {"model": "openai/m3"}}]}
    assert module.lanes_holding(cfg, {"openai/m1"}) == ["code", "lead"]
    assert module.lanes_holding(cfg, {"openai/m2"}) == ["gpt-fbx"]


def test_a_lane_scoped_deny_removes_the_denied_rows_of_that_lane_and_leaves_a_fb_alias_alone(tmp_path, monkeypatch, capsys):
    denied = "nvidia_nim/nvidia/free-c"

    def row(name):
        return {"model_name": name, "litellm_params": {"model": denied, "api_key": "os.environ/NVIDIA_NIM_API_KEY"}}
    cfg = {"model_list": [row("code"), row("code-fb1"), row("code-fbx"), row("snippet")], "router_settings": {"fallbacks": []}}
    pol = _policy(deny={"free-c": {"tiers": ["code"]}})
    module, _run = _world(tmp_path, monkeypatch, capsys, _catalogue(), pol, config=cfg)
    assert module.main() == 0, capsys.readouterr().out
    written = _written(module)
    names = {e["model_name"]: e["litellm_params"]["model"] for e in written["model_list"]}
    assert "code-fbx" in names and names["code-fbx"] == denied, "an alias that only has `-fb` inside its name is not a link of `code`"
    assert "snippet" in names, "a row of no lane of the deny stays"
    assert all(model != denied for name, model in names.items() if name == "code" or name.startswith("code-fb") and name[7:].isdigit()), names
    assert json.dumps(copy.deepcopy(written["router_settings"])) and yaml.safe_dump(written)
