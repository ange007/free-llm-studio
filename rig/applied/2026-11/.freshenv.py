#!/usr/bin/env python3
"""Close findings 3, 5, 7 and 8 of `rig-repo-05-core-and-canvas.md`, and make the panel's own dispatch
route reachable on a fresh host.

Four passes (LXC 110, 111, 112, 113) each proved the canvas end of a fresh install and each one got
there by hand-fixing the same four things first. They are provisioning gaps, not host accidents, so they
are fixed where provisioning happens:

  bootstrap.sh                     /etc/rig.conf gains WORKSPACE_ROOT and APP_HOST_PROJECTS_ROOT - the
                                   two paths `agent-canvas/compose.yaml` substitutes into its own mount
                                   specs, and without which compose refuses outright with
                                   `invalid spec: :/workspace: empty section between colons` (finding 3)

  host-scripts/oh-provision        step 4:  `gen-image` installed executable rather than 0644
                                   step 4b: the three mount sources agent-canvas declares and nothing
                                            created - `no-git`, `rg`, `gen-image` - and the canvas
                                            state directory's owner, uid 10001 (findings 5 and 7)
                                   step 5c: `rig-stack-env`, which writes the stack .env files no
                                            mirror can carry (finding 3)
                                   step 5d: one project under the workspace when there is none at all,
                                            so `POST /api/dash/task` has something to dispatch against

  host-scripts/review-server       the gateway address read through /etc/rig.conf with the rig's own
                                   precedence instead of a literal, and the mirror path derived from
                                   PROJECTS_ROOT/KIT_DIR rather than stated twice (finding 8)

  systemd/review-server.service    the two per-rig literals dropped in favour of
                                   `EnvironmentFile=-/etc/rig.conf`, which is what put another rig's
                                   gateway onto 112 and 113 after /etc/rig.conf already held the right
                                   answer (finding 8, observed happening twice)

`rig-stack-env` itself is a new file, written directly rather than patched.

    python3 .freshenv.py            check the anchors, change nothing
    python3 .freshenv.py --apply    write, .bak-freshenv beside every file changed
"""
import ast
import os
import subprocess
import sys

SLUG = "freshenv"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")
SYSTEMD = os.path.join(ROOT, "devtools-stacks", "systemd")

APPLY = "--apply" in sys.argv[1:]


# ---------------------------------------------------------------- bootstrap.sh

BOOT_STANZA_ANCHOR = '''    SK_MCP_URL)
        echo "# The serverkit MCP endpoint \u2014 the tool set an agent reaches the application host through. It is"
'''

BOOT_STANZA_NEW = '''    WORKSPACE_ROOT)
        echo "# The directory agent-canvas mounts as /workspace \u2014 the one canonical name for the projects"
        echo "# inside every room, every skill and every project's own AGENTS.md. It is normally the projects"
        echo "# root itself, and it is separate from PROJECTS_ROOT only because the compose file substitutes"
        echo "# the two into different mounts and one of them may be another machine's path (see below)."
        echo "#"
        echo "# There is no default that can be guessed: with this variable unset, \\`docker compose\\` reads the"
        echo "# mount spec as \\`:/workspace\\` and refuses the whole stack with \\"empty section between colons\\"."
        echo "# That is finding 3 of rig-repo-05-core-and-canvas.md, hand-fixed on four fresh hosts."
        echo "WORKSPACE_ROOT=$RIG_WORKSPACE_ROOT" ;;
    APP_HOST_PROJECTS_ROOT)
        echo "# The path the projects have on the machine that serves them, when that is not this one."
        echo "# agent-canvas mounts it *at itself* (\\`\\${PROJECTS_ROOT}:\\${PROJECTS_ROOT}\\` in its compose file)"
        echo "# because a git worktree stores absolute paths: a tree created by the application host is only"
        echo "# readable here under an identical path. On this rig those two are /mnt/mega and"
        echo "# /opt/data/cloud/mega/Domains respectively."
        echo "#"
        echo "# The name is deliberately not PROJECTS_ROOT, although that is what reaches the container: this"
        echo "# file already has a PROJECTS_ROOT with a different meaning (where the projects are *here*), and"
        echo "# one name for two paths is how a mount ends up pointing at the wrong tree. On a single-host rig"
        echo "# there is only one path, so it defaults to WORKSPACE_ROOT and nothing has to be decided."
        echo "APP_HOST_PROJECTS_ROOT=$RIG_APP_HOST_PROJECTS_ROOT" ;;
'''

