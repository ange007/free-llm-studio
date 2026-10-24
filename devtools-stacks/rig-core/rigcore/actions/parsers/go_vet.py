"""`go vet` (the go127 pack's analyze suite): silent when clean; `# <package>` then `<file>:<line>:<col>: <message>` per finding (`vet: ` in
front when the package does not type-check). A finding is the unit: `failed` counts them, the exit code is the verdict."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "go-vet"
KEEP_LINE = re.compile(r"^\s*(?:vet: )?\S+\.go:\d+:\d+: |^# \S+")


def summary(text):
    found = _diag.diagnostics(text)
    return {"passed": 0, "failed": len(found), "skipped": 0, "files_total": 0, "files_failed": len({d["file"] for d in found}),
            "reported": not missing(text)}


def failing(text):
    return _diag.diagnostics(text), True


def load_site(text):
    return []


def not_collected(text):
    found = re.search(r"(?m)^.*matched no packages.*$", str(text or ""))
    return found.group(0).strip()[:160] if found else ""


def missing(text):
    found = re.search(r"(?m)^(?:go: )?(cannot find main module.*|go\.mod file not found.*)$", str(text or ""))
    return found.group(1)[:160] if found else ""


def line(counts):
    return "Vet: %d finding(s)" % counts.get("failed", 0) if counts.get("failed") else "Vet: clean"


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
