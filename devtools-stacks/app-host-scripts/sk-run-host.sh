# shellcheck shell=bash
# sk-run-host.sh - the verbs that take no application: expire, rebuild-demo, room-projects, follow-demos, apps,
# mem, mem-free, pack-check (sourced by sk-run, never run alone). Each is one function; sk-run's dispatch calls it.
# Installed beside sk-validate.py as /usr/local/lib/sk-run-host.sh.

verb_expire() {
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
    # Preview leftovers with no stack directory (a `compose down` that failed before the directory was removed):
    # their containers and networks are found by compose's own project label and name, and go the same way.
    # Only the preview name shape `<leaf>-pv-<8 characters>` is ever touched here.
    orphans="$( { docker ps -a --format '{{.Label "com.docker.compose.project"}}' 2>/dev/null
                  docker network ls --format '{{.Name}}' 2>/dev/null | sed -n 's/_[^_]*$//p'; } | sort -u )"
    for stack in $orphans; do
      case "$stack" in [a-z]*-pv-[a-z0-9][a-z0-9][a-z0-9][a-z0-9][a-z0-9][a-z0-9][a-z0-9][a-z0-9]) : ;; *) continue ;; esac
      case "$stack" in *[!a-z0-9-]*) continue ;; esac
      [ -d "$STACKS/$stack" ] && continue
      log "expire: preview $stack has containers or a network but no stack directory, removing"
      echo "orphan: $stack"
      remove_stack "$stack"
      swept=$((swept + 1))
    done
    preview_trees_sweep
    echo "swept: $swept, still within their lifetime: $kept"
    echo "---EXIT:0---"
    exit 0
}

verb_rebuild_demo() {
    # `rebuild-demo <stack> [force]`: this project demo's stack, rebuilt when its base branch has moved on
    # from the head it was built from (see demo_follow_one). `force` rebuilds regardless.
    name_ok "$app" && [ -n "$app" ] || deny "rebuild-demo takes a demo stack name (sk-run apps lists those with demo=compose)"
    [ -z "$arg2" ] && { [ -z "$arg" ] || [ "$arg" = force ]; } || deny "rebuild-demo takes <stack> [force]"
    demo_followable "$app" >/dev/null || deny "'$app' is not a project demo stack sk-demo manages (a <project>-demo stack with a compose demo, no lifetime, built from the project's own tree)"
    demo_follow_one "$app" "${arg:-retry}"
    echo "---EXIT:$?---"
    exit 0
}

verb_room_projects() {
    # `room-projects <tree id>`: the projects a room's tree holds, one per line - what the serverkit MCP asks to tell a call on the
    # room's own project from a call on another one. The id may be a unique prefix. Read-only.
    case "$app" in ""|*[!a-zA-Z0-9._-]*|.|..|*..*) deny "room-projects takes a tree id" ;; esac
    rp_dir="$WT_ROOT/$app"
    if [ ! -d "$rp_dir" ]; then
      rp_hits="$(ls -d "$WT_ROOT/$app"* 2>/dev/null)"
      [ "$(printf '%s' "$rp_hits" | grep -c .)" = "1" ] || deny "tree id '$app' matches no single tree"
      rp_dir="$rp_hits"
    fi
    room_leaves "$rp_dir"
    echo "---EXIT:0---"
    exit 0
}

verb_follow_demos() {
    # Every project demo stack, followed: what the timer runs every few minutes and what the rig calls after
    # a merge. Cheap when nothing moved (one `git rev-parse` per stack). One run at a time.
    [ -z "$app" ] || deny "follow-demos takes no arguments"
    exec 7>/var/lock/sk-follow-demos.lock || deny "cannot open the follow lock"
    flock -n 7 || { echo "another follow-demos run is working"; echo "---EXIT:0---"; exit 0; }
    worst=0
    for base in "$STACKS"/*/; do
      stack="${base%/}"; stack="${stack##*/}"
      demo_followable "$stack" >/dev/null || continue
      demo_follow_one "$stack" || worst=$?
    done
    echo "---EXIT:$worst---"
    exit 0
}

