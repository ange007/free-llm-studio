#!/usr/bin/env python3
"""sk-demo - run a project's own `compose.demo.yaml` on this host, and draft one when a project has none.

Installed as /usr/local/lib/sk-demo.py; sk-run (the forced command) is its only caller.

A project says how its demo is built and served in one file in its own root, `compose.demo.yaml`: plain,
portable docker compose that runs anywhere with `docker compose -f compose.demo.yaml up` - an image or a
`build:` with a relative context, its own ordinary port publish, nothing named after this rig. The build
is compose's own and runs on every bring-up (`new-app`, `up`), so the demo is the code in the tree, and
the output stays in the image: nothing is ever written into the MEGA-synced project.

That file is never edited and never copied-and-modified. Everything this rig adds lives in a file of its
own outside the project, /opt/stacks/<stack>/freellm.override.yaml, merged the standard compose way. The
stack's docker-compose.yml is only an `include:` of the two, with the project (or a room's tree) as the
project directory and the stack's own .env for the variables - so every tool on this host that runs
`docker compose -f /opt/stacks/<stack>/docker-compose.yml ...` (sk-mem, sk-worktree, the backups) sees
an ordinary stack. The override sets the host port (replacing the project's own publish), the Traefik
labels, `restart: "no"`, and makes every bind mount of the source read-only. `proxy` itself is never in
this file's `networks:` (a-demo-named-app-hijacks-the-live-apps-nginx): compose always gives a service it
manages the attachment for a network alias equal to the service's own name, and the routed service is
named `app` or `web` in nearly every project's own compose.demo.yaml - the same bare name kontrl's and
vicus's own web containers look up on that same shared network. sk-run joins `proxy` itself, by
container id, after `up`, with no alias at all.

`check` reads the project's file before any of that and:
  * REFUSES what is unsafe here: a host path outside the project (bind mounts, build contexts,
    Dockerfiles, env_file, include/extends), a volume that is external or driver-backed (another stack's
    data, or a host path by another name), a secret-looking literal (in environment, build args or an
    inline Dockerfile), and the settings that reach past the container - privileged, cap_add, devices,
    host namespaces (network_mode/pid/ipc/userns), security_opt, volumes_from, cgroup_parent;
  * WARNS about what only makes the file less portable - Traefik labels, external networks,
    container_name, absolute paths, names of this rig - and overrides or strips those itself.

`init` writes a DRAFT `compose.demo.yaml` from what the project's standard manifests already say
(package.json engines / scripts / lockfile, composer.json require.php / ext-*), for a person or an agent
to review and commit. Generation, not interpretation: nothing reads the manifests at serve time, and an
existing file is never overwritten.

Usage:
    sk-demo.py check  <project-dir> [<dir-holding-compose.demo.yaml>]
    sk-demo.py render <stack> <project-dir> <host-port> [<dir-holding-compose.demo.yaml>]
    sk-demo.py init   <project-dir>
"""
import json
import os
import re
import secrets
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import rigpacks  # noqa: E402 - the host's toolchain packs, beside this file

import rigconf  # noqa: E402 - /etc/rig.conf: the one reader of where the projects are (beside this file)
# filestore.py (one repo file, rigcore/common/filestore.py) sits beside this tool or in a shared library directory of the host.
for _lib in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib", "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_lib, "filestore.py")) and _lib not in sys.path:
        sys.path.append(_lib)
import filestore as fs  # noqa: E402 - the one way a file of the rig is written
PROJECTS = rigconf.app_host_projects_root()
STACKS = "/opt/stacks"
DEMO_FILE = "compose.demo.yaml"
OVERRIDE = "freellm.override.yaml"

SECRET_KEY = re.compile(r"(secret|token|passw|pwd|private|credential|api[_-]?key|access[_-]?key|auth|"
                        r"cookie|session|dsn|salt|signing|_key$|^key$)", re.I)
