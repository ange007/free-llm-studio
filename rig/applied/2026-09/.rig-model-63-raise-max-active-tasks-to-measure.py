# -*- coding: utf-8 -*-
"""Raise MAX_ACTIVE_TASKS to 4, so rig-model-63's own N>2 comparison can finally be measured.

`rig-model-63`'s gate is built, deployed and proven cheap (worst p95 121us across every lane, measured
against a real Router). What its acceptance line asks for - "N concurrent rooms (N > 2) run to completion
without a rate-limit failure that a 30s wait could not have absorbed" - cannot be measured while the cap
stays at 2, and the task's own text forbids raising it before this point ("Then, and only then, the cap").
Owner authorised raising it to 4 now, specifically to take this measurement.

`MAX_ACTIVE_TASKS` (bridge.py:1393) reads `os.environ.get("MAX_ACTIVE_TASKS", "2")` - never set in
`oh-telegram/compose.yaml`'s `environment:` block, so the container has run on the code default the whole
time. This adds it explicitly rather than relying on a default staying findable.

Run on LXC 109 (where the container lives) and mirrored into the repo. Idempotent: running it twice
changes nothing the second time.
"""
import ast
import io
import os
import shutil
import sys

COMPOSE = os.environ.get("OH_TELEGRAM_COMPOSE", "/opt/stacks/oh-telegram/compose.yaml")

text = io.open(COMPOSE, encoding="utf-8").read()
before = text

OLD = "      - ASK_BUTTONS=on\n"
NEW = ("      - ASK_BUTTONS=on\n"
      "      # rig-model-63: raised from the code default (2) to measure the gate's own acceptance line -\n"
      "      # N>2 concurrent rooms with no rate-limit failure a 30s wait could not absorb. Revert to 2\n"
      "      # (or remove the line) once that measurement is taken and recorded in the task file.\n"
      "      - MAX_ACTIVE_TASKS=4\n")
if "MAX_ACTIVE_TASKS" not in text:
    assert OLD in text, "the environment block is not where this patch expects it"
    text = text.replace(OLD, NEW, 1)
    print("  MAX_ACTIVE_TASKS=4 added")

if text == before:
    print("  already patched, nothing to do")
    sys.exit(0)

# YAML, not Python - ast.parse doesn't apply; a plain load is the equivalent safety check available
# without adding a PyYAML dependency to this throwaway script's requirements.
try:
    import yaml
    yaml.safe_load(text)
except ImportError:
    pass                                                          # best effort; compose itself will refuse a bad file
except Exception as error:                                        # noqa: BLE001
    raise SystemExit("patched file is not valid YAML: %s" % error)

backup = COMPOSE + ".bak-maxactive4"
if not os.path.exists(backup):
    shutil.copy2(COMPOSE, backup)
mode = os.stat(COMPOSE).st_mode & 0o777
fresh = COMPOSE + ".new"
with io.open(fresh, "w", encoding="utf-8") as handle:
    handle.write(text)
os.chmod(fresh, mode)
os.replace(fresh, COMPOSE)
print("  installed: %s (backup %s)" % (COMPOSE, backup))
