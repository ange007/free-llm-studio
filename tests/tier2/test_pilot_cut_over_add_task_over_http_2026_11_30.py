"""Tier 2: the pilot's one write through the cut-over window, over HTTP - `POST /api/dash/add-task` on a cut-over project.

The stage-1 window taught the runbook's one rule (2026-11-30, step 3 and step 9): the two `verdicts` maps of a cut-over window
belong to the same measure only when taken at the same temperature - `tests/test_cut_over_verdicts_taken_symmetrically_2026_11_30.py`
carries that rule - and the only write the cut-over leaves to the panel is one proposal through the real HTTP door. This test drives
that write through the door itself, around the real cutover and rollback doors of the runbook, and says what one store commit is made
of and what it leaves alone.

The fixture world mirrors the pilot project `components/vue-edit-form-inputs`: a component-shaped project (`package.json` with a
`lint` script, `src/components/inputs/number/index.vue`, tasks with the pilot's own `check: npm run lint`), one git repository on
`master`, its task store replayed level with the base (step 3), and a rig.conf of this test's own (the live host's `/etc/rig.conf`
names this project by name too, and this fixture carries that name as well - the test's own conf is the only shield of the
before-cutover state). The two files the panel and the CLI read first (`BRIDGE_ENV`, `LITELLM_KEY_FILE`) point at a file of this
test's own, so nothing a host keeps is opened, and the git environment a process may inherit (`GIT_DIR`, `GIT_WORK_TREE`,
`GIT_INDEX_FILE`) is cleared before the fixture's first `git init`: every git the door, the CLI and the HTTP thread runs lands in
this fixture and in no other tree.

What it proves, over the real HTTP boundary of the panel's own write door:
* a `strict` `dry_run` `POST /api/dash/add-task` over HTTP writes nothing and answers the id the real write would have used;
* the real `POST /api/dash/add-task` on a cut-over project is ONE store commit of ONE new proposal (a GET of the Proposals page
  afterwards, with no cache cleared by hand - the write dropped its own - says +1), the base HEAD, its index and the checkout's
  dirt as they were, and the copy on disk the store's own bytes;
* the rollback keeps the proposal (in the store, and committed on the base branch from the store's blob) and puts the tasks back
  on the base branch (base mode back, history still read from the store).

The rigcore modules are imported inside the fixture and the tests, not at module level: the fixture's `review_server_live`
purges and re-imports the package, and a module-level binding would hold a stale generation for the whole module.
"""
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys

import pytest

import rigconf
import test_panel_controls_api as controls
from conftest import get_json, root_conftest


PROJECT = "components/vue-edit-form-inputs"            # the pilot's project name; the fixture carries it on purpose, the conf is the shield
BLUR = "vue-edit-form-inputs-11-blur-keeps-the-sign"
PASTE = "vue-edit-form-inputs-12-paste-keeps-leading-zero"
NEW_ID = "vue-edit-form-inputs-13-audit-duplicate-tasks-while-typing"
NEW_REL = "docs/TASKS/proposed/%s.md" % NEW_ID
TITLE = "Audit duplicate tasks while typing"


def _git(root, *args):
    """`controls._git` with its trailing newline stripped: this test compares git's words."""
    return controls._git(root, *args).strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _task_text(task_id, title, work):
    return ("---\nid: %s\nproject: %s\nseverity: minor\nfiles: src/components/inputs/number/index.vue\ncheck: npm run lint\n"
            "generated_by: split\nacceptance: \"the check passes\"\n---\n\n# %s\n\n%s\n" % (task_id, PROJECT, title, work))


def _mods():
    """The one rigcore generation a fixture run is in: the fresh one the purged-and-reimported package stands on."""
    import rigcore.common.taskfile as tf
    import rigcore.common.taskstore as ts
    import rigcore.common.taskreplay as rp
    import rigcore.onbase as onbase
    return tf, ts, rp, onbase


