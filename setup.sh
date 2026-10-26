#!/bin/bash
# setup.sh — one place to install this, and the same place to grow it later.
#
# The honest reason this exists: the rig grew two separate paths. `quickstart/` assumes you have
# nothing, `oh-provision` assumes you have a configuration mirror, and between them sat a gap nobody
# had written down — "I ran the quickstart, now how do I add the application host?" was answered by
# reading a 500-line document and running four scripts by hand.
#
# So this file does not replace anything. It looks at what is already on the machine, tells you what is
# missing, and calls the existing scripts in the right order. Every piece is optional and every piece
# can be added months later without undoing what runs.
#
#   ./setup.sh                       what is here, what is missing, what each step would do
#   ./setup.sh quickstart --apply    one machine: litellm + canvas + bridge
#   ./setup.sh add app-host --apply  run tests and deploys on a second machine (ServerKit)
#   ./setup.sh add mirror --apply    the configuration mirror and restore-from-nothing
#   ./setup.sh add watchers --apply  dead-model retirement, quota parking, site monitoring
#   ./setup.sh verify                everything that can answer, answering
#
# Dry run by default, like every other script here: it prints and changes nothing until `--apply`.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
APPLY=0
STEP=""
WHAT=""

while [ $# -gt 0 ]; do
    case "$1" in
        --apply) APPLY=1 ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \?//'; exit 0 ;;
        quickstart|verify|status) STEP="$1" ;;
        add) STEP="add"; shift; WHAT="${1:-}" ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

