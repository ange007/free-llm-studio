# -*- coding: utf-8 -*-
"""The manifest and the leak check, corrected by what the first build actually found.

Three findings from `make-core.sh`, all of them real:

* **`devtools-stacks/systemd` cannot travel as a directory.** It holds 54 files, most of them this rig's:
  `openhands-serve.service` carries our project names, `shadow-*` and `stacks-backup` are the mirror's,
  `review-server` is the panel's. The core units are named one by one, the way the host-scripts already are.
* **two files trip the key scanner on purpose.** `.github/workflows/checks.yml` and `llm-verify` contain the
  *patterns* that find keys, not keys. A scanner that finds itself teaches the reader to ignore it, so those
  two are allowed by name, with the reason.
* **the installer, the launcher and the workstation key were missing.** The build produced 109 files and no
  way in.
"""
import io
import re

MANIFEST = "/mnt/mega/free-llm/rig/core-manifest.py"
MAKE = "/mnt/mega/free-llm/rig/make-core.sh"

# ---------------------------------------------------------------- the manifest
text = io.open(MANIFEST, encoding="utf-8").read()

OLD = '    ("devtools-stacks/systemd", "the units and timers: without them a reader has the tools and no schedule"),\n'
if OLD in text:
    text = text.replace(OLD, "", 1)
    print("  the systemd directory no longer travels whole")

# units, named. Everything else in that directory belongs to the rig.
UNITS = '''
# The units, one by one. That directory holds 54 files and most of them are this rig's: the canvas server,
# the panel, the mirror's snapshots. A directory copy published our project names on the first build.
UNITS_CORE = [
    ("litellm.service", "the gateway itself"),
    ("model-guard.service", "the lanes, measured at agent request size"),
    ("model-guard.timer", "one lane per pass, 45 minutes"),
    ("model-guard-sweep.service", "the full four-lane sweep"),
    ("model-guard-sweep.timer", "once a day, before the router re-checks itself"),
    ("model-refusals.service", "deny what refuses our request size"),
    ("model-refusals.timer", "every ten minutes"),
    ("model-repair.service", "probe the tiers and repair what is dead"),
    ("model-repair.timer", "every two hours"),
    ("model-daily-cap.service", "daily allowances into denies"),
    ("model-daily-cap.timer", "every half hour"),
    ("model-widen.service", "widen the chains with what passes a call check"),
    ("model-widen.timer", "nightly"),
    ("model-prune.service", "remove what the providers have removed"),
    ("model-prune.timer", "daily"),
    ("model-autoroute-check.service", "what the router would change"),
    ("model-autoroute-check.timer", "daily"),
    ("model-autoroute-apply.service", "and applying it"),
    ("model-autoroute-apply.timer", "weekly"),
    ("model-watch.service", "does each tier answer with its own primary"),
    ("model-watch.timer", "daily"),
    ("litellm-unpin.service", "lift the pins that have expired"),
    ("litellm-unpin.timer", "daily"),
    ("openrouter-watch.service", "the free band and when it resets"),
    ("openrouter-watch.timer", "hourly"),
    ("opencode-usage.service", "the paid purse and its window"),
    ("opencode-usage.timer", "hourly"),
]
'''
if "UNITS_CORE" not in text:
    text = text.replace("\n# What must never travel", UNITS + "\n# What must never travel", 1)
    print("  UNITS_CORE added")

OLD = '''    ("SETUP-CORE.md", "how to install the gateway on a clean host"),'''
NEW = '''    ("SETUP-CORE.md", "how to install the gateway on a clean host"),
    ("install.sh", "one command on a clean host: packages, tools, units, one key, both protocols proved"),'''
if '("install.sh"' not in text:
    text = text.replace(OLD, NEW, 1)
    print("  install.sh added")

OLD = '''HOST_SCRIPTS_CORE = [
    ("litellm-backup", "a copy of the policy and the config, on a schedule"),
    ("model-watch", "the daily check that each tier answers with its own primary - measurement only"),
]'''
NEW = '''HOST_SCRIPTS_CORE = [
    ("model-watch", "the daily check that each tier answers with its own primary - measurement only"),
]'''
if "litellm-backup" in text:
    text = text.replace(OLD, NEW, 1)
    print("  litellm-backup dropped: it is not in the tree")

# and the units have to be copied by the builder, so the manifest carries them
OLD = '''manifest = {
    "version": 1,'''
NEW = '''manifest = {
    "version": 2,
    "units": [{"name": name, "why": why} for name, why in UNITS_CORE],'''
if '"units"' not in text:
    text = text.replace(OLD, NEW, 1)
    print("  the manifest carries the unit list")

OLD = '''includes += ["devtools-stacks/host-scripts/" + name for name, _ in HOST_SCRIPTS_CORE]'''
NEW = '''includes += ["devtools-stacks/host-scripts/" + name for name, _ in HOST_SCRIPTS_CORE]
includes += ["devtools-stacks/systemd/" + name for name, _ in UNITS_CORE]'''
if "devtools-stacks/systemd/\" + name" not in text:
    text = text.replace(OLD, NEW, 1)

io.open(MANIFEST, "w", encoding="utf-8", newline="\n").write(text)
print("  manifest script updated")

# ---------------------------------------------------------------- the builder
text = io.open(MAKE, encoding="utf-8").read()

OLD = '''for tool in manifest.get("host_scripts") or []:'''
NEW = '''for unit in manifest.get("units") or []:
    source = src / "devtools-stacks" / "systemd" / unit["name"]
    if not source.is_file():
        print("   missing unit: %s" % unit["name"])
        continue
    destination = out / "devtools-stacks" / "systemd" / unit["name"]
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    copied += 1

for tool in manifest.get("host_scripts") or []:'''
if "missing unit:" not in text:
    text = text.replace(OLD, NEW, 1)
    print("  the builder copies the named units")

OLD = '''found=$(grep -rlE 'sk-[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{30,}|ghp_[A-Za-z0-9]{30,}|xoxb-|nvapi-[A-Za-z0-9_-]{20,}' "$OUT" 2>/dev/null | head -5)'''
NEW = '''# Two files contain the *patterns* that find keys rather than keys: the CI check and `llm-verify`. A
# scanner that finds itself trains the reader to ignore it.
found=$(grep -rlE 'sk-[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{30,}|ghp_[A-Za-z0-9]{30,}|xoxb-|nvapi-[A-Za-z0-9_-]{20,}' "$OUT" 2>/dev/null \\
        | grep -v '\\.github/workflows/checks.yml' | grep -v '/llm-verify$' | head -5)'''
if "A\n# scanner that finds itself" not in text:
    text = text.replace(OLD, NEW, 1)
    print("  the key scanner no longer finds itself")

io.open(MAKE, "w", encoding="utf-8", newline="\n").write(text)
print("  builder updated")