def _world(tmp_path):
    """The fixture project of the run: a component-shaped project on `master` with two open tasks, its store replayed (step 3)."""
    tf, _ts, rp, _onbase = _mods()
    root = tmp_path / "projects" / PROJECT
    _write(root / "package.json", json.dumps({"name": "vue-edit-form-inputs", "scripts": {"lint": "eslint ."}}, indent=2) + "\n")
    _write(root / "src" / "components" / "inputs" / "number" / "index.vue", "<!-- the number input -->\n")
    _write(root / "docs" / "TASKS" / (BLUR + ".md"), _task_text(BLUR, "Blur keeps the sign", "Keep the sign on blur.\n"))
    _write(root / "docs" / "TASKS" / (PASTE + ".md"), _task_text(PASTE, "Paste keeps the leading zero", "Keep the zero on paste.\n"))
    _write(root / "docs" / "TASKS" / "proposed" / ".gitkeep", "")
    _write(root / ".freellm" / "branch", "master\n")
    _write(root / ".gitignore", "node_modules/\n")
    for args in (("init", "-q", "-b", "master"), ("config", "user.email", "t@example.com"), ("config", "user.name", "t"),
                 ("add", "-A"), ("commit", "-q", "-m", "the project's base")):
        _git(root, *args)
    assert os.path.realpath(_git(root, "rev-parse", "--show-toplevel")) == os.path.realpath(str(root)), "the fixture's own repository is where git is - no GIT_DIR of the process survives"
    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done
    return root


def _open_texts(root):
    """Every open task of the fixture, by task id, at the text the base holds."""
    folder = root / "docs" / "TASKS"
    return {entry.name[:-3]: entry.read_text(encoding="utf-8") for entry in sorted(folder.glob("*.md"))}


def _task_form(**more):
    """The panel's add-task form, as the pilot's task asks for it: a task the rig can carry out alone, through the readiness check."""
    body = {"project": PROJECT, "title": TITLE, "goal": "Two owners typing the same title in the panel file the same task twice.",
            "acceptance": "the same title filed twice is one proposal on the Proposals page",
            "severity": "minor", "strict": True,
            "fields": {"check": "npm run lint", "files": "src/components/inputs/number/index.vue",
                       "evidence": ["src/components/inputs/number/index.vue"], "generated_by": "split"}}
    body.update(more)
    return body


def _proposed(base_url):
    """A GET of the Proposals page as a reader sees it: no cache clearing by hand, the write's own cache drop did that."""
    return get_json(base_url, "/api/dash/proposed")[1]


def _base_state(root):
    """(HEAD, the tree of the index, the porcelain status): what a store write must not move."""
    return (_git(root, "rev-parse", "HEAD"), _git(root, "write-tree"), _git(root, "status", "--porcelain"))


def _cat_blob(root, sha):
    """The bytes of one blob of the project's repository (the store's own bytes, at the store's tip)."""
    return subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root), "cat-file", "blob", str(sha)),
                           capture_output=True, timeout=60).stdout


