# shellcheck shell=bash
# sk-run-stacks.sh - preview trees, stack removal and demo following for sk-run (sourced by it, never run alone).
# Functions and constants only; they read sk-run's globals ($STACKS, $PROJECTS, $WT_ROOT, $MAX_SECONDS, ...) at call time.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-stacks.sh.

# --- a preview of a branch head, for a room whose own tree is gone (rig 2026-10-18: 24bb6d41's preview was refused for good,
# "worktree id matches 0 trees", and auto-merge needs "the demo builds at this head"). `preview <project> <40-hex sha>` checks the
# commit out into a disposable detached worktree .worktrees/pv-<sha12>/<leaf>, serves that, and removes it with the stack.
PV_TREE_MARK=".sk-preview-tree"
# preview_branch_tree <canonical project dir> <sha>: prints the disposable tree's path, or says why not (returns 1).
preview_branch_tree() {
  local canon="$1" sha="$2" leaf dir
  case "$sha" in *[!0-9a-f]*|"") return 1 ;; esac
  [ ${#sha} -eq 40 ] || return 1
  git -c safe.directory='*' -C "$canon" cat-file -e "${sha}^{commit}" 2>/dev/null || { echo "no commit $sha in $canon" >&2; return 1; }
  leaf="$(basename "$canon")"
  dir="$WT_ROOT/pv-${sha:0:12}/$leaf"
  if [ ! -d "$dir" ]; then
    mkdir -p "$WT_ROOT/pv-${sha:0:12}" || return 1
    git -c safe.directory='*' -C "$canon" worktree add --detach --force "$dir" "$sha" >/dev/null 2>&1 ||
      { rm -rf "$WT_ROOT/pv-${sha:0:12}"; echo "cannot check $sha out of $canon" >&2; return 1; }
  fi
  printf '%s\n' "$dir"
}
# preview_branch_sha <canonical dir> <branch name>: the head of a local branch of the project, so `preview <project> <branch>` serves any
# branch (a spike, an operator's fix branch) as a disposable tree, not only a room's. Prints the sha, or fails for a name git would not
# take as a branch or that names none. 2026-11-07: with no way to preview a branch by name, an agent replaced pie-js-demo (the demo that
# follows the base) with a stack serving its spike tree, and the owner looked at the spike for a day.
preview_branch_sha() {
  local canon="$1" name="$2"
  case "$name" in ""|-*|*..*) return 1 ;; esac
  git -c safe.directory='*' -C "$canon" check-ref-format --branch "$name" >/dev/null 2>&1 || return 1
  git -c safe.directory='*' -C "$canon" rev-parse --verify --quiet "refs/heads/$name^{commit}" 2>/dev/null
}
# preview_tree_remove <tree dir>: only a disposable tree of this scheme (.worktrees/pv-<12 hex>/<leaf>) is ever removed.
preview_tree_remove() {
  local dir="$1" top
  top="$(dirname "$dir")"
  case "$top" in "$WT_ROOT"/pv-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) : ;; *) return 0 ;; esac
  [ -d "$dir" ] || { rm -rf "$top"; return 0; }
  git -c safe.directory='*' -C "$dir" worktree remove --force "$dir" >/dev/null 2>&1 || true
  rm -rf "$top"
  echo "preview tree $top removed"
}
# preview_trees_sweep: a disposable tree no live stack names (a build that was denied half-way) and older than ten minutes goes.
preview_trees_sweep() {
  local top dir stack named
  for top in "$WT_ROOT"/pv-*; do
    [ -d "$top" ] || continue
    [ -n "$(find "$top" -maxdepth 0 -mmin +10 2>/dev/null)" ] || continue
    named=""
    for stack in "$STACKS"/*/"$PV_TREE_MARK"; do
      [ -f "$stack" ] || continue
      case "$(cat "$stack" 2>/dev/null)" in "$top"/*) named=1; break ;; esac
    done
    [ -z "$named" ] || continue
    for dir in "$top"/*; do [ -d "$dir" ] && preview_tree_remove "$dir"; done
    rm -rf "$top"
  done
}

# Everything a stack created by `new-app` brought with it goes with it: the containers, the Traefik
# route, the mDNS publisher and the directory. One implementation, for `remove-app` and for the
# `expire` sweep both, so the two cannot disagree on what "removed" means. The project directory the
# stack served is never touched. Sets rc to compose's exit status.
remove_stack() {
  local target="$1" where="$STACKS/$1"
  rc=0
  if [ -f "$where/.sk-demo" ]; then
    # A compose demo built its own image and may own volumes: they are the stack's, so they go with it.
    ( cd "$where" && timeout 300 docker compose down --rmi local -v 2>&1 )
    rc=$?
  elif [ -f "$where/docker-compose.yml" ]; then
    ( cd "$where" && timeout 300 docker compose down 2>&1 )
    rc=$?
  fi
  # `compose down` reads the stack's file, and a compose demo's file includes one from the room's tree: once that tree
  # is gone (room deleted, worktree swept) down fails, the directory below is removed all the same, and the containers
  # and the network outlive the stack - measured 2026-10-11, four preview containers up for 2-7 days with no stack
  # directory, and docker out of address pools. Whatever compose labelled with this project goes, by label.
  local left
  left="$(docker ps -aq --filter "label=com.docker.compose.project=$target" 2>/dev/null)"
  if [ -n "$left" ]; then
    echo "compose down left containers of $target behind; removing them by label"
    docker rm -f $left 2>&1
  fi
  left="$(docker network ls -q --filter "label=com.docker.compose.project=$target" 2>/dev/null)"
  [ -n "$left" ] && docker network rm $left 2>&1
  if [ -f "$where/.sk-demo" ]; then
    left="$(docker volume ls -q --filter "label=com.docker.compose.project=$target" 2>/dev/null)"
    [ -n "$left" ] && docker volume rm $left 2>&1
    # `--rmi local` above goes with a failed `compose down`, and the image the demo built stayed: about 40 room previews' images
    # filled VM 105's root to 96% (2026-10-22). Compose labels the images it builds with the project, so they go by label too.
    left="$(docker images -q --filter "label=com.docker.compose.project=$target" 2>/dev/null | sort -u)"
    [ -n "$left" ] && docker rmi -f $left 2>&1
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
  # `compose down` above needed the tree (a compose demo's file includes one from it): only now does a disposable preview tree go.
  [ -f "$where/$PV_TREE_MARK" ] && preview_tree_remove "$(cat "$where/$PV_TREE_MARK" 2>/dev/null)"
  rm -rf "$where"
  echo "stack removed; project directory left untouched"
}

# A project's demo follows its base branch. The stack is built from the project's main tree, which sits on
# the base branch, so "the head the demo was built from" is that tree's HEAD, recorded in
# $STACKS/<stack>/.sk-built-head when a build succeeds (new-app, up, rebuild-demo, follow-demos). Measured
# 2026-10-11: pie-js-demo was 10 h old after 8 merges, because nothing rebuilt a demo but a person's `up`.
# Only a stack sk-demo manages for a project's own tree is ever followed: named <project>-demo, a compose
# demo (.sk-demo), no lifetime (.sk-expires: a preview), its project directory not a room's tree. kontrl and
# vicus are app stacks without .sk-demo and are never reached.
DEMO_FOLLOW_MIN="${DEMO_FOLLOW_MIN:-10}"

demo_base_head() { git -c safe.directory='*' -C "$1" rev-parse HEAD 2>/dev/null; }

# A demo is built from what is COMMITTED at the base head, never from the main tree's working files.
# Measured 2026-10-12: pie-js-demo failed to build for hours (`npm ci`: "Missing: @pie-js/plugin-image from lock
# file") because the main tree held a stale, git-ignored package-lock.json that the build's `COPY . .` took in;
# the clean-checkout test slots never saw it. `git archive <head>` holds no untracked or ignored file, so a lock
# that is committed is used (`npm ci`) and one that is not is simply absent (the build's `npm install`).
# The archive is extracted to $STACKS/<stack>/context and `sk-demo.py render` is told (SK_DEMO_CONTEXT) to make
# that directory the compose project directory: the file's own `context: .` and every relative path in it then
# point at the clean copy, with no edit to the project's file and no second Dockerfile to keep in step. The
# directory stays after the build: compose reads the same project directory for ps/down/restart.
# Usage: demo_make_context <stack> <project dir> <head>. Prints why and returns 1 when it cannot.
demo_make_context() {
  local d="$STACKS/$1" tmp="$STACKS/$1/context.new" err
  rm -rf "$tmp"; mkdir -p "$tmp" || return 1
  err="$( { git -c safe.directory='*' -C "$2" archive "$3" | tar -x -C "$tmp"; } 2>&1 )" ||
    { echo "cannot export $3 of $2 as the build context: $(echo "$err" | tail -n 2)"; rm -rf "$tmp"; return 1; }
  rm -rf "$d/context"; mv "$tmp" "$d/context"
}

# ONE notice when a demo build fails, through rig-notify (which also folds a repeat of the same subject).
# The head is kept in .sk-notified-head, so a retry that fails again for the same head says nothing more.
# The reason is the last lines of the build output, which demo_rebuild keeps in .sk-last-build.log. Never fails.
demo_notify_failed() {
  local d="$STACKS/$1" why notify="${RIG_NOTIFY:-/usr/local/bin/rig-notify}"
  [ "$(cat "$d/.sk-notified-head" 2>/dev/null)" = "$2" ] && return 0
  [ -f "$notify" ] || return 0
  why="$(tail -n 6 "$d/.sk-last-build.log" 2>/dev/null | cut -c1-200)"
  python3 "$notify" --quiet --source sk-run --category infra --kind "demo-build-failed:$1:${2:0:12}" \
    "The demo $1 did not build for head ${2:0:12} (exit $3); the running demo is the last good build, not this head. Last lines:
$why" >/dev/null 2>&1 || true
  echo "$2" > "$d/.sk-notified-head"
}

# Prints the project directory of a followable demo stack; fails for anything else.
demo_followable() {
  local d="$STACKS/$1" proj
  case "$1" in *-demo) : ;; *) return 1 ;; esac
  [ -f "$d/.sk-demo" ] && [ ! -f "$d/.sk-expires" ] || return 1
  proj="$(sed -n 2p "$d/.sk-demo")"
  case "$proj" in ""|"$PROJECTS"/.worktrees/*) return 1 ;; esac
  [ -d "$proj" ] || return 1
  echo "$proj"
}

# Render again from the project's file and rebuild in place: `compose up -d --build` builds the new image
# first and only then replaces the container, so the old one keeps serving while the build runs, and a
# failed build leaves it as it was. Returns 3 when the project's file no longer passes, else compose's
# status. The caller holds heavy_guard. The head is read before the build, so a merge that lands during it
# is seen as newer next time.
demo_rebuild() {
  local d="$STACKS/$1" file proj port head rc blog
  file="$(sed -n 1p "$d/.sk-demo")"; proj="$(sed -n 2p "$d/.sk-demo")"; port="$(cat "$d/.sk-port" 2>/dev/null)"
  head="$(demo_base_head "$proj")"
  blog="$d/.sk-last-build.log"; : > "$blog"
  if [ -z "$head" ] || ! demo_make_context "$1" "$proj" "$head" >>"$blog" 2>&1 ||
     ! SK_DEMO_CONTEXT="$d/context" python3 /usr/local/lib/sk-demo.py render "$1" "$proj" "$port" "$(dirname "$file")" >>"$blog" 2>&1; then
    cat "$blog"
    echo "the running demo is left as it was"
    return 3
  fi
  log "app=$1 verb=demo-rebuild head=${head:0:12}"
  ( cd "$d" && timeout "$MAX_SECONDS" sh -c 'docker compose up -d --build 2>&1 || { rc=$?; echo "the build or the start failed: the containers of the last good build are still what is served"; exit $rc; }
    # a-demo-named-app-hijacks-the-live-apps-nginx: the same reconnect new-app does - see there.
    web_svc=app; [ -f .sk-serve-service ] && web_svc="$(cat .sk-serve-service)"
    web_cid="$(docker compose ps -q "$web_svc" 2>/dev/null)"
    [ -n "$web_cid" ] && docker network connect proxy "$web_cid" 2>/dev/null
    true' ) >"$blog" 2>&1
  rc=$?
  cat "$blog"
  [ "$rc" -eq 0 ] && [ -n "$head" ] && echo "$head" > "$d/.sk-built-head"
  return "$rc"
}

# One stack: rebuild when the base head differs from the built head. Three checks keep the timer cheap: same
# head, a build that already failed for this head, at most one build per DEMO_FOLLOW_MIN minutes. $2=retry
# (a person's `rebuild-demo`) skips the last two - the person asked, even for a head that failed - and
# $2=force skips all three. A failed build is told ONCE per head (demo_notify_failed).
# Prints one line; returns the build's status (0 when nothing was due).
demo_follow_one() {
  local d="$STACKS/$1" proj head built failed now at rc
  proj="$(demo_followable "$1")" || { echo "skip=$1 why=not-a-project-demo-stack"; return 0; }
  head="$(demo_base_head "$proj")"
  [ -n "$head" ] || { echo "skip=$1 why=no-git-head-in-$proj"; return 0; }
  built="$(cat "$d/.sk-built-head" 2>/dev/null)"
  if [ "${2:-}" != force ]; then
    [ "$head" = "$built" ] && { echo "current=$1 head=${head:0:12}"; return 0; }
  fi
  if [ -z "${2:-}" ]; then
    failed="$(cat "$d/.sk-follow-failed" 2>/dev/null)"
    [ "$head" = "$failed" ] && { echo "skip=$1 why=build-failed-for-head-${head:0:12}-until-the-base-branch-moves (rebuild-demo $1 retries it)"; return 0; }
    now=$(date +%s); at="$(cat "$d/.sk-follow-at" 2>/dev/null)"
    case "$at" in ""|*[!0-9]*) at=0 ;; esac
    if [ $((now - at)) -lt $((DEMO_FOLLOW_MIN * 60)) ]; then
      echo "coalesced=$1 head=${head:0:12} built=${built:0:12} next-in=$((DEMO_FOLLOW_MIN * 60 - (now - at)))s"
      return 0
    fi
  fi
  date +%s > "$d/.sk-follow-at"
  echo "rebuild=$1 head=${head:0:12} built=${built:0:12}"
  ( heavy_guard -x; demo_rebuild "$1" )
  rc=$?
  if [ "$rc" -eq 0 ]; then
    rm -f "$d/.sk-follow-failed" "$d/.sk-notified-head"
  elif [ "$rc" -eq 2 ]; then
    # heavy_guard refused (low memory, or a build ahead held the host 15 min): not the demo's fault, try next tick.
    rm -f "$d/.sk-follow-at"
  else
    echo "$head" > "$d/.sk-follow-failed"
    demo_notify_failed "$1" "$head" "$rc"
  fi
  echo "result=$1 rc=$rc"
  return "$rc"
}