verb_apps() {
    # What this gate accepts, said aloud for the host that cannot see /opt/stacks (the panel on the
    # devtools host chose agent profiles from a list a person was asked to keep in step by hand).
    # Read-only. Every line comes from the same three questions a real call asks, in the same order:
    # the name check, is_project_app, the .sk-managed marker.
    [ -z "$app" ] || deny "apps takes no arguments"
    declare -A apps_seen=()
    for base in "$PROJECTS"/*/ "$PROJECTS"/components/*/ "$PROJECTS"/libs/*/ "$STACKS"/*/; do
      [ -d "$base" ] || continue
      cand="${base%/}"; cand="${cand##*/}"
      case "$base" in "$PROJECTS/components/"|"$PROJECTS/libs/") continue ;; esac
      [ -n "${apps_seen[$cand]:-}" ] && continue
      apps_seen[$cand]=1
      where="$cand"
      [ -d "$PROJECTS/$cand" ] || { [ -d "$PROJECTS/components/$cand" ] && where="components/$cand"; } ||
        { [ -d "$PROJECTS/libs/$cand" ] && where="libs/$cand"; } || where="-"
      # The same name check the gate below makes, so this list cannot drift from it.
      if ! name_ok "$cand"; then
        # Refused before the gate is asked - on every verb.
        [ "$where" != "-" ] && echo "refused=$cand where=$where why=name-shape"
        continue
      fi
      managed=no
      [ -f "$STACKS/$cand/.sk-managed" ] && managed=yes
      expires=-
      if [ -f "$STACKS/$cand/.sk-expires" ]; then
        read -r expires < "$STACKS/$cand/.sk-expires" 2>/dev/null || expires=""
        case "$expires" in ""|*[!0-9]*) expires=0 ;; esac
      fi
      if is_project_app "$cand"; then
        kind="$(project_kind "$cand")"            # application | component | standalone (a top-level project its packs run)
        if [ "$kind" = application ] || [ "$kind" = standalone ]; then
          source="$cand"
        else
          source="$(app_source "$cand")"; source="${source#"$PROJECTS"/}"
        fi
      elif [ "$managed" = yes ]; then
        kind=stack
        source="$(sed -n "s|^[[:space:]]*- $PROJECTS/\([^:]*\):.*|\1|p" "$STACKS/$cand/docker-compose.yml" 2>/dev/null | head -n 1)"
        [ -n "$source" ] || source="-"
      else
        [ -d "$PROJECTS/$cand" ] && echo "refused=$cand where=$cand why=no-stack"
        continue
      fi
      # Which mechanism serves it: the project's own compose.demo.yaml, or the legacy declaration.
      demo=-
      pdir=""
      [ "$where" != "-" ] && pdir="$PROJECTS/$where"
      if [ -f "$STACKS/$cand/.sk-demo" ]; then
        demo=compose
        read -r source < "$STACKS/$cand/.sk-source" 2>/dev/null || true
      elif [ -n "$pdir" ] && [ -f "$pdir/compose.demo.yaml" ]; then
        demo=compose
      elif [ -n "$pdir" ] && [ -r "$pdir/.freellm/deploy" ]; then
        demo=legacy-.freellm/deploy
      elif [ -n "$pdir" ] && [ -r "$pdir/.rig/deploy" ]; then
        demo=legacy-.rig/deploy
      fi
      echo "app=$cand kind=$kind source=$source managed=$managed expires=$expires demo=$demo"
      [ -n "$pdir" ] && [ -d "$pdir/.rig" ] &&
        echo "deprecated=$cand where=$where note=.rig/-is-read-as-a-fallback-rename-it-to-.freellm/"
      [ "$kind" = component ] && [ -d "$PROJECTS/$cand" ] &&
        echo "shadow=$cand where=$cand note=top-level-directory-with-no-stack-ignored-in-favour-of-$source"
    done
    echo "---EXIT:0---"
    exit 0
}

