"""Tier 2: a NEW project starts on the task store, and its first task over HTTP (2026-11-30) - the panel's `create` door and the first write it takes.

A project the panel makes now starts on the task store (`refs/rig/tasks`), the way `rig-taskstore cutover` leaves an existing one: no
`docs/TASKS/.gitkeep` tracked, `/docs/TASKS/` ignored and ONE empty root commit in the store. The DIFFERENCE from a cut-over project is the
door it says so by: a NEW project carries its own declaration - `.freellm/taskstore`, a tracked file whose first line is the word `store`
(`taskfile.MARKER`, `taskfile.cut_over` the one reader) - and NOTHING is written in `RIG_TASKS_STORE_PROJECTS`. So an environment captured when
the panel started cannot route a new project, two creates cannot lose each other's list entry, and a host that never heard of this rig routes
the same way.

The declaration has to survive the tree it lives in, so this test measures it the way the operator will meet it:
  * it is read from a COMMIT (`git show HEAD:<path>` of the MAIN tree), never from the working copy - a stray edit, a staged `git rm`, a MEGA
    sync or a restore of an older copy leaves the routing alone, and a file nobody committed says nothing;
  * it rides the repositories themselves: a clone reads the store too, while the store ref (`refs/rig/tasks`) does not ride a clone at all -
    which is why the declaration is a tracked file and not a git `config` entry or a new ref;
  * a room branch's own committed removal of it does not move the project, because the main tree answers for the project.

The create itself is built OUTSIDE discovery and published in one step: everything is made in a hidden `.name.<random>.tmp` staging directory
under the projects root (a dot-directory is no project), the name is then claimed with one `mkdir` that cannot pass over anything and the
staging is renamed into that claim. So the final path is not there and then it is whole, a write that arrives before the publish is refused as
an unknown project, and a step that breaks removes the staging this call made and leaves nothing else.

The rig.conf of this fixture is the test's own (a shim, as in `test_pilot_cut_over_add_task_over_http`): the host's real /etc/rig.conf is never
read and never written, and for a new project it is never written by the panel either - the file stays empty and its setting stays unset.
`BRIDGE_ENV` and `LITELLM_KEY_FILE` point at a file of the test's own, so nothing a host keeps is opened, and the git environment a process may
inherit is cleared before the fixture's first `git init`. The rigcore modules are imported inside the fixture and the tests, not at module level:
`review_server_live` purges and re-imports the package.
"""
import os
import subprocess
import threading

import pytest

import rigconf
import test_panel_controls_api as controls
from conftest import get_json


NAME = "shop-api"                                    # the new project's name: one word, the panel's rule
OTHER = "shop-web"                                   # a second new project, made at the same moment as the first
DEMO = "demo"                                        # a project that already exists: its tasks stay on the base branch
NEW_REL = "docs/TASKS/proposed/%s.md"
TITLE = "Ship the first page"
MARKER_REL = ".freellm/taskstore"                   # the project's own declaration (`taskfile.MARKER`), as a repo-relative path
STORE_WORD = "store"                                # the first line that says the tasks live in the store


def _git(root, *args):
    return controls._git(root, *args).strip()


def _task_form(**more):
    body = {"project": NAME, "title": TITLE, "goal": "The project is empty: its first page has to be said somewhere.",
            "acceptance": "the README holds the task file's id: tests/test_first.py passes",
            "severity": "minor", "fields": {"files": "README.md", "evidence": ["README.md"], "generated_by": "owner"}}
    body.update(more)
    return body


def _base_state(root):
    return (_git(root, "rev-parse", "HEAD"), _git(root, "write-tree"), _git(root, "status", "--porcelain"))


def _cat_blob(root, sha):
    import subprocess
    return subprocess.run(("git", "-c", "safe.directory=*", "-C", str(root), "cat-file", "blob", str(sha)),
                          capture_output=True, timeout=60).stdout


@pytest.fixture
def shim(tmp_path, monkeypatch):
    env_file = tmp_path / "bridge.env"
    env_file.write_text("TG_ALLOWED_CHATS=\n", encoding="utf-8")
    monkeypatch.setenv("BRIDGE_ENV", str(env_file))
    monkeypatch.setenv("LITELLM_KEY_FILE", str(env_file))
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        monkeypatch.delenv(key, raising=False)
    return env_file


