"""`flutter analyze --no-pub` / `dart analyze` (the flutter344 pack's analyze suite): one line per issue, `<severity> • <message> • <file>:<line>:<col>
• <code>`, then `N issues found.` or `No issues found!`. An issue is the unit here: `failed` counts every one (the exit code says whether
infos are fatal), and a run that prints neither a count nor an issue did not report."""
import re

import rigcore.actions.parsers._diag as _diag

NAME = "dart-analyze"
ISSUE = re.compile(r"^\s*(?P<sev>error|warning|info)\s+[•-]\s+(?P<msg>.+?)\s+[•-]\s+(?P<file>[^\s:]+):(?P<line>\d+):(?P<col>\d+)\s+[•-]\s+(?P<code>\S+)\s*$")
TOTAL = re.compile(r"(?im)^\s*(?P<n>\d+) issues? found|^\s*No issues found")
KEEP_LINE = re.compile(r"^\s*(?:error|warning|info)\s+[•-] |issues? found|No issues found")
MISSING = re.compile(r"(?im)^\s*(?:Error: )?(No pubspec\.yaml file found.*|rig: no source files)\s*$")


def issues(text):
    out = []
    for raw in str(text or "").splitlines():
        found = ISSUE.match(raw)
        if found:
            out.append(dict(found.groupdict(), file=_diag.relative(found.group("file")), line=int(found.group("line"))))
    return out


def summary(text):
    found = issues(text)
    total = TOTAL.search(str(text or ""))
    return {"passed": 0, "failed": len(found), "skipped": 0, "files_total": 0, "files_failed": len({i["file"] for i in found}),
            "reported": bool(total or found), "errors": sum(i["sev"] == "error" for i in found), "warnings": sum(i["sev"] == "warning" for i in found)}


def failing(text):
    out = [{"id": "%s:%d %s" % (i["file"], i["line"], i["code"]), "file": i["file"], "line": i["line"], "message": "%s: %s" % (i["sev"], i["msg"])}
           for i in issues(text)]
    total = TOTAL.search(str(text or ""))
    return out, not total or not total.group("n") or len(out) >= int(total.group("n"))


def load_site(text):
    return []


def not_collected(text):
    return ""


def missing(text):
    found = MISSING.search(str(text or ""))
    return " ".join(found.group(1).split())[:160] if found else ""


def line(counts):
    if not counts.get("failed"):
        return "Analyze: no issues"
    return "Analyze: %d issue(s), %d error(s), %d warning(s)" % (counts["failed"], counts.get("errors", 0), counts.get("warnings", 0))


def excerpt(text, limit=12):
    ordered = sorted(issues(text), key=lambda i: ("error", "warning", "info").index(i["sev"]))
    rows = ["%s • %s • %s:%d" % (i["sev"], i["msg"][:150], i["file"], i["line"]) for i in ordered[:limit]]
    return "\n".join(rows) or _diag.pick(text, KEEP_LINE, limit)
