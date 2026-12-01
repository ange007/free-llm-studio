"""The logic behind rig/rig-release: `cut --candidate` and its refusals, `withdraw`, `publish`, `trust add`, `describe`, `mark-green`.

Design docs/design/2026-10-25-self-update-from-release-tags.md, section 1. Every check is a small function that answers a list of reasons
(empty = pass); `cut` runs them all and refuses on any one. What a check needs from the machine comes through `Ctx`: a git callable, a `run`
for other programs (rig-ship, ssh-keygen, slot-test, gh, ssh), and the key and allowed-signers paths. A test hands a `Ctx` with a real
throwaway repository and a stub `run`; nothing here talks to a host unless `run` does.
"""
import json
import os
import re
import sys
import datetime
import importlib.util
import subprocess

MODULES = ("releasecut.py", "releaselib.py")
HERE = os.path.dirname(os.path.realpath(__file__))
UNRELEASED = "## Unreleased"
GREEN_FILE = "rig-suite-green"                       # in the git dir: one `tree <sha> <date>` line per full-suite-green tree
SERV1_RECORD = "/var/lib/rig-release/installed.json"


def load_lib(root):
    """The shared release library: the core's `core/lib/release.py` once the pin carries it, else rig/releaselib.py (the same interface)."""
    for path in (os.path.join(root, "core", "lib", "release.py"), os.path.join(HERE, "releaselib.py")):
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location("release_lib", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if getattr(mod, "API", None) == 1:
                return mod
    raise SystemExit("rig-release: no release library (core/lib/release.py or rig/releaselib.py, API 1)")


def run_program(argv, cwd=None, input=None):
    """(returncode, merged output) of a program; a missing one is rc 127."""
    try:
        p = subprocess.run(argv, cwd=cwd, input=input, stdin=None if input is not None else subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        return 127, str(exc)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def default_core_checkout(home):
    """The core checkout: ~/Domains/free-llm. rig/rig-ship (core_repo_facts) carries the same rule."""
    new = os.path.join(home, "Domains", "free-llm")
    old = os.path.join(home, "Domains", "free-llm-core")  # alias until the next release
    return old if not os.path.isdir(new) and os.path.isdir(old) else new  # alias until the next release


class Ctx:
    """What the machine says: the repository, the library, how to run a program, the signing key, the allowed-signers file, the mirror."""

    def __init__(self, root, lib, git=None, run=run_program, key=None, allowed=None, remote="origin", core_repo=None, upstream="",
                 record=None, today=None, env=None):
        home = os.path.expanduser("~")
        self.root, self.lib, self.run, self.env = str(root), lib, run, env
        self.git = git or lib.run_git(root, env)
        self.key = key or os.path.join(home, ".ssh", "free-llm-release")
        self.allowed = allowed or os.path.join(home, ".config", "free-llm", "allowed_signers")
        self.remote, self.upstream, self.record = remote, upstream, record
        self.core_repo = core_repo or os.environ.get("CORE_PIN_REPO") or default_core_checkout(home)
        self.today = today or datetime.date.today().isoformat()

    def read(self, rev, path):
        rc, out = self.git("show", "%s:%s" % (rev, path))
        return out if rc == 0 else None

    def gitdir_file(self, name):
        return os.path.join(self.root, self.git("rev-parse", "--git-path", name)[1].strip())


# ---- the checks of `cut` (design section 1, items 1-6), each -> [reasons] ------------------------------------------------------------

def check_tree(ctx, installed="installed"):
    """1. The tree is clean; HEAD is `installed` or a descendant of it; the operator's last full suite is green for this very tree."""
    bad = []
    if ctx.git("status", "--porcelain")[1].strip():
        bad.append("the tree is not clean: commit or stash first")
    if ctx.git("rev-parse", "--verify", "-q", installed + "^{commit}")[0] != 0:
        bad.append("there is no `%s` ref to cut from" % installed)
    elif ctx.git("merge-base", "--is-ancestor", installed, "HEAD")[0] != 0:
        bad.append("HEAD is not `%s` or a descendant of it: a candidate is a descendant of what runs" % installed)
    tree = ctx.git("rev-parse", "HEAD^{tree}")[1].strip()
    try:
        with open(ctx.gitdir_file(GREEN_FILE), encoding="utf-8") as fh:
            green = {line.split()[1] for line in fh if line.startswith("tree ") and len(line.split()) > 1}
    except OSError:
        green = set()
    if tree not in green:
        bad.append("no green full suite is recorded for tree %s: run the full suite, then `rig/rig-release mark-green`" % tree[:12])
    return bad


def check_migrations(ctx):
    """2. `migrations/` holds no step (v1 carries none)."""
    files = [f for f in ctx.git("ls-tree", "-r", "--name-only", "HEAD", "migrations/")[1].splitlines()
             if os.path.basename(f) != ".gitkeep" and not os.path.basename(f).lower().startswith("readme")]
    return ["migrations/ holds %d step(s) (%s): v1 carries no migrations" % (len(files), ", ".join(files[:3]))] if files else []


def check_plan(result, manifest, post):
    """3. The plan: any refusal fails; every after-write step is covered by a [[post]] entry; every RUN_ON_WRITE / KEY_PAIRS job is in
    `side_effects`. `result`: the JSON of `rig-ship --plan-only`, or None when it gave none."""
    if result is None:
        return ["rig-ship --plan-only gave no result"]
    bad = ["plan refusal: %s: %s" % (r["path"] or "(range)", r["why"].splitlines()[0]) for r in result["refusals"]]
    for verb, role, name in result["needs"]:
        if (verb, role, name) not in post:
            bad.append("an uncovered step: %s %s on the %s host needs a [[post]] entry in release.toml" % (verb, name, role))
    for name in result["side_effects"]:
        if name not in manifest.get("side_effects", []):
            bad.append("an unlisted side effect: %s is not in release.toml side_effects" % name)
    return bad


def check_contract(ctx, manifest, pin_commit, core_manifest):
    """4. (studio only) `core.pin` names the commit of a verified core tag, and that tag's `contract` equals this release's."""
    bad = []
    tag = manifest.get("core", "")
    if not tag:
        return ["release.toml names no core tag: the studio pins a verified core release (core = \"vX.Y.Z\")"]
    if core_manifest is None:
        bad.append("the pinned core has no release.toml: the contract level of core/ is unknown")
    elif core_manifest.get("contract") != manifest["contract"]:
        bad.append("contract mismatch: this release says level %s, the pinned core serves level %s" % (manifest["contract"], core_manifest.get("contract")))
    core_git = ctx.lib.run_git(ctx.core_repo, ctx.env)
    verdict = ctx.lib.verify_tag(core_git, tag, ctx.allowed, "free-llm")
    if not verdict["ok"]:
        bad.append("core tag %s is not verified in %s: %s" % (tag, ctx.core_repo, "; ".join(verdict["problems"])))
    elif verdict["sha"] != pin_commit:
        bad.append("core.pin names %s, but core tag %s is %s" % ((pin_commit or "nothing")[:12], tag, verdict["sha"][:12]))
    return bad


def two_version_pair(ctx, got, cand_sha="", installed="installed"):
    """(argv, mode) for the s4 gate, or (None, refusal). The pair is named by IMMUTABLE commit SHAs -
    `tags[prev]` for the previous unreleased tag and `HEAD` for the candidate - because a ref that can
    move is not something the other side of the pair can re-read: the reader must load the bytes that
    actually shipped. A first tag has no previous tag, so `installed` stands in and the mode says
    `bootstrap`: one version, never sold as a two-version pair."""
    tags, prev = got["tags"], got["previous"]
    cand = (cand_sha or ctx.git("rev-parse", "HEAD")[1].strip()).strip()
    if not cand:
        return None, ["the candidate commit SHA could not be read (git rev-parse HEAD)"]
    if not re.match(r"^[0-9a-f]{40}$", cand):
        return None, ["the candidate %r is not an immutable 40-hex commit SHA" % cand]
    if prev:
        prev_sha = (tags.get(prev) or "").strip()
        if not re.match(r"^[0-9a-f]{40}$", prev_sha):
            return None, ["the previous tag %s names no immutable commit SHA in this repository" % prev]
        argv = ["--two-version-prev", prev_sha]
        mode = "two-version"
    else:
        prev_sha = ctx.git("rev-parse", "--verify", "%s^{commit}" % installed)[1].strip()
        if not re.match(r"^[0-9a-f]{40}$", prev_sha):
            return None, ["there is no previous tag and `%s` does not resolve: a one-version bootstrap "
                          "needs the installed SHA" % installed]
        argv = ["--two-version-prev", prev_sha, "--two-version-bootstrap"]
        mode = "bootstrap"
    return argv + ["--two-version-cand", cand], mode


def mutation_pair(argv):
    """The same frozen pair under the mutation suite's own option names. A pytest session refuses two
    suites that both declare `--two-version-prev`, so `cut` hands each suite its own spelling of the one
    pair `two_version_pair` resolved; the environment defaults (TWO_VERSION_PREV, TWO_VERSION_CAND) are
    the pair's, so one export serves both."""
    return [a.replace("--two-version", "--mutation") for a in argv]


def check_two_version(ctx, got=None, cand_sha="", installed="installed"):
    """5. The two-version gate (design s4), run as its own slot for each of the two release-only suites:

    * `tests/two-version` - the previous release's state readers read files this candidate really wrote,
      and this candidate's readers read files the previous release really wrote (settings, bridge state,
      the gateway policy files and the contract files), one real producer -> real reader per surface with
      observables;
    * `tests/mutation` - the other side of the same agreement: when a producer's own source stops writing
      a required contract field, or loses the line that writes the artifact at all, or never runs, the
      other version's reader must fail closed instead of presenting a value it did not read.

    Both suites read the immutable pair `two_version_pair` resolves, each under its own option names
    (`mutation_pair`): a pytest session refuses two suites that both declare `--two-version-prev`. Each
    suite is its own slot run, never both suites in one pytest process: a suite's `conftest` reaches its
    test modules through the shared stem name `conftest`, so two of them in one process let the second
    suite's conftest stand in for the first one's (the same reason rig/pt.py:by_dir keeps tier 2 apart).
    A first tag runs both as a one-version bootstrap. A release that cannot prove a surface's writer
    against the other version's reader - or that a reader refuses a writer that stopped - refuses the
    cut, and the refusal names which of the two suites did not run green."""
    for suite, why in (("tests/two-version", "the two-version test"),
                       ("tests/mutation", "the producer-mutation test")):
        if not ctx.git("ls-tree", "-r", "--name-only", "HEAD", "%s/" % suite)[1].strip():
            return ["%s (%s/, design step s4) does not exist: no release can be cut without it"
                    % (why, suite)]
    if got is None:
        got, bad = facts(ctx)
        if got is None:
            return ["cannot resolve the release pair for the two-version gate: " + "; ".join(bad)]
    argv, mode = two_version_pair(ctx, got, cand_sha, installed)
    if argv is None:
        return mode
    bad = []
    for suite, why in (("tests/two-version", "the two-version test"),
                       ("tests/mutation", "the producer-mutation test")):
        pair = argv if suite == "tests/two-version" else mutation_pair(argv)
        rc, out = ctx.run([os.path.join(ctx.root, "rig", "slot-test"), "two-version", suite] + pair,
                          cwd=ctx.root)
        if rc != 0:
            bad.append("%s failed (%s pair):\n%s" % (why, mode, out[-800:]))
    return bad


def check_engine(manifest, previous):
    """6. `engine.writes` is among the previous tag's `engine.reads`; a changed contract level is a MAJOR release (kind is checked by the caller)."""
    if previous is not None and manifest["engine"]["writes"] not in previous["engine"]["reads"]:
        return ["engine: this release writes engine %s, the previous tag reads %s" % (manifest["engine"]["writes"], previous["engine"]["reads"])]
    return []


def roll_changelog(text, version, today):
    """CHANGELOG.md text -> (new text, notes): the body of `## Unreleased` moves under `## <version> (<date>)`. (None, "") when there is none."""
    found = re.search(r"^## Unreleased[ \t]*\n(.*?)(?=^## |\Z)", text or "", re.M | re.S)
    if not found or not found.group(1).strip():
        return None, ""
    notes = found.group(1).strip() + "\n"
    new = text[:found.start()] + "%s\n\n## %s (%s)\n\n%s\n" % (UNRELEASED, version, today, notes) + text[found.end():]
    return new, notes


def last_json(out, event):
    """The last line of `out` that is a JSON object of this `event`, or None."""
    for line in reversed(out.splitlines()):
        if line.startswith("{"):
            try:
                got = json.loads(line)
            except ValueError:
                continue
            if got.get("event") == event:
                return got
    return None


# ---- cut ------------------------------------------------------------------------------------------------------------------------------

def facts(ctx):
    """What `cut` reads about the repository: manifest, tags, previous tag and its manifest. -> dict, or (None, [reason])."""
    lib = ctx.lib
    try:
        with open(os.path.join(ctx.root, "release.toml"), encoding="utf-8") as fh:
            manifest = lib.load_manifest(fh.read())
    except OSError:
        return None, ["there is no release.toml at the repository root"]
    except lib.ReleaseError as exc:
        return None, ["release.toml: " + p for p in exc.problems]
    tags = lib.tag_commits(ctx.git)
    gone = lib.withdrawn_tags(ctx.git)
    live = [t for t in tags if t not in gone]
    prev = lib.latest(live)
    prev_text = ctx.read(tags[prev], "release.toml") if prev else None
    try:
        prev_manifest = lib.load_manifest(prev_text) if prev_text else None
    except lib.ReleaseError:
        prev_manifest = None
    return {"manifest": manifest, "tags": tags, "withdrawn": gone, "previous": prev, "previous_manifest": prev_manifest}, []


def cut(ctx, kind, dry_run=False, installed="installed"):
    """`rig-release cut --candidate <kind>` -> (exit code, [lines]). 0 = the tag was cut (or, dry run, would be); 2 = refused, nothing changed."""
    lib = ctx.lib
    got, bad = facts(ctx)
    if got is None:
        return 2, ["REFUSED"] + ["  " + b for b in bad]
    manifest, prev = got["manifest"], got["previous"]
    bad += check_tree(ctx, installed) + check_migrations(ctx)
    for what, path in (("signing key", ctx.key), ("allowed-signers file", ctx.allowed)):
        if not os.path.isfile(path):
            bad.append("the %s %s does not exist (design section 4: create it once, `rig-release trust add`)" % (what, path))
    sha = ctx.git("rev-parse", "HEAD")[1].strip()
    base = prev or installed
    rc, out = ctx.run([os.path.join(ctx.root, "rig", "rig-ship"), "--plan-only", sha, "--from", base, "--json"], cwd=ctx.root)
    bad += check_plan(last_json(out, "plan-only"), manifest, set(lib.post_entries(manifest)))
    if manifest["product"] == "free-llm-studio":
        pin = re.search(r"^commit ([0-9a-f]{40})$", ctx.read("HEAD", "core.pin") or "", re.M)
        core_text = ctx.read("HEAD", "core/release.toml")
        try:
            core_manifest = lib.load_manifest(core_text) if core_text else None
        except lib.ReleaseError:
            core_manifest = None
        bad += check_contract(ctx, manifest, pin.group(1) if pin else "", core_manifest)
    bad += check_two_version(ctx, got, sha, installed) + check_engine(manifest, got["previous_manifest"])
    if got["previous_manifest"] and got["previous_manifest"]["contract"] != manifest["contract"] and kind != "major":
        bad.append("the contract level moved from %s to %s: that is a MAJOR release" % (got["previous_manifest"]["contract"], manifest["contract"]))
    version = ".".join(str(n) for n in lib.next_version(kind, list(got["tags"]), got["withdrawn"]))
    tag = "v" + version
    changelog = ctx.read("HEAD", "CHANGELOG.md")
    new_log, notes = roll_changelog(changelog, version, ctx.today)
    if new_log is None:
        bad.append("CHANGELOG.md has no `%s` section with text: the tag's message is the notes" % UNRELEASED)
    if bad:
        return 2, ["REFUSED %s - nothing was changed:" % tag] + ["  - " + b.replace("\n", "\n    ") for b in bad]
    if dry_run:
        return 0, ["would cut %s (%s) on %s: every check passed" % (tag, kind, sha[:12])]
    return _sign_and_push(ctx, manifest["product"], tag, version, new_log, notes)


def _sign_and_push(ctx, product, tag, version, new_log, notes):
    """Write release.toml and the CHANGELOG, commit `release <version>`, sign the tag, verify it, push the tag to the mirror ONLY."""
    lib, lines = ctx.lib, []
    path = os.path.join(ctx.root, "release.toml")
    with open(path, encoding="utf-8") as fh:
        text = lib.with_version(fh.read(), version)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    with open(os.path.join(ctx.root, "CHANGELOG.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(new_log)
    before = ctx.git("rev-parse", "HEAD")[1].strip()
    steps = (("add", "release.toml", "CHANGELOG.md"), ("commit", "-q", "-m", "release " + version),
             ("-c", "gpg.format=ssh", "-c", "user.signingkey=" + ctx.key, "tag", "-s", tag, "-F", "-"))
    for i, step in enumerate(steps):
        rc, out = ctx.git(*step, input=notes) if i == 2 else ctx.git(*step)
        if rc != 0:
            ctx.git("tag", "-d", tag)
            ctx.git("reset", "-q", "--hard", before)
            return 1, ["FAILED at `git %s`: %s (the release commit is undone)" % (step[0] if i < 2 else "tag", out.strip()[-300:])]
    verdict = lib.verify_tag(ctx.git, tag, ctx.allowed, product)
    if not verdict["ok"]:
        ctx.git("tag", "-d", tag)
        ctx.git("reset", "-q", "--hard", before)
        return 1, ["FAILED: the signed tag does not verify (%s); the release commit is undone" % "; ".join(verdict["problems"])]
    lines.append("signed %s at %s" % (tag, verdict["sha"][:12]))
    rc, out = ctx.git("push", ctx.remote, "refs/tags/%s:refs/tags/%s" % (tag, tag))
    lines.append("pushed %s to %s (the mirror only)" % (tag, ctx.remote) if rc == 0 else "the tag is signed here, but the push to %s FAILED: %s" % (ctx.remote, out.strip()[-200:]))
    return (0 if rc == 0 else 1), lines


# ---- withdraw, publish, trust, describe, mark-green ---------------------------------------------------------------------------------

def withdraw(ctx, tag):
    """A candidate that failed: `refs/rig/withdrawn/<tag>` on this clone and the mirror. Refused for a published tag or an unknown one."""
    lib = ctx.lib
    tags = lib.tag_commits(ctx.git)
    if tag not in tags:
        return 2, ["REFUSED: no tag %s here" % tag]
    if tag in lib.published_tags(ctx.git):
        return 2, ["REFUSED: %s is published: users may have it; cut a PATCH that fixes it instead" % tag]
    ctx.git("update-ref", lib.WITHDRAWN + tag, tags[tag])
    rc, out = ctx.git("push", ctx.remote, "%s%s:%s%s" % (lib.WITHDRAWN, tag, lib.WITHDRAWN, tag))
    return 0, ["withdrew %s: never offered, its number is skipped" % tag] + ([] if rc == 0 else ["the push to %s FAILED: %s" % (ctx.remote, out.strip()[-200:])])


def serv1_record(ctx):
    """serv1's record of what is installed: a file named by `--record`, else read from serv1 (read-only)."""
    if ctx.record:
        with open(ctx.record, encoding="utf-8") as fh:
            return json.load(fh)
    rc, out = ctx.run(["ssh", "root@" + os.environ.get("RIG_SHIP_HV", "192.168.1.152"), "cat", SERV1_RECORD])
    return json.loads(out) if rc == 0 else None


def publish(ctx, tag):
    """After the candidate was installed here through the updater: offer it (`refs/rig/published/<tag>`) and, when an upstream is set, push it
    there with its notes. With no upstream the GitHub part is inert."""
    lib = ctx.lib
    verdict = lib.verify_tag(ctx.git, tag, ctx.allowed)
    bad = list(verdict["problems"])
    try:
        record = serv1_record(ctx)
    except (OSError, ValueError):
        record = None
    if record is None:
        bad.append("serv1's record could not be read: a tag is published only after the updater installed it")
    else:
        bad += ["serv1's record: " + p for p in lib.validate_record(record)]
        if record.get("tag") != tag or record.get("commit") != verdict["sha"]:
            bad.append("serv1's record says %s at %s: %s was not installed through the updater" % (record.get("tag"), (record.get("commit") or "")[:12], tag))
    if bad:
        return 2, ["REFUSED to publish %s:" % tag] + ["  - " + b for b in bad]
    ctx.git("update-ref", lib.PUBLISHED + tag, verdict["sha"])
    lines = ["published %s (offered to updaters)" % tag]
    pushes = [("refs/tags/%s:refs/tags/%s" % (tag, tag)), "%s%s:%s%s" % (lib.PUBLISHED, tag, lib.PUBLISHED, tag)]
    rc, out = ctx.git("push", ctx.remote, *pushes)
    lines.append("pushed to %s" % ctx.remote if rc == 0 else "the push to %s FAILED: %s" % (ctx.remote, out.strip()[-200:]))
    if not ctx.upstream:
        return 0, lines + ["no upstream is set (RELEASE_UPSTREAM): nothing was pushed to GitHub"]
    rc, out = ctx.git("push", ctx.upstream, "refs/tags/%s:refs/tags/%s" % (tag, tag))
    lines.append("pushed %s to %s" % (tag, ctx.upstream) if rc == 0 else "the push to %s FAILED: %s" % (ctx.upstream, out.strip()[-200:]))
    rc, out = ctx.run(["gh", "release", "create", tag, "--verify-tag", "--notes", ctx.git("tag", "-l", "--format=%(contents)", tag)[1]], cwd=ctx.root)
    return 0, lines + ["GitHub release %s" % ("created" if rc == 0 else "NOT created: " + out.strip()[-200:])]


KEY_LINE = re.compile(r"^(ssh-ed25519|sk-ssh-ed25519@openssh\.com) [A-Za-z0-9+/=]+( .*)?$")


def trust_add(ctx, pub_path):
    """Add a public key to the allowed-signers file (principal `release@free-llm`, namespace git) and print its fingerprint to confirm."""
    with open(pub_path, encoding="utf-8") as fh:
        line = fh.read().strip()
    if not KEY_LINE.match(line):
        return 2, ["REFUSED: %s is not one ssh ed25519 public key line" % pub_path]
    entry = 'release@free-llm namespaces="git" %s' % " ".join(line.split()[:2])
    old = open(ctx.allowed, encoding="utf-8").read() if os.path.isfile(ctx.allowed) else ""
    os.makedirs(os.path.dirname(ctx.allowed) or ".", exist_ok=True)
    if entry not in old.splitlines():
        with open(ctx.allowed, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(old + ("" if not old or old.endswith("\n") else "\n") + entry + "\n")
    rc, out = ctx.run(["ssh-keygen", "-lf", pub_path])
    return 0, ["%s now trusts the key" % ctx.allowed, out.strip() if rc == 0 else "fingerprint unavailable: " + out.strip(),
               "confirm it matches the key GitHub holds, then lay the file on serv1 with the host installer"]


def mark_green(ctx):
    """Record that the full suite is green for this tree. The tree must be clean: the record names HEAD's tree."""
    if ctx.git("status", "--porcelain")[1].strip():
        return 2, ["REFUSED: the tree is not clean; the record would name a tree that is not what was tested"]
    tree = ctx.git("rev-parse", "HEAD^{tree}")[1].strip()
    with open(ctx.gitdir_file(GREEN_FILE), "a", encoding="utf-8") as fh:
        fh.write("tree %s %s\n" % (tree, ctx.today))
    return 0, ["recorded: the full suite is green for tree %s" % tree[:12]]


def describe(ctx, rev="HEAD"):
    return 0, [ctx.lib.describe(ctx.git, rev)]


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="rig-release", description="Cut, withdraw and publish release tags of this repo.")
    ap.add_argument("--remote", default=os.environ.get("RIG_RELEASE_MIRROR", "origin"), help="the mirror remote tags are pushed to (default origin)")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("mark-green")
    d = sub.add_parser("describe")
    d.add_argument("rev", nargs="?", default="HEAD")
    c = sub.add_parser("cut")
    c.add_argument("--candidate", nargs="?", const="patch", choices=("patch", "minor", "major"), required=True)
    c.add_argument("--dry-run", action="store_true", help="run every check, change nothing")
    sub.add_parser("withdraw").add_argument("tag")
    p = sub.add_parser("publish")
    p.add_argument("tag")
    p.add_argument("--record", help="a file holding serv1's installed.json (default: read it from serv1)")
    t = sub.add_parser("trust")
    t.add_argument("action", choices=("add",))
    t.add_argument("pub")
    t.add_argument("--to", help="the allowed-signers file (default ~/.config/free-llm/allowed_signers)")
    args = ap.parse_args(argv)
    root = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE, text=True).stdout.strip()
    ctx = Ctx(root, load_lib(root), key=os.environ.get("RIG_RELEASE_KEY"), allowed=getattr(args, "to", None) or os.environ.get("RIG_RELEASE_ALLOWED"),
              remote=args.remote, upstream=os.environ.get("RELEASE_UPSTREAM", ""), record=getattr(args, "record", None))
    code, lines = {"mark-green": lambda: mark_green(ctx), "describe": lambda: describe(ctx, getattr(args, "rev", "HEAD")),
                   "cut": lambda: cut(ctx, args.candidate, args.dry_run), "withdraw": lambda: withdraw(ctx, getattr(args, "tag", "")),
                   "publish": lambda: publish(ctx, getattr(args, "tag", "")), "trust": lambda: trust_add(ctx, args.pub)}[args.verb]()
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
