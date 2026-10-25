"""`pytest -q -rfE` (a python pack's unit suite): the short summary names every failure as `FAILED <nodeid> - <message>` and every error as
`ERROR <nodeid or file> - <message>`; the last line counts (`1 failed, 2 passed in 0.12s`, `no tests ran in 0.01s`). A file that did not
import is `ERROR collecting <file>` / `ERROR <file>` with no `::`: that is `load_site`, never a red test."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "pytest"
COUNTS = re.compile(r"(\d+) (passed|failed|skipped|errors?|xfailed|xpassed|deselected)")
TOTAL = re.compile(r"(?m)^=*\s*((?:\d+ \w+(?:, )?)+|no tests ran)(?: in [\d.]+s)?(?: \([^)]*\))?\s*=*\s*$")
SHORT = re.compile(r"(?m)^(?P<kind>FAILED|ERROR) (?P<id>\S+)(?: - (?P<msg>.*))?$")
AT = re.compile(r"(?m)^(?P<file>[\w./-]+\.py):(?P<line>\d+): \w*")
KEEP_LINE = re.compile(r"^(?:FAILED|ERROR) \S|^=+ .*(?:passed|failed|error|no tests ran).* =+$|^\d+ (?:passed|failed)|^E\s+\S"
                       r"|^[\w./-]+\.py:\d+: |no tests ran|rig: no test files|^ERROR collecting ")


def _total(text):
    found = TOTAL.findall(str(text or ""))
    return found[-1] if found else ""


def summary(text):
    line = _total(text)
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for number, word in COUNTS.findall(line):
        key = "errors" if word.startswith("error") else word
        if key in counts:
            counts[key] += int(number)
    broken = {item["file"] for item in load_site(text)}
    return {"passed": counts["passed"], "failed": counts["failed"] + counts["errors"] - len(broken), "skipped": counts["skipped"],
            "files_total": 0, "files_failed": len(broken), "reported": bool(line) and line != "no tests ran"}


def failing(text):
    """([{id, file, line, message}], complete): every FAILED (and ERROR of a test, `::` in its id) line of the short summary."""
    out = []
    for found in SHORT.finditer(str(text or "")):
        if found.group("kind") == "ERROR" and "::" not in found.group("id"):
            continue
        node = found.group("id")
        file = node.split("::", 1)[0]
        line = next((int(m.group("line")) for m in AT.finditer(str(text or "")) if m.group("file").endswith(file)), 0)
        out.append({"id": node, "file": _diag.relative(file), "line": line, "message": " ".join((found.group("msg") or "").split())[:200]})
    return out, len(out) >= summary(text)["failed"]


def load_site(text):
    """[{file, line, why}] of the test files that did not import (collection errors)."""
    out, seen = [], set()
    for found in SHORT.finditer(str(text or "")):
        if found.group("kind") == "ERROR" and "::" not in found.group("id") and found.group("id") not in seen:
            seen.add(found.group("id"))
            out.append({"file": _diag.relative(found.group("id")), "line": 0, "why": " ".join((found.group("msg") or "did not import").split())[:200]})
    return out


def not_collected(text):
    return "no tests ran" if _total(text) == "no tests ran" or re.search(r"(?m)^no tests ran", str(text or "")) else ""


def missing(text):
    found = re.search(r"(?m)^(rig: no test files|ERROR: file or directory not found: \S+)", str(text or ""))
    return found.group(1)[:160] if found else ""


def line(counts):
    text = "Tests: %d passed, %d failed, %d skipped" % (counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0))
    return text + (" · %d test file(s) did not import" % counts["files_failed"] if counts.get("files_failed") else "")


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
