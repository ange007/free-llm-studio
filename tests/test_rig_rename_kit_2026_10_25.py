"""rig/rig-rename-kit: phase B of the rename window as a script (task rig-repo-2026-10-23 step 1; design 2026-10-25 project sources and
sync, 8.3 phase B). Each host's part runs on a scratch tree (`--prefix`) with every command answered from a file (`--run`).

A move refuses a rig that rig-layout has not quiesced and a MEGAcmd server running outside its unit; a dry run changes nothing; `move
--apply` then `rollback --apply` gives back the exact tree (renames, re-pointed links, restored files); the journal never holds a file's
text (a canvas settings file holds a key); a resumed move has nothing left to do. `repo` renames the live literals and keeps history as
written. Once the window has run (rigconf's default is the new name), no old literal is left outside history and the alias list.
"""
import glob
import json
import os
import re
import subprocess

import pytest

import conftest
import rigconf

KIT = os.path.join(conftest.REPO_ROOT, "rig", "rig-rename-kit")
ROOT = "/opt/data/projects"
HV_OK = json.dumps({"quiesced": True, "timers_unmasked": [], "mount_masked": True, "guest": "stopped"})
QUIESCED = {"systemctl is-active mega-cmd.service": [3, "inactive"], "systemctl show -p MainPID --value mega-cmd.service": [0, "0"],
            "pgrep -x mega-cmd-server": [1, ""], "systemctl is-enabled mega-cmd.service": [0, "masked"], "pct status 109": [0, "status: stopped"]}


_real_isdir = os.path.isdir
_real_glob = glob.glob


def _kit():
    return conftest._load_module_from_path(KIT, "rig_rename_kit", {})


