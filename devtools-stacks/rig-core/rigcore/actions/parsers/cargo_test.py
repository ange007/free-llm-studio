"""`cargo test` (a rust pack's unit suite): one `test <path> ... ok|FAILED|ignored` line per test, a `---- <path> stdout ----` block per
failure with `thread '<path>' panicked at <file>:<line>:<col>:` and the message, and a `test result: ok|FAILED. N passed; M failed; K ignored`
line per test binary (the library, each integration test, the doc-tests). A crate that does not compile prints `error[E...]: <message>` /
` --> <file>:<line>:<col>` and `could not compile`: that is `load_site`, never a red test."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "cargo-test"
RESULT = re.compile(r"(?m)^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored")
ONE = re.compile(r"(?m)^test (?P<id>\S+) \.\.\. (?P<what>ok|FAILED|ignored)\s*$")
PANIC = re.compile(r"thread '(?P<id>[^']+)' panicked at (?P<file>[^\s:]+\.rs):(?P<line>\d+)(?::\d+)?:?\s*\n?(?P<msg>[^\n]*)")
ERROR = re.compile(r"(?m)^error(?:\[E\d+\])?: (?P<msg>.+)\n\s*--> (?P<file>[^\s:]+\.rs):(?P<line>\d+)")
KEEP_LINE = re.compile(r"^test \S+ \.\.\. FAILED$|^test result: |panicked at |^error(?:\[E\d+\])?: |^\s+--> \S+\.rs:\d+|could not compile"
                       r"|^---- \S+ stdout ----$|^running 0 tests$")


def summary(text):
    rows = RESULT.findall(str(text or ""))
    passed, failed, ignored = (sum(int(r[i]) for r in rows) for i in range(3))
    broken = 1 if re.search(r"could not compile", str(text or "")) else 0
    return {"passed": passed, "failed": failed, "skipped": ignored, "files_total": len(rows), "files_failed": broken,
            "reported": bool(rows) and passed + failed + ignored > 0}


def failing(text):
    text = str(text or "")
    where = {m.group("id"): m for m in PANIC.finditer(text)}
    out, seen = [], set()
    for found in ONE.finditer(text):
        if found.group("what") != "FAILED" or found.group("id") in seen:
            continue
        seen.add(found.group("id"))
        spot = where.get(found.group("id"))
        out.append({"id": found.group("id"), "file": _diag.relative(spot.group("file")) if spot else "", "line": int(spot.group("line")) if spot else 0,
                    "message": " ".join(spot.group("msg").split())[:200] if spot else ""})
    return out, len(out) >= summary(text)["failed"]


def load_site(text):
    text = str(text or "")
    if "could not compile" not in text:
        return []
    return [{"file": _diag.relative(m.group("file")), "line": int(m.group("line")), "why": " ".join(m.group("msg").split())[:200]}
            for m in ERROR.finditer(text)] or [{"file": "", "line": 0, "why": "could not compile"}]


def not_collected(text):
    rows = RESULT.findall(str(text or ""))
    return "running 0 tests" if rows and not summary(text)["reported"] else ""


def missing(text):
    found = re.search(r"(?m)^(error: could not find `Cargo\.toml`.*|rig: no test files)$", str(text or ""))
    return found.group(1)[:160] if found else ""


def line(counts):
    text = "Tests: %d passed, %d failed, %d ignored" % (counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0))
    return text + (" · the crate did not compile" if counts.get("files_failed") else "")


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
