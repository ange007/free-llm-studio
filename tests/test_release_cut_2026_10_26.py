"""rig-release cut / withdraw / publish / trust (design 2026-10-25-self-update-from-release-tags, s3).

Everything in throwaway repositories under tmp_path, with a signing key generated here by ssh-keygen. NO real tag is cut and nothing
leaves the machine: the "mirror" is a bare repository in tmp_path, rig-ship, slot-test and ssh are stubs.
"""
import json
import os
import shutil
import subprocess

import pytest

import test_release_lib_2026_10_26 as base
from test_release_lib_2026_10_26 import commit, git_env, lib, make_repo, releasecut

pytestmark = pytest.mark.skipif(shutil.which("git") is None or shutil.which("ssh-keygen") is None or os.name == "nt",
                                reason="needs git, ssh-keygen and a POSIX file system")
PLAN_OK = {"event": "plan-only", "refusals": [], "needs": [], "side_effects": []}
STUDIO = ('product = "free-llm-studio"\nversion = "0.0.0"\ncontract = 1\ncore = "v0.3.2"\nengine = { writes = 1, reads = [1] }\n'
          'side_effects = []\n')
CORE = 'product = "free-llm"\nversion = "0.3.2"\ncontract = 1\nengine = { writes = 1, reads = [1] }\n'


def keygen(tmp_path, name="key"):
    path = tmp_path / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path)], check=True)
    return str(path)


def sign_tag(git, key, tag, message="notes\n"):
    rc, out = git("-c", "gpg.format=ssh", "-c", "user.signingkey=" + key, "tag", "-s", tag, "-m", message)
    assert rc == 0, out


class World:
    """A studio repository ready to be cut: clean, on `installed`, suite green, a signed core tag pinned, a mirror to push to."""

    def __init__(self, tmp_path):
        self.tmp, self.env = tmp_path, git_env(tmp_path)
        self.key = keygen(tmp_path)
        self.allowed = str(tmp_path / "allowed_signers")
        ctx = releasecut.Ctx(tmp_path, lib, allowed=self.allowed, env=self.env)
        code, _ = releasecut.trust_add(ctx, self.key + ".pub")
        assert code == 0
        self.core, core_git = make_repo(tmp_path, "core", {"release.toml": CORE})
        sign_tag(core_git, self.key, "v0.3.2")
        core_sha = core_git("rev-parse", "HEAD")[1].strip()
        self.root, self.git = make_repo(tmp_path, "studio", {
            "release.toml": STUDIO, "CHANGELOG.md": "# Changelog\n\n## Unreleased\n\n- the first change\n", "migrations/.gitkeep": "",
            "tests/two-version/test_x.py": "", "tests/mutation/test_x.py": "",
            "core/release.toml": CORE, "core.pin": "commit %s\ntree %s\nsubject core: pin\n" % (core_sha, "0" * 40)})
        subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "mirror.git")], env=self.env, check=True)
        self.git("remote", "add", "origin", str(tmp_path / "mirror.git"))
        self.plan, self.calls = dict(PLAN_OK), []
        self.ready()

    def ready(self):
        """`installed` at HEAD, the suite green for this tree."""
        self.git("branch", "-f", "installed", "HEAD")
        releasecut.mark_green(self.ctx())

    def edit(self, files, message="change"):
        commit(self.root, self.git, files, message)
        self.ready()

    def run(self, argv, cwd=None, input=None):
        self.calls.append(argv)
        if argv[0].endswith("rig-ship"):
            return 0, "plan\n" + json.dumps(self.plan) + "\n"
        if argv[0].endswith("slot-test"):
            return 0, "2 passed\n"
        return releasecut.run_program(argv, cwd, input)

    def ctx(self, **kw):
        return releasecut.Ctx(self.root, lib, git=self.git, run=self.run, key=self.key, allowed=self.allowed, remote="origin",
                              core_repo=str(self.core), today="2026-10-26", env=self.env, **kw)

    def cut(self, kind="minor", dry_run=False):
        return releasecut.cut(self.ctx(), kind, dry_run)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def refused(world, fragment, kind="minor"):
    code, lines = world.cut(kind, dry_run=True)
    assert code == 2 and any(fragment in line for line in lines), lines
    assert world.git("tag", "-l")[1].strip() == ""                       # nothing was written
    return lines


