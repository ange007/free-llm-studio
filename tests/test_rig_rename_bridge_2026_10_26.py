"""rig/rig-rename-bridge: the bridge's stack `oh-telegram` becomes `studio-bridge` as a journaled window (task
rig-repo-2026-10-26-the-bridge-is-studio-bridge). Each host's part runs on a scratch tree (`--prefix`) with every command answered from a file
(`--run`), in the manner of tests/test_rig_rename_kit_2026_10_25.py.

A move refuses a CT 109 that rig-layout has not quiesced; a dry run changes nothing; `move --apply` then `rollback --apply` gives back the exact
tree (renames, restored files, owners and modes); the journal never holds a file's text (the stack's `.env` holds tokens); a resumed move has
nothing left to do. `repo` renames the live literals, keeps history, the pinned core and the LiteLLM key alias `oh-telegram-<n>`, and moves the
repo folder. The name is ONE setting: rigconf and rigcore.common.config read it, and the defaults the two (and the hypervisor's rigguests and
rig-ship) hold are equal. Once the window has run no old literal is left outside history.
"""
import json
import os
import re
import subprocess

import pytest

import conftest
import rigconf
import rigguests

BRIDGE = os.path.join(conftest.REPO_ROOT, "rig", "rig-rename-bridge")
OLD, NEW = "oh-telegram", "studio-bridge"
ROOT = "/opt/data/projects"
QUIESCED = {"pct status 109": [0, "status: running"]}
COMPOSE = ("services:\n  oh-telegram:\n    build: .\n    container_name: oh-telegram\n    env_file: .env\n"
           "    # oh-telegram and serverkit-mcp are on different docker networks; the key alias oh-telegram-* is another matter\n"
           "    volumes:\n      - ./data:/data\n")
CANVAS = ('services:\n  agent-canvas:\n    environment:\n      - OH_WEBHOOKS=[{"base_url":"http://oh-telegram:8099/hook","headers":{"X-Bridge-Token":"t0k"}}]\n')
SECRETS = ("secret-token-xyz", "sk-secret-key", "t0k")


def _bridge():
    return conftest._load_module_from_path(BRIDGE, "rig_rename_bridge", {})


