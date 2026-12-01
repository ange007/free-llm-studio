# -*- coding: utf-8 -*-
"""tools/release: cut / withdraw / publish / trust / mark-green and every refusal of `cut`.

Everything in throwaway repositories under a temporary directory, with a signing key generated here by ssh-keygen. NO real tag is cut and
nothing leaves the machine: the "mirror" is a bare repository in the temporary directory and `install.sh` and `gh` are stubs (one test runs
the real `install.sh --dry-run` of this checkout). `python3 tests/release-cut.py`; needs Python 3.11+, git and ssh-keygen, else it skips.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("release_lib_tests", os.path.join(HERE, "release-lib.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)                    # skips (exit 0) itself when there is no Python 3.11+, git or POSIX file system
lib, releasecut, ROOT = base.lib, base.releasecut, base.ROOT
commit, git_env, make_repo, run_tests = base.commit, base.git_env, base.make_repo, base.run_tests

if shutil.which("ssh-keygen") is None:
    print("skip: release-cut needs ssh-keygen")
    sys.exit(0)

CORE = ('product = "free-llm"\nversion = "0.0.0"\ncontract = 1\nengine = { writes = 1, reads = [1] }\nside_effects = []\n\n'
        '[third_party.litellm]\nspec = "litellm[proxy]==1.0.0"\n')
CONTRACT = "# The contract\n\n## 0. The contract level\n\nOne number names the whole contract: **level 1**. A release carries it.\n\n## 1. The endpoints\n"
CHANGELOG = "# Changelog\n\n## Unreleased\n\n- the first change\n"


def keygen(tmp, name="key"):
    path = Path(tmp) / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(path)], check=True)
    return str(path)


def sign_tag(git, key, tag, message="notes\n"):
    rc, out = git("-c", "gpg.format=ssh", "-c", "user.signingkey=" + key, "tag", "-s", tag, "-m", message)
    assert rc == 0, out


class World:
    """A core repository ready to be cut: clean, suite green, `install.sh --dry-run` passing, a mirror to push to."""

    def __init__(self, tmp):
        self.tmp, self.env = Path(tmp), git_env(tmp)
        self.env["GIT_ALLOW_PROTOCOL"] = "file"
        self.key = keygen(tmp)
        self.allowed = str(self.tmp / "allowed_signers")
        code, _ = releasecut.trust_add(releasecut.Ctx(tmp, lib, allowed=self.allowed, env=self.env), self.key + ".pub")
        assert code == 0
        self.root, self.git = make_repo(tmp, "core", {"release.toml": CORE, "CHANGELOG.md": CHANGELOG, "docs/contract.md": CONTRACT, "install.sh": "#!/bin/sh\n"})
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "mirror.git")], env=self.env, check=True)
        self.git("remote", "add", "origin", str(self.tmp / "mirror.git"))
        self.install, self.calls = (0, "== retired paths\n   nothing to retire\n"), []
        self.gh_release, self.gh_lookup_error, self.gh_create_error = None, None, None
        self.github_bare = self.tmp / "up.git"
        self.ready()

    def ready(self):
        """The suite green for this tree."""
        releasecut.mark_green(self.ctx())

    def edit(self, files, message="change"):
        commit(self.root, self.git, files, message)
        self.ready()

    def read(self, rel):
        return (self.root / rel).read_text()

    def run(self, argv, cwd=None, input=None):
        self.calls.append(argv)
        if argv[0] == "bash" and argv[1].endswith("install.sh"):
            return self.install
        if argv[:2] == ["gh", "api"]:
            ref = "refs/tags/" + argv[4].rsplit("/", 1)[1]
            git = lib.run_git(self.github_bare, self.env)
            rc, sha = git("rev-parse", "--verify", ref)
            if rc != 0:
                return 1, "HTTP 404: Not Found"
            return (0, sha) if git("cat-file", "-t", sha.strip()) == (0, "tag\n") else (0, "")
        if argv[:2] == ["gh", "release"]:
            if argv[2] == "view":
                if self.gh_lookup_error:
                    return 1, self.gh_lookup_error
                return (0, self.gh_release) if self.gh_release else (1, "release not found\n")
            assert argv[2] == "create", argv
            if self.gh_create_error:
                return 1, self.gh_create_error
            assert self.gh_release is None, "duplicate release creation"
            self.gh_release = '{"isDraft":false,"isPrerelease":false}'
            return 0, ""
        return releasecut.run_program(argv, cwd, input)

    def ctx(self, **kw):
        kw.setdefault("remote", "origin")
        return releasecut.Ctx(self.root, lib, git=self.git, run=self.run, key=self.key, allowed=self.allowed,
                               today="2026-10-26", env=self.env, **kw)

    def cut(self, kind="minor", dry_run=False):
        return releasecut.cut(self.ctx(), kind, dry_run)

    def refused(self, fragment, kind="minor"):
        code, lines = self.cut(kind, dry_run=True)
        assert code == 2 and any(fragment in line for line in lines), lines
        assert self.git("tag", "-l")[1].strip() == ""                       # nothing was written
        return lines

    def add_notes(self, text):
        self.edit({"CHANGELOG.md": self.read("CHANGELOG.md").replace("## Unreleased\n", "## Unreleased\n\n" + text + "\n", 1)})


# ---- the clean path ------------------------------------------------------------------------------------------

def test_a_ready_tree_passes_every_check_and_a_dry_run_changes_nothing(tmp):
    w = World(tmp)
    code, lines = w.cut("minor", dry_run=True)
    assert code == 0 and "would cut v0.1.0" in lines[0], lines
    assert w.git("status", "--porcelain")[1] == "" and w.git("tag", "-l")[1] == ""
    assert [c for c in w.calls if c[1].endswith("install.sh")][0][2:] == ["--dry-run"]


def test_a_cut_commits_signs_verifies_and_pushes_the_tag_to_the_mirror_only(tmp):
    w = World(tmp)
    code, lines = w.cut("minor")
    assert code == 0, lines
    assert w.git("log", "-1", "--format=%s")[1].strip() == "release 0.1.0"
    assert 'version = "0.1.0"' in w.read("release.toml") and "[third_party.litellm]" in w.read("release.toml")      # the pins stay
    log = w.read("CHANGELOG.md")
    assert log.index("## Unreleased") < log.index("## 0.1.0 (2026-10-26)") < log.index("- the first change")
    verdict = lib.verify_tag(w.git, "v0.1.0", w.allowed, "free-llm")
    assert verdict["ok"] and verdict["sha"] == w.git("rev-parse", "HEAD")[1].strip(), verdict
    assert "- the first change" in w.git("tag", "-l", "--format=%(contents)", "v0.1.0")[1]
    assert lib.tag_commits(lib.run_git(w.tmp / "mirror.git", w.env)) == {"v0.1.0": verdict["sha"]}
    assert not any("github" in " ".join(c) for c in w.calls)


def test_the_next_cut_is_the_next_number(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    w.add_notes("- a fix")
    code, lines = w.cut("patch")
    assert code == 0, lines
    assert w.git("describe", "--tags", "--abbrev=0")[1].strip() == "v0.1.1"


# ---- every refusal -------------------------------------------------------------------------------------------

def test_a_dirty_tree_is_refused(tmp):
    w = World(tmp)
    (w.root / "stray.txt").write_text("x")
    w.refused("the tree is not clean")


def test_a_tree_the_suite_never_passed_is_refused(tmp):
    w = World(tmp)
    commit(w.root, w.git, {"x.txt": "x\n"}, "unproven")
    w.refused("no green full suite is recorded")


def test_an_install_dry_run_that_refuses_is_refused(tmp):
    w = World(tmp)
    w.install = (1, "== retired paths\n   refused (a directory): /etc/litellm\n")
    w.refused("install.sh --dry-run refused: refused (a directory): /etc/litellm")


def test_the_real_install_dry_run_of_this_checkout_passes():
    ctx = releasecut.Ctx(ROOT, lib)
    assert releasecut.check_install(ctx) == []


def test_a_release_toml_level_that_docs_contract_does_not_state_is_refused(tmp):
    w = World(tmp)
    w.edit({"release.toml": CORE.replace("contract = 1", "contract = 2")})
    w.refused("contract mismatch: release.toml says level 2, docs/contract.md section 0 says level 1")
    w.edit({"docs/contract.md": "# The contract\n\n## 1. The endpoints\n"})
    w.refused("docs/contract.md has no `## 0. The contract level`")


def test_a_release_toml_that_is_not_the_cores_is_refused(tmp):
    w = World(tmp)
    w.edit({"release.toml": CORE.replace('"free-llm"', '"free-llm-studio"')})
    w.refused("release.toml: product")


def test_an_engine_the_previous_tag_cannot_read_and_an_unannounced_level_change_are_refused(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    w.edit({"release.toml": w.read("release.toml").replace("engine = { writes = 1, reads = [1] }", "engine = { writes = 2, reads = [2] }"),
            "CHANGELOG.md": w.read("CHANGELOG.md").replace("## Unreleased\n", "## Unreleased\n\n- more\n", 1)})
    code, lines = w.cut("patch", dry_run=True)
    assert code == 2 and any("this release writes engine 2, the previous tag reads [1]" in line for line in lines), lines
    w.edit({"release.toml": w.read("release.toml").replace("writes = 2, reads = [2]", "writes = 1, reads = [1]").replace("contract = 1", "contract = 2"),
            "docs/contract.md": CONTRACT.replace("level 1", "level 2")})
    code, lines = w.cut("minor", dry_run=True)
    assert code == 2 and any("that is a MAJOR release" in line for line in lines), lines
    assert w.cut("major", dry_run=True)[0] == 0


def test_empty_release_notes_and_a_missing_key_are_refused(tmp):
    w = World(tmp)
    w.edit({"CHANGELOG.md": "# Changelog\n\n## Unreleased\n\n## 0.0.1 (2026-01-01)\n\n- old\n"})
    w.refused("no `## Unreleased` section with text")
    os.remove(w.key)
    w.refused("the signing key")


def test_every_reason_is_reported_at_once(tmp):
    w = World(tmp)
    (w.root / "stray.txt").write_text("x")
    w.install = (1, "boom")
    code, lines = w.cut("minor", dry_run=True)
    assert code == 2 and sum(1 for line in lines if line.startswith("  - ")) == 2, lines


def test_a_signature_that_does_not_verify_undoes_the_release_commit(tmp):
    w = World(tmp)
    ctx = w.ctx()
    ctx.key = keygen(tmp, "stranger")                       # signs with a key the allowed-signers file does not hold
    before = w.git("rev-parse", "HEAD")[1].strip()
    code, lines = releasecut.cut(ctx, "minor")
    assert code == 1 and "does not verify" in lines[0], lines
    assert w.git("rev-parse", "HEAD")[1].strip() == before and w.git("tag", "-l")[1].strip() == ""
    assert w.read("release.toml") == CORE


# ---- signatures, as a host verifies them -----------------------------------------------------------------------

def test_a_signed_tag_verifies_an_unsigned_and_a_lightweight_one_do_not(tmp):
    w = World(tmp)
    git = w.git
    git("-c", "gpg.format=ssh", "-c", "user.signingkey=" + w.key, "tag", "-s", "v0.7.0", "-m", "x")
    assert lib.verify_tag(git, "v0.7.0", w.allowed)["problems"] == ["v0.7.0 names version 0.0.0 in release.toml"]   # signed, but the manifest disagrees
    git("tag", "-a", "v0.8.0", "-m", "unsigned")
    assert any("signature does not verify" in p for p in lib.verify_tag(git, "v0.8.0", w.allowed)["problems"])
    git("tag", "v0.9.0")
    assert any("not an annotated tag" in p for p in lib.verify_tag(git, "v0.9.0", w.allowed)["problems"])
    assert lib.verify_tag(git, "v1.0.0", w.allowed)["ok"] is False


# ---- withdraw and publish ----------------------------------------------------------------------------------------

def test_a_withdrawn_candidate_is_never_offered_and_its_number_is_skipped(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    code, lines = releasecut.withdraw(w.ctx(), "v0.1.0")
    assert code == 0 and "number is skipped" in lines[0]
    assert lib.withdrawn_tags(w.git) == ["v0.1.0"]
    assert "withdrawn" in " ".join(lib.verify_tag(w.git, "v0.1.0", w.allowed)["problems"])
    assert "refs/rig/withdrawn/v0.1.0" in lib.run_git(w.tmp / "mirror.git", w.env)("for-each-ref")[1]
    w.add_notes("- again")
    code, lines = w.cut("minor")
    assert code == 0 and w.git("describe", "--tags", "--abbrev=0")[1].strip() == "v0.2.0", lines
    assert releasecut.withdraw(w.ctx(), "v9.9.9")[0] == 2


def test_publish_offers_a_verified_tag_and_is_inert_without_an_upstream(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    code, lines = releasecut.publish(w.ctx(), "v0.1.0")
    assert code == 0 and lib.published_tags(w.git) == ["v0.1.0"], lines
    assert "nothing was pushed to GitHub" in lines[-1] and not any(c[0] == "gh" for c in w.calls)
    assert "refs/rig/published/v0.1.0" in lib.run_git(w.tmp / "mirror.git", w.env)("for-each-ref")[1]
    code, lines = releasecut.withdraw(w.ctx(), "v0.1.0")
    assert code == 2 and "is published" in lines[0]
    w.git("tag", "-a", "v0.5.0", "-m", "unsigned")
    code, lines = releasecut.publish(w.ctx(), "v0.5.0")
    assert code == 2 and "REFUSED to publish v0.5.0" in lines[0], lines


def github_upstream(w, upstream="public"):
    """Use real Git push semantics with a local replacement for the GitHub transport."""
    target = "git@github.com:example/published.git"
    bare = w.github_bare
    assert w.git("remote", "add", "public", "https://github.com/example/fetch-only.git")[0] == 0
    assert w.git("remote", "set-url", "--push", "public", target)[0] == 0
    ctx = w.ctx(upstream=upstream)

    def git(*args, **kw):
        if "push" in args:
            # Map the actual selected GitHub endpoint to a bare repo, even after a config change.
            actual = w.git("remote", "get-url", "--push", "public")[1].strip()
            other = "git@github.com:example/other.git"
            locations = {target: bare, other: w.tmp / "other.git"}
            if "public" in args:
                args = tuple(str(locations[actual]) if arg == "public" else arg for arg in args)
            for url, path in locations.items():
                args = tuple(str(path) if arg == url else arg.replace("url." + url + ".", "url." + str(path) + ".")
                             for arg in args)
        return w.git(*args, **kw)

    ctx.git = git
    return ctx, bare


def init_bare(w, path):
    subprocess.run(["git", "init", "-q", "--bare", str(path)], env=w.env, check=True)
    return lib.run_git(path, w.env)


def test_publish_uses_the_configured_push_repo_and_does_not_recreate_its_release(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    for _ in range(2):
        code, lines = releasecut.publish(ctx, "v0.1.0")
        assert code == 0, lines
    assert upstream_git("rev-parse", "refs/tags/v0.1.0") == w.git("rev-parse", "refs/tags/v0.1.0")
    assert upstream_git("for-each-ref", "refs/rig/")[1] == ""
    calls = [c for c in w.calls if c[:2] == ["gh", "release"]]
    assert all(c[c.index("--repo") + 1] == "github.com/example/published" for c in calls), calls
    creates = [c for c in calls if c[2] == "create"]
    assert len(creates) == 1 and "--verify-tag" in creates[0]
    # the notes are the whole verified annotation, and the raw SSH signature block is not part of them
    notes = creates[0][creates[0].index("--notes") + 1]
    assert notes == "- the first change\n", repr(notes)


def test_publish_pushes_the_object_it_verified_even_when_the_tag_moves_after_the_mirror(tmp):
    """A tag replaced after the mirror accepted the publication: both endpoints still hold the object that was verified."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    signed = w.git("rev-parse", "refs/tags/v0.1.0")[1].strip()
    git = ctx.git

    def move_after_mirror_accepts(*args, **kw):
        result = git(*args, **kw)
        if "push" in args and any(arg.endswith(":refs/rig/published/v0.1.0") for arg in args):
            assert result[0] == 0, result
            assert w.git("tag", "-f", "-m", "replacement notes", "v0.1.0")[0] == 0      # an unsigned object on the same commit
        return result

    ctx.git = move_after_mirror_accepts
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 0, lines
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    assert mirror("rev-parse", "refs/tags/v0.1.0") == (0, signed + "\n")
    assert upstream_git("rev-parse", "refs/tags/v0.1.0") == (0, signed + "\n")
    create = next(c for c in w.calls if c[:3] == ["gh", "release", "create"])
    assert create[create.index("--notes") + 1] == "- the first change\n"                 # the signed annotation, not the replacement