BOOT_VARS_ANCHOR = 'RIG_ROOT="${PROJECTS_ROOT:-$(dirname "$MIRROR_ROOT")}"\n'

BOOT_VARS_NEW = '''RIG_ROOT="${PROJECTS_ROOT:-$(dirname "$MIRROR_ROOT")}"
# The projects root is the workspace unless somebody says otherwise, and the application host's path is
# the workspace unless there is an application host. Both overridable by exporting the name before this
# run, like every other value here.
RIG_WORKSPACE_ROOT="${WORKSPACE_ROOT:-$RIG_ROOT}"
RIG_APP_HOST_PROJECTS_ROOT="${APP_HOST_PROJECTS_ROOT:-$RIG_WORKSPACE_ROOT}"
'''

BOOT_LOOP_OLD = ('for v in PROJECTS_ROOT KIT_DIR LITELLM_URL CANVAS_LANES SK_MCP_URL '
                 'WEBSEARCH_MCP_URL DEFAULT_LANG; do\n')
BOOT_LOOP_NEW = ('for v in PROJECTS_ROOT KIT_DIR WORKSPACE_ROOT APP_HOST_PROJECTS_ROOT LITELLM_URL '
                 'CANVAS_LANES SK_MCP_URL WEBSEARCH_MCP_URL DEFAULT_LANG; do\n')


# ---------------------------------------------------------------- oh-provision, step 4

PROV_MODES_OLD = '''  if [ -d "$STACKS_DIR/$name" ] && [ "$FORCE" != 1 ]; then
    echo "  [already here] $name — left alone (--force to overwrite)"
    continue
  fi
  act "$name" copy_dir "$MIRROR/$name" "$STACKS_DIR/$name"
done
'''

PROV_MODES_NEW = '''  if [ -d "$STACKS_DIR/$name" ] && [ "$FORCE" != 1 ]; then
    echo "  [already here] $name — left alone (--force to overwrite)"
  else
    act "$name" copy_dir "$MIRROR/$name" "$STACKS_DIR/$name"
  fi
  # Read bits are repaired whether the stack was copied now or was already here: every host
  # provisioned before this existed still carries the mirror's 0600, and `stack_modes` only ever
  # *adds* a read bit, so there is nothing for it to take away from a rig that is already right.
  [ "$APPLY" = 1 ] && [ -d "$STACKS_DIR/$name" ] && stack_modes "$STACKS_DIR/$name"
done
'''

PROV_ORDER_OLD = '''ORDER="agent-canvas"
for s in $KNOWN; do [ "$s" = agent-canvas ] || ORDER="$ORDER $s"; done
'''

PROV_ORDER_NEW = '''# The order is ours, and it is a dependency order rather than a preference. `proxy` and `searxng` own
# the two networks four other stacks declare `external:` - agent-canvas, oh-telegram and
# conversation-mcp sit on `proxy_default`, websearch-mcp on `searxng_default` - and compose refuses a
# stack whose external network is not there yet:
#     network proxy_default declared as external, but could not be found
# On a live rig those networks already exist, which is exactly why this has never been visible there.
# On a fresh host it took four of the eight stacks down on the *first* run and they came up only on
# the second - measured on a host provisioned tonight, and recorded as finding 6 of
# rig-repo-05-core-and-canvas.md a fortnight before that. agent-canvas still leads everything else,
# because it serves the API the bridge talks to.
ORDER=""
for s in proxy searxng agent-canvas; do
  case " $KNOWN " in *" $s "*) ORDER="$ORDER $s" ;; esac
done
for s in $KNOWN; do
  case " $ORDER " in *" $s "*) continue ;; esac
  ORDER="$ORDER $s"
done
'''

PROV_MODES_FN_ANCHOR = '''# `cp -a` of the contents, creating the target: what stacks-backup uses, and always present
copy_dir() {
  mkdir -p "$2" || return 1
  ( cd "$1" && tar cf - . ) | ( cd "$2" && tar xf - ) || return 1
}
'''

