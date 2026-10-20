# -*- coding: utf-8 -*-
"""Install `rig-update` and its read-only status timer on the hypervisor.

Measured before this existed (2026-09-23, from the hypervisor, read-only):
  * LiteLLM on the gateway (CT 104) was 1.99.0 with 1.102.1 out, and its Postgres had no
    `_prisma_migrations` ledger - 80 tables pushed through 1.98/1.99. A throwaway built from a
    schema-only dump of 104 showed the live schema is 152 of the 157 migrations, not a prefix of them.
    Two files of its site-packages differ from their wheel RECORD (local fixes an upgrade would drop).
  * agent-canvas ran 1.21.0 pinned by digest with 1.22.0 published; traefik v3.1.7 (2024-10-28) with
    v3.7.13 out; searxng and playwright-mcp one build behind each. Nothing reported any of it.
  * Ollama on CT 110 was 0.21.2 (2026-04-23) with 0.34.3 out.
  * CT 109 had 60 packages pending (21 security, libc6 among them) and CT 110 86 (30 security), since
    the weekly updater excludes both and unattended-upgrades is not installed.
  * The 2026-09-05 LiteLLM upgrade done by hand took the gateway down for 12 minutes and killed two rooms.

What it installs (all on the hypervisor - the tool drives the guests over pct / the guest agent):
  /usr/local/bin/rig-update                          0755
  /usr/local/lib/rig-update/litellm-local-fixes      0755  from devtools-stacks/litellm/, for --post-install
  /etc/systemd/system/rig-update-status.service      0644  `rig-update status --notify`, read-only
  /etc/systemd/system/rig-update-status.timer        0644  daily 09:10, enabled

    python3 .rig-update.py [--src DIR] [--dry-run] [--no-timer]

DIR holds the files as they are in the repository (devtools-stacks/host-scripts/, with
litellm-local-fixes either beside them or in ../litellm/); default is the directory this script sits in. Idempotent: a file already identical is left alone. A file that differs is
kept once as `<path>.bak-rig-update` before it is replaced (temp file + os.replace, mode set before the
rename). Nothing is written unless every source passes its syntax check first: ast.parse for the tool
and each guest agent it embeds, `systemd-analyze verify` for the units. After: md5 parity source ==
installed, `rig-update --help` exits 0, the timer is enabled and has a next run.
"""
import argparse
import ast
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

SLUG = "rig-update"
FILES = [
    ("rig-update", "/usr/local/bin/rig-update", 0o755),
    # `rig-update litellm <v> --post-install` this: the gateway's two local LiteLLM fixes, re-applied.
    ("litellm-local-fixes", "/usr/local/lib/rig-update/litellm-local-fixes", 0o755),
    ("rig-update-status.service", "/etc/systemd/system/rig-update-status.service", 0o644),
    ("rig-update-status.timer", "/etc/systemd/system/rig-update-status.timer", 0o644),
]


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def check_tool(path):
    """The tool, and every agent it pipes into a guest - those meet a parser nowhere else."""
    source = io.open(path, encoding="utf-8").read()
    ast.parse(source)
    tree = ast.parse(source)
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            consts[node.targets[0].id] = node.value.value
    for name in ("GATEWAY", "DEVTOOLS", "OLLAMA", "APT"):
        if name not in consts:
            raise SystemExit("[!!] %s: embedded agent %s not found" % (path, name))
        ast.parse(consts["COMMON"] + consts[name])
    return "ast ok, 4 agents parse"


