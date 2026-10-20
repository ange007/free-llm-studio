#!/usr/bin/env python3
"""rig-portability-2026-09-22 (4/5): rig-hv-pull's NOTIFY_CT (a Proxmox container id) had no override of
any kind, while --repo-url three lines earlier in the same file shows the override pattern this file
already uses elsewhere.

rig-hv-pull:104 was `NOTIFY_CT = "104"`, used only by `tell()`'s `pct exec` call - a rig with rig-notify
in a different container would need a source edit.

Fix: `NOTIFY_CT = os.environ.get("NOTIFY_CT", "104")` (the environment-wins convention every rig.conf
reader in this repo already uses) plus a `--notify-ct` argparse flag defaulting to that value, same shape
as `--repo-url`. `tell()` takes the resolved id as a parameter instead of reading the module-level
constant directly, so the CLI flag actually reaches it.

This script runs only on the hypervisor (`pct` needs it), which is not one of the three hosts this task
had ssh access to (gateway 192.168.1.162, devtools 192.168.1.232, app host 192.168.1.247) - no live-host
md5 proof was possible here. Proved instead by importing the patched module directly (its top level does
not touch the network) and checking: no override still resolves to "104" (byte-identical to the old
literal), a `--notify-ct` flag overrides it, and `$NOTIFY_CT` overrides the module-level default too.

Idempotent (checked against the new `NOTIFY_CT = os.environ.get(...)` line), ast.parse before install,
.bak- beside the changed file, atomic replace after fsync, mode preserved via shutil.copystat.
"""
import ast
import os
import pathlib
import shutil
import sys

LIVE = "/usr/local/bin/rig-hv-pull"
SLUG = "rig-hv-pull-notify-ct-override"

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else LIVE)
src = original = target.read_text(encoding="utf-8")

OLD_CONST = (
    'NOTIFY_CT = "104"                    # the only container that carries rig-notify (measured 2026-09-13,\n'
    'NOTIFY_BIN = "/usr/local/bin/rig-notify"  # rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py:159)\n'
)
NEW_CONST = (
    '# rig-portability-2026-09-22: was a bare literal with no override of any kind, unlike --repo-url three\n'
    '# lines up. $NOTIFY_CT overrides the default the same way an environment wins over a rig.conf value\n'
    '# everywhere else in this repo; --notify-ct below overrides it again, same shape as --repo-url.\n'
    'NOTIFY_CT = os.environ.get("NOTIFY_CT", "104")  # the only container that carries rig-notify (measured\n'
    'NOTIFY_BIN = "/usr/local/bin/rig-notify"  # 2026-09-13, rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py:159)\n'
)

OLD_TELL = (
    'def tell(text, dry_run):\n'
    '    """Best-effort, same channel every other host-resident guard on this rig already uses:\n'
    '    `pct exec 104 -- rig-notify --urgent` (see rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py\'s\n'
    '    own `tell()`). Never fatal - a change that installed correctly and could not be announced is still\n'
    '    installed."""\n'
    '    if dry_run:\n'
    '        print("  (dry-run, would notify: %s)" % text[:160])\n'
    '        return\n'
    '    try:\n'
    '        subprocess.run(["pct", "exec", NOTIFY_CT, "--", NOTIFY_BIN, "--urgent", text],\n'
    '                        capture_output=True, timeout=45)\n'
    '    except OSError:\n'
    '        pass\n'
)
NEW_TELL = (
    'def tell(text, dry_run, notify_ct=NOTIFY_CT):\n'
    '    """Best-effort, same channel every other host-resident guard on this rig already uses:\n'
    '    `pct exec 104 -- rig-notify --urgent` (see rig/.nothing-reboots-the-hypervisor-pvestatd-probe.py\'s\n'
    '    own `tell()`). Never fatal - a change that installed correctly and could not be announced is still\n'
    '    installed."""\n'
    '    if dry_run:\n'
    '        print("  (dry-run, would notify: %s)" % text[:160])\n'
    '        return\n'
    '    try:\n'
    '        subprocess.run(["pct", "exec", notify_ct, "--", NOTIFY_BIN, "--urgent", text],\n'
    '                        capture_output=True, timeout=45)\n'
    '    except OSError:\n'
    '        pass\n'
)

OLD_ARGS = (
    '    ap.add_argument("--identity", default=IDENTITY_DEFAULT, help="ssh identity file for the outbound key")\n'
    '    ap.add_argument("--dry-run", action="store_true", help="report what would change; install nothing")\n'
)
NEW_ARGS = (
    '    ap.add_argument("--identity", default=IDENTITY_DEFAULT, help="ssh identity file for the outbound key")\n'
    '    ap.add_argument("--notify-ct", default=NOTIFY_CT, help="Proxmox container id that carries rig-notify "\n'
    '                     "(default from $NOTIFY_CT, else %r)" % NOTIFY_CT)\n'
    '    ap.add_argument("--dry-run", action="store_true", help="report what would change; install nothing")\n'
)

OLD_CALL = (
    '        tell("rig-hv-pull on %s: %s" % (socket.gethostname().split(".")[0], "; ".join(changes)),\n'
    '             args.dry_run or bool(args.root))\n'
)
NEW_CALL = (
    '        tell("rig-hv-pull on %s: %s" % (socket.gethostname().split(".")[0], "; ".join(changes)),\n'
    '             args.dry_run or bool(args.root), args.notify_ct)\n'
)

if NEW_CONST in src and NEW_TELL in src and NEW_ARGS in src and NEW_CALL in src:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

missing = [name for name, anchor in
           (("const", OLD_CONST), ("tell", OLD_TELL), ("args", OLD_ARGS), ("call", OLD_CALL))
           if anchor not in src]
if missing:
    sys.exit("anchor(s) missing: " + ", ".join(missing))

src = src.replace(OLD_CONST, NEW_CONST, 1)
src = src.replace(OLD_TELL, NEW_TELL, 1)
src = src.replace(OLD_ARGS, NEW_ARGS, 1)
src = src.replace(OLD_CALL, NEW_CALL, 1)

ast.parse(src)

backup = target.with_name(target.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(target, backup)

tmp = target.with_name(target.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(src)
    fh.flush()
    os.fsync(fh.fileno())
shutil.copystat(target, tmp)
os.replace(tmp, target)

installed = target.read_text(encoding="utf-8")
assert 'NOTIFY_CT = os.environ.get("NOTIFY_CT", "104")' in installed
assert "def tell(text, dry_run, notify_ct=NOTIFY_CT):" in installed
assert '"--notify-ct"' in installed
print("%s: installed into %s (backup %s)" % (SLUG, target, backup.name))