@pytest.fixture
def world(shim, review_server_live, tmp_path, monkeypatch):
    base_url, token, rs, _fixtures = review_server_live
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    rs.SNAP_DIR = str(tmp_path / "run-snapshots")
    rs._CACHE.clear()
    conf = tmp_path / "rig.conf"
    conf.write_text("", encoding="utf-8")
    monkeypatch.setenv("RIG_CONF", str(conf))
    monkeypatch.setattr(rigconf, "CONF", str(conf))       # every reader of the rig's own file takes this one
    import rigcore.common.taskfile as _tf
    for key in (_tf.STORE_PROJECTS_KEY, _tf.HISTORY_PROJECTS_KEY):
        monkeypatch.delenv(key, raising=False)
    assert not _tf.cut_over(str(tmp_path / "projects" / NAME)), "no marker and no list entry: the new project is not on the store yet"
    assert os.listdir(str(tmp_path / "projects")) == [], "the fixture's projects root starts empty"
    return base_url, token, rs, tmp_path, conf


def test_the_preview_of_a_new_project_shows_the_store_and_writes_nothing(world):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    assert status == 200 and shown["ok"], shown
    plan = shown["plan"]
    assert [f["path"] for f in plan["files"]] == ["README.md", ".gitignore", MARKER_REL], plan["files"]
    assert plan["store"] is True and not (root / NAME).exists() and os.listdir(str(root)) == [], "a preview writes nothing"

    import rigcore.common.newproject as _np
    branch_mode = _np.plan(str(root), NAME, known=rs.known_projects(), store=False)
    assert [f["path"] for f in branch_mode["files"]] == ["README.md", ".gitignore", "docs/TASKS/.gitkeep"], branch_mode
    assert plan["digest"] != branch_mode["digest"], "what the owner was shown is bound to what the create does"
    assert [f["path"] for f in _np.plan(str(root), NAME, known=rs.known_projects())["files"]] == ["README.md", ".gitignore", "docs/TASKS/.gitkeep"], "the default stays the branch mode"


def test_the_create_publishes_the_projects_own_declaration_and_one_store_commit(world):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    status, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)
    assert status == 200 and made["ok"] and made["store"] is True, made

    import rigcore.common.taskfile as _tf
    import rigcore.common.taskstore as _ts
    project = tmp_path / "projects" / NAME
    assert _tf.cut_over(str(project)) and _tf.place_rev(str(project), "main") == _tf.TASKS_REF, "the project reads its tasks from the store"
    assert _tf.is_task_project(str(project)), "discovery finds the store ref, not a tracked placeholder"
    assert _ts.tip(str(project)) != "", "the store exists before the first task"
    assert _git(project, "rev-list", "--count", "refs/rig/tasks") == "1", "ONE store commit is made of it: the init's"
    assert _git(project, "log", "-1", "--format=%s", "refs/rig/tasks") == "task store"
    assert _git(project, "log", "-1", "--format=%an|%s") == "owner|project: %s" % NAME, "the base branch's own first commit"
    assert sorted(_git(project, "ls-files").split()) == [".freellm/taskstore", ".gitignore", "README.md"], "no placeholder is tracked"
    assert not (project / "docs" / "TASKS").exists(), "nothing is written on disk for an empty store"
    assert "/docs/TASKS/" in (project / ".gitignore").read_text(encoding="utf-8"), "the store's path is ignored"
    assert (project / MARKER_REL).read_text(encoding="utf-8") == STORE_WORD + "\n", "the declaration's bytes"
    assert (project / MARKER_REL).read_text(encoding="utf-8").splitlines()[0] == STORE_WORD
    # the declaration is committed, never the working copy: a stray edit leaves the routing alone
    (project / MARKER_REL).write_text("branch\n", encoding="utf-8")
    assert _tf.cut_over(str(project)), "an uncommitted edit of the marker does not move the project"
    (project / MARKER_REL).write_text(STORE_WORD + "\n", encoding="utf-8")

    # the rig's list holds no name of it: nothing global was written
    assert conf.read_text(encoding="utf-8") == "", "the panel never wrote the rig's own file for a new project"
    assert rigconf.get(_tf.STORE_PROJECTS_KEY) == "", "the store-projects setting stays unset, no global door was opened"
    assert NAME in rs.known_projects(), "the rest of the panel sees the new project at once"