def _write(root, rel, text, mode=None):
    path = os.path.join(str(root), rel.lstrip("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    if mode is not None:
        os.chmod(path, mode)


def _read(root, rel):
    with open(os.path.join(str(root), rel.lstrip("/")), encoding="utf-8") as fh:
        return fh.read()


def _snapshot(root, skip="/var/lib/rig-layout"):
    """Every directory, file (contents, mode, owner) and symlink under the scratch root; the journal left out."""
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
                    st = os.stat(path)
                    out[key] = (oct(st.st_mode & 0o7777), st.st_uid, st.st_gid, fh.read())
    return out


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    for name in ("BRIDGE_STACK", "PROJECTS_ROOT", "KIT_DIR", "APP_HOST_PROJECTS_ROOT", "PROJECTS_MOUNT", "SHARED_ROOTS", "CANVAS_PROJECT_ROOT"):
        monkeypatch.delenv(name, raising=False)

    def make(name, answers=None):
        root = tmp_path / name
        os.makedirs(os.path.join(str(root), "var", "lib"))
        monkeypatch.setattr(rigconf, "CONF", str(root / "etc" / "rig.conf"))
        path = tmp_path / ("%s.json" % name)
        path.write_text(json.dumps(QUIESCED if answers is None else answers))
        return root, str(path)
    return make


def _dev_tree(root):
    # the key is explicit: the fixture is the stack as it is BEFORE the window, whatever the code default is (it flips with `repo --apply`)
    _write(root, "/etc/rig.conf", "PROJECTS_ROOT=%s\nBRIDGE_STACK=oh-telegram\nRUN_SNAP_DIR=/opt/stacks/oh-telegram/data/run-snapshots\n" % ROOT)
    _write(root, "/opt/stacks/oh-telegram/compose.yaml", COMPOSE, 0o644)
    _write(root, "/opt/stacks/oh-telegram/.env", "TG_BOT_TOKEN=secret-token-xyz\nLITELLM_KEY=sk-secret-key\n", 0o600)
    _write(root, "/opt/stacks/oh-telegram/data/state.json", '{"paired": [1]}\n')
    _write(root, "/opt/stacks/oh-telegram/data/notices-bridge.jsonl", '{"n": 1}\n')
    _write(root, "/opt/stacks/oh-telegram/data/run-snapshots/a.goal.json", "{}\n")
    _write(root, "/opt/stacks/agent-canvas/compose.yaml", CANVAS, 0o644)
    _write(root, "/opt/stacks/code-server/compose.yaml", "services:\n  code-server:\n    image: x\n")
    _write(root, "/etc/systemd/system/conv-retire.service", "[Service]\nExecStart=/usr/bin/docker exec -e A=1 oh-telegram python3 -u /data/tools/conv-retire.py\n")
    _write(root, "/etc/rig-backup.d/bridge.toml", 'path = "/opt/stacks/oh-telegram/data"\nstart = [["docker", "restart", "oh-telegram"]]\n')
    _write(root, "/var/lib/rig/secret-files-are-narrow.json", '{"/opt/stacks/oh-telegram/.env": "0600"}\n')
    _write(root, "/usr/local/bin/state-backup", 'SRC = "/opt/stacks/oh-telegram/data/state.json"\n', 0o755)       # installed code: rig-ship's, not the window's


def _run(mod, root, answers, role, verb, *flags):
    return mod.host_main([role, verb, "--prefix", str(root), "--run", answers] + list(flags))


def _quiesce(mod, root, answers):
    assert mod.layout().host_main(["dev", "quiesce", "--apply", "--prefix", str(root), "--run", answers]) == 0


def _unquiesce(mod, root, answers):
    assert mod.layout().host_main(["dev", "unquiesce", "--apply", "--prefix", str(root), "--run", answers]) == 0


# ------------------------------------------------------------------------------------------------ the window on CT 109

def test_check_lists_the_steps_in_order_changes_nothing_and_a_move_refuses_an_unquiesced_rig(scratch, capsys):
    root, answers = scratch("dev")
    _dev_tree(root)
    mod = _bridge()
    before = _snapshot(root)
    assert _run(mod, root, answers, "dev", "check") == 1
    said = capsys.readouterr().out
    order = [said.index(s) for s in ("docker compose down", "docker tag", "mv -T /opt/stacks/oh-telegram /opt/stacks/studio-bridge",
                                     "/opt/stacks/studio-bridge/compose.yaml", "/opt/stacks/agent-canvas/compose.yaml", "/etc/rig.conf",
                                     "conv-retire.service", "bridge.toml", "daemon-reload", "rig.conf BRIDGE_STACK=studio-bridge",
                                     "docker compose up -d", "prove the bridge")]
    assert order == sorted(order), said
    assert "literal  1 installed file(s)" in said and "/usr/local/bin/state-backup" in said, "installed code is listed, never edited"
    assert _snapshot(root) == before
    with pytest.raises(SystemExit, match="not quiesced"):
        _run(mod, root, answers, "dev", "move", "--apply")
    assert _run(mod, root, answers, "dev", "move") == 0, "a dry run is not refused and changes nothing"
    assert _snapshot(root) == before


def test_check_names_what_blocks_the_move(scratch, capsys):
    root, answers = scratch("dev")
    _write(root, "/etc/rig.conf", "PROJECTS_ROOT=%s\n" % ROOT)
    mod = _bridge()
    assert _run(mod, root, answers, "dev", "check") == 1
    assert "BLOCKER  /opt/stacks/oh-telegram is not the bridge's stack directory" in capsys.readouterr().out
    _dev_tree(root)
    os.makedirs(os.path.join(str(root), "opt/stacks/studio-bridge"))
    assert _run(mod, root, answers, "dev", "check") == 1
    assert "studio-bridge exists - nothing is moved onto it" in capsys.readouterr().out
    os.rmdir(os.path.join(str(root), "opt/stacks/studio-bridge"))
    bad = {"python3 /usr/local/lib/rigconf.py bridge-dir": [2, "usage"]}
    root2, answers2 = scratch("dev2", bad)
    _dev_tree(root2)
    assert _run(mod, root2, answers2, "dev", "check") == 1
    assert "has no `bridge-dir`: ship the reader commit first" in capsys.readouterr().out


def test_move_renames_the_stack_with_its_data_then_rollback_gives_the_same_tree_back(scratch, capsys):
    root, answers = scratch("dev")
    _dev_tree(root)
    mod = _bridge()
    before = _snapshot(root)
    secrets_env = _read(root, "/opt/stacks/oh-telegram/.env")
    _quiesce(mod, root, answers)
    assert _run(mod, root, answers, "dev", "move", "--apply") == 0
    p = lambda rel: os.path.join(str(root), rel.lstrip("/"))         # noqa: E731
    assert not os.path.lexists(p("/opt/stacks/oh-telegram")), "no filesystem alias is left"
    assert _read(root, "/opt/stacks/studio-bridge/data/state.json") == '{"paired": [1]}\n'
    assert _read(root, "/opt/stacks/studio-bridge/data/notices-bridge.jsonl") == '{"n": 1}\n'
    assert _read(root, "/opt/stacks/studio-bridge/.env") == secrets_env and os.stat(p("/opt/stacks/studio-bridge/.env")).st_mode & 0o777 == 0o600
    compose = _read(root, "/opt/stacks/studio-bridge/compose.yaml")
    assert "services:\n  studio-bridge:\n" in compose and "container_name: studio-bridge\n" in compose
    assert "the key alias oh-telegram-* is another matter" in compose, "the LiteLLM key alias prefix is not this stack"
    assert "http://studio-bridge:8099/hook" in _read(root, "/opt/stacks/agent-canvas/compose.yaml")
    assert _read(root, "/opt/stacks/code-server/compose.yaml") == "services:\n  code-server:\n    image: x\n"
    assert "RUN_SNAP_DIR=/opt/stacks/studio-bridge/data/run-snapshots\n" in _read(root, "/etc/rig.conf")
    assert "\nBRIDGE_STACK=studio-bridge\n" in _read(root, "/etc/rig.conf") and "BRIDGE_STACK=oh-telegram" not in _read(root, "/etc/rig.conf")
    assert "docker exec -e A=1 studio-bridge python3" in _read(root, "/etc/systemd/system/conv-retire.service")
    assert 'path = "/opt/stacks/studio-bridge/data"' in _read(root, "/etc/rig-backup.d/bridge.toml") and '"restart", "studio-bridge"' in _read(root, "/etc/rig-backup.d/bridge.toml")
    assert _read(root, "/var/lib/rig/secret-files-are-narrow.json") == '{"/opt/stacks/oh-telegram/.env": "0600"}\n', "the record of old modes is history"
    assert _read(root, "/usr/local/bin/state-backup") == 'SRC = "/opt/stacks/oh-telegram/data/state.json"\n', "installed code is rig-ship's"
    said = capsys.readouterr().out
    assert "systemctl daemon-reload" in said
    journal = _read(root, "/var/lib/rig-layout/journal.json")
    for secret in SECRETS + ('{"paired": [1]}', "TG_BOT_TOKEN", "ExecStart"):
        assert secret not in journal, "the journal holds paths and names, never a file's text: %s" % secret
    assert [s["say"] for s in mod.layout().journal_load(mod.layout().Host(str(root), None, False))["segments"][mod.SEGMENT]][-1].startswith("prove the bridge")
    assert _run(mod, root, answers, "dev", "rollback", "--apply") == 0
    _unquiesce(mod, root, answers)                                            # the hold goes with it
    assert _snapshot(root) == before, "a rollback is renames and restored files: the same tree, modes and owners"
    assert json.loads(_read(root, "/var/lib/rig-layout/journal.json"))["segments"].get(mod.SEGMENT) is None


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="giving a file to another owner needs root")
def test_a_rewritten_file_keeps_its_owner_and_mode(scratch):
    """2026-10-26: the kit's rewrite of a file owned by 10001 left it owned by root and the service could no longer read it."""
    root, answers = scratch("dev")
    _dev_tree(root)
    for rel in ("/opt/stacks/oh-telegram/compose.yaml", "/opt/stacks/agent-canvas/compose.yaml", "/etc/rig-backup.d/bridge.toml"):
        os.chown(os.path.join(str(root), rel.lstrip("/")), 10001, 10002)
    mod = _bridge()
    before = _snapshot(root)
    _quiesce(mod, root, answers)
    assert _run(mod, root, answers, "dev", "move", "--apply") == 0
    for rel in ("/opt/stacks/studio-bridge/compose.yaml", "/opt/stacks/agent-canvas/compose.yaml", "/etc/rig-backup.d/bridge.toml"):
        st = os.stat(os.path.join(str(root), rel.lstrip("/")))
        assert (st.st_uid, st.st_gid) == (10001, 10002), rel
    assert _run(mod, root, answers, "dev", "rollback", "--apply") == 0
    _unquiesce(mod, root, answers)
    assert _snapshot(root) == before


def test_a_resumed_move_has_nothing_left_to_do(scratch):
    root, answers = scratch("dev")
    _dev_tree(root)
    mod = _bridge()
    _quiesce(mod, root, answers)
    _run(mod, root, answers, "dev", "move", "--apply")
    up = dict(QUIESCED, **{"docker inspect -f {{.State.Status}} studio-bridge": [0, "running"]})
    assert mod.plan_dev(mod.layout().Host(str(root), up, False)) == []
    stopped = dict(QUIESCED, **{"docker inspect -f {{.State.Status}} studio-bridge": [0, "exited"]})
    says = [s["say"] for s in mod.plan_dev(mod.layout().Host(str(root), stopped, False))]
    assert [s.split()[0] for s in says] == ["docker", "prove"], "a stack that is moved but not up is only brought up and proved: %s" % says


def test_the_proof_names_the_container_its_webhook_and_its_log_and_prints_no_token():
    mod = _bridge()
    script = mod.prove_script(NEW)
    assert "docker inspect" in script and "WEBHOOK_PORT" in script and "grep -c Traceback" in script and "N=studio-bridge" in script
    assert script.count("exit 1") == 3, "each of the three proofs (running, webhook, no Traceback) fails the step; a fixture cannot, a host raises"
    verify = mod.verify_script(NEW)
    assert "/api/now" in verify and "X-Panel-Token" in verify and "echo \"$T\"" not in verify and "agent-canvas" in verify
    assert "| grep -c 'http://studio-bridge:'" in verify, "the canvas environment (it carries the bridge token) is only counted"


# ------------------------------------------------------------------------------------------------ the other hosts

def test_the_hypervisor_gets_the_key_and_the_app_and_gateway_hosts_only_when_they_have_it(scratch):
    mod = _bridge()
    hv, answers = scratch("hv")
    _write(hv, "/etc/rig.conf", "PROJECTS_ROOT=%s\n" % ROOT)
    before = _snapshot(hv)
    assert _run(mod, hv, answers, "hv", "move", "--apply") == 0
    assert _read(hv, "/etc/rig.conf") == "PROJECTS_ROOT=%s\nBRIDGE_STACK=studio-bridge\n" % ROOT
    assert _run(mod, hv, answers, "hv", "rollback", "--apply") == 0 and _snapshot(hv) == before
    for role in ("app", "gw"):
        host, answers = scratch(role)
        _write(host, "/etc/rig.conf", "PROJECTS_ROOT=%s\n" % ROOT)
        assert mod.PLANS[role](mod.layout().Host(str(host), None, False)) == [], "a host that has no key reads the default: nothing to write"
        _write(host, "/etc/rig.conf", "PROJECTS_ROOT=%s\nBRIDGE_STACK=oh-telegram\n" % ROOT)
        before = _snapshot(host)
        assert _run(mod, host, answers, role, "move", "--apply") == 0
        assert _read(host, "/etc/rig.conf").endswith("BRIDGE_STACK=studio-bridge\n")
        assert _run(mod, host, answers, role, "rollback", "--apply") == 0 and _snapshot(host) == before


def test_the_quiesce_undo_asks_rigconf_where_the_bridge_lives_when_it_runs(scratch):
    """The window renames the stack between a quiesce and its unquiesce: the undo of the bridge's `stop` resolves the directory when it RUNS."""
    root, answers = scratch("dev")
    _dev_tree(root)
    lay = _bridge().layout()
    steps, ready = lay.quiesce_steps(lay.Host(str(root), json.load(open(answers)), False), "dev")
    stops = {s["say"]: s for s in steps if s["say"].startswith("docker compose stop")}
    assert set(stops) == {"docker compose stop agent-canvas", "docker compose stop oh-telegram", "docker compose stop code-server"}
    undo = stops["docker compose stop oh-telegram"]["undo"][1]
    assert undo[:2] == ["sh", "-c"] and "rigconf.py bridge-dir" in undo[2] and "oh-telegram" not in undo[2]
    assert stops["docker compose stop agent-canvas"]["undo"][1][-3:] == ["up", "-d", "--force-recreate"]


# ------------------------------------------------------------------------------------------------ the name is one setting

def test_the_bridge_stack_is_one_setting_with_one_default_held_equal_in_every_reader(tmp_path, monkeypatch):
    import rigcore.common.config as config
    monkeypatch.delenv("BRIDGE_STACK", raising=False)
    monkeypatch.setattr(rigconf, "CONF", str(tmp_path / "rig.conf"))
    monkeypatch.setenv("RIG_CONF", str(tmp_path / "rig.conf"))                 # rigguests (the hypervisor has no rigconf) reads this one
    assert rigconf.BRIDGE_STACK_DEFAULT == config.BRIDGE_STACK_DEFAULT == rigguests.conf("BRIDGE_STACK", rigconf.BRIDGE_STACK_DEFAULT)
    ship = open(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), encoding="utf-8").read()
    assert re.search(r'^BRIDGE_STACK = os\.environ\.get\("BRIDGE_STACK"\) or "%s"$' % re.escape(rigconf.BRIDGE_STACK_DEFAULT), ship, re.M)
    assert rigguests.bridge_stack() == rigconf.bridge_stack() == config.bridge_stack() == rigconf.BRIDGE_STACK_DEFAULT
    assert rigconf.bridge_dir("data", "state.json") == "/opt/stacks/%s/data/state.json" % rigconf.BRIDGE_STACK_DEFAULT
    assert config.bridge_dir(".env") == rigconf.bridge_dir(".env") == rigguests.bridge_dir(".env")
    assert config.host_goal_dir() == rigconf.bridge_dir("data", "run-snapshots")
    (tmp_path / "rig.conf").write_text("BRIDGE_STACK=studio-bridge\n")
    assert rigconf.bridge_stack() == config.bridge_stack() == "studio-bridge"
    assert rigconf.bridge_dir("bridge.py") == config.bridge_dir("bridge.py") == "/opt/stacks/studio-bridge/bridge.py"
    assert rigguests.conf("BRIDGE_STACK") == "studio-bridge"
    for name in (config.GOAL_DIR_NAME,) + config.GOAL_DIR_ALIASES:
        monkeypatch.delenv(name, raising=False)                                # the suite names a goal dir of its own
    monkeypatch.setenv("BRIDGE_STACK", "elsewhere")
    assert rigconf.bridge_stack() == config.bridge_stack() == "elsewhere", "the environment beats the file"
    assert config.goal_dir() == "/opt/stacks/elsewhere/data/run-snapshots"


