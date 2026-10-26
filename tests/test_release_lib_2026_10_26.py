"""The shared release library and `rig-release describe` (design 2026-10-25-self-update-from-release-tags, s2).

semver, the release.toml schema, the version record schema, describe, and tag immutability, on real throwaway repositories under tmp_path.
No host. The library is loaded the way `rig-release` loads it (`releasecut.load_lib`), so a stub with the same interface works as well.
"""
import os
import shutil
import subprocess
import sys

import pytest

import conftest

RIG = os.path.join(conftest.REPO_ROOT, "rig")
sys.path.insert(0, RIG)
import releasecut  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("git") is None or os.name == "nt", reason="needs git and a POSIX file system")
lib = releasecut.load_lib(conftest.REPO_ROOT)
SHA = "a" * 40
MANIFEST = '''product = "free-llm-studio"
version = "0.4.0"
contract = 1
core = "v0.3.2"
engine = { writes = 1, reads = [1] }
side_effects = ["rig-apphost-gc-deep"]

[[post]]
role = "devtools"
enable = "room-tool-audit.timer"

[[post]]
role = "devtools"
recreate = "agent-canvas"
'''


def git_env(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@localhost", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@localhost")
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        env.pop(key, None)
    return env


def make_repo(tmp_path, name="repo", files=None):
    """A repository with one commit holding `files` ({path: text}); -> (root, git callable)."""
    root = tmp_path / name
    root.mkdir()
    env = git_env(tmp_path)
    subprocess.run(["git", "-C", str(root), "init", "-q", "-b", "main"], env=env, check=True)
    git = lib.run_git(root, env)
    commit(root, git, files or {"a.txt": "a\n"}, "first")
    return root, git


def commit(root, git, files, message):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert git("add", "-A")[0] == 0
    rc, out = git("commit", "-q", "-m", message)
    assert rc == 0, out
    return git("rev-parse", "HEAD")[1].strip()


# ---- semver ------------------------------------------------------------------------------------------------

def test_semver_parses_a_tag_and_a_version_and_refuses_anything_else():
    assert lib.parse_semver("v0.4.10") == lib.parse_semver("0.4.10") == (0, 4, 10)
    for bad in ("0.4", "v1.2.3-rc1", "01.2.3", "v1.2.3+b", "x", ""):
        with pytest.raises(lib.ReleaseError):
            lib.parse_semver(bad)
    assert lib.tag_of((1, 2, 3)) == "v1.2.3" and lib.tag_of("0.1.0") == "v0.1.0"
    assert [lib.bump((0, 4, 2), k) for k in ("patch", "minor", "major")] == [(0, 4, 3), (0, 5, 0), (1, 0, 0)]


def test_the_next_version_skips_a_withdrawn_number_and_starts_at_0_1_0():
    assert lib.next_version("minor", []) == (0, 1, 0)
    assert lib.next_version("minor", ["v0.3.2", "v0.2.0"]) == (0, 4, 0)
    assert lib.next_version("minor", ["v0.3.2"], withdrawn=["v0.4.0"]) == (0, 5, 0)          # v0.4.0 failed: its number is never reused
    assert lib.next_version("patch", ["v0.3.2"], withdrawn=["v0.3.3"]) == (0, 3, 4)
    assert lib.latest(["v0.9.0", "v0.10.0", "v0.2.1"]) == "v0.10.0"                          # numbers, not text


# ---- release.toml ------------------------------------------------------------------------------------------

def test_the_manifest_of_the_design_loads_and_its_post_steps_are_listed():
    m = lib.load_manifest(MANIFEST, "free-llm-studio")
    assert m["contract"] == 1 and m["engine"] == {"writes": 1, "reads": [1]}
    assert lib.post_entries(m) == [("enable", "devtools", "room-tool-audit.timer"), ("recreate", "devtools", "agent-canvas")]


def test_the_repos_own_release_toml_is_sound_and_says_the_documented_level():
    with open(os.path.join(conftest.REPO_ROOT, "release.toml"), encoding="utf-8") as fh:
        m = lib.load_manifest(fh.read(), "free-llm-studio")
    assert m["contract"] == 1 and m["version"] == "0.0.0"


@pytest.mark.parametrize("text, fragment", [
    ("not = toml = at all", "does not parse"),
    (MANIFEST.replace('"free-llm-studio"', '"other"'), "product"),
    (MANIFEST.replace('"0.4.0"', '"0.4"'), "version"),
    (MANIFEST.replace("contract = 1", "contract = 0"), "contract"),
    (MANIFEST.replace('"v0.3.2"', '"main"'), "core"),
    (MANIFEST.replace("reads = [1]", "reads = [2]"), "engine"),
    (MANIFEST.replace('enable = "room-tool-audit.timer"', 'enable = "x"\nrestart = "y"'), "post[0]"),
    (MANIFEST.replace('role = "devtools"\nenable', 'role = "nowhere"\nenable'), "post[0]"),
    (MANIFEST.replace('["rig-apphost-gc-deep"]', '"rig-apphost-gc-deep"'), "side_effects"),
])
def test_a_manifest_that_breaks_the_schema_is_refused_with_its_reason(text, fragment):
    with pytest.raises(lib.ReleaseError) as err:
        lib.load_manifest(text, "free-llm-studio")
    assert fragment in str(err.value)


