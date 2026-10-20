#!/bin/bash
# install.sh — put the gateway and its watchdogs on this host.
#
# What it installs: LiteLLM behind a systemd unit, the policy and the catalogue, the `model-*` tools and
# their timers, and a Postgres database for the spend log. The spend log is not optional decoration - four
# of the watchdogs read it, and without it they cannot tell a spent allowance from a broken model. `--no-db`
# leaves it out anyway, for a host that only wants a proxy.
#
# It asks for **one** provider key. Everything else can be added later from the panel or by hand, and the
# script says which providers exist and what each is good for.
#
# Every step is idempotent: re-running is safe, and the first thing anybody does after a failure is run it
# again.
#
#   bash install.sh                          interactive
#   bash install.sh --unattended             no questions; reads keys from the environment
#   bash install.sh --no-db                  no Postgres, no spend log, no history-based watchdogs
#   bash install.sh --rebuild                a gateway lost and being rebuilt: install everything, create the
#                                            (empty, migrated) database, and STOP before touching a provider,
#                                            the catalogue or the plan - the saved state is restored next.
#                                            LITELLM_VERSION=1.99.0 pins the release the state was written by
#   bash install.sh --prefix /usr/local      where the tools go (default /usr/local)
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
PREFIX="/usr/local"
UNATTENDED=0
# Off by default: `DATABASE_URL` makes LiteLLM load Prisma, which is a separate install and a migration on
# boot. A first run should produce a working gateway in minutes; the spend log - and the watchdogs that read
# it - is a deliberate second step.
WITH_DB=0
REBUILD=0
ETC="/etc/litellm"

while [ $# -gt 0 ]; do
    case "$1" in
        --unattended) UNATTENDED=1 ;;
        --no-db) WITH_DB=0 ;;
        --rebuild) REBUILD=1; WITH_DB=1 ;;
        --with-db) WITH_DB=1 ;;
        --prefix) shift; PREFIX="${1:-/usr/local}" ;;
        -h|--help) sed -n '2,24p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown argument: $1"; exit 2 ;;
    esac
    shift
done

step() { printf '\n== %s\n' "$1"; }
note() { printf '   %s\n' "$1"; }
die()  { printf '\n[!!] %s\n' "$1"; exit 1; }

[ "$(id -u)" = "0" ] || die "this needs root: it writes /etc/litellm and installs systemd units"

# Its own directories on the PATH, whatever the caller's is: under `pct exec`, cron or a bare unit the PATH is
# /sbin:/bin:/usr/sbin:/usr/bin, and on 2026-09-22 a second run therefore did not see the litellm it had
# installed itself and ran `uv tool install` again.
export PATH="$PREFIX/bin:$HOME/.local/bin:$PATH"

# ---------------------------------------------------------------- 1. what is already here
step "looking at what is already installed"
HAVE_LITELLM=0
command -v litellm >/dev/null 2>&1 && { HAVE_LITELLM=1; note "litellm: $(litellm --version 2>/dev/null | grep -m1 .)"; }
[ -f "$ETC/providers.yaml" ] && note "policy: $ETC/providers.yaml exists and will be kept"
[ -f "$ETC/.env" ] && note "keys: $ETC/.env exists and will be kept"
systemctl is-active --quiet litellm 2>/dev/null && note "the service is running; it will be restarted at the end"

# ---------------------------------------------------------------- 2. packages
step "packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null 2>&1 || note "apt-get update complained; carrying on with what is cached"
PKGS="python3 python3-pip python3-venv python3-yaml curl jq openssl"
[ "$WITH_DB" = "1" ] && PKGS="$PKGS postgresql"
apt-get install -y -qq $PKGS >/dev/null 2>&1 || die "the packages could not be installed"
note "installed: $PKGS"

if [ "$HAVE_LITELLM" = "0" ]; then
    # `uv` keeps LiteLLM and its 200 dependencies out of the system python, which matters on a host that
    # also runs the tools: a broken pip upgrade must not take the watchdogs with it.
    if ! command -v uv >/dev/null 2>&1; then
        curl -fsSL https://astral.sh/uv/install.sh | sh >/dev/null 2>&1 || die "uv could not be installed"
        export PATH="$HOME/.local/bin:$PATH"
    fi
    # LITELLM_VERSION pins the release (a rebuild must come back on the version the state was written by:
    # the drill of 2026-10-05 got 1.104.0 where the live gateway ran 1.99.0). Unset = the latest.
    LL_SPEC="litellm[proxy]${LITELLM_VERSION:+==$LITELLM_VERSION}"
    note "installing $LL_SPEC (this is the slow part)"
    if [ "$WITH_DB" = "1" ]; then
        # Prisma is what LiteLLM uses for the spend log, and it is not part of `[proxy]`: without it the
        # proxy refuses to start as soon as DATABASE_URL is set.
        uv tool install "$LL_SPEC" --with prisma >/dev/null 2>&1 || die "litellm could not be installed"
    else
        uv tool install "$LL_SPEC" >/dev/null 2>&1 || die "litellm could not be installed"
    fi
    ln -sf "$HOME/.local/bin/litellm" "$PREFIX/bin/litellm" 2>/dev/null || true
