"""`rigcore.common.packspec` - what a toolchain pack IS: its manifest read and checked, which packs a project resolves to, the image tag a pack
runs on (docs/design/2026-10-25-toolchain-packs.md, sections 2-4).

A pack is a folder `devtools-stacks/app-host-scripts/toolchains/<name>/` with a `pack.toml` (and a Dockerfile, fixtures). The app host runs
them (`rigpacks.py` there builds and runs; this file is installed beside it as /usr/local/lib/packspec.py) and the rig side reads the same
manifests (the rigcore installer lays them in the release as `rigcore/packs/<name>/pack.toml`): ONE reader of the schema for both, so the two
can never disagree about what a pack says. Every run names `pack@<md5-8 of pack.toml>`; a run whose md5 is not this host's copy is unmeasured.

Two kinds: a BUILT-IN pack (`runner = "builtin:node" | "builtin:php"`) is an image and detection only - its suites are the rig's own runners;
a DECLARATIVE pack (no runner) says its suites as commands run inside its image (`[suite.<name>]`). Stdlib only (tomllib: Python 3.11+, 3.12
in the studio-bridge container, 3.13 on the hosts); host-safe.
"""
import fnmatch
import hashlib
import json
import os
import re
import tomllib

SCHEMA = 1
NAME = re.compile(r"^[a-z][a-z0-9]{1,15}$")
DIR_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}(/[a-z0-9][a-z0-9_-]{0,31}){0,2}$")
KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
PARAM_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PLACEHOLDER = re.compile(r"@([a-z][a-z0-9_]*)@")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
RUNNERS = ("", "builtin:node", "builtin:php")
SUITE_NAMES = ("deps", "prepare", "analyze", "typecheck", "lint", "unit", "build")     # a declarative pack's generic names (`typecheck` = analyze)
NETWORKS = ("none", "bridge")
HEAVY = ("s", "x")
LIBRARY_ROOTS = ("components/", "libs/")                                          # the trees libraries live in: read as `projectkind.LIBRARY_ROOTS` on the rig side
PHPUNIT_FILES = ("phpunit.xml", "phpunit.xml.dist")
MAX_MEMORY_MB, MAX_CPUS, MAX_TIMEOUT_S = 4096, 3, 1800
CAPS = ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID")                      # what a package manager may be given back, nothing else
DECL_DIRS = (".freellm", ".rig")
# What a BUILT-IN pack's suite is on the rig's own runner (design 2.2, s6/s7): the sk-run verb it becomes and that verb's argument, the parser
# its output is read with and its heavy-lock mode. ONE table for both hosts: sk-run's `suite` verb and proj-test on the app host, checkplan's
# `proj-test <p> <suite>` form and measure's runner facts on the rig. `arg`: "@<name>" the suite's own argument (a spec, a filter, a script), `a|b` the first npm script of the
# project's package.json (the first when it has none: npm then says "Missing script", a suite the project does not have), "" none. `verb` ""
# runs in a proj-test slot only (e2e-mobile: never a room's). `parser`: a registry name, `test-runner` the project's own unit runner
# (`test_runner`: vitest or jest), "" none of the registry's own (the default reader). A built-in manifest's `pack.suites` are these keys.
BUILTIN_SUITES = {
    "builtin:node": {
        "deps": {"verb": "install", "arg": "", "parser": "", "heavy": "x"},
        "unit": {"verb": "npm", "arg": "test", "parser": "test-runner", "heavy": "s"},
        "typecheck": {"verb": "npm", "arg": "typecheck|type-check", "parser": "", "heavy": "s"},
        "build": {"verb": "npm", "arg": "build", "parser": "", "heavy": "x"},
        "lint": {"verb": "npm", "arg": "lint", "parser": "", "heavy": "s"},
        "script": {"verb": "npm", "arg": "@script", "parser": "", "heavy": "s"},
        "e2e-desktop": {"verb": "e2e", "arg": "@spec", "parser": "playwright", "heavy": "x"},
        "e2e-mobile": {"verb": "", "arg": "@spec", "parser": "playwright", "heavy": "x"},
    },
    "builtin:php": {
        "deps": {"verb": "install", "arg": "", "parser": "", "heavy": "x"},
        "tests": {"verb": "tests", "arg": "@filter", "parser": "phpunit", "heavy": "s"},
        "phpunit": {"verb": "phpunit", "arg": "@filter", "parser": "phpunit", "heavy": "s"},
        "lint": {"verb": "lint", "arg": "@path", "parser": "", "heavy": "s"},
    },
}
# THE list of npm scripts a room may run (sk-run's `npm` verb reads it from this file on the app host). `NPM_WRITES` change the tree
# (`lint:fix`: formatting sweeps whose acceptance is `lint`): a room may run them, a task's `check:` may not name them, so the scripts
# a check may name (`checkplan.NPM_SCRIPTS`, the run_npm_script tool's description, the canvas hook's copy) are `NPM_CHECKS`.
NPM_SCRIPTS = ("test", "build", "lint", "type-check", "typecheck", "type-check:checkjs", "vue3:readiness",
               "build:lib", "build:types", "test:vue2", "test:coverage", "lint:fix")