PROV_MODES_FN_NEW = '''# `cp -a` of the contents, creating the target: what stacks-backup uses, and always present
copy_dir() {
  mkdir -p "$2" || return 1
  ( cd "$1" && tar cf - . ) | ( cd "$2" && tar xf - ) || return 1
}

# The mirror arrives 0600 and owned by uid 1000 - that is what MEGA does to every file it syncs - and
# `copy_dir` preserves it, so a container that reads its own configuration as a non-root uid dies on a
# freshly provisioned host:
#     searx.exceptions.SearxSettingsException: [Errno 13] Permission denied: '/etc/searxng/settings.yml'
# Finding 4 of rig-repo-05-core-and-canvas.md, and it was still true on a host provisioned tonight.
#
# Only *read* is added, and only to what came out of the mirror: no write bit is granted, no execute
# bit is taken away, and key material is passed over by name - the `.env` files this rig generates are
# written later, at 0600, and must stay there. A directory has to be traversable or its contents are
# unreachable however readable they are, hence the two passes.
stack_modes() {
  find "$1" -type d -exec chmod a+rx {} + 2>/dev/null
  find "$1" -type f ! -name '.env' ! -name '.env.*' ! -name 'id_*' ! -name '*.key' ! -name '*.pem' \\
    -exec chmod a+r {} + 2>/dev/null
  return 0
}
'''

PROV_GENIMAGE_OLD = '''    oh-model-bench)     act "$base" install -m 0755 "$f" /usr/local/bin/"$base" ;;
'''

PROV_GENIMAGE_NEW = '''    oh-model-bench)     act "$base" install -m 0755 "$f" /usr/local/bin/"$base" ;;
    # agent-canvas bind-mounts this one straight onto /usr/local/bin/gen-image inside the container,
    # where 0644 is a file the agent cannot run. It is in the mirror 0755 and arrived here 0644 purely
    # because it fell through to the catch-all below.
    gen-image)          act "$base" install -m 0755 "$f" /root/canvas-workspace/"$base" ;;
'''

PROV_TIMERS_OLD = '''for t in shadow-snap shadow-mirror env-backup shared-map; do
  [ -f "/etc/systemd/system/$t.timer" ] && act "timer $t" systemctl enable --now "$t.timer"
done
'''

PROV_TIMERS_NEW = '''for t in shadow-snap shadow-mirror env-backup shared-map; do
  [ -f "/etc/systemd/system/$t.timer" ] && act "timer $t" systemctl enable --now "$t.timer"
done

# The panel is a service rather than a timer, and until now nothing started it. On a freshly
# provisioned host `systemctl is-enabled review-server` answered `disabled` and `/dash` answered
# nothing at all - which is the plainest reason four fresh-install passes proved the canvas end of the
# dispatch path (`POST /api/conversations` with review-server's own body) and never the panel's own
# `POST /api/dash/task`. Measured on a host provisioned tonight, before this line existed.
#
# `restart` rather than `start`, because this step has just reinstalled the file the unit runs and
# rewritten /etc/rig.conf above it: a panel left running on the previous copy is a provision that did
# not take effect.
if [ -f /etc/systemd/system/review-server.service ]; then
  act "review-server enabled" systemctl enable review-server.service
  act "review-server (re)started" systemctl restart review-server.service
fi
'''

PROV_STEP5_ANCHOR = 'step "5. systemd"\n'