def test_the_declaration_is_read_from_the_commit_and_rides_a_clone_and_a_room_branch_cannot_move_it(world):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    status, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)
    assert status == 200 and made["ok"], made
    project = tmp_path / "projects" / NAME

    # a staged removal that is never committed does not move the project
    import subprocess
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(project), "rm", "-q", "--", MARKER_REL), check=True, timeout=30)
    import rigcore.common.taskfile as _tf
    assert _tf.cut_over(str(project)), "a staged `git rm` of the marker does not move the project"
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(project), "reset", "-q", "HEAD"), check=True, timeout=30)
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(project), "checkout", "--", MARKER_REL), check=True, timeout=30)

    # the declaration rides a clone (a tracked file), the store ref does not - which is why it is a file and not a ref
    clone = tmp_path / "clone"
    subprocess.run(("git", "clone", "-q", str(project), str(clone)), check=True, timeout=60)
    assert _tf.cut_over(str(clone)), "a clone reads the store too, by the file it carries"
    assert MARKER_REL in _git(clone, "ls-files").split(), "the declaration is tracked, so it travels"
    assert not _tf.rev_resolves(str(clone), _tf.TASKS_REF), "the store ref does not ride a clone - it is not a branch"

    # a room branch's own committed removal of the marker does not move the project: the main tree answers for it
    room = tmp_path / "room-wt"
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(project), "worktree", "add", "-q", "-b", "room/x", str(room)),
                   check=True, timeout=60)
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(room), "-c", "user.name=t", "-c", "user.email=t@example.com", "rm", "-q", MARKER_REL),
                   check=True, timeout=30)
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(room), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "room: no marker"),
                   check=True, timeout=60)
    assert _tf.cut_over(str(room)), "the room branch's own commit does not move the project, the main tree answers for it"
    subprocess.run(("git", "-c", "safe.directory=*", "-C", str(project), "worktree", "remove", "-f", str(room)), check=True, timeout=60)


def test_the_first_task_over_http_is_exactly_one_store_commit_and_the_base_does_not_move(world):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects" / NAME
    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)

    import rigcore.common.taskstore as _ts
    before_tip, before_log, state = _ts.tip(str(root)), _ts.store_log(str(root)), _base_state(root)

    status, body = controls._post(base_url, "/api/dash/add-task", _task_form(), token)
    assert status == 200 and body["ok"] and body.get("dry_run") is not True, body
    task_id = body["id"]
    assert task_id.startswith("%s-1-" % NAME), task_id
    rel = NEW_REL % task_id

    tip = _ts.tip(str(root))
    assert tip != before_tip and len(_ts.store_log(str(root))) == len(before_log) + 1, _ts.store_log(str(root))
    assert _git(root, "rev-list", "--count", "%s..%s" % (before_tip, tip)) == "1", "exactly ONE store commit per the door's shape"
    assert _git(root, "log", "-1", "--format=%s", tip) == "task: %s" % task_id
    assert _git(root, "log", "-1", "--format=%an", tip) == "owner"
    assert _git(root, "show", "--no-renames", "--name-status", "--format=", tip).splitlines() == ["A\t%s" % rel]
    blob, text = _ts.store_read(str(root), rel)
    assert _cat_blob(root, blob) == (root / rel).read_bytes(), "the disk bytes are the store's bytes"
    assert (root / rel).read_text(encoding="utf-8") == text, "the copy on disk is the store's"

    assert _base_state(root) == state, "the base HEAD, its index and the checkout's dirt are as they were"
    assert _git(root, "rev-list", "--count", "HEAD") == "1", "the base branch still holds the first commit alone"

    laid = _ts.sync(str(root))
    assert laid["written"] == [] and laid["restored"] == [] and laid["outside"] == [], laid
    found = {row["id"]: row for entry in get_json(base_url, "/api/dash/proposed")[1]["projects"] for row in entry["tasks"]}
    assert task_id in found and found[task_id]["title"] == TITLE, found


