#!/usr/bin/env python3
"""`new-app ... --for=20m`: a stack that takes itself down, and the sweep that does it.

THE MEASUREMENT (2026-09-22, app host 192.168.1.247)

Three ways to run a project's code exist here and they cover two of a room's three cases:

    run a command once           tool_run()  - one container per call, gone afterwards
    run an application for good  new-app     - a stack under /opt/stacks, `.sk-managed`, a Traefik
                                               route, an mDNS name; stays until `remove-app`
    serve it for a few minutes   nothing     - `new-app`, and hope somebody calls `remove-app`

`/opt/stacks` is the evidence that the third case happens and the second call does not:
`pie-js-demo` (created 2026-09-08 for a look at a component) and `dx12-probe` (2026-09-12) are both
`.sk-managed` and both still standing, each with an `avahi-publish-*` unit running beside it. No
timer on this host looks at them: `systemctl list-timers` shows shared-perms-guard, sk-mem,
mega-revert-watch, sk-worktree-gc, sk-backup-copies, app-stacks-backup and the distribution's own.

WHAT CHANGES

  * `--for=<N>m` (or `<N>h`, or bare minutes), accepted anywhere after the verb exactly the way
    `--in=<key>` already is, and only for `new-app`. 1 minute to 4 hours: longer than that is not
    temporary, and `new-app` without the flag is still the permanent form.
  * the expiry is written beside the stack as `.sk-expires` (epoch seconds), immediately after
    `.sk-managed` and **before** `docker compose up` - so a call killed half-way still leaves a
    stack that removes itself, which is the whole point.
  * `remove-app`'s body becomes `remove_stack()`, so taking a stack down is one implementation:
    compose down, the Traefik route, the avahi unit, the directory. The sweep calls the same function
    and cannot drift from the verb on what "removed" means.
  * `expire`: the sweep, as a verb (no arguments). It removes every `.sk-managed` stack whose
    `.sk-expires` has passed, and nothing else - a stack with an expiry but no marker is left and
    logged. An unreadable or empty expiry counts as passed: an unclean stop of this VM empties files
    (it has happened), and the stack was temporary by its own statement. One sweep at a time
    (`flock -n`), so a slow `compose down` cannot pile sweeps up.
  * `sk-serve-expire.timer` runs it every minute, and two minutes after boot - a stack whose lifetime
    ran out while the host was down goes at the first sweep after it comes back.

REACHABLE FROM WHERE

The task file asks whether a temporary serve should be visible outside the app host. It gets the same
three addresses a demo gets (published port, `<name>.$DEV_DOMAIN`, mDNS), and deliberately: the
browser a room drives runs in the canvas on 109, not on this host, so "only the asking container" is
not a thing this host can express - and the acceptance is stated in terms of the route and the mDNS
name being gone afterwards, which is what `remove_stack` guarantees.

Idempotent: every edit is guarded by a marker already in the file.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SLUG = "serverkit-serves-a-project-for-a-while-skrun"
TARGET = Path(os.environ.get("SK_RUN", "/usr/local/bin/sk-run"))
UNIT_DIR = Path(os.environ.get("UNIT_DIR", "/etc/systemd/system"))

if not TARGET.is_file():
    sys.exit("no sk-run at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")


def edit(marker, anchor, new, what):
    """Replace `anchor` with `new` once, unless `marker` says it is already there."""
    global src
    if marker in src:
        return
    if anchor not in src:
        sys.exit("anchor missing: %s - sk-run has changed since this was measured" % what)
    src = src.replace(anchor, new, 1)


# ------------------------------------------------------------------ 1. remove_stack(), shared
edit("remove_stack() {",
     '''deny() { echo "DENIED: $1" >&2; exit 2; }
log()  { logger -t sk-run "$*" 2>/dev/null || true; }
''',
     '''deny() { echo "DENIED: $1" >&2; exit 2; }
log()  { logger -t sk-run "$*" 2>/dev/null || true; }

# Everything a stack created by `new-app` brought with it goes with it: the containers, the Traefik
# route, the mDNS publisher and the directory. One implementation, for `remove-app` and for the
# `expire` sweep both, so the two cannot disagree on what "removed" means. The project directory the
# stack served is never touched. Sets rc to compose's exit status.
remove_stack() {
  local target="$1" where="$STACKS/$1"
  rc=0
  if [ -f "$where/docker-compose.yml" ]; then
    ( cd "$where" && timeout 300 docker compose down 2>&1 )
    rc=$?
  fi
  python3 /usr/local/lib/sk-traefik-route.py remove "$target" 2>&1
  # The mDNS publisher was created with the stack, so it goes with it - otherwise a name keeps answering
  # for a container that no longer exists.
  if [ -f "/etc/systemd/system/avahi-publish-$target.service" ]; then
    systemctl disable --now "avahi-publish-$target.service" 2>/dev/null
    rm -f "/etc/systemd/system/avahi-publish-$target.service"
    systemctl daemon-reload 2>/dev/null
    echo "mdns name withdrawn"
  fi
  rm -rf "$where"
  echo "stack removed; project directory left untouched"
}
''', "deny()/log() definitions")

edit('    remove_stack "$app"\n',
     '''  remove-app)
    [ "$managed" = yes ] || deny "'$app' was not created by sk-run"
    log "remove-app $app"
    cd "$dir" || deny "cannot enter $dir"
    timeout 300 docker compose down 2>&1
    rc=$?
    python3 /usr/local/lib/sk-traefik-route.py remove "$app" 2>&1
    # The mDNS publisher was created with the stack, so it goes with it - otherwise a name keeps answering
    # for a container that no longer exists.
    if [ -f "/etc/systemd/system/avahi-publish-$app.service" ]; then
      systemctl disable --now "avahi-publish-$app.service" 2>/dev/null
      rm -f "/etc/systemd/system/avahi-publish-$app.service"
      systemctl daemon-reload 2>/dev/null
      echo "mdns name withdrawn"
    fi
    rm -rf "$dir"
    echo "stack removed; project directory left untouched"
    echo "---EXIT:$rc---"
    exit 0
    ;;
''',
     '''  remove-app)
    [ "$managed" = yes ] || deny "'$app' was not created by sk-run"
    log "remove-app $app"
    [ -d "$dir" ] || deny "cannot enter $dir"
    cd /
    remove_stack "$app"
    echo "---EXIT:$rc---"
    exit 0
    ;;
''', "the remove-app case as measured")

# ------------------------------------------------------------------ 2. --for=<lifetime>
edit('SERVE_FOR=""',
     '''WT_KEY=""
rest=""
for token in "$@"; do
  case "$token" in
    --in=*) WT_KEY="${token#--in=}" ;;
''',
     '''WT_KEY=""
# `--for=<lifetime>` is new-app's alone: the stack it creates removes itself when the lifetime is over.
SERVE_FOR=""
rest=""
for token in "$@"; do
  case "$token" in
    --in=*) WT_KEY="${token#--in=}" ;;
    --for=*) SERVE_FOR="${token#--for=}" ;;
''', "the --in=<key> extraction loop")

edit("SERVE_MAX_MINUTES=",
     '''    .|..|*..*) deny "bad worktree key" ;;
  esac
fi
''',
     '''    .|..|*..*) deny "bad worktree key" ;;
  esac
fi
# A lifetime, in minutes: `20m`, `2h`, or bare `20`. Four hours is the ceiling because past it the stack
# is not temporary any more, and the permanent form is `new-app` without the flag.
SERVE_MAX_MINUTES=240
SERVE_MINUTES=""
if [ -n "$SERVE_FOR" ]; then
  [ "$verb" = "new-app" ] || deny "--for is only for new-app: it is the lifetime of the stack being created"
  serve_n="${SERVE_FOR%m}"; serve_mult=1
  case "$SERVE_FOR" in *h) serve_n="${SERVE_FOR%h}"; serve_mult=60 ;; esac
  case "$serve_n" in ""|*[!0-9]*) deny "--for takes minutes: --for=20m, --for=2h or --for=20" ;; esac
  [ ${#serve_n} -le 3 ] || deny "--for is at most ${SERVE_MAX_MINUTES} minutes"
  SERVE_MINUTES=$(( 10#$serve_n * serve_mult ))
  [ "$SERVE_MINUTES" -ge 1 ] && [ "$SERVE_MINUTES" -le "$SERVE_MAX_MINUTES" ] ||
    deny "--for must be between 1 and ${SERVE_MAX_MINUTES} minutes"
fi
''', "the worktree-key validation block")

# the expiry beside the marker, before anything slow
edit('> "$STACKS/$name/.sk-expires"',
     '''  : > "$STACKS/$name/.sk-managed"
''',
     '''  : > "$STACKS/$name/.sk-managed"
  # Beside the marker and before `docker compose up`: a call killed half-way must still leave a stack
  # that removes itself. `expire` (every minute, sk-serve-expire.timer) reads it.
  if [ -n "$SERVE_MINUTES" ]; then
    serve_until=$(( $(date +%s) + SERVE_MINUTES * 60 ))
    echo "$serve_until" > "$STACKS/$name/.sk-expires"
    log "new-app name=$name is temporary: ${SERVE_MINUTES} min, until $(date -u -d "@$serve_until" +%FT%TZ)"
  fi
''', "new-app's .sk-managed marker")

edit('echo "EXPIRES:',
     '''  echo "URL: http://$name.$DEV_DOMAIN   (only where a hosts line exists)"
''',
     '''  echo "URL: http://$name.$DEV_DOMAIN   (only where a hosts line exists)"
  [ -n "$SERVE_MINUTES" ] &&
    echo "EXPIRES: $(date -u -d "@$serve_until" +%FT%TZ) - in ${SERVE_MINUTES} min this stack, its route and its mDNS name are removed; nobody has to call remove-app"
''', "new-app's URL lines")

# ------------------------------------------------------------------ 3. the sweep, as a verb
edit("  expire)\n",
     '''# Host memory — verbs with no application: it is shared, and there is no application to free it "in".
case "$verb" in
''',
     '''# Host memory — verbs with no application: it is shared, and there is no application to free it "in".
case "$verb" in
  expire)
    # The sweep for `new-app --for=`. Only a stack sk-run created (`.sk-managed`) and that states its
    # own lifetime (`.sk-expires`) is ever touched; every other stack on this host is out of its reach.
    [ -z "$app" ] || deny "expire takes no arguments"
    exec 7>/var/lock/sk-serve-expire.lock || deny "cannot open the sweep lock"
    flock -n 7 || { echo "another sweep is running"; echo "---EXIT:0---"; exit 0; }
    now_s=$(date +%s); swept=0; kept=0
    for marker in "$STACKS"/*/.sk-expires; do
      [ -f "$marker" ] || continue
      stack_dir="${marker%/.sk-expires}"; stack="${stack_dir##*/}"
      case "$stack" in [a-z]*) : ;; *) continue ;; esac
      case "$stack" in *[!a-z0-9-]*) continue ;; esac
      if [ ! -f "$stack_dir/.sk-managed" ]; then
        log "expire: $stack carries .sk-expires but was not created by sk-run - left alone"
        continue
      fi
      until_s=""
      read -r until_s < "$marker" 2>/dev/null || true
      # Empty or garbage counts as passed: an unclean stop of this VM empties files, and the stack said
      # itself that it was temporary.
      case "$until_s" in ""|*[!0-9]*) until_s=0 ;; esac
      if [ "$now_s" -lt "$until_s" ]; then
        kept=$((kept + 1))
        continue
      fi
      log "expire: $stack expired at $(date -u -d "@$until_s" +%FT%TZ), removing"
      echo "expired: $stack"
      remove_stack "$stack"
      swept=$((swept + 1))
    done
    echo "swept: $swept, still within their lifetime: $kept"
    echo "---EXIT:0---"
    exit 0
    ;;
''', "the no-application verbs case")

edit("new-app ... --for=",
     '''new-app takes its kind and subdirectory from the project's .rig/deploy when they are not given)"''',
     '''new-app takes its kind and subdirectory from the project's .rig/deploy when they are not given; new-app ... --for=20m makes a stack that removes itself; expire sweeps them)"''',
     "the unknown-verb refusal")

# ------------------------------------------------------------------ install sk-run
changed = src != original
if changed:
    backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(TARGET, backup)
    tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(src)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copystat(TARGET, tmp)
    check = subprocess.run(["bash", "-n", str(tmp)], capture_output=True, text=True)   # noqa: S603, S607
    if check.returncode != 0:
        os.unlink(tmp)
        sys.exit("bash -n refused the patched sk-run, nothing installed:\n%s" % check.stderr.strip())
    os.replace(tmp, TARGET)

# ------------------------------------------------------------------ the timer
UNITS = {
    "sk-serve-expire.service": """[Unit]