def _write(root, rel, text):
    path = os.path.join(str(root), rel.lstrip("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _link(root, rel, target):
    path = os.path.join(str(root), rel.lstrip("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(target, path)


def _read(root, rel):
    with open(os.path.join(str(root), rel.lstrip("/")), encoding="utf-8") as fh:
        return fh.read()


def _snapshot(root, skip="/var/lib/rig-layout"):
    """Every directory, file (contents, mode) and symlink (its target, never followed) under the scratch root; the journal left out."""
    out, base = {}, str(root)
    for here, dirs, files in os.walk(base):
        rel = here[len(base):] or "/"
        if rel.startswith(skip):
            dirs[:] = []
            continue
        out[rel + "/"] = "dir"
        for name in dirs + files:
            path, key = os.path.join(here, name), os.path.join(rel, name)
            if os.path.islink(path):
                out[key] = ("link", os.readlink(path))
            elif os.path.isfile(path):
                with open(path, "rb") as fh:
                    out[key] = (oct(os.stat(path).st_mode & 0o7777), fh.read())
    return out


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    for name in ("APP_HOST_PROJECTS_ROOT", "SK_CANON", "CANON_ROOT", "PROJECTS_ROOT", "ROOM_AUDIT_PROJECTS", "PROJECTS_MOUNT", "KIT_DIR",
                 "SHARED_ROOTS", "CANVAS_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)

    def make(name, answers):
        root = tmp_path / name
        os.makedirs(os.path.join(str(root), "var", "lib"))
        monkeypatch.setattr(rigconf, "CONF", str(root / "etc" / "rig.conf"))
        path = tmp_path / ("%s.json" % name)
        path.write_text(json.dumps(answers))
        return root, str(path)
    return make


def _run(mod, root, answers, role, verb, *flags):
    return mod.host_main([role, verb, "--prefix", str(root), "--run", answers] + list(flags))


def _quiesce(mod, root, answers, role):
    lay = mod.layout()
    assert lay.host_main([role, "quiesce", "--apply", "--prefix", str(root), "--run", answers]) == 0


def _app_tree(root):
    kit = ROOT + "/free-llm"
    _write(root, "/etc/rig.conf", "APP_HOST_PROJECTS_ROOT=%s\n" % ROOT)
    _write(root, kit + "/.git/config", '[remote "origin"]\n\turl = /srv/git/free-rig.git\n')
    _write(root, kit + "/.git/worktrees/wt1/gitdir", kit + "/.claude/worktrees/wt1/.git\n")
    _write(root, kit + "/rig/AGENTS.md", "# agents\n")
    _write(root, ROOT + "/free-llm-core/README.md", "core\n")
    _write(root, ROOT + "/kontrl/app.php", "<?php\n")
    _link(root, ROOT + "/AGENTS.md", "free-llm/rig/AGENTS.md")
    _link(root, ROOT + "/PLAN-MASTER.md", "free-llm/rig/PLAN-MASTER.md")                       # dangling already
    _link(root, ROOT + "/kontrl-link", "kontrl")
    _write(root, ROOT + "/.worktrees/abc/kontrl/.git", "gitdir: %s/kontrl/.git/worktrees/x\n" % ROOT)
    _write(root, ROOT + "/.worktrees/def/free-llm/.git", "gitdir: /opt/data/cloud/mega/Domains/free-llm/.git/worktrees/def\n")
    _write(root, "/srv/git/free-rig.git/HEAD", "ref: refs/heads/main\n")
    _write(root, "/srv/git/free-llm.git/HEAD", "ref: refs/heads/main\n")                      # the core's mirror: not this repository
    _write(root, "/root/.ssh/authorized_keys", 'command="git-upload-archive /srv/git/free-rig.git",no-pty ssh-ed25519 AAAAone serv1\n'
                                               "ssh-ed25519 AAAAtwo operator\n")
    _write(root, "/etc/rig-notify.conf", "METER=%s/free-llm/measurements/m.tsv\nCORE=%s/free-llm-core\n" % (ROOT, ROOT))
    _write(root, "/opt/stacks/kontrl/docker-compose.yml", "    - %s/free-llm/devtools-stacks/x:/x:ro\n    - %s/kontrl:/app\n" % (ROOT, ROOT))
    _write(root, "/root/.gitconfig", "[safe]\n\tdirectory = %s/free-llm\n" % ROOT)
    _write(root, "/usr/local/bin/sk-backup-copies", "#!/bin/bash\nDEST=/opt/data/cloud/mega/Domains/free-llm/devtools-stacks/app-host-scripts\n")
    os.chmod(os.path.join(str(root), "usr/local/bin/sk-backup-copies"), 0o755)


def test_a_move_refuses_an_unquiesced_rig_and_a_stray_megacmd_and_a_dry_run_changes_nothing(scratch):
    root, answers = scratch("app", QUIESCED)
    _app_tree(root)
    mod = _kit()
    before = _snapshot(root)
    with pytest.raises(SystemExit, match="not quiesced"):
        _run(mod, root, answers, "app", "move", "--apply", "--hv", HV_OK)
    assert _run(mod, root, answers, "app", "move") == 0
    assert _snapshot(root) == before
    stray = dict(QUIESCED, **{"pgrep -x mega-cmd-server": [0, "4242\n77"], "systemctl show -p MainPID --value mega-cmd.service": [0, "77"]})
    root2, answers2 = scratch("app2", stray)
    _app_tree(root2)
    with pytest.raises(SystemExit, match="outside mega-cmd.service .pid 4242"):
        _run(mod, root2, answers2, "app", "move")
    assert _run(mod, root2, answers2, "app", "check") == 1, "check reads on and reports the stray server as a blocker"


def test_the_app_host_move_then_rollback_gives_the_same_tree_back(scratch, capsys):
    root, answers = scratch("app", QUIESCED)
    _app_tree(root)
    mod = _kit()
    before = _snapshot(root)
    _quiesce(mod, root, answers, "app")
    assert _run(mod, root, answers, "app", "move", "--apply", "--hv", HV_OK) == 0
    said = capsys.readouterr().out
    order = [said.index(s) for s in ("start mega-cmd.service", "delete the pair", "mega-mv /Domains/free-llm /Domains/free-llm-studio",
                                     "mv -T %s/free-llm " % ROOT, "the pair again", "prove the pair")]
    assert order == sorted(order), "the pair goes before the directory moves and comes back after it, then it is proved"
    kit = ROOT + "/free-llm-studio"
    p = lambda rel: os.path.join(str(root), rel.lstrip("/"))         # noqa: E731
    assert not os.path.lexists(p(ROOT + "/free-llm")), "no filesystem alias is left in the root"
    assert _read(root, kit + "/rig/AGENTS.md") == "# agents\n" and _read(root, ROOT + "/free-llm-core/README.md") == "core\n"
    assert "url = /srv/git/free-llm-studio.git" in _read(root, kit + "/.git/config")
    assert _read(root, kit + "/.git/worktrees/wt1/gitdir") == kit + "/.claude/worktrees/wt1/.git\n"
    assert os.readlink(p(ROOT + "/AGENTS.md")) == "free-llm-studio/rig/AGENTS.md"
    assert os.readlink(p(ROOT + "/PLAN-MASTER.md")) == "free-llm-studio/rig/PLAN-MASTER.md" and "(dangling already)" in said
    assert os.readlink(p(ROOT + "/kontrl-link")) == "kontrl"
    assert _read(root, ROOT + "/.worktrees/abc/kontrl/.git") == "gitdir: %s/kontrl/.git/worktrees/x\n" % ROOT
    assert _read(root, ROOT + "/.worktrees/def/free-llm/.git") == "gitdir: /opt/data/cloud/mega/Domains/free-llm-studio/.git/worktrees/def\n"
    assert _read(root, "/srv/git/free-llm-studio.git/HEAD") and os.readlink(p("/srv/git/free-rig.git")) == "free-llm-studio.git"
    assert _read(root, "/srv/git/free-llm.git/HEAD")
    keys = _read(root, "/root/.ssh/authorized_keys")
    assert 'command="git-upload-archive /srv/git/free-llm-studio.git"' in keys and keys.endswith("ssh-ed25519 AAAAtwo operator\n")
    assert _read(root, "/etc/rig-notify.conf") == "METER=%s/free-llm-studio/measurements/m.tsv\nCORE=%s/free-llm-core\n" % (ROOT, ROOT)
    assert "%s/free-llm-studio/devtools-stacks/x" % ROOT in _read(root, "/opt/stacks/kontrl/docker-compose.yml")
    gitconfig = _read(root, "/root/.gitconfig")
    assert "directory = %s/free-llm\n" % ROOT in gitconfig and "directory = %s/free-llm-studio\n" % ROOT in gitconfig
    assert "KIT_DIR=free-llm-studio" in _read(root, "/etc/rig.conf")
    assert "Domains/free-llm-studio/devtools-stacks/app-host-scripts" in _read(root, "/usr/local/bin/sk-backup-copies")
    assert os.stat(p("/usr/local/bin/sk-backup-copies")).st_mode & 0o777 == 0o755, "a script keeps its mode"
    journal =_read(root, "/var/lib/rig-layout/journal.json")
    assert "AAAAtwo" not in journal and "<?php" not in journal, "the journal holds paths and names, never a file's text"
    assert _run(mod, root, answers, "app", "rollback", "--apply") == 0
    assert _snapshot(root) == before, "a rollback is renames, re-pointed links and restored files: the same tree"
    assert json.loads(_read(root, "/var/lib/rig-layout/journal.json"))["segments"].get("kit") is None


def test_a_resumed_app_move_has_nothing_left_to_do(scratch):
    root, answers = scratch("app", QUIESCED)
    _app_tree(root)
    mod = _kit()
    _quiesce(mod, root, answers, "app")
    _run(mod, root, answers, "app", "move", "--apply", "--hv", HV_OK)
    pairs = " ".join(mod.PAIRS)
    up = dict(QUIESCED, **{"systemctl is-active mega-cmd.service": [0, "active"], "pgrep -x mega-cmd-server": [0, "77"],
                           "systemctl show -p MainPID --value mega-cmd.service": [0, "77"],
                           pairs: [0, "ID|LOCALPATH|REMOTEPATH|RUN_STATE|STATUS|FILES|DIRS\n"
                                      "aB|%s/free-llm-studio|/Domains/free-llm-studio|Running|Synced|5048|338\n" % ROOT]})
    with open(answers, "w") as fh:
        json.dump(up, fh)
    host = mod.layout().Host(str(root), up, False)
    assert mod.plan_app(host) == []


def test_the_hypervisor_part_starts_the_projects_mount_before_ct_109_and_undoes_it_after(scratch):
    """2026-10-26: CT 109's start waits for the projects mount, which the quiesce holds masked; the move started the CT first, the start timed
    out after 90 s and the window stopped with the devtools host down. The mount (unmasked + started, journaled with its undo) comes first."""
    root, answers = scratch("hv", QUIESCED)
    _write(root, "/etc/rig.conf", "PROJECTS_ROOT=%s\nAPP_HOST_PROJECTS_ROOT=%s\n" % (ROOT, ROOT))
    unit = rigconf.mount_unit(rigconf.projects_mount())
    said = dict(QUIESCED, **{"systemctl is-active --quiet %s" % unit: [3, ""]})           # the quiesce stopped it
    with open(answers, "w") as fh:
        json.dump(said, fh)
    mod = _kit()
    host = mod.layout().Host(str(root), said, False)
    says = [s["say"] for s in mod.plan_hv(host)]
    mount, guest = [i for i, s in enumerate(says) if unit in s], says.index(mod.GUEST_START)
    assert len(mount) == 1 and mount[0] < guest, says
    step = next(s for s in mod.plan_hv(host) if unit in s["say"])
    assert "unmask" in step["do"][1][2] and "start" in step["do"][1][2], "the mount is unmasked and started"
    assert "stop" in step["undo"][1][2] and "mask" in step["undo"][1][2], "its undo stops and masks it again"
    before = _snapshot(root)
    _quiesce(mod, root, answers, "hv")
    assert _run(mod, root, answers, "hv", "move", "--apply", "--hv", HV_OK) == 0
    done = [s["say"] for s in mod.layout().journal_load(mod.layout().Host(str(root), said, False))["segments"][mod.SEGMENT]]
    assert [i for i, s in enumerate(done) if unit in s] and done.index(mod.MOUNT_START % unit) < done.index(mod.GUEST_START)
    facts = mod.status(mod.layout().Host(str(root), said, False), "hv")
    assert facts["kit_started_mount"] is True
    held = {"quiesced": True, "timers_unmasked": [], "mount_masked": False, "guest": "running", "kit_started_guest": True}
    assert mod.refusal("hv", {"quiesced": True, "timers_unmasked": []}, dict(held, kit_started_mount=True)) == ""
    assert "not quiesced" in mod.refusal("hv", {"quiesced": True, "timers_unmasked": []}, held), "a mount nobody here started is still a refusal"
    assert _run(mod, root, answers, "hv", "rollback", "--apply") == 0
    assert _snapshot(root) == before
    active = dict(said, **{"systemctl is-active --quiet %s" % unit: [0, ""]})
    assert [s["say"] for s in mod.plan_hv(mod.layout().Host(str(root), active, False)) if unit in s["say"]] == [], "an active mount needs no step"


def test_the_tool_names_the_mount_unit_through_rigconf_and_spells_no_unit_name():
    text = open(KIT, encoding="utf-8").read()
    assert "rigconf.mount_unit(rigconf.projects_mount())" in text and "mnt-pve" not in text


def test_the_hypervisor_and_devtools_parts_roll_back_and_keep_no_secret_in_the_journal(scratch):
    root, answers = scratch("hv", QUIESCED)
    _write(root, "/etc/rig.conf", "PROJECTS_ROOT=%s\nAPP_HOST_PROJECTS_ROOT=%s\n" % (ROOT, ROOT))
    mod = _kit()
    before = _snapshot(root)
    _quiesce(mod, root, answers, "hv")
    assert _run(mod, root, answers, "hv", "move", "--apply", "--hv", HV_OK) == 0
    assert _read(root, "/etc/rig.conf").endswith("KIT_DIR=free-llm-studio\n")
    assert mod.status(mod.layout().Host(str(root), json.load(open(answers)), False), "hv")["kit_started_guest"] is True
    assert mod.refusal("app", {"quiesced": True, "timers_unmasked": [], "mega_cmd": "masked"},
                       {"quiesced": True, "timers_unmasked": [], "mount_masked": True, "guest": "running", "kit_started_guest": True}) == ""
    assert _run(mod, root, answers, "hv", "rollback", "--apply") == 0
    assert _snapshot(root) == before
    dev, answers = scratch("dev", QUIESCED)
    _write(dev, "/etc/rig.conf", "PROJECTS_ROOT=%s\nKIT_DIR=free-llm\nWORKSPACE_ROOT=%s\n" % (ROOT, ROOT))
    _write(dev, "/opt/stacks/oh-telegram/compose.yaml", "      - %s/free-llm/devtools-stacks/litellm/usage.json:/usage.json:ro\n"
                                                        "      - %s/free-llm-core/x:/y\n" % (ROOT, ROOT))
    _write(dev, "/root/.openhands-canvas/settings.json", '{"llm_api_key": "sk-test-secret", "text": "read `/workspace/free-llm/shared-map.md`"}')
    _write(dev, "/root/.openhands-canvas/workspaces.json", '{"workspaces": [{"id": "free-llm", "path": "/workspace/free-llm"}]}')
    before = _snapshot(dev)
    _quiesce(mod, dev, answers, "dev")
    assert _run(mod, dev, answers, "dev", "move", "--apply") == 0
    conf = _read(dev, "/etc/rig.conf")
    assert "KIT_DIR=free-llm-studio\n" in conf and conf.startswith("PROJECTS_ROOT=")
    assert _read(dev, "/opt/stacks/oh-telegram/compose.yaml") == ("      - %s/free-llm-studio/devtools-stacks/litellm/usage.json:/usage.json:ro\n"
                                                                  "      - %s/free-llm-core/x:/y\n" % (ROOT, ROOT))
    settings = _read(dev, "/root/.openhands-canvas/settings.json")
    assert "sk-test-secret" in settings and "/workspace/free-llm-studio/shared-map.md" in settings
    assert '"path": "/workspace/free-llm-studio"' in _read(dev, "/root/.openhands-canvas/workspaces.json")
    assert "sk-test-secret" not in _read(dev, "/var/lib/rig-layout/journal.json")
    assert _run(mod, dev, answers, "dev", "rollback", "--apply") == 0
    assert mod.layout().host_main(["dev", "unquiesce", "--apply", "--prefix", str(dev), "--run", answers]) == 0   # the quiesce hold goes with it
    assert _snapshot(dev) == before


# ------------------------------------------------------------------------------------------------ the repository's literals

def _git_tree(tmp_path, files):
    tree = tmp_path / "repo"
    for rel, text in files.items():
        _write(tree, rel, text)
    subprocess.run(["git", "init", "-q", str(tree)], check=True)
    subprocess.run(["git", "-C", str(tree), "add", "-A"], check=True)
    return tree


def test_repo_renames_the_live_literals_and_keeps_history_and_other_names(tmp_path):
    files = {
        "devtools-stacks/host-scripts/x": "KIT=${KIT_DIR:-free-llm}\nP=/mnt/mega/free-llm/devtools-stacks\nC=/mnt/mega/free-llm-core\n",
        "rig/tool.py": 'K = get("KIT_DIR", "free-llm")\nURL = "ssh://h/srv/git/free-rig.git"\nCORE = "/srv/git/free-llm.git"\n',
        ".mcp.json": '{"args": ["exec bash \\"$HOME/Domains/free-llm/rig/mcp/run.sh\\""]}\n',
        "devtools-stacks/sync/units.json": '{"free-llm": {"path": "/Domains/free-llm"}, "free-llm-core": {"path": "/Domains/free-llm-core"}}\n',
        "docs/OPERATOR.md": "the checkout `~/Domains/free-llm`, the slug -wsl-Domains-free-llm, `/workspace/free-llm/shared-map.md`\n",
        "docs/TASKS/a.md": "---\nproject: free-llm\nevidence:\n  - \"/mnt/mega/free-llm/x measured 3\"\n---\n",
        "docs/TASKS/done/b.md": "---\nproject: free-llm\n---\n/mnt/mega/free-llm\n",
        "log.md": "/mnt/mega/free-llm\n",
        "rig/.applied-patch.py": "P = '/mnt/mega/free-llm'\n",
        "README.md": "the product free-llm, its User-Agent free-llm/1 and FREE_LLM_X stay; /usr/local/lib/free-llm too\n",
    }
    tree = _git_tree(tmp_path, files)
    os.chmod(os.path.join(str(tree), "devtools-stacks/host-scripts/x"), 0o755)
    mod = _kit()
    assert mod.repo_main(["--tree", str(tree)]) == 1, "a dry run says changes are due"
    assert all(_read(tree, rel) == text for rel, text in files.items()), "and writes nothing"
    assert mod.repo_main(["--tree", str(tree), "--apply"]) == 0
    assert _read(tree, "devtools-stacks/host-scripts/x") == ("KIT=${KIT_DIR:-free-llm-studio}\nP=/mnt/mega/free-llm-studio/devtools-stacks\n"
                                                             "C=/mnt/mega/free-llm-core\n")
    assert os.stat(os.path.join(str(tree), "devtools-stacks/host-scripts/x")).st_mode & 0o111, "the file keeps its mode"
    assert _read(tree, "rig/tool.py") == ('K = get("KIT_DIR", "free-llm-studio")\nURL = "ssh://h/srv/git/free-llm-studio.git"\n'
                                          'CORE = "/srv/git/free-llm.git"\n')
    assert "$HOME/Domains/free-llm-studio/rig/mcp/run.sh" in _read(tree, ".mcp.json")
    assert _read(tree, "devtools-stacks/sync/units.json") == ('{"free-llm-studio": {"path": "/Domains/free-llm-studio"}, '
                                                              '"free-llm-core": {"path": "/Domains/free-llm-core"}}\n')
    assert _read(tree, "docs/OPERATOR.md") == ("the checkout `~/Domains/free-llm-studio`, the slug -wsl-Domains-free-llm-studio, "
                                               "`/workspace/free-llm-studio/shared-map.md`\n")
    assert _read(tree, "docs/TASKS/a.md") == "---\nproject: free-llm-studio\nevidence:\n  - \"/mnt/mega/free-llm/x measured 3\"\n---\n", \
        "an open task: its project line follows, its evidence is history"
    for rel in ("docs/TASKS/done/b.md", "log.md", "rig/.applied-patch.py", "README.md"):
        assert _read(tree, rel) == files[rel], rel
    assert mod.repo_main(["--tree", str(tree)]) == 0, "nothing left to rename"


# Files that now name the CORE checkout `~/Domains/free-llm` (task rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm, step 2):
# the kit's old name is the core's name since 2026-10-26, so the scan cannot tell them apart. Do not run `rig-rename-kit repo --apply` again.
CORE_NAMED = {".claude/skills/rig-architecture/SKILL.md", ".claude/skills/rig-change/SKILL.md", "devtools-stacks/sync/units.json", "docs/OPERATOR.md",
              "devtools-stacks/opencode/opencode.json", "rig/core-pin", "rig/releasecut.py", "rig/rig-ship", "tests/test_core_checkout_is_free_llm_2026_10_26.py"}
PROCEDURE_PENDING = ()          # files rig-ship installs by another procedure that kept the old name until it could settle them; empty since 2026-10-26


def _core_task_files(paths):
    """Task files of the core (`project: free-llm`, the core's name since 2026-10-26): they name the core, not the old kit."""
    out = set()
    for path in paths:
        if path.startswith("docs/TASKS/") and path.endswith(".md"):
            with open(os.path.join(conftest.REPO_ROOT, path), encoding="utf-8") as fh:
                if re.search(r"^project: *free-llm *$", fh.read(), re.M):
                    out.add(path)
    return out


def test_no_old_kit_literal_outside_history_once_the_window_has_run(monkeypatch, tmp_path):
    """The acceptance's grep test. Before the window it checks that `repo` finds the readers it must flip; after it (the window's commit
    makes the new name rigconf's default) it fails on any old literal left outside history and the alias list."""
    monkeypatch.delenv("KIT_DIR", raising=False)
    monkeypatch.setattr(rigconf, "CONF", str(tmp_path / "rig.conf"))
    plan = _kit().repo_plan(conftest.REPO_ROOT)
    if os.path.basename(rigconf.kit_path()) == "free-llm-studio":
        # Files rig-ship installs by another procedure (per-host rig.conf, a compose stack) once refused a whole ship, so six kept the old name;
        # rig-ship now settles such a file whose live copy already holds the change (task
        # rig-ship-2026-10-26-a-procedure-file-already-live-still-refuses-the-ship). The list only shrinks, and it is empty.
        pending = set(PROCEDURE_PENDING)
        # core/ is the pinned copy of the core repo, whose name is the kit's old one: it names itself, and it is read-only here
        left = set(plan) - CORE_NAMED - _core_task_files(plan) - {rel for rel in plan if rel.startswith("core/")}
        assert left - pending == set(), "old literals of the kit's name left: %s" % sorted(left - pending)
        assert pending <= set(plan), "a pending file has the new name now: drop it from PROCEDURE_PENDING"
        return
    assert "devtools-stacks/host-scripts/rigconf.py" in plan and "devtools-stacks/rig-core/rigcore/common/config.py" in plan
    assert not any(rel.startswith(("docs/TASKS/done/", "docs/research/", "log.md", "rig/applied/")) for rel in plan)
    pytest.skip("before the window: %d live file(s) still name the kit `free-llm` (rig/rig-rename-kit repo lists them)" % len(plan))


def test_the_pc_part_reads_without_apply_and_names_the_checkout(capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))                                  # no Claude folder of the test host's own is read
    _kit().pc_main([])
    assert capsys.readouterr().out.startswith("== pc: checkout ")


def test_the_pc_part_never_globs_the_windows_side_without_a_wsl_mount(tmp_path, monkeypatch):
    """`claude_dirs` used to glob `/mnt/c/Users/*/.claude/projects` unconditionally: the Windows side
    of the owner's PC was looked for on every host the kit ran on, including a Linux box that has no
    WSL mount at all (a glob there returns nothing, but the kind of host the path belongs to was
    written into the code). The reason that glob exists is WSL's mount of the owner's C: drive, so
    the mount is what decides now: with no `/mnt/c/Users` the Windows side is never reached for at
    all, and with it the behavior is unchanged. The regression: the old code issues the glob whether
    the mount is there or not (this test records every pattern handed to `glob.glob`)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    kit = _kit()
    mounted, globbed = [], []

    def isdir(path):
        if path == "/mnt/c/Users":
            mounted.append(path)
            return False                                    # this host has no Windows drive mounted
        return _real_isdir(path)

    monkeypatch.setattr(os.path, "isdir", isdir)
    monkeypatch.setattr(glob, "glob", lambda pattern: globbed.append(pattern) or [])
    try:
        assert kit.claude_dirs() == [], "no Claude folder of either side, so nothing is listed"
        assert mounted, "the mount is checked, once"
        assert globbed == [], "with no mount there is no Windows glob at all"
    finally:
        monkeypatch.undo()


def test_the_pc_part_still_reads_the_windows_side_through_the_mount(tmp_path, monkeypatch):
    """The other half of the same contract: on the owner's WSL, where the C: drive really is mounted,
    the Windows Claude folder is still found (its names derive from the path the same way the WSL
    side's do). The mount and its glob are stubbed, so the real C: of wherever this runs is never
    read: this passes identically on WSL and on a machine without one."""
    monkeypatch.setenv("HOME", str(tmp_path))
    kit = _kit()
    mine = tmp_path / ".claude" / "projects" / ("home-u1-Domains-" + kit.OLD)
    mine.mkdir(parents=True)
    win_base = tmp_path / "c" / "Users" / "u1" / ".claude" / "projects"
    win_dir = win_base / ("C--Users-u1-Domains-" + kit.OLD)
    win_dir.mkdir(parents=True)
    monkeypatch.setattr(os.path, "isdir", lambda path: True if path == "/mnt/c/Users" else _real_isdir(path))
    monkeypatch.setattr(glob, "glob", lambda pattern, **kw: [str(win_base)] if pattern.startswith("/mnt/c/") else _real_glob(pattern, **kw))
    try:
        got = kit.claude_dirs()
        assert got == [str(mine), str(win_dir)], got
    finally:
        monkeypatch.undo()


def test_the_tool_reads_the_root_through_rigconf_and_spells_no_root():
    text = open(KIT, encoding="utf-8").read()
    for old in (rigconf.APP_HOST_PROJECTS_ROOT_DEFAULT, rigconf.PROJECTS_ROOT_DEFAULT, ROOT):
        assert '"%s' % old not in text, old
    assert "rigconf.app_host_projects_root()" in text and "rigconf.view_roots()" in text