PROV_STEP4B = '''step "4b. the mount sources agent-canvas declares and nothing has ever created"
# `agent-canvas/compose.yaml` binds three host paths that no installer makes. Docker's answer to a
# missing bind source is to invent it as an empty *directory*, so on a fresh host the container gets a
# directory wherever it expected a file: `/usr/local/bin/rg` and `/usr/local/bin/gen-image` become
# unrunnable, and `/workspace/.git` - whose entire job is to stop `git` walking up out of a
# conversation's working directory and answering about the projects root instead of the project - stops
# doing it. Finding 5 of rig-repo-05-core-and-canvas.md, fixed by hand on 110, 111, 112 and 113.
act "/root/oh-workspace/no-git (the empty .git over the workspace root)" \\
  mkdir -p /root/oh-workspace/no-git

# `rg` is 6.6 MB of compiled binary. It is deliberately not in the mirror - `stacks-backup` collects
# text, and a vendored executable is a thing to keep patched for ever - so it comes from the
# distribution instead. Copied rather than linked: the bind mount is resolved on the host, and a symlink
# into /usr/bin would dangle inside the container.
if [ -s /root/canvas-workspace/rg ]; then
  echo "  [ok] rg is already in /root/canvas-workspace"
elif command -v rg >/dev/null 2>&1; then
  act "rg from $(command -v rg)" install -m 0755 "$(command -v rg)" /root/canvas-workspace/rg
elif [ "$APPLY" = 1 ]; then
  echo "  installing ripgrep (the canvas mounts it into every room as /usr/local/bin/rg)"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ripgrep >/dev/null 2>&1
  if command -v rg >/dev/null 2>&1; then
    act "rg from $(command -v rg)" install -m 0755 "$(command -v rg)" /root/canvas-workspace/rg
  else
    # Better a shim that says what is wrong than a directory the container cannot execute: the mount
    # still resolves, the stack still starts, and the one tool that is missing reports its own absence.
    echo "  [!!] ripgrep could not be installed - writing a shim that says so rather than leaving"
    echo "       docker to invent a directory at the mount point"
    printf '#!/bin/sh\\necho "rg is not installed on the canvas host" >&2\\nexit 127\\n' \\
      > /root/canvas-workspace/rg && chmod 0755 /root/canvas-workspace/rg
  fi
else
  echo "  [would do] install ripgrep and copy it to /root/canvas-workspace/rg"
fi

# `OH_CONVERSATION_WORKTREE_ROOT=/workspace/.worktrees` comes out of the same compose file, and the
# canvas creates one tree per conversation under it - as uid 10001, into a projects root that root
# owns. On a fresh host the directory is not there and cannot be made, so the create dies with
#     PermissionError: [Errno 13] Permission denied: '/workspace/.worktrees'
# and the panel reports a bare `HTTP Error 500` with nothing to go on. Measured on a host provisioned
# tonight, after the gitconfig above had already fixed the *previous* reason the same call failed.
#
# The live rig only gets away with this because its projects root is an NFS export at mode 757 - the
# application host's choice, not this rig's. One directory owned by the canvas is the same permission
# without opening the whole tree, so that is what is made here. If the chown cannot be done (an NFS
# root_squash will refuse it), the fallback is to make that one directory writable and say so, rather
# than to leave a host where no room can be created.
WT_BASE="${WORKSPACE_ROOT:-$PROJECTS_ROOT}"
WT_ROOT="$WT_BASE/.worktrees"
wt_ok=0
if [ -d "$WT_ROOT" ]; then
  wt_mode=$(stat -c %a "$WT_ROOT" 2>/dev/null)
  [ "$(stat -c %u "$WT_ROOT" 2>/dev/null)" = "10001" ] && wt_ok=1
  case "${wt_mode#"${wt_mode%?}"}" in 2|3|6|7) wt_ok=1 ;; esac
fi
if [ ! -d "$WT_BASE" ]; then
  echo "  skipped: no workspace at $WT_BASE (WORKSPACE_ROOT in /etc/rig.conf)"
elif [ "$wt_ok" = 1 ]; then
  echo "  [ok] $WT_ROOT is already the canvas's to write in"
else
  act "$WT_ROOT, where the canvas puts one git tree per room" bash -c '
    set -eu
    wt=$1
    mkdir -p "$wt"
    if chown 10001:10001 "$wt" 2>/dev/null; then
      chmod 0755 "$wt"
    else
      echo "      chown refused (an NFS export, most likely) - making it writable instead"
      chmod 0777 "$wt"
    fi
  ' _ "$WT_ROOT"
fi

# The identity and the safe.directory list every git call inside a room depends on. This file is read
# through GIT_CONFIG_GLOBAL (agent-canvas/compose.yaml:32) and it is the same shape of gap the LLM
# profiles and the MCP servers were: the live rig's copy was made by hand on 2026-08-22 and exists in
# no repository, no mirror and no installer. Without it, a room dispatched by the panel gets
#     fatal: detected dubious ownership in repository at '/workspace/<project>'
#     error: could not lock config file /workspace/<project>/.git/config: Permission denied
# and the canvas silently falls back to no worktree and no branch - measured on a host provisioned
# tonight, where the create returned 200 and the room then could not read its own project's git.
#
# The paths are derived rather than stated: /workspace and /projects are fixed by agent-canvas's own
# compose file, and the third is APP_HOST_PROJECTS_ROOT, which a worktree needs under an identical
# absolute path on both sides. Written only when absent, like every other answer here: the live rig's
# file carries comments worth keeping and is not something to rewrite from a template.
CANVAS_GITCONFIG=/root/.openhands-canvas/gitconfig
if [ -s "$CANVAS_GITCONFIG" ]; then
  echo "  [ok] the canvas already has a gitconfig - left alone"
else
  act "gitconfig for the canvas (identity + safe.directory)" bash -c '
    set -eu
    out=$1
    app_root=${2:-}
    {
      echo "# An identity for every git write inside a room - not only for a commit: a write to the"
      echo "# reflog needs one too, and a merge without it dies with \\"unable to auto-detect email"
      echo "# address\\". Written by oh-provision because nothing else ever did, and the live rig only"
      echo "# had one because somebody made it by hand."
      echo "[user]"
      echo "	name = agent"
      echo "	email = agent@local"
      echo "# Read through GIT_CONFIG_GLOBAL (agent-canvas/compose.yaml). The projects are mounted from"
      echo "# the host and belong to another uid, so without this git refuses them outright:"
      echo "#   fatal: detected dubious ownership in repository at /workspace/NAME"
      echo "[safe]"
      echo "	directory = /workspace"
      echo "	directory = /workspace/*"
      echo "	directory = /projects"
      echo "	directory = /projects/*"
    } > "$out"
    if [ -n "$app_root" ] && [ "$app_root" != "/workspace" ]; then
      {
        echo "	# Task trees: the same absolute path the application host has, because a git worktree"
        echo "	# stores absolute paths and would otherwise be unreadable from one of the two sides."
        echo "	directory = $app_root"
        echo "	directory = $app_root/*"
        echo "	directory = $app_root/.worktrees/*"
        echo "	directory = $app_root/.worktrees/*/*"
      } >> "$out"
    fi
    printf "[core]\\n\\tpager = cat\\n" >> "$out"
    chmod 0644 "$out"
  ' _ "$CANVAS_GITCONFIG" "${APP_HOST_PROJECTS_ROOT:-}"
fi

# The canvas image runs as uid 10001 (`openhands`); this directory is created by root, three steps up,
# and step 4 refills `skills` and `hooks` from the mirror on *every* run - with the mirror's own 0600
# uid-1000 modes. On a fresh host the first thing the container does with the state directory is fail
# to open its own database:
#     sqlite3.OperationalError: unable to open database file
#     RuntimeError: SQLite migration failed. Database may be inconsistent
#     Application startup failed. Exiting.
# and on a re-provision it is the skills instead:
#     Failed to load user skills from /home/openhands/.openhands/skills: [Errno 13] Permission denied
# Finding 7, hand-fixed on every fresh host so far. The live rig's directory is `700 10001:10001`.
#
# The two subtrees step 4 rewrites are chowned every time, because they are root-owned again every
# time; the whole tree is walked only when the top directory itself is wrong, so a rig with thousands
# of stored conversations does not walk all of them on every provision.
for owned in skills hooks; do
  [ -d "/root/.openhands-canvas/$owned" ] || continue
  act "chown -R 10001:10001 .openhands-canvas/$owned (step 4 rewrites it as root each run)" \\
    chown -R 10001:10001 "/root/.openhands-canvas/$owned"
done
act "chown gitconfig" bash -c '[ -f "$1" ] && chown 10001:10001 "$1"; true' _ "$CANVAS_GITCONFIG"
if [ "$(stat -c %u /root/.openhands-canvas 2>/dev/null)" = "10001" ]; then
  echo "  [ok] /root/.openhands-canvas itself is already uid 10001"
else
  act "chown -R 10001:10001 /root/.openhands-canvas (the image runs as uid 10001)" \\
    chown -R 10001:10001 /root/.openhands-canvas
  act "chmod 700 /root/.openhands-canvas" chmod 700 /root/.openhands-canvas
fi

'''