# ---- the clean path ------------------------------------------------------------------------------------------

def test_a_ready_tree_passes_every_check_and_a_dry_run_changes_nothing(world):
    code, lines = world.cut("minor", dry_run=True)
    assert code == 0 and "would cut v0.1.0" in lines[0]
    assert world.git("status", "--porcelain")[1] == "" and world.git("tag", "-l")[1] == ""
    assert [c[1] for c in world.calls if c[0].endswith("rig-ship")] == ["--plan-only"]            # the plan is asked, from `installed`
    assert world.calls[0][3:5] == ["--from", "installed"]


def test_a_cut_commits_signs_verifies_and_pushes_the_tag_to_the_mirror_only(world, tmp_path, monkeypatch):
    run_git = world.git
    pushes = []

    def record_git(*args, **kwargs):
        if args[0] == "push":
            pushes.append(args[1:])
        return run_git(*args, **kwargs)

    monkeypatch.setattr(world, "git", record_git)
    code, lines = world.cut("minor")
    assert code == 0, lines
    assert world.git("log", "-1", "--format=%s")[1].strip() == "release 0.1.0"
    assert 'version = "0.1.0"' in (world.root / "release.toml").read_text()
    log = (world.root / "CHANGELOG.md").read_text()
    assert log.index("## Unreleased") < log.index("## 0.1.0 (2026-10-26)") < log.index("- the first change")
    verdict = lib.verify_tag(world.git, "v0.1.0", world.allowed, "free-llm-studio")
    assert verdict["ok"] and verdict["sha"] == world.git("rev-parse", "HEAD")[1].strip(), verdict
    assert "- the first change" in world.git("tag", "-l", "--format=%(contents)", "v0.1.0")[1]
    mirror = lib.run_git(tmp_path / "mirror.git", world.env)
    assert lib.tag_commits(mirror) == {"v0.1.0": verdict["sha"]}
    assert pushes == [("origin", "refs/tags/v0.1.0:refs/tags/v0.1.0")]
    assert not any(os.path.basename(argv[0]) == "gh" for argv in world.calls)


def test_the_next_cut_is_the_next_number_and_reads_the_previous_tag_as_its_base(world):
    assert world.cut("minor")[0] == 0
    world.edit({"CHANGELOG.md": (world.root / "CHANGELOG.md").read_text().replace("## Unreleased\n", "## Unreleased\n\n- a fix\n", 1)})
    code, lines = world.cut("patch")
    assert code == 0, lines
    assert world.git("describe", "--tags", "--abbrev=0")[1].strip() == "v0.1.1"
    plan_calls = [c for c in world.calls if c[0].endswith("rig-ship")]
    assert plan_calls[-1][3:5] == ["--from", "v0.1.0"]


# ---- every refusal -------------------------------------------------------------------------------------------

def test_a_dirty_tree_is_refused(world):
    (world.root / "stray.txt").write_text("x")
    refused(world, "the tree is not clean")


def test_a_head_that_is_not_a_descendant_of_installed_is_refused(world):
    world.git("checkout", "-q", "-b", "side", "HEAD~0")
    commit(world.root, world.git, {"x.txt": "x\n"}, "on installed's line")
    world.git("branch", "-f", "installed", "HEAD")
    world.git("checkout", "-q", "-b", "other", "main")
    commit(world.root, world.git, {"y.txt": "y\n"}, "diverged")
    releasecut.mark_green(world.ctx())
    refused(world, "not `installed` or a descendant")


def test_a_tree_the_suite_never_passed_is_refused(world):
    commit(world.root, world.git, {"x.txt": "x\n"}, "unproven")
    refused(world, "no green full suite is recorded")


def test_migrations_are_refused(world):
    world.edit({"migrations/0001-move.py": "x\n"})
    refused(world, "migrations/ holds 1 step")


def test_a_step_no_post_entry_covers_is_refused_and_a_covering_entry_passes(world):
    world.plan["needs"] = [["enable", "devtools", "new.timer"]]
    refused(world, "an uncovered step: enable new.timer on the devtools host")
    world.edit({"release.toml": STUDIO + '\n[[post]]\nrole = "devtools"\nenable = "new.timer"\n'})
    assert world.cut("minor", dry_run=True)[0] == 0


