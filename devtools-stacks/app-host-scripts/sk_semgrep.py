"""sk_semgrep - the rig's own security patterns in `sk-run lint` (rig-gate-2026-10-31-changed-files-get-no-security-pattern-check).

Semgrep CE from the venv `rig-semgrep-install` builds, over the files sk-validate.py was given, with the rules file beside this module
(rig-semgrep-rules.yaml): no registry, no network, no metrics. Every hit is a warning - never a FAIL, never a fix. Run here on the app
host like ruff, never in a container: semgrep parses files and never runs them. Sits beside sk-validate.py, which imports it.
"""
import json
import os
import subprocess
import time

EXE = "/opt/rig-semgrep/bin/semgrep"
RULES = os.path.join(os.path.dirname(os.path.realpath(__file__)), "rig-semgrep-rules.yaml")
EXTS = (".php", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts", ".vue", ".py")
TIMEOUT = 120


def argv(exe, rules, files):
    """The one semgrep call: local rules only, JSON out, nothing sent anywhere."""
    return [exe, "scan", "--config", rules, "--json", "--metrics=off", "--disable-version-check", "--quiet", "--timeout", "20"] + list(files)


def parse(text, files):
    """(hits, notes) from semgrep's JSON: hits maps each of `files` that has a finding to [(line, col, "<rule>: <message>")] in
    semgrep's order; notes are its errors, one line each. A rule id loses the dotted path semgrep prefixes it with."""
    try:
        data = json.loads(text or "")
    except ValueError:
        return {}, ["semgrep: відповідь не JSON"]
    by_path = {os.path.realpath(f): f for f in files}
    hits = {}
    for r in data.get("results") or []:
        f = by_path.get(os.path.realpath(str(r.get("path") or "")))
        if not f:
            continue
        rule = str(r.get("check_id") or "?").rsplit(".", 1)[-1]
        start = r.get("start") or {}
        message = " ".join(str((r.get("extra") or {}).get("message") or "").split())
        hits.setdefault(f, []).append((int(start.get("line") or 0), int(start.get("col") or 0), "%s: %s" % (rule, message)))
    notes = ["semgrep: %s" % " ".join(str(e.get("message") or e.get("type") or "error").split())[:200] for e in data.get("errors") or []]
    return hits, notes


def run(files, cwd, exe=EXE, rules=RULES):
    """(hits, notes, seconds) for `files`; a missing semgrep or rules file is a note, never a failure of the lint run."""
    if not os.path.isfile(exe):
        return {}, ["semgrep: не встановлено (%s немає; rig-semgrep-install)" % exe], 0.0
    if not os.path.isfile(rules):
        return {}, ["semgrep: немає правил %s" % rules], 0.0
    t0 = time.time()
    env = dict(os.environ, SEMGREP_SEND_METRICS="off", SEMGREP_ENABLE_VERSION_CHECK="0")
    try:
        r = subprocess.run(argv(exe, rules, files), capture_output=True, text=True, timeout=TIMEOUT, cwd=cwd, env=env)
    except subprocess.TimeoutExpired:
        return {}, ["semgrep: не встиг за %ds" % TIMEOUT], time.time() - t0
    hits, notes = parse(r.stdout, files)
    return hits, notes, time.time() - t0


def merge(before, after):
    """One file's sk-validate result after a semgrep warning is recorded over `before` (status, lines): a warning another linter
    already gave the file stays, the semgrep lines are added after it."""
    if before and before[0] == "warn":
        return "warn", list(before[1]) + list(after[1])
    return after