PROV_STEP6_ANCHOR = 'step "6. bring the stacks up"\n'

PROV_STEP5CD = '''step "5c. the stack .env files, which no mirror can carry"
# `stacks-backup` refuses `.env` by name on purpose - "key material never leaves the host it belongs
# to" - so the mirror holds zero of them, and five of eight stacks refused to start on every fresh host
# so far: agent-canvas because `${WORKSPACE_ROOT}:/workspace` with nothing to substitute is
# `invalid spec: :/workspace`, oh-telegram and conversation-mcp because `env_file:` names a file that
# is not there, and serverkit-mcp because its four SERVERKIT_* are empty. The answer is not to carry
# them: it is to write them here, from /etc/rig.conf and from this host. Finding 3.
#
# It runs after 5b and before 6: 5b is what puts LOCAL_BACKEND_API_KEY in the canvas's own .env, which
# this step mirrors into the bridge's, and 6 is the first thing that reads any of it.
if [ "$APPLY" = 1 ]; then
  act "rig-stack-env" /usr/local/bin/rig-stack-env --apply
elif [ -x /usr/local/bin/rig-stack-env ]; then
  # A dry run of a step whose whole output is "what would be written" is worth actually running: it
  # writes nothing without --apply, and it is the one place an operator can see which secrets this
  # host still owes before any container tries to start on them.
  /usr/local/bin/rig-stack-env
else
  echo "  [would do] rig-stack-env (it is not in /usr/local/bin yet - step 2 puts it there)"
fi

step "5d. one project under the workspace, so the panel's own dispatch route has a subject"
# `POST /api/dash/task` - the button on /dash - needs three things at once, and a fresh host has none:
# a directory under the projects root holding `docs/TASKS/<id>.md`, an unticked `- [ ]` box in that
# file, and a git repository with at least one commit to cut a worktree from (`review-server`'s own
# `dash_tasks` and `repo_can_branch`). That is why four fresh-install passes proved the canvas end of
# the path - `POST /api/conversations` with review-server's own body - and never the panel's own route.
#
# So one project is made, and only where there is genuinely nothing else: if any directory under the
# workspace already carries `docs/TASKS`, this rig has real projects and none of this is our business.
# That makes the step self-limiting on a live rig and a no-op on the second run of a fresh one. It is
# also the smallest thing `oh-verify-infra` could ever dispatch against, which is the point.
SMOKE_ROOT="${WORKSPACE_ROOT:-$PROJECTS_ROOT}"
smoke_found=$(ls -d "$SMOKE_ROOT"/*/docs/TASKS "$SMOKE_ROOT"/*/*/docs/TASKS 2>/dev/null | head -1)
if [ ! -d "$SMOKE_ROOT" ]; then
  echo "  skipped: no workspace at $SMOKE_ROOT (WORKSPACE_ROOT in /etc/rig.conf)"
elif [ -n "$smoke_found" ]; then
  smoke_have=${smoke_found%/docs/TASKS}
  echo "  [ok] the workspace already holds a project with tasks (${smoke_have#$SMOKE_ROOT/}) - nothing added"
elif [ -d "$SMOKE_ROOT/rig-smoke/.git" ]; then
  echo "  [ok] rig-smoke is already here"
else
  act "rig-smoke: a one-commit project with one open task" bash -c '
    set -eu
    root=$1
    dir=$root/rig-smoke
    mkdir -p "$dir/docs/TASKS"
    cat > "$dir/README.md" <<"EOM"
# rig-smoke

The smallest thing this rig can dispatch a room against: one git repository, one open task file.
`oh-provision` made it because the workspace was empty, and a panel with no project can neither be
demonstrated nor tested. Delete it once real projects live here - nothing depends on it.
EOM
    cat > "$dir/docs/TASKS/rig-smoke-01-say-hello.md" <<"EOM"
---
id: rig-smoke-01-say-hello
project: rig-smoke
source: oh-provision
severity: minor
evidence:
  - "created by `oh-provision` step 5d on a host whose workspace held no project at all"
acceptance: "the box below is ticked by a room dispatched from the panel, and the room says which
  model answered it"
---

# Does a room dispatched from this panel reach this file?

Everything between the button on `/dash` and a room writing to disk is exercised by this one task and
nothing else is: the panel finds the file, refuses to dispatch it twice, cuts a worktree from this
repository, mints the room its own gateway key, and the room writes its answer back here.

- [ ] tick this box and write one line below saying which model answered.
EOM
    cd "$dir"
    [ -d .git ] || git init -q -b main
    git config user.email "oh-provision@rig.local"
    git config user.name "oh-provision"
    git add -A
    # A repository with no commit has no HEAD, and `git worktree add -b ... HEAD` fails with a bare
    # 500 at the canvas. The commit is the point of this step, not a tidiness.
    git diff --cached --quiet || git commit -q -m "rig-smoke: one project, one open task"
    # And it has to belong to the uid the canvas runs as, or the room gets the project read-only:
    #   error: could not lock config file /workspace/rig-smoke/.git/config: Permission denied
    # measured on a host where this was created by root. A real project keeps whatever owner the
    # projects root gives it - this one is ours to make correct.
    chown -R 10001:10001 "$dir"
  ' _ "$SMOKE_ROOT"
fi

'''