def test_a_side_effect_not_listed_is_refused_and_a_listed_one_passes(world):
    world.plan["side_effects"] = ["rig-apphost-gc-deep"]
    refused(world, "an unlisted side effect: rig-apphost-gc-deep")
    world.edit({"release.toml": STUDIO.replace("side_effects = []", 'side_effects = ["rig-apphost-gc-deep"]')})
    assert world.cut("minor", dry_run=True)[0] == 0


def test_a_plan_refusal_and_a_missing_plan_are_refused(world):
    world.plan["refusals"] = [{"path": "devtools-stacks/serverkit-mcp/Dockerfile", "why": "COPY'd into its image\n   more"}]
    refused(world, "plan refusal: devtools-stacks/serverkit-mcp/Dockerfile: COPY'd into its image")
    world.run = lambda argv, cwd=None, input=None: (1, "boom") if argv[0].endswith("rig-ship") else (0, "")
    refused(world, "rig-ship --plan-only gave no result")


def test_a_pinned_core_of_another_level_or_an_unverified_core_tag_is_refused(world):
    world.edit({"core/release.toml": CORE.replace("contract = 1", "contract = 2")})
    refused(world, "contract mismatch: this release says level 1, the pinned core serves level 2")
    world.edit({"core/release.toml": CORE, "core.pin": "commit %s\ntree %s\n" % ("1" * 40, "0" * 40)})
    refused(world, "core.pin names 111111111111, but core tag v0.3.2 is")
    world.edit({"release.toml": STUDIO.replace('core = "v0.3.2"', 'core = ""')})
    refused(world, "names no core tag")
    world.edit({"release.toml": STUDIO.replace('core = "v0.3.2"', 'core = "v0.9.9"')})
    refused(world, "core tag v0.9.9 is not verified")


def test_a_core_tag_signed_by_a_key_nobody_trusts_is_refused(world, tmp_path):
    other = keygen(tmp_path, "stranger")
    core_git = lib.run_git(world.core, world.env)
    core_git("tag", "-d", "v0.3.2")
    sign_tag(core_git, other, "v0.3.2")
    sha = core_git("rev-parse", "HEAD")[1].strip()
    world.edit({"core.pin": "commit %s\ntree %s\n" % (sha, "0" * 40)})
    refused(world, "core tag v0.3.2 is not verified")


def test_a_release_without_the_two_version_test_is_refused(world):
    world.git("rm", "-q", "-r", "tests/two-version")
    world.git("commit", "-q", "-m", "drop it")
    world.ready()
    refused(world, "the two-version test (tests/two-version/, design step s4) does not exist")


def test_a_release_without_the_producer_mutation_test_is_refused(world):
    world.git("rm", "-q", "-r", "tests/mutation")
    world.git("commit", "-q", "-m", "drop it")
    world.ready()
    refused(world, "the producer-mutation test (tests/mutation/, design step s4) does not exist")


def test_each_release_only_suite_is_run_in_a_slot_of_its_own_with_the_one_frozen_pair(world):
    """Both suites read the same pair, each under its own option names - a pytest session refuses two
    suites that both declare `--two-version-prev` - and each in a slot of its own: two conftest.py files
    reach their test modules through one shared stem name, so one pytest process over both suites would
    let the second suite's conftest stand in for the first one's."""
    assert world.cut("minor", dry_run=True)[0] == 0
    head = world.git("rev-parse", "HEAD")[1].strip()
    slots = [c for c in world.calls if os.path.basename(c[0]) == "slot-test"]
    assert [c[1:3] for c in slots] == [["two-version", "tests/two-version"],
                                       ["two-version", "tests/mutation"]], slots
    assert slots[0][3:] == ["--two-version-prev", head, "--two-version-bootstrap", "--two-version-cand", head]
    assert slots[1][3:] == ["--mutation-prev", head, "--mutation-bootstrap", "--mutation-cand", head]


def test_a_producer_mutation_suite_that_does_not_run_green_refuses_the_cut(world):
    plain = world.run

    def run(argv, cwd=None, input=None):
        if argv[1:2] == ["two-version"] and argv[2:3] == ["tests/mutation"]:
            world.calls.append(argv)
            return 1, "the watch-report reader did not fail closed after its write-gone producer ran\n"
        return plain(argv, cwd, input)

    world.run = run
    refused(world, "the producer-mutation test failed (bootstrap pair)")
    refused(world, "the watch-report reader did not fail closed")