Description=Take down temporary sk-run stacks (new-app --for=) whose lifetime has passed

[Service]
Type=oneshot
# sk-run is a forced command and reads its request from here, exactly as over ssh.
Environment=SSH_ORIGINAL_COMMAND=expire
ExecStart=/usr/local/bin/sk-run
""",
    "sk-serve-expire.timer": """[Unit]
Description=Sweep expired temporary sk-run stacks every minute

[Timer]
OnBootSec=2min
OnUnitActiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
""",
}
units_changed = False
for unit, body in UNITS.items():
    path = UNIT_DIR / unit
    if path.is_file() and path.read_text(encoding="utf-8") == body:
        continue
    tmp = path.with_name(path.name + ".tmp-" + SLUG)
    tmp.write_text(body, encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    units_changed = True
# A scratch UNIT_DIR (a dry run against a copy of sk-run) writes the units and stops there: systemd
# only knows /etc/systemd/system.
if UNIT_DIR == Path("/etc/systemd/system"):
    if units_changed:
        subprocess.run(["systemctl", "daemon-reload"], check=True)                   # noqa: S603, S607
    enabled = subprocess.run(["systemctl", "is-active", "sk-serve-expire.timer"],    # noqa: S603, S607
                             capture_output=True, text=True).stdout.strip()
    if enabled != "active":
        subprocess.run(["systemctl", "enable", "--now", "sk-serve-expire.timer"],    # noqa: S603, S607
                       check=True)
        units_changed = True

if not changed and not units_changed:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

# ------------------------------------------------------------------ post-install assertions
live = TARGET.read_text(encoding="utf-8")
if subprocess.run(["bash", "-n", str(TARGET)]).returncode != 0:    # noqa: S603, S607
    sys.exit("post-install check failed: bash -n refuses the installed file")
for marker in ("remove_stack() {", 'SERVE_FOR=""', "SERVE_MAX_MINUTES=", "  expire)\n",
               '> "$STACKS/$name/.sk-expires"', '    remove_stack "$app"\n'):
    if marker not in live:
        sys.exit("post-install check failed: %r is not in %s" % (marker, TARGET))
if "cd \"$dir\" || deny \"cannot enter $dir\"\n    timeout 300 docker compose down" in live:
    sys.exit("post-install check failed: remove-app still carries its own copy of the removal")

# The installed script itself, run as the forced command, in a scratch STACKS: the refusals, and the
# sweep against one expired, one live, one unmanaged and one garbled stack. `docker`, `systemctl`,
# `python3` and `logger` are shadowed by stubs on PATH so nothing on this host is touched.
with tempfile.TemporaryDirectory() as box:
    stacks, bindir = os.path.join(box, "stacks"), os.path.join(box, "bin")
    os.makedirs(bindir)
    for stub in ("docker", "systemctl", "python3", "logger"):
        with open(os.path.join(bindir, stub), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 0\n")
        os.chmod(os.path.join(bindir, stub), 0o755)
    for name, managed, until in (("old-probe", True, "1"), ("new-probe", True, "9999999999"),
                                 ("foreign", False, "1"), ("garbled", True, "")):
        os.makedirs(os.path.join(stacks, name))
        if managed:
            open(os.path.join(stacks, name, ".sk-managed"), "w").close()
        with open(os.path.join(stacks, name, ".sk-expires"), "w", encoding="utf-8") as fh:
            fh.write(until + "\n" if until else "")
    copy = os.path.join(box, "sk-run")
    with open(copy, "w", encoding="utf-8") as fh:
        fh.write(live.replace("STACKS=/opt/stacks\n", "STACKS=%s\n" % stacks, 1)
                     .replace("/var/lock/sk-serve-expire.lock", os.path.join(box, "lock"), 1))
    env = dict(os.environ, PATH=bindir + ":" + os.environ.get("PATH", ""))

    def call(command):
        env["SSH_ORIGINAL_COMMAND"] = command
        return subprocess.run(["bash", copy], capture_output=True, text=True, env=env)  # noqa: S603, S607

    got = call("expire")
    left = sorted(os.listdir(stacks))
    if left != ["foreign", "new-probe"] or "swept: 2" not in got.stdout:
        sys.exit("post-install check failed: expire left %r (out: %s / err: %s)"
                 % (left, got.stdout.strip()[:300], got.stderr.strip()[:200]))
    for command, expect in (("tests kontrl --for=20m", "only for new-app"),
                            ("new-app x-probe static components/x --for=0m", "between 1 and"),
                            ("new-app x-probe static components/x --for=500m", "between 1 and"),
                            ("new-app x-probe static components/x --for=abc", "takes minutes"),
                            ("expire now", "takes no arguments")):
        got = call(command)
        if got.returncode != 2 or expect not in got.stderr:
            sys.exit("post-install check failed: %r -> rc %s, %r" % (command, got.returncode,
                                                                    got.stderr.strip()[:200]))

print("%s: installed into %s%s" % (SLUG, TARGET, "" if changed else " (sk-run already had it)"))
print("  new-app ... --for=<N>m writes .sk-expires; `expire` removes past-lifetime stacks; "
      "sk-serve-expire.timer runs it every minute")