SCRIPT = os.path.join(root_conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-taskstore")


def _load_cli():
    """The `rig-taskstore` CLI door of the pilot's runbook, loaded beside the live server's own rigcore generation.

    NOT `root_conftest._load_module_from_path`: that purges rigcore and re-imports it, and the purge would leave the
    live server's request handlers holding one generation while this module's own rigcore imports took a second,
    never-bound one - `proposed_answer()`'s own lazy `import rigcore.panel.stores` then resolves after the purge and
    raises "bind() has not run yet" in the server thread. The door the runbook names, loaded with the same modules
    the server is serving on, is the pilot's door as it really behaves on the host.
    """
    name = "rig_taskstore_cli"
    sys.modules.pop(name, None)
    loader = importlib.machinery.SourceFileLoader(name, SCRIPT)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


@pytest.fixture
def shim(tmp_path, monkeypatch):
    """The two files the panel and the CLI read first, and the git env a process may inherit: a fixture path and none of it.

    `BRIDGE_ENV` and `LITELLM_KEY_FILE` default to the host's own stack (a host's telegram bridge and the gateway's key file); pointed at a
    file of this test's own, a page or a door answers from the fixture and reads no key. The repository-local git env is cleared before the
    fixture's first `git init`: a `GIT_DIR` or `GIT_INDEX_FILE` in the process would send every git - the fixture's, the CLI door's and
    the HTTP thread's, all in this process or a child of it - to a tree the test does not own.
    """
    env_file = tmp_path / "bridge.env"
    env_file.write_text("TG_ALLOWED_CHATS=\n", encoding="utf-8")
    monkeypatch.setenv("BRIDGE_ENV", str(env_file))
    monkeypatch.setenv("LITELLM_KEY_FILE", str(env_file))
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(key, raising=False)
    return env_file


@pytest.fixture
def pilot(shim, review_server_live, tmp_path, monkeypatch):
    """The cut-over window on the add-task door: the panel live on a loopback port, the fixture project, the real CLI door."""
    base_url, token, rs, _fixtures = review_server_live
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    root = _world(tmp_path)
    tf, _ts, _rp, _onbase = _mods()
    rs.SNAP_DIR = str(tmp_path / "run-snapshots")
    rs._CACHE.clear()
    conf = tmp_path / "rig.conf"
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))       # every reader of the rig's own file takes this one
    for key in (tf.STORE_PROJECTS_KEY, tf.HISTORY_PROJECTS_KEY):
        monkeypatch.delenv(key, raising=False)
    cli = _load_cli()
    assert not tf.cut_over(str(root)), "the host's real /etc/rig.conf names this project by name: this test's own conf is the only shield"
    return base_url, token, rs, root, cli, conf


def test_a_strict_dry_run_over_http_writes_nothing(pilot):
    _url, token, rs, root, cli, conf = pilot
    tf, ts, _rp, _onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    answer = _proposed(_url)
    assert answer["total"] == 0, answer
    before_tip, before_log = ts.tip(str(root)), ts.store_log(str(root))
    state = _base_state(root)

    status, body = controls._post(_url, "/api/dash/add-task", _task_form(dry_run=True), token)
    assert status == 200 and body["ok"] and body["dry_run"] is True, body
    assert body["id"] == NEW_ID, "the dry run answers the id the real write would use, not a hint"
    assert body["path"] == NEW_REL and body["findings"] == [], body
    assert ts.tip(str(root)) == before_tip and len(ts.store_log(str(root))) == len(before_log), "a dry run wrote no store commit"
    assert not (root / NEW_REL).exists(), "a dry run wrote no task file"
    assert _proposed(_url) == answer, "a dry run changed nothing the Proposals page reads"
    assert _base_state(root) == state, "a dry run changed nothing in the canonical tree"


