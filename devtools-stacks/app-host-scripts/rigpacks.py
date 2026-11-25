#!/usr/bin/env python3
"""rigpacks - the app host's one owner of toolchain packs: which image a project's code runs on, building it, and what the disk GC must keep
(docs/design/2026-10-25-toolchain-packs.md, section 3). It replaces the image table (rig-images.conf's TOOLCHAIN/ROLE/ALIAS/IMAGE lines and
rigimages.py, now a shim over this file): a pack is a folder in /usr/local/lib/sk-toolchains/<name>/ (pack.toml, Dockerfile), read by
packspec.py beside this file - the SAME reader the rig side uses, so a pack means one thing on both hosts.

    rigpacks.py resolve <project dir> [<declaration dir>]   the packs a project resolves to: `<pack>[@<dir>]` lines, then `refused <pack>: why`
    rigpacks.py suites <project dir> [<declaration dir>] [--all]  the declarative packs' suites the project has, one line each (suite_lines);
                                                            --all: the built-in packs' suites too (`gate=builtin`)
    rigpacks.py runner-pack <tree> [<declaration dir>]      the built-in pack the rig's node/php runner runs the tree on (sk-run's tool_of)
    rigpacks.py runner <pack|family>                        the pack's runner (builtin:node, builtin:php; "" for a declarative pack)
    rigpacks.py builtin <tree> <declaration dir> <suite> [<arg>]  `<pack> <verb> [<argument>]`: what a built-in suite is as sk-run's own verb
    rigpacks.py header <pack|family> <suite> <parser|auto> [<tree>]  the `---SUITE ...---` line a run prints first
    rigpacks.py lint [<pack>...]                            what is wrong with each pack (all when none named); exit 1 when anything is
    rigpacks.py base <pack|family>                          the image the pack is built FROM ("" for a name no pack has: the allowlist)
    rigpacks.py tag <pack|family>                           the image to run on, not built: rig-<pack>:<md5-12>, or the base
    rigpacks.py ref <pack|family>                           the tag when this host has that image, else the base (for a call with a deadline)
    rigpacks.py ensure <pack|family> [--stable]             the tag, built first when this host lacks it; the last stdout line is the answer.
                                                            --stable: the pack's stable name (image.aliases) a compose file may name
    rigpacks.py keep                                        what rig-apphost-gc must not remove: exact refs, then the owner's globs
    rigpacks.py run | validate | validated ...              a declarative pack's suite, and the validation that allows it (packrun.py)
    rigpacks.py sandbox list | start | run | status | clean  a candidate made from a template, checked in a scratch place (packsandbox.py)
    rigpacks.py prewarm <pack,pack|->                       the rig's prewarm (sk-run warm): space check, queue the missing, one state line each
    rigpacks.py warm-job                                    the background warm-up job: the queued packs, one at a time (packdemand.py)
    rigpacks.py ready <pack|family>                         the tag when the image is here; else the warm-up is queued and a room told to wait (exit 3)

A family (`node`, `php`) means its default pack (`default = true`: node22, php83) - what the old ROLE lines said. Stdlib only. Environment:
RIG_TOOLCHAINS (the packs), RIG_IMAGES_CONF (the owner's KEEP_IMAGES globs, rig-images.conf), SK_IMAGE_LOCKDIR (default /var/lock).
"""
import fcntl
import os
import shlex
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import packspec  # noqa: E402 - beside this file on the host (rig-ship lays rigcore/common/packspec.py there)
except ImportError:  # a checkout: the repository's own copy
    sys.path.insert(0, os.path.join(HERE, "..", "rig-core", "rigcore", "common"))
    import packspec  # noqa: E402

LOCK_TIMEOUT = 600


def conf_path():
    return os.environ.get("RIG_IMAGES_CONF") or os.path.join(HERE, "rig-images.conf")