verb_mem() {
    [ -z "$app" ] || deny "mem takes no arguments"
    timeout 180 /usr/local/bin/sk-mem report
    rc=$?
    echo "---EXIT:$rc---"
    exit 0
}

verb_mem_free() {
    # The level takes the application's place: this call has no application.
    level="${app:-deep}"
    case "$level" in light|deep|hard) : ;; *) deny "mem-free level must be light, deep or hard" ;; esac
    log "mem-free level=$level"
    timeout 900 /usr/local/bin/sk-mem free "$level"
    rc=$?
    echo "---EXIT:$rc---"
    exit 0
}

# `pack-check list | start <pack> <form> | status <pack> | clean <pack>` (toolchain packs design 2026-10-25, step s9): a CANDIDATE pack made
# from a template with the panel's form, built and validated in a scratch place by packsandbox.py (through rigpacks.py) and removed after -
# never an installed pack, never a project. `start` returns at once (the job is its own transient unit); `status` is the job's record.
# <form> is base64url JSON ({template, values}) the sandbox checks against the template itself; here only its alphabet is checked.
verb_pack_check() {
    case "$app" in
      list) [ -z "$arg" ] || deny "pack-check list takes no arguments" ;;
      start) [ -n "$arg" ] && [ -n "$arg2" ] || deny "pack-check start <pack> <form>" ;;
      status|clean) [ -n "$arg" ] && [ -z "$arg2" ] || deny "pack-check $app <pack>" ;;
      *) deny "pack-check list | start <pack> <form> | status <pack> | clean <pack>" ;;
    esac
    if [ -n "$arg" ]; then
      case "$arg" in [a-z]*) : ;; *) deny "bad pack name" ;; esac
      case "$arg" in *[!a-z0-9]*) deny "bad pack name" ;; esac
    fi
    case "$arg2" in *[!A-Za-z0-9_-]*) deny "the form is not a base64url token" ;; esac
    [ -z "$WT_KEY" ] && [ -z "$SERVE_FOR" ] || deny "pack-check takes no --in or --for"
    log "pack-check $app $arg"
    if [ -n "$arg2" ]; then
      timeout 120 python3 "$RIG_PACKS_PY" sandbox "$app" "$arg" "$arg2" 2>&1
    elif [ -n "$arg" ]; then
      timeout 120 python3 "$RIG_PACKS_PY" sandbox "$app" "$arg" 2>&1
    else
      timeout 120 python3 "$RIG_PACKS_PY" sandbox "$app" 2>&1
    fi
    rc=$?
    echo "---EXIT:$rc---"
    exit 0
}

# `warm <kind> <name,name|->` (owner 2026-11-25, resources on demand; rigcore.common.ondemand): the rig's prewarm, every live dispatcher pass,
# for what its ACTIVE tasks need. Kind `toolchain`: a pack whose image is missing is space-checked and queued for the background warm job (one
# transient unit, each build under `heavy_guard -x`'s lock: packdemand.py); one line per name says its state, which the dispatcher holds a
# room's start on. WHAT is needed is not decided here: the rig publishes it in .worktrees/.needed, and only rig-apphost-gc reads that. Nothing
# is built for another kind yet (an application's compose stack would be the next case here).
verb_warm() {
    case "$app" in
      toolchain) : ;;
      *) deny "warm <kind> <name,name|->: the kinds are: toolchain" ;;
    esac
    case "$arg" in -|[a-z]*) : ;; *) deny "warm $app takes names separated by commas, or - for none" ;; esac
    case "$arg" in *[!a-z0-9,-]*) deny "bad name list" ;; esac
    [ -z "$arg2" ] || deny "warm takes <kind> <names> only"
    [ -z "$WT_KEY" ] && [ -z "$SERVE_FOR" ] || deny "warm takes no --in or --for"
    log "warm $app $arg"
    timeout 60 python3 "$RIG_PACKS_PY" prewarm "$arg" 2>&1
    rc=$?
    echo "---EXIT:$rc---"
    exit 0
}