def test_publish_binds_the_upstream_it_validated_before_the_mirror_push(tmp):
    """A destination changed after the mirror accepted: the tag still lands in the repo that was validated and queried."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    other_git = init_bare(w, w.tmp / "other.git")
    signed = w.git("rev-parse", "refs/tags/v0.1.0")[1].strip()
    git = ctx.git

    def redirect_after_mirror_accepts(*args, **kw):
        result = git(*args, **kw)
        if "push" in args and any(arg.endswith(":refs/rig/published/v0.1.0") for arg in args):
            assert result[0] == 0, result
            assert w.git("remote", "set-url", "--push", "public", "git@github.com:example/other.git")[0] == 0
        return result

    ctx.git = redirect_after_mirror_accepts
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 0, lines
    assert upstream_git("rev-parse", "refs/tags/v0.1.0") == (0, signed + "\n")
    assert not lib.tag_commits(other_git)
    calls = [c for c in w.calls if c[:2] == ["gh", "release"]]
    assert all(c[c.index("--repo") + 1] == "github.com/example/published" for c in calls), calls
    assert any(c[:2] == ["gh", "api"] for c in w.calls), w.calls                       # the object there was checked


def test_publish_refuses_to_publish_the_object_it_did_not_verify(tmp):
    """A tag unsigned when it was snapshotted and signed again while the run is under way: the pinned object is refused."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    fresh = w.tmp / "fresh.git"                       # a mirror that has not seen the tag: a bad push would be accepted
    init_bare(w, fresh)
    assert w.git("remote", "set-url", "origin", str(fresh))[0] == 0
    assert w.git("tag", "-f", "-m", "unsigned", "v0.1.0")[0] == 0
    ctx = w.ctx()
    swapped = False

    def sign_after_the_snapshot(*args, **kw):
        nonlocal swapped
        result = w.git(*args, **kw)
        if not swapped and args in (("rev-parse", "--verify", "refs/tags/v0.1.0"),
                                    ("cat-file", "-t", "refs/tags/v0.1.0")):
            swapped = True
            assert w.git("tag", "-d", "v0.1.0")[0] == 0
            sign_tag(w.git, w.key, "v0.1.0")          # the ref now names a correctly signed object
        return result

    ctx.git = sign_after_the_snapshot
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert swapped and code == 2 and "signature" in "\n".join(lines), lines
    assert not lib.published_tags(w.git)
    fresh_git = lib.run_git(fresh, w.env)
    assert not lib.published_tags(fresh_git) and not lib.tag_commits(fresh_git)


