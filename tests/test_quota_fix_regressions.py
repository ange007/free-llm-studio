"""Two regressions of the quota-one-state install, measured on LXC 104 on 2026-10-05 (rig/quota-one-state-fix-gateway.py).

1. `last-chance` came out empty: the live providers.yaml held the panel's remembered OFF entry `github_copilot: false` in its
   `last_chance:` block, the install script took "the key is there" for "a member", and the planner reads false as off.
2. The room lanes `reasoning`, `code`, `review` took ModelScope models nobody had shown to call tools: with the spent free band out
   of the pool the chains had room, and a model with no claim, no measurement and no confirming probe was taken as the filler.
"""
import importlib.util
import os

import pytest
import yaml

import conftest
from test_lane_membership import counted_row, outside, pol, run, copilot_rows            # noqa: F401
from test_last_chance import _catalogue, _model, _rows                                    # noqa: F401

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-fix-gateway.py")
FIRST = os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-gateway.py")
TO = "TO_MD5_TO_FILL"
TO_PANEL = "TO_MD5_TO_FILL"

# the tail of the live file: the panel wrote its switched-off entries under the last key of the file
LIVE_TAIL = """paid:
  openrouter: false
  github_copilot: false   # via the panel 2026-10-04
  modelscope: false   # via the panel 2026-10-05
lead:
  github_copilot: 1
# Providers whose money is spent only by the worker ladder's last rung: the lane `last-chance`,
# tried in this order (1 first), and the provider appears in no other lane. Written from the
# panel next to the switch that made it necessary.
last_chance:

  sambanova: false   # via the panel 2026-10-05
  github_copilot: false   # via the panel 2026-10-04
  modelscope: false   # via the panel 2026-10-05
"""


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source_fix_gateway():
    """The files the gateway fix script installs: as of the commit that last changed it (conftest.install_source)."""
    fix = _load(SCRIPT, "t_fix_source")
    return conftest.install_source("rig/quota-one-state-fix-gateway.py", [row[0] for row in fix.FILES], TO)


def _source_fix_panel():
    """The files the panel fix script installs: as of the commit that last changed it (conftest.install_source)."""
    fix = _load(os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-fix-panel.py"), "t_fix_panel_source")
    return conftest.install_source("rig/quota-one-state-fix-panel.py", [row[0] for row in fix.FILES], TO_PANEL)


# ----------------------------------------------------------------------------- 1. last-chance keeps a scarce member as its last link

def test_last_chance_keeps_a_scarce_member_as_its_last_link_beside_the_panels_off_entries(tmp_path, monkeypatch, capsys):
    policy = pol(enabled=["nim", "groq", "github_copilot"], last_chance={"sambanova": False, "groq": 1, "github_copilot": 2,
                                                                         "modelscope": False})
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "member", policy, rows={"github_copilot": counted_row()})
    queue = [m for _n, m in _rows(cfg, "last-chance")]
    assert queue and queue[-1].startswith("github_copilot/"), queue
    assert [m.split("/")[0] for m in queue] == ["groq", "groq", "github_copilot", "github_copilot"], queue
    assert not any("github_copilot" in m for _n, m in outside(cfg))


def test_an_off_entry_is_what_empties_the_lane_and_the_fix_turns_it_on():
    fix = _load(SCRIPT, "t_fix")
    top = yaml.safe_load(LIVE_TAIL)
    assert top["last_chance"]["github_copilot"] is False and not fix._on(top["last_chance"])
    text, notes = fix.patch_policy(LIVE_TAIL)
    result = yaml.safe_load(text)
    assert fix._on(result["last_chance"]) and fix._on(result["lead"]) and result["last_chance"]["sambanova"] is False
    assert result["paid"]["github_copilot"] is False, "the paid switch of the same name is not touched"
    assert text.count("github_copilot:") == 3, text                      # paid, lead, last_chance: nothing twice
    assert notes == ["last_chance: github_copilot switched on"]
    assert fix.patch_policy(text) == (text, []), "idempotent"