NPM_WRITES = ("lint:fix",)
NPM_CHECKS = tuple(s for s in NPM_SCRIPTS if s not in NPM_WRITES)
WHOLE_SUITES = ("unit", "tests")         # the suite of a pack that runs the project's whole test suite: `unit` (node22, flutter344, go127), `tests` (php83)
VITEST_CONFIGS = tuple("vitest.config." + e for e in ("ts", "mts", "js", "mjs", "cts", "cjs"))   # collected.py and measure read these
SUITE_DEFAULTS = {"cmd": "", "arg": None, "after": [], "inputs": [], "writes": False, "parser": "", "heavy": "s", "timeout_s": 900,
                  "gate": False, "rooms": True, "advisory": False, "network": "", "limits": {}, "env": {}, "check": []}
HERE = os.path.dirname(os.path.abspath(__file__))


def packs_dir():
    """Where this host's packs are: `RIG_TOOLCHAINS`, else beside this file (`sk-toolchains/` on the app host, `../packs/` in a rigcore
    release), else the repository's own folder (a checkout, the tests)."""
    env = os.environ.get("RIG_TOOLCHAINS")
    if env:
        return env
    for path in (os.path.join(HERE, "sk-toolchains"), os.path.join(HERE, "..", "packs"),
                 os.path.join(HERE, "..", "..", "..", "app-host-scripts", "toolchains")):
        if os.path.isdir(path):
            return os.path.normpath(path)
    return os.path.join(HERE, "sk-toolchains")


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _size_limits(raw):
    """`{memory, swap, cpus, pids}` with memory and swap in MB (a docker size string `2g`/`512m` read), the rest as given."""
    out = dict(raw or {})
    for key in ("memory", "swap"):
        if key in out:
            found = re.fullmatch(r"(\d+)([mg])", str(out[key]).lower())
            out[key] = int(found.group(1)) * (1024 if found.group(2) == "g" else 1) if found else -1
    return out


def read_pack(path):
    """The pack in the folder `path`, normalised (every default filled in), or None when it has no readable pack.toml. A manifest that does
    not parse is returned as `{"broken": why}` so that lint can say it."""
    try:
        with open(os.path.join(path, "pack.toml"), "rb") as handle:
            raw = handle.read()
        data = tomllib.loads(raw.decode("utf-8"))
    except OSError:
        return None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        return {"broken": str(error), "dir": path, "name": os.path.basename(path)}
    head, image, run = data.get("pack") or {}, data.get("image") or {}, data.get("run") or {}
    pack = {"schema": data.get("schema"), "dir": path, "md5": _md5(raw)[:8], "raw": data,
            "name": head.get("name", ""), "family": head.get("family", ""), "version": str(head.get("version", "")),
            "default": head.get("default") is True,
            "runner": head.get("runner", ""), "summary": head.get("summary", ""), "budget_mb": head.get("budget_mb"),
            "suites": list(head.get("suites") or []),
            "detect": data.get("detect") or {},
            "image": {"base": image.get("base", ""), "dockerfile": image.get("dockerfile", ""), "args": dict(image.get("args") or {}),
                      "build_timeout_s": image.get("build_timeout_s", 900), "aliases": list(image.get("aliases") or []),
                      "build_stages": list(image.get("build_stages") or [])},
            "run": {"network": run.get("network", "none"), "limits": _size_limits(run.get("limits")), "env": dict(run.get("env") or {}),
                    "params": dict(run.get("params") or {}), "cap_add": list(run.get("cap_add") or [])},
            "deps": data.get("deps") or {}, "validate": data.get("validate") or {}, "fixture": data.get("fixture") or {}, "suite": {}}
    for name, raw_suite in (data.get("suite") or {}).items():
        suite = dict(SUITE_DEFAULTS, **(raw_suite if isinstance(raw_suite, dict) else {}))
        suite["limits"] = _size_limits(suite.get("limits"))
        pack["suite"][name] = suite
    if not pack["runner"]:
        pack["suites"] = list(pack["suite"])
    return pack


