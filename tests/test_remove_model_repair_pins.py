"""Tier 1: rig/remove-model-repair-pins-2026-10-07.py takes what model-repair pinned out of the policy and nothing else."""
import importlib.util
import os
import sys

import yaml

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "remove-model-repair-pins-2026-10-07.py")

BLOCK = ("\n  # Pin written by model-repair on 2026-10-07: the tier answered neither before nor after a re-plan,\n"
         "  # while `%s` passed the same tool-call probe. It is lifted as soon as the model it replaced\n"
         "  # answers again - `until` is only the ceiling, so a substitution cannot become the layout by\n"
         "  # being forgotten.\n")
POLICY = (
    "# the owner's header comment\n"
    "enabled:\n- one\n"
    "tiers:\n  plan:\n    want: 3  # trailing comment kept\n"
    "pin_head:\n"
    + BLOCK % "alpha" + "  plan:\n    model: alpha\n    until: '2026-10-08'\n"
    + BLOCK % "beta" + "  code:\n    model: beta\n    until: '2026-10-08'\n"
    + BLOCK % "gamma"                                    # an orphan: its entry was lifted by hand
    + "  # the owner's own note, directly under the oldest block\n"
    + "  # keeps its second line\n"
    + "  review:\n    model: mine\n"                     # the owner's pin, no model-repair comment
    + "deny:\n  x: {reason: kept}\n")


def _module():
    spec = importlib.util.spec_from_file_location("t_remove_pins", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pins_and_blocks_go_the_owners_pin_and_comments_stay():
    module = _module()
    new, removed, dropped = module.remove_pins(POLICY)
    assert sorted(removed) == ["code", "plan"]
    assert dropped == 12
    assert "model-repair" not in new
    assert "the owner's own note" in new and "keeps its second line" in new
    assert "# the owner's header comment" in new and "# trailing comment kept" in new
    parsed = yaml.safe_load(new)
    assert parsed["pin_head"] == {"review": {"model": "mine"}}
    assert parsed["deny"] == {"x": {"reason": "kept"}} and parsed["tiers"]["plan"]["want"] == 3
    assert module.check(POLICY, new, removed) == ""
    # Idempotent: a second pass finds nothing.
    again, removed2, dropped2 = module.remove_pins(new)
    assert (again, removed2, dropped2) == (new, [], 0)


def test_an_emptied_pin_head_is_an_empty_mapping_not_null():
    module = _module()
    only = "pin_head:\n" + BLOCK % "alpha" + "  plan:\n    model: alpha\nnext: 1\n"
    new, removed, _dropped = module.remove_pins(only)
    assert removed == ["plan"]
    assert yaml.safe_load(new) == {"pin_head": {}, "next": 1}


def test_dry_run_writes_nothing_and_apply_writes_a_valid_policy_with_backups(tmp_path, capsys):
    module = _module()
    path = tmp_path / "providers.yaml"
    path.write_text(POLICY, encoding="utf-8")
    argv = sys.argv
    try:
        sys.argv = ["x", "--policy", str(path)]
        assert module.main() == 0
        assert path.read_text(encoding="utf-8") == POLICY
        assert "would remove: 2 pin entries (plan, code) and 12 comment line(s)" in capsys.readouterr().out
        sys.argv = ["x", "--policy", str(path), "--apply"]
        assert module.main() == 0
    finally:
        sys.argv = argv
    written = path.read_text(encoding="utf-8")
    assert "model-repair" not in written and yaml.safe_load(written)["pin_head"] == {"review": {"model": "mine"}}
    backups = [name for name in os.listdir(tmp_path) if name.startswith("providers.yaml.bak")]
    assert len(backups) >= 2
    sys.argv = ["x", "--policy", str(path)]
    try:
        assert module.main() == 0
    finally:
        sys.argv = argv
    assert "nothing to remove" in capsys.readouterr().out