# ---------------------------------------------------------------- review-server

REVIEW_OLD = '''CANVAS = os.environ.get("CANVAS_URL", "http://localhost:8000")
LITELLM = os.environ.get("LITELLM_URL", "http://192.168.1.162:4000")
# The gateway key lives with the bridge's other secrets; there is no second copy to keep in step.
KEY_FILE = os.environ.get("LITELLM_KEY_FILE", "/opt/stacks/oh-telegram/.env")
MIRROR = os.environ.get("LITELLM_MIRROR", "/mnt/mega/free-llm/devtools-stacks/litellm")
'''

REVIEW_NEW = '''sys.path.insert(0, "/usr/local/lib")
try:
    import rigconf                     # /etc/rig.conf: what differs between rigs
except ImportError:
    # `oh-provision` step 2 puts `rigconf.py` in /usr/local/lib and `bootstrap.sh` step 1 puts it in
    # /usr/local/bin, so on a half-installed host the module can be missing while the file it reads is
    # already correct. Same precedence, read directly, rather than falling through to a literal.
    class rigconf:                     # noqa: N801
        @staticmethod
        def get(name, fallback=""):
            if os.environ.get(name):
                return os.environ[name]
            try:
                for line in io.open("/etc/rig.conf", encoding="utf-8", errors="replace"):
                    line = line.split("#", 1)[0].strip()
                    if line.startswith(name + "=") or line.startswith("export " + name + "="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
            except OSError:
                pass
            return fallback

CANVAS = os.environ.get("CANVAS_URL", "http://localhost:8000")
# Through /etc/rig.conf, not as a literal, and not only through the environment. `review-server.service`
# used to carry `Environment=LITELLM_URL=http://192.168.1.162:4000`, which `oh-provision` restores onto
# every host it provisions - so 112 and 113 were both given this rig's gateway *after* their own
# /etc/rig.conf already held the right answer, and neither said a word about it. That is finding 8 of
# rig-repo-05-core-and-canvas.md, watched happening twice. The unit no longer states it; this reads it
# from the one file that is allowed to know.
LITELLM = rigconf.get("LITELLM_URL", "http://127.0.0.1:4000")
# The gateway key lives with the bridge's other secrets; there is no second copy to keep in step.
KEY_FILE = os.environ.get("LITELLM_KEY_FILE", "/opt/stacks/oh-telegram/.env")
# Derived rather than stated: it is the gateway's own directory inside this rig's kit, and both halves
# of that path are already in /etc/rig.conf. The unit used to carry the whole thing as a literal too.
MIRROR = os.environ.get("LITELLM_MIRROR", "") or os.path.join(
    rigconf.get("PROJECTS_ROOT", "/mnt/mega"), rigconf.get("KIT_DIR", "free-llm"),
    "devtools-stacks", "litellm")
'''


