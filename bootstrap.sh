#!/bin/bash
# bootstrap.sh — from an empty machine with the mirror mounted to a working `oh-provision`.
#
# Why this exists separately: step 4 of `SETUP-NEW-RIG.md` says "run oh-provision", and on a fresh machine
# that command does not exist yet — it lives in the mirror. So between "the mirror is here" and "there is
# something to deploy with" there was a gap everybody closed by hand, each in their own way.
#
# It does exactly three things: checks the prerequisites, puts the host scripts into /usr/local/bin (their
# Python modules into /usr/local/lib, where `oh-provision` keeps them), lays the Core's `envfile.py` and
# `filestore.py` beside the config reader, and hands over to `oh-provision`, which knows how to do the rest.
#
# By default it is a dry run: it shows what it would do and changes nothing.
#
#   ./bootstrap.sh                 look
#   ./bootstrap.sh --apply         do it
#   ./bootstrap.sh --apply --root /mnt/mega/Domains    if the projects are not where the mirror is
#
# Where it installs and which config file it writes are settings, not edits: a host that lays the rig into
# another root (a rebuild drill from an empty system, a test of a clean install) exports RIG_BIN, RIG_LIB and
# RIG_CONF and nothing else about the run changes. A live host exports nothing and gets these three.
set -u

MIRROR_ROOT="$(cd "$(dirname "$0")" && pwd)"
SCRIPTS="$MIRROR_ROOT/devtools-stacks/host-scripts"
BIN="${RIG_BIN:-/usr/local/bin}"
LIB="${RIG_LIB:-/usr/local/lib}"
CONF="${RIG_CONF:-/etc/rig.conf}"     # the same name `rigconf.py` and `oh-provision` read
APPLY=0
FORCE=0
PROJECTS_ROOT=""

while [ $# -gt 0 ]; do
    case "$1" in
        --apply) APPLY=1 ;;
        --force) FORCE=1 ;;
        --root) shift; PROJECTS_ROOT="${1:-}" ;;
        -h|--help) sed -n '2,18p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

say()  { printf '  %s\n' "$1"; }
todo() { printf '  [%s] %s\n' "$([ "$APPLY" = 1 ] && echo '->' || echo ' ?')" "$1"; }
bad()  { printf '  [!!] %s\n' "$1"; }

echo "== 0. Prerequisites"

missing=0
for tool in docker python3 curl; do
    if command -v "$tool" >/dev/null 2>&1; then
        say "$tool is here"
    else
        bad "$tool is missing — install it first"
        missing=1
    fi
done

# The host scripts import these, and review-server dies at its first import without yaml (found by the
# 2026-10-05 rebuild drill of LXC 109, which started from a bare Debian 13 container).
if python3 -c 'import yaml, requests' >/dev/null 2>&1; then
    say "python3 yaml and requests are here"
else
    bad "python3-yaml or python3-requests is missing - apt-get install -y python3-yaml python3-requests universal-ctags openssh-client ripgrep sqlite3 git"
    missing=1
fi

if [ ! -d "$SCRIPTS" ]; then
    bad "no mirror: $SCRIPTS"
    bad "mount it (MEGA/rsync/S3) and run again — it is the very thing we restore from"
    exit 1
fi
say "mirror: $MIRROR_ROOT"

[ "$missing" = 1 ] && exit 1

echo
echo "== 0b. docker buildx >= 0.17.0"

# Debian 13 (trixie) ships its own `docker-buildx` package at 0.13.1, installed into
# /usr/libexec/docker/cli-plugins/docker-buildx -- the *last* directory the docker CLI searches for a
# plugin. Docker's own apt repo's `docker-compose-plugin` Recommends `docker-buildx-plugin`, and neither
# package declares Conflicts/Replaces against the Debian one with the same file path, so installing it
# on a host that already carries the OS packages fails the dpkg unpack ("trying to overwrite ... which
# is also in package docker-buildx") and the old 0.13.1 plugin is what `docker buildx` keeps resolving
# to, regardless of which repo docker itself came from. Once any current `docker compose` ends up the
# one actually running, it enforces its own floor, and three of this rig's eight stacks build from a
# Dockerfile: "compose build requires buildx 0.17.0 or later". Reproduced verbatim on a throwaway LXC,
# 2026-09-12.
#
# The fix does not touch apt/dpkg, so there is nothing to purge or hold: /usr/local/lib/docker/cli-plugins
# outranks /usr/libexec/docker/cli-plugins in the docker CLI's own plugin search order (checked directly,
# not assumed). A pinned, checksummed static binary goes there instead of a package.
BUILDX_MIN=0.17.0
BUILDX_PIN=0.37.1
BUILDX_DIR="$LIB/docker/cli-plugins"
BUILDX_BIN="$BUILDX_DIR/docker-buildx"

