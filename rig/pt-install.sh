#!/bin/bash
# rig/pt-install.sh - put the test-slot machinery on CT 109 (idempotent; run from Git Bash or WSL with ssh to serv1).
#   /srv/rig-test.git        the one shared repository every slot is a worktree of (seeded from the CT's checkout of `installed`)
#   /root/rig-test-venv      the one virtualenv: pytest, pytest-xdist, pytest-testmon, playwright (+ greenlet, pyee, typing-extensions), pinned; system site-packages visible
#                            (the old `uv run --with` environment saw them too: the suite needs the distro's `requests`)
#   /root/pt.sh, /root/pt.py the host half of rig/slot-test (the old pt.sh is kept as /root/pt.sh.bak-<date>)
#   /etc/cron.d/rig-slots-gc hourly: slots idle for a day are removed, baselines beyond the newest three too
#   retire step (rig-host-2026-10-19-agent-test-runs-starve-devtools): nothing on CT 109 runs pytest outside pt.py. /root/suite.sh and
#   /root/pt-legacy.sh become stubs that say so, and every other /root/*.sh that runs `-m pytest` is MOVED (not deleted) into
#   /root/retired-test-scripts-<date>/, together with the originals of the two stubs. Idempotent.
# Touches nothing else on the host: no service, no cgroup (the memory cap is rig-test-cap on serv1, delivered by rig-ship).
# Run it when no test run is in flight: a script moved under a running pytest is not stopped, only no longer startable.
set -e
here=$(cd "$(dirname "$0")" && pwd)   # absolute, taken before the cd: invoked as rig/pt-install.sh the relative dirname is wrong from inside rig/
cd "$here"
# The hypervisor: RIG_HOST (root@<addr>) wins; otherwise [hosts.hypervisor] address in rig/mcp/hosts.toml (the rig's host map, one place). No default address here.
if [ -n "${RIG_HOST:-}" ]; then host=$RIG_HOST; else
  hv_addr=$(sed -n '/^\[hosts\.hypervisor\]/,/^\[/s/^address *= *"\([^"]*\)".*/\1/p' "$here/mcp/hosts.toml" 2>/dev/null | head -1)
  [ -n "$hv_addr" ] || { echo "REFUSED ($(basename "$0")): no hypervisor address - set RIG_HOST=root@<address> or [hosts.hypervisor] address in rig/mcp/hosts.toml"; exit 2; }
  host=root@$hv_addr
fi
ssh=${RIG_SHIP_SSH:-ssh}; scp=${RIG_SHIP_SCP:-scp}
for f in pt.py pt.sh rig_testmon_compat.py; do
  "$scp" -q "$f" "$host:/tmp/rig-$f"
  "$ssh" "$host" "pct push 109 /tmp/rig-$f /root/rig-$f.new && rm -f /tmp/rig-$f"
done
"$ssh" "$host" "pct exec 109 -- bash -s" <<'EOF'
set -e
export PATH=/root/.local/bin:$PATH
d=$(date +%Y%m%d)
[ -f /root/pt.sh ] && ! grep -q pt.py /root/pt.sh && cp -p /root/pt.sh /root/pt.sh.bak-$d
mv /root/rig-pt.py.new /root/pt.py; mv /root/rig-pt.sh.new /root/pt.sh; chmod 755 /root/pt.py /root/pt.sh
if [ ! -d /srv/rig-test.git ]; then
  git init -q --bare /srv/rig-test.git
  git -C /srv/rig-test.git config gc.auto 0
fi
for p in '.testmondata*' '.slot-used' '.tmp/' '.pytest_cache/' '__pycache__/'; do
  grep -qxF "$p" /srv/rig-test.git/info/exclude || echo "$p" >> /srv/rig-test.git/info/exclude
done
git -C /srv/rig-test.git fetch -q /mnt/mega/free-llm-studio +refs/heads/installed:refs/heads/installed
if [ ! -x /root/rig-test-venv/bin/python ]; then
  uv venv -q --system-site-packages /root/rig-test-venv
  uv pip install -q --python /root/rig-test-venv/bin/python pytest==9.1.1 pytest-xdist==3.8.0 pytest-testmon==2.2.0
fi
# The panel's browser tests (tier 3) and rig/panel-smoke: Playwright, pinned to the Chromium already cached in /root/.cache/ms-playwright
# (chromium-1243 = Chrome for Testing 153.0.8010.12 = playwright 1.63.0; `ls ~/.cache/ms-playwright` shows which build the host holds).
# A new Playwright version wants its own browser build, which is a download: change this pin only together with
# `/root/rig-test-venv/bin/python -m playwright install chromium`. Idempotent; touches no other package of the venv.
uv pip install -q --python /root/rig-test-venv/bin/python playwright==1.63.0 greenlet==3.5.6 pyee==13.0.1 typing-extensions==4.16.0
[ -d /root/.cache/ms-playwright/chromium_headless_shell-1243 ] || /root/rig-test-venv/bin/python -m playwright install chromium
mv /root/rig-rig_testmon_compat.py.new "$(/root/rig-test-venv/bin/python -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])')/rig_testmon_compat.py"
mkdir -p /var/lib/rig-slots /var/lib/rig-test-base
# retire the other ways of running pytest on this host (every run goes through pt.py: seats, timeout, -n, the memory cap's wait)
retired=/root/retired-test-scripts-$d
for f in /root/*.sh; do
  case $f in /root/pt.sh|/root/suite.sh|/root/pt-legacy.sh) continue;; esac
  [ -f "$f" ] && grep -q -e '-m pytest' "$f" && { mkdir -p "$retired"; mv "$f" "$retired/"; echo "retired: $f -> $retired/"; }
done
for f in /root/suite.sh /root/pt-legacy.sh; do
  [ -f "$f" ] && grep -q 'RETIRED' "$f" && continue
  [ -f "$f" ] && { mkdir -p "$retired"; cp -p "$f" "$retired/"; }
  printf '#!/bin/bash\n# RETIRED %s (rig-host-2026-10-19-agent-test-runs-starve-devtools): every test run on CT 109 goes through /root/pt.py.\necho "%s is retired: it ran pytest outside pt.py. From a checkout: rig/slot-test <slot> <test files> | --affected | --full (operator)"\nexit 2\n' "$d" "$f" > "$f"
  chmod 755 "$f"; echo "stub: $f (original in $retired/)"
done
printf '17 * * * * root /root/pt.sh --gc 24 >> /var/log/rig-slots-gc.log 2>&1\n' > /etc/cron.d/rig-slots-gc
echo "installed: $(/root/rig-test-venv/bin/python -m pytest --version 2>&1 | head -1), installed branch $(git -C /srv/rig-test.git rev-parse --short installed)"
EOF
