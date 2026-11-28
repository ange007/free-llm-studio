"""rig-projects branches: the app host's read-only attestation for the panel's base-branch preview (design
2026-11-27, project base branch and sync health).

The verb is one door the panel calls (its only path to a tree it cannot see): the project's exact local heads, and
- when its source is a mirror or a git URL - the source's own, or a refusal with a code. A real bare mirror is its
mirror; a real git repository with real commits is the tree; a fake `git` on PATH is the remote URL, so the
invocation's own log proves the credentials travel only through git's environment, never in the URL, an argument or
an answer. The answer itself names a source only by a fingerprint: no URL, no credential name, no host path, and a
remote that fails says only that it did not answer. The registry calling a project local is not proof it has no
remote, a project whose directory leaves the projects root through a symlinked parent is not its tree, and an ssh
key is trusted only through the known_hosts this host already has. Nothing is written by any test.
"""
import json
import os
import shutil
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-projects")
FAKE_SHA = "9" * 40

FAKE_GIT = """#!/bin/sh
# a stand-in for git: `ls-remote` answers the heads in $FAKE_HEADS (or fails on $FAKE_LS_REMOTE_FAIL), every other
# command is the real git. The verb's words and git's env are logged before the real git runs (the log's name is not
# a GIT_ one: the verb scrubs the git environment, and that is what is being tested).
echo "argv=$*" >> "$FAKEGIT_LOG"
echo "GIT_TERMINAL_PROMPT=$GIT_TERMINAL_PROMPT" >> "$FAKEGIT_LOG"
echo "GIT_SSH_COMMAND=$GIT_SSH_COMMAND" >> "$FAKEGIT_LOG"
echo "GIT_ASKPASS=$GIT_ASKPASS" >> "$FAKEGIT_LOG"
echo "RIG_PROJECTS_ASKPASS=$RIG_PROJECTS_ASKPASS" >> "$FAKEGIT_LOG"
for arg in "$@"; do
    if [ "$arg" = "ls-remote" ]; then
        if [ -n "$FAKE_LS_REMOTE_FAIL" ]; then exit 128; fi
        for one in $FAKE_HEADS; do printf '%s\\t%s\\n' "$FAKE_SHA" "$one"; done
        exit 0
    fi
done
exec /usr/bin/git "$@"
"""

FAKE_MEGA_SYNC = """#!/bin/sh
echo "ID|LOCALPATH|REMOTEPATH|RUN_STATE|STATUS|ERROR"; cat "$PAIRS" 2>/dev/null; exit 0
"""


def _app_host(tmp_path, units, projects=None):
    root, data = tmp_path / "projects", tmp_path / "data"
    for d in (root / "app" / "src", root / "web", data):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copy(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync", "ignore.default"), str(data / "ignore.default"))
    (data / "units.json").write_text(json.dumps({"schema": 1, "units": units, "projects": projects or {}}))
    fake = tmp_path / "mega-sync"
    fake.write_text(FAKE_MEGA_SYNC)
    fake.chmod(0o755)
    return root, data, dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path), APP_HOST_PROJECTS_ROOT=str(root),
                            RIG_MEGA_SYNC=str(fake),
                            PAIRS=str(tmp_path / "pairs"), RIG_PROJECTS_STATE=str(tmp_path / "state"),
                            RIG_CREDSTORE=str(tmp_path / "cred"),
                            MIRROR_SYNC_CONF=str(tmp_path / "mirror-sync.conf"),
                            MIRROR_SYNC_DROPIN=str(tmp_path / "mirror-sync.d" / "panel.conf"),
                            MIRROR_SYNC_MIRRORS=str(tmp_path / "git"), RIG_SYNC_COPY=str(tmp_path / "copy.json"),
                            RIG_PROJECTS_AUTHORIZED=str(tmp_path / "ssh" / "authorized_keys"), SHARED_ROOTS=str(root))


def _verb(env, *args, stdin="", command=None):
    run_env = dict(env, **({"SSH_ORIGINAL_COMMAND": command} if command is not None else {}))
    done = subprocess.run([sys.executable, SCRIPT] + list(args), env=run_env, input=stdin, capture_output=True, text=True, timeout=120)
    lines = [l for l in done.stdout.splitlines() if l.strip()]
    try:
        return json.loads(done.stdout) if args[0] != "serve" else json.loads(lines[-1])
    except (ValueError, IndexError):
        raise AssertionError("no JSON from %s: %s %s" % (args, done.stdout[-400:], done.stderr[-400:]))


