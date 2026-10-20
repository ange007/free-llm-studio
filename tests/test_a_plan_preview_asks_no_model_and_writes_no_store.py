"""rig-model-2026-10-12-a-plan-preview-writes-and-probes.

`model-plan --apply` without `--write` is a preview: it builds config.yaml.proposed and shows the difference. It used to ask
every model whose tool calling was only inherited (one request each, against the provider's daily quota) because
`asking` was true for any `--apply`, and it persisted the local runtime's refusal verdicts. Only `--verify` (which `--write`
turns on) asks, and only `--write` persists.
"""
import json

from test_capability_carry import _lc_catalogue, _lc_model, _lc_policy
from test_last_chance import _world


def _catalogue():
    catalogue = dict(_lc_catalogue())
    catalogue["nim"] = list(catalogue["nim"]) + [_lc_model("nim", "nvidia/inherited-one", quality=99, tool_call=None,
                                                          tools_inherited_from="elsewhere")]
    return catalogue


def test_a_preview_asks_nobody(tmp_path, monkeypatch, capsys):
    module, _run = _world(tmp_path, monkeypatch, capsys, _catalogue(), _lc_policy(enabled=["nim"], default_lanes=False),
                          argv=("--apply",))
    asked = []
    monkeypatch.setattr(module.capability_carry, "ask_live", lambda *a, **k: asked.append(a) or (True, ""))
    assert module.main() == 0, capsys.readouterr().out
    assert asked == [], "a preview spends no provider quota"


def test_a_verifying_run_still_asks(tmp_path, monkeypatch, capsys):
    module, _run = _world(tmp_path, monkeypatch, capsys, _catalogue(), _lc_policy(enabled=["nim"], default_lanes=False),
                          argv=("--apply", "--verify"))
    asked = []
    monkeypatch.setattr(module.capability_carry, "ask_live", lambda *a, **k: asked.append(a) or (True, ""))
    module.main()
    assert asked, "--verify is the explicit ask"