def test_a_missing_entry_is_added_and_an_empty_key_gets_one():
    fix = _load(SCRIPT, "t_fix2")
    text, _notes = fix.patch_policy("paid: {}\nlead:\n  github_copilot: 1\nlast_chance:\n")
    assert yaml.safe_load(text)["last_chance"]["github_copilot"] == 1
    text, _notes = fix.patch_policy("paid: {}\nlast_chance:\n  groq: 1\n")
    assert fix._on(yaml.safe_load(text)["lead"]) and yaml.safe_load(text)["last_chance"]["groq"] == 1


def test_the_first_install_script_no_longer_leaves_the_off_entry_either():
    first = _load(FIRST, "t_first")
    assert not first._member({"github_copilot": False}) and first._member({"github_copilot": 1})
    text, _notes = first.patch_policy(LIVE_TAIL.replace("paid:\n", "paid:\n" + first.OPENCODE_OLD, 1))
    assert first._member(yaml.safe_load(text)["last_chance"])


def test_the_fix_installs_the_planner_once_and_a_second_run_says_so(tmp_path, capsys):
    fix = _load(SCRIPT, "t_fix3")
    root = tmp_path / "live"
    for live, body in (("/usr/local/bin/model-plan", b"#!/usr/bin/env python3\nprint('old')\n"),
                       (fix.POLICY, LIVE_TAIL.encode())):
        os.makedirs(str(root) + os.path.dirname(live), exist_ok=True)
        open(str(root) + live, "wb").write(body)
    old = fix.md5_bytes(b"#!/usr/bin/env python3\nprint('old')\n")
    plan_entry = [f for f in fix.FILES if f[1].endswith("model-plan")][0]
    fix.FILES = [(plan_entry[0], plan_entry[1], (old,))]
    src = tmp_path / "src"
    os.makedirs(str(src / "devtools-stacks" / "litellm"))
    open(str(src / "devtools-stacks" / "litellm" / "model-plan"), "wb").write(b"#!/usr/bin/env python3\nprint('new')\n")
    argv = ["--root", str(root), "--source-dir", str(src)]
    assert fix.main(argv + ["--apply"]) == 0
    assert b"new" in open(str(root) + "/usr/local/bin/model-plan", "rb").read()
    assert os.path.exists(str(root) + "/usr/local/bin/model-plan.bak-quota-fix")
    capsys.readouterr()
    assert fix.main(argv) == 0 and "already installed" in capsys.readouterr().out
    assert fix.main(["--root", str(root), "--rollback", "--apply"]) in (0, None)
    assert b"old" in open(str(root) + "/usr/local/bin/model-plan", "rb").read()
    assert yaml.safe_load(open(str(root) + fix.POLICY).read())["last_chance"]["github_copilot"] is False


def test_the_fix_refuses_a_planner_it_was_not_written_against(tmp_path):
    fix = _load(SCRIPT, "t_fix4")
    fix.FILES = [f for f in fix.FILES if f[1].endswith("model-plan")]
    root = tmp_path / "live"
    os.makedirs(str(root) + "/usr/local/bin")
    os.makedirs(str(root) + "/etc/litellm")
    open(str(root) + "/usr/local/bin/model-plan", "wb").write(b"#!/usr/bin/env python3\n# edited by hand\n")
    open(str(root) + fix.POLICY, "wb").write(LIVE_TAIL.encode())
    before = open(str(root) + fix.POLICY, "rb").read()
    with pytest.raises(SystemExit) as stopped:
        fix.main(["--root", str(root), "--source-dir", _source_fix_gateway(), "--apply"])
    assert "nothing written" in str(stopped.value)
    assert open(str(root) + fix.POLICY, "rb").read() == before


# ----------------------------------------------------------------------------- 2. an unconfirmed model never enters a room lane

def _unknown(provider, id_, quality, **extra):
    return _model(provider, id_, quality=quality, tool_call=None, **extra)