def _git(*args, cwd):
    subprocess.run(["git"] + list(args), cwd=str(cwd), check=True, capture_output=True, text=True)


def _make_tree(path, branches=("main", "next")):
    """A repository with one commit and `branches`, the first of them checked out."""
    path.mkdir(parents=True, exist_ok=True)
    _git("init", "-q", "-b", branches[0], cwd=path)
    _git("config", "user.email", "t@example.com", cwd=path)
    _git("config", "user.name", "t", cwd=path)
    (path / "f.txt").write_text("x")
    _git("add", "f.txt", cwd=path)
    _git("commit", "-q", "-m", "init", cwd=path)
    for branch in branches[1:]:
        _git("branch", branch, cwd=path)
    return path


def _members(projects):
    return {"sync_units": {}, "sync_projects": projects, "sync_ignore": [], "listed": []}


def _verb_branches(env, name, projects, stdin=None):
    return _verb(env, "serve", stdin=json.dumps(stdin if stdin is not None else _members(projects)),
                 command="branches %s" % name)


def _fake_git(tmp_path, env):
    """This run's `git`: the URL case's remote, and a log of every invocation (the tree's calls delegate to the real git)."""
    folder = tmp_path / "bin"
    folder.mkdir(exist_ok=True)
    fake = folder / "git"
    fake.write_text(FAKE_GIT)
    fake.chmod(0o755)
    env["PATH"] = str(folder) + os.pathsep + env.get("PATH", "")
    env["RIG_PROJECTS_BIN"] = SCRIPT
    env["FAKEGIT_LOG"] = str(tmp_path / "git.log")
    env["FAKE_HEADS"] = "refs/heads/main refs/heads/release refs/heads/feature/x"
    env["FAKE_SHA"] = FAKE_SHA
    return env


