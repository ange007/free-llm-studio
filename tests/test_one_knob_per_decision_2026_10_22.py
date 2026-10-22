"""F13 of docs/research/2026-10-22-decisions-without-one-owner-audit.md, steps 1-3: a knob with two literals is two knobs.

 1. the step budget: `config.TASK_ITERATIONS` owns it; the panel's step ring (`now.STEP_BUDGET`), the splitter's "spent its budget" mark
    (`split.MAX_ITER_CALLS`, 90%) and the second ceiling (`config.SECOND_CEILING_CALLS`, twice it) follow it;
 2. the slot idle TTL: `slotenv.slot_limits()` owns it (registry, then rig.conf, then the constant), and `rig-apphost-gc` no longer reads rig.conf
    first and passes it in (24 h beat the registry's 2 h); the example in rig.conf.example shows the registry's own defaults;
 3. an EMPTY value is an unset one: `rigconf.first_set` is the rule; `rigconf.get`, `config._setting` and `slotenv.conf` agree on it.
"""
import os
import re

import conftest

import rigconf
import slotenv

REPO = conftest.REPO_ROOT
EXAMPLE = os.path.join(REPO, "devtools-stacks", "host-scripts", "rig.conf.example")
GC = os.path.join(REPO, "devtools-stacks", "app-host-scripts", "rig-apphost-gc")
TEST_ENV = os.path.join(REPO, "devtools-stacks", "app-host-scripts", "rig-test-env")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def test_the_step_budget_has_one_owner_and_the_rest_follow_it(monkeypatch):
    monkeypatch.setenv("TASK_ITERATIONS", "500")
    conftest._purge_rigcore()
    try:
        import rigcore.common.config as config
        import rigcore.panel.now as now
        import rigcore.split as split
        assert config.TASK_ITERATIONS == 500
        assert now.STEP_BUDGET == 500
        assert split.MAX_ITER_CALLS == 450
        assert config.SECOND_CEILING_CALLS == 1000
    finally:
        monkeypatch.delenv("TASK_ITERATIONS")
        conftest._purge_rigcore()


def test_the_defaults_are_unchanged_by_the_derivation(monkeypatch):
    monkeypatch.delenv("TASK_ITERATIONS", raising=False)
    monkeypatch.delenv("SECOND_CEILING_CALLS", raising=False)
    conftest._purge_rigcore()
    import rigcore.common.config as config
    import rigcore.panel.now as now
    import rigcore.split as split
    if config.TASK_ITERATIONS == 300:              # a rig.conf of this host may set it; the derivation is what is pinned, above
        assert (now.STEP_BUDGET, split.MAX_ITER_CALLS, config.SECOND_CEILING_CALLS) == (300, 270, 600)


def test_a_step_limit_is_not_a_literal_in_the_readers():
    for name in ("panel/now.py", "split.py"):
        source = _read(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", name))
        assert not re.search(r"^(STEP_BUDGET|MAX_ITER_CALLS)\s*=\s*\d+", source, re.M), name


def test_rig_apphost_gc_leaves_the_slot_limits_to_slotenv(monkeypatch):
    seen = []
    monkeypatch.setattr(slotenv, "gc", lambda **kwargs: seen.append(kwargs) or [])
    mod = conftest._load_module_from_path(GC, "rig_apphost_gc_one_knob", {})
    mod.gc_slots(dry_run=True)
    assert seen == [{"dry_run": True}], seen            # no ttl_hours, no max_gb: slotenv asks the registry first


def test_the_example_shows_the_registrys_slot_defaults():
    import rigcore.common.settings as settings
    example = _read(EXAMPLE)
    ttl = int(re.search(r"^#SLOT_IDLE_HOURS=(\d+)", example, re.M).group(1))
    cap = int(re.search(r"^#SLOTS_MAX_GB=(\d+)", example, re.M).group(1))
    assert (ttl, cap) == (settings.BY_KEY["tests.slot_ttl_hours"].default, settings.BY_KEY["tests.slots_max_gb"].default) == (slotenv.SLOT_TTL_HOURS, slotenv.SLOTS_MAX_GB)


def test_the_example_memory_default_is_rig_test_envs():
    example = _read(EXAMPLE)
    shown = re.search(r"^#RIG_TEST_MEMORY_MAX=(\S+)", example, re.M).group(1)
    assert shown == re.search(r'^DEFAULT_MEMORY_MAX = "([^"]+)"', _read(TEST_ENV), re.M).group(1)


def test_first_set_is_the_one_rule_for_an_empty_value():
    assert rigconf.first_set(None, "", "x", "y") == "x"
    assert rigconf.first_set("", None) == "" and rigconf.first_set() == ""
    assert rigconf.first_set("0") == "0"                # "0" is a value; only the empty string is unset


def test_rigconf_slotenv_and_config_agree_that_empty_is_unset(monkeypatch, tmp_path):
    conf = tmp_path / "rig.conf"
    conf.write_text("ONE_KNOB_A=\nONE_KNOB_B=from-file\n")
    monkeypatch.setattr(rigconf, "CONF", str(conf))
    for name in ("ONE_KNOB_A", "ONE_KNOB_B"):
        monkeypatch.setenv(name, "")
    assert rigconf.get("ONE_KNOB_A", "dflt") == "dflt"
    assert rigconf.get("ONE_KNOB_B", "dflt") == "from-file"
    import rigcore.common.config as config
    assert config._setting("ONE_KNOB_A", "dflt") == "dflt"
    assert config._setting("ONE_KNOB_B", "dflt") == "from-file"
    own = tmp_path / "slotenv.conf"
    own.write_text("SLOTENV_CACHE=\nSLOTENV_ROOT=/from/file\n")
    monkeypatch.setattr(slotenv, "CONF_PATH", str(own))
    monkeypatch.setenv("SLOTENV_ROOT", "")
    monkeypatch.setenv("SLOTENV_CACHE", "")
    assert slotenv.conf("SLOTENV_ROOT") == "/from/file"                     # an empty environment value no longer wins over the file
    assert slotenv.conf("SLOTENV_CACHE") == "/var/lib/rig-cache"            # an empty file value is unset too: the default
    monkeypatch.setenv("SLOTENV_ROOT", "/from/env")
    assert slotenv.conf("SLOTENV_ROOT") == "/from/env"