# ---------------------------------------------------------------- review-server.service

UNIT_OLD = '''Environment=REVIEW_PORT=8099
Environment=PROJECTS_ROOT=/mnt/mega
Environment=CANVAS_URL=http://localhost:8000
Environment=LITELLM_URL=http://192.168.1.162:4000
Environment=LITELLM_MIRROR=/mnt/mega/free-llm/devtools-stacks/litellm
'''

UNIT_NEW = '''Environment=REVIEW_PORT=8099
Environment=CANVAS_URL=http://localhost:8000
# Everything that differs between rigs comes from the one file that exists to hold it. This unit is
# restored onto every host `oh-provision` touches, and it used to carry
# `LITELLM_URL=http://192.168.1.162:4000` and `PROJECTS_ROOT=/mnt/mega` as literals - so a freshly
# provisioned rig read *another* rig's gateway, silently, with its own correct answer already written
# in /etc/rig.conf a step earlier. Watched happen on LXC 112 and again on 113.
#
# The leading `-` means a host without the file still starts: review-server falls back to the same
# defaults through `rigconf`, which reads this file itself when systemd has not.
EnvironmentFile=-/etc/rig.conf
'''


# (path, edits, guard). The guard is text that exists only *after* the file has been patched: three of
# these edits are insertions that leave their anchor intact, so without one a second run would apply
# them twice. `.llmprofiles.py` learned that the hard way and this file starts from its conclusion.
EDITS = [
    (os.path.join(ROOT, "bootstrap.sh"),
     [(BOOT_STANZA_ANCHOR, BOOT_STANZA_NEW + BOOT_STANZA_ANCHOR),
      (BOOT_VARS_ANCHOR, BOOT_VARS_NEW),
      (BOOT_LOOP_OLD, BOOT_LOOP_NEW)],
     "RIG_WORKSPACE_ROOT"),
    (os.path.join(HS, "oh-provision"),
     [(PROV_ORDER_OLD, PROV_ORDER_NEW),
      (PROV_MODES_FN_ANCHOR, PROV_MODES_FN_NEW),
      (PROV_MODES_OLD, PROV_MODES_NEW),
      (PROV_GENIMAGE_OLD, PROV_GENIMAGE_NEW),
      (PROV_TIMERS_OLD, PROV_TIMERS_NEW),
      (PROV_STEP5_ANCHOR, PROV_STEP4B + PROV_STEP5_ANCHOR),
      (PROV_STEP6_ANCHOR, PROV_STEP5CD + PROV_STEP6_ANCHOR)],
     'step "4b. the mount sources'),
    (os.path.join(HS, "review-server"), [(REVIEW_OLD, REVIEW_NEW)], 'rigconf.get("LITELLM_URL"'),
    (os.path.join(SYSTEMD, "review-server.service"), [(UNIT_OLD, UNIT_NEW)], "EnvironmentFile="),
]