def test_an_engine_the_previous_tag_cannot_read_and_an_unannounced_level_change_are_refused(world):
    assert world.cut("minor")[0] == 0
    world.edit({"release.toml": (world.root / "release.toml").read_text().replace("engine = { writes = 1, reads = [1] }", "engine = { writes = 2, reads = [2] }"),
                "CHANGELOG.md": (world.root / "CHANGELOG.md").read_text().replace("## Unreleased\n", "## Unreleased\n\n- more\n", 1)})
    code, lines = world.cut("patch", dry_run=True)
    assert code == 2 and any("this release writes engine 2, the previous tag reads [1]" in line for line in lines), lines
    world.edit({"release.toml": (world.root / "release.toml").read_text().replace("writes = 2, reads = [2]", "writes = 1, reads = [1]")
                .replace("contract = 1", "contract = 2"), "core/release.toml": CORE.replace("contract = 1", "contract = 2")})
    code, lines = world.cut("minor", dry_run=True)
    assert code == 2 and any("that is a MAJOR release" in line for line in lines), lines
    assert world.cut("major", dry_run=True)[0] == 0


def test_empty_release_notes_and_a_missing_key_are_refused(world):
    world.edit({"CHANGELOG.md": "# Changelog\n\n## Unreleased\n\n## 0.0.1 (2026-01-01)\n\n- old\n"})
    refused(world, "no `## Unreleased` section with text")
    os.remove(world.key)
    refused(world, "the signing key")


def test_every_reason_is_reported_at_once(world):
    (world.root / "stray.txt").write_text("x")
    world.plan["needs"] = [["restart", "gateway", "litellm.service"]]
    code, lines = world.cut("minor", dry_run=True)
    assert code == 2 and sum(1 for l in lines if l.startswith("  - ")) == 2, lines


def test_a_signature_that_does_not_verify_undoes_the_release_commit(world, tmp_path):
    stranger = keygen(tmp_path, "stranger")
    ctx = world.ctx()
    ctx.key = stranger                                      # signs with a key the allowed-signers file does not hold
    before = world.git("rev-parse", "HEAD")[1].strip()
    code, lines = releasecut.cut(ctx, "minor")
    assert code == 1 and "does not verify" in lines[0], lines
    assert world.git("rev-parse", "HEAD")[1].strip() == before and world.git("tag", "-l")[1].strip() == ""
    assert (world.root / "release.toml").read_text() == STUDIO


# ---- signatures, as serv1 verifies them ------------------------------------------------------------------------

def test_a_signed_tag_verifies_an_unsigned_and_a_lightweight_one_do_not(world):
    git = world.git
    git("-c", "gpg.format=ssh", "-c", "user.signingkey=" + world.key, "tag", "-s", "v0.7.0", "-m", "x")
    assert lib.verify_tag(git, "v0.7.0", world.allowed)["problems"] == ["v0.7.0 names version 0.0.0 in release.toml"]   # signed, but the manifest disagrees
    git("tag", "-a", "v0.8.0", "-m", "unsigned")
    assert any("signature does not verify" in p for p in lib.verify_tag(git, "v0.8.0", world.allowed)["problems"])
    git("tag", "v0.9.0")
    assert any("not an annotated tag" in p for p in lib.verify_tag(git, "v0.9.0", world.allowed)["problems"])
    assert lib.verify_tag(git, "v1.0.0", world.allowed)["ok"] is False


# ---- withdraw and publish ----------------------------------------------------------------------------------------

def test_a_withdrawn_candidate_is_never_offered_and_its_number_is_skipped(world, tmp_path):
    assert world.cut("minor")[0] == 0
    code, lines = releasecut.withdraw(world.ctx(), "v0.1.0")
    assert code == 0 and "number is skipped" in lines[0]
    assert lib.withdrawn_tags(world.git) == ["v0.1.0"]
    assert "withdrawn" in " ".join(lib.verify_tag(world.git, "v0.1.0", world.allowed)["problems"])
    assert "refs/rig/withdrawn/v0.1.0" in lib.run_git(tmp_path / "mirror.git", world.env)("for-each-ref")[1]
    world.edit({"CHANGELOG.md": (world.root / "CHANGELOG.md").read_text().replace("## Unreleased\n", "## Unreleased\n\n- again\n", 1)})
    code, lines = world.cut("minor")
    assert code == 0 and world.git("describe", "--tags", "--abbrev=0")[1].strip() == "v0.2.0", lines
    assert releasecut.withdraw(world.ctx(), "v9.9.9")[0] == 2


def record_for(world, wanted, **change):
    sha = world.git("rev-parse", wanted + "^{commit}")[1].strip()
    rec = dict(base.RECORD, product="free-llm-studio", commit=sha, tag=wanted)
    rec.update(change)
    path = world.tmp / "installed.json"
    path.write_text(json.dumps(rec))
    return str(path)


def test_publish_needs_the_tag_installed_through_the_updater_and_is_inert_without_an_upstream(world):
    assert world.cut("minor")[0] == 0
    code, lines = releasecut.publish(world.ctx(record=record_for(world, "v0.1.0", tag="v0.0.9")), "v0.1.0")
    assert code == 2 and any("was not installed through the updater" in l for l in lines), lines
    code, lines = releasecut.publish(world.ctx(record=str(world.tmp / "missing.json")), "v0.1.0")
    assert code == 2 and any("could not be read" in l for l in lines), lines
    code, lines = releasecut.publish(world.ctx(record=record_for(world, "v0.1.0")), "v0.1.0")
    assert code == 0 and lib.published_tags(world.git) == ["v0.1.0"], lines
    assert "nothing was pushed to GitHub" in lines[-1] and not any(c[0] == "gh" for c in world.calls)
    code, lines = releasecut.withdraw(world.ctx(), "v0.1.0")
    assert code == 2 and "is published" in lines[0]


def test_publish_with_an_upstream_pushes_the_tag_and_asks_gh_for_the_release(world, tmp_path):
    assert world.cut("minor")[0] == 0
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "up.git")], env=world.env, check=True)
    ctx = world.ctx(record=record_for(world, "v0.1.0"))
    ctx.upstream = str(tmp_path / "up.git")
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 0 and lib.tag_commits(lib.run_git(tmp_path / "up.git", world.env)) != {}
    assert any(c[:3] == ["gh", "release", "create"] for c in world.calls)


# ---- trust, mark-green, the changelog ------------------------------------------------------------------------------

def test_trust_add_writes_one_line_once_and_prints_the_fingerprint(tmp_path):
    key = keygen(tmp_path)
    allowed = tmp_path / "sub" / "allowed_signers"
    ctx = releasecut.Ctx(tmp_path, lib, allowed=str(allowed), env=git_env(tmp_path))
    code, lines = releasecut.trust_add(ctx, key + ".pub")
    assert code == 0 and "SHA256:" in lines[1]
    releasecut.trust_add(ctx, key + ".pub")
    assert allowed.read_text().count("release@free-llm namespaces=\"git\" ssh-ed25519 ") == 1
    (tmp_path / "bad.pub").write_text("ssh-rsa AAAA x\n")
    assert releasecut.trust_add(ctx, str(tmp_path / "bad.pub"))[0] == 2


def test_mark_green_names_the_tree_and_refuses_a_dirty_one(world):
    (world.root / "stray.txt").write_text("x")
    assert releasecut.mark_green(world.ctx())[0] == 2


def test_roll_changelog_moves_the_unreleased_text_under_the_new_version():
    text = "# C\n\n## Unreleased\n\n- a\n- b\n\n## 0.1.0 (2026-01-01)\n\n- old\n"
    new, notes = releasecut.roll_changelog(text, "0.2.0", "2026-10-26")
    assert notes == "- a\n- b\n"
    assert new == "# C\n\n## Unreleased\n\n## 0.2.0 (2026-10-26)\n\n- a\n- b\n\n## 0.1.0 (2026-01-01)\n\n- old\n"
    assert releasecut.roll_changelog("# C\n\n## Unreleased\n\n", "0.2.0", "d")[0] is None
    assert releasecut.roll_changelog(None, "0.2.0", "d")[0] is None
