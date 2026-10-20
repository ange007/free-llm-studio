#!/usr/bin/env python3
"""`sk-run validate <project> <path>... [--in=<tree>]`: check code in the project's own runtime, read-only.

THE MEASUREMENT (2026-09-24, app host 192.168.1.247, sk-run md5 4a85121c773fbaac19512c61c12f6419)

  * The `implementer` sub-agent has terminal + file_editor only, and its terminal is the agent-canvas
    container on the devtools host (LXC 109): node 24, npm, npx, python3, git - no php, no composer. A
    room editing kontrl or vicus PHP could not even `php -l` what it had written.
  * On the app host the runtimes exist: kontrl-app:latest has PHP 8.3.33, node 20.19.2 and python3; the
    components' toolchains are node:22-slim / php:8.3-cli (tool_image); the host itself has python 3.13.5
    with PyYAML 6.0.2 and bash.
  * `vue-tsc --noEmit -p resources/js/tsconfig.json` on kontrl: ~13.5 s and 102 errors, all already on
    master - a project-wide check answers "is my file right" with mostly other people's files. pie-js
    packages/core `tsc --noEmit`: 2.2 s. So `.ts` goes through the TypeScript API with the file's own
    tsconfig and reports only the given files' diagnostics; `.vue` runs vue-tsc on a temporary config
    whose `files` are the given ones (plus the project's ambient .d.ts), and filters its output.
  * A read-only bind cannot take a nested mount whose mountpoint is missing
    (`mkdirat .../app/vendor: read-only file system`); sk-validate.py therefore leaves such a mount out, or,
    for an ignored `node_modules` in a room's tree only, creates the empty mountpoint first.

WHAT CHANGES

  * tool_run() is split: tool_mounts() decides toolchain, image, workdir and mounts; tool_run() runs them.
    `validate` calls tool_mounts() for a component and turns every mount read-only.
  * `validate` takes up to 40 paths (files or directories), relative to the project or absolute
    (/workspace/..., /projects/..., /opt/data/cloud/mega/Domains/...). A path inside
    `.worktrees/<id>/<leaf>/` selects that tree as if `--in=<id>` had been given. Wildcards are refused.
    The checks live in /usr/local/lib/sk-validate.py (+ sk-validate-ts.cjs, mounted into the node
    container); no container has network, all sources are read-only, the call is bounded at 330 s.
  * The worktree fix-up (`sk-worktree prep`) does not run for `validate`: a check writes nothing.

Idempotent: every edit is guarded by a marker. Exits non-zero on a missing anchor, before writing.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "validate-code-in-the-project-runtime"
SK_RUN = Path(os.environ.get("SK_RUN", "/usr/local/bin/sk-run"))
LIB = Path(os.environ.get("SKV_LIB", "/usr/local/lib"))       # overridable only for a dry run on a copy
HELPERS = [(Path(os.environ.get("SKV_SRC", "/tmp/sk-validate.py")), LIB / "sk-validate.py"),
           (Path(os.environ.get("SKV_TS_SRC", "/tmp/sk-validate-ts.cjs")), LIB / "sk-validate-ts.cjs")]

for p in [SK_RUN] + [s for s, _ in HELPERS]:
    if not p.is_file():
        sys.exit("missing %s" % p)

src = original = SK_RUN.read_text(encoding="utf-8")


def edit(marker, anchor, new, what):
    global src
    if marker in src:
        return
    if src.count(anchor) != 1:
        sys.exit("anchor %s: found %d times in sk-run, expected 1 - it changed since this was measured"
                 % (what, src.count(anchor)))
    src = src.replace(anchor, new, 1)


# ------------------------------------------------------------------ 1. tool_run -> tool_mounts + tool_run
edit("tool_mounts() {",
     '''tool_run() {
  target="$1"; shift
  src="$(call_source "$target")"
''',
     '''tool_mounts() {
  target="$1"
  src="$(call_source "$target")"
''', "tool_run head")

edit("  tool_mounts \"$target\"\n",
     '''  dir="$src"
  run docker run --rm $mounts -w "$workdir" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@"
}
''',
     '''}

# One container for one call, from what tool_mounts decided. Split out of one function so that `validate`
# reads the very same toolchain, image and mounts, and only makes them read-only
# (validate-code-in-the-project-runtime).
tool_run() {
  target="$1"; shift
  tool_mounts "$target"
  dir="$src"
  run docker run --rm $mounts -w "$workdir" \\
    -e NODE_OPTIONS=--max-old-space-size=1024 -e CI=1 "$image" "$@"
}
''', "tool_run tail")

# ------------------------------------------------------------------ 2. the arguments of validate
edit("VALIDATE_PATHS=\"\"",
     '''verb="${1:-}"; app="${2:-}"; arg="${3:-}"; arg2="${4:-}"
''',
     '''verb="${1:-}"; app="${2:-}"; arg="${3:-}"; arg2="${4:-}"
# `validate <project> <path>...` is the one verb with a list: the files a room has just changed. They are
# taken out here, before the argument count below, and checked by sk-validate.py against the tree - never
# spliced into a command line. A path inside `.worktrees/<id>/` names the tree it is in, as `--in` would
# (validate-code-in-the-project-runtime).
VALIDATE_PATHS=""
if [ "$verb" = validate ]; then
  shift 2 2>/dev/null || deny "validate takes <project> <path>... [--in=<tree id>]"
  [ $# -ge 1 ] || deny "validate takes <project> <path>... [--in=<tree id>] - at least one path"
  [ $# -le 40 ] || deny "validate takes at most 40 paths in one call (a directory counts as one)"
  VALIDATE_PATHS="$*"
  if [ -z "$WT_KEY" ]; then
    for vp in "$@"; do
      case "$vp" in
        */.worktrees/*/*|.worktrees/*/*)
          vk="${vp#*.worktrees/}"; vk="${vk%%/*}"
          [ -z "$WT_KEY" ] || [ "$WT_KEY" = "$vk" ] ||
            deny "paths from two different trees ($WT_KEY, $vk) in one call - validate one tree at a time"
          WT_KEY="$vk" ;;
      esac
    done
  fi
  set -- validate "$app"
  arg=""; arg2=""
fi
''', "argument split")

# ------------------------------------------------------------------ 3. a component may be validated
edit("npm|install|init-demo|tree-rm|validate) : ;;",
     '''    npm|install|init-demo|tree-rm) : ;;
''',
     '''    npm|install|init-demo|tree-rm|validate) : ;;
''', "component verbs")
edit("(components take: npm, install, init-demo, validate;",
     "(components take: npm, install, init-demo;",
     "(components take: npm, install, init-demo, validate;", "component verbs message")

# ------------------------------------------------------------------ 4. no prep for a check
edit('[ "$verb" = tree-rm ] || [ "$verb" = validate ] || is_component "$app" ||',
     '''  [ "$verb" = tree-rm ] || is_component "$app" ||
''',
     '''  [ "$verb" = tree-rm ] || [ "$verb" = validate ] || is_component "$app" ||
''', "prep skip")

# ------------------------------------------------------------------ 5. the verb
edit("  validate)\n",
     '''  tests)
    heavy_guard -s
    ensure_test_db
''',
     '''  validate)
    # validate-code-in-the-project-runtime: the syntax and type check a room could not run itself - its
    # sandbox has no php. Every language in the project's own runtime, sources read-only, no network,
    # bounded; sk-validate.py maps the paths, refuses what is outside the project, and answers per file.
    case "$cmd" in *'*'*|*'?'*|*'['*) deny "validate takes plain paths - no wildcards" ;; esac
    is_project_app "$app" || deny "validate checks a project's own code; '$app' is a stack sk-run created"
    # Not heavy_guard: its queue waits up to 15 minutes behind a build, and a check that waits that long
    # is not a check anybody runs. The memory floor is the part that matters, so it is kept.
    avail=$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)
    [ "${avail:-0}" -ge 900 ] ||
      deny "host memory low: ${avail}MB available, a type check needs ~1.5 GB - host_reclaim light, then retry"
    canon="$(app_source "$app")"
    vroot="${WT_DIR:-$canon}"
    if is_component "$app"; then
      vkind=component
      if [ -n "$(tool_of "$vroot")" ]; then
        tool_mounts "$app"
      else
        image=""; workdir="$(tool_workdir "$app")"
        mounts="-v $PROJECTS/components:/components -v $PROJECTS/libs:/libs"
        [ -n "${WT_DIR:-}" ] && mounts="$mounts -v $WT_DIR:$workdir"
      fi
    else
      vkind=application; image=""; mounts=""; workdir=""
    fi
    php_image=php:8.3-cli
    docker image inspect rig-php-demo:8.3 >/dev/null 2>&1 && php_image=rig-php-demo:8.3
    vtree=""
    [ -n "${WT_DIR:-}" ] && vtree="$(basename "$(dirname "$WT_DIR")")"
    dir="$vroot"
    MAX_SECONDS=330
    run env SKV_PROJECT="$app" SKV_KIND="$vkind" SKV_ROOT="$vroot" SKV_CANON="$canon" SKV_TREE="$vtree" \\
      SKV_WORKDIR="$workdir" SKV_MOUNTS="$mounts" SKV_TOOL_IMAGE="$image" SKV_PHP_IMAGE="$php_image" \\
      SKV_COMPOSE="$COMPOSE_FILES" python3 /usr/local/lib/sk-validate.py $VALIDATE_PATHS
    ;;
  tests)
    heavy_guard -s
    ensure_test_db
''', "validate verb")

# ------------------------------------------------------------------ 6. the list of verbs
edit("apps init-demo preview validate;",
     "apps init-demo preview;",
     "apps init-demo preview validate;", "unknown verb message")

# ------------------------------------------------------------------ install
if src == original:
    print("%s: sk-run already patched" % SLUG)
else:
    fd, tmp = tempfile.mkstemp(dir=str(SK_RUN.parent), prefix=".sk-run.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(src)
    check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("bash -n refused the patched sk-run: %s" % check.stderr.strip()[:400])
    shutil.copystat(SK_RUN, tmp)
    backup = SK_RUN.with_name(SK_RUN.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(SK_RUN, backup)
    os.replace(tmp, SK_RUN)
    print("%s: sk-run patched (backup %s)" % (SLUG, backup.name))

for srcp, dst in HELPERS:
    text = srcp.read_text(encoding="utf-8")
    if dst.suffix == ".py":
        ast.parse(text)
    else:
        chk = subprocess.run(["docker", "run", "--rm", "--network", "none", "-v", "%s:/c.cjs:ro" % srcp,
                              "node:22-slim", "node", "--check", "/c.cjs"], capture_output=True, text=True)
        if chk.returncode != 0:
            sys.exit("node --check refused %s: %s" % (srcp, (chk.stdout + chk.stderr).strip()[:400]))
    if dst.exists() and dst.read_text(encoding="utf-8") == text:
        print("%s: %s already current" % (SLUG, dst))
        continue
    if dst.exists():
        bak = dst.with_name(dst.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(dst, bak)
    fd, tmp = tempfile.mkstemp(dir=str(dst.parent), prefix=".skv.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, 0o755 if dst.suffix == ".py" else 0o644)
    os.replace(tmp, dst)
    print("%s: %s installed" % (SLUG, dst))

# ------------------------------------------------------------------ post-install assertions
live = SK_RUN.read_text(encoding="utf-8")
for needle in ("tool_mounts() {", "  tool_mounts \"$target\"\n", 'VALIDATE_PATHS=""', "  validate)\n",
               "npm|install|init-demo|tree-rm|validate) : ;;", '[ "$verb" = tree-rm ] || [ "$verb" = validate ]',
               "python3 /usr/local/lib/sk-validate.py $VALIDATE_PATHS", "  tree-rm)\n"):
    if needle not in live:
        sys.exit("post-install check failed: %r is not in %s" % (needle, SK_RUN))
if live.count("tool_run() {") != 1 or live.count("tool_mounts() {") != 1:
    sys.exit("post-install check failed: tool_run/tool_mounts defined %d/%d times"
             % (live.count("tool_run() {"), live.count("tool_mounts() {")))
if live.index('VALIDATE_PATHS=""') > live.index('[ $# -le 4 ] || deny "too many arguments"'):
    sys.exit("post-install check failed: the path list is taken after the argument count")
if subprocess.run(["bash", "-n", str(SK_RUN)]).returncode != 0:
    sys.exit("post-install check failed: bash -n")
if not os.access(SK_RUN, os.X_OK):
    sys.exit("post-install check failed: sk-run lost its mode")
ast.parse((LIB / "sk-validate.py").read_text(encoding="utf-8"))
for p in [SK_RUN] + [d for _, d in HELPERS]:
    print("  %s md5 %s" % (p, hashlib.md5(p.read_bytes()).hexdigest()))     # noqa: S324
