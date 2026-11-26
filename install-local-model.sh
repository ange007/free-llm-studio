#!/bin/bash
# install-local-model.sh — put a local model runtime on this host, guarded, for the gateway to fall back to.
#
# What it installs: Ollama (pinned version) listening on loopback only, `ollama-floor` in front of it on
# :11434 - a small guard that refuses a model load the host cannot afford - and `ollama-watchdog`, which
# restarts Ollama when it wedges. Then it pulls the models you name.
#
# Run it on its own machine or container, not beside the gateway: the model runtime can ask for most of
# a box's memory on a single request, and the gateway is the one service every client depends on. See
# docs/LOCAL-MODEL.md for why, what was measured, and one way to make such a container on Proxmox.
#
# Every step is idempotent: re-running is safe, and re-running after a failure is the first thing to do.
#
#   bash install-local-model.sh                                   interactive
#   bash install-local-model.sh --unattended --models qwen3:4b    no questions
#   bash install-local-model.sh --floor-mb 4096                   host memory a load must leave free
#   bash install-local-model.sh --no-gpu                          CPU only, even if a GPU is visible
#   bash install-local-model.sh --ollama-version 0.21.2           which Ollama release to install
set -u

UNATTENDED=0
MODELS=""
FLOOR_MB=4096
USE_GPU=auto
# Pinned: 0.21.2 is the version every number in docs/LOCAL-MODEL.md was measured on. A newer one is
# worth trying, deliberately, with the measurements re-run - not picked up by accident on a reinstall.
OLLAMA_VERSION=0.21.2
PREFIX=/usr/local
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/devtools-stacks"

while [ $# -gt 0 ]; do
    case "$1" in
        --unattended) UNATTENDED=1 ;;
        --models) shift; MODELS="${1:-}" ;;
        --floor-mb) shift; FLOOR_MB="${1:-4096}" ;;
        --no-gpu) USE_GPU=0 ;;
        --ollama-version) shift; OLLAMA_VERSION="${1:-$OLLAMA_VERSION}" ;;
        --prefix) shift; PREFIX="${1:-/usr/local}" ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \?//'; exit 0 ;;
        *) echo "unknown option: $1 (see --help)"; exit 2 ;;
    esac
    shift
done

step() { printf '\n== %s\n' "$1"; }
note() { printf '   %s\n' "$1"; }
die()  { printf '\n[!!] %s\n' "$1"; exit 1; }

[ "$(id -u)" = "0" ] || die "this needs root: it installs systemd units and a system service"
case "$FLOOR_MB" in ''|*[!0-9]*) die "--floor-mb takes a number of megabytes" ;; esac
for f in local-model/ollama-floor local-model/ollama-floor.service local-model/ollama-override.conf \
         litellm/ollama-watchdog systemd/ollama-watchdog.service systemd/ollama-watchdog.timer; do
    [ -f "$SRC/$f" ] || die "missing $SRC/$f - run this from a checkout of the repository"
done

# ---------------------------------------------------------------- 1. what is already here
step "looking at what is already installed"
HAVE="$(ollama --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -1)"
[ -n "$HAVE" ] && note "ollama: $HAVE"
if [ "$USE_GPU" = "auto" ]; then
    if [ -e /dev/dri/renderD128 ]; then USE_GPU=1; else USE_GPU=0; fi
fi
if [ "$USE_GPU" = "1" ]; then
    note "GPU: /dev/dri/renderD128 is visible - Ollama will use it through Vulkan"
else
    note "GPU: none used - models run on the CPU, and their memory is charged to this machine's own limit"
fi

# ---------------------------------------------------------------- 2. packages
step "packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null 2>&1 || note "apt-get update complained; carrying on with what is cached"
# zstd: Ollama's release archives are .tar.zst, and a minimal Debian does not carry it.
PKGS="curl ca-certificates python3 zstd"
# Ollama ships its own Vulkan loader and backend but no driver. Measured on a fresh Debian 13 container
# with the iGPU passed through: without mesa-vulkan-drivers (RADV) there is no ICD in
# /usr/share/vulkan/icd.d, discovery finds nothing, and Ollama silently runs on the CPU.
[ "$USE_GPU" = "1" ] && PKGS="$PKGS mesa-vulkan-drivers libvulkan1"
apt-get install -y -qq $PKGS >/dev/null 2>&1 || die "the packages could not be installed"
note "installed: $PKGS"

# ---------------------------------------------------------------- 3. ollama
step "ollama $OLLAMA_VERSION"
if [ "$HAVE" = "$OLLAMA_VERSION" ]; then
    note "already at $OLLAMA_VERSION"
else
    # The official script: it creates the `ollama` user and its unit, and adds the user to the
    # render/video groups a GPU needs. OLLAMA_VERSION pins what it fetches.
    curl -fsSL https://ollama.com/install.sh -o /tmp/ollama-install.sh || die "the Ollama installer could not be downloaded"
    OLLAMA_VERSION="$OLLAMA_VERSION" sh /tmp/ollama-install.sh >/tmp/ollama-install.log 2>&1 \
        || die "the Ollama installer failed - see /tmp/ollama-install.log"
    note "installed: $(ollama --version 2>/dev/null | tail -1)"
fi

# ---------------------------------------------------------------- 4. where it listens, and the guard
step "ollama on loopback, ollama-floor in front of it"
mkdir -p /etc/systemd/system/ollama.service.d
install -m 644 "$SRC/local-model/ollama-override.conf" /etc/systemd/system/ollama.service.d/10-free-llm.conf
if [ "$USE_GPU" = "1" ]; then
    printf '[Service]\nEnvironment="OLLAMA_VULKAN=1"\n' > /etc/systemd/system/ollama.service.d/20-gpu.conf
