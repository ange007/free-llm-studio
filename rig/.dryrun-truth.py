# -*- coding: utf-8 -*-
"""Does `provider-apply --dry-run` write? Measured rather than argued.

The audit says it does. Reading it, every branch has a `if dry_run:` guard - so the claim is either wrong
or it happens somewhere the guards do not cover (`catalogue_refresh`, `plan_check`, the result file, the
request file itself). The way to know is to take the mtimes of everything it could touch, run it against a
request it will accept, and compare.

The request used is `action: check` for a provider that is already configured, with no secret in it - the
cheapest thing the tool will accept.
"""
import io
import json
import os
import subprocess
import time

WATCH = ["/etc/litellm/.env", "/etc/litellm/providers.yaml", "/etc/litellm/config.yaml",
         "/etc/litellm/model-catalog.json", "/etc/litellm/quality-index.json",
         "/etc/litellm/providers-state.json", "/etc/litellm/provenance.json"]
INBOX = "/var/lib/provider-requests"
NAME = "zz-dryrun-probe.json"


def snapshot():
    out = {}
    for path in WATCH:
        try:
            stat = os.stat(path)
            out[path] = (stat.st_mtime, stat.st_size)
        except OSError:
            out[path] = None
    return out


os.makedirs(INBOX, exist_ok=True)
request = {"provider": "groq", "action": "check", "written": int(time.time()),
           "why": "measuring whether --dry-run writes anything"}
path = os.path.join(INBOX, NAME)
io.open(path, "w", encoding="utf-8").write(json.dumps(request))
os.chmod(path, 0o600)

before = snapshot()
run = subprocess.run(["/usr/local/bin/provider-apply", "--dry-run"], capture_output=True, text=True)
after = snapshot()

print("  exit %d" % run.returncode)
for line in (run.stdout or "").strip().split("\n")[-6:]:
    print("  | " + line[:150])

changed = [path_ for path_ in WATCH if before.get(path_) != after.get(path_)]
print("  files changed by --dry-run: %s" % (", ".join(p.split("/")[-1] for p in changed) or "none"))

leftovers = [n for n in os.listdir(INBOX) if n.startswith("zz-dryrun-probe")]
print("  the request file after the run: %s" % (", ".join(sorted(leftovers)) or "consumed"))
for name in leftovers:
    os.unlink(os.path.join(INBOX, name))
print("  cleaned up")
