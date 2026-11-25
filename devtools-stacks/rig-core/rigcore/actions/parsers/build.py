"""A build (`flutter build web`, `go build`): the compiler's `<file>:<line>[:<col>]: <message>` lines and its own last words (`Compilation
failed.`, `Error: ...`). The exit code is the verdict; a diagnostic is the unit of `failed`."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "build"
KEEP_LINE = re.compile(r"^\s*\S+\.(?:dart|go|ts|tsx|js|vue|py|gd|c|cc|cpp|h|hpp|ino):\d+(?::\d+)?: |^\s*Error: |Compilation failed|^\s*error:|^\s*# \S+|^rig: not configured")


def summary(text):
    found = _diag.diagnostics(text)
    return {"passed": 0, "failed": len(found), "skipped": 0, "files_total": 0, "files_failed": len({d["file"] for d in found}),
            "reported": True}


def failing(text):
    return _diag.diagnostics(text), True


def load_site(text):
    return []


def not_collected(text):
    return ""


def missing(text):
    found = re.search(r"(?m)^(?:Error: )?(No pubspec\.yaml file found.*|go\.mod file not found.*|.*matched no packages.*|rig: not configured.*)$", str(text or ""))
    return found.group(1).strip()[:160] if found else ""


def line(counts):
    return "Build: %d error(s)" % counts["failed"] if counts.get("failed") else "Build: no compiler error"


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