def test_a_store_list_in_the_environment_neither_routes_a_new_project_nor_gets_written(world, monkeypatch):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    import rigcore.common.taskfile as _tf
    monkeypatch.setenv(_tf.STORE_PROJECTS_KEY, "some-other-project")   # a captured, nonempty env: the panel must ignore it for a new project

    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    status, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)
    assert status == 200 and made["ok"], made
    project = tmp_path / "projects" / NAME
    assert _tf.cut_over(str(project)), "the new project reads the store by its own marker, not by the env list"
    assert conf.read_text(encoding="utf-8") == "", "the panel never wrote the rig's own file"
    assert rigconf.get(_tf.STORE_PROJECTS_KEY) == "some-other-project", "the inherited env is left as it was, no global list entry was written"

    # an existing project that is neither marked nor listed stays on the branch: the env list does not route it either
    demo_root = controls._world(rs, tmp_path)
    assert not _tf.cut_over(str(demo_root)), "an existing project keeps the branch mode, the env list does not route it"


def test_two_creates_at_once_publish_two_projects_and_the_rigs_list_holds_no_name(world):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    gate = threading.Barrier(2)

    results = {}

    def make(name):
        status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": name}, token)
        gate.wait(timeout=30)                            # both previews are in flight together
        status2, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": name, "confirm": shown["plan"]["digest"]}, token)
        results[name] = (status, status2, made)

    t1 = threading.Thread(target=make, args=(NAME,))
    t2 = threading.Thread(target=make, args=(OTHER,))
    t1.start(); t2.start(); t1.join(timeout=60); t2.join(timeout=60)

    assert results[NAME][0] == 200 and results[NAME][1] == 200 and results[NAME][2]["ok"], results[NAME]
    assert results[OTHER][0] == 200 and results[OTHER][1] == 200 and results[OTHER][2]["ok"], results[OTHER]
    import rigcore.common.taskfile as _tf
    import rigcore.common.taskstore as _ts
    for name in (NAME, OTHER):
        p = tmp_path / "projects" / name
        assert (p / MARKER_REL).is_file(), "both declarations were published"
        assert _tf.cut_over(str(p)), name
        assert _ts.tip(str(p)) != "", name
    assert sorted(os.listdir(str(root))) == sorted([NAME, OTHER]), "no staging leftovers, both projects published"
    assert conf.read_text(encoding="utf-8") == "", "no global write for either create"
    assert rigconf.get(_tf.STORE_PROJECTS_KEY) == "", "the rig's list holds no name of a new project"


def test_a_claim_keeps_a_half_made_project_invisible_and_a_write_before_publish_is_refused(world, monkeypatch):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    import rigcore.common.taskfile as _tf
    import rigcore.common.taskstore as _ts

    reached = threading.Event()
    release = threading.Event()

    def blocker(path, author=None):
        reached.set()
        release.wait(timeout=30)
        return "", "the test shut the door"

    monkeypatch.setattr(_ts, "init", blocker)

    out = {}

    def create_in_thread():
        out["answer"] = controls._post(base_url, "/api/dash/new-project",
                                      {"action": "create", "name": NAME, "confirm": _preview_digest(base_url, token, NAME)}, token)

    def _preview_digest(base_url, token, name):
        st, sh = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": name}, token)
        return sh["plan"]["digest"]

    thread = threading.Thread(target=create_in_thread)
    thread.start()
    assert reached.wait(timeout=30), "the create never reached the store step"

    # while the project is being made it is invisible: nothing discoverable, no final path
    assert not (root / NAME).exists(), "the final path is not there yet"
    assert sorted(n for n in os.listdir(str(root)) if not n.startswith(".")) == [], "no project is discoverable while it is being made"
    assert NAME not in rs.known_projects(), "the panel does not list a half-made project"

    # a write that arrives before the publish is refused as an unknown project, and writes nothing
    status, body = controls._post(base_url, "/api/dash/add-task", _task_form(), token)
    assert status == 400 and body.get("ok") is False, body
    assert not (root / NAME / "docs" / "TASKS").exists(), "the refused write left no task file"

    release.set()
    thread.join(timeout=60)
    status, body = out["answer"]
    assert status == 500 and body.get("code") == "failed", body
    assert os.listdir(str(root)) == [], "the failed create left nothing behind, not even a staging directory"