def test_local_no_origin_attests_the_trees_exact_heads(tmp_path):
    root, _data, env = _app_host(tmp_path, {}, projects={"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    _make_tree(root / "proj")
    got = _verb_branches(env, "proj", {"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    assert got["ok"] is True and got["project"] == "proj", got
    assert set(got["heads"]) == {"main", "next"} and all(len(sha) == 40 for sha in got["heads"].values())
    assert got["source"] == {"kind": "none"} and got["source_heads"] is None
    assert got["top_level"] == str(root / "proj") and got["common_dir"].endswith("/.git")


def test_no_registry_record_and_no_repository_are_refusals(tmp_path):
    root, _data, env = _app_host(tmp_path, {}, projects={"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    got = _verb_branches(env, "proj", {})
    assert got["ok"] is False and got["refused"] == "no_project", got
    (root / "plain").mkdir(parents=True, exist_ok=True)
    got = _verb_branches(env, "plain", {"plain": {"source": {"kind": "none"}, "unit": "plain"}})
    assert got["ok"] is False and got["refused"] == "no_repo", got
    _make_tree(root / "proj")
    assert _verb_branches(env, "proj", {"proj": {"source": {"kind": "none"}, "unit": "proj"}})["ok"] is True


def test_a_mirror_source_attests_the_bare_mirrors_heads(tmp_path):
    projects = {"proj": {"source": {"kind": "git", "from": "mirror", "branch": "main"}, "unit": "proj", "mirror": "proj-mirror"}}
    root, _data, env = _app_host(tmp_path, {}, projects=projects)
    _make_tree(root / "proj", ("main", "next"))
    bare = tmp_path / "git" / "proj-mirror.git"
    _git("init", "--bare", "-q", str(bare), cwd=tmp_path)
    _git("remote", "add", "mirror", str(bare), cwd=root / "proj")
    _git("push", "-q", "mirror", "main", cwd=root / "proj")
    conf = tmp_path / "mirror-sync.conf"
    conf.write_text("# comment line with @sections in it\nproj proj-mirror\n")
    got = _verb_branches(env, "proj", projects)
    assert got["ok"] is True, got
    assert set(got["heads"]) == {"main", "next"}, "the tree's own branches"
    assert set(got["source_heads"]) == {"main"}, "the mirror has what was pushed to it"
    assert set(got["source"]) == {"kind", "from", "branch", "id"}, got["source"]
    assert got["source"]["from"] == "mirror" and got["source"]["branch"] == "main"
    assert len(got["source"]["id"]) == 16, "a fingerprint, not the mirror's name"
    assert "proj-mirror" not in json.dumps(got), "the answer carries no mirror name and no host path to it"
    conf.unlink()                                                                     # no line for it: the mirror cannot be resolved
    assert _verb_branches(env, "proj", projects)["refused"] == "unattested"
    conf.write_text("@not a tree line\nother other-mirror\n")                          # an `@` line is not a tree either
    assert _verb_branches(env, "proj", projects)["refused"] == "unattested"
    conf.write_text("proj ../get-out\n")                                              # a line naming a path, not a mirror
    assert _verb_branches(env, "proj", projects)["refused"] == "unattested"
    conf.write_text("proj proj-mirror\n")
    (tmp_path / "git" / "proj-mirror.git").rename(tmp_path / "git" / "gone")           # the line names a mirror that is not there
    assert _verb_branches(env, "proj", projects)["refused"] == "unattested"
    gone = tmp_path / "git" / "proj-mirror.git"
    outside = tmp_path / "elsewhere"
    outside.mkdir(parents=True, exist_ok=True)
    _git("init", "--bare", "-q", str(outside / "proj-mirror.git"), cwd=tmp_path)
    _git("push", "-q", str(outside / "proj-mirror.git"), "main", cwd=root / "proj")
    os.symlink(str(outside / "proj-mirror.git"), str(gone))                             # a mirror that is a symlink out of the mirrors root
    assert _verb_branches(env, "proj", projects)["refused"] == "unattested", "the bare must stay under the mirrors root"


def test_a_url_source_attests_the_remote_heads_with_its_credential_only_in_gits_env(tmp_path):
    projects = {"proj": {"source": {"kind": "git", "url": "https://example.com/x.git", "branch": "main",
                                    "cred": "git-example.com-bob"}, "unit": "proj"}}
    root, _data, env = _app_host(tmp_path, {}, projects=projects)
    _make_tree(root / "proj", ("main",))
    env = _fake_git(tmp_path, env)
    cred = tmp_path / "cred" / "git-example.com-bob"
    cred.parent.mkdir(parents=True, exist_ok=True)
    cred.write_text("the-token-is-never-in-argv")
    got = _verb_branches(env, "proj", projects)
    assert got["ok"] is True, got
    assert set(got["source_heads"]) == {"main", "release", "feature/x"}, "a full refname is stripped of its refs/heads/ prefix"
    assert got["source_heads"]["main"] == FAKE_SHA
    assert set(got["source"]) == {"kind", "from", "branch", "id"}, got["source"]
    assert got["source"]["kind"] == "git" and got["source"]["from"] == "url" and got["source"]["branch"] == "main"
    assert len(got["source"]["id"]) == 16 and got["source"]["id"] != got["source"]["branch"]
    log = (tmp_path / "git.log").read_text()
    assert "argv=" in log and "ls-remote --heads -- https://example.com/x.git" in log
    assert "GIT_TERMINAL_PROMPT=0" in log and "GIT_ASKPASS=" + SCRIPT in log
    assert "RIG_PROJECTS_ASKPASS=git-example.com-bob" in log
    assert "StrictHostKeyChecking=yes" in log and "accept-new" not in log
    assert "the-token" not in log, "a credential's value never travels"
    answer = json.dumps(got)
    for leak in ("example.com", "git-example.com-bob", "the-token"):
        assert leak not in answer, leak


def test_a_url_source_it_cannot_reach_is_refused_and_never_guessed(tmp_path):
    projects = {"proj": {"source": {"kind": "git", "url": "git@github.com:a/b.git", "branch": "main",
                                    "cred": "git-github.com-a"}, "unit": "proj"}}
    root, _data, env = _app_host(tmp_path, {}, projects=projects)
    _make_tree(root / "proj", ("main",))
    env = _fake_git(tmp_path, env)
    got = _verb_branches(env, "proj", projects)                       # its credential is not in the store
    assert got["ok"] is False and got["refused"] == "unattested" and "not in the store" in got["problems"][0]
    assert (tmp_path / "git.log").read_text().count("ls-remote") == 0, "no answer is read, no remote is asked"
    assert "git-github.com-a" not in json.dumps(got), "the credential's name is not named in the answer"
    env["FAKE_LS_REMOTE_FAIL"] = "1"
    cred = tmp_path / "cred" / "git-github.com-a"
    cred.parent.mkdir(parents=True, exist_ok=True)
    cred.write_text("the-token")
    got = _verb_branches(env, "proj", projects)
    assert got["ok"] is False and got["refused"] == "unattested" and "did not answer" in got["problems"][0]
    assert (tmp_path / "git.log").read_text().count("ls-remote") == 1, "one attempt, no second guess"
    answer = json.dumps(got)
    for leak in ("github.com", "git-github.com-a", "the-token", "128", "fatal", "error"):
        assert leak not in answer, leak
    env["FAKE_SHA"] = "f" * 41                                                # not an object id: an unreadable answer is no answer
    got = _verb_branches(env, "proj", projects)
    assert got["refused"] == "unattested", got


def test_the_registrys_local_is_not_proof_a_project_has_no_remote(tmp_path):
    local = {"proj": {"source": {"kind": "none"}, "unit": "proj"}}
    root, _data, env = _app_host(tmp_path, {}, projects=local)
    _make_tree(root / "proj", ("main",))
    far = tmp_path / "elsewhere.git"
    _git("init", "--bare", "-q", str(far), cwd=tmp_path)
    _git("remote", "add", "origin", str(far), cwd=root / "proj")                # the tree says git; the registry says local
    got = _verb_branches(env, "proj", local)
    assert got["ok"] is False and got["refused"] == "unattested", got
    assert "origin" in got["problems"][0] and "local" in got["problems"][0]


def test_a_remote_that_is_not_the_one_the_registry_names_is_refused(tmp_path):
    projects = {"proj": {"source": {"kind": "git", "url": "https://example.com/x.git", "branch": "main"}, "unit": "proj"}}
    root, _data, env = _app_host(tmp_path, {}, projects=projects)
    _make_tree(root / "proj", ("main",))
    env = _fake_git(tmp_path, env)
    got = _verb_branches(env, "proj", projects)
    assert got["ok"] is True, got                                            # no remote configured: attested through git ls-remote
    _git("remote", "add", "origin", "https://elsewhere.example/y.git", cwd=root / "proj")
    got = _verb_branches(env, "proj", projects)
    assert got["ok"] is False and got["refused"] == "unattested" and "origin" in got["problems"][0], got
    _git("remote", "set-url", "origin", "https://example.com/x.git", cwd=root / "proj")
    assert _verb_branches(env, "proj", projects)["ok"] is True, "the same remote the registry names"


def test_a_project_whose_directory_leaves_the_projects_root_is_not_its_tree(tmp_path):
    root, _data, env = _app_host(tmp_path, {}, projects={"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    elsewhere = tmp_path / "elsewhere"
    _make_tree(elsewhere / "proj", ("main",))
    os.symlink(str(elsewhere), str(root / "elsewhere"))                        # a projects root entry that is a symlink out
    got = _verb_branches(env, "elsewhere", {"elsewhere": {"source": {"kind": "none"}, "unit": "elsewhere"}})
    assert got["ok"] is False and got["refused"] == "no_repo", "a symlinked parent is not this project's tree"
    os.remove(str(root / "elsewhere"))
    (root / "proj").symlink_to(elsewhere / "proj", target_is_directory=True)   # the project itself a symlink out of the root
    got = _verb_branches(env, "proj", {"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    assert got["ok"] is False and got["refused"] == "no_repo", "the project directory leaves the projects root"
    (root / "proj").unlink()
    _make_tree(root / "proj")
    assert _verb_branches(env, "proj", {"proj": {"source": {"kind": "none"}, "unit": "proj"}})["ok"] is True
    got = _verb_branches(env, "proj/../../elsewhere", {"proj": {"source": {"kind": "none"}, "unit": "proj"}})
    assert got["ok"] is False and got["refused"], "a path is not a project name"


def test_off_list_arguments_are_refused_before_anything_runs(tmp_path):
    _root, _data, env = _app_host(tmp_path, {}, projects={})
    for command in ("branches", "branches ../etc", "branches proj --all", "branches a/b/c"):
        got = _verb(env, "serve", stdin=json.dumps(_members({})), command=command)
        assert got["ok"] is False and got.get("refused"), command


def test_the_verb_is_the_doors_not_the_operators(tmp_path):
    _root, _data, env = _app_host(tmp_path, {}, projects={})
    done = subprocess.run([sys.executable, SCRIPT, "branches", "proj"], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 2, done.stdout + done.stderr