"""`flutter test --reporter expanded` (the flutter344 pack's unit suite). Each line is `MM:SS +passed ~skipped -failed: <test>`, a failed
test ends in ` [E]` and its reason follows; a test file that did not compile prints `Failed to load "<file>":` and the compiler's
`<file>:<line>:<col>: Error: ...` lines; the last line is `... All tests passed!` or `... Some tests failed.`."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "flutter-test"
PROGRESS = re.compile(r"^\s*\d+:\d+ \+(?P<p>\d+)(?: ~(?P<s>\d+))?(?: -(?P<f>\d+))?: (?P<rest>.*)$")
LOAD = re.compile(r"Failed to load \"(?P<file>[^\"]+)\":?\s*(?P<why>.*)")
KEEP_LINE = re.compile(r"\[E\]\s*$|^\s*\d+:\d+ \+\d+.*: (?:Some tests failed|All tests passed)|Failed to load \"|^\s*(?:Expected|Actual):"
                       r"|\.dart \d+:\d+|\.dart:\d+:\d+: Error|^No tests ran|Test directory \"[^\"]+\" not found")
NONE_RAN = re.compile(r"(?im)^\s*(No tests ran\.?|No tests were found\.?|No tests match .*)$")
MISSING = re.compile(r"(?im)^\s*(Test directory \"[^\"]+\" not found\.?|rig: no test files)\s*$")


def _progress(text):
    return [m for m in (PROGRESS.match(raw) for raw in str(text or "").splitlines()) if m]


def summary(text):
    rows = _progress(text)
    last = rows[-1] if rows else None
    counts = {"passed": int(last.group("p")) if last else 0, "failed": int(last.group("f") or 0) if last else 0,
              "skipped": int(last.group("s") or 0) if last else 0}
    files = {m.group("rest")[len("loading "):].replace("[E]", "").strip() for m in rows if m.group("rest").startswith("loading ")}
    failed_files = {_diag.relative(m.group("file")) for m in LOAD.finditer(str(text or ""))}
    return dict(counts, files_total=len(files), files_failed=len(failed_files),
                reported=bool(rows) and (counts["passed"] + counts["failed"] + counts["skipped"]) > 0)


def failing(text):
    """([{id, file, line, message}], complete): the tests marked [E] (a file that did not load is `load_site`'s, but the runner counts it
    as a failed test too), and whether the two together are as many as the runner's failed count."""
    out, seen, lines, unloaded = [], set(), str(text or "").splitlines(), 0
    for i, raw in enumerate(lines):
        found = PROGRESS.match(raw)
        if not found or not found.group("rest").rstrip().endswith("[E]"):
            continue
        if found.group("rest").startswith("loading "):
            unloaded += 1
            continue
        name = found.group("rest").rstrip()[:-3].strip()
        where = re.match(r"^(?P<file>\S+_test\.dart): (?P<test>.+)$", name)
        file, line, message = (_diag.relative(where.group("file")) if where else ""), 0, ""
        for follow in lines[i + 1:i + 30]:
            if PROGRESS.match(follow):
                break
            spot = re.search(r"(\S+_test\.dart) (\d+):\d+", follow)
            if spot and not line:
                file, line = file or _diag.relative(spot.group(1)), int(spot.group(2))
            if not message and follow.strip() and not follow.strip().startswith(("package:", "dart:", "===")):
                message = " ".join(follow.split())[:200]
        if name not in seen:
            seen.add(name)
            out.append({"id": name, "file": file, "line": line, "message": message})
    return out, len(out) + unloaded >= summary(text)["failed"]


def load_site(text):
    text, out = str(text or ""), []
    for found in LOAD.finditer(text):
        file = _diag.relative(found.group("file"))
        diag = next(iter(_diag.diagnostics(text[found.end():found.end() + 4000])), None)
        out.append({"file": diag["file"] if diag else file, "line": diag["line"] if diag else 0,
                    "why": (diag["message"] if diag else found.group("why").strip() or "did not load")[:200]})
    return out


def not_collected(text):
    found = NONE_RAN.search(str(text or ""))
    return " ".join(found.group(1).split())[:160] if found and not summary(text)["reported"] else ""


def missing(text):
    found = MISSING.search(str(text or ""))
    return " ".join(found.group(1).split())[:160] if found else ""


def line(counts):
    text = "Tests: %d passed, %d failed, %d skipped" % (counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0))
    return text + (" · %d test file(s) failed to load" % counts["files_failed"] if counts.get("files_failed") else "")


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