def installed(root=None):
    """{name: pack} of every pack folder under `root` (default `packs_dir()`). A folder starting with `_` is a template, not a pack."""
    root = root or packs_dir()
    out = {}
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for name in names:
        path = os.path.join(root, name)
        if name.startswith((".", "_")) or not os.path.isdir(path):
            continue
        pack = read_pack(path)
        if pack is not None:
            out[name] = pack
    return out


def pack_named(name, root=None):
    """The pack called `name`, or None (a name that is not the pack-name shape never reaches the file system)."""
    if not NAME.fullmatch(name or ""):
        return None
    pack = read_pack(os.path.join(root or packs_dir(), name))
    return pack if pack and not pack.get("broken") else None


def default_of(family, packs=None):
    """The default pack of a family (`node` -> node22): the one whose manifest says `default = true`, or None."""
    packs = installed() if packs is None else packs
    return next((p for _n, p in sorted(packs.items()) if p.get("family") == family and p.get("default")), None)


def allowlist(packs=None):
    """{(family, version): pack name} - what may run here, said as (tool, version) and not as an image (design section 13, 2026-10-25: one
    image per pack today; a family image with several versions, or a family runtime plus an SDK store, would answer the same question).
    A pack without a `version` is listed under its own name."""
    packs = installed() if packs is None else packs
    return {(p["family"], p["version"] or name): name for name, p in sorted(packs.items()) if not p.get("broken")}


def pack_of(name, packs=None):
    """A pack by its own name, or a family by its default (`node`, `php`): what callers that used to name a ROLE ask for."""
    packs = installed() if packs is None else packs
    if not NAME.fullmatch(name or ""):
        return None
    pack = packs.get(name)
    return pack if pack and not pack.get("broken") else default_of(name, packs)



def dockerfile(pack):
    path = os.path.join(pack["dir"], pack["image"]["dockerfile"]) if pack["image"]["dockerfile"] else ""
    return path if path and os.access(path, os.R_OK) else ""


def context_files(pack):
    """[(relative path, full path)] of the pack's build context beyond its Dockerfile: the files under `context/`, sorted."""
    base, out = os.path.join(pack["dir"], "context"), []
    for folder, _dirs, files in os.walk(base):
        for name in files:
            full = os.path.join(folder, name)
            out.append((os.path.relpath(full, base).replace(os.sep, "/"), full))
    return sorted(out)


def tag(pack):
    """The image a pack runs on: `rig-<name>:<md5-12>` when it has a Dockerfile, else its base image. The md5 is over the Dockerfile's bytes
    alone when the pack has no build args and no context files (so the tags the image table made, rig-node22:52b90476ef42 and
    rig-php83:763c3c052138 until its composer pin in s7, were unchanged), else over the Dockerfile, the sorted args and every context file (path and bytes)."""
    path = dockerfile(pack)
    if not path:
        return pack["image"]["base"]
    with open(path, "rb") as handle:
        data = handle.read()
    args, extra = pack["image"]["args"], context_files(pack)
    if args or extra:
        parts = [data] + ["%s=%s" % (k, args[k]) for k in sorted(args)]
        for rel, full in extra:
            with open(full, "rb") as handle:
                parts += [rel, handle.read()]
        data = b"\0".join(p if isinstance(p, bytes) else p.encode("utf-8") for p in parts)
    return "rig-%s:%s" % (pack["name"], _md5(data)[:12])


def keep_refs(packs=None):
    """The image refs no GC may remove while these packs are installed: each pack's current tag, its base (and the base's tag without a
    digest), its stable names and its build stages."""
    packs = installed() if packs is None else packs
    out = set()
    for pack in packs.values():
        if pack.get("broken"):
            continue
        image = pack["image"]
        base = image["base"]
        stages = image["build_stages"] + [s.split("@", 1)[0] for s in image["build_stages"]]      # a pinned stage keeps its tag too
        out.update(filter(None, [tag(pack), base, base.split("@", 1)[0]] + image["aliases"] + stages))
    return out



def _dockerfile_problems(pack):
    path = dockerfile(pack)
    if not path:
        return ["the Dockerfile %r is not in the pack" % pack["image"]["dockerfile"]]
    with open(path, encoding="utf-8") as handle:
        lines = [line.strip() for line in handle.read().replace("\\\n", " ").splitlines() if line.strip() and not line.strip().startswith("#")]
    out, stages, first = [], set(), True
    for line in lines:
        words = line.split()
        verb = words[0].upper()
        if verb == "FROM":
            ref = words[1]
            if len(words) >= 4 and words[2].upper() == "AS":
                stages.add(words[3].lower())
            if first and ref.split("@", 1)[0] != pack["image"]["base"].split("@", 1)[0]:
                out.append("the first FROM %s is not the pack's base %s" % (ref, pack["image"]["base"]))
            first = False
            if not DIGEST.search(ref) and ref.lower() not in stages:
                out.append("FROM %s names no digest (@sha256:...)" % ref)
        for word in words:
            if word.startswith("--from="):
                ref = word[len("--from="):]
                if ref.lower() not in stages and not DIGEST.search(ref):
                    out.append("COPY --from=%s names no digest" % ref)
        if verb == "RUN":
            if re.search(r"\b(curl|wget)\b[^&|;]*https?://", line) and "sha256sum" not in line:
                out.append("a RUN downloads with curl/wget and checks no sha256: %s" % line[:80])
            if re.search(r"\bgit clone\b", line) and "rev-parse" not in line:
                out.append("a RUN clones with git and checks no commit (rev-parse): %s" % line[:80])
    return out