SECRET_VALUE = re.compile(r"^(sk-|sk_|ghp_|gho_|github_pat_|xox[abp]-|AKIA|ASIA|eyJ|glpat-|AIza)")
VAR_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:[:?-][^}]*)?\}")
STACK_NAME = re.compile(r"^[a-z][a-z0-9-]{0,20}$")
# `.freellm` itself is fine: excluding the rig's directory from a build context names nothing of the rig.
RIG_WORDS = re.compile(r"((?<!\.)free-?llm|\.now\b|sk-run|/opt/stacks|/opt/data/cloud)", re.I)

# What reaches past the container. Refused, with the reason in the refusal.
UNSAFE = {
    "privileged": "a privileged container owns the host", "cap_add": "extra kernel capabilities",
    "devices": "host devices", "security_opt": "security options (seccomp/apparmor off)",
    "volumes_from": "another container's volumes", "cgroup_parent": "a host cgroup",
    "device_cgroup_rules": "device access rules", "sysctls": "kernel parameters",
    "userns_mode": "the host user namespace", "runtime": "another container runtime",
}
HOST_NAMESPACE = ("network_mode", "pid", "ipc", "uts", "cgroup")


class Refused(Exception):
    """The file is unsafe here. Nothing of it is applied."""


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def inside(root, path):
    real_root = os.path.realpath(root)
    real = os.path.realpath(path)
    return real == real_root or real.startswith(real_root + os.sep)


def literal_secret(key, value):
    """A literal that must not sit in a committed, synced file. A `${NAME}` reference is fine: its value
    lives in the stack's .env. A literal under a secret-sounding name, or shaped like a token, is not."""
    value = "" if value is None else str(value).strip()
    if not value or VAR_REF.fullmatch(value):
        return False
    if SECRET_KEY.search(str(key)):
        return True
    # Shaped like a generated token: long, unbroken, and mixing upper case, lower case and digits (a
    # flag such as `--max-old-space-size=1024` has no capitals), or a long run of hex.
    return bool(SECRET_VALUE.match(value) or re.fullmatch(r"[0-9a-fA-F]{32,}", value) or (
        len(value) >= 24 and re.fullmatch(r"[A-Za-z0-9_+=.-]+", value) and re.search(r"[A-Z]", value)
        and re.search(r"[a-z]", value) and re.search(r"\d", value) and len(set(value)) >= 16))


def as_mapping(value, what):
    if value is None:
        return {}
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    if isinstance(value, list):
        out = {}
        for entry in value:
            key, sep, val = str(entry).partition("=")
            out[key] = val if sep else None
        return out
    raise Refused("%s must be a mapping or a list" % what)


def split_volume(entry):
    """(source, target, options) of a short-syntax volume; source is None for an anonymous one."""
    parts = str(entry).split(":")
    if len(parts) == 1:
        return None, parts[0], ""
    return parts[0], parts[1], ":".join(parts[2:])


def is_path(source):
    return source.startswith((".", "/", "~", "$"))


# ------------------------------------------------------------------------------------------- check