fi
command -v litellm >/dev/null 2>&1 || die "litellm is still not on the path"
note "litellm: $(litellm --version 2>/dev/null | grep -m1 .)"

# ---------------------------------------------------------------- 3. the database for the spend log
if [ "$WITH_DB" = "1" ]; then
    step "the spend log"
    systemctl enable --now postgresql >/dev/null 2>&1
    if su - postgres -c "psql -lqt" 2>/dev/null | cut -d'|' -f1 | grep -qw litellm; then
        note "the database litellm already exists"
    else
        mkdir -p "$ETC"
        # A rebuild restores `.env` first, and its DATABASE_URL carries the password the role must have:
        # a second, freshly generated URL appended below it would leave two lines and a role that matches
        # only one. Reuse the existing password; generate one only when there is none.
        PWORD="$(sed -nE 's/^DATABASE_URL="?postgres(ql)?:\/\/litellm:([^@"]+)@.*/\2/p' "$ETC/.env" 2>/dev/null | tail -1)"
        NEWURL=0
        [ -n "$PWORD" ] || { PWORD="$(openssl rand -hex 16)"; NEWURL=1; }
        su - postgres -c "psql -q -c \"CREATE USER litellm WITH PASSWORD '$PWORD';\"" >/dev/null 2>&1
        su - postgres -c "createdb -O litellm litellm" >/dev/null 2>&1 || die "the database could not be created"
        if [ "$NEWURL" = "1" ]; then
            printf 'DATABASE_URL="postgresql://litellm:%s@127.0.0.1:5432/litellm"\n' "$PWORD" >> "$ETC/.env"
            note "created, and DATABASE_URL written into $ETC/.env"
        else
            note "created with the password already in $ETC/.env"
        fi
    fi

    # LiteLLM talks to Postgres through Prisma, and Prisma needs two things done once per host: the client
    # generated, and the schema migrated. Neither happens on its own - measured on a clean container, the
    # proxy refused to boot with "Unable to find Prisma binaries", and after that with
    # "table public.LiteLLM_VerificationToken does not exist".
    #
    # The generator binary (`prisma-client-py`) sits in the same bin directory as the `prisma` CLI and is
    # not on PATH, which is why the PATH is set explicitly here.
    # `readlink -f`: uv symlinks only the tool's own entrypoints into ~/.local/bin, and prisma is not one
    # of them. The environment that holds both is where that symlink points.
    LITELLM_BIN="$(dirname "$(readlink -f "$(command -v litellm 2>/dev/null || echo /usr/local/bin/litellm)")")"
    SCHEMA="$(find "$LITELLM_BIN/.." -name schema.prisma -path "*litellm/proxy*" 2>/dev/null | head -1)"
    # The migrations LiteLLM itself deploys on boot live beside this copy of the schema, not the one above.
    MIGRATIONS_SCHEMA="$(find "$LITELLM_BIN/.." -name schema.prisma -path "*litellm_proxy_extras*" \
        -not -path "*/migrations/*" 2>/dev/null | head -1)"
    [ -n "$MIGRATIONS_SCHEMA" ] && [ -d "$(dirname "$MIGRATIONS_SCHEMA")/migrations" ] || MIGRATIONS_SCHEMA=""
    if [ -n "$SCHEMA" ] && [ -x "$LITELLM_BIN/prisma" ]; then
        db_ok=1
        db_step=""
        PATH="$LITELLM_BIN:$PATH" "$LITELLM_BIN/prisma" generate --schema "$SCHEMA"             >/tmp/prisma-generate.log 2>&1 || { db_ok=0; db_step="generate"; }
        if [ "$db_ok" = "1" ]; then
            set -a; . "$ETC/.env"; set +a
            if [ -z "${DATABASE_URL:-}" ]; then
                # The password lives only in .env: if the database exists and the URL is gone, nobody can
                # reconstruct it, and continuing quietly hides the only thing a person can fix.
                db_ok=0
                db_step="lookup: the database exists but DATABASE_URL is not in $ETC/.env"
            elif [ -n "$MIGRATIONS_SCHEMA" ]; then
                # `migrate deploy`, not `db push`: measured 2026-09-22 on a clean container (litellm 1.102.0),
                # a pushed schema has tables but no migration ledger, so LiteLLM's own `migrate deploy` on
                # boot fails with P3005, baselines, and then marks every one of its 172 migrations applied
                # one prisma process at a time - 2.5 s each, over seven minutes of a proxy that does not
                # answer, which the readiness wait below reported as "the gateway did not come up".
                # Deployed here into an empty database, the ledger is complete and the boot finds
                # "No pending migrations".
                if PATH="$LITELLM_BIN:$PATH" "$LITELLM_BIN/prisma" migrate deploy --schema "$MIGRATIONS_SCHEMA" \
                        >/tmp/prisma-migrate.log 2>&1; then
                    db_done="$(grep -oE '[0-9]+ migrations? (found|applied)|No pending migrations to apply' \
                        /tmp/prisma-migrate.log | tail -1)"
                elif grep -q P3005 /tmp/prisma-migrate.log; then
                    # A database an older install.sh filled with `db push`: tables, no ledger. LiteLLM can
                    # baseline that itself and does, once; it is slow, not broken.
                    db_done="schema present without a migration ledger (an older install.sh pushed it);"
                    db_done="$db_done LiteLLM baselines it on its first boot, which takes minutes once"
                else
                    db_ok=0; db_step="migrate deploy"
                fi
            else
                # An older litellm without litellm_proxy_extras has no migrations to deploy.
                PATH="$LITELLM_BIN:$PATH" "$LITELLM_BIN/prisma" db push --schema "$SCHEMA" \
                    --accept-data-loss --skip-generate >/tmp/prisma-migrate.log 2>&1 \
                    && db_done="schema pushed" || { db_ok=0; db_step="db push"; }
            fi
        fi
        if [ "$db_ok" = "1" ]; then
            note "prisma client generated; ${db_done:-schema in place}"
        else
            # A gateway that will not boot is worse than one with no spend log: comment the URL out, say so,
            # and let the rest of the install produce something that answers.
            sed -i 's/^DATABASE_URL=/# DATABASE_URL disabled by install.sh (prisma setup failed): /' \
                "$ETC/.env"
            WITH_DB=0
            note "[!!] prisma $db_step failed; the spend log is off and the gateway will start without it"
            for logfile in /tmp/prisma-generate.log /tmp/prisma-migrate.log; do
                [ -s "$logfile" ] && note "     $(basename "$logfile"): $(grep -iE 'error|not found|refused' "$logfile" | tail -1 | cut -c1-140)"
            done
            note "     the watchdogs that read history will say so; fix prisma and re-run with --with-db"
        fi
    else
        sed -i 's/^DATABASE_URL=/# DATABASE_URL disabled by install.sh (no prisma found): /' "$ETC/.env"
        WITH_DB=0
        note "[!!] no prisma CLI or schema found next to litellm; continuing without the spend log"
    fi
fi

# ---------------------------------------------------------------- 4. the tools, the policy, the units
step "the tools"
mkdir -p "$ETC"
LIB="$PREFIX/lib/free-llm"
mkdir -p "$LIB"

# The gateway files are the pinned core, core/ (design step 2): tools and modules in core/litellm, shared libraries in core/lib, units in
# core/systemd. devtools-stacks/ holds only the rig's own files, and a file there that has the NAME of a core file is a stale copy of it
# (the commit that deleted the copies could leave them behind as untracked files): it is never installed, so it can never win over core/.
rig_own() {
    local f b
    for f in "$@"; do
        [ -f "$f" ] || continue
        b="${f##*/}"
        [ -e "$HERE/core/litellm/$b" ] || [ -e "$HERE/core/lib/$b" ] || [ -e "$HERE/core/systemd/$b" ] || [ -e "$HERE/core/policy/$b" ] || printf '%s\n' "$f"
    done
}
mapfile -t RIG_TOOLS < <(rig_own "$HERE"/devtools-stacks/litellm/*)
install -m 755 -t "$PREFIX/bin" "$HERE"/core/litellm/* "${RIG_TOOLS[@]}" 2>/dev/null
note "$(( $(find "$HERE/core/litellm" -maxdepth 1 -type f | wc -l) + ${#RIG_TOOLS[@]} )) tools into $PREFIX/bin"

# What the tools import beside themselves, or from $FREE_LLM_LIB (/usr/local/lib/free-llm, where the live gateway keeps them): the shared
# libraries of core/lib (env, notify, envfile, filestore, pkginstall, budget_gate, prune_guard, rating_match, tool_probe) and the modules the
# libraries and tools reach for by bare name (provider_map, gateway_store). Without them model-probe, model-prune, model-watch, model-widen,
# model-catalog, model-context-bench, nim-triage and openrouter-tools-declared die with ModuleNotFoundError. The manifest of the core
# (core/install/manifest.tsv) says the same: lib files to {lib}.
install -m 644 -t "$LIB" "$HERE"/core/lib/*.py "$HERE"/core/litellm/provider_map.py "$HERE"/core/litellm/gateway_store.py
note "$(ls -1 "$HERE"/core/lib/*.py | wc -l) shared libraries, provider_map and gateway_store into $LIB"

# The proxy loads its callbacks from PYTHONPATH=/etc/litellm, so the hook has to be there and not in the
# tools directory. Without it the free heads return their entire thinking process as the answer.
# `rpm_gate.py` is the second callback `model-bootstrap` wires (rig-model-63); until 2026-09-22 only the
# first was installed, so a clean host was bootstrapped without its admission gate and said so in the log.
# 2026-10-05 rebuild drill: a restored `config.yaml` lists nine callbacks (lead_gate, last_chance_gate,
# lane_wait, cooldown_bound, local_window, stream_deadline, chain_deadline, quota_gate, strip_thinking) and
# the proxy exits on the first one it cannot import; this loop used to copy two names, one of which does
# not exist. Every module the proxy and the tools import from /etc/litellm now comes from the tree.
for hook in "$HERE"/core/litellm/*.py "$HERE"/core/lib/*.py; do
    [ -f "$hook" ] && install -m 644 "$hook" "$ETC/" && note "$(basename "$hook") into $ETC"
done

# The planner is a package (modelplan/, with its entry), laid as one atomically swapped release under $LIB by the core's own installer, which
# reads `devtools-stacks/litellm/` of its source and then puts the fixed launcher at $PREFIX/bin/model-plan. The tree it reads is core/litellm
# under that name; the release is named after the pinned core commit.
if [ -d "$HERE/core/litellm/modelplan" ] && command -v python3 >/dev/null 2>&1; then
    PLAN_REF="$(awk '$1 == "commit" { print $2; exit }' "$HERE/core.pin" 2>/dev/null)"
    [ -n "$PLAN_REF" ] || PLAN_REF="$(git -C "$HERE" rev-parse HEAD 2>/dev/null)"
    [ -n "$PLAN_REF" ] || PLAN_REF="0000000000000000000000000000000000000000"
    PLAN_STAGE="$(mktemp -d)"
    mkdir -p "$PLAN_STAGE/devtools-stacks"
    cp -r "$HERE/core/litellm" "$PLAN_STAGE/devtools-stacks/litellm"
    FREE_LLM_LIB="$LIB" python3 "$HERE/core/litellm/modelplan-install" --ref "$PLAN_REF" --source-dir "$PLAN_STAGE" \
        --root "$LIB" --launcher-path "$PREFIX/bin/model-plan" --install-launcher 2>&1 | sed "s/^/   /"
    if [ "${PIPESTATUS[0]}" = 0 ]; then
        note "the planner (modelplan) into $LIB, its launcher at $PREFIX/bin/model-plan"
    else
        note "[!!] modelplan-install failed: the planner is not installed (the output is above)"
    fi
    rm -rf "$PLAN_STAGE"
fi

if [ ! -f "$ETC/providers.yaml" ]; then
    for candidate in "$HERE/core/policy/providers.example.yaml" \
                     "$HERE/quickstart/providers.yaml" "$HERE/devtools-stacks/litellm/providers.yaml"; do
        [ -f "$candidate" ] && { cp "$candidate" "$ETC/providers.yaml"; note "policy from $(basename "$candidate")"; break; }
    done
fi
[ -f "$ETC/providers.yaml" ] || die "no policy to start from: expected providers.example.yaml in the tree"

step "the schedule"
# the rig's own units (model-watch-notify, rig-health): by name never a core unit's (see rig_own above)
mapfile -t RIG_UNITS < <(rig_own "$HERE"/devtools-stacks/systemd/model-*.service "$HERE"/devtools-stacks/systemd/model-*.timer "$HERE"/devtools-stacks/systemd/rig-health.*)
for unit in "$HERE"/core/systemd/litellm.service \
            "$HERE"/core/systemd/model-*.service "$HERE"/core/systemd/model-*.timer \
            "$HERE"/core/systemd/litellm-unpin.* "$HERE"/core/systemd/quota-watch.* \
            "${RIG_UNITS[@]}" \
            "$HERE"/core/systemd/litellm-engine-watch.service \
            "$HERE"/core/litellm/last-chance-scrub.service "$HERE"/core/litellm/last-chance-scrub.timer \
            "$HERE"/core/litellm/quota-replan.service "$HERE"/core/litellm/quota-replan.timer \
            "$HERE"/core/litellm/litellm-memory-watch.service "$HERE"/devtools-stacks/litellm/rig-notify@.service; do
    [ -f "$unit" ] && install -m 644 "$unit" /etc/systemd/system/
done
# Units above that are only INSTALLED here, not enabled: last-chance-scrub, quota-replan,
# rig-health need credentials or an opinion (a rebuild enables the ones the old gateway ran; a new gateway
# chooses). The 2026-10-05 drill found 29 timers enabled on the live gateway and 13 unit files installed.
[ -f "$HERE/devtools-stacks/litellm/litellm-memory-watch.default" ] && [ ! -f /etc/default/litellm-memory-watch ] \
    && install -m 644 "$HERE/devtools-stacks/litellm/litellm-memory-watch.default" /etc/default/litellm-memory-watch
# The two drop-ins that bound the proxy (a memory cap that turns a runaway Prisma engine into a restart, and a
# stop timeout). They sat in the tools directory and never reached the unit; a rebuilt gateway ran uncapped.
mkdir -p /etc/systemd/system/litellm.service.d
# The gateway's own default (a MemoryMax that litellm-memory-watch measures against), then the host's drop-ins from the tools
# directory where there are any: those sort after it and win.
for dropin in "$HERE"/core/systemd/litellm.service.d/*.conf; do
    [ -f "$dropin" ] && install -m 644 "$dropin" /etc/systemd/system/litellm.service.d/
done
for dropin in 90-timeout-stop.conf 92-memory-max.conf; do
    [ -f "$HERE/devtools-stacks/litellm/$dropin" ] && install -m 644 "$HERE/devtools-stacks/litellm/$dropin" \
        /etc/systemd/system/litellm.service.d/
done
systemctl daemon-reload
note "$(ls -1 /etc/systemd/system/model-*.timer 2>/dev/null | wc -l) timers available"

if [ "$REBUILD" = "1" ]; then
    # The rest of this script is for a gateway with no past: it generates a master key, asks providers what
    # they serve, and re-plans `config.yaml`. On a rebuild all of that is in the saved state, and doing it
    # first overwrites the state it should be restored from (the 2026-10-05 drill watched it replace the
    # config and add a second master key).
    cat <<REB

== installed, not started (--rebuild)

   Run this with $ETC/.env already restored: the database role was created with the password in its
   DATABASE_URL. Next, in this order (SETUP-NEW-RIG.md, "Rebuilding the gateway"):
     1. restore the rest of the saved state: $ETC, the sign-in directories, /var/lib/litellm*, /var/lib/model-*
     2. load the postgres dump into the database 'litellm' (the role and its password already exist)
     3. systemctl enable --now litellm, wait for /health/readiness, then the timers install.sh would have
        started: systemctl enable --now 'model-*.timer' litellm-unpin.timer quota-watch.timer

REB
    exit 0
fi

# ---------------------------------------------------------------- 5. the keys
step "a provider key"
# Quoted or not: the live gateway's `.env` holds the key unquoted, and matching only the quoted form made a
# restored `.env` look keyless - install.sh appended a second, new master key that won over the real one.
MASTER="$(sed -nE 's/^LITELLM_MASTER_KEY="?([^"]+)"?[[:space:]]*$/\1/p' "$ETC/.env" 2>/dev/null | head -1)"
if [ -z "$MASTER" ]; then
    MASTER="sk-$(openssl rand -hex 16)"
    printf 'LITELLM_MASTER_KEY="%s"\n' "$MASTER" >> "$ETC/.env"
    note "a master key was generated; it stays in $ETC/.env and never leaves this host"
fi

# The registry is the product, not our private note: every provider tool reads it, so it is installed
# before anything asks a question about keys. It is replaced on every install; a host's own providers live in
# $ETC/providers-registry.local.json, which this script never writes (provider_map lays it over this file).
if [ -f "$HERE/docs/providers-registry.json" ]; then
    if cmp -s "$HERE/docs/providers-registry.json" "$ETC/providers-registry.json"; then
        note "the provider registry is already current"
    else
        install -m644 "$HERE/docs/providers-registry.json" "$ETC/providers-registry.json"
        note "provider registry into $ETC/providers-registry.json ($(python3 -c '
import io, json, sys
data = json.load(io.open(sys.argv[1], encoding="utf-8"))
free = sum(1 for item in data["providers"] if item.get("access") == "free_tier")
print("%d providers, %d with a free tier" % (len(data["providers"]), free))
' "$ETC/providers-registry.json"))"
    fi
fi

# Which environment variables could hold a provider key: asked of the registry, so a new provider does not
# need this file edited. Falls back to the names we know if the registry is missing.
key_names() {
    python3 - "$ETC/providers-registry.json" <<'PY' 2>/dev/null || echo "NVIDIA_NIM_API_KEY OPENROUTER_API_KEY GEMINI_API_KEY MISTRAL_API_KEY GROQ_API_KEY"
import io, json, sys
try:
    data = json.load(io.open(sys.argv[1], encoding="utf-8"))
except OSError:
    raise SystemExit(1)
names = []
for item in data.get("providers") or []:
    for name in item.get("env") or []:
        if name.endswith(("_API_KEY", "_API_TOKEN", "_TOKEN")) and name not in names:
            names.append(name)
print(" ".join(names))
PY
}

have_any_key() {
    for name in $(key_names); do
        grep -qE "^${name}=\"[^\"]+\"" "$ETC/.env" 2>/dev/null && return 0
    done
    return 1
}

if have_any_key; then
    note "a provider key is already present"
elif [ "$UNATTENDED" = "1" ]; then
    wrote=0
    # Every key name the registry knows, so a run holding LLM7_API_KEY is not told it holds
    # nothing - and so a new provider needs no edit here.
    for name in $(key_names); do
        value="$(printenv "$name" || true)"
        [ -n "$value" ] && { printf '%s="%s"\n' "$name" "$value" >> "$ETC/.env"; note "$name taken from the environment"; wrote=1; }
    done
    [ "$wrote" = "1" ] || note "no key in the environment: the gateway will start with nothing to route to"
else
    # The menu is the registry, printed. Hardcoding seven providers is how LLM7 - the one that needs no
    # card at all - stayed invisible while the registry grew to 49.
    python3 - "$ETC/providers-registry.json" <<'PY'
import io, json, sys, textwrap
try:
    data = json.load(io.open(sys.argv[1], encoding="utf-8"))
except OSError:
    data = {"providers": []}
rows = [item for item in data["providers"]
        if item.get("access") == "free_tier" and (item.get("env") or []) and item.get("api_base") is not None]
print()
print("   Which provider do you have a key for? Every one of these has a free tier:")
print()
for number, item in enumerate(rows, 1):
    why = (item.get("why") or "").split(";")[0].split(" - ")[0].strip()
    print("    %2d  %-18s %s" % (number, item["name"][:18], textwrap.shorten(why, 74)))
print("     0  none for now       (the gateway starts, with nothing to route to)")
print()
print("   %d more providers are in the registry - paid, subscription or cloud - and the panel can add"
      % (len(data["providers"]) - len(rows)))
print("   them later without touching this file.")
io.open("/tmp/install-key-choices", "w", encoding="utf-8").write(
    "\\n".join("%d %s" % (n, (item.get("env") or [""])[0]) for n, item in enumerate(rows, 1)))
PY
    printf '   choice [1]: '; read -r choice || choice=1
    VAR="$(awk -v want="${choice:-1}" '$1 == want { print $2 }' /tmp/install-key-choices)"
    [ "${choice:-1}" = "0" ] && VAR=""
    if [ -z "$VAR" ] && [ "${choice:-1}" != "0" ]; then
        VAR="$(awk 'NR == 1 { print $2 }' /tmp/install-key-choices)"
    fi
    rm -f /tmp/install-key-choices
    if [ -n "$VAR" ]; then
        printf '   %s: ' "$VAR"; read -r keyvalue || keyvalue=""
        [ -n "$keyvalue" ] && printf '%s="%s"\n' "$VAR" "$keyvalue" >> "$ETC/.env"
    fi
fi
chmod 600 "$ETC/.env"

# ---------------------------------------------------------------- 6. the catalogue and the plan
step "the catalogue"
set -a; . "$ETC/.env"; set +a
if [ -x "$PREFIX/bin/model-catalog" ]; then
    "$PREFIX/bin/model-catalog" 2>&1 | tail -3 | sed 's/^/   /'
else
    note "model-catalog is not in the tree; skipping"
fi

# `model-catalog` has a reader per provider and does not cover the newer ones. Discovery asks each provider
# we hold a key for about its own models - which on a clean host is the only way a basket appears at all.
# One GET each; measured on a container holding a single LLM7 key, this is the difference between six lanes
# and "no config was produced".
# `--merge`, as `model-refresh` does on its timer, not `--write`: `--write` replaces a basket, and on
# 2026-09-22 it replaced the 11 Groq models `model-catalog` had just read with the 3 its price filter let
# through - Groq's listing now carries its paid-tier list price, while the free key answers every chat model
# on it - leaving two speech-to-text models and a 4k-window one to become the six starter lanes.
if [ -x "$PREFIX/bin/provider-discover" ]; then
    "$PREFIX/bin/provider-discover" --all --merge 2>&1 | grep -vE "^$" | tail -8 | sed 's/^/   /'
fi

step "the routes"
if [ -x "$PREFIX/bin/model-plan" ] && [ -f "$ETC/config.yaml" ]; then
    "$PREFIX/bin/model-plan" --apply --write 2>&1 | grep -iE "Wrote|restart|led by" | tail -4 | sed 's/^/   /'
fi
if [ ! -f "$ETC/config.yaml" ]; then
    # Nothing has been measured yet, so there is nothing for the planner to sort by: every tier reports
    # "0 models pass the conditions". `model-bootstrap` writes a config from what the providers claim, and
    # `model-guard` replaces those claims with measurements within the hour.
    note "nothing measured yet - writing a starter config from what the providers claim"
    "$PREFIX/bin/model-bootstrap" 2>&1 | tail -9 | sed 's/^/   /'
fi
[ -f "$ETC/config.yaml" ] || die "no config was produced. $PREFIX/bin/model-bootstrap --show says why"

step "starting it"
# `restart`, not `enable --now`: on a re-run the unit is already up, and `enable --now` leaves it running the
# hooks and tools of the previous install - while step 1 has just promised a restart.
systemctl enable litellm >/dev/null 2>&1
systemctl restart litellm >/dev/null 2>&1
# 30 s was the whole budget until 2026-09-22. With the migrations deployed above a boot takes 12 s on two
# cores; with a database an older install.sh pushed, LiteLLM baselines it first and the same boot took
# 497 s. Wait up to ten minutes, but only while the unit is alive, and say what it is doing so a slow boot
# does not look like a hung one.
code=""
waited=0
while [ "$waited" -lt 600 ]; do
    sleep 3; waited=$((waited + 3))
    code="$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:4000/health/readiness || true)"
    [ "$code" = "200" ] && break
    systemctl is-active --quiet litellm || { sleep 5; systemctl is-active --quiet litellm || break; }
    [ $((waited % 60)) = 0 ] && note "still starting after ${waited}s: $(journalctl -u litellm -n 1 -o cat \
        --no-pager 2>/dev/null | cut -c1-110)"
done
note "health/readiness: ${code:-no answer} after ${waited}s"

if [ "${code:-}" != "200" ]; then
    die "the gateway did not come up. journalctl -u litellm -n 40"
fi

# ---------------------------------------------------------------- 7. prove both protocols
step "answering as both an OpenAI and an Anthropic endpoint"
# A real completion on each protocol, not a model list: until 2026-09-22 the OpenAI side was only checked with
# GET /v1/models, which answers 200 from the config alone - no provider is ever asked. Each call is bounded:
# measured the same day on a clean container, NVIDIA NIM's free tier took 45 s to over 60 s for a
# 20-token answer, and the unbounded call sat for four minutes with the installer printing nothing.
ASK_TIMEOUT=90
# The master key reaches curl through header files, not argv: argv is readable by every process on the host,
# and `ps` was how a key prefix was seen during that run.
HDR_OA="$(mktemp)"; HDR_AN="$(mktemp)"; chmod 600 "$HDR_OA" "$HDR_AN"
printf 'Authorization: Bearer %s\nContent-Type: application/json\n' "$MASTER" > "$HDR_OA"
printf 'x-api-key: %s\nanthropic-version: 2023-06-01\nContent-Type: application/json\n' "$MASTER" > "$HDR_AN"
ask() {   # ask <oa|an> <model>  -> the HTTP code; the body in /tmp/free-llm-<oa|an>.json
    local path="/v1/chat/completions" hdr="$HDR_OA"
    [ "$1" = "an" ] && { path="/v1/messages"; hdr="$HDR_AN"; }
    curl -s -m "$ASK_TIMEOUT" -o "/tmp/free-llm-$1.json" -w '%{http_code}' -X POST "http://127.0.0.1:4000$path" \
        -H @"$hdr" -d "{\"model\":\"$2\",\"max_tokens\":200,\"messages\":[{\"role\":\"user\",\"content\":\"say ready\"}]}" \
        || true
}
said() {  # the start of the reply text: the `model` field only echoes the alias that was asked for
    python3 - "/tmp/free-llm-$1.json" <<'PY' 2>/dev/null
import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
text = ""
for choice in data.get("choices") or []:                        # OpenAI
    text += ((choice.get("message") or {}).get("content") or "")
for block in data.get("content") or []:                         # Anthropic
    if isinstance(block, dict) and block.get("type") == "text":
        text += block.get("text") or ""
text = " ".join(text.split())
print(repr(text[:40]) if text else "an empty text (a reasoning head spent its 200 tokens thinking)")
PY
}
models="$(curl -s -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:4000/v1/models -H @"$HDR_OA" || true)"
note "GET  /v1/models            -> $models"
for proto in oa an; do
    # `lane` is written by `model-bootstrap` and re-pointed by `model-guard`; if it does not answer, say
    # whether the plain lane `code` does rather than reporting a bare failure.
    used="lane"
    code="$(ask "$proto" lane)"
    if [ "$code" != "200" ]; then
        used="code (lane answered ${code:-nothing})"
        code="$(ask "$proto" code)"
    fi
    label="POST /v1/chat/completions"; [ "$proto" = "an" ] && label="POST /v1/messages        "
    extra=""; [ "$code" = "200" ] && extra=", replied $(said "$proto")"
    [ "$code" = "000" ] && extra=", no answer within ${ASK_TIMEOUT}s"
    note "$label -> $code  via $used$extra"
    eval "${proto}=\$code"
done
rm -f "$HDR_OA" "$HDR_AN"
if [ "$an" != "200" ] || [ "$oa" != "200" ]; then
    # A non-200 here is usually the provider, not the install. Say which, in the gateway's own words.
    why="$(python3 - <<'PY' 2>/dev/null
import json
for path in ("/tmp/free-llm-an.json", "/tmp/free-llm-oa.json"):
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        continue
    message = ((data.get("error") or {}).get("message") if isinstance(data, dict) else None)
    if message:
        print(str(message)[:180])
        break
PY
)"
    [ -n "$why" ] && note "the gateway said: $why"
    note "a spent daily allowance, a slow free tier and a lane with no deployment all look like this, and"
    note "none is a broken install: model-guard --dry-run measures the lanes, provider-audit checks the providers."
fi

# ---------------------------------------------------------------- 8. a key for a workstation
step "the watchdogs"
# Installed above, started here: a timer that fires into a proxy which is not up yet writes an alarming
# journal entry for nothing. The gateway answered a moment ago, so now they can run.
started=0
for timer in /etc/systemd/system/model-*.timer /etc/systemd/system/litellm-unpin.timer \
             /etc/systemd/system/quota-watch.timer; do
    [ -f "$timer" ] || continue
    name="$(basename "$timer")"
    systemctl enable --now "$name" >/dev/null 2>&1 && started=$((started + 1))
done
note "$started timers enabled"
systemctl list-timers 'model-*' --no-pager 2>/dev/null | sed -n '2,4p' | sed 's/^/   /'

step "a key for your agents"
if [ "$WITH_DB" != "1" ]; then
    # Virtual keys are rows in LiteLLM's database. Without it there is one key - the master key - and it
    # opens everything, which is why it must not travel to a laptop.
    note "no spend-log database, so there are no per-agent keys yet."
    note "the master key in $ETC/.env works from this host; run install.sh --with-db to get keys you can"
    note "hand out (free lanes only, its own ceiling, revocable)."
elif [ -x "$PREFIX/bin/workstation-key" ]; then
    # The proxy was started before the database existed on a first `--with-db` run, so it holds no Prisma
    # connection and every key call answers "Database not connected". One restart, then wait for it.
    systemctl restart litellm >/dev/null 2>&1 || true
    for _ in $(seq 1 40); do
        sleep 3
        [ "$(curl -s -o /dev/null -w '%{http_code}' -m 5 http://127.0.0.1:4000/health/readiness)" = "200" ] \
            && break
    done
    "$PREFIX/bin/workstation-key" 2>&1 | sed 's/^/   /'
else
    note "workstation-key is not in the tree; use the master key only on this host"
fi

cat <<DONE

== done

   endpoint      http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000
   policy        $ETC/providers.yaml
   keys          $ETC/.env  (0600, and the master key never leaves this host)
   timers        systemctl list-timers 'model-*'

   From an agent:

     export ANTHROPIC_BASE_URL=http://$(hostname -I 2>/dev/null | awk '{print $1}'):4000
     export ANTHROPIC_AUTH_TOKEN=<the workstation key above>
     export ANTHROPIC_MODEL=lane
     claude

   Add more providers:  provider-audit        what is configured and whether it answers
                        provider-discover --all   what each one serves

DONE
