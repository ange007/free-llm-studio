"""Tier 2: the pilot's one write through the cut-over window, over HTTP - `POST /api/dash/add-task` on a cut-over project.

The stage-1 window taught the runbook's one rule (2026-11-30, step 3 and step 9): the two `verdicts` maps of a cut-over window
belong to the same verdure only when taken at the same temperature, and the only write the cut-over leaves to the panel is
one proposal through the real HTTP door. This test drives that write through the real HTTP door itself, and takes the two
maps at the temperature the runbook asks for, cold and dry, around the real cutover and rollback doors.

The fixture world mirrors the pilot project `components/vue-edit-form-inputs`: a component-shaped project (`package.json` with a
`lint` script, `src/components/inputs/number/index.vue`, tasks with the pilot's own `check: npm run lint`), one git repository on
`master`, its task store replayed level with the base (step 3), and a rig.conf of this test's own (the live host's `/etc/rig.conf`
names this project by name too, and this fixture carries that name as well - the test's own conf is the only shield of the
before-cutover state).

What it proves, over the real HTTP boundary of the panel's own write door:
* the open tasks' verdicts, taken cold and dry on both sides of the cutover, are exactly equal - the cutover moved the base
  head, not the check's inputs - and the window's write (the new proposal) changes neither the maps nor the check;
* a `strict` `dry_run` `POST /api/dash/add-task` over HTTP writes nothing and answers the id the write would have used;
* the real `POST /api/dash/add-task` on a cut-over project is ONE store commit of ONE new proposal (+1 on the Proposals
  page, disk bytes == the store's, the base HEAD and index unmoved);
* the rollback keeps the proposal (in the store) and puts the tasks back on the base branch (base mode back, history still
  read from the store).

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


class _NoRunner:
    """The ServerKit boundary of `onbase`, recording every call a cold dry pass would make: it makes none."""

    def __init__(self):
        self.calls = []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        return None


def _git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root)] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s: %s" % (" ".join(args), done.stderr)
    return done.stdout.strip()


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
    done = rp.replay(str(root))
    assert done["commits"] == 1 and not done["why"], done
    return root


def _open_texts(root):
    """Every open task of the fixture, by task id, at the text the base holds."""
    folder = root / "docs" / "TASKS"
    return {entry.name[:-3]: entry.read_text(encoding="utf-8") for entry in sorted(folder.glob("*.md"))}


def _verdicts(root, texts, onbase):
    """The dispatcher's own answer per open task, cold and dry: no runner is asked, no record is kept, `mark` is the check's
    class for a bare suite (`regression`) - the temperature the runbook asks both sides of the window to be taken at."""
    out = {}
    for task in sorted(texts):
        cache = {}
        code, _why, mark = onbase.dispatch_verdict(PROJECT, str(root), texts[task], cache, False)
        out["%s/%s" % (PROJECT, task)] = ["eligible" if not code else "other", code, mark]
        assert cache == {}, "a cold dry pass keeps no record of its own"
    return out


def _task_form(**more):
    """The panel's add-task form, as the pilot's task asks for it: a task the rig can carry out alone, through the readiness check."""
    body = {"project": PROJECT, "title": TITLE, "goal": "Two owners typing the same title in the panel file the same task twice.",
            "acceptance": "the same title filed twice is one proposal on the Proposals page",
            "severity": "minor", "strict": True,
            "fields": {"check": "npm run lint", "files": "src/components/inputs/number/index.vue",
                       "evidence": ["src/components/inputs/number/index.vue"], "generated_by": "split"}}
    body.update(more)
    return body


def _proposed(rs, base_url):
    rs._CACHE.clear()                                      # a page read is a page read: no stale cache between the reads of the window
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
def pilot(review_server_live, tmp_path, monkeypatch):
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


def test_the_open_tasks_verdicts_are_taken_symmetrically_across_the_window(pilot):
    _url, _token, _rs, root, cli, conf = pilot
    tf, ts, rp, onbase = _mods()
    texts = _open_texts(root)
    assert sorted(texts) == sorted((BLUR, PASTE)), texts
    sk = _NoRunner()
    onbase._serverkit.sk_call = sk
    base_before = _git(root, "rev-parse", "HEAD")
    before = _verdicts(root, texts, onbase)
    assert sk.calls == [], "a cold dry pass asks no runner"
    assert cli.main(["cutover", str(root)]) == 0
    base_after = _git(root, "rev-parse", "HEAD")
    after = _verdicts(root, texts, onbase)
    assert sk.calls == [], "the after side of the window is asked no runner either"
    assert base_before != base_after, "the cutover's own commit must move the base head"
    assert before == after, (before, after)
    assert all(entry == ["eligible", "", "regression"] for entry in before.values()), before
    for task, text in texts.items():
        assert ts.store_read(str(root), "docs/TASKS/%s.md" % task)[1] == text, "the copy on disk is what the base held"
        assert (root / "docs" / "TASKS" / ("%s.md" % task)).read_text(encoding="utf-8") == text, "the store holds the base's bytes"
    assert tf.place_rev(str(root), "master") == tf.TASKS_REF and tf.history_rev(str(root)) == tf.TASKS_REF


def test_a_strict_dry_run_over_http_writes_nothing(pilot):
    _url, token, rs, root, cli, conf = pilot
    tf, ts, rp, onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    answer = _proposed(rs, _url)
    assert answer["total"] == 0, answer
    before_tip, before_log = ts.tip(str(root)), ts.store_log(str(root))
    state = _base_state(root)

    status, body = controls._post(_url, "/api/dash/add-task", _task_form(dry_run=True), token)
    assert status == 200 and body["ok"] and body["dry_run"] is True, body
    assert body["id"] == NEW_ID, body
    assert body["path"] == NEW_REL and body["findings"] == [], body
    assert ts.tip(str(root)) == before_tip and len(ts.store_log(str(root))) == len(before_log), "a dry run wrote no store commit"
    assert not (root / NEW_REL).exists(), "a dry run wrote no task file"
    assert _proposed(rs, _url) == answer, "a dry run changed nothing the Proposals page reads"
    assert _base_state(root) == state, "a dry run changed nothing in the canonical tree"


def test_the_add_task_post_over_http_is_one_store_commit_and_the_base_does_not_move(pilot):
    _url, token, rs, root, cli, conf = pilot
    tf, ts, rp, onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    before_tip = ts.tip(str(root))
    before_log = ts.store_log(str(root))
    state = _base_state(root)
    proposed_before = _proposed(rs, _url)["total"]

    status, body = controls._post(_url, "/api/dash/add-task", _task_form(), token)
    assert status == 200 and body["ok"], body
    assert body["id"] == NEW_ID and body["path"] == NEW_REL and body["findings"] == [], body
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
    assert laid["written"] == [], laid
    assert laid["restored"] == [] and laid["outside"] == [] and laid["extra"] == [], laid
    answer = _proposed(rs, _url)
    assert answer["total"] == proposed_before + 1, answer
    found = {row["id"]: row for entry in answer["projects"] for row in entry["tasks"]}
    assert NEW_ID in found, answer
    assert found[NEW_ID]["title"] == TITLE, found[NEW_ID]


def test_the_rollback_keeps_the_new_proposal_and_the_tasks_go_back_on_the_branch(pilot):
    _url, token, rs, root, cli, conf = pilot
    tf, ts, rp, onbase = _mods()
    assert cli.main(["cutover", str(root)]) == 0
    before_tip = ts.tip(str(root))
    status, body = controls._post(_url, "/api/dash/add-task", _task_form(), token)
    assert status == 200 and body["ok"], body
    tip = ts.tip(str(root))
    assert tip != before_tip, "the proposal is in the store before the window closes"

    head = _git(root, "rev-parse", "HEAD")
    assert cli.main(["rollback", str(root)]) == 0
    assert _git(root, "rev-parse", "HEAD") != head, "the rollback put the tasks back on the base branch"
    assert _git(root, "log", "-1", "--format=%s") == "tasks back on the branch", "the rollback's own commit"

    assert ts.tip(str(root)) == tip, "the rollback does not touch the store: the proposal keeps its history"
    assert not tf.cut_over(str(root)), "base mode is back"
    assert tf.place_rev(str(root), "master") == "master"
    assert tf.history_rev(str(root)) == tf.TASKS_REF, "the history keeps being read from the store after the rollback"

    tracked = sorted(_git(root, "ls-files", "docs/TASKS").split())
    assert tracked == sorted(["docs/TASKS/%s.md" % task for task in _open_texts(root)] + [NEW_REL, "docs/TASKS/proposed/.gitkeep"]), tracked
    assert (root / NEW_REL).is_file(), "the proposal comes back on the branch too, as the store's copy"
    blob, text = ts.store_read(str(root), NEW_REL)
    assert (root / NEW_REL).read_text(encoding="utf-8") == text, "the rollback writes the store's tip, not an older copy"
    assert "/docs/TASKS/" not in (root / ".gitignore").read_text(encoding="utf-8"), "the ignore line is taken back off"
    assert rigconf.get("RIG_TASKS_STORE_PROJECTS") in ("", str(root)), rigconf.get("RIG_TASKS_STORE_PROJECTS")
    assert str(PROJECT) in rigconf.get("RIG_TASKS_HISTORY_PROJECTS") or str(root) in rigconf.get("RIG_TASKS_HISTORY_PROJECTS"), rigconf.get(
        "RIG_TASKS_HISTORY_PROJECTS")
    assert _proposed(rs, _url)["total"] == 1, "the rollback keeps the proposal readable: the same task it filed"