def check(project, compose_path):
    """(data, web service, container port, warnings) - or Refused with the reason."""
    import yaml
    try:
        data = yaml.safe_load(read_text(compose_path) or "") or {}
    except yaml.YAMLError as exc:
        raise Refused("%s is not valid YAML (%s)" % (DEMO_FILE, str(exc).splitlines()[0]))
    if not isinstance(data, dict) or not isinstance(data.get("services"), dict) or not data["services"]:
        raise Refused("%s has no services" % DEMO_FILE)
    warn = []

    def path_ok(value, what):
        value = str(value)
        if value.startswith(("~", "$")) or not inside(project, os.path.join(project, value)):
            raise Refused("%s: %s is a host path outside the project - refused" % (what, value))
        if value.startswith("/"):
            warn.append("%s is an absolute path (%s): it only exists on this machine" % (what, value))

    for key in ("include", "extends"):
        if key in data:
            raise Refused("top-level `%s` is not accepted: sk-run has to see the whole definition in "
                          "this one file" % key)
    for kind in ("secrets", "configs"):
        for n, d in (data.get(kind) or {}).items():
            if isinstance(d, dict) and d.get("file"):
                path_ok(d["file"], "%s.%s.file" % (kind, n))
            elif isinstance(d, dict) and d.get("external"):
                raise Refused("%s.%s is external - it would read this host's own %s" % (kind, n, kind))
    for vname, vdef in (data.get("volumes") or {}).items():
        if isinstance(vdef, dict) and (vdef.get("external") or vdef.get("driver") or vdef.get("driver_opts")
                                       or vdef.get("name")):
            raise Refused("volume `%s` is external, named or driver-backed - that reaches another stack's "
                          "data or a host path; a demo's volume is its own and plain" % vname)
    for nname, ndef in (data.get("networks") or {}).items():
        if isinstance(ndef, dict) and ndef.get("external"):
            warn.append("network `%s` is external - not portable; sk-run keeps the services off it" % nname)

    for sname, svc in data["services"].items():
        if not isinstance(svc, dict):
            raise Refused("service `%s` is not a mapping" % sname)
        for key, why in UNSAFE.items():
            if svc.get(key):
                raise Refused("service `%s` sets `%s` - %s; not given to a demo" % (sname, key, why))
        for key in HOST_NAMESPACE:
            value = str(svc.get(key) or "")
            if value.startswith(("host", "container:", "service:")):
                raise Refused("service `%s` sets %s: %s - the host's or another container's namespace"
                              % (sname, key, value))
        if "extends" in svc:
            raise Refused("service `%s` uses `extends`: sk-run has to see the whole definition here" % sname)
        if "image" not in svc and "build" not in svc:
            raise Refused("service `%s` has neither image nor build" % sname)
        if "build" in svc:
            b = svc["build"]
            b = {"context": b} if isinstance(b, str) else (b or {})
            ctx = str(b.get("context", "."))
            if "://" in ctx or ctx.startswith("git@"):
                raise Refused("service `%s` builds from %s - a build context is a directory of the project" % (
                    sname, ctx))
            path_ok(ctx, "%s.build.context" % sname)
            ctx_dir = os.path.join(project, ctx)
            if b.get("dockerfile"):
                df = str(b["dockerfile"])
                if df.startswith("/") or not inside(ctx_dir, os.path.join(ctx_dir, df)):
                    raise Refused("%s.build.dockerfile must be inside the build context" % sname)
            for key in ("additional_contexts", "secrets", "ssh"):
                if b.get(key):
                    raise Refused("%s.build.%s reaches outside the build context - refused" % (sname, key))
            for k, v in as_mapping(b.get("args"), "%s.build.args" % sname).items():
                if literal_secret(k, v):
                    raise Refused("%s.build.args.%s is a secret-looking literal (value not shown) - refused"
                                  % (sname, k))
            for line in str(b.get("dockerfile_inline") or "").splitlines():
                m = re.match(r"^\s*(ENV|ARG)\s+(.*)$", line, re.I)
                for pair in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|\S+)", m.group(2) if m else ""):
                    if literal_secret(pair[0], pair[1].strip('"')):
                        raise Refused("%s's inline Dockerfile sets %s %s to a secret-looking literal (value "
                                      "not shown) - refused" % (sname, m.group(1).upper(), pair[0]))
        for k, v in as_mapping(svc.get("environment"), "%s.environment" % sname).items():
            if literal_secret(k, v):
                raise Refused("%s.environment.%s is a secret-looking literal (value not shown) - write "
                              "${%s}; the stack's .env carries it" % (sname, k, k))
        env_files = svc.get("env_file") or []
        for ef in ([env_files] if isinstance(env_files, (str, dict)) else env_files):
            path_ok(ef.get("path") if isinstance(ef, dict) else ef, "%s.env_file" % sname)
        for v in svc.get("volumes") or []:
            if isinstance(v, dict):
                vtype, source = v.get("type", "volume"), str(v.get("source") or "")
                if vtype == "bind":
                    path_ok(source, "%s.volumes" % sname)
                elif vtype not in ("volume", "tmpfs"):
                    raise Refused("%s has a %s mount - bind (inside the project), volume and tmpfs only" % (
                        sname, vtype))
            else:
                source, _, _ = split_volume(v)
                if source and is_path(source):
                    path_ok(source, "%s.volumes" % sname)
                elif source and source not in (data.get("volumes") or {}):
                    raise Refused("%s uses volume `%s`, which the file does not declare" % (sname, source))
        labels = as_mapping(svc.get("labels"), "%s.labels" % sname)
        if any(k.startswith("traefik.") for k in labels):
            warn.append("%s carries Traefik labels - not portable; sk-run replaces them" % sname)
        if svc.get("container_name"):
            warn.append("%s sets container_name - two copies of the demo could not run; sk-run drops it" % sname)
    text = read_text(compose_path) or ""
    for m in RIG_WORDS.finditer(text):
        warn.append("the file names this rig (%r) - a portable file does not" % m.group(0))
        break
    # Where the route goes: `web`, else `app`, else the one service that publishes or exposes a port,
    # else the first. Its port: the container side of its first `ports` entry, else its first `expose`.
    services = data["services"]
    order = [s for s in ("web", "app") if s in services] or \
        [s for s, d in services.items() if d.get("ports") or d.get("expose")][:1] or list(services)[:1]
    web = order[0]
    inner = 80
    for entry in (services[web].get("ports") or []) + (services[web].get("expose") or []):
        if isinstance(entry, dict) and entry.get("target"):
            inner = int(entry["target"])
            break
        m = re.search(r"(\d+)(?:/\w+)?$", str(entry))
        if m:
            inner = int(m.group(1))
            break
    return data, web, inner, warn