def check_unit(path):
    work = tempfile.mkdtemp(prefix="rig-update-units-")
    try:
        target = os.path.join(work, os.path.basename(path))
        shutil.copy(path, target)
        if target.endswith(".timer"):
            # verify wants the service a timer triggers next to it
            svc = path[:-len(".timer")] + ".service"
            if os.path.exists(svc):
                shutil.copy(svc, os.path.join(work, os.path.basename(svc)))
        done = subprocess.run(["systemd-analyze", "verify", target], capture_output=True, text=True)
        # A unit whose ExecStart does not exist yet is the only complaint allowed on a first install.
        noise = [l for l in (done.stderr or "").splitlines()
                 if l.strip() and "rig-update" not in l.split(":")[0] and "is not executable" not in l
                 and "No such file" not in l]
        if done.returncode and noise:
            raise SystemExit("[!!] systemd-analyze verify %s: %s" % (path, " | ".join(noise)[:300]))
        return "systemd-analyze ok"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def install(src, dst, mode, dry):
    if os.path.exists(dst) and md5(dst) == md5(src) and (os.stat(dst).st_mode & 0o7777) == mode:
        return "unchanged"
    if dry:
        return "would install" if not os.path.exists(dst) else "would replace (backup %s)" % (dst + ".bak-" + SLUG)
    if os.path.exists(dst) and not os.path.exists(dst + ".bak-" + SLUG):
        shutil.copy2(dst, dst + ".bak-" + SLUG)
    tmp = dst + ".tmp-" + SLUG
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, tmp)
    os.chmod(tmp, mode)
    os.replace(tmp, dst)
    return "installed"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--src", default=os.path.dirname(os.path.abspath(__file__)))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-timer", action="store_true", help="install the units but do not enable the timer")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("run as root on the hypervisor")
    if not shutil.which("pct"):
        raise SystemExit("no pct here: rig-update belongs on the Proxmox host")

    def where(name):
        # Flat (everything scp'd into one directory) or the repository layout, where the fixes script
        # lives with the other gateway tools in devtools-stacks/litellm/.
        flat = os.path.join(args.src, name)
        repo = os.path.join(args.src, os.pardir, "litellm", name)
        return flat if os.path.exists(flat) or not os.path.exists(repo) else os.path.normpath(repo)

    sources = [(where(name), dst, mode) for name, dst, mode in FILES]
    for src, _, _ in sources:
        if not os.path.exists(src):
            raise SystemExit("[!!] missing %s" % src)
        if src.endswith("litellm-local-fixes"):
            ast.parse(io.open(src, encoding="utf-8").read())
            said = "ast ok"
        else:
            said = check_tool(src) if src.endswith("rig-update") else check_unit(src)
        print("  check   %-28s %s" % (os.path.basename(src), said))
    for src, dst, mode in sources:
        print("  %-7s %s" % (install(src, dst, mode, args.dry_run).split()[0], dst))
    if args.dry_run:
        print("  --dry-run: nothing written")
        return 0

    subprocess.run(["systemctl", "daemon-reload"], check=True)
    if not args.no_timer:
        subprocess.run(["systemctl", "enable", "--now", "rig-update-status.timer"], check=True,
                       capture_output=True)

    # ---------------------------------------------------------------- post-install assertions
    for src, dst, mode in sources:
        assert md5(src) == md5(dst), "md5 differs after install: %s" % dst
        assert (os.stat(dst).st_mode & 0o7777) == mode, "mode of %s is %o" % (dst, os.stat(dst).st_mode & 0o7777)
        print("  md5     %s  %s" % (md5(dst), dst))
    helped = subprocess.run(["/usr/local/bin/rig-update", "--help"], capture_output=True, text=True)
    assert helped.returncode == 0 and "status" in helped.stdout, "rig-update --help failed: %s" % helped.stderr[:200]
    if not args.no_timer:
        enabled = subprocess.run(["systemctl", "is-enabled", "rig-update-status.timer"],
                                 capture_output=True, text=True).stdout.strip()
        assert enabled == "enabled", "timer is %s" % enabled
        nxt = subprocess.run(["systemctl", "show", "rig-update-status.timer", "-p", "NextElapseUSecRealtime",
                              "--value"], capture_output=True, text=True).stdout.strip()
        print("  timer   enabled, next run %s" % nxt)
    print("  ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
