"""Every name in hooks-dispatch.py's own ORDER must be provisioned onto a fresh rig, or that guard is
silently absent there (oh-provision's own comment, rig-canvas-2026-09-23): deny-db-reset and
skill-on-tool were both live on 109 since August but missing from oh-provision's install list until
2026-09-23. Measured again 2026-09-29 while adding deny-canonical-tree-writes.py: deny-npm-install.py
and obs-cap-guard.py were the SAME gap a second time - both in ORDER, neither one in oh-provision's
case pattern. This is the regression test that would have caught either gap - it reads the two real
files (no re-implementation) and asserts one is a subset of the other, so a hook added to one and not
the other fails here instead of on the next from-scratch provision.
"""
import os
import re

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS_DISPATCH = os.path.join(REPO_ROOT, "devtools-stacks", "canvas-workspace", "hooks-dispatch.py")
OH_PROVISION = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "oh-provision")


def _order_names():
    text = open(HOOKS_DISPATCH, encoding="utf-8").read()
    m = re.search(r"ORDER\s*=\s*\(([^)]*)\)", text, re.DOTALL)
    assert m, "hooks-dispatch.py's own ORDER tuple was not found - has its shape changed?"
    return set(re.findall(r'"([^"]+)"', m.group(1)))


def _provisioned_names():
    text = open(OH_PROVISION, encoding="utf-8").read()
    # The `case "$base" in ... ) act "$base" install -D ... /root/.openhands-canvas/hooks/"$base" ;;`
    # pattern - the one clause that installs into the hooks directory hooks-dispatch.py loads from.
    m = re.search(r'case "\$base" in\s*\n(.*?)/root/\.openhands-canvas/hooks/', text, re.DOTALL)
    assert m, "oh-provision's hooks-directory install clause was not found - has its shape changed?"
    names = re.findall(r"([\w.-]+\.py)", m.group(1))
    return {n[:-3] for n in names}                              # strip ".py" to match ORDER's bare names


def test_every_hooks_dispatch_guard_is_provisioned():
    order = _order_names()
    provisioned = _provisioned_names()
    missing = order - provisioned
    assert not missing, (
        "%s in hooks-dispatch.py's ORDER but not in oh-provision's install list - "
        "a fresh rig would silently run without them (rig-canvas-2026-09-23, repeated "
        "2026-09-29)" % sorted(missing))
