"""`python -m unittest -v` (a python pack's unit suite when its form picked unittest): one line per test, `<test> (<module.Class.test>) ...
ok|FAIL|ERROR|skipped`, then `FAIL: <test> (<id>)` blocks with the traceback (`File "<file>", line <n>`), `Ran N tests`, and `OK` or
`FAILED (failures=F, errors=E, skipped=S)`. A module that did not import is a test named `<module>` that ERRORs with `ImportError` /
`ModuleNotFoundError` (`unittest.loader._FailedTest`): that is `load_site`, never a red test."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "unittest"
RAN = re.compile(r"(?m)^Ran (\d+) tests? in [\d.]+s$")
VERDICT = re.compile(r"(?m)^(OK|FAILED)(?: \((?P<what>[^)]*)\))?\s*$")
HEAD = re.compile(r"(?m)^(?P<kind>FAIL|ERROR): (?P<test>\S+) \((?P<id>[^)]+)\)")
AT = re.compile(r'File "(?P<file>[^"]+\.py)", line (?P<line>\d+)')
LOADER = re.compile(r"unittest\.loader\._FailedTest|^(?:ImportError|ModuleNotFoundError): ", re.M)
KEEP_LINE = re.compile(r"^(?:FAIL|ERROR): |^Ran \d+ tests? |^(?:OK|FAILED)\b|\.\.\. (?:FAIL|ERROR)$|^\w*Error: |File \"[^\"]+\.py\", line \d+"
                       r"|rig: no test files")


RULE = re.compile(r"^\s*(?:-{20,}|={20,})\s*$")


def _blocks(text):
    """[(kind, test, id, body)] of every FAIL/ERROR block; the body is its traceback, between the rule under the head and the next rule."""
    text = str(text or "")
    heads = list(HEAD.finditer(text))
    out = []
    for i, found in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        kept, started = [], False
        for row in text[found.end():end].splitlines():
            if RULE.match(row):
                if started:
                    break
                started = True
            elif started:
                kept.append(row)
        out.append((found.group("kind"), found.group("test"), found.group("id"), "\n".join(kept)))
    return out


def _unloaded(text):
    return [(kind, test, ident, body) for kind, test, ident, body in _blocks(text) if kind == "ERROR" and LOADER.search(body + ident)]


def summary(text):
    ran = RAN.findall(str(text or ""))
    verdict = VERDICT.findall(str(text or ""))
    what = dict((k.strip(), int(v)) for k, v in re.findall(r"(\w+)=(\d+)", verdict[-1][1] if verdict else ""))
    total = int(ran[-1]) if ran else 0
    broken = len(_unloaded(text))
    failed = what.get("failures", 0) + what.get("errors", 0) - broken
    skipped = what.get("skipped", 0)
    return {"passed": max(0, total - failed - broken - skipped - what.get("expected failures", 0)), "failed": failed, "skipped": skipped,
            "files_total": 0, "files_failed": broken, "reported": bool(ran) and total - broken > 0}


def failing(text):
    out = []
    for kind, test, ident, body in _blocks(text):
        if kind == "ERROR" and LOADER.search(body + ident):
            continue
        spots = AT.findall(body)
        file, line = (spots[-1][0], int(spots[-1][1])) if spots else ("", 0)
        last = [row.strip() for row in body.strip().splitlines() if row.strip() and not row.startswith(("-", "Traceback", "  "))]
        out.append({"id": ident, "file": _diag.in_tree(file), "line": line, "message": (last[-1] if last else kind)[:200]})
    return out, len(out) >= summary(text)["failed"]


def load_site(text):
    out = []
    for _kind, test, ident, body in _unloaded(text):
        why = [row.strip() for row in body.splitlines() if re.match(r"^(ImportError|ModuleNotFoundError): ", row.strip())]
        out.append({"file": test.replace(".", "/") + ".py", "line": 0, "why": (why[-1] if why else "did not import")[:200]})
    return out


def not_collected(text):
    return "Ran 0 tests" if re.search(r"(?m)^Ran 0 tests", str(text or "")) else ""


def missing(text):
    found = re.search(r"(?m)^(rig: no test files)", str(text or ""))
    return found.group(1) if found else ""


def line(counts):
    text = "Tests: %d passed, %d failed, %d skipped" % (counts.get("passed", 0), counts.get("failed", 0), counts.get("skipped", 0))
    return text + (" · %d module(s) did not import" % counts["files_failed"] if counts.get("files_failed") else "")


def excerpt(text, limit=12):
    return _diag.pick(text, KEEP_LINE, limit)