def _limit_problems(where, limits):
    out = []
    if limits.get("memory", 0) > MAX_MEMORY_MB or limits.get("memory", 0) < 0:
        out.append("%s: memory must be a size up to 4g" % where)
    if "memory" in limits and limits.get("swap") != limits["memory"]:
        out.append("%s: swap must equal memory (no swap escape)" % where)
    if not isinstance(limits.get("cpus", 1), (int, float)) or not 0 < limits.get("cpus", 1) <= MAX_CPUS:
        out.append("%s: cpus must be between 0 and 3" % where)
    if not isinstance(limits.get("pids", 1), int) or limits.get("pids", 1) <= 0:
        out.append("%s: pids must be a positive number" % where)
    return out


def _suite_problems(pack, name, suite, parsers):
    where = "suite.%s" % name
    out = [] if name in SUITE_NAMES or name.startswith("e2e") else ["%s: not a generic suite name (%s)" % (where, ", ".join(SUITE_NAMES))]
    if not suite["cmd"].strip():
        out.append("%s: no cmd" % where)
    arg = suite["arg"] or {}
    if arg and (not PARAM_RE.fullmatch(arg.get("name", "")) or not arg.get("pattern")):
        out.append("%s: arg needs a name and a pattern" % where)
    known = set(pack["run"]["params"]) | ({arg.get("name")} if arg else set())
    out += ["%s: @%s@ is neither a param nor the suite's arg" % (where, p) for p in PLACEHOLDER.findall(suite["cmd"]) if p not in known]
    out += ["%s: after %s is not a suite of this pack" % (where, a) for a in suite["after"] if a not in pack["suite"] or a == name]
    if suite["network"] not in ("",) + NETWORKS:
        out.append("%s: network must be none or bridge" % where)
    if (suite["network"] or pack["run"]["network"]) == "bridge" and name != "deps":
        out.append("%s: only deps may reach the network" % where)
    if suite["heavy"] not in HEAVY:
        out.append("%s: heavy must be s or x" % where)
    if not isinstance(suite["timeout_s"], int) or not 0 < suite["timeout_s"] <= MAX_TIMEOUT_S:
        out.append("%s: timeout_s must be 1..1800" % where)
    if suite["gate"] not in (False, True, "fallback"):
        out.append("%s: gate must be true, false or \"fallback\"" % where)
    if not isinstance(suite["writes"], bool):
        out.append("%s: writes must be true or false" % where)
    if parsers is not None and suite["parser"] and suite["parser"] not in parsers:
        out.append("%s: parser %r is not in the registry" % (where, suite["parser"]))
    out += ["%s: env key %r" % (where, k) for k in suite["env"] if not KEY_RE.fullmatch(k)]
    out += _limit_problems(where, dict(pack["run"]["limits"], **suite["limits"]))
    for form in suite["check"]:
        if not isinstance(form, dict) or not str(form.get("form", "")).strip():
            out.append("%s: a check needs its form" % where)
        elif form.get("arg") and any(a not in known for a in str(form["arg"]).split("|")):
            out.append("%s: check %r names an arg the suite does not take" % (where, form["form"]))
    return out