# ------------------------------------------------------------------------------------------ render

def q(value):
    return json.dumps(str(value))          # a JSON string is a YAML string


def override_text(data, project, stack, port, web, inner, dev_domain):
    """The rig's half of the stack, as compose's own override merge. `!override` replaces the project's
    value outright (its port publish, its labels, its networks); `!reset` removes one."""
    external_nets = {n for n, d in (data.get("networks") or {}).items() if isinstance(d, dict) and d.get("external")}
    out = ["# Written by sk-run (sk-demo.py) for the stack %s. The project's compose.demo.yaml is never" % stack,
           "# edited; this is merged over it: our port, route, network, restart policy, read-only source.",
           "services:"]
    for sname, svc in data["services"].items():
        out.append("  %s:" % sname)
        out.append('    restart: "no"')
        if "mem_limit" not in svc and "deploy" not in svc:
            out.append("    mem_limit: 1g")
        if svc.get("container_name"):
            out.append("    container_name: !reset null")
        if sname == web:
            out += ["    ports: !override", '      - "%d:%d"' % (port, inner), "    labels: !override",
                    '      traefik.enable: "true"',
                    "      traefik.http.routers.%s.rule: %s" % (stack, q('Host("%s.%s")' % (stack, dev_domain))),
                    "      traefik.http.routers.%s.entrypoints: web" % stack,
                    '      traefik.http.services.%s.loadbalancer.server.port: "%d"' % (stack, inner)]
        elif svc.get("ports"):
            # Only the routed service is published; another publish would collide on this host.
            out.append("    ports: !reset []")
        nets = svc.get("networks")
        names = list(nets) if isinstance(nets, (list, dict)) else []
        keep = [n for n in names if n not in external_nets] or ["default"]
        # `proxy` is not added here: a network compose itself attaches always gets the service's own
        # name as an alias, and Traefik never reads it anyway (sk-traefik-route.py targets the container
        # by its compose-assigned name). sk-run connects the routed service to `proxy` after `up`, by
        # container id, with no alias - see the module docstring.
        if sname == web or set(names) & external_nets:
            out.append("    networks: !override")
            out += ["      - %s" % n for n in keep]
        vols = svc.get("volumes") or []
        if any((isinstance(v, dict) and v.get("type") == "bind") or
               (not isinstance(v, dict) and split_volume(v)[0] and is_path(split_volume(v)[0])) for v in vols):
            out.append("    volumes: !override")
            for v in vols:
                if isinstance(v, dict):
                    if v.get("type") == "bind":
                        v = dict(v, source=os.path.realpath(os.path.join(project, str(v["source"]))), read_only=True)
                    out.append("      - %s" % json.dumps(v))
                else:
                    source, target, opts = split_volume(v)
                    if source and is_path(source):
                        out.append("      - %s" % q("%s:%s:ro" % (os.path.realpath(os.path.join(project, source)), target)))
                    else:
                        out.append("      - %s" % q(v))
    return "\n".join(out) + "\n"


