"""The logic behind tools/release: `cut --candidate` and its refusals, `withdraw`, `publish`, `trust add`, `describe`, `mark-green`.

Every check is a small function that answers a list of reasons (empty = pass); `cut` runs them all and refuses on any one. What a check needs
from the machine comes through `Ctx`: a git callable, a `run` for other programs (`install.sh --dry-run`, ssh-keygen, gh), and the key and
allowed-signers paths. A test hands a `Ctx` with a real throwaway repository and a stub `run`; nothing here talks to a host unless `run` does.

The core has no plan tool and no migrations, so two of the studio's checks are the core's own: the install dry run (`install.sh --dry-run`
refuses a retired path it may not touch) and the contract level (`release.toml` `contract` equals the number `docs/contract.md` section 0 states).
"""
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import uuid

HERE = os.path.dirname(os.path.realpath(__file__))
PRODUCT = "free-llm"
UNRELEASED = "## Unreleased"
GREEN_FILE = "free-llm-suite-green"                  # in the git dir: one `tree <sha> <date>` line per full-suite-green tree
LEVEL = re.compile(r"^One number names the whole contract: \*\*level (\d+)\*\*", re.M)


def load_lib(root):
    """The shared release library: `lib/release.py` of the checkout being cut (API 1)."""
    path = os.path.join(root, "lib", "release.py")
    if os.path.isfile(path):
        spec = importlib.util.spec_from_file_location("release_lib", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if getattr(mod, "API", None) == 1:
            return mod
    raise SystemExit("release: no release library (lib/release.py, API 1)")


def run_program(argv, cwd=None, input=None):
    """(returncode, merged output) of a program; a missing one is rc 127."""
    try:
        p = subprocess.run(argv, cwd=cwd, input=input, stdin=None if input is not None else subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except OSError as exc:
        return 127, str(exc)
    return p.returncode, p.stdout.decode("utf-8", "replace")


class Ctx:
    """What the machine says: the repository, the library, how to run a program, the signing key, the allowed-signers file, the mirror."""

    def __init__(self, root, lib, git=None, run=run_program, key=None, allowed=None, remote="origin", upstream="", today=None, env=None):
        home = os.path.expanduser("~")
        self.root, self.lib, self.run, self.env = str(root), lib, run, env
        self.git = git or lib.run_git(root, env)
        self.key = key or os.path.join(home, ".ssh", "free-llm-release")
        self.allowed = allowed or os.path.join(home, ".config", "free-llm", "allowed_signers")
        self.remote, self.upstream = remote, upstream
        self.today = today or datetime.date.today().isoformat()

    def read(self, rev, path):
        rc, out = self.git("show", "%s:%s" % (rev, path))
        return out if rc == 0 else None

    def gitdir_file(self, name):
        return os.path.join(self.root, self.git("rev-parse", "--git-path", name)[1].strip())


# ---- the checks of `cut`, each -> [reasons] ------------------------------------------------------------------------------------------

def check_tree(ctx):
    """1. The tree is clean and the operator's last full suite is green for this very tree (`mark-green` records it)."""
    bad = []
    if ctx.git("status", "--porcelain")[1].strip():
        bad.append("the tree is not clean: commit or stash first")
    tree = ctx.git("rev-parse", "HEAD^{tree}")[1].strip()
    try:
        with open(ctx.gitdir_file(GREEN_FILE), encoding="utf-8") as fh:
            green = {line.split()[1] for line in fh if line.startswith("tree ") and len(line.split()) > 1}
    except OSError:
        green = set()
    if tree not in green:
        bad.append("no green full suite is recorded for tree %s: run every tests/ script, then `tools/release mark-green`" % tree[:12])
    return bad


def check_install(ctx):
    """2. `install.sh --dry-run` of the committed tree passes: no retired row names a path the installer may not touch."""
    rc, out = ctx.run(["bash", os.path.join(ctx.root, "install.sh"), "--dry-run"], cwd=ctx.root)
    if rc == 0:
        return []
    refused = [line.strip() for line in out.splitlines() if "refused" in line]
    return ["install.sh --dry-run refused: " + (refused[0] if refused else out.strip()[-200:])] + refused[1:3]


def contract_level(text):
    """The number `docs/contract.md` section 0 states (`**level N**`), or None."""
    found = LEVEL.search(text or "")
    return int(found.group(1)) if found else None


def check_contract(ctx, manifest):
    """3. `release.toml contract` equals the level docs/contract.md section 0 states."""
    level = contract_level(ctx.read("HEAD", "docs/contract.md"))
    if level is None:
        return ["docs/contract.md has no `## 0. The contract level` with `**level N**`"]
    if level != manifest["contract"]:
        return ["contract mismatch: release.toml says level %s, docs/contract.md section 0 says level %s" % (manifest["contract"], level)]
    return []


def check_engine(manifest, previous):
    """4. `engine.writes` is among the previous tag's `engine.reads`; a changed contract level is a MAJOR release (kind is checked by the caller)."""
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


# ---- cut ------------------------------------------------------------------------------------------------------------------------------

def facts(ctx):
    """What `cut` reads about the repository: manifest, tags, previous tag and its manifest. -> (dict, []) or (None, [reason])."""
    lib = ctx.lib
    try:
        with open(os.path.join(ctx.root, "release.toml"), encoding="utf-8") as fh:
            manifest = lib.load_manifest(fh.read(), PRODUCT)
    except OSError:
        return None, ["there is no release.toml at the repository root"]
    except lib.ReleaseError as exc:
        return None, ["release.toml: " + p for p in exc.problems]
    tags = lib.tag_commits(ctx.git)
    gone = lib.withdrawn_tags(ctx.git)
    prev = lib.latest([t for t in tags if t not in gone])
    prev_text = ctx.read(tags[prev], "release.toml") if prev else None
    try:
        prev_manifest = lib.load_manifest(prev_text, PRODUCT) if prev_text else None
    except lib.ReleaseError:
        prev_manifest = None
    return {"manifest": manifest, "tags": tags, "withdrawn": gone, "previous": prev, "previous_manifest": prev_manifest}, []


def cut(ctx, kind, dry_run=False):
    """`tools/release cut --candidate <kind>` -> (exit code, [lines]). 0 = the tag was cut (or, dry run, would be); 2 = refused, nothing changed."""
    lib = ctx.lib
    got, bad = facts(ctx)
    if got is None:
        return 2, ["REFUSED"] + ["  " + b for b in bad]
    manifest = got["manifest"]
    bad += check_tree(ctx)
    for what, path in (("signing key", ctx.key), ("allowed-signers file", ctx.allowed)):
        if not os.path.isfile(path):
            bad.append("the %s %s does not exist (create it once: `tools/release trust add <key.pub>`)" % (what, path))
    bad += check_install(ctx) + check_contract(ctx, manifest) + check_engine(manifest, got["previous_manifest"])
    if got["previous_manifest"] and got["previous_manifest"]["contract"] != manifest["contract"] and kind != "major":
        bad.append("the contract level moved from %s to %s: that is a MAJOR release" % (got["previous_manifest"]["contract"], manifest["contract"]))
    version = ".".join(str(n) for n in lib.next_version(kind, list(got["tags"]), got["withdrawn"]))
    tag = "v" + version
    new_log, notes = roll_changelog(ctx.read("HEAD", "CHANGELOG.md"), version, ctx.today)
    if new_log is None:
        bad.append("CHANGELOG.md has no `%s` section with text: the tag's message is the notes" % UNRELEASED)
    if bad:
        return 2, ["REFUSED %s - nothing was changed:" % tag] + ["  - " + b.replace("\n", "\n    ") for b in bad]
    sha = ctx.git("rev-parse", "HEAD")[1].strip()
    if dry_run:
        return 0, ["would cut %s (%s) on %s: every check passed" % (tag, kind, sha[:12])]
    return _sign_and_push(ctx, tag, version, new_log, notes)


def _sign_and_push(ctx, tag, version, new_log, notes):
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
    object_id = ctx.git("rev-parse", "--verify", "refs/tags/" + tag)[1].strip()
    verdict = verify_pinned_tag(ctx, tag, object_id)
    if not verdict["ok"]:
        ctx.git("tag", "-d", tag)
        ctx.git("reset", "-q", "--hard", before)
        return 1, ["FAILED: the signed tag does not verify (%s); the release commit is undone" % "; ".join(verdict["problems"])]
    lines.append("signed %s at %s" % (tag, verdict["sha"][:12]))
    rc, out = ctx.git("push", ctx.remote, "%s:refs/tags/%s" % (object_id, tag))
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
    prefixes = rewrite_prefixes(ctx)
    if prefixes is None:
        return 1, ["FAILED reading the Git URL rewrites; the mirror cannot be named, so withdrawal is unsafe"]
    mirror = push_url(ctx, ctx.remote, prefixes)
    if mirror is None:
        return 2, ["REFUSED: the release mirror must be exactly one push URL this tool can bind: %s is not one." % ctx.remote]
    published = lib.PUBLISHED + tag
    # The mirror is the record of what users may already have: a publication recorded only there is still a publication.
    rc, out = at_endpoint(ctx, mirror, ("ls-remote", "--refs", "--exit-code"), published)
    if rc == 0:
        return 2, ["REFUSED: %s is published on the mirror: users may have it; cut a PATCH that fixes it instead" % tag]
    if rc != 2 or out.strip():
        return 1, ["FAILED checking publication on the mirror; withdrawal is unsafe: " + out.strip()[-400:]]

    withdrawn = lib.WITHDRAWN + tag
    rc, out = ctx.git("update-ref", withdrawn, tags[tag])
    if rc != 0:
        return 1, ["FAILED recording withdrawal locally: " + out.strip()[-400:]]
    rc, out = at_endpoint(ctx, mirror, PUSH, tags[tag] + ":" + withdrawn)
    if rc != 0:
        return 1, ["FAILED pushing withdrawal to the mirror: " + out.strip()[-400:],
                   "After resolving the error, rerun `tools/release withdraw %s` with the same mirror." % tag]
    return 0, ["withdrew %s: never offered, its number is skipped" % tag]


GITHUB_PUSH_URL = re.compile(
    r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
    r"([a-z0-9](?:[a-z0-9-]*[a-z0-9])?)/([a-z0-9_.-]+?)(?:\.git)?/?",
    re.I | re.ASCII,
)
PUSH = ("push", "--no-mirror", "--no-follow-tags")
ENDPOINT_PREFIX = "release-endpoint-"          # the alias a bound endpoint is reached through, never a configured name
SSH_SIGNATURE = re.compile(r"(?m)^-----BEGIN SSH SIGNATURE-----\n(?:[A-Za-z0-9+/=]+\n)+-----END SSH SIGNATURE-----\n?\Z")


def rewrite_prefixes(ctx):
    """The `url.<...>.insteadOf`/`pushInsteadOf` prefixes git applies to a URL on the command line, or None when git could not be asked."""
    rc, out = ctx.git("config", "--null", "--get-regexp", r"^url\..*\.(insteadof|pushinsteadof)$")
    if rc not in (0, 1):
        return None
    return [entry.partition("\n")[2] for entry in out.split("\0") if entry]


def push_url(ctx, destination, prefixes):
    """The one push URL of a destination, or None when there is not exactly one this tool can bind.
    A named remote answers `get-url --push --all`; anything else is used literally. More than one push URL, a URL a
    configured rewrite would redirect, and a URL git cannot carry on one command line are all a refusal, not a guess."""
    rc, out = ctx.git("remote", "get-url", "--push", "--all", "--", destination)
    if rc == 0:
        urls = out.splitlines()
        if len(urls) != 1 or not urls[0]:
            return None                      # no push URL, or several: which of them receives the tag is not provable
        url = urls[0]
    else:
        # `get-url` only answers for a remote name, so a literal endpoint must not be one git would rewrite.
        if not destination or destination.startswith("-") or destination.splitlines() != [destination]:
            return None
        if any(prefix and destination.startswith(prefix) for prefix in prefixes):
            return None
        url = destination
    if any(prefix and ENDPOINT_PREFIX.startswith(prefix) for prefix in prefixes):
        return None                          # a rewrite could hijack the alias this endpoint is reached through
    if "=" in url or any(character.isspace() for character in url):
        return None                          # git cannot carry it as `-c url.<url>.insteadOf=<alias>`
    return url


def at_endpoint(ctx, url, command, *refs):
    """Run `command` against one endpoint, bound by a one-hop Git URL rewrite (measured 2026-11-29 on git 2.43): the alias is
    rewritten to `url` and git does not rewrite the result again, so a rule configured after `url` was resolved cannot
    redirect this call."""
    alias = ENDPOINT_PREFIX + uuid.uuid4().hex
    return ctx.git("-c", "url.%s.insteadOf=%s" % (url, alias),
                   "-c", "url.%s.pushInsteadOf=%s" % (url, alias), *command, "--", alias, *refs)


def pinned_git(ctx, tag, object_id):
    """The git callable of this run with every read of the tag pointed at `object_id`, so what is verified and what is
    published are one object even if the local ref moves in between. An object that is not a sha is left unpinned: the
    reads then fail on their own."""
    ref = "refs/tags/" + tag
    if not ctx.lib.is_sha(object_id):
        return ctx.git

    def git(*args):
        pinned = tuple(object_id if arg in (ref, tag) else object_id + "^{commit}" if arg == ref + "^{commit}" else arg
                       for arg in args)
        return ctx.git(*pinned)

    return git


def verify_pinned_tag(ctx, tag, object_id):
    """`lib.verify_tag` on the pinned object: the shared gates, with the tag read as the object that will be published."""
    return ctx.lib.verify_tag(pinned_git(ctx, tag, object_id), tag, ctx.allowed, PRODUCT)


def publish(ctx, tag):
    """0 = all configured destinations succeeded; 1 = operational failure; 2 = refused before publishing."""
    lib = ctx.lib
    rc, out = ctx.git("rev-parse", "--verify", "refs/tags/" + tag)
    object_id = out.strip()
    if rc != 0 or not lib.is_sha(object_id):
        return 2, ["REFUSED to publish %s: could not resolve the tag object" % tag]
    verdict = verify_pinned_tag(ctx, tag, object_id)
    if not verdict["ok"]:
        return 2, ["REFUSED to publish %s:" % tag] + ["  - " + b for b in verdict["problems"]]

    repo, notes = None, None
    lines = []

    def failed(step, out):
        return 1, lines + ["FAILED %s: %s" % (step, out.strip()[-400:]),
                           "After resolving the error, rerun `tools/release publish %s` with the same destinations." % tag]

    # Every destination is named once, before anything is written, and each later step runs against what was named here.
    prefixes = rewrite_prefixes(ctx)
    if prefixes is None:
        return 1, ["FAILED reading the Git URL rewrites; no destination can be proven, so nothing was published"]
    mirror = push_url(ctx, ctx.remote, prefixes)
    if mirror is None:
        return 2, ["REFUSED: the release mirror must be exactly one push URL this tool can bind. %s is not one: a remote "
                   "with several push URLs, a URL a configured Git URL rewrite redirects, or a URL git cannot carry on a "
                   "command line." % ctx.remote]
    if ctx.upstream:
        upstream = push_url(ctx, ctx.upstream, prefixes)
        match = GITHUB_PUSH_URL.fullmatch(upstream) if upstream else None
        if not match or match[2] in (".", ".."):
            return 2, ["REFUSED: RELEASE_UPSTREAM must be a GitHub.com Git URL or a remote with exactly one GitHub.com push URL."]
        repo = "github.com/%s/%s" % match.groups()
        rc, raw_tag = ctx.git("cat-file", "tag", object_id)
        if rc != 0:
            return 2, ["REFUSED to publish %s: could not read the signed annotation: %s" % (tag, raw_tag.strip()[-200:])]
        _, separator, message = raw_tag.partition("\n\n")
        signature = SSH_SIGNATURE.search(message)
        if not separator or not signature:
            return 2, ["REFUSED to publish %s: the signed annotation has no terminal SSH signature to strip from the notes" % tag]
        notes = message[:signature.start()]

    tag_ref = "refs/tags/" + tag
    published_ref = lib.PUBLISHED + tag
    # Push the verified object as the publication marker; don't mark it locally until the mirror accepts both refs.
    tag_push = object_id + ":" + tag_ref
    rc, out = at_endpoint(ctx, mirror, PUSH + ("--atomic", "--force-with-lease=" + published_ref + ":"),
                          tag_push, verdict["sha"] + ":" + published_ref)
    if rc != 0:
        return failed("pushing to the mirror (%s)" % ctx.remote, out)
    lines.append("published %s on the mirror (%s; offered to updaters)" % (tag, ctx.remote))
    rc, out = ctx.git("update-ref", published_ref, verdict["sha"])
    if rc != 0:
        return failed("recording publication locally", out)
    if repo is None:
        return 0, lines + ["no upstream is set (RELEASE_UPSTREAM): nothing was pushed to GitHub"]

    rc, out = at_endpoint(ctx, upstream, PUSH, tag_push)
    if rc != 0:
        return failed("pushing the tag to the upstream (%s)" % repo, out)
    lines.append("pushed %s to the upstream (%s)" % (tag, repo))

    # The repo GitHub reports the object in is the repo this tool just pushed to: no other repo can stand in for it.
    host, slug = repo.split("/", 1)
    rc, out = ctx.run(["gh", "api", "--hostname", host, "repos/%s/git/ref/tags/%s" % (slug, tag),
                       "--jq", ".object | select(.type == \"tag\") | .sha"], cwd=ctx.root)
    if rc != 0:
        return failed("checking the GitHub tag object in %s" % repo, out)
    if out.strip() != object_id:
        return failed("checking the GitHub tag object in %s" % repo,
                      "expected %s; found %s" % (object_id, out.strip() or "no annotated tag"))

    gh = ["gh", "release"]
    target = [tag, "--repo", repo]
    rc, out = ctx.run(gh + ["view"] + target + ["--json", "isDraft,isPrerelease"], cwd=ctx.root)
    if rc == 0:
        try:
            release = json.loads(out)
        except ValueError:
            return failed("reading the GitHub release state", out)
        if release == {"isDraft": False, "isPrerelease": False}:
            return 0, lines + ["GitHub release already exists in %s" % repo]
        return failed("checking the GitHub release in %s" % repo, "an existing release is a draft or prerelease; inspect it before retrying")
    if rc != 1 or out.strip() != "release not found":
        return failed("checking for an existing GitHub release in %s" % repo, out)

    rc, out = ctx.run(gh + ["create"] + target + ["--verify-tag", "--notes", notes], cwd=ctx.root)
    if rc != 0:
        return failed("creating the GitHub release in %s" % repo, out)
    return 0, lines + ["GitHub release created in %s" % repo]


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
               "confirm it matches the key the upstream holds"]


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
    ap = argparse.ArgumentParser(prog="release", description="Cut, withdraw and publish release tags of this repo.")
    ap.add_argument("--remote", default=os.environ.get("FREE_LLM_RELEASE_MIRROR", "origin"), help="the remote tags are pushed to (default origin)")
    sub = ap.add_subparsers(dest="verb", required=True)
    sub.add_parser("mark-green")
    d = sub.add_parser("describe")
    d.add_argument("rev", nargs="?", default="HEAD")
    c = sub.add_parser("cut")
    c.add_argument("--candidate", nargs="?", const="patch", choices=("patch", "minor", "major"), required=True)
    c.add_argument("--dry-run", action="store_true", help="run every check, change nothing")
    sub.add_parser("withdraw").add_argument("tag")
    sub.add_parser("publish").add_argument("tag")
    t = sub.add_parser("trust")
    t.add_argument("action", choices=("add",))
    t.add_argument("pub")
    t.add_argument("--to", help="the allowed-signers file (default ~/.config/free-llm/allowed_signers)")
    args = ap.parse_args(argv)
    root = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE, text=True).stdout.strip()
    ctx = Ctx(root, load_lib(root), key=os.environ.get("FREE_LLM_RELEASE_KEY"),
              allowed=getattr(args, "to", None) or os.environ.get("FREE_LLM_RELEASE_ALLOWED"),
              remote=args.remote, upstream=os.environ.get("RELEASE_UPSTREAM", ""))
    code, lines = {"mark-green": lambda: mark_green(ctx), "describe": lambda: describe(ctx, getattr(args, "rev", "HEAD")),
                   "cut": lambda: cut(ctx, args.candidate, args.dry_run), "withdraw": lambda: withdraw(ctx, getattr(args, "tag", "")),
                   "publish": lambda: publish(ctx, getattr(args, "tag", "")), "trust": lambda: trust_add(ctx, args.pub)}[args.verb]()
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