def test_with_version_rewrites_the_one_line_and_keeps_the_rest():
    out = lib.with_version(MANIFEST, "0.5.0")
    assert out == MANIFEST.replace('version = "0.4.0"', 'version = "0.5.0"')
    with pytest.raises(lib.ReleaseError):
        lib.with_version("product = 'x'\n", "1.0.0")


# ---- describe ----------------------------------------------------------------------------------------------

def test_describe_text_reads_git_describe_output():
    assert lib.describe_text("v0.4.0") == "0.4.0"
    assert lib.describe_text("v0.4.0-5-g1a2b3c4d") == "0.4.0+5.g1a2b3c4d"
    assert lib.describe_text("", 7, "1a2b3c4d") == "0.0.0+7.g1a2b3c4d"
    with pytest.raises(lib.ReleaseError):
        lib.describe_text("release-1")


def test_describe_on_a_repository_counts_the_commits_after_the_nearest_tag(tmp_path):
    root, git = make_repo(tmp_path)
    assert lib.describe(git).startswith("0.0.0+1.g")
    assert git("tag", "-a", "v0.4.0", "-m", "x")[0] == 0
    assert lib.describe(git) == "0.4.0"
    commit(root, git, {"b.txt": "b\n"}, "second")
    commit(root, git, {"c.txt": "c\n"}, "third")
    sha8 = git("rev-parse", "--short=8", "HEAD")[1].strip()
    assert lib.describe(git) == "0.4.0+2.g" + sha8
    assert lib.describe(git, "v0.4.0") == "0.4.0"
    assert git("tag", "not-a-version")[0] == 0                                             # a stray tag is not a version
    assert lib.describe(git) == "0.4.0+2.g" + sha8


# ---- tags are immutable ------------------------------------------------------------------------------------

def test_a_tag_that_moved_upstream_is_reported_and_a_new_one_is_not(tmp_path):
    root, git = make_repo(tmp_path)
    first = git("rev-parse", "HEAD")[1].strip()
    git("tag", "-a", "v0.1.0", "-m", "x")
    known = lib.tag_commits(git)
    assert known == {"v0.1.0": first}                                                      # the annotated tag is dereferenced to its commit
    second = commit(root, git, {"b.txt": "b\n"}, "second")
    git("tag", "-a", "-f", "v0.1.0", "-m", "moved", second)
    git("tag", "-a", "v0.2.0", "-m", "new")
    fetched = lib.tag_commits(git)
    assert lib.moved_tags(known, fetched) == [("v0.1.0", first, second)]
    assert lib.moved_tags(known, known) == []


# ---- the version record ------------------------------------------------------------------------------------

RECORD = {"product": "free-llm-studio", "commit": SHA, "tree": "b" * 40, "tag": "v0.4.0", "applied_as": None,
          "previous": {"commit": "c" * 40, "tag": None}, "engine": {"writes": 1, "reads": [1]}, "pre_update_snapshots": {"109": "abc123"}}


def test_the_record_schema_accepts_servs1_record_and_a_guest_copy():
    assert lib.validate_record(RECORD) == []
    assert lib.validate_record(dict(RECORD, role="devtools", installed_at="2026-10-26T01:00:00Z"), guest=True) == []
    assert lib.validate_record(dict(RECORD, tag=None, previous=None, applied_as=SHA)) == []                 # an operator commit, after a rollback


@pytest.mark.parametrize("change, fragment", [
    ({"commit": "abc"}, "commit is not 40-hex"), ({"tree": ""}, "tree is not 40-hex"), ({"tag": "0.4.0"}, "tag"),
    ({"applied_as": "x"}, "applied_as"), ({"previous": {"tag": "v1.0.0"}}, "previous"), ({"engine": {"writes": 1}}, "engine"),
    ({"pre_update_snapshots": []}, "pre_update_snapshots"), ({"product": "x"}, "product"),
])
def test_a_record_that_breaks_the_schema_names_the_field(change, fragment):
    assert any(fragment in p for p in lib.validate_record(dict(RECORD, **change))), lib.validate_record(dict(RECORD, **change))


def test_a_guest_copy_needs_its_role_and_a_record_needs_every_field():
    assert lib.validate_record(RECORD, guest=True) == ["missing role", "missing installed_at"]
    assert lib.validate_record({k: v for k, v in RECORD.items() if k != "tree"}) == ["missing tree"]


# ---- the command --------------------------------------------------------------------------------------------

def test_rig_release_describe_prints_the_version_of_the_checkout(tmp_path, capsys):
    root, git = make_repo(tmp_path)
    git("tag", "-a", "v0.4.0", "-m", "x")
    commit(root, git, {"b.txt": "b\n"}, "second")
    ctx = releasecut.Ctx(root, lib, env=git_env(tmp_path))
    code, lines = releasecut.describe(ctx)
    assert code == 0 and lines[0].startswith("0.4.0+1.g")