say()  { printf '  %s\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
todo() { printf '  [%s] %s\n' "$([ "$APPLY" = 1 ] && echo '->' || echo ' ?')" "$1"; }
warn() { printf '  [!!] %s\n' "$1"; }

running() { docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$1"; }

# ---------------------------------------------------------------- what is here already
detect() {
    echo "== What is on this machine"

    have docker && say "docker: yes" || { warn "docker: no — nothing here works without it"; return 1; }

    for c in litellm agent-canvas studio-bridge serverkit-mcp; do
        running "$c" && say "$c: running" || say "$c: not running"
    done

    [ -f /etc/rig.conf ] && say "/etc/rig.conf: yes" || say "/etc/rig.conf: no (per-rig settings)"
    [ -d "$HERE/devtools-stacks/host-scripts" ] && say "mirror: yes ($HERE/devtools-stacks)" \
        || say "mirror: no — restore-from-nothing is unavailable"
    have oh-provision && say "host scripts installed: yes" || say "host scripts installed: no"

    local timers
    timers=$(systemctl list-timers --all 2>/dev/null | grep -cE 'model-|site-watch|shadow-|stacks-backup' || true)
    say "our timers active: ${timers:-0}"
    echo
}

# ---------------------------------------------------------------- steps
step_quickstart() {
    echo "== quickstart — one machine: litellm + canvas + bridge"

    if [ ! -f "$HERE/quickstart/.env" ]; then
        todo "cp quickstart/.env.example quickstart/.env, then fill it in"
        [ "$APPLY" = 1 ] && cp "$HERE/quickstart/.env.example" "$HERE/quickstart/.env"
        warn "the bot token, PROJECTS_ROOT and one provider key are yours to enter — nothing can guess them"
        [ "$APPLY" = 1 ] && { say "edit $HERE/quickstart/.env and run this again"; return 0; }
    else
        say ".env: present"
        # An empty allowlist locks everyone out — the most common "the bot ignores me".
        grep -q '^TG_ALLOWED_CHATS=$' "$HERE/quickstart/.env" 2>/dev/null \
            && warn "TG_ALLOWED_CHATS is empty — that lets nobody in. Send /id to the bot, then fill it"
    fi

    todo "docker compose up -d (in quickstart/)"
    if [ "$APPLY" = 1 ]; then
        (cd "$HERE/quickstart" && docker compose up -d) || { warn "compose failed"; return 1; }
        say "up. Watch it start: docker compose -f quickstart/compose.yaml logs -f studio-bridge"
    fi
    echo
}

step_app_host() {
    echo "== add app-host — tests, builds and deploys on a second machine"
    say "What this adds: the agent can run your suite and bring your sites up, through a whitelist of"
    say "verbs (sk-run) behind a forced-command ssh key — never a shell."
    echo
    say "Yours to do first, because they involve another machine and a key:"
    say "  1. put devtools-stacks/app-host-scripts/sk-run on that host as /usr/local/bin/sk-run"
    say "  2. create a key here and add it there with:"
    say "     command=\"/usr/local/bin/sk-run\",no-port-forwarding,no-pty ssh-ed25519 AAAA..."
    say "  3. copy /etc/sk-run.conf.example to /etc/sk-run.conf on that host and set the app list"
    echo
    todo "start serverkit-mcp so the agent can reach those verbs"
    if [ "$APPLY" = 1 ]; then
        if [ -d /opt/stacks/serverkit-mcp ]; then
            (cd /opt/stacks/serverkit-mcp && docker compose up -d) && say "serverkit-mcp up"
        else
            warn "/opt/stacks/serverkit-mcp is missing — run './setup.sh add mirror --apply' first"
        fi
    fi
    say "Then set SK_MCP_URL in the bridge's .env to http://<this-host>:8933/mcp and restart it."
    say "Details, including why the forced command is the whole security boundary: SECURITY.md"
    echo
}

step_mirror() {
    echo "== add mirror — configuration backup and restore-from-nothing"

    if [ ! -d "$HERE/devtools-stacks/host-scripts" ]; then
        warn "no mirror in this checkout — mount or sync one first (MEGA, rsync, S3)"
        return 0
    fi

    todo "./bootstrap.sh --apply  (host scripts into /usr/local/bin, /etc/rig.conf)"
    [ "$APPLY" = 1 ] && "$HERE/bootstrap.sh" --apply

    todo "oh-provision --apply    (stacks from the mirror, in dependency order)"
    if [ "$APPLY" = 1 ] && have oh-provision; then
        oh-provision --apply
        have oh-apply-config && oh-apply-config
    fi

    say "From then on stacks-backup keeps the mirror fresh, and this machine can be rebuilt from it."
    echo
}

step_watchers() {
    echo "== add watchers — the things that notice before you do"
    say "model-watch      a chosen model stopped answering, or a fallback is already carrying the load"
    say "model-prune      a provider says outright the model is gone (404/410) — three days, then retire"
    say "model-daily-cap  park a model that spent its daily allowance; unpark it tomorrow"
    say "site-watch       your dev domains, reported on change only"
    say "stacks-backup    the mirror, daily"
    echo

    if ! have oh-provision; then
        warn "these come from the mirror — run './setup.sh add mirror --apply' first"
        return 0
    fi

    todo "enable the timers shipped in core/systemd and devtools-stacks/systemd"
    if [ "$APPLY" = 1 ]; then
        local n=0
        for unit in "$HERE"/core/systemd/*.timer "$HERE"/devtools-stacks/systemd/*.timer; do    # the core's units, then the rig's own
            [ -e "$unit" ] || continue
            case "$unit" in "$HERE"/devtools-stacks/*) [ -e "$HERE/core/systemd/$(basename "$unit")" ] && continue ;; esac   # a stale copy of a core unit never follows the core's
            install -m 644 "$unit" /etc/systemd/system/ && n=$((n + 1))
            local base; base="$(basename "$unit" .timer)"
            [ -f "$(dirname "$unit")/$base.service" ] \
                && install -m 644 "$(dirname "$unit")/$base.service" /etc/systemd/system/
        done
        systemctl daemon-reload
        for unit in "$HERE"/core/systemd/*.timer "$HERE"/devtools-stacks/systemd/*.timer; do    # the core's units, then the rig's own
            [ -e "$unit" ] || continue
            case "$unit" in "$HERE"/devtools-stacks/*) [ -e "$HERE/core/systemd/$(basename "$unit")" ] && continue ;; esac   # a stale copy of a core unit never follows the core's
            systemctl enable --now "$(basename "$unit")" >/dev/null 2>&1
        done
        say "installed and enabled: $n timers"
    fi
    echo
}

step_verify() {
    echo "== verify"
    have oh-verify-infra && oh-verify-infra || say "oh-verify-infra: not installed (add mirror)"
    echo
    have llm-verify && llm-verify || say "llm-verify: not installed (add mirror)"
    echo
}

# ---------------------------------------------------------------- run
case "$STEP" in
    quickstart) detect; step_quickstart ;;
    verify)     step_verify ;;
    add)
        detect
        case "$WHAT" in
            app-host) step_app_host ;;
            mirror)   step_mirror ;;
            watchers) step_watchers ;;
            *) echo "add what? one of: app-host, mirror, watchers"; exit 2 ;;
        esac
        ;;
    *)
        detect
        echo "== What you can add, in the order that usually makes sense"
        say "./setup.sh quickstart --apply       one machine, an agent in a Telegram topic"
        say "./setup.sh add mirror --apply       configuration backup + restore-from-nothing"
        say "./setup.sh add app-host --apply     run tests and deploys on a second machine"
        say "./setup.sh add watchers --apply     notice a dead model or a downed site before you do"
        say "./setup.sh verify                   everything that can answer, answering"
        echo
        say "Each step is optional, idempotent, and can be run months after the previous one."
        say "Nothing here has to be undone to take the next step."
        ;;
esac