def lint(pack, parsers=None):
    """[problem] of a pack: empty when it may be installed. Pure on the pack folder. `parsers`: the names of the result parsers (the rig
    side's registry); None skips that check (the app host has no registry)."""
    if pack is None:
        return ["no pack.toml"]
    if pack.get("broken"):
        return ["pack.toml does not parse: %s" % pack["broken"]]
    out = []
    if pack["schema"] != SCHEMA:
        out.append("schema must be %d" % SCHEMA)
    if not NAME.fullmatch(pack["name"]) or pack["name"] != os.path.basename(os.path.normpath(pack["dir"])):
        out.append("name %r: ^[a-z][a-z0-9]{1,15}$ and the folder's own name" % pack["name"])
    if not NAME.fullmatch(pack["family"] or ""):
        out.append("family %r is not a name" % pack["family"])
    if not re.fullmatch(r"\d+(\.\d+){0,2}", pack["version"]):
        out.append("version %r: the family's version this pack runs (22, 8.3, 3.44.6) - the allowlist is (family, version)" % pack["version"])
    if pack["runner"] not in RUNNERS:
        out.append("runner %r: builtin:node, builtin:php, or none (a declarative pack)" % pack["runner"])
    if not isinstance(pack["budget_mb"], int) or pack["budget_mb"] <= 0:
        out.append("budget_mb must be set (the image's size limit in MB)")
    files = pack["detect"].get("files") or []
    any_of = pack["detect"].get("any_of") or []
    if not (files or any_of) or any("/" in f or f.startswith(".") for f in files + any_of):
        out.append("detect.files (all of them) or detect.any_of (one of them) must name the root files that say a project is this pack's")
    if not pack["image"]["base"] or re.search(r"\s", pack["image"]["base"]):
        out.append("image.base is not an image name")
    if pack["image"]["dockerfile"]:
        out += _dockerfile_problems(pack)
    fixture = pack["fixture"]
    if pack["runner"]:
        if pack["suite"]:
            out.append("a built-in pack declares no [suite.*]: its suites are the rig's runners")
        if not pack["suites"]:
            out.append("a built-in pack lists its suite names (pack.suites)")
        out += ["suite %r is not one the %s runner has (%s)" % (s, pack["runner"], ", ".join(BUILTIN_SUITES.get(pack["runner"], {})))
                for s in pack["suites"] if s not in BUILTIN_SUITES.get(pack["runner"], {})]
        if fixture:                                    # optional for a built-in pack: a command its fixture runs with in the image
            if not str(fixture.get("cmd", "")).strip() or not str(fixture.get("red_fails", "")).strip():
                out.append("[fixture] of a built-in pack names the command (cmd) and the test it must fail (red_fails)")
            if not all(os.path.isdir(os.path.join(pack["dir"], d)) for d in ("fixture", "fixture-red")):
                out.append("a pack with a [fixture] carries fixture/ (green) and fixture-red/ (its red test)")
    else:
        if fixture.get("cmd"):
            out.append("[fixture] cmd is a built-in pack's: a declarative pack's fixture runs its own suites")
        if not pack["suite"]:
            out.append("a declarative pack declares at least one [suite.<name>]")
        if not pack["image"]["dockerfile"]:
            out.append("a declarative pack builds its own image (image.dockerfile)")
        if pack["run"]["network"] != "none":
            out.append("run.network must be none: only the deps suite may say bridge")
        out += _limit_problems("run", pack["run"]["limits"])
        out += ["run: cap_add %r is not one a package manager needs (%s)" % (c, ", ".join(CAPS)) for c in pack["run"]["cap_add"] if c not in CAPS]
        out += ["run: env key %r" % k for k in pack["run"]["env"] if not KEY_RE.fullmatch(k)]
        for key, spec in pack["run"]["params"].items():
            if not PARAM_RE.fullmatch(key) or not isinstance(spec, dict) or not spec.get("pattern"):
                out.append("run.params.%s needs a name and a pattern" % key)
        for name, suite in sorted(pack["suite"].items()):
            out += _suite_problems(pack, name, suite, parsers)
        for ext, spec in pack["validate"].items():
            if not re.fullmatch(r"\.[a-z0-9]{1,8}", ext) or not isinstance(spec, dict) or spec.get("suite") not in pack["suite"]:
                out.append("validate.%s must name a suite of this pack" % ext)
        if not all(os.path.isdir(os.path.join(pack["dir"], d)) for d in ("fixture", "fixture-red")):
            out.append("a declarative pack carries fixture/ (every suite green) and fixture-red/ (its red suite red)")
        if fixture.get("red_suite", "unit") not in pack["suite"] or not str(fixture.get("red_fails", "")).strip():
            out.append("[fixture] names the red suite (red_suite, default unit) and the test it must fail (red_fails)")
    return out


def parse_suites(text, pack):
    """`.freellm/suites` -> ({param: value}, [problem]) for `pack`: `<pack>.<key>: <value>` lines, `#` comments, parsed and never sourced
    (the `.freellm/deploy` rule). Only keys the pack declares in `run.params`, each value matched by its pattern; every other declared key
    keeps its default. A value reaches the container's command line only, shell-quoted."""
    params = pack["run"]["params"] if pack else {}
    values = {key: str(spec.get("default", "")) for key, spec in params.items() if isinstance(spec, dict)}
    problems = []
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        key, colon, value = line.partition(":")
        name, dot, param = key.strip().partition(".")
        value = value.strip()
        if not colon or not dot:
            problems.append("bad line %r: <pack>.<key>: <value>" % line[:60])
        elif name != pack["name"]:
            continue
        elif param not in values:
            problems.append("%s.%s is not a param of the pack" % (name, param))
        elif value and not re.fullmatch(params[param]["pattern"], value):
            problems.append("%s.%s: %r does not match %s" % (name, param, value[:40], params[param]["pattern"]))
        else:
            values[param] = value
    return values, problems