def test_the_readers_ask_the_helper_and_spell_no_stack_path():
    readers = (
        "devtools-stacks/host-scripts/ai", "devtools-stacks/host-scripts/baked-files", "devtools-stacks/host-scripts/bridge-apply",
        "devtools-stacks/host-scripts/canvas-llm-profiles", "devtools-stacks/host-scripts/canvas-verify", "devtools-stacks/host-scripts/goal-watch-run",
        "devtools-stacks/host-scripts/oh-conversation-monitor", "devtools-stacks/host-scripts/oh-provision", "devtools-stacks/host-scripts/oh-verify-infra",
        "devtools-stacks/host-scripts/project-notes-publish", "devtools-stacks/host-scripts/project-shapes", "devtools-stacks/host-scripts/review-server",
        "devtools-stacks/host-scripts/rig-health-daily", "devtools-stacks/host-scripts/rig-mirror-drift", "devtools-stacks/host-scripts/rig-overseer",
        "devtools-stacks/host-scripts/rig-stack-env", "devtools-stacks/host-scripts/rig-stale-holds", "devtools-stacks/host-scripts/rig-update",
        "devtools-stacks/host-scripts/shared-checkout-write-watch", "devtools-stacks/host-scripts/site-watch", "devtools-stacks/host-scripts/stack-update.sh",
        "devtools-stacks/host-scripts/stacks-backup", "devtools-stacks/host-scripts/state-backup", "devtools-stacks/canvas-workspace/oh-model-bench",
        "devtools-stacks/rig-core/install", "devtools-stacks/rig-core/rigcore/loop.py", "devtools-stacks/rig-core/rigcore/serverkit.py",
        "devtools-stacks/rig-core/rigcore/panel/rooms.py", "devtools-stacks/rig-core/rigcore/state/inputs.py",
        "devtools-stacks/rig-core/rigcore/dispatcher/knobs.py", "devtools-stacks/rig-core/rigcore/common/config.py", "rig/rig-layout", "rig/rig-ship")
    spelled = re.compile(r"""["']/opt/stacks/oh-telegram|["']oh-telegram["']|docker (?:exec|inspect|restart) "?oh-telegram|\$\{?STACKS_DIR\}?/oh-telegram|\$MIRROR/oh-telegram""")
    # ... and the REPO's folder of the stack (`"devtools-stacks", "oh-telegram"`: a path inside a source tree, not a live name), which `repo` renames.
    holders = re.compile(r'BRIDGE_STACK(_DEFAULT)?\s*=\s*"|"BRIDGE_STACK"\)? or "|conf\("BRIDGE_STACK", "|"devtools-stacks", "oh-telegram"')
    for rel in readers:
        with open(os.path.join(conftest.REPO_ROOT, rel), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        for number, line in enumerate(lines, 1):
            if line.lstrip().startswith("#") or "`" in line or not spelled.search(line):          # a comment or a docstring's prose is the repo rule's
                continue
            # Only the DEFAULTS may spell the name: the constants the helpers hold, and the two copies of it that cannot import the helper.
            assert holders.search(line), "%s:%d %s" % (rel, number, line.strip())


# ------------------------------------------------------------------------------------------------ the repository's literals

def _git_tree(tmp_path, files):
    tree = tmp_path / "repo"
    for rel, text in files.items():
        _write(tree, rel, text)
    subprocess.run(["git", "init", "-q", str(tree)], check=True)
    subprocess.run(["git", "-C", str(tree), "add", "-A"], check=True)
    return tree


FILES = {
    "devtools-stacks/oh-telegram/compose.yaml": COMPOSE,
    "devtools-stacks/oh-telegram/bridge.py": '"""oh-telegram - a bridge."""\n',
    "devtools-stacks/oh-telegram/data/state.json": '{"paired": []}\n',
    "devtools-stacks/host-scripts/rigconf.py": 'BRIDGE_STACK_DEFAULT = "oh-telegram"\nSRC = "/opt/stacks/oh-telegram/.env"\nIMG = "oh-telegram-oh-telegram"\nNET = "oh-telegram_default"\n',
    "devtools-stacks/host-scripts/x": "docker exec oh-telegram python3 /data/tools/x.py\n",
    "devtools-stacks/litellm/hooks.env": 'LEAD_CALLERS="rig-lead,oh-telegram-*"\n',
    "tests/test_alias.py": 'alias = "oh-telegram-1785886085"\nbare = "oh-telegram"\n',
    "docs/OPERATOR.md": "the stack `/opt/stacks/oh-telegram`, devtools-stacks/oh-telegram/bridge.py\n",
    "docs/TASKS/a.md": "---\nproject: free-llm-studio\n---\nevidence: oh-telegram restarted 52 times\n",
    "docs/TASKS/done/b.md": "oh-telegram\n",
    "log.md": "oh-telegram\n",
    "rig/.applied-patch.py": "P = '/opt/stacks/oh-telegram'\n",
    "core/litellm/lane_wait.py": "# the bridge key `oh-telegram-*`, container oh-telegram\n",
    "devtools-stacks/inventory-devtools.json": '{"containers": [{"name": "oh-telegram"}]}\n',
    "README.md": "the product free-llm; nothing about a bridge\n",
}


def test_repo_renames_the_live_literals_moves_the_folder_and_keeps_history_core_and_the_key_alias(tmp_path):
    tree = _git_tree(tmp_path, FILES)
    os.chmod(os.path.join(str(tree), "devtools-stacks/host-scripts/x"), 0o755)
    mod = _bridge()
    assert mod.repo_main(["--tree", str(tree)]) == 1, "a dry run says changes are due"
    assert all(_read(tree, rel) == text for rel, text in FILES.items()) and os.path.isdir(str(tree / "devtools-stacks/oh-telegram")), "and writes nothing"
    assert mod.repo_main(["--tree", str(tree), "--apply"]) == 0
    assert not os.path.lexists(str(tree / "devtools-stacks/oh-telegram")), "the repo folder moved, untracked or not"
    assert _read(tree, "devtools-stacks/studio-bridge/compose.yaml") == (
        COMPOSE.replace("  oh-telegram:\n", "  studio-bridge:\n").replace("container_name: oh-telegram", "container_name: studio-bridge")
        .replace("# oh-telegram and", "# studio-bridge and"))
    assert _read(tree, "devtools-stacks/studio-bridge/data/state.json") == '{"paired": []}\n'
    assert _read(tree, "devtools-stacks/studio-bridge/bridge.py") == '"""studio-bridge - a bridge."""\n'
    assert _read(tree, "devtools-stacks/host-scripts/rigconf.py") == ('BRIDGE_STACK_DEFAULT = "studio-bridge"\nSRC = "/opt/stacks/studio-bridge/.env"\n'
                                                                       'IMG = "studio-bridge-studio-bridge"\nNET = "studio-bridge_default"\n')
    assert os.stat(str(tree / "devtools-stacks/host-scripts/x")).st_mode & 0o111, "the file keeps its mode"
    assert _read(tree, "devtools-stacks/host-scripts/x") == "docker exec studio-bridge python3 /data/tools/x.py\n"
    assert _read(tree, "devtools-stacks/litellm/hooks.env") == FILES["devtools-stacks/litellm/hooks.env"], "the LiteLLM key alias prefix stays"
    assert _read(tree, "tests/test_alias.py") == 'alias = "oh-telegram-1785886085"\nbare = "studio-bridge"\n'
    assert _read(tree, "docs/OPERATOR.md") == "the stack `/opt/stacks/studio-bridge`, devtools-stacks/studio-bridge/bridge.py\n"
    for rel in ("docs/TASKS/a.md", "docs/TASKS/done/b.md", "log.md", "rig/.applied-patch.py", "core/litellm/lane_wait.py",
                "devtools-stacks/inventory-devtools.json", "README.md"):
        assert _read(tree, rel) == FILES[rel], rel
    assert mod.repo_main(["--tree", str(tree)]) == 0, "nothing left to rename"


def test_the_inventory_counts_every_file_by_class(tmp_path, capsys):
    tree = _git_tree(tmp_path, dict(FILES, **{"devtools-stacks/host-scripts/y.py": "import rigconf\nD = rigconf.bridge_dir('.env')  # was oh-telegram\n"}))
    assert _bridge().inventory_main(["--tree", str(tree), "--list"]) == 0
    said = capsys.readouterr().out
    assert "inventory: history 5, pinned 1, alias 1, reader 2, literal 5" in said, said
    assert "2 reader file(s) also carry a literal" in said


PROCEDURE_PENDING = ()          # files rig-ship installs by another procedure that keep the old name until it can settle them


def test_no_old_bridge_literal_outside_history_once_the_window_has_run(monkeypatch, tmp_path):
    """The acceptance's grep test. Before the window it checks that `repo` finds the readers and literals it must flip; after it (the window's
    commit makes the new name the code default) it fails on any old literal left outside history, the pinned core and the key alias."""
    monkeypatch.delenv("BRIDGE_STACK", raising=False)
    monkeypatch.setattr(rigconf, "CONF", str(tmp_path / "rig.conf"))
    mod = _bridge()
    plan = mod.repo_plan(conftest.REPO_ROOT)
    if rigconf.bridge_stack() == NEW:
        assert set(plan) - set(PROCEDURE_PENDING) == set(), "old literals of the bridge's name left: %s" % sorted(plan)
        assert not mod.folder_due(conftest.REPO_ROOT), "devtools-stacks/oh-telegram/ is still there"
        return
    assert "devtools-stacks/host-scripts/rigconf.py" in plan and "devtools-stacks/rig-core/rigcore/common/config.py" in plan
    assert not any(rel.startswith(("docs/TASKS/", "docs/research/", "log.md", "rig/applied/", "core/")) for rel in plan)
    assert not any(rel.startswith("devtools-stacks/litellm/hooks.env") for rel in plan), "the key alias prefix is never renamed"
    pytest.skip("before the window: %d live file(s) still name the bridge `oh-telegram` (rig/rig-rename-bridge repo lists them)" % len(plan))


def test_the_tool_reads_the_stack_through_the_kit_and_rigconf_and_spells_no_other_path():
    text = open(BRIDGE, encoding="utf-8").read()
    assert 'STACKS = "/opt/stacks"' in text and "kit().STACK_FILES" in text and "layout().on(" in text
    for forbidden in ("/mnt/mega", "/opt/data", "free-llm-studio/"):
        assert forbidden not in text.replace("%s" % ROOT, ""), forbidden


def test_rig_ship_reads_the_renamed_repo_folder_as_the_same_files(monkeypatch):
    """The window's change set deletes `devtools-stacks/oh-telegram/*` and adds `devtools-stacks/studio-bridge/*`: a ship of it must not refuse the
    deletions, and the base of each new file is the old one."""
    import importlib.machinery
    import importlib.util
    monkeypatch.setenv("BRIDGE_STACK", NEW)
    loader = importlib.machinery.SourceFileLoader("rig_ship_bridge", os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"))
    ship = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(ship)
    old, new = "devtools-stacks/%s/" % OLD, "devtools-stacks/%s/" % NEW
    assert ship.counterparts(new + "bridge.py") == [old + "bridge.py"] and ship.counterparts(old + "compose.yaml") == [new + "compose.yaml"]
    assert ship.counterparts("devtools-stacks/host-scripts/ai") == []
    changes = [("D", old + "bridge.py"), ("A", new + "bridge.py"), ("D", old + "compose.yaml"), ("A", new + "compose.yaml"), ("D", old + "data/state.json")]
    here = {new + "bridge.py", new + "compose.yaml"}                              # the files that exist at the shipped commit
    plan = ship.build_plan(changes, moved_to=lambda p: next((c for c in ship.counterparts(p) if c in here), None))
    assert sorted(p for p, _why in plan.skips if p.startswith(old)) == [old + "bridge.py", old + "compose.yaml"]
    assert [p for p, _why in plan.refusals if p.startswith(old)] == [old + "data/state.json"], "a file the new folder lacks is still refused: nothing is lost silently"
    assert ship.BRIDGE_LIVE == "/opt/stacks/studio-bridge/bridge.py" and ship.resolve(new + "bridge.py").targets[0].live == ship.BRIDGE_LIVE
