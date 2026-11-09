"""W6 of docs/research/2026-10-18-core-as-a-dependency-design.md: a core unit does not say who to tell when it fails.

The five core-bound units lose `OnFailure=rig-notify@%n.service` and gain `EnvironmentFile=-/etc/litellm/hooks.env`;
this rig adds the OnFailure back as a drop-in `<unit>.service.d/10-rig-onfailure.conf`, shipped by rig-ship (which also
has to create the drop-in directory and reload systemd). No host: rig-ship is loaded by path and only its pure parts run."""
import importlib.machinery
import importlib.util
import os

import pytest

import conftest

DS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")      # the rig's own: the drop-ins
CORE = os.path.join(conftest.REPO_ROOT, "core")                 # the pinned core: the units
UNITS = {
    "last-chance-scrub": "litellm/last-chance-scrub.service",
    "litellm-memory-watch": "litellm/litellm-memory-watch.service",
    "litellm-reload-recheck": "litellm/litellm-reload-recheck.service",
    "quota-replan": "litellm/quota-replan.service",
    "litellm-engine-watch": "systemd/litellm-engine-watch.service",
}
SD = "/etc/systemd/system"


def _ship():
    loader = importlib.machinery.SourceFileLoader("rig_ship_w6", os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _text(*parts, root=DS):
    with open(os.path.join(root, *parts), encoding="utf-8") as fh:
        return fh.read()


def _dropin(unit):
    return os.path.join("systemd", "rig-dropins", unit + ".service.d", "10-rig-onfailure.conf")


@pytest.mark.parametrize("unit", sorted(UNITS))
def test_the_core_unit_names_no_hook_and_reads_hooks_env(unit):
    text = _text(*UNITS[unit].split("/"), root=CORE)
    assert "OnFailure" not in text and "rig-notify" not in text
    lines = [line.strip() for line in text.splitlines()]
    assert lines.count("EnvironmentFile=-/etc/litellm/hooks.env") == 1
    assert lines.index("[Service]") < lines.index("EnvironmentFile=-/etc/litellm/hooks.env")


def test_a_unit_with_its_own_environment_file_still_lets_that_one_win():
    # systemd applies EnvironmentFile= in order, the later one overriding: the unit's own file comes last.
    for unit, own in (("litellm-memory-watch", "/etc/default/litellm-memory-watch"),
                      ("litellm-engine-watch", "/etc/default/litellm-engine-watch")):
        lines = [l.strip() for l in _text(*UNITS[unit].split("/"), root=CORE).splitlines()]
        assert lines.index("EnvironmentFile=-/etc/litellm/hooks.env") < lines.index("EnvironmentFile=-" + own)


@pytest.mark.parametrize("unit", sorted(UNITS))
def test_the_rig_dropin_restores_exactly_the_hook_the_unit_had(unit):
    assert _text(*_dropin(unit).split(os.sep)) == "[Unit]\nOnFailure=rig-notify@%n.service\n"


@pytest.mark.parametrize("unit", sorted(UNITS))
def test_rig_ship_places_the_dropin_beside_the_unit_on_104(unit):
    rs = _ship()
    res = rs.resolve("devtools-stacks/" + _dropin(unit).replace(os.sep, "/"))
    assert res.kind == "files" and not res.installers
    assert [(t.host, t.live, t.role) for t in res.targets] == [
        ("104", "%s/%s.service.d/10-rig-onfailure.conf" % (SD, unit), "write")]
    unit_res = rs.resolve("devtools-stacks/" + UNITS[unit])           # the unit itself still goes to 104
    assert [(t.host, t.live) for t in unit_res.targets if t.host == "104"] == [
        ("104", "%s/%s.service" % (SD, unit))]


def test_a_dropin_alone_makes_rig_ship_reload_systemd_and_a_plain_file_does_not():
    rs = _ship()
    acts = rs.post_actions([("104", SD + "/quota-replan.service.d/10-rig-onfailure.conf", True)], set())
    assert acts["reload"] == ["104"]
    assert rs.post_actions([("104", "/etc/litellm/hooks.env", False)], set())["reload"] == []
    assert rs.post_actions([("104", SD + "/a/b.d/c.conf", False)], set())["reload"] == []     # only one level deep


def test_rig_ship_creates_the_dropin_directory_but_no_other_missing_directory():
    script = _ship().script_write("0123456789ab", [("x", SD + "/quota-replan.service.d/10-rig-onfailure.conf", "0644")])
    assert "/etc/systemd/system/*.d/*.conf|/root/.openhands-canvas/skills/*|/usr/local/lib/sk-toolchains/*|/usr/local/lib/rig-sync/*|/usr/local/lib/rig-update/pins/*|/usr/local/lib/rig-lint/*|/opt/stacks/opencode/*) mkdir -p" in script   # and a new room skill's folder (2026-10-23), the sync data, the release pins, the rig's default linters (2026-10-31)
    assert 'echo "NODIR $dst"' in script          # a missing /usr/local/bin is still an error, not a mkdir -p
    assert script.index("NODIR") > script.index("mkdir -p")