def write(path, text, mode=0o600):
    fs.atomic_write(path, text, mode=mode, keep=False)


def compose_file(project, compose_dir):
    path = os.path.join(compose_dir or project, DEMO_FILE)
    if not os.path.isfile(path):
        raise Refused("no %s in %s" % (DEMO_FILE, compose_dir or project))
    if not os.path.isdir(project):
        raise Refused("no project directory %s" % project)
    return path


def cmd_check(project, compose_dir=None):
    path = compose_file(project, compose_dir)
    _, web, inner, warn = check(project, path)
    print("demo: %s passes - service `%s`, container port %d" % (path, web, inner))
    for w in warn:
        print("  warning: %s" % w)
    return 0


def cmd_render(stack, project, port, compose_dir=None):
    if not STACK_NAME.match(stack):
        raise Refused("bad stack name")
    path = compose_file(project, compose_dir)
    data, web, inner, warn = check(project, path)
    where = os.path.join(STACKS, stack)
    if not os.path.isdir(where):
        raise Refused("no stack directory %s" % where)
    dev_domain = os.environ.get("DEV_DOMAIN", "now")
    write(os.path.join(where, OVERRIDE), override_text(data, project, stack, int(port), web, inner, dev_domain), 0o644)
    # The stack's .env: a `${NAME}` whose name sounds secret gets a value generated once and kept across
    # renders (a database password must not change under its volume). Every other variable is left to
    # the file's own `${NAME:-default}`, which is what makes the file run the same anywhere.
    env_path = os.path.join(where, ".env")
    have = {}
    for line in (read_text(env_path) or "").splitlines():
        k, sep, v = line.partition("=")
        if sep:
            have[k] = v
    generated, lines = [], []
    for var in sorted(set(VAR_REF.findall(read_text(path) or ""))):
        if var in have:
            lines.append("%s=%s" % (var, have[var]))
        elif SECRET_KEY.search(var):
            lines.append("%s=%s" % (var, secrets.token_urlsafe(24)))
            generated.append(var)
    write(env_path, "\n".join(lines) + ("\n" if lines else ""))
    # SK_DEMO_CONTEXT: a directory holding `git archive <head>` of the project (sk-run makes it). The demo is
    # then built from it - the project's file as COMMITTED, and a project directory with no untracked or
    # ignored file in it - instead of from the working tree. The checks above still read the real project.
    ctx = os.environ.get("SK_DEMO_CONTEXT") or ""
    build_dir, build_file = os.path.realpath(project), path
    if ctx:
        build_dir = os.path.realpath(ctx)
        build_file = os.path.join(build_dir, os.path.relpath(os.path.realpath(path), os.path.realpath(project)))
        if not os.path.isfile(build_file):
            raise Refused("%s is not in the committed head: commit compose.demo.yaml first" % os.path.relpath(build_file, build_dir))
    write(os.path.join(where, "docker-compose.yml"),
          "# Written by sk-run (sk-demo.py): the project's own file and this rig's override, merged the\n"
          "# standard compose way. Neither is copied into the other.\n"
          "include:\n  - path:\n      - %s\n      - %s\n    project_directory: %s\n    env_file: %s\n"
          % (q(build_file), q(os.path.join(where, OVERRIDE)), q(build_dir), q(env_path)), 0o644)
    write(os.path.join(where, ".sk-demo"), "%s\n%s\n" % (path, os.path.realpath(project)), 0o644)
    write(os.path.join(where, ".sk-source"), "%s\n" % os.path.relpath(os.path.realpath(project), PROJECTS), 0o644)
    write(os.path.join(where, ".sk-serve-port"), "%d\n" % inner, 0o644)
    write(os.path.join(where, ".sk-serve-service"), "%s\n" % web, 0o644)
    print("demo: %s, service `%s` on container port %d, project directory %s" % (
        path, web, inner, os.path.realpath(project)))
    for w in warn:
        print("  warning: %s" % w)
    if generated:
        print("  .env: generated values for %s (not shown)" % ", ".join(generated))
    return 0