def parse_toolchain(text):
    """`.freellm/toolchain` -> [(pack, dir)]: one `<pack>[@<dir>]` per line, `#` comments. Raises ValueError naming the bad line."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        name, _at, folder = line.partition("@")
        if not NAME.fullmatch(name) or (_at and not DIR_RE.fullmatch(folder)):
            raise ValueError("bad toolchain line %r: <pack>[@<dir>]" % line)
        out.append((name, folder))
    return out


def declaration(decl_root, what="toolchain"):
    """The text of `.freellm/<what>` (`.rig/<what>` before it) under `decl_root`, or None when there is none."""
    for folder in DECL_DIRS:
        path = os.path.join(decl_root, folder, what)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                return handle.read()
    return None


def _version_tuple(text):
    return tuple(int(p) for p in re.findall(r"\d+", text)[:3])


def _padded(numbers):
    return numbers + (0,) * (3 - len(numbers))


def allows(constraint, version):
    """True when a pub/semver-style constraint (`>=3.27.0`, `>=3.6.0 <4.0.0`, `^3.5.0`, `3.44.6`, `any`) admits `version`."""
    want = _padded(_version_tuple(version))
    for op, num in re.findall(r"(\^|~=|!=|>=|<=|>|<|=)?\s*(\d+(?:\.\d+){0,2})", constraint or ""):
        have = _version_tuple(num)
        if op == "^":
            ok = want >= have and want[:1] == have[:1]
        elif op == "!=":                                  # !=3.13.* or !=3.13: that release line is out
            ok = want[:len(have)] != have
        elif op == "~=":                                  # PEP 440 compatible release: ~=3.11 is >=3.11, ==3.*
            ok = want >= have and want[:max(1, len(have) - 1)] == have[:max(1, len(have) - 1)]
        else:
            full = _padded(have)                          # 3.13.0 is 3.13: tuples of one length compare, `>=3.13.0` admits 3.13
            ok = {">=": want >= full, "<=": want <= full, ">": want > full, "<": want < full}.get(op, want[:len(have)] == have)
        if not ok:
            return False
    return True


def _root_has(tree, pattern):
    """True when a file at the root of `tree` is named `pattern` (a name, or an fnmatch pattern such as `requirements*.txt`)."""
    if not any(ch in pattern for ch in "*?["):
        return os.path.isfile(os.path.join(tree, pattern))
    try:
        return any(fnmatch.fnmatchcase(n, pattern) and os.path.isfile(os.path.join(tree, n)) for n in os.listdir(tree))
    except OSError:
        return False


def _said_version(tree, version):
    """(version, source) a project says in the file(s) of `detect.version` (one table, or a list of them: the first that is there and
    matches wins); ("", first source) when none does."""
    sources = version if isinstance(version, list) else [version]
    for source in sources:
        try:
            with open(os.path.join(tree, source["file"]), encoding="utf-8", errors="replace") as handle:
                found = re.search(source["regex"], handle.read())
        except OSError:
            found = None
        if found:
            return found.group(1).strip(), source
    return "", sources[0]


def detect(pack, tree):
    """"" when the pack's `detect` holds at the root of `tree`, else why not: every file `files` names is there, one file `any_of` names
    (a name or a pattern) is there, `contains` matches, and a version the project says (`version`, one table or a list of sources) is allowed."""
    rules = pack["detect"]
    for name in rules.get("files") or []:
        if not os.path.isfile(os.path.join(tree, name)):
            return "no %s" % name
    if rules.get("any_of") and not any(_root_has(tree, pattern) for pattern in rules["any_of"]):
        return "none of %s" % ", ".join(rules["any_of"])
    for name, pattern in (rules.get("contains") or {}).items():
        try:
            with open(os.path.join(tree, name), encoding="utf-8", errors="replace") as handle:
                if not re.search(pattern, handle.read()):
                    return "%s does not say %s" % (name, pattern)
        except OSError:
            return "no %s" % name
    version = rules.get("version")
    if version:
        said, source = _said_version(tree, version)
        if said and source.get("must_allow") and not allows(said, source["must_allow"]):
            return "the project asks %s, which excludes %s" % (said, source["must_allow"])
        if said and source.get("at_most") and _version_tuple(said) > _version_tuple(source["at_most"]):
            return "the project asks %s, above %s" % (said, source["at_most"])
    return ""


def _family_sibling(default, packs, tree):
    """The name of the newest non-default pack of `default`'s family whose `detect` holds at `tree` (a python project that says
    `requires-python <3.13` resolves to python312 while python313 is the family's default), else ""."""
    held = [(_version_tuple(p["version"]), n) for n, p in packs.items()
            if not p.get("broken") and p["family"] == default["family"] and not p["default"] and not detect(p, tree)]
    return max(held)[1] if held else ""