def owner_globs(path=None):
    """The KEEP_IMAGES globs of rig-images.conf: the owner's own stacks, never removed. [] when the file is missing or says none."""
    try:
        with open(path or conf_path(), encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        key, _eq, raw = line.strip().partition("=")
        if key == "KEEP_IMAGES" and _eq:
            try:
                words = shlex.split(raw, comments=True)
            except ValueError:
                continue
            out = (words[0] if words else "").split()
    return out


def pack_of(name, packs=None):
    return packspec.pack_of(name, packs)


def base(name, packs=None):
    """The image the pack (or the family's default pack) is built FROM; "" for anything no pack names - the allowlist."""
    pack = pack_of(name, packs)
    return pack["image"]["base"] if pack else ""


def tag(name, packs=None):
    pack = pack_of(name, packs)
    return packspec.tag(pack) if pack else ""


def has_image(ref):
    return subprocess.run(["docker", "image", "inspect", ref], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def ref(name, packs=None):
    """What to run on when nothing may be built now: the pack's own build when this host has it, else its base image."""
    built = tag(name, packs)
    return built if built and has_image(built) else base(name, packs)


def aliases(name, packs=None):
    pack = pack_of(name, packs)
    return list(pack["image"]["aliases"]) if pack else []


def build_stage(repository, packs=None):
    """The pinned build-stage image of that repository (`composer` -> `composer:2`) a pack names, "" when none does."""
    packs = packspec.installed() if packs is None else packs
    for _name, pack in sorted(packs.items()):
        for stage in [] if pack.get("broken") else pack["image"]["build_stages"]:
            if stage.split("@", 1)[0].rsplit(":", 1)[0] == repository:
                return stage
    return ""


def _lock(handle):
    deadline = time.time() + LOCK_TIMEOUT
    while True:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # kernel-interface: the image build lock
            return
        except OSError:
            if time.time() > deadline:
                raise RuntimeError("waited %d s for another build of the same image" % LOCK_TIMEOUT)
            time.sleep(2)


def lock_path(name):
    """The pack's build lock file: `ensure` builds under it, rig-apphost-gc evicts the pack's image under it (packdemand.try_pack_lock)."""
    return os.path.join(os.environ.get("SK_IMAGE_LOCKDIR") or "/var/lock", "sk-image-%s.lock" % name)


def build_command(pack, ref, context):
    """The `docker build` argv of a pack: its Dockerfile, its args, and a context of its `context/` files only (never the manifest or the
    fixtures)."""
    cmd = ["docker", "build", "-q", "-t", ref, "-f", packspec.dockerfile(pack)]
    for key in sorted(pack["image"]["args"]):
        cmd += ["--build-arg", "%s=%s" % (key, pack["image"]["args"][key])]
    return cmd + [context]


def ensure(name, log=lambda text: None, packs=None, stable=False):
    """`tag(name)`, built first when this host lacks it (one build at a time per pack, whoever asks: bash or python), and the pack's stable
    names moved onto it. Raises RuntimeError with the build's last lines when it cannot."""
    pack = pack_of(name, packs)
    if not pack:
        raise RuntimeError("%r is not a pack or a family of %s" % (name, packspec.packs_dir()))
    image = packspec.tag(pack)
    built = bool(packspec.dockerfile(pack))
    if built and not has_image(image):
        with open(lock_path(pack["name"]), "a+") as lock:  # kernel-interface: the image build lock file, a flock target
            _lock(lock)
            if not has_image(image):                       # another caller built it while this one waited
                own = os.path.join(pack["dir"], "context")
                with tempfile.TemporaryDirectory(prefix="rigpack-") as empty:
                    done = subprocess.run(build_command(pack, image, own if os.path.isdir(own) else empty), capture_output=True, text=True,
                                          timeout=pack["image"]["build_timeout_s"])
                if done.returncode != 0:
                    tail = (done.stdout + done.stderr).strip().splitlines()[-2:]
                    raise RuntimeError("the %s image %s could not be built from %s: %s" % (pack["name"], image, pack["dir"], " ".join(tail)))
                log("built %s from %s" % (image, pack["dir"]))
    if built:
        for alias in pack["image"]["aliases"]:
            subprocess.run(["docker", "tag", image, alias], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return (pack["image"]["aliases"] or [image])[0] if stable and built else image


def keep(packs=None):
    """(exact refs, globs) rig-apphost-gc must not remove: every installed pack's current tag, base, stable names and build stages, and the
    owner's KEEP_IMAGES. The tag is the one `tag()` computes now, so the image a script would run on is never a candidate."""
    return packspec.keep_refs(packs), owner_globs()


def tree_sha(root):
    got = subprocess.run(["git", "-c", "safe.directory=*", "-C", root, "rev-parse", "--short=9", "HEAD"], capture_output=True, text=True)
    return got.stdout.strip() if got.returncode == 0 and got.stdout.strip() else "-"


def header(name, suite, parser, tree):
    """The header line of a suite of the pack (or family) `name` run on `tree`; `parser` `auto` is the built-in pack's own for the suite.
    `suite` may be said as the sk-run verb call it is, `<verb>=<argument>` (`npm=type-check` is typecheck, `npm=vue3:readiness` script)."""
    pack = pack_of(name)
    if pack is None:
        raise RuntimeError("%r is not a pack or a family" % name)
    if "=" in suite:
        verb, _eq, value = suite.partition("=")
        suite = packspec.builtin_suite_of(pack["runner"], verb, value) or verb
    if parser == "auto":
        parser = packspec.builtin_parser(pack, suite, tree)
    return packspec.header_line(pack, suite, parser, tree_sha(tree) if tree else "-")


def builtin_step(tree, decl_root, suite, arg=""):
    """(pack, verb, argument) of the BUILT-IN pack's suite the project resolves to (`<pack>:<suite>` names the pack): what sk-run's `suite`
    verb runs as its own verb. Raises ValueError when no built-in pack of the project has that suite."""
    wanted, _colon, name = suite.rpartition(":")
    resolved, _refused = packspec.resolve_project(tree, decl_root)
    for pack_name, folder in resolved:
        pack = packspec.pack_named(pack_name)
        if pack and pack["runner"] and not folder and wanted in ("", pack_name) and name in pack["suites"]:
            verb, value = packspec.builtin_suite(pack, name, tree, arg)
            if not verb:
                raise ValueError("%s %s runs in a proj-test slot only, never in a room's tree" % (pack_name, name))
            return pack_name, verb, value
    raise ValueError("no built-in pack of the project has the suite %r" % suite)


def suite_lines(tree, decl_root=None, builtin=False):
    """`<pack>[@<dir>] <suite> arg=<name|-> gate=<true|false|fallback> advisory=<yes|no> parser=<name|->` for every suite of every
    DECLARATIVE pack the project resolves to; with `builtin` the built-in packs' suites too (`gate=builtin`: the rig's own gate runs them,
    never the packs' gate), what a room's list_suites shows."""
    resolved, _refused = packspec.resolve_project(tree, decl_root)
    out = []
    for name, folder in resolved:
        pack = packspec.pack_named(name)
        if pack is not None and pack["runner"] and builtin and not folder:
            for suite in pack["suites"]:
                spec = packspec.BUILTIN_SUITES[pack["runner"]][suite]
                if spec["verb"]:
                    out.append("%s %s arg=%s gate=builtin advisory=no parser=%s" % (name, suite, spec["arg"][1:] if spec["arg"].startswith("@") else "-",
                                                                                  packspec.builtin_parser(pack, suite, tree) or "-"))
            continue
        if pack is None or pack["runner"]:
            continue
        for suite, spec in sorted(pack["suite"].items()):
            gate = {True: "true", False: "false"}.get(spec["gate"], str(spec["gate"]))
            out.append("%s%s %s arg=%s gate=%s advisory=%s parser=%s" % (name, "@" + folder if folder else "", suite,
                                                                        (spec["arg"] or {}).get("name") or "-", gate,
                                                                        "yes" if spec["advisory"] else "no", spec["parser"] or "-"))
    return out


def main(argv):
    verbs = ("resolve", "suites", "lint", "base", "tag", "ref", "ensure", "keep", "run", "validate", "validated", "sandbox", "runner-pack", "runner",
             "builtin", "header", "prewarm", "warm-job", "ready")
    if not argv or argv[0] not in verbs or (argv[0] not in ("keep", "lint", "warm-job", "prewarm") and len(argv) < 2):
        print(__doc__, file=sys.stderr)
        return 2
    verb, rest = argv[0], argv[1:]
    if verb in ("prewarm", "warm-job", "ready"):
        import packdemand                                # packs on demand (owner 2026-11-25), beside this file
        return packdemand.main(argv)
    if verb == "sandbox":
        import packsandbox                               # a candidate from a template, beside this file
        return packsandbox.main(rest)
    if verb in ("run", "validate", "validated"):
        import packrun                                   # the executor and the validation, beside this file
        return packrun.main(argv)
    if verb == "keep":
        exact, globs = keep()
        print("\n".join(sorted(exact) + sorted(globs)))
        return 0
    if verb == "lint":
        packs = packspec.installed()
        bad = 0
        for name in rest or sorted(packs):
            problems = packspec.lint(packs.get(name) or packspec.read_pack(os.path.join(packspec.packs_dir(), name)))
            bad += bool(problems)
            print("%s: %s" % (name, "ok" if not problems else "; ".join(problems)))
        return 1 if bad else 0
    if verb == "suites":
        words = [w for w in rest if w != "--all"]
        try:
            lines = suite_lines(words[0], words[1] if len(words) > 1 else None, builtin="--all" in rest)
        except ValueError as error:
            print("rigpacks: %s" % error, file=sys.stderr)
            return 1
        if lines:
            print("\n".join(lines))
        return 0
    if verb in ("runner-pack", "builtin"):
        try:
            if verb == "runner-pack":
                print(packspec.runner_pack(rest[0], rest[1] if len(rest) > 1 else None))
            else:
                print(" ".join(filter(None, builtin_step(rest[0], rest[1], rest[2], rest[3] if len(rest) > 3 else ""))))
        except (ValueError, IndexError) as error:
            print("rigpacks: %s" % error, file=sys.stderr)
            return 1
        return 0
    if verb == "runner":
        pack = pack_of(rest[0])
        print(pack["runner"] if pack else "")
        return 0
    if verb == "header":
        try:
            print(header(rest[0], rest[1], rest[2], rest[3] if len(rest) > 3 else ""))
        except (RuntimeError, IndexError) as error:
            print("rigpacks: %s" % error, file=sys.stderr)
            return 1
        return 0
    if verb == "resolve":
        try:
            resolved, refused = packspec.resolve_project(rest[0], rest[1] if len(rest) > 1 else None)
        except ValueError as error:
            print("rigpacks: %s" % error, file=sys.stderr)
            return 1
        print("\n".join(["%s%s" % (n, "@" + d if d else "") for n, d in resolved] + ["refused %s: %s" % pair for pair in refused]))
        return 0
    if verb in ("base", "tag", "ref"):
        print({"base": base, "tag": tag, "ref": ref}[verb](rest[0]))
        return 0
    try:
        print(ensure(rest[0], log=lambda text: print("rigpacks: " + text, file=sys.stderr), stable="--stable" in rest[1:]))
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print("rigpacks: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