def check_syntax(path, text):
    """Refuse to install something that cannot parse: python through ast, shell through `bash -n`.

    Which is which comes from the shebang rather than the name - every host script here is
    extensionless. A systemd unit is neither and is only checked for being non-empty.
    """
    first = text.splitlines()[0] if text.splitlines() else ""
    if path.endswith(".py") or (first.startswith("#!") and "python" in first):
        ast.parse(text)
        return "ast.parse ok"
    if first.startswith("#!") and ("bash" in first or "sh" in first):
        done = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if done.returncode:
            raise SyntaxError("bash -n: " + done.stdout.decode()[:400])
        return "bash -n ok"
    if "[Service]" in text and "ExecStart=" in text:
        return "unit keeps [Service]/ExecStart"
    raise SyntaxError("no way to check %s" % os.path.basename(path))


def write(path, text):
    tmp = path + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def main():
    rc = 0
    for path, pairs, guard in EDITS:
        name = os.path.relpath(path, ROOT)
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                before = fh.read()
        except OSError as error:
            print("  [!!] %s: %s" % (name, error))
            rc = 1
            continue
        if guard in before:
            print("  %s: already patched (%r present) \u2014 skipped" % (name, guard))
            continue
        text = before
        for old, new in pairs:
            found = text.count(old)
            if found != 1:
                print("  [!!] %s: anchor appears %d times, expected 1:\n        %s"
                      % (name, found, old.splitlines()[0][:100]))
                rc = 1
                text = None
                break
            at = text.index(old)
            print("  %s: line %d, %d -> %d lines"
                  % (name, text[:at].count("\n") + 1, old.count("\n"), new.count("\n")))
            text = text.replace(old, new, 1)
        if text is None or text == before:
            continue
        try:
            print("       %s" % check_syntax(path, text))
        except (SyntaxError, OSError) as error:
            print("  [!!] %s: %s" % (name, str(error)[:300]))
            rc = 1
            continue
        if not APPLY:
            print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
            continue
        bak = path + ".bak-" + SLUG
        if not os.path.exists(bak):
            write(bak, before)
        write(path, text)
        print("       [ -> ] written, %s kept" % os.path.basename(bak))
    return rc


if __name__ == "__main__":
    sys.exit(main())