def test_a_name_taken_while_the_project_is_made_is_refused_exists_and_left_alone(world, monkeypatch):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    import rigcore.common.taskfile as _tf
    import rigcore.common.taskstore as _ts

    reached, release = threading.Event(), threading.Event()

    def blocker(path, author=None):
        reached.set()
        release.wait(timeout=30)
        return "cafebabe", ""                                # the store starts: the flow now reaches the claim of the name

    def digest_of(name):
        st, sh = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": name}, token)
        assert st == 200 and sh["ok"], sh
        return sh["plan"]["digest"]

    out = {}

    def create_in_thread():
        out["answer"] = controls._post(base_url, "/api/dash/new-project",
                                       {"action": "create", "name": NAME, "confirm": digest_of(NAME)}, token)

    with monkeypatch.context() as m:                         # the store step pauses for this create alone
        m.setattr(_ts, "init", blocker)
        thread = threading.Thread(target=create_in_thread)
        thread.start()
        assert reached.wait(timeout=30), "the create never reached the store step"

        final = root / NAME
        assert not final.exists(), "the final path is not there yet"
        (root / NAME).mkdir()                               # another creator takes the name while this one is still building
        release.set()
        thread.join(timeout=60)

        status, body = out["answer"]
        assert status == 409 and body.get("code") == "exists", body
        assert os.listdir(str(final)) == [], "the name that was taken is left exactly as its own creator made it"
        assert sorted(n for n in os.listdir(str(root)) if n != NAME) == [], "this create's staging is gone, and no other's remains"
        assert _ts.tip(str(final)) == "" and not (final / ".git").exists(), "nothing of a project was laid down in someone else's directory"

    os.rmdir(str(final))                                    # the other creator's own create failed too: the name is free again
    status, made = controls._post(base_url, "/api/dash/new-project",
                                 {"action": "create", "name": NAME, "confirm": digest_of(NAME)}, token)
    assert status == 200 and made["ok"], made
    assert _tf.cut_over(str(final)) and _ts.tip(str(final)) != "", "the refused create is made again, whole"


def test_a_failed_create_leaves_its_name_free_and_the_same_create_is_made_again(world, monkeypatch):
    base_url, token, rs, tmp_path, conf = world
    root = tmp_path / "projects"
    import rigcore.common.taskfile as _tf
    import rigcore.common.taskstore as _ts

    with monkeypatch.context() as m:
        m.setattr(_ts, "init", lambda path, author=None: ("", "the test shut the door"))
        status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
        status, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)
        assert status == 500 and made.get("code") == "failed", made
        assert os.listdir(str(root)) == [], "the failed create left nothing: no staging, no claim, no path"
        status, body = controls._post(base_url, "/api/dash/add-task", _task_form(), token)
        assert status == 400 and body.get("ok") is False, "no task is written for a project that was never made"

    # the same create is made again, and the published project holds exactly what one project holds
    status, shown = controls._post(base_url, "/api/dash/new-project", {"action": "preview", "name": NAME}, token)
    status, made = controls._post(base_url, "/api/dash/new-project", {"action": "create", "name": NAME, "confirm": shown["plan"]["digest"]}, token)
    assert status == 200 and made["ok"], made
    project = tmp_path / "projects" / NAME
    assert sorted(_git(project, "ls-files").split()) == [".freellm/taskstore", ".gitignore", "README.md"]
    assert (project / MARKER_REL).read_bytes() == (STORE_WORD + "\n").encode("utf-8")
    assert _git(project, "rev-list", "--count", "refs/rig/tasks") == "1"
    assert os.listdir(str(root)) == [NAME], "no staging contamination survived the retry"
    assert conf.read_text(encoding="utf-8") == "", "the retry wrote nothing global either"


def test_a_project_that_already_exists_keeps_writing_on_its_branch(world):
    base_url, token, rs, tmp_path, conf = world
    root = controls._world(rs, tmp_path)
    before = int(_git(root, "rev-list", "--count", "HEAD"))
    import rigcore.common.taskstore as _ts
    status, body = controls._post(base_url, "/api/dash/add-task", _task_form(project=DEMO, title="A draft", strict=None, fields={"generated_by": "owner"}), token)
    assert status == 200 and body["ok"], body
    assert _ts.tip(str(root)) == "" and not (root / ".git" / "refs" / "rig" / "tasks").exists(), "no store is started for an existing project"
    assert int(_git(root, "rev-list", "--count", "HEAD")) == before + 1, "ONE branch commit, as it always did"
    assert os.path.isfile(os.path.join(str(root), "docs", "TASKS", "proposed", "%s.md" % body["id"]))
    assert _git(root, "log", "-1", "--format=%s") == "task: %s" % body["id"]