buildx_ver() {   # the bare X.Y.Z docker buildx itself reports right now, or empty if none answers
    docker buildx version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -1
}
ver_ge() {       # ver_ge A B -> true if A >= B, both plain X.Y.Z
    [ "$1" = "$2" ] && return 0
    [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1)" = "$1" ]
}

bx_current="$(buildx_ver)"
if [ -n "$bx_current" ] && ver_ge "$bx_current" "$BUILDX_MIN"; then
    say "buildx $bx_current >= $BUILDX_MIN -- fine as is"
else
    bad "buildx is ${bx_current:-absent}, need >= $BUILDX_MIN"
    todo "pin buildx $BUILDX_PIN into $BUILDX_BIN (outranks the OS package's plugin dir)"
    if [ "$APPLY" = 1 ]; then
        case "$(uname -m)" in
            x86_64)  bx_arch=amd64;  bx_sha=9447199cdb435f25880548343c128a4b6650e8891ee598905d8d29d39a8e359b ;;
            aarch64) bx_arch=arm64;  bx_sha=e5cc9fe3bbff5cbc91230981f7860e06076110730a2db997082652199042a1f2 ;;
            *) bx_arch="" ;;
        esac
        if [ -z "$bx_arch" ]; then
            bad "no pinned buildx build for $(uname -m) -- install docker-buildx-plugin >= $BUILDX_MIN by hand"
        else
            bx_url="https://github.com/docker/buildx/releases/download/v$BUILDX_PIN/buildx-v$BUILDX_PIN.linux-$bx_arch"
            bx_tmp="$(mktemp)"
            if curl -fsSL "$bx_url" -o "$bx_tmp"; then
                bx_got="$(sha256sum "$bx_tmp" | cut -d' ' -f1)"
                if [ "$bx_got" = "$bx_sha" ]; then
                    mkdir -p "$BUILDX_DIR"
                    install -m 0755 "$bx_tmp" "$BUILDX_BIN"
                    say "installed: buildx $(buildx_ver) at $BUILDX_BIN"
                else
                    bad "checksum mismatch for $bx_url ($bx_got) -- not installed"
                fi
            else
                bad "could not fetch $bx_url"
            fi
            rm -f "$bx_tmp"
        fi
    fi
fi

echo
echo "== 1. Host scripts -> $BIN"