else
    rm -f /etc/systemd/system/ollama.service.d/20-gpu.conf
fi
install -m 755 "$SRC/local-model/ollama-floor" "$PREFIX/bin/ollama-floor"
install -m 644 "$SRC/local-model/ollama-floor.service" /etc/systemd/system/ollama-floor.service
# The floor is written once and then belongs to whoever runs the box: a re-run does not overwrite an
# edited value, it only says what is in force.
if [ -f /etc/default/ollama-floor ]; then
    note "floor: kept $(grep -E '^OLLAMA_FLOOR_MB=' /etc/default/ollama-floor || echo 'the default') from /etc/default/ollama-floor"
else
    printf '# Host memory (MB) a model load must leave free, or ollama-floor refuses it with a 503.\nOLLAMA_FLOOR_MB=%s\n' \
        "$FLOOR_MB" > /etc/default/ollama-floor
    note "floor: $FLOOR_MB MB of host memory must remain after a load"
fi
systemctl daemon-reload
systemctl enable ollama >/dev/null 2>&1
systemctl restart ollama
systemctl enable --now ollama-floor >/dev/null 2>&1
systemctl restart ollama-floor

ok=0
for _ in $(seq 1 20); do
    curl -s -m 3 -o /dev/null http://127.0.0.1:11435/api/version && curl -s -m 3 -o /dev/null http://127.0.0.1:11434/api/version && { ok=1; break; }
    sleep 1
done
[ "$ok" = "1" ] || die "Ollama or the guard does not answer - journalctl -u ollama -u ollama-floor"
note "ollama answers on 127.0.0.1:11435, ollama-floor on :11434"
if [ "$USE_GPU" = "1" ]; then
    # Ollama logs what it found at start. A GPU that is visible but not used is the failure worth
    # stopping on: everything still "works", at a third of the prompt speed and charged to this box.
    found="$(journalctl -u ollama --since "-2min" --no-pager -o cat 2>/dev/null | grep 'inference compute' | tail -1)"
    case "$found" in
        *library=Vulkan*|*library=vulkan*) note "GPU in use: $(echo "$found" | grep -oE 'description="[^"]*"' | head -1)" ;;
        *) die "a GPU is visible but Ollama did not pick it up (${found:-nothing logged}) - see docs/LOCAL-MODEL.md, or re-run with --no-gpu" ;;
    esac
fi

# ---------------------------------------------------------------- 5. the watchdog
step "the watchdog"
install -m 755 "$SRC/litellm/ollama-watchdog" "$PREFIX/bin/ollama-watchdog"
install -m 644 "$SRC/systemd/ollama-watchdog.service" /etc/systemd/system/ollama-watchdog.service
install -m 644 "$SRC/systemd/ollama-watchdog.timer" /etc/systemd/system/ollama-watchdog.timer

# ---------------------------------------------------------------- 6. models
step "models"
if [ -z "$MODELS" ] && [ "$UNATTENDED" = "0" ]; then
    echo "   Which models to pull, comma-separated. qwen3:4b is the smallest one worth running and the"
    echo "   watchdog's probe; see docs/LOCAL-MODEL.md for what each costs on a small machine."
    printf '   models [qwen3:4b]: '
    read -r MODELS
fi
MODELS="${MODELS:-qwen3:4b}"
for m in $(echo "$MODELS" | tr ',' ' '); do
    # Through the loopback port: a pull is not a load, and the guard would pass it anyway.
    if OLLAMA_HOST=127.0.0.1:11435 ollama pull "$m" >/tmp/ollama-pull.log 2>&1; then
        note "$m: $(OLLAMA_HOST=127.0.0.1:11435 ollama list | awk -v m="$m" '$1==m {print $3, $4}')"
    else
        die "$m could not be pulled - see /tmp/ollama-pull.log"
    fi
done
# The probe model has to exist, or every probe is a 404 and the watchdog restarts Ollama every ten minutes.
PROBE="$(echo "$MODELS" | tr ',' ' ' | awk '{print $1}')"
if [ ! -f /etc/default/ollama-watchdog ]; then
    printf 'OLLAMA_WATCHDOG_MODEL=%s\n' "$PROBE" > /etc/default/ollama-watchdog
fi
systemctl daemon-reload
systemctl enable --now ollama-watchdog.timer >/dev/null 2>&1
note "watchdog probes with $(. /etc/default/ollama-watchdog; echo "$OLLAMA_WATCHDOG_MODEL") every 10 minutes"

# ---------------------------------------------------------------- 7. prove it
step "proving it answers"
t0=$(date +%s)
code=$(curl -s -m 300 -o /tmp/ollama-proof.json -w '%{http_code}' http://127.0.0.1:11434/api/chat \
    -d '{"model":"'"$PROBE"'","messages":[{"role":"user","content":"Reply with the single word: ready"}],"stream":false,"think":false}')
dt=$(( $(date +%s) - t0 ))
if [ "$code" = "200" ]; then
    note "$PROBE answered through the guard in ${dt}s (first load included)"
elif [ "$code" = "503" ]; then
    note "the guard refused $PROBE: $(python3 -c 'import json;print(json.load(open("/tmp/ollama-proof.json"))["error"])' 2>/dev/null)"
    note "that is the floor working - lower --floor-mb or free memory on the host if it is wrong"
else
    die "$PROBE did not answer (HTTP $code) - journalctl -u ollama -u ollama-floor"
fi

step "done"
IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
note "clients reach it at http://${IP:-<this host>}:11434"
note "a gateway that already expects Ollama on its own localhost: forward that address here instead of"
note "re-pointing it - devtools-stacks/local-model/ollama-remote.{socket,service}, see docs/LOCAL-MODEL.md"
