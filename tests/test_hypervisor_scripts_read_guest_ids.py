"""rig-setup-2026-10-05: the hypervisor scripts take their guest ids from the environment / rig.conf, this rig's ids being the default."""
import os
import re
import subprocess
import sys

import conftest

HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
SCRIPTS = ("rig-backup-notify", "rig-storage-guard", "rig-health-daily", "rig-notify-unit-failed", "rig-inventory", "rig-apphost-guard")


def _run(argv, conf_text, tmp_path, **env):
    conf = tmp_path / "rig.conf"
    conf.write_text(conf_text)
    full = dict(os.environ, RIG_CONF=str(conf), **env)
    for key in ("RIG_GATEWAY_CT", "RIG_DEVTOOLS_CT", "RIG_LOCAL_MODEL_CT", "RIG_APPHOST_VM"):
        if key not in env:
            full.pop(key, None)
    return subprocess.run(argv, capture_output=True, text=True, env=full, timeout=60).stdout


def test_this_rigs_ids_are_the_default(tmp_path):
    assert _run([sys.executable, os.path.join(HOST, "rigguests.py")], "", tmp_path).strip() == "104,109,110,105"


def test_rig_conf_names_the_guests(tmp_path):
    conf = "RIG_GATEWAY_CT=201\nRIG_DEVTOOLS_CT=202\nRIG_LOCAL_MODEL_CT=203\nRIG_APPHOST_VM=204\n"
    assert _run([sys.executable, os.path.join(HOST, "rigguests.py")], conf, tmp_path).strip() == "201,202,203,204"
    mod = conftest._load_module_from_path(os.path.join(HOST, "rig-backup-notify"), "rig_backup_notify_ids", {"RIG_CONF": str(tmp_path / "rig.conf")})
    assert mod.GATEWAY_CT == "201"


def test_the_environment_wins_over_rig_conf(tmp_path):
    out = _run([sys.executable, os.path.join(HOST, "rigguests.py"), "gateway"], "RIG_GATEWAY_CT=201\n", tmp_path, RIG_GATEWAY_CT="301")
    assert out.strip() == "301"


def test_no_script_types_a_guest_id_on_an_executable_line():
    literal = re.compile(r'"(104|105|109|110)"|pct exec 10[0-9]|=(104|109)\b')
    for name in SCRIPTS:
        with open(os.path.join(HOST, name), encoding="utf-8") as fh:
            code = [l for l in fh.read().split('"""')[0::2] for l in l.splitlines() if not l.lstrip().startswith("#")]
        assert not [l for l in code if literal.search(l)], name