def test_a_model_nobody_showed_to_call_tools_never_enters_a_room_lane_of_a_provider_settled_model_by_model(
        tmp_path, monkeypatch, capsys):
    catalogue = {"nim": [_model("nim", "nvidia/free-a", quality=60)],
                 "modelscope": [_model("modelscope", "Qwen/Qwen3.8-27B", quality=90, tools_inherited_from="groq"),
                                _unknown("modelscope", "Qwen-Ambassador/Qwen3.7-Max", 95),
                                _unknown("modelscope", "MiniMax/MiniMax-M3", 94)]}
    policy = pol(enabled=["nim", "modelscope"], free_providers=["nim", "modelscope"], lead={}, last_chance={})
    module, cfg, out = run(tmp_path, monkeypatch, capsys, "unshown", policy, catalogue=catalogue, rows={})
    for lane in ("code", "plan"):
        models = [m for _n, m in _rows(cfg, lane)]
        assert models, lane
        assert not any("Qwen3.7-Max" in m or "MiniMax-M3" in m or "Qwen3.8-27B" in m for m in models), (lane, models)
    assert "modelscope" in module.PROBE_REGIME


def test_the_rule_is_for_lanes_that_need_tool_calls_and_for_providers_settled_model_by_model(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    tier = {"want": "quality", "request_tokens": 70000, "min_quality": 50}
    pol_ = {"tiers": {"code": tier}, "min_context": 25000}
    row = _unknown("modelscope", "Qwen-Ambassador/Qwen3.7-Max", 95)
    module.PROBE_REGIME.clear()
    module.PROBE_REGIME.add("modelscope")
    assert module.eligible(dict(row), tier, pol_, "code") is False
    shown = dict(row)
    assert module.eligible(shown, tier, pol_, "code") is False and "not shown" in shown["denied_reason"]
    assert "not shown" not in (_denied(module, dict(row, _tools_confirmed=True), tier, pol_) or ""), "a confirming probe shows it"
    assert "not shown" not in (_denied(module, dict(row, tool_call=True), tier, pol_) or ""), "the provider's own claim shows it"
    assert "not shown" not in (_denied(module, dict(row), tier, pol_, "arbiter") or ""), "a one-completion lane needs no tool call"
    other = _unknown("somewhere-else", "x/y", 95)
    assert "not shown" not in (_denied(module, other, tier, pol_) or ""), "a provider not settled model by model is as before"


def _denied(module, item, tier, pol_, lane="code"):
    module.eligible(item, tier, pol_, lane)
    return item.get("denied_reason")


# ----------------------------------------------------------------------------- the panel half of the fix

def test_the_panel_fix_installs_the_page_once_and_refuses_a_drifted_one(tmp_path, capsys):
    fix = _load(os.path.join(conftest.REPO_ROOT, "rig", "quota-one-state-fix-panel.py"), "t_fix_panel")
    repo, live, _accepted = fix.FILES[0]
    root = tmp_path / "live"
    os.makedirs(os.path.dirname(str(root) + live))
    open(str(root) + live, "wb").write(b"<html>old</html>")
    fix.FILES = [(repo, live, (fix.md5_bytes(b"<html>old</html>"),))]
    page = open(os.path.join(conftest.REPO_ROOT, *repo.split("/")), "rb").read()
    assert b"laneRow" in page and b"lcHintQuota" not in page, "the lane setting replaced the last-chance switch and its saves-what hints"
    argv = ["--root", str(root), "--source-dir", conftest.REPO_ROOT]
    assert fix.main(argv + ["--apply"]) == 0
    assert open(str(root) + live, "rb").read() == page
    capsys.readouterr()
    assert fix.main(argv) == 0 and "already installed" in capsys.readouterr().out
    open(str(root) + live, "wb").write(b"<html>edited by hand</html>")
    with pytest.raises(SystemExit):
        fix.main(argv + ["--apply"])
    assert open(str(root) + live, "rb").read() == b"<html>edited by hand</html>"