def test_publish_checks_the_github_tag_object_even_for_an_existing_release(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    init_bare(w, bare)
    # The push succeeds, but the repo seen by the API reports a different annotated object on the same commit.
    api_bare = w.tmp / "api.git"
    init_bare(w, api_bare)
    assert w.git("tag", "-a", "same-commit", "-m", "different annotation")[0] == 0
    assert w.git("push", str(api_bare), "refs/tags/same-commit:refs/tags/v0.1.0")[0] == 0
    w.github_bare = api_bare
    w.gh_release = '{"isDraft":false,"isPrerelease":false}'
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "tag object" in "\n".join(lines), lines
    assert not any(c[:2] == ["gh", "release"] for c in w.calls)


def test_publish_fails_when_github_does_not_report_the_tag_it_pushed(tmp):
    """The push succeeded, but the repo GitHub answers from has no such tag: the publication is incomplete, none is created."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    init_bare(w, bare)
    empty = w.tmp / "empty.git"
    init_bare(w, empty)
    w.github_bare = empty
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "tag object" in "\n".join(lines), lines
    assert not any(c[:2] == ["gh", "release"] for c in w.calls)
    assert lib.published_tags(w.git) == ["v0.1.0"]          # the mirror part stands; only the GitHub part is rerun


def test_withdraw_refuses_after_mirror_accepts_but_local_marker_fails(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx = w.ctx()

    def fail_local_marker(*args, **kw):
        if args[:2] == ("update-ref", "refs/rig/published/v0.1.0"):
            return 1, "ref lock failed"
        return w.git(*args, **kw)

    ctx.git = fail_local_marker
    assert releasecut.publish(ctx, "v0.1.0")[0] == 1
    assert not lib.published_tags(w.git)
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    assert lib.published_tags(mirror) == ["v0.1.0"]
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 2
    assert not lib.withdrawn_tags(w.git) and not lib.withdrawn_tags(mirror)
    assert releasecut.publish(w.ctx(), "v0.1.0")[0] == 0
    assert lib.published_tags(w.git) == ["v0.1.0"]


def test_withdraw_retries_a_partial_push_and_never_rewrites_a_conflicting_ref(tmp):
    """A withdrawal recorded here but not on the mirror is retried, and a marker the mirror already holds is not moved."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    hook = w.tmp / "mirror.git" / "hooks" / "update"
    hook.write_text('#!/bin/sh\nexit 1\n')
    hook.chmod(0o755)
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 1                    # locally recorded, not on the mirror
    assert lib.withdrawn_tags(w.git) == ["v0.1.0"] and not lib.withdrawn_tags(mirror)
    hook.unlink()
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 0                    # the retry completes it
    assert lib.withdrawn_tags(mirror) == ["v0.1.0"]
    w.add_notes("- again")
    assert w.cut("minor")[0] == 0 and w.git("describe", "--tags", "--abbrev=0")[1].strip() == "v0.2.0"
    parent = w.git("rev-parse", "refs/tags/v0.1.0^")[1].strip()
    tree = w.git("rev-parse", "refs/tags/v0.1.0^{tree}")[1].strip()
    unrelated = w.git("commit-tree", tree, "-m", "unrelated")[1].strip()      # a commit the release is not a descendant of
    assert w.git("push", "--force", str(w.tmp / "mirror.git"), unrelated + ":refs/rig/withdrawn/v0.1.0")[0] == 0
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 1                    # a conflicting marker is never rewritten
    assert mirror("rev-parse", "refs/rig/withdrawn/v0.1.0") == (0, unrelated + "\n")
    assert parent != unrelated


def test_mirror_refuses_a_destination_it_cannot_bind_to_one_endpoint(tmp):
    """Several push URLs, a URL git cannot carry on a command line, and a rewrite that could hijack the binding are refusals."""
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    equals, spaced = w.tmp / "mirror=2026.git", w.tmp / "space dir"
    init_bare(w, equals)
    init_bare(w, spaced)
    for name, path in (("equals", equals), ("spaced", spaced)):
        assert w.git("remote", "add", name, str(path))[0] == 0
        for verb, call in (("publish", releasecut.publish), ("withdraw", releasecut.withdraw)):
            code, lines = call(w.ctx(remote=name), "v0.1.0")
            assert code == 2 and "REFUSED" in lines[0] and name in lines[0], lines
        assert not lib.published_tags(w.git) and not lib.published_tags(mirror)
    assert releasecut.publish(w.ctx(remote=str(equals)), "v0.1.0")[0] == 2          # the same, given literally
    assert w.git("config", "url.%s.insteadOf" % (w.tmp / "hijack.git"), releasecut.ENDPOINT_PREFIX)[0] == 0
    assert releasecut.publish(w.ctx(), "v0.1.0")[0] == 2                            # a rewrite could hijack the binding
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 2
    assert not lib.published_tags(w.git) and not lib.published_tags(mirror) and not lib.withdrawn_tags(mirror)


def test_mirror_refuses_a_literal_destination_a_configured_rewrite_would_redirect(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    other = init_bare(w, w.tmp / "other.git")
    literal = str(w.tmp / "mirror.git")
    assert w.git("config", "url.%s.pushInsteadOf" % (w.tmp / "other.git"), literal)[0] == 0
    assert releasecut.publish(w.ctx(remote=literal), "v0.1.0")[0] == 2
    assert not lib.published_tags(w.git) and not lib.published_tags(mirror)
    assert not lib.published_tags(other) and not lib.tag_commits(other)


def test_mirror_refuses_ambiguous_push_urls_and_withdraw_fails_closed_offline(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    other = w.tmp / "other.git"
    other_git = init_bare(w, other)
    for path in (w.tmp / "mirror.git", other):
        assert w.git("remote", "set-url", "--push", "--add", "origin", str(path))[0] == 0
    assert releasecut.publish(w.ctx(), "v0.1.0")[0] == 2
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 2
    assert not lib.published_tags(w.git) and not lib.published_tags(mirror) and not lib.published_tags(other_git)
    assert w.git("config", "--unset-all", "remote.origin.pushurl")[0] == 0
    assert w.git("remote", "set-url", "origin", str(w.tmp / "unreachable.git"))[0] == 0
    assert releasecut.withdraw(w.ctx(), "v0.1.0")[0] == 1
    assert not lib.withdrawn_tags(w.git) and not lib.withdrawn_tags(mirror) and not lib.withdrawn_tags(other_git)


def test_publish_rejects_an_unresolved_or_ambiguous_upstream_before_writing(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    assert w.git("remote", "set-url", "--add", "--push", "public", "https://github.com/example/other.git")[0] == 0
    mirror = lib.run_git(w.tmp / "mirror.git", w.env)
    upstream_git = init_bare(w, bare)
    rewritten = "https://github.com/example/rewritten.git"
    assert w.git("config", "url.%s.pushInsteadOf" % bare, rewritten)[0] == 0
    for upstream in (str(bare), "public", "https://github.com/example", rewritten):
        ctx.upstream = upstream
        code, lines = releasecut.publish(ctx, "v0.1.0")
        assert code == 2 and "RELEASE_UPSTREAM" in "\n".join(lines), lines
        assert not lib.published_tags(w.git) and not lib.published_tags(mirror)
        assert not lib.tag_commits(upstream_git)
    assert not any(c[0] == "gh" for c in w.calls)


def test_publish_retries_a_failed_atomic_mirror_push_before_touching_github(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    mirror_path = w.tmp / "new-mirror.git"
    mirror = init_bare(w, mirror_path)
    assert w.git("remote", "set-url", "origin", str(mirror_path))[0] == 0
    hook = mirror_path / "hooks" / "update"
    hook.write_text('#!/bin/sh\ncase "$1" in refs/rig/published/*) exit 1;; esac\n')
    hook.chmod(0o755)
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "mirror" in "\n".join(lines) and "publish v0.1.0" in "\n".join(lines), lines
    assert not lib.tag_commits(mirror) and not lib.published_tags(mirror)
    assert not lib.published_tags(w.git) and not lib.tag_commits(upstream_git)
    assert not any(c[0] == "gh" for c in w.calls)
    hook.unlink()
    assert releasecut.publish(ctx, "v0.1.0")[0] == 0


def test_publish_retries_a_failed_upstream_push_without_calling_gh_early(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w, upstream="git@github.com:example/published.git")
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "upstream" in "\n".join(lines), lines
    assert lib.published_tags(w.git) == ["v0.1.0"]
    assert not any(c[0] == "gh" for c in w.calls)
    init_bare(w, bare)
    assert releasecut.publish(ctx, "v0.1.0")[0] == 0


def test_publish_preserves_an_existing_conflicting_upstream_tag(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    assert w.git("push", str(bare), "HEAD:refs/tags/v0.1.0")[0] == 0
    before = upstream_git("rev-parse", "refs/tags/v0.1.0")
    assert releasecut.publish(ctx, "v0.1.0")[0] == 1
    assert upstream_git("rev-parse", "refs/tags/v0.1.0") == before
    assert not any(c[0] == "gh" for c in w.calls)


def test_publish_retries_a_failed_github_create_with_the_same_tag(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    upstream_git = init_bare(w, bare)
    w.gh_create_error = "service unavailable"
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "service unavailable" in "\n".join(lines), lines
    before = upstream_git("rev-parse", "refs/tags/v0.1.0")
    assert before == w.git("rev-parse", "refs/tags/v0.1.0")
    w.gh_create_error = None
    assert releasecut.publish(ctx, "v0.1.0")[0] == 0
    assert upstream_git("rev-parse", "refs/tags/v0.1.0") == before


def test_publish_does_not_create_on_an_ambiguous_lookup_or_existing_draft(tmp):
    w = World(tmp)
    assert w.cut("minor")[0] == 0
    ctx, bare = github_upstream(w)
    init_bare(w, bare)
    w.gh_lookup_error = "HTTP 403: Resource not accessible"
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "HTTP 403" in "\n".join(lines), lines
    w.gh_lookup_error = None
    w.gh_release = '{"isDraft":true,"isPrerelease":false}'
    code, lines = releasecut.publish(ctx, "v0.1.0")
    assert code == 1 and "draft" in "\n".join(lines), lines
    assert not any(c[:3] == ["gh", "release", "create"] for c in w.calls)


# ---- trust, mark-green, the changelog ------------------------------------------------------------------------------

def test_trust_add_writes_one_line_once_and_prints_the_fingerprint(tmp):
    key = keygen(tmp)
    allowed = Path(tmp) / "sub" / "allowed_signers"
    ctx = releasecut.Ctx(tmp, lib, allowed=str(allowed), env=git_env(tmp))
    code, lines = releasecut.trust_add(ctx, key + ".pub")
    assert code == 0 and "SHA256:" in lines[1]
    releasecut.trust_add(ctx, key + ".pub")
    assert allowed.read_text().count("release@free-llm namespaces=\"git\" ssh-ed25519 ") == 1
    (Path(tmp) / "bad.pub").write_text("ssh-rsa AAAA x\n")
    assert releasecut.trust_add(ctx, str(Path(tmp) / "bad.pub"))[0] == 2


def test_mark_green_names_the_tree_and_refuses_a_dirty_one(tmp):
    w = World(tmp)
    (w.root / "stray.txt").write_text("x")
    assert releasecut.mark_green(w.ctx())[0] == 2


def test_roll_changelog_moves_the_unreleased_text_under_the_new_version():
    text = "# C\n\n## Unreleased\n\n- a\n- b\n\n## 0.1.0 (2026-01-01)\n\n- old\n"
    new, notes = releasecut.roll_changelog(text, "0.2.0", "2026-10-26")
    assert notes == "- a\n- b\n"
    assert new == "# C\n\n## Unreleased\n\n## 0.2.0 (2026-10-26)\n\n- a\n- b\n\n## 0.1.0 (2026-01-01)\n\n- old\n"
    assert releasecut.roll_changelog("# C\n\n## Unreleased\n\n", "0.2.0", "d")[0] is None
    assert releasecut.roll_changelog(None, "0.2.0", "d")[0] is None


def test_the_repos_own_changelog_holds_an_unreleased_section_with_text():
    with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as fh:
        new, notes = releasecut.roll_changelog(fh.read(), "0.1.0", "2026-10-26")
    assert new is not None and notes.strip()


def test_the_command_line_runs_describe_from_the_checkout():
    done = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "release"), "describe"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    assert done.returncode == 0 and done.stdout.strip()[:1].isdigit(), done.stdout


if __name__ == "__main__":
    sys.exit(run_tests(globals()))