# `.conf` and `.example` are configuration, not commands: `oh-provision` puts those where they live. A
# `.py` host script goes to $LIB, the same destination `oh-provision` step 2 gives it: `rigconf.py` is
# imported, and a second copy in $BIN was one more stale copy to answer "where is rigconf?".
copied=0
skipped=0
for f in "$SCRIPTS"/*; do
    name="$(basename "$f")"
    case "$name" in
        *.conf|*.conf.example|rig.conf) continue ;;
    esac
    [ -f "$f" ] || continue
    case "$name" in
        *.py) dest="$LIB/$name" ;;
        *)    dest="$BIN/$name" ;;
    esac
    if [ -f "$dest" ] && cmp -s "$f" "$dest"; then
        continue
    fi
    # A live rig is not something to restore over blindly. If the file on the host is newer than the
    # mirror's, it was edited here and `stacks-backup` has not collected the change yet: copying would
    # erase it. The same caution `oh-provision` applies to existing stacks.
    if [ -f "$dest" ] && [ "$dest" -nt "$f" ] && [ "$FORCE" != 1 ]; then
        bad "$name on the host is newer than the mirror — skipped (--force to overwrite)"
        skipped=$((skipped + 1))
        continue
    fi
    todo "$name -> $dest"
    if [ "$APPLY" = 1 ]; then
        mkdir -p "$(dirname "$dest")"
        install -m 755 "$f" "$dest" || bad "failed to install: $name"
    fi
    copied=$((copied + 1))
done
[ "$copied" = 0 ] && [ "$skipped" = 0 ] && say "all present and unchanged"
[ "$skipped" != 0 ] && say "skipped as newer on the host: $skipped — those are edits the mirror does not have yet"

echo
echo "== 1b. the parser's helpers -> $LIB"

# `oh-provision` reads /etc/rig.conf through rigconf.py, and rigconf.py imports envfile.py, which
# imports filestore.py: on a fresh host none of them are in $LIB yet, and a run reads the
# installed copy first anyway (2026-11-30 P1). Bootstrap lays the chain before it hands over:
# rigconf.py is a host script of the mirror (the loop above), and envfile.py + filestore.py are Core
# files, from the checked-out Core beside this mirror - the real ones, never a mock, never another host's
# private copy.
CORE="$MIRROR_ROOT/core"
PARSER_HELPERS_MISSING=0
for helper in envfile.py filestore.py; do
    if [ ! -f "$CORE/lib/$helper" ]; then
        bad "no $helper at $CORE/lib - oh-provision's config reader (and its key-writing step 5b) call it"
        bad "put the Core checkout beside this mirror ($CORE, pinned by core.pin) and run this again"
        PARSER_HELPERS_MISSING=1
    fi
done
if [ ! -f "$SCRIPTS/rigconf.py" ]; then
    bad "no rigconf.py in the mirror: $SCRIPTS/rigconf.py"
    bad "oh-provision cannot read $CONF without it — oh-provision refuses before it changes anything"
    PARSER_HELPERS_MISSING=1
fi
if [ "$PARSER_HELPERS_MISSING" != 1 ]; then
    for helper in envfile.py filestore.py; do
        if [ ! -f "$LIB/$helper" ] || ! cmp -s "$CORE/lib/$helper" "$LIB/$helper"; then
            todo "$helper -> $LIB/$helper (from the Core beside the mirror)"
            if [ "$APPLY" = 1 ]; then
                mkdir -p "$LIB"
                install -m 755 "$CORE/lib/$helper" "$LIB/$helper" || bad "failed to install: $helper"
            fi
        else
            say "$helper is already here and unchanged"
        fi
    done
fi

echo "== 2. $CONF"

# One place per fact, and one place that knows what the facts are. This step used to write
# PROJECTS_ROOT and nothing else, so KIT_DIR — which the live file documents and `shared-map-gen`,
# `oh-skills-lint` and `oh-hooks-apply` read — never reached a fresh host, and the gateway's address
# had no home at all: that is why `review-server.service` carries one rig's gateway as a literal into
# every host it is restored onto (findings 2 and 8 of rig-repo-05-core-and-canvas.md).
#
# A variable is added only when it is absent, and the file is appended to rather than rewritten: on a
# live rig the answers already in it are the ones to keep, and a second run is a no-op.
rig_conf_stanza() {          # rig_conf_stanza <NAME> — the prose and the line, in the file's own style
    case "$1" in
    PROJECTS_ROOT)
        echo "# The root of the project tree: the directory the projects themselves live inside. Here it is an NFS"
        echo "# mount from the application host; for somebody else it may be an ordinary directory or another mount."
        echo "PROJECTS_ROOT=$RIG_ROOT" ;;
    KIT_DIR)
        echo "# The directory with this rig's documentation and keys, inside the projects root."
        echo "KIT_DIR=free-llm-studio" ;;
    LITELLM_URL)
        echo "# The model gateway this rig routes through — the address the core's LiteLLM answers on. Everything"
        echo "# that talks to it reads this one value: the panel, the model bench, the per-room keys and the"
        echo "# canvas's LLM profiles. Nothing can guess it, and a wrong answer here is silent rather than loud:"
        echo "# a new rig would quietly spend on somebody else's gateway. Export LITELLM_URL before running"
        echo "# bootstrap, or correct the line below — the core's install.sh prints the address at the end."
        echo "#"
        echo "# It must be an address that is routable **from inside a container**, and that is why the default"
        echo "# below is this host's own LAN address rather than 127.0.0.1 even when the gateway is local: the"
        echo "# canvas dials \`base_url\` from within agent-canvas, where loopback is the container itself. A"
        echo "# gateway on this very machine still needs its routable address here."
        echo "LITELLM_URL=$RIG_LITELLM_URL" ;;
    CANVAS_LANES)
        echo "# The lanes the canvas gets one LLM profile for, created by \`canvas-llm-profiles\`. This is"
        echo "# deliberately the core's own published list (\`litellm/model-bootstrap\`'s LANES) rather than a"
        echo "# second opinion about it: the gateway serves \`litellm_proxy/<lane>\` for each of these, so both"
        echo "# halves agree by construction. The gateway's other aliases, and the paid lanes, are routes and not"
        echo "# agents — add one here only when an agent should be able to run on it."
        echo "CANVAS_LANES=\"reasoning code review plan fast bulk\"" ;;
    WORKSPACE_ROOT)
        echo "# The directory agent-canvas mounts as /workspace — the one canonical name for the projects"
        echo "# inside every room, every skill and every project's own AGENTS.md. It is normally the projects"
        echo "# root itself, and it is separate from PROJECTS_ROOT only because the compose file substitutes"
        echo "# the two into different mounts and one of them may be another machine's path (see below)."
        echo "#"
        echo "# There is no default that can be guessed: with this variable unset, \`docker compose\` reads the"
        echo "# mount spec as \`:/workspace\` and refuses the whole stack with \"empty section between colons\"."
        echo "# That is finding 3 of rig-repo-05-core-and-canvas.md, hand-fixed on four fresh hosts."
        echo "WORKSPACE_ROOT=$RIG_WORKSPACE_ROOT" ;;
    APP_HOST_PROJECTS_ROOT)
        echo "# The path the projects have on the machine that serves them, when that is not this one."
        echo "# agent-canvas mounts it *at itself* (\`\${PROJECTS_ROOT}:\${PROJECTS_ROOT}\` in its compose file)"
        echo "# because a git worktree stores absolute paths: a tree created by the application host is only"
        echo "# readable here under an identical path. On this rig those two are /mnt/mega and"
        echo "# /opt/data/cloud/mega/Domains respectively."
        echo "#"
        echo "# The name is deliberately not PROJECTS_ROOT, although that is what reaches the container: this"
        echo "# file already has a PROJECTS_ROOT with a different meaning (where the projects are *here*), and"
        echo "# one name for two paths is how a mount ends up pointing at the wrong tree. On a single-host rig"
        echo "# there is only one path, so it defaults to WORKSPACE_ROOT and nothing has to be decided."
        echo "APP_HOST_PROJECTS_ROOT=$RIG_APP_HOST_PROJECTS_ROOT" ;;
    SK_MCP_URL)
        echo "# The serverkit MCP endpoint — the tool set an agent reaches the application host through. It is"
        echo "# this host's own \`serverkit-mcp\` stack (compose publishes 8933), but the address has to be the"
        echo "# routable one rather than a service name: \`agent-canvas\` sits on \`proxy_default\` and"
        echo "# \`serverkit-mcp\` on its own network, so \`getent hosts serverkit-mcp\` inside the canvas answers"
        echo "# nothing. Same trap as LITELLM_URL, same reason — the URL is dialled from inside a container."
        echo "#"
        echo "# The name is not new: \`studio-bridge/compose.yaml\`, \`bridge.py\` and \`oh-verify-infra\` already read"
        echo "# SK_MCP_URL and each falls back to a literal address of one particular rig. This is where that"
        echo "# answer belongs, and \`canvas-mcp-servers\` registers it with the canvas from here."
        echo "SK_MCP_URL=$RIG_SK_MCP_URL" ;;
    WEBSEARCH_MCP_URL)
        echo "# The private web-search MCP (the \`websearch-mcp\` stack in front of searxng, compose publishes"
        echo "# 8937). Routable address for the same reason as SK_MCP_URL: it sits on \`searxng_default\`, which"
        echo "# the canvas is not on. \`context7\` and \`conversation\` are deliberately not here — one is a public"
        echo "# endpoint identical on every rig, the other a docker service name fixed by our own compose file."
        echo "WEBSEARCH_MCP_URL=$RIG_WEBSEARCH_MCP_URL" ;;
    APPHOST)
        echo "# The application host: the second machine, the one the code this rig works on actually runs"
        echo "# on. It is the only address here that names a machine other than this one, so it is the only"
        echo "# one that cannot be computed from \`hostname -I\` — it is read from whatever on this host"
        echo "# already names it (an exported APPHOST, then SK_SSH_HOST in serverkit-mcp's .env, then the"
        echo "# server of a network-mounted projects root) and left out entirely when nothing does."
        echo "#"
        echo "# \`oh-verify-infra\`'s first check is the only thing that reads it: \`ssh -i"
        echo "# /opt/stacks/serverkit-mcp/id_sk root@\$APPHOST\` — the host that forced-command key is"
        echo "# authorised on, which is why SK_SSH_HOST is the same fact under another name. With no value"
        echo "# here that check skips and says so; with a *guessed* value it silently tests another rig's"
        echo "# machine, which is what rig-host-29 was filed for."
        echo "APPHOST=$RIG_APPHOST" ;;
    DEFAULT_LANG)
        echo "# The language of an answer when the request itself gives no signal (empty = only mirror the"
        echo "# user's language). It does not change code, logs or quotations."
        echo "DEFAULT_LANG=$RIG_DEFAULT_LANG" ;;
    DEV_DOMAIN)
        echo "# The application host's dev-domain suffix (rig-split-69): sk-run labels every stack it creates"
        echo "# \"\$name.\$DEV_DOMAIN\" in traefik and prints that as the reachable URL, and it only resolves"
        echo "# where somebody added a hosts line for it - this rig's own choice is not a default any process"
        echo "# should assume. Read by sk-run and sk-traefik-route.py on the application host, the same shape"
        echo "# PROJECTS_ROOT already has: environment, then this file, then the literal this rig used before"
        echo "# the value became configurable, so an installation that has not added this line yet keeps the"
        echo "# routes it already had."
        echo "DEV_DOMAIN=$RIG_DEV_DOMAIN" ;;
    DEMO_DOMAIN)
        echo "# The suffix a stack's mDNS-published demo host name gets (rig-split-69): sk-run's \"new-app\""
        echo "# publishes \"<slug>.\$DEMO_DOMAIN\" over mDNS so any machine on this network resolves it with"
        echo "# no hosts line at all - a second, more convenient name beside DEV_DOMAIN's. Keep it a"
        echo "# single label: a stock resolver never asks mDNS for <slug>.<zone>.local. Same shape, same"
        echo "# two readers, same reason: a literal here is exactly what rig-split-69 measured as unpublishable."
        echo "DEMO_DOMAIN=$RIG_DEMO_DOMAIN" ;;
    esac
}

RIG_ROOT="${PROJECTS_ROOT:-$(dirname "$MIRROR_ROOT")}"
# The projects root is the workspace unless somebody says otherwise, and the application host's path is
# the workspace unless there is an application host. Both overridable by exporting the name before this
# run, like every other value here.
RIG_WORKSPACE_ROOT="${WORKSPACE_ROOT:-$RIG_ROOT}"
RIG_APP_HOST_PROJECTS_ROOT="${APP_HOST_PROJECTS_ROOT:-$RIG_WORKSPACE_ROOT}"
# This host's first address, not loopback — see the prose above LITELLM_URL for why that matters.
RIG_LITELLM_URL="${LITELLM_URL:-http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000}"
# The MCP stacks run on this host by construction — `oh-provision` brings them up here — so their
# addresses are this host's, on the ports our own compose files publish. Derived rather than asked for,
# and overridable by exporting either name before this run.
RIG_HOST_ADDR="$(hostname -I 2>/dev/null | awk '{print $1}')"
RIG_SK_MCP_URL="${SK_MCP_URL:-http://$RIG_HOST_ADDR:8933/mcp}"
RIG_WEBSEARCH_MCP_URL="${WEBSEARCH_MCP_URL:-http://$RIG_HOST_ADDR:8937/mcp}"
# The one setting here with nothing to derive from the host itself - an operator's own language
# choice. Empty by default (rig-i18n-28): a fresh rig mirrors the requester's language rather than
# inheriting whoever happened to write this script. Export DEFAULT_LANG before this run to pin one.
RIG_DEFAULT_LANG="${DEFAULT_LANG:-}"
# Neither can be derived from the host either - they are this installation's own naming choice for the
# application host's dev routes, not a fact `hostname -I` or any mount knows. The defaults reproduce what
# this rig used before either was configurable (rig-split-69), so a host that never sets them keeps its
# existing routes exactly as they were.
RIG_DEV_DOMAIN="${DEV_DOMAIN:-now}"
# DEMO_DOMAIN is a single label on purpose: nss-mdns's mdns4_minimal and the Windows resolver never ask
# mDNS for `<slug>.<zone>.local`, so the two-label zone this used to default to was published and resolved
# nowhere (measured 2026-09-22). sk-run and sk-traefik-route.py fall back to the same value.
RIG_DEMO_DOMAIN="${DEMO_DOMAIN:-local}"
# The application host is another machine, so there is nothing on this one to compute it from. Each
# source below is a fact this host already holds; none of them is another rig's address, and when they
# are all silent the answer is empty rather than a guess. See the APPHOST stanza above for why.
rig_apphost_derive() {
    [ -n "${APPHOST:-}" ] && { printf '%s' "$APPHOST"; return 0; }
    # serverkit-mcp's own .env: SK_SSH_HOST is the host its forced-command key is authorised on, which
    # is precisely what oh-verify-infra dials. Present on a provisioned host (oh-provision step 5c).
    if [ -r /opt/stacks/serverkit-mcp/.env ]; then
        _sk="$(sed -n 's/^[[:space:]]*SK_SSH_HOST=//p' /opt/stacks/serverkit-mcp/.env \
               | tail -1 | tr -d '\042\047\r')"
        [ -n "$_sk" ] && { printf '%s' "$_sk"; return 0; }
    fi
    # A projects root served over the network names its server in the mount source. That server is the
    # application host on any rig where the application host exports the tree, which is the case
    # APP_HOST_PROJECTS_ROOT exists for. A local or bind mount names nothing.
    _src="$(findmnt -nro SOURCE,FSTYPE -T "$RIG_ROOT" 2>/dev/null | tail -1)"
    case "$_src" in
        *\ nfs|*\ nfs4|*\ cifs)
            _h="${_src%% *}"; _h="${_h#//}"; _h="${_h%%:*}"; _h="${_h%%/*}"
            [ -n "$_h" ] && { printf '%s' "$_h"; return 0; } ;;
    esac
    printf ''
}
RIG_APPHOST="$(rig_apphost_derive)"

if [ -f "$CONF" ]; then
    say "already here: $(grep -c '' "$CONF") lines — only missing variables are added"
else
    todo "create $CONF"
    if [ "$APPLY" = 1 ]; then
        {
          echo "# What makes this rig different from another one just like it. Read both from bash"
          echo "# (\`. $CONF\`) and from python (\`import rigconf\`). An environment variable of the"
          echo "# same name overrides the value from here."
          echo "#"
          echo "# Without this file the scripts run on the values they were written with — so adding a new"
          echo "# rig comes down to these few lines rather than edits in ten places."
        } > "$CONF"
    fi
fi

for v in PROJECTS_ROOT KIT_DIR WORKSPACE_ROOT APP_HOST_PROJECTS_ROOT LITELLM_URL CANVAS_LANES SK_MCP_URL WEBSEARCH_MCP_URL APPHOST DEFAULT_LANG DEV_DOMAIN DEMO_DOMAIN; do
    if [ -f "$CONF" ] && grep -qE "^[[:space:]]*(export[[:space:]]+)?$v=" "$CONF"; then
        continue
    fi
    # The one variable that names another machine, when nothing on this host names it. Writing an empty
    # line here would satisfy the "absent" test above for ever, so the next run that *did* find an
    # answer would append a second assignment of the same name and sh would take the last — the exact
    # duplicate-line defect rig-stack-env records against itself. Say it instead.
    if [ "$v" = APPHOST ] && [ -z "$RIG_APPHOST" ]; then
        say "$CONF: APPHOST not written — nothing on this host names the application host yet."
        say "  it is the machine serverkit-mcp's id_sk is authorised on, and oh-verify-infra skips its"
        say "  first check until it is set. Export APPHOST=<ip> before this run, or put SK_SSH_HOST in"
        say "  /opt/stacks/serverkit-mcp/.env (oh-provision step 5c names it) and run this again."
        continue
    fi
    todo "$CONF: $(rig_conf_stanza "$v" | tail -1)"
    if [ "$APPLY" = 1 ]; then
        { echo; rig_conf_stanza "$v"; } >> "$CONF"
    fi
done

echo
echo "== 3. Next — oh-provision"

if [ "$APPLY" = 1 ] && command -v oh-provision >/dev/null 2>&1; then
    echo
    oh-provision
    echo
    say "above is the deployment's dry run. If it looks right:"
    say "  oh-provision --apply && oh-apply-config && oh-verify-infra"
else
    say "after --apply a dry run of oh-provision starts here"
fi

echo
echo "What this script does not do (and no script will do for you):"
say "it does not mount the mirror, obtain the bot token or the LLM keys,"
say "does not create DNS/traefik routes, and does not clone the projects into /workspace."
say "it cannot know your gateway's address either: export LITELLM_URL=http://host:4000"
say "before this run, or correct LITELLM_URL in $CONF afterwards."
say "Those are steps 1-3 in SETUP-NEW-RIG.md, which also says where to get them."
