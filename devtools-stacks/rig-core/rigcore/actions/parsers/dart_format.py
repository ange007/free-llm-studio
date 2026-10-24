"""`dart format --output=none --set-exit-if-changed <dirs>` (the flutter344 pack's lint suite, advisory): `Changed <file>` per file that
would change, then `Formatted N files (M changed) in S seconds.`."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "dart-format"
CHANGED = re.compile(r"(?m)^\s*Changed (\S+)\s*$")
TOTAL = re.compile(r"(?im)^\s*Formatted (\d+) files? \((\d+) changed\)")
KEEP_LINE = re.compile(r"^\s*Changed \S|^\s*Formatted \d+ files?")


def summary(text):
    total = TOTAL.search(str(text or ""))
    changed = CHANGED.findall(str(text or ""))
    files = int(total.group(1)) if total else 0
    failed = int(total.group(2)) if total else len(changed)
    return {"passed": max(0, files - failed), "failed": failed, "skipped": 0, "files_total": files, "files_failed": failed, "reported": bool(total)}


def failing(text):
    out = [{"id": _diag.relative(f), "file": _diag.relative(f), "line": 0, "message": "not formatted"} for f in CHANGED.findall(str(text or ""))]
    return out, len(out) >= summary(text)["failed"]


def load_site(text):
    return []


def not_collected(text):
    return ""


def missing(text):
    found = re.search(r"(?im)^\s*(No file or directory found at .*)$", str(text or ""))
    return found.group(1)[:160] if found else ""


def line(counts):
    return "Format: %d of %d file(s) would change" % (counts.get("failed", 0), counts.get("files_total", 0))


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