# -------------------------------------------------------------------------------------------- init

# The images a draft may name, with the version each tag floats to.
# They are the host's node and php toolchain packs (sk-toolchains/<name>/pack.toml, read by rigpacks.py): `node22` is (22, 99), `php83` is
# (8, 3). The default of a family is the base image of its default pack (node22, php83), the one the rest of the host runs on.
def _images_from_the_packs():
    images = {"node": [], "php": []}
    for name, pack in sorted(rigpacks.packspec.installed().items()):
        found = re.match(r"^(node|php)(\d+)$", name)
        if found and not pack.get("broken") and pack["family"] == found.group(1):
            digits = found.group(2)
            images[found.group(1)].append(((int(digits), 99) if found.group(1) == "node" else (int(digits[0]), int(digits[1:] or 0)),
                                           pack["image"]["base"]))
    return images


IMAGES = _images_from_the_packs()
DEFAULT = {family: rigpacks.base(family) for family in IMAGES}
EXCLUDES = ["**/node_modules", ".git", "**/.git", "coverage", ".openhands", ".scratch", ".freellm", ".rig"]


def comparator_ok(ver, comp):
    comp = comp.strip().lstrip("v")
    if comp in ("", "*", "x", "X", "latest", "lts/*", "node", "stable"):
        return True
    m = re.match(r"^(\^|~|>=|<=|>|<|==|=)?\s*v?([0-9xX*.]+)(?:[-+].*)?$", comp)
    if not m:
        return False
    op, fixed = m.group(1) or "", []
    for p in m.group(2).split("."):
        if p in ("x", "X", "*", ""):
            break
        fixed.append(int(p))
    if not fixed:
        return True
    v = tuple(list(ver) + [0] * 3)[:3]
    base = tuple(fixed + [0] * 3)[:3]
    n = len(fixed)
    if op in ("", "=", "=="):
        return v[:n] == tuple(fixed)
    if op == ">=":
        return v >= base
    if op == ">":
        return v[:n] > tuple(fixed)
    if op == "<=":
        return v[:n] <= tuple(fixed)
    if op == "<":
        return v < base
    if op == "^":
        return v >= base and (v[0] == fixed[0] if fixed[0] else v[:2] == tuple((fixed + [0])[:2]))
    return v >= base and v[:2 if n > 1 else 1] == tuple(fixed[:2 if n > 1 else 1])      # ~


def satisfies(ver, constraint):
    for alt in re.split(r"\s*\|\|?\s*", constraint.strip()):
        alt = re.sub(r"(>=|<=|>|<|\^|~|=)\s+", r"\1", alt.strip())
        comps = [c for c in re.split(r"[\s,]+", alt) if c]
        if comps and all(comparator_ok(ver, c) for c in comps):
            return True
    return False


def pick_image(family, constraint, source):
    images, default = IMAGES[family], DEFAULT[family]
    if not constraint:
        return default, "no version named; %s is the default" % default
    ok = [img for ver, img in images if satisfies(ver, constraint)]
    if default in ok:
        return default, "%s %r - the default %s satisfies it" % (source, constraint, default)
    if ok:
        return ok[0], "%s %r - %s is the first image that satisfies it" % (source, constraint, ok[0])
    marks = [tuple(int(x) for x in n.split(".")[:2]) for n in re.findall(r"\d+(?:\.\d+)?", constraint)]
    if not marks:
        return default, "%s %r names no comparable version; %s is the default" % (source, constraint, default)
    best = min(images, key=lambda iv: min(abs(iv[0][0] * 100 + iv[0][1] - m[0] * 100 - (m[1] if len(m) > 1 else 0))
                                          for m in marks))
    return best[1], "%s %r matches no current image; %s is the nearest" % (source, constraint, best[1])


