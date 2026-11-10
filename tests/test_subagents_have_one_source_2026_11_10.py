"""rig-core-2026-10-07-every-flow-has-one-builder, step 7 (operator's decision under the owner's rule "everything on a host is installed from the
repo"): the sub-agent definitions have ONE repo directory, `devtools-stacks/oh-subagents/`. A ship installs it to the live `/root/oh-subagents`
(rig-ship, then oh-hooks-apply renders the canvas's agents); `stacks-backup` no longer copies the live directory back into the repo, and
`oh-provision` lays the same source. Live and repo were md5-equal on all ten files before the direction was switched (2026-11-10)."""
import os

import conftest

DS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")


def _read(rel):
    with open(os.path.join(DS, rel), encoding="utf-8") as handle:
        return handle.read()


def test_one_directory_of_sub_agents():
    assert os.path.isdir(os.path.join(DS, "oh-subagents"))
    assert not os.path.exists(os.path.join(DS, "openhands", "oh-subagents")), "the twin the backup wrote back is gone"


def test_the_backup_never_writes_the_live_sub_agents_into_the_repo():
    lines = [l for l in _read("host-scripts/stacks-backup").splitlines() if not l.lstrip().startswith("#")]
    assert not any("/root/oh-subagents" in l and "cp " in l for l in lines)


def test_provisioning_lays_the_repo_source():
    text = _read("host-scripts/oh-provision")
    assert '"$MIRROR/oh-subagents" /root/oh-subagents' in text and "openhands/oh-subagents" not in text