def test_the_add_task_post_over_http_is_one_store_commit_and_the_base_does_not_move(pilot):
    _url, token, rs, root, cli, conf = pilot
    _tf, ts, _rp, _onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    before_tip, before_log = ts.tip(str(root)), ts.store_log(str(root))
    state = _base_state(root)
    proposed_before = _proposed(_url)["total"]

    status, body = controls._post(_url, "/api/dash/add-task", _task_form(), token)
    assert status == 200 and body["ok"], body
    assert body["id"] == NEW_ID, "the id a strict run answers is the one the real write takes, as its dry run said"
    assert body["path"] == NEW_REL and body["findings"] == [], body
    tip = ts.tip(str(root))
    assert tip != before_tip, "the proposal committed into the store"
    assert len(ts.store_log(str(root))) == len(before_log) + 1, ts.store_log(str(root))
    assert _git(root, "rev-list", "--count", "%s..%s" % (before_tip, tip)) == "1", "ONE store commit per the door's shape"
    assert _git(root, "log", "-1", "--format=%s", tip) == "task: %s" % NEW_ID
    assert _git(root, "log", "-1", "--format=%an", tip) == "owner"
    rows = _git(root, "show", "--no-renames", "--name-status", "--format=", tip).splitlines()
    assert rows == ["A\t%s" % NEW_REL], rows
    blob, text = ts.store_read(str(root), NEW_REL)
    assert _cat_blob(root, blob) == (root / NEW_REL).read_bytes(), "the disk bytes are the store's bytes"
    assert (root / NEW_REL).read_text(encoding="utf-8") == text, "the copy on disk is the store's"

    assert _git(root, "rev-parse", "HEAD") == state[0], "the base branch did not move"
    assert _git(root, "write-tree") == state[1], "the index did not move"
    assert _git(root, "status", "--porcelain") == state[2], "the canonical tree did not move"

    laid = ts.sync(str(root))
    assert laid["written"] == [] and laid["restored"] == [] and laid["outside"] == [] and laid["extra"] == [], laid
    answer = _proposed(_url)
    assert answer["total"] == proposed_before + 1, "a page read after the write, with no cache cleared by hand: the write dropped it"
    found = {row["id"]: row for entry in answer["projects"] for row in entry["tasks"]}
    assert NEW_ID in found and found[NEW_ID]["title"] == TITLE, found


def test_the_rollback_keeps_the_new_proposal_and_the_tasks_go_back_on_the_branch(pilot):
    _url, token, rs, root, cli, conf = pilot
    tf, ts, _rp, _onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    before_tip = ts.tip(str(root))
    status, body = controls._post(_url, "/api/dash/add-task", _task_form(), token)
    assert status == 200 and body["ok"], body
    tip = ts.tip(str(root))
    assert tip != before_tip, "the proposal is in the store before the window closes"
    blob, text = ts.store_read(str(root), NEW_REL)

    head = _git(root, "rev-parse", "HEAD")
    assert cli.main(["rollback", str(root)]) == 0
    assert _git(root, "rev-parse", "HEAD") != head, "the rollback put the tasks back on the base branch"
    assert _git(root, "log", "-1", "--format=%s") == "tasks back on the branch", "the rollback's own commit"

    assert _git(root, "rev-parse", "HEAD:%s" % NEW_REL) == blob, "the committed proposal is the store's blob, not a rewrite of it"
    assert ts.tip(str(root)) == tip, "the rollback does not touch the store: the proposal keeps its history"
    assert not tf.cut_over(str(root)), "base mode is back"
    assert tf.place_rev(str(root), "master") == "master"
    assert tf.history_rev(str(root)) == tf.TASKS_REF, "the history keeps being read from the store after the rollback"

    tracked = sorted(_git(root, "ls-files", "docs/TASKS").split())
    assert tracked == sorted(["docs/TASKS/%s.md" % task for task in _open_texts(root)] + [NEW_REL, "docs/TASKS/proposed/.gitkeep"]), tracked
    assert (root / NEW_REL).is_file(), "the proposal comes back on the branch too, as the store's copy"
    assert (root / NEW_REL).read_text(encoding="utf-8") == text, "the rollback writes the store's tip, not an older copy"
    assert "/docs/TASKS/" not in (root / ".gitignore").read_text(encoding="utf-8"), "the ignore line is taken back off"
    assert rigconf.get("RIG_TASKS_STORE_PROJECTS") in ("", str(root)), rigconf.get("RIG_TASKS_STORE_PROJECTS")
    assert str(PROJECT) in rigconf.get("RIG_TASKS_HISTORY_PROJECTS") or str(root) in rigconf.get("RIG_TASKS_HISTORY_PROJECTS"), rigconf.get(
        "RIG_TASKS_HISTORY_PROJECTS")
    assert _proposed(_url)["total"] == 1, "the rollback keeps the proposal readable: the same task it filed"