def resolve_project(tree, decl_root=None, packs=None):
    """(resolved [(pack name, dir)], refused [(pack name, why)]) for the project whose files are at `tree`. The declaration is read from
    `decl_root` (the base the rig trusts, never a room's own tree - a room must not choose its own gate's container), default `tree`:
    `.freellm/toolchain` lines when it has one, else every DEFAULT pack whose `detect` holds at the root OF `decl_root` too. A declared `@dir` must be a real
    directory inside the tree (no link out of it)."""
    packs = installed() if packs is None else packs
    text = declaration(decl_root or tree)
    resolved, refused = [], []
    if text is None:
        for name, pack in sorted(packs.items()):
            if pack.get("broken") or not pack["default"]:
                continue
            why = detect(pack, decl_root or tree)
            if not why:
                resolved.append((name, ""))
            elif pack["detect"].get("version") and not why.startswith(("no ", "none of ")):
                sibling = _family_sibling(pack, packs, decl_root or tree)
                if sibling:                            # the default's version is excluded: the newest other pack of the family that holds
                    resolved.append((sibling, ""))
                else:
                    refused.append((name, why))
        return resolved, refused
    for name, folder in parse_toolchain(text):
        if name not in packs or packs[name].get("broken"):
            refused.append((name, "not an installed pack"))
            continue
        if folder:
            path = os.path.join(tree, folder)
            real, root = os.path.realpath(path), os.path.realpath(tree)
            if os.path.islink(path) or not os.path.isdir(path) or not real.startswith(root + os.sep):
                refused.append((name, "@%s is not a directory of the project" % folder))
                continue
        resolved.append((name, folder))
    return resolved, refused


