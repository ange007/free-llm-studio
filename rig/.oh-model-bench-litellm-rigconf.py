#!/usr/bin/env python3
"""rig-portability-2026-09-22 (1/5): litellm/oh-model-bench read its gateway URL and keys-file path as
bare literals, with no env var and no /etc/rig.conf fallback.

oh-model-bench:26 re-derived PROJECTS_ROOT+KIT_DIR as the literal `/mnt/mega/free-llm/keys.md`, and :28
hardcoded `http://192.168.1.162:4000` (LITELLM_URL) - in the same file that could have imported the
pattern from `rig-overseer` three files over, or the fuller ImportError-safe `rigconf` shim its own
canvas-workspace sibling (`devtools-stacks/canvas-workspace/oh-model-bench`) already carries.

Fix: import `rigconf` (from /usr/local/lib, where `oh-provision`'s generic `*.py` rule installs it),
with the same ImportError-safe inline fallback the canvas-workspace copy uses - this proxy host (LXC 104)
is provisioned on its own, and measured live (2026-09-22, 192.168.1.162) to NOT have rigconf.py at
/usr/local/lib. `rigconf.get(name, fallback)` checks the environment first, then reads /etc/rig.conf
directly, and only then the fallback - a strict superset of `os.environ.get`, and the one that actually
satisfies "a differently configured rig needs no source edit" for a script invoked by hand rather than
through a systemd unit with `EnvironmentFile=/etc/rig.conf`.

Measured old==new on the live gateway before this patch: PROJECTS_ROOT/KIT_DIR/LITELLM_URL are all unset
in that host's own /etc/rig.conf (it only carries RIG_API_ADDR), so every rigconf.get() falls through to
the same fallback default as the literal it replaces - MK and URL computed identically, byte for byte.

Idempotent (checked against the new `KEYS_MD = rigconf.get(...)` line), ast.parse before install,
.bak- beside the changed file, atomic replace after fsync, mode preserved via shutil.copystat.
"""
import ast
import os
import pathlib
import shutil
import sys

LIVE = "/usr/local/bin/oh-model-bench"
SLUG = "oh-model-bench-litellm-rigconf"

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else LIVE)
src = original = target.read_text(encoding="utf-8")

OLD = (
    'import json\n'
    'import re\n'
    'import subprocess\n'
    'import sys\n'
    'import time\n'
    '\n'
    '# On the proxy host the key is in its own env file; the notes copy is the fallback for devtools.\n'
    'MK = subprocess.check_output(\n'
    '    ["bash", "-c",\n'
    '     "grep -m1 -E \'^LITELLM_MASTER_KEY=\' /etc/litellm/.env 2>/dev/null | cut -d= -f2- | tr -d \'\\"\' "\n'
    '     "|| grep -A1 -i \'Master key\' /mnt/mega/free-llm/keys.md | grep -oE \'sk-[A-Za-z0-9_-]+\' | head -1"]\n'
    ').decode().strip()\n'
    'URL = "http://192.168.1.162:4000/v1/chat/completions"\n'
)
NEW = (
    'import io\n'
    'import json\n'
    'import os\n'
    'import re\n'
    'import subprocess\n'
    'import sys\n'
    'import time\n'
    '\n'
    'sys.path.insert(0, "/usr/local/lib")\n'
    'try:\n'
    '    import rigconf                     # /etc/rig.conf: what differs between rigs\n'
    'except ImportError:\n'
    '    # This host may never have run `oh-provision` (rigconf.py installs from host-scripts/*.py to\n'
    '    # /usr/local/lib) - this copy backs up from the proxy host itself, which is provisioned on its own.\n'
    '    # Read /etc/rig.conf directly, same precedence, rather than falling through to a literal that\n'
    '    # would silently bench another rig\'s gateway with another rig\'s key.\n'
    '    class rigconf:                     # noqa: N801\n'
    '        @staticmethod\n'
    '        def get(name, fallback=""):\n'
    '            if os.environ.get(name):\n'
    '                return os.environ[name]\n'
    '            try:\n'
    '                for line in io.open("/etc/rig.conf", encoding="utf-8", errors="replace"):\n'
    '                    line = line.split("#", 1)[0].strip()\n'
    '                    if line.startswith(name + "=") or line.startswith("export " + name + "="):\n'
    '                        return line.split("=", 1)[1].strip().strip(\'"\').strip("\'")\n'
    '            except OSError:\n'
    '                pass\n'
    '            return fallback\n'
    '\n'
    '# rig-portability-2026-09-22: PROJECTS_ROOT+KIT_DIR, not a re-derived literal - matches the notes copy\'s\n'
    '# real path on a rig where either differs.\n'
    'KEYS_MD = rigconf.get("PROJECTS_ROOT", "/mnt/mega") + "/" + rigconf.get("KIT_DIR", "free-llm") + "/keys.md"\n'
    '\n'
    '# On the proxy host the key is in its own env file; the notes copy is the fallback for devtools.\n'
    'MK = subprocess.check_output(\n'
    '    ["bash", "-c",\n'
    '     "grep -m1 -E \'^LITELLM_MASTER_KEY=\' /etc/litellm/.env 2>/dev/null | cut -d= -f2- | tr -d \'\\"\' "\n'
    '     "|| grep -A1 -i \'Master key\' " + KEYS_MD + " | grep -oE \'sk-[A-Za-z0-9_-]+\' | head -1"]\n'
    ').decode().strip()\n'
    'URL = rigconf.get("LITELLM_URL", "http://192.168.1.162:4000") + "/v1/chat/completions"\n'
)

if NEW in src:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

if OLD not in src:
    sys.exit("anchor missing")
src = src.replace(OLD, NEW, 1)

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
assert 'KEYS_MD = rigconf.get("PROJECTS_ROOT"' in installed
assert 'URL = rigconf.get("LITELLM_URL"' in installed
print("%s: installed into %s (backup %s)" % (SLUG, target, backup.name))
