"""`go test -json` (the go127 pack's unit suite): one JSON event per line - `{"Action": run|pass|fail|skip|output|start|build-output|
build-fail, "Package", "Test", "Output"}` - with the compiler's own plain lines between them when a package does not build. A package that
fails with no failing test did not build or set up: that is `load_site`, never a red test. `rig: no test files` is the pack's own line for
a selection with no test package (`missing`)."""
import json
import re

import rigcore.actions.parsers._diag as _diag

NAME = "go-test"
KEEP_LINE = re.compile(r"\"Action\":\"(?:fail|build-fail)\"|--- FAIL:|^FAIL\b|\.go:\d+:|\[build failed\]|\[setup failed\]|^panic:|rig: no test files")
OUTPUT_AT = re.compile(r"^\s*(?P<file>[\w./-]+\.go):(?P<line>\d+): ?(?P<msg>.*)$")


def events(text):
    """[(event dict or None, the raw line)] of a run: None for a line that is not a JSON event (a compiler line, the pack's own line)."""
    out = []
    for raw in str(text or "").splitlines():
        event = None
        if raw.startswith("{"):
            try:
                event = json.loads(raw)
            except ValueError:
                event = None
        out.append((event if isinstance(event, dict) else None, raw))
    return out


def _tests(text):
    """{(package, test): final action} for every test that ended (a subtest counts as its own test)."""
    out = {}
    for event, _raw in events(text):
        if event and event.get("Test") and event.get("Action") in ("pass", "fail", "skip"):
            out[(event.get("Package", ""), event["Test"])] = event["Action"]
    return out


def _broken_packages(text):
    """{package}: the packages that failed while no test of theirs did - they did not build (or set up)."""
    failed_tests = {pkg for (pkg, _t), action in _tests(text).items() if action == "fail"}
    out = set()
    for event, _raw in events(text):
        if event and not event.get("Test") and event.get("Action") in ("fail", "build-fail"):
            pkg = event.get("Package") or event.get("ImportPath", "").split(" ")[0]
            if pkg and pkg not in failed_tests:
                out.add(pkg)
    return out


def summary(text):
    tests = _tests(text)
    packages = {e.get("Package") for e, _r in events(text) if e and e.get("Package") and not e.get("Test")
                and e.get("Action") in ("pass", "fail", "skip")}
    counts = {word: sum(1 for a in tests.values() if a == action) for word, action in (("passed", "pass"), ("failed", "fail"), ("skipped", "skip"))}
    return dict(counts, files_total=len(packages), files_failed=len(_broken_packages(text)), reported=bool(tests))


def failing(text):
    """([{id, file, line, message}], complete): every failed test, with the first `x_test.go:N: message` its output names."""
    where = {}
    for event, _raw in events(text):
        if event and event.get("Test") and event.get("Action") == "output":
            found = OUTPUT_AT.match(event.get("Output") or "")
            key = (event.get("Package", ""), event["Test"])
            if found and key not in where:
                where[key] = (found.group("file"), int(found.group("line")), " ".join(found.group("msg").split())[:200])
    out = []
    for (pkg, test), action in sorted(_tests(text).items()):
        if action == "fail":
            file, line, message = where.get((pkg, test), ("", 0, ""))
            out.append({"id": "%s %s" % (pkg, test), "file": _diag.relative(file), "line": line, "message": message})
    return out, True


def load_site(text):
    """[{file, line, why}] of the packages that did not build: the compiler's `file:line:col: message` lines (plain, or in build-output)."""
    if not _broken_packages(text):
        return []
    plain = "\n".join((e.get("Output") or "").rstrip("\n") if e else raw for e, raw in events(text)
                      if e is None or e.get("Action") == "build-output" or (e.get("Action") == "output" and not e.get("Test")))
    sites = [{"file": d["file"], "line": d["line"], "why": d["message"]} for d in _diag.diagnostics(plain)]
    return sites or [{"file": pkg, "line": 0, "why": "the package did not build"} for pkg in sorted(_broken_packages(text))]


def not_collected(text):
    if summary(text)["reported"]:
        return ""
    found = re.search(r"testing: warning: no tests to run", str(text or ""))
    return found.group(0) if found else ""


def missing(text):
    found = re.search(r"(?m)^rig: no test files.*$", str(text or ""))
    return found.group(0)[:160] if found else ""


def line(counts):
    text = "Tests: %d passed, %d failed, %d skipped" % (counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0))
    return text + (" · %d package(s) did not build" % counts["files_failed"] if counts.get("files_failed") else "")


def excerpt(text, limit=12):
    rows = []
    for item in failing(text)[0]:
        rows.append("--- FAIL: %s%s" % (item["id"], " (%s:%d: %s)" % (item["file"], item["line"], item["message"][:120]) if item["file"] else ""))
    rows += ["%s:%d: %s" % (s["file"], s["line"], s["why"][:150]) for s in load_site(text)]
    return "\n".join(rows[:limit]) or _diag.pick(text, KEEP_LINE, limit)