def legacy_serve(project):
    for d in (".freellm", ".rig"):
        for line in (read_text(os.path.join(project, d, "deploy")) or "").splitlines():
            k, sep, v = line.split("#", 1)[0].partition(":")
            if sep and k.strip() == "serve" and re.match(r"^[A-Za-z0-9._/@-]+$", v.strip()) and ".." not in v:
                return v.strip(), "%s/deploy" % d
    return None, None


def cmd_init(project):
    target = os.path.join(project, DEMO_FILE)
    if os.path.lexists(target):
        raise Refused("%s already exists - init-demo writes a draft once and never overwrites; edit the "
                      "file itself" % target)
    has = lambda n: os.path.exists(os.path.join(project, n))          # noqa: E731
    why = []
    pkg = comp = None
    try:
        if has("package.json"):
            pkg = json.loads(read_text(os.path.join(project, "package.json")) or "{}")
        if has("composer.json"):
            comp = json.loads(read_text(os.path.join(project, "composer.json")) or "{}")
    except ValueError as exc:
        raise Refused("a manifest is not valid JSON (%s)" % exc)
    served, served_from = legacy_serve(project)
    excludes = list(EXCLUDES)
    df = ["# syntax=docker/dockerfile:1"]
    inner = 80
    if isinstance(pkg, dict):
        engines = pkg.get("engines") if isinstance(pkg.get("engines"), dict) else {}
        constraint, source = engines.get("node") or "", "package.json engines.node"
        if not constraint:
            for f in (".nvmrc", ".node-version"):
                t = (read_text(os.path.join(project, f)) or "").strip()
                if t:
                    constraint, source = t.splitlines()[0], f
                    break
        image, how = pick_image("node", constraint if isinstance(constraint, str) else "", source)
        why.append("runtime: %s" % how)
        if has("pnpm-lock.yaml"):
            install = "corepack pnpm install --frozen-lockfile"
            why.append("install: pnpm-lock.yaml")
        elif has("yarn.lock"):
            install = "corepack yarn install --frozen-lockfile"
            why.append("install: yarn.lock")
        else:
            # `npm ci` when the lock is there, `npm install` when it is not: a lockfile that is gitignored
            # exists in the checkout but never in a fresh clone, or in a room's tree.
            install = ("if [ -f package-lock.json ]; then npm ci --no-audit --fund=false; "
                       "else npm install --no-audit --fund=false; fi")
            why.append("install: npm ci with package-lock.json%s, npm install without" % (
                " (present here)" if has("package-lock.json") else " (absent here)"))
        scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
        build = next(("npm run %s" % s for s in ("demo", "build") if isinstance(scripts.get(s), str)), None)
        why.append("build: %s" % (("scripts.%s" % build.split()[-1]) if build else
                                  "none - no scripts.demo or scripts.build"))
        server = next((s for s in ("preview", "start", "serve") if isinstance(scripts.get(s), str)), None)
        if build:
            excludes.append("**/dist")
        df += ["FROM %s AS build" % image, "WORKDIR /src", "ENV CI=1 NODE_OPTIONS=--max-old-space-size=1024",
               "COPY %s . ." % " ".join("--exclude=%s" % e for e in excludes),
               "RUN --mount=type=cache,target=/root/.npm %s" % install]
        if build:
            df.append("RUN %s" % build)
        if server and not served:
            m = re.search(r"(?:--port[= ]|-p |PORT=|:)(\d{2,5})\b", scripts[server])
            inner = int(m.group(1)) if m else 8080
            df += ["ENV PORT=%d" % inner, 'CMD ["npm", "run", "%s"]' % server]
            why.append("serve: scripts.%s on port %d%s" % (server, inner, "" if m else " (from $PORT)"))
        else:
            out = served or "dist"
            df += ["FROM nginx:alpine", "COPY --from=build /src/%s /usr/share/nginx/html" % out]
            why.append("serve: static %s/ %s" % (out, "(from %s serve:)" % served_from if served
                                                 else "(the usual build output - check it)"))
    elif isinstance(comp, dict):
        req = comp.get("require") if isinstance(comp.get("require"), dict) else {}
        plat = ((comp.get("config") or {}).get("platform") or {}) if isinstance(comp.get("config"), dict) else {}
        constraint = plat.get("php") or req.get("php") or ""
        image, how = pick_image("php", constraint, "composer.json require.php")
        why.append("runtime: %s" % how)
        packages = [k for k in req if "/" in k]
        docroot = "public" if has("public") else "." if has("index.php") else (served or ".")
        why.append("serve: php -S with %s as the document root%s" % (
            docroot, " (from %s serve:)" % served_from if docroot == served else ""))
        if packages or has("composer.lock"):
            df += ["FROM %s AS vendor" % rigpacks.build_stage("composer"), "WORKDIR /src",
                   "COPY %s . ." % " ".join("--exclude=%s" % e for e in excludes + ["vendor"]),
                   "RUN composer install --no-dev --no-interaction --no-progress --ignore-platform-reqs"]
            why.append("install: composer install --no-dev")
        else:
            why.append("install: none - composer.json requires only the platform")
        df += ["FROM %s" % image]
        if "ext-gd" in req:
            # The stock image has no GD; composer.json says the code needs it (with FreeType, for text).
            df += ["RUN apt-get update && apt-get install -y --no-install-recommends libfreetype-dev "
                   "libjpeg62-turbo-dev libpng-dev && docker-php-ext-configure gd --with-freetype --with-jpeg "
                   "&& docker-php-ext-install -j2 gd && rm -rf /var/lib/apt/lists/*"]
            why.append("extensions: ext-gd (built into the image, with FreeType and JPEG)")
        df += ["WORKDIR /app"]
        df += ["COPY --from=vendor /src /app"] if (packages or has("composer.lock")) else \
            ["COPY %s . /app" % " ".join("--exclude=%s" % e for e in excludes)]
        df.append('CMD ["php", "-S", "0.0.0.0:80", "-t", "/app%s"]' % ("" if docroot == "." else "/" + docroot))
    else:
        out = served or "."
        df += ["FROM nginx:alpine", "COPY %s %s /usr/share/nginx/html" % (
            " ".join("--exclude=%s" % e for e in excludes), out)]
        why.append("serve: static %s (no package.json or composer.json)" % out)
    body = "\n".join("        " + line for line in df)
    text = ("# DRAFT written by `init-demo` on %s - review it, then commit it.\n"
            "# Derived once from the project's own manifests:\n%s\n"
            "# Plain compose: `docker compose -f compose.demo.yaml up -d --build` runs it anywhere, on\n"
            "# DEMO_PORT (default 8080). Keep it portable - no host paths, no proxy labels, no secrets\n"
            "# (write ${NAME} and set it in the environment).\n"
            "services:\n  web:\n    build:\n      context: .\n      dockerfile_inline: |\n%s\n"
            "    ports:\n      - \"${DEMO_PORT:-8080}:%d\"\n") % (
        time.strftime("%Y-%m-%d"), "\n".join("#   %s" % w for w in why), body, inner)
    old = os.umask(0o022)
    try:
        with open(target, "x", encoding="utf-8") as fh:     # "x": never over an existing file
            fh.write(text)
        os.chmod(target, 0o644)
    finally:
        os.umask(old)
    print(text, end="")
    print("--- written to %s (a draft: review it, then commit it)" % target)
    return 0


def main(argv):
    try:
        if len(argv) in (3, 4) and argv[1] == "check":
            return cmd_check(argv[2], argv[3] if len(argv) == 4 else None)
        if len(argv) in (5, 6) and argv[1] == "render":
            return cmd_render(argv[2], argv[3], argv[4], argv[5] if len(argv) == 6 else None)
        if len(argv) == 3 and argv[1] == "init":
            return cmd_init(argv[2])
    except Refused as exc:
        print("REFUSED: %s" % exc)
        return 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