def _package_json(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def package(root):
    """The project's package.json as a dict; None when it has none or it does not parse. The one reader of a node project's manifest for the rig's
    test plans (the scout, the measurement plan, stage 0)."""
    try:
        got = json.loads(_package_json(root) or "null")
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def php_runners(root):
    """Which PHP test runners the project's own files name, as a set: `artisan` (a Laravel app: `php artisan test`) and `phpunit` (phpunit in
    composer.json, or a phpunit.xml[.dist])."""
    out = set()
    if os.path.isfile(os.path.join(root, "artisan")):
        out.add("artisan")
    try:
        with open(os.path.join(root, "composer.json"), encoding="utf-8", errors="replace") as handle:
            composer = handle.read(60000)
    except OSError:
        composer = ""
    if "phpunit" in composer or any(os.path.isfile(os.path.join(root, name)) for name in PHPUNIT_FILES):
        out.add("phpunit")
    return out


def runners_of(tree, packs=None):
    """The built-in runners (`builtin:node`, `builtin:php`) of the packs the project resolves to (`resolve_project`, its declaration first): which
    of the rig's own runners its tests run on, as a set. A bad declaration names none."""
    packs = installed() if packs is None else packs
    try:
        resolved = resolve_project(tree, packs=packs)[0]
    except ValueError:
        return set()
    return {(packs.get(name) or {}).get("runner", "") for name, _folder in resolved} - {""}


def test_runner(root):
    """The unit runner a node project's own files name: `vitest` (the word in its package.json, or a vitest.config.*), `jest`, else ""."""
    text = _package_json(root)
    if "vitest" in text or any(os.path.isfile(os.path.join(root, name)) for name in VITEST_CONFIGS):
        return "vitest"
    return "jest" if "jest" in text else ""


def whole_suite(tree, packs=None):
    """The name of the suite that runs the project's whole test suite (`proj-test <project> <suite>`), from the first pack its files resolve to
    (`resolve_project`) that has one of `WHOLE_SUITES`; "" when none does. A php pack offers two (`tests`, the artisan suite of a Laravel app, and
    `phpunit`, the project's own phpunit): the project's FILES say which (`php_runners`: an `artisan` file -> `tests`; phpunit named in composer.json or a
    phpunit.xml with no artisan -> `phpunit`; neither -> "": no test runner is declared). Never the directory the project stands in."""
    packs = installed() if packs is None else packs
    try:
        resolved = resolve_project(tree, packs=packs)[0]
    except ValueError:
        return ""
    for name, folder in resolved:
        have = (packs.get(name) or {}).get("suites") or ()
        if "tests" in have and "phpunit" in have:
            runners = php_runners(os.path.join(tree, folder) if folder else tree)
            found = "tests" if "artisan" in runners else "phpunit" if "phpunit" in runners else ""
        else:
            found = next((suite for suite in WHOLE_SUITES if suite in have), "")
        if found:
            return found
    return ""


def runner_pack(tree, decl_root=None, packs=None):
    """The BUILT-IN pack a node or php call of the rig's own runner runs on (sk-run's `tool_of`): the first root line of the declaration
    (read from `decl_root`, the base) that is not a declarative pack - a name no pack has is returned as it is, for the allowlist to refuse
    by name - else the first default built-in pack whose `detect` holds at `tree` (node22 before php83: a package with both is a node
    package), else "". Raises ValueError on a bad declaration."""
    packs = installed() if packs is None else packs
    text = declaration(decl_root or tree)
    if text is not None:
        for name, folder in parse_toolchain(text):
            if not folder and (name not in packs or packs[name].get("broken") or packs[name]["runner"]):
                return name
        return ""
    for name, pack in sorted(packs.items()):
        if not pack.get("broken") and pack["default"] and pack["runner"] and not detect(pack, tree):
            return name
    return ""


def builtin_suite(pack, suite, tree="", arg=""):
    """(verb, argument) of a built-in pack's suite on the rig's own runner (BUILTIN_SUITES): `npm test`, `npm typecheck` (the first of
    `typecheck|type-check` the project's package.json has), `e2e <spec>`, `tests <filter>`. Raises ValueError when the pack has no such suite,
    or the suite takes no argument and one was given."""
    spec = BUILTIN_SUITES.get((pack or {}).get("runner", ""), {}).get(suite)
    if spec is None or suite not in pack["suites"]:
        raise ValueError("%s has no suite %r (it has: %s)" % ((pack or {}).get("name", "?"), suite, ", ".join((pack or {}).get("suites") or [])))
    if spec["arg"].startswith("@"):
        return spec["verb"], arg
    if arg:
        raise ValueError("%s %s takes no argument" % (pack["name"], suite))
    names = spec["arg"].split("|")
    text = _package_json(tree) if tree and len(names) > 1 else ""
    return spec["verb"], next((n for n in names if '"%s"' % n in text), names[0])


def builtin_suite_of(runner, verb, arg=""):
    """The other way round: which suite of the runner an sk-run verb call is (`npm test` -> unit, `npm type-check` -> typecheck, `npm
    vue3:readiness` -> script, `e2e <spec>` -> e2e-desktop), "" when the verb is none of its suites'."""
    named = [(s, spec) for s, spec in BUILTIN_SUITES.get(runner, {}).items() if spec["verb"] == verb]
    exact = [s for s, spec in named if not spec["arg"].startswith("@") and arg in spec["arg"].split("|")]
    return (exact or [s for s, spec in named if spec["arg"].startswith("@")] or [""])[0]


def builtin_parser(pack, suite, tree=""):
    """The registry parser a built-in pack's suite is read with ("" the default reader): the table's, `test-runner` read from the project."""
    spec = BUILTIN_SUITES.get((pack or {}).get("runner", ""), {}).get(suite) or {}
    return test_runner(tree) if spec.get("parser") == "test-runner" else spec.get("parser", "")


def header_line(pack, suite, parser, tree_sha):
    """THE first line of a suite's output, whatever runner ran it: `---SUITE pack=<name>@<md5-8> suite=<s> parser=<p|-> tree=<sha|->---`.
    The rig reads the run with that parser and holds the md5 against its own copy of the manifest (design section 3)."""
    return "---SUITE pack=%s@%s suite=%s parser=%s tree=%s---" % (pack["name"], pack["md5"], suite, parser or "-", tree_sha or "-")


__all__ = ["BUILTIN_SUITES", "CAPS", "DECL_DIRS", "DIR_RE", "NAME", "RUNNERS", "SCHEMA", "SUITE_NAMES", "VITEST_CONFIGS", "WHOLE_SUITES", "allowlist", "allows",
           "builtin_parser", "builtin_suite", "builtin_suite_of", "context_files", "declaration", "default_of", "detect", "dockerfile", "header_line", "installed", "keep_refs",
           "LIBRARY_ROOTS", "PHPUNIT_FILES", "lint", "pack_named", "pack_of", "package", "packs_dir", "parse_suites", "parse_toolchain", "php_runners", "read_pack",
           "resolve_project", "runner_pack", "runners_of", "tag", "test_runner", "whole_suite"]
