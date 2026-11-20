"""`rigcore.scout` - a task is planned by ONE completion before anyone writes code.

rig-bridge-2026-10-04-a-scout-plans-the-task-before-anyone-writes-code, as the independent design review
(docs/research/2026-10-04-design-review-of-the-next-changes.md, section 2) changed it:

  * the scout is ONE single-shot completion on the `lead` lane (never an agent), over context a script gathers:
    the task file, the outline of the files it names (canvas-workspace/outline.py), grep hits for the symbols it
    names, the `check:` it carries and the project's own test command;
  * one planner: it reuses `rigcore.split` (the prompt rules, `gateway_complete`, `commit_files`, the plan record
    `<task>.plan.json`); a LARGE task goes on to `split.run_split(force=True, extra=...)` with the scout's notes;
  * RULES, not a model, pick the route from the plan: small -> the code lane, medium -> `strong` as the FIRST rung,
    large -> stages. Small or medium is decided by the WORK, from data (owner, 2026-10-21; `work_size`: the lines of the files to
    change today and the kind of the check), the same rules that route a stage or a direct task with no scout (`text_route`,
    `stage_lane_for`). There is NO "unclear" route (owner, 2026-10-04: "unclear is not an option"):
      - no runnable check -> LARGE, through the splitter, with a mandatory first stage 0 "make the check": it sets the
        project's test runner up if it is missing and writes a failing test of the acceptance line; that test's
        command is the `check:` of the later stages, stage 0's own is `check_expect: runs` (it must run, red is fine);
      - an open question -> an ASSUMPTION: the scout picks a default and writes it as `assumptions:` in the task's
        front matter; the brief, the panel and the notice show it; nothing blocks;
      - only a real contradiction the scout cannot resolve (`contradiction`) blocks: `needs a person: <text>`.
    Every threshold is in `DEFAULT_POLICY`, overridable by a `scout` object in the policy file;
  * the plan reaches the worker through the fields `worker_brief()` already reads - `files:`, `steps:`, `check:` -
    written into the task file's front matter (never over a field the author wrote), plus `lane:`, which
    `rigcore.common.ladder.first_rung` reads to start the room on the routed lane.

Host-safe like `split`: no `requests`, no bridge globals. The model is injected (`complete`).
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time

import rigcore.common.checkplan as _plan
import rigcore.common.config as _config
import rigcore.common.collected as _collected
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.laneroles as _laneroles
import rigcore.common.measure as _measure
import rigcore.common.measurement as _measurement
import rigcore.common.packspec as _packspec
import rigcore.common.projectfacts as _facts
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy
from rigcore import common as _common
from rigcore import split as _split

SCOUT_CALLER = _split.SCOUT_CALLER
ROUTES = ("small", "medium", "large", "blocked")
NEEDS_PERSON = "needs a person"            # the `blocked_on:` of a task with a real contradiction
CLARIFY_MARK = NEEDS_PERSON
OLD_CLARIFY_MARK = "needs clarification"   # what the first scout wrote; the reminders still read it
STAGE0_SLUG = "make-the-check"
MAX_ASSUMPTIONS = 8
TAXONOMY_PROBLEM = "taxonomy: "      # a problem with `kind`, `writes` or `difficulty`: asked again once, then defaulted (`settle_taxonomy`)
MAX_FILES = 12
MAX_STEPS = 8

DEFAULT_POLICY = {
    "enabled": True,
    "small_max_files": 3,          # files + new_files; at or below this (and a known check) the task is small
    "small_max_lines": 300,        # estimated changed lines
    "medium_max_files": 6,         # above this the task is large and goes to the splitter
    "medium_max_lines": 900,
    "small_lane": "",              # the room's default rung: `fast` is a short-prompt lane (6000-token routes), not a room lane, so a room routed there fails at its first step
    # owner, 2026-10-21 (docs/TASKS/done/rig-dispatch-2026-10-21-the-ladder-climbs-on-out-of-steps-and-starts-by-size.md): a MEDIUM task or stage starts on `strong`, not on `code`. Medium is
    # decided by the WORK, from data (`work_size`): the lines the files to change hold today, plus what a heavy check weighs.
    "medium_lane": "strong",
    "medium_min_lines": 600,       # lines of the files a task or stage must change (tests and new files not counted) from which it is medium
    "heavy_check_lines": 300,      # what a component / DOM / browser check adds to those lines: it needs more of the room's steps than a unit test
    # generic words of such a check, searched in the task's `check:` and `acceptance:` (regular expressions, case-insensitive): a DOM environment,
    # a browser runner or end-to-end test, a custom element named in backticks (`<some-element>`) - never a project's name
    "heavy_check_patterns": [r"jsdom|happy-?dom", r"\be2e\b|end-to-end|playwright|cypress|puppeteer|selenium|\bdusk\b", r"`<[a-z][a-z0-9]*-[a-z0-9-]+>`"],
    # owner, 2026-10-22: complexity beside size. The scout (a task) and the splitter (a stage) write `complexity: low|medium|high` and a one-sentence
    # `complexity_why:` into the task file; the route is the larger of the size route and the route of the complexity (`_max_route`): these
    # complexities make a task at least medium, and so start on `medium_lane`.
    "complexity_medium": ["high"],
    # a strong plan before the first room (`rigcore.roomplan`): for a medium route and for these complexities; one single-shot completion on the
    # first of `plan_lanes` the gateway answers (lane names are data; a paid, last-chance or presiding lane is never asked), with a generous
    # client timeout - a reasoning lane may be slow
    "plan_enabled": True,
    "plan_complexities": ["medium", "high"],
    "plan_lanes": list(_laneroles.lanes("room_plan")),
    "plan_timeout_s": 600,         # one call's client timeout...
    "plan_deadline_s": 900,        # ...and the whole plan step's wall time over every lane, retry and truncation re-ask (a slow lane must not hold the tick for 40 minutes)
    "plan_max_tokens": 4000,
    "plan_max_chars": 4000,
    "clarify_days": 3,             # a contradiction nobody answered is told again after this long
    "context_chars": 30000,
    # rig-bridge-2026-10-06-the-dispatcher-prefers-staged-tasks-with-a-check: the scout's own gateway lane ("" = the
    # splitter's `LANE`, `lead`; a short-prompt fast lane once the gateway has one), and the rules that decide, before any
    # model is asked, whether a task may go to a room as it is.
    "lane": "",
    "prefer_direct": True,         # staged and measurable-check tasks go to rooms before tasks that still need a scout
    "direct_max_files": 3,         # more source files than this (named in the task) and it is scouted/split first
    "direct_max_acceptance": 700,  # a longer acceptance is a task with several outcomes: scouted first
}


# ------------------------------------------------------------------------------------------- policy


def load_policy(path="", env=None):
    """DEFAULT_POLICY with the `scout` object of the JSON file at `path` laid over it. An unreadable or malformed
    file is the defaults - a policy file is never a reason to stop a dispatch."""
    policy = dict(DEFAULT_POLICY)
    try:
        with io.open(path, encoding="utf-8") as fh:
            given = (json.load(fh) or {}).get("scout") or {}
    except (OSError, ValueError, TypeError, AttributeError):
        given = {}
    for key, value in given.items():
        if key in policy and isinstance(value, type(policy[key])):
            policy[key] = value
    return policy


# ------------------------------------------------------------------------------------------- the context


_SYMBOL = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]{3,60}$")
_NOT_SYMBOL = re.compile(r"^(true|false|none|null|todo|done|main|origin|http|https)$", re.I)


def _run(cmd, cwd, timeout=20):
    try:
        out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return out.returncode, out.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def base_commit(root):
    """HEAD of the project's checkout (the base the plan was made on), or ""."""
    code, out = _split._git(root, "rev-parse", "HEAD")
    return out.strip() if code == 0 else ""


def symbols_in(text):
    """Backticked identifiers a task names (not paths with an extension): what a grep can find."""
    out = []
    for match in _split._TOKEN.finditer(str(text or "")):
        token = re.sub(r"\(\)$", "", match.group(1)).strip(".,;:")
        if "/" in token or _split._is_source(token) or token.lower().endswith((".md", ".json", ".yaml", ".yml")):
            continue
        if _SYMBOL.match(token) and not _NOT_SYMBOL.match(token) and token not in out:
            out.append(token)
    return out[:8]


def grep_hits(root, tokens, per_token=4):
    """({token: [`path:line: text`]}, [paths in first-seen order]) from `git grep -F` over the tracked sources."""
    hits, paths = {}, []
    for token in tokens:
        code, out = _run(["git", "-c", "safe.directory=" + root, "-C", root, "grep", "-n", "-I", "-F", "-e", token,
                          "--", ".", ":(exclude)docs", ":(exclude)*.md", ":(exclude)*.json", ":(exclude)*.lock"],
                         root)
        rows = [r[:200] for r in out.splitlines()[:per_token]] if code == 0 else []
        if rows:
            hits[token] = rows
            for row in rows:
                path = row.split(":", 1)[0]
                if path not in paths and _split._is_source(path):
                    paths.append(path)
    return hits, paths


def project_test_command(root):
    """The project's own test command, in the forms `checkplan` accepts, or "" when none is known. This reads what
    `sk-run` runs for the project: `tests`/`phpunit` for a Laravel app, `npm run <script>` for a node one."""
    php = _packspec.php_runners(root)                    # the toolchain packs' reading of the project's files, never one of the scout's own
    if "artisan" in php:
        return "php artisan test <TestFile.php>   (sk-run: tests <app> [filter]); also vendor/bin/phpunit <TestFile.php>"
    if "phpunit" in php:
        return "vendor/bin/phpunit <TestFile.php>"
    package = _packspec.package(root)
    if package is None:
        return ""
    scripts = package.get("scripts") or {}
    out = []
    if "test" in scripts:
        out.append("npm test (the project's `test` script: %s)" % str(scripts["test"])[:80])
    if _packspec.test_runner(root) == "vitest":
        out.append("npx vitest run <spec file>")
    for name in ("type-check", "typecheck", "lint", "build"):
        if name in scripts:
            out.append("npm run %s" % name)
    return "; ".join(out)


def outline_text(root, rels, outline_py="", limit_each=1800):
    """{rel: outline text} for the files. `outline.py` (the room's own symbol map) when it can be run; else the
    first lines of the file, the splitter's own fallback."""
    out = {}
    candidates = [outline_py, os.environ.get("SCOUT_OUTLINE", ""),
                  "/home/openhands/.openhands/hooks/outline.py",
                  os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "canvas-workspace", "outline.py"),
                  os.path.join(root, "..", "..", _config.kit_dir(), "devtools-stacks", "canvas-workspace", "outline.py"),
                  _config.kit_stacks("canvas-workspace", "outline.py")]
    script = next((c for c in candidates if c and os.path.isfile(c)), "")
    for rel in rels[:MAX_FILES]:
        path = os.path.join(root, *rel.split("/"))
        if not os.path.isfile(path):
            continue
        body = ""
        if script:
            code, got = _run([sys.executable, script, "--depth", "1", rel], root, timeout=20)
            if code == 0 and got.strip() and "no outline for this file type" not in got:
                body = got.strip()
        if not body:
            text = _split._read(path, 400000) or ""
            lines = text.splitlines()
            body = "%s (%d lines), first lines:\n%s" % (rel, len(lines), "\n".join(lines[:40]))
        out[rel] = body[:limit_each]
    return out


def tree_listing(root, limit=60):
    """Directories two levels deep that hold tracked files - so the scout can name a new file's directory."""
    code, out = _split._git(root, "ls-files")
    if code != 0:
        return ""
    seen = []
    for rel in out.splitlines():
        parts = rel.split("/")
        d = "/".join(parts[:2]) + "/" if len(parts) > 2 else ("/".join(parts[:1]) + "/" if len(parts) == 2 else "")
        if d and d not in seen and not d.startswith(("docs/", ".")):
            seen.append(d)
    return "\n".join(seen[:limit])


def safe_facts(root, files_affected, budget_s=None):
    """The project facts of `root` (`common.projectfacts`), or {} when reading them fails in any way: a facts failure never breaks scouting."""
    try:
        return _facts.project_facts(root, base_commit(root), files_affected=files_affected, budget_s=budget_s) or {}
    except Exception:                                              # noqa: BLE001 - a fact that cannot be read is no fact
        return {}


def gather(root, project, task, text, policy=None, outline_py="", facts_budget_s=None):
    """The scout's whole input, by script. Returns a dict: `text`, `files` (named, existing), `grep`, `grep_files`,
    `outlines`, `check` (the task's own), `test_command`, `project_map`, `tree`."""
    exists = lambda p: os.path.isfile(os.path.join(root, *p.split("/")))          # noqa: E731
    named = _split.named_files(text, exists)
    grep, grep_files = grep_hits(root, symbols_in(text))
    outlined = list(named) + [p for p in grep_files if p not in named][:4]
    return {"text": str(text), "files": named, "grep": grep, "grep_files": grep_files,
            "outlines": outline_text(root, outlined, outline_py), "check": _plan.field(text, "check"),
            "test_command": project_test_command(root), "project_map": _split._read(os.path.join(root, "PROJECT-MAP.md"), 6000) or "",
            "tree": tree_listing(root), "facts": safe_facts(root, len(named), facts_budget_s)}


# ------------------------------------------------------------------------------------------- the prompt


SYSTEM = (
    "You are the scout: you read ONE software task and plan it before anyone writes code. Answer with JSON only, "
    "no prose, exactly: "
    '{"summary":"one sentence","files":["existing/path.ext"],"new_files":["path/of/a/new/file.ext"],'
    '"size":"s|m|l","est_lines":0,"risks":["short"],"check":"one command or empty","acceptance":"one checkable sentence",'
    '"steps":["short imperative step"],"assumptions":["the open point -> the default you chose"],'
    '"contradiction":"empty, or one sentence","complexity":"low|medium|high","complexity_why":"one short sentence",'
    '"kind":"research|review|plan|debug|change","writes":true,"difficulty":"light|normal|heavy"}. '
    "`kind` is what the work IS: research = find out and report, review = judge existing code and report, plan = write a plan, debug = find a cause "
    "(and fix it, unless the task asks only for the diagnosis), change = edit code or add a feature (the default); `writes` is false when the task wants "
    "a report and no code (always for research, review and plan), else true; `difficulty` is light (a mechanical, local piece of work), normal or heavy "
    "(many files, or risk to neighbouring code); a plan, a review and a debug are never light. "
    "`complexity` is how hard the change is for a weak model, whatever its size: high = geometry or algorithms, concurrency or caching, "
    "several modules changed at once, a public interface, risk to neighbouring code; low = a mechanical or local edit; medium = between; "
    "`complexity_why` says in one sentence what makes it so. "
    "Rules: `files` are the existing files the work EDITS (not test files it merely runs), paths from the context you "
    "are given (the task's own list, the grep hits, the tree); "
    "`new_files` are files to create, in a directory that exists; `est_lines` is your estimate of lines changed in "
    "total; `check` is ONE command that fails before the work and passes after it, using only "
    "`php artisan test <TestFile.php>`, `vendor/bin/phpunit <TestFile.php>`, " + _split.NPM_FORMS + ", " + _split.SPEC_FORMS + " (several joined by &&), and its spec file must be one of `files` or `new_files`; "
    "leave `check` empty when no runnable check can prove the work; at most %d short steps, concrete (which file, "
    "which function, what changes). You never stop to ask: for every open point only a person could settle (a "
    "business decision, a missing value, an unclear wording) choose the most reasonable default yourself and write it "
    "in `assumptions` as `the point -> the default you chose` (at most %d, short); a person may override it later. "
    "Never list what you could read yourself. `contradiction` stays EMPTY unless the task contradicts itself or the "
    "code in a way no reasonable default resolves (two requirements that cannot both hold): then ONE sentence saying "
    "what contradicts what. A missing check is not a contradiction. Do not invent files."
) % (MAX_STEPS, MAX_ASSUMPTIONS)


def scout_messages(task, project, ctx, max_chars=30000):
    """(system, user) for the scout completion, from `gather`'s dict."""
    return SYSTEM, scout_user(task, project, ctx, max_chars)


def scout_user(task, project, ctx, max_chars=30000):
    """The context a script gathered (`gather`) as the text of one completion's user message: the task file, the test command, the check, the project
    map, the grep hits and the outlines of the named files. The scout and the planner (`rigcore.roomplan`) ask over the same context."""
    parts = ["TASK FILE %s (project %s):\n%s" % (task, project, str(ctx["text"])[:9000])]
    if ctx.get("test_command"):
        parts.append("THE PROJECT'S TEST COMMAND (from sk-run): " + ctx["test_command"])
    else:
        parts.append("THE PROJECT'S TEST COMMAND: none known - leave `check` empty unless the task file gives one.")
    if ctx.get("check"):
        parts.append("THE TASK'S OWN check: " + ctx["check"])
    if ctx.get("facts"):
        parts.append(_facts.facts_block(ctx["facts"]))
    if ctx.get("project_map"):
        parts.append("PROJECT MAP:\n" + str(ctx["project_map"])[:3000])
    if ctx.get("tree"):
        parts.append("DIRECTORIES WITH TRACKED FILES:\n" + str(ctx["tree"])[:1500])
    if ctx.get("grep"):
        rows = ["%s:\n  %s" % (tok, "\n  ".join(hits)) for tok, hits in ctx["grep"].items()]
        parts.append("GREP HITS FOR THE SYMBOLS THE TASK NAMES:\n" + "\n".join(rows)[:4000])
    room = max_chars - sum(len(p) for p in parts)
    for path, body in sorted((ctx.get("outlines") or {}).items()):
        block = "OUTLINE %s:\n%s" % (path, body)
        if room - len(block) < 0:
            parts.append("FILE %s exists" % path)
            continue
        room -= len(block)
        parts.append(block)
    return "\n\n".join(parts)


# ------------------------------------------------------------------------------------------- the rules


def parse_scout_reply(raw):
    """The plan dict out of a model's answer (fences and prose around it tolerated), or (None, why)."""
    body = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", str(raw or "").strip())
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return None, "the answer holds no JSON object"
    try:
        plan = json.loads(body[start:end + 1])
    except ValueError as exc:
        return None, "the answer is not valid JSON (%s)" % str(exc)[:60]
    if not isinstance(plan, dict):
        return None, "the JSON is not an object"
    return plan, ""


def _strs(value, limit, width):
    if not isinstance(value, list):
        return None
    out = [" ".join(str(v).split()) for v in value if str(v).strip()]
    return [s[:width] for s in out[:limit]]


def validate(plan, project, exists, isdir, facts=None, root=""):
    """(normalised plan, [problems]). Empty problems means the rules trust the plan. Rules, not taste: every
    `files` entry exists, every `new_files` entry does not and has a directory, a non-empty `check` is one
    `measure.unmeasurable` accepts (`facts`: the checkout's runners, `measure.runner_facts`) and whose test file is among the plan's files, steps are short and few."""
    problems = []
    files = [_split._clean_path(p) for p in plan.get("files") or []] if isinstance(plan.get("files") or [], list) else None
    new = [_split._clean_path(p) for p in plan.get("new_files") or []] if isinstance(plan.get("new_files") or [], list) else None
    if files is None or new is None or "" in files or "" in new:
        return plan, ["files are not a clean list of relative paths"]
    files, new = list(dict.fromkeys(files)), list(dict.fromkeys(new))
    for path in files:
        if not exists(path):
            problems.append("%s does not exist" % path)
    for path in new:
        if exists(path):
            problems.append("%s is listed as new but already exists" % path)
        elif not _split._anchored(path, isdir):
            problems.append("the directory of new file %s does not exist" % path)
    if len(files) + len(new) > MAX_FILES:
        problems.append("%d files (at most %d)" % (len(files) + len(new), MAX_FILES))
    steps = _strs(plan.get("steps") or [], MAX_STEPS + 1, 240)
    assumptions = _strs(plan.get("assumptions") or [], MAX_ASSUMPTIONS, 300)
    # a model that still answers with the old `open_questions` has its questions kept as assumptions to be settled
    legacy = _strs(plan.get("open_questions") or [], MAX_ASSUMPTIONS, 300)
    risks = _strs(plan.get("risks") or [], 6, 200)
    if steps is None or assumptions is None or legacy is None or risks is None:
        return plan, problems + ["steps, risks and assumptions must be lists"]
    assumptions = (assumptions + ["%s -> decide it yourself and say which way in your notes" % q for q in legacy]
                   )[:MAX_ASSUMPTIONS]
    contradiction = " ".join(str(plan.get("contradiction") or "").split())[:400]
    if len(steps) > MAX_STEPS:
        problems.append("%d steps (at most %d)" % (len(steps), MAX_STEPS))
    if not steps and not contradiction:
        problems.append("no steps and no contradiction")
    try:
        lines = int(plan.get("est_lines") or 0)
    except (TypeError, ValueError):
        lines = -1
    if not 0 <= lines <= 100000:
        problems.append("est_lines is not a number")
        lines = 0
    size = str(plan.get("size") or "").strip().lower()[:1]
    if size not in ("", "s", "m", "l"):
        problems.append("size must be s, m or l")
    check = " ".join(str(plan.get("check") or "").split())
    if check:
        bad = _measure.unmeasurable(check, project, facts)
        if bad:
            problems.append("check is not runnable (%s)" % bad[1])
        else:
            runs = _plan.plan_check(check)[0]
            specs = [s["args"].get("spec") or s["args"].get("filter") for s in runs
                     if s["tool"] in ("run_unit_spec", "run_tests", "run_phpunit", "run_e2e")]
            unit = {s["args"].get("spec") or s["args"].get("filter") for s in runs if s["tool"] in ("run_unit_spec", "run_phpunit")}
            for spec in [s for s in specs if s]:
                stem = os.path.basename(spec)
                if not exists(spec) and not any(os.path.basename(p).startswith(stem) or p.endswith(spec)
                                                for p in files + new):
                    problems.append("the check's test %s is neither an existing file nor one of the plan's own files"
                                    % stem[:60])
                elif root and spec in unit and "/" in spec:
                    said = _collected.spec_problem(project, spec, root)
                    if said:
                        problems.append("the check runs a test that is never collected: %s" % said)
    kind, writes, difficulty, tax_problems = _taxonomy.read_fields(plan)
    problems += [TAXONOMY_PROBLEM + p for p in tax_problems]
    norm = {"summary": " ".join(str(plan.get("summary") or "").split())[:300], "files": files, "new_files": new,
            "kind": kind, "writes": writes, "difficulty": difficulty,
            "size": size, "est_lines": lines, "risks": risks, "check": check,
            "acceptance": " ".join(str(plan.get("acceptance") or "").split())[:700], "steps": steps,
            "assumptions": assumptions, "contradiction": contradiction,
            "complexity": _split.clean_complexity(plan.get("complexity")), "complexity_why": _split.clean_why(plan.get("complexity_why"))}
    return norm, problems


def needs_check(plan, task_check):
    """True when neither the plan nor the task carries a runnable check: the task goes through the splitter with a
    stage 0, "make the check"."""
    return not (plan.get("check") or task_check)


_TEST_DIR = re.compile(r"(^|/)(__tests__|tests?|specs?|e2e)/")
_TEST_NAME = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.[a-z0-9]+$")


def _is_test_path(path):
    """A test file by its path alone: `*.spec.*` / `*.test.*`, `*Test.php`, a `tests`, `__tests__`, `spec` or `e2e` directory, `test_x.py`."""
    low = str(path).lower()
    return bool(_split._is_test(str(path)) or _TEST_DIR.search(low) or _TEST_NAME.search(low))


def _line_count(path):
    """The lines of the file at `path` today, or None when it cannot be read."""
    try:
        with io.open(path, "rb") as fh:
            return sum(chunk.count(b"\n") for chunk in iter(lambda: fh.read(1 << 20), b""))
    except OSError:
        return None


def _says(patterns, text):
    """Whether any of the policy's regular expressions is found in `text` (case-insensitive); a pattern that is not one is ignored."""
    for pattern in patterns or []:
        try:
            if re.search(str(pattern), text, re.I):
                return True
        except re.error:
            continue
    return False


def work_size(root, files, check="", policy=None, tests=()):
    """What the work IS, from data, not from the number of files (owner, 2026-10-21): `{"lines", "files", "heavy", "weight", "known"}`.

    `files` are the files the task or stage must change; a test file (`_is_test_path`), a file that is not a source (`split._is_source`) and a file
    not in the tree (a new one) are not counted. `lines` is what the others hold TODAY in the project tree `root`; `files` maps each to its lines;
    `heavy` says the check is a component / DOM / browser one (`heavy_check_patterns` of the policy, searched in the `check:` command and the paths of the
    test files it runs - `tests`, never in the prose of an acceptance, which says "end-to-end" of things that are not), which weighs `heavy_check_lines`
    more than a unit check; `weight` is the two added; `known` is False when no file could be measured (a task that only adds files): the size is then
    not data and `route` falls back to the plan's own estimate."""
    policy = policy or DEFAULT_POLICY
    counted = {}
    for path in files or []:
        rel = _split._clean_path(path)
        if not rel or rel in counted or not _split._is_source(rel) or _is_test_path(rel):
            continue
        lines = _line_count(os.path.join(root, *rel.split("/")))
        if lines is not None:
            counted[rel] = lines
    total = sum(counted.values())
    heavy = _says(policy["heavy_check_patterns"], "%s\n%s" % (check or "", "\n".join(p for p in tests or [] if _is_test_path(p))))
    return {"lines": total, "files": counted, "heavy": heavy, "known": bool(counted),
            "weight": total + (int(policy["heavy_check_lines"]) if heavy else 0)}


def work_route(work, policy=None):
    """`("small" | "medium", why)` from the measured work (`work_size`), or `("", "")` when nothing could be measured."""
    policy = policy or DEFAULT_POLICY
    if not work or not work.get("known"):
        return "", ""
    said = "%d line(s) in %d file(s) to change%s" % (work["lines"], len(work["files"]), (", a heavy check (+%d)" % int(policy["heavy_check_lines"])) if work["heavy"] else "")
    if work["weight"] >= int(policy["medium_min_lines"]):
        return "medium", "%s: %d line(s) of work, from %d" % (said, work["weight"], int(policy["medium_min_lines"]))
    return "small", "%s: %d line(s) of work, under %d" % (said, work["weight"], int(policy["medium_min_lines"]))


def _max_route(got, why, complexity, complexity_why, policy):
    """`(route, why)` after complexity: the larger of the size route `got` (`small`, `medium` or "" when unmeasured) and the route of the
    complexity - one of the policy's `complexity_medium` makes it at least medium, whatever the size (owner, 2026-10-22)."""
    complexity = _split.clean_complexity(complexity)
    if complexity and complexity in policy["complexity_medium"] and got != "medium":
        said = _split.clean_why(complexity_why)
        return "medium", "complexity %s%s%s" % (complexity, (": " + said) if said else "", ("; the size alone is %s" % got) if got else "")
    return got, why


def work_route_of(root, text, policy=None):
    """`("small" | "medium", why)` of a task file by rules alone - no model - or ("", "") when neither its size nor its complexity says: the larger of the
    size of its work (`work_size`: the `files:` field minus `new_files:` - the scout writes its planned files there, the splitter a stage's, an author lists
    their own; never a path mentioned in the prose, the evidence or a `## Plan` - and the `check:`) and the route of its `complexity:` (written by the scout
    for a task, by the splitter for a stage). The same reading `stage_lane_for` makes of a stage the splitter has just planned."""
    policy = policy or DEFAULT_POLICY
    listed = _plan.file_list(_plan.field(text, "files"))
    new = set(_plan.file_list(_plan.field(text, "new_files")))
    got, why = work_route(work_size(root, [f for f in listed if f not in new], _plan.field(text, "check"), policy, tests=listed + sorted(new)), policy)
    return _max_route(got, why, _plan.field(text, "complexity"), _plan.field(text, "complexity_why"), policy)


def text_route(root, text, policy=None):
    """`(lane, why)` a task file starts on by the size and the complexity of its work - rules, no model - for a task a room starts on as it is, with
    no scout: a stage of the splitter, or a task the triage called direct. ("", "") when the file routes itself (a `lane:` of its author stands,
    whatever it says), the work is small, or nothing could be measured. The lane is the policy's `medium_lane`, never a paid one."""
    policy = policy or DEFAULT_POLICY
    if _plan.field(text, "lane"):
        return "", ""
    got, why = work_route_of(root, text, policy)
    return (lane_for("medium", policy), why) if got == "medium" else ("", "")


def stage_lane_for(root, policy=None):
    """The `stage_lane(stage)` the splitter is given: the lane a planned stage (`files`, `check`, `acceptance`, `complexity`) starts on by the size of its
    work and its complexity (`work_size`, `work_route`, `_max_route`), "" for none - written into the stage file's `lane:` when it is rendered
    (`split.render_stage`)."""
    policy = policy or DEFAULT_POLICY

    def lane_of(stage):
        mine = list(stage.get("files") or [])
        got, why = work_route(work_size(root, mine, stage.get("check") or "", policy, tests=mine + list(stage.get("new_files") or [])), policy)
        got, _why = _max_route(got, why, stage.get("complexity"), stage.get("complexity_why"), policy)
        return lane_for("medium", policy) if got == "medium" else ""
    return lane_of


_told = set()      # the disagreements between a model's difficulty and the route's already logged: once each


def settle_kind(plan, author, refused=False):
    """`(kind, writes, [assumption lines])`: the author's own `kind:` / `writes:` when the task file has one (a person's value is never overwritten),
    else the plan's; a missing or refused kind is `change` that writes (`taxonomy.DEFAULT_KIND`), and a refusal (`refused`: the rules turned the
    answer down twice) is said as an assumption. The scout makes a task read-only ONLY for kind research, review or plan (owner decision) and ALWAYS says so
    in an assumption line; its `debug` always writes (a diagnosis only is the author's `writes: false`). An author's `writes: false` with no `kind:` is
    `research` (`taxonomy.task_values`); the scout adds no `kind: change` next to it."""
    if str(author.get("kind") or "").strip() or _taxonomy.clean_writes(author.get("writes")) is not None:
        kind, writes, _difficulty = _taxonomy.task_values(author)
        said = []
        if not _taxonomy.clean_kind(author.get("kind")) and not writes:
            said.append("kind %s -> the task says `writes: false` and no kind: a read-only room, report only" % kind)
        return kind, writes, said
    kind, writes, said = plan.get("kind") or "", plan.get("writes"), []
    if not kind:
        kind, writes = _taxonomy.DEFAULT_KIND, True
        if refused:
            said.append("kind, writes -> the answer for them was refused by the rules twice; taken as `change` that writes")
    elif kind == "debug":
        writes = True                            # the scout's debug always writes
    elif writes is None:
        writes = _taxonomy.default_writes(kind)
    if kind in _taxonomy.READ_ONLY_KINDS:
        writes = False
        said.append("kind %s -> read-only room, report only; set `writes: true` to change code" % kind)
    return kind, bool(writes), said


def plan_difficulty(plan, author, route_name, refused=False, task="", work=None, lane=""):
    """`(difficulty, [assumption lines])`: the author's own `difficulty:`, else the plan's, else today's route read as one (small light, medium normal,
    large heavy), with `taxonomy.settle_difficulty`'s rules (never light for a plan, a review or a debug; heavy past `HEAVY_FILES` files). The route is
    NOT changed by it: a model's difficulty that disagrees with the route is recorded in the plan (`difficulty_route`) and logged once.

    Where a heavy comes from is kept in `plan["difficulty_source"]` (owner decision): `author` (the task file's own), `measured` (the route is large, more
    than `HEAVY_FILES` files, or heavy work: `work["heavy"]`) or `model` (only the scout model said it). Only an author's or a measured heavy moves the first
    attempt to the strong lane (`ladder.first_rung`, `taxonomy.heavy_first`); a model-only heavy is recorded and logged as changing no lane. `lane` is the lane
    the route already routes the task to (it stands over the heavy rule)."""
    model = _taxonomy.clean_difficulty(plan.get("difficulty"))
    route_says = _taxonomy.ROUTE_DIFFICULTY.get(route_name, "")
    plan["difficulty_route"] = route_says
    if model and route_says and model != route_says and (task, model, route_says) not in _told:
        _told.add((task, model, route_says))
        _common.log("scout:", "%s: the model says difficulty %s, the route %s says %s - the route stands" % (task, model, route_name, route_says))
    files = len(plan["files"]) + len(plan["new_files"])
    by_author = _taxonomy.clean_difficulty(author.get("difficulty"))
    got = by_author or _taxonomy.settle_difficulty(plan.get("kind") or _taxonomy.DEFAULT_KIND, model, files, route_name)
    measured = route_name == "large" or files > _taxonomy.HEAVY_FILES or bool(work and work.get("heavy"))
    plan["difficulty_source"] = "author" if by_author else ("" if got != "heavy" else ("measured" if measured else _taxonomy.MODEL_BASIS))
    if got == "heavy" and (task, got, plan["difficulty_source"]) not in _told:
        _told.add((task, got, plan["difficulty_source"]))
        if plan["difficulty_source"] == _taxonomy.MODEL_BASIS:
            _common.log("scout:", "%s: difficulty heavy comes from the scout model alone - recorded, the first attempt's lane is NOT changed" % task)
        elif lane:
            _common.log("scout:", "%s: difficulty heavy (%s) - the route's lane %s stands as the first attempt's lane" % (task, plan["difficulty_source"], lane))
        else:
            _common.log("scout:", "%s: difficulty heavy (%s) - the first attempt moves to the %s lane" % (task, plan["difficulty_source"], _ladder.STRONG_LANE))
    said = []
    if refused and not model and not by_author:
        said.append("difficulty -> the answer was refused by the rules twice; taken as %s from the %s route" % (got, route_name))
    return got, said


def route(plan, task_check, policy=None, text="", task="", work=None, read_only=False):
    """(route, why) from a validated plan - rules only, no model. There is no "unclear": a task is blocked only by a
    contradiction the scout could not resolve, and a person is told exactly what contradicts what.

      blocked  the plan reports a `contradiction`;
      large    no runnable check (the plan's own or the task's: stage 0 makes it), or nothing to touch (the splitter
               names the files), or the task file's own size signals reach the splitter's threshold (`split.size_reason`), or more than `medium_max_files` files, more than `medium_max_lines` lines, size `l`;
      small    the work is small: the files it must change hold under `medium_min_lines` lines, a heavy check counted in (`work`, from `work_size`);
      medium   the work reaches `medium_min_lines`, or the plan's `complexity` is one of the policy's `complexity_medium` (`high`): the larger of the
               two routes (`_max_route`). Medium starts on the policy's `medium_lane` (`strong`).
    Where the work could not be measured (`work` absent or not `known`: a task that only adds files) the plan's own guess decides, as before: small is at
    most `small_max_files` files and `small_max_lines` lines, medium everything between.
    """
    policy = policy or DEFAULT_POLICY
    count = len(plan["files"]) + len(plan["new_files"])
    if plan.get("contradiction"):
        return "blocked", "a contradiction: %s" % plan["contradiction"][:200]
    if not read_only and needs_check(plan, task_check):
        return "large", "no runnable check - stage 0 makes it"
    if not read_only and not count:
        return "large", "no file to touch - the splitter names the files"
    sized = _split.size_split_reason(text, list(plan["files"]) + list(plan["new_files"]), task) if text else ""
    if sized:        # the rules' own reading of the task file overrules a model that called it small (pf-04, 2026-10-12)
        return "large", sized
    if count > policy["medium_max_files"] or plan["est_lines"] > policy["medium_max_lines"] or plan["size"] == "l":
        # whole first (owner, 2026-11-20; `split.whole_first_plan_why`): large ONLY by its count of files, with a mid-size number of files to change and the
        # task file's own reasons mid-size or none - one room on the medium lane (`strong`) first, cut only when its ladder ends
        whole = _split.whole_first_plan_why(plan, text, task, policy["medium_max_lines"]) if text else ""
        if whole:
            return "medium", whole
        return "large", "%d files, about %d lines%s" % (count, plan["est_lines"],
                                                       ", size l" if plan["size"] == "l" else "")
    measured, said = work_route(work, policy)
    if measured:
        got = (measured, said)
    elif count <= policy["small_max_files"] and plan["est_lines"] <= policy["small_max_lines"] and plan["size"] != "m":
        got = ("small", "%d files, about %d lines, check known" % (count, plan["est_lines"]))
    else:
        got = ("medium", "%d files, about %d lines" % (count, plan["est_lines"]))
    whole = _split.whole_first_why(_split.estimate(text, None, task), text, task) if got[0] == "small" and text and _split.whole_first_hours(text)[1] else ""
    if whole:
        # a task its author estimated above `tasks.split_above_h` (and at most `tasks.whole_first_max_h`) is one whole room on the strong lane, not the code lane
        got = ("medium", "%s; %s" % (got[1], whole))
    return _max_route(got[0], got[1], plan.get("complexity"), plan.get("complexity_why"), policy)


def lane_for(route_name, policy=None):
    """The lane a route starts on, from the policy (`small_lane`, `medium_lane`), "" for the code lane; never a paid, last-chance or presiding lane."""
    policy = policy or DEFAULT_POLICY
    return _ladder.routable({"small": policy["small_lane"], "medium": policy["medium_lane"]}.get(route_name, ""))


# ------------------------------------------------------------------------------------------- triage, before any model


# What the dispatcher asks of a task BEFORE it spends a scout call or a room (rig-bridge-2026-10-06-the-dispatcher-
# prefers-staged-tasks-with-a-check). Measured 2026-10-05 (docs/research/2026-10-05-small-models-on-concrete-stages.md):
# a task of at most 3 files WITH a `check:` finishes in 10-60 calls on whatever model answers; big unstaged tasks burn
# hundreds of millions of tokens. So: a task that already is such a task goes to a room; every other task is sent to the
# scout (which splits it into stages with a check each) and only its stages get rooms.
TRIAGE_STAGED, TRIAGE_DIRECT, TRIAGE_SCOUT, TRIAGE_BYPASS = "staged", "direct", "scout", "bypass"
TRIAGE_ORDER = {TRIAGE_BYPASS: 0, TRIAGE_STAGED: 0, TRIAGE_DIRECT: 1, TRIAGE_SCOUT: 2}
BYPASS_WORDS = ("skip", "off", "no", "false", "bypass", "direct")


def is_bypass(text):
    """Whether the task file asks, in its own front matter, to be dispatched as written (`scout: skip`)."""
    return _plan.field(text, "scout").strip().lower() in BYPASS_WORDS


def triage(project, root, task, text, records=None, policy=None, cached=None):
    """`{"kind", "why"}` for one task file, by rules only (no model, no ServerKit run).

      bypass  the owner's own `scout: skip` in the front matter: neither scouted nor split, dispatched as written;
      staged  a stage file of the splitter that carries a measurable `check:`;
      direct  an unstaged task that is already small: a measurable `check:`, at most `direct_max_files` source files,
              no size marker, no earlier room that ended badly, an acceptance of at most `direct_max_acceptance`
              characters - or one the scout already planned (`cached`: its valid route, small or medium);
      scout   anything else: no check, a check that cannot be measured, too many files, a size marker, a bad earlier
              attempt, a long acceptance. The scout writes the plan; a large one is split into stages.
    `kind` orders the pool (`TRIAGE_ORDER`); `why` says it in a sentence for the log."""
    policy = policy or DEFAULT_POLICY
    if is_bypass(text):
        return {"kind": TRIAGE_BYPASS, "why": "the task asks to be dispatched as written (scout: skip)"}
    check = _plan.field(text, "check")
    expect = _plan.field(text, "check_expect").strip().lower()
    expect = "runs" if expect == "runs" else ""
    if cached in ("small", "medium"):
        return {"kind": TRIAGE_DIRECT, "why": "the scout planned it (%s)" % cached}
    if not check:
        return {"kind": TRIAGE_SCOUT, "why": "no check: the scout makes one (stage 0) or finds one"}
    bad = _measure.unmeasurable(check, project, _measure.runner_facts(root), expect)
    if bad:
        return {"kind": TRIAGE_SCOUT, "why": "its check cannot be measured (%s)" % bad[0]}
    if _ladder.is_stage(task):
        return {"kind": TRIAGE_STAGED, "why": "a stage with a measurable check"}
    exists = lambda p: os.path.isfile(os.path.join(root, *p.split("/")))           # noqa: E731
    est = _split.estimate(text, records, task, exists=exists)
    if est["large"]:
        return {"kind": TRIAGE_SCOUT, "why": "too big as it is: " + "; ".join(est["reasons"])[:200]}
    if len(est["files"]) > policy["direct_max_files"]:
        return {"kind": TRIAGE_SCOUT, "why": "%d source files named (more than %d)"
                                             % (len(est["files"]), policy["direct_max_files"])}
    acceptance = _plan.field(text, "acceptance")
    if len(acceptance) > policy["direct_max_acceptance"]:
        return {"kind": TRIAGE_SCOUT, "why": "an acceptance of %d characters (more than %d)"
                                             % (len(acceptance), policy["direct_max_acceptance"])}
    return {"kind": TRIAGE_DIRECT, "why": "a measurable check, %d file(s), a short acceptance" % len(est["files"])}


def scout_lane(policy=None, env=None):
    """The gateway lane the scout asks: the environment's `AUTODISPATCH_SCOUT_LANE`, else the policy's `lane`, else ""
    (the splitter's own `LANE`). One place to point the scout at a short-prompt fast lane when the gateway has one."""
    policy = policy or DEFAULT_POLICY
    env = os.environ if env is None else env
    return str(env.get("AUTODISPATCH_SCOUT_LANE") or policy.get("lane") or "").strip()


# ------------------------------------------------------------------------------------------- the task file


def merge_files(text, files):
    """An author's single-line `files:` keeps its own entries and gains the scout's others (the new test file the
    author could not name yet). `check:` and `steps:` are never merged: a person's wording stands. Anything but a
    plain `files:` text (a list, an absent field) is left as written."""
    have = _taskfile.parse(text)[0].get("files")
    if not isinstance(have, str) or not have.strip():
        return text
    have = _plan.file_list(have)
    extra = [f for f in files if f not in have]
    if not extra:
        return text
    return _taskfile.set_fields(text, {"files": ", ".join(have + extra)})


def task_fields(plan, lane, route_name, date):
    """The front-matter fields a small or medium plan adds: what `worker_brief()` reads (`files:`, `steps:`,
    `check:`) plus the routed `lane:`, a `scouted:` stamp and the shared taxonomy (`kind:`, `writes:`, `difficulty:`: written with
    `overwrite=False`, so a value the author set by hand stands). An empty one is no field."""
    fields = {"files": ", ".join(list(plan["files"]) + list(plan["new_files"])), "check": plan.get("check"),
              "acceptance": plan.get("acceptance"), "assumptions": _split.clean_assumptions(plan.get("assumptions")),
              "steps": list(plan["steps"]), "lane": lane, "scouted": "%s (%s)" % (date, route_name),
              "complexity": plan.get("complexity") or None, "complexity_why": (plan.get("complexity_why") if plan.get("complexity") else "") or None}
    if plan.get("kind") and plan.get("writes") is not None and plan.get("difficulty"):
        fields.update(_taxonomy.front_fields(plan["kind"], plan["writes"], plan["difficulty"], plan.get("difficulty_source") or ""))
    return fields


def text_sha(text):
    return hashlib.sha1(str(text or "").encode("utf-8")).hexdigest()[:16]


# ------------------------------------------------------------------------------------------- stage 0: make the check
#
# A task with no runnable check (no `check:`, no known test runner, or a plan the scout could give no check for) is
# not stopped: it goes through the splitter with a mandatory first stage, built here by RULES (not by a model) from the
# conventions this rig's own projects already follow - libs/@foundation's packages (`vitest` ^1.6, a `test` script
# `vitest run`, `vitest.config.ts` with globals and `./**/*.spec.ts|js`, specs in `__tests__/`) and libs/php-foundation
# (phpunit ^9.5|^10|^11 in require-dev, `phpunit.xml` with a Unit and a Feature suite, `tests/Unit`, PSR-4 `Tests`).
# The stage's own check is its new test's command with `check_expect: runs`: it must run and report, red is expected.


def _read_json(path):
    try:
        with io.open(path, encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def project_kind(root):
    """`php` or `js`: what stage 0 sets up. The runners the project's packs name decide (`packspec.runners_of`); both (or neither) count the
    tracked sources."""
    runners = _packspec.runners_of(root)
    has_js, has_php = "builtin:node" in runners, "builtin:php" in runners or "artisan" in _packspec.php_runners(root)
    if has_js and not has_php:
        return "js"
    if has_php and not has_js:
        return "php"
    code, out = _split._git(root, "ls-files")
    names = out.splitlines() if code == 0 else []
    php = sum(1 for n in names if n.endswith(".php") and not n.startswith(("vendor/", "docs/")))
    js = sum(1 for n in names if n.endswith((".js", ".ts", ".vue", ".jsx", ".tsx", ".mjs")) and not n.startswith("docs/"))
    return "php" if php > js else "js"


def _slug_for(task, limit=36):
    """A file-name slug of the task id, cut at a word boundary (never mid-word) once it is longer than `limit`."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(task).lower()).strip("-")
    if len(slug) > limit:
        cut = slug[:limit + 1]
        slug = cut.rsplit("-", 1)[0] if "-" in cut[limit // 2:] else slug[:limit]
    return slug.strip("-") or "task"


def _studly(task, limit=60):
    name = "".join(w.capitalize() for w in re.split(r"[^A-Za-z0-9]+", str(task)) if w)[:limit]
    return name if name[:1].isalpha() else "Task" + name


def _stage0_steps(setup_steps, spec, check, acceptance):
    """The stage's steps. Each is one line of at most 240 characters (the splitter's rule); the acceptance line is
    quoted whole when it fits and shortened with `...` when it does not - the task file holds it in full."""
    steps = list(setup_steps)
    head = "Write %s: ONE test that FAILS on the current code and captures this acceptance line: \"" % spec
    room = max(60, 238 - len(head) - 2)
    quoted = acceptance if len(acceptance) <= room else acceptance[:room - 3].rstrip() + "..."
    steps.append(head + quoted + "\".")
    steps.append("Run `%s`: it must execute and report the new test (red is fine; a crash or `No test files found` "
                 "is not). Do NOT fix the code here." % check)
    return [s[:240] for s in steps]


def _stage0_js(root, task, acceptance, first, project=""):
    pkg = _read_json(os.path.join(root, "package.json"))
    blob = json.dumps(pkg)
    test_script = str((pkg.get("scripts") or {}).get("test") or "")
    has_script = bool(test_script) and "no test specified" not in test_script
    has_vitest = "vitest" in blob
    ext = "ts" if os.path.isfile(os.path.join(root, "tsconfig.json")) or "typescript" in blob else "js"
    spec = _collected.collected_spec_path(project, first, _slug_for(task), root, kind="js", ext=ext)      # the name the runner collects
    setup = not (has_vitest or has_script)
    check = "npm test" if has_script and not has_vitest else "npx vitest run %s" % spec
    files, new = [], [spec]
    steps = []
    if setup:
        if os.path.isfile(os.path.join(root, "package.json")):
            files.append("package.json")
        else:
            new.insert(0, "package.json")
        new.insert(1 if "package.json" in new else 0, "vitest.config.%s" % ext)
        steps = ["Add to package.json (the libs/@foundation convention): devDependencies `vitest` \"^1.6.0\" (and `jsdom` "
                 "\"^27.1.0\" if the code needs a DOM) and the script \"test\": \"vitest run\".",
                 "Create vitest.config.%s: defineConfig({ test: { globals: true, environment: \"node\" (\"jsdom\" for "
                 "DOM code), include: [\"./**/*.spec.ts\", \"./**/*.spec.js\"], exclude: [\"**/node_modules/**\"] } })."
                 % ext,
                 "Install the packages with the ServerKit `install` call - never `npm install` in a terminal."]
    return {"kind": "js", "setup": setup, "spec": spec, "check": check, "files": files, "new_files": new,
            "steps": _stage0_steps(steps, spec, check, acceptance)}


def _stage0_php(root, task, acceptance, first, project=""):
    composer = _read_json(os.path.join(root, "composer.json"))
    isfile = lambda name: os.path.isfile(os.path.join(root, name))                # noqa: E731
    php = _packspec.php_runners(root)
    laravel, has_phpunit = "artisan" in php, "phpunit" in php
    spec = _collected.collected_spec_path(project, first, _studly(task), root, kind="php")
    check = ("php artisan test %s" if laravel else "vendor/bin/phpunit %s") % spec
    psr4 = ((composer.get("autoload") or {}).get("psr-4") or {})
    ns = (next(iter(psr4)) if psr4 else "").rstrip("\\")
    test_ns = ("%s\\Tests" % ns) if ns else "Tests"
    setup = not has_phpunit
    files, new, steps = [], [spec], []
    if setup:
        if isfile("composer.json"):
            files.append("composer.json")
        else:
            new.insert(0, "composer.json")
        new.insert(1 if "composer.json" in new else 0, "phpunit.xml")
        steps = ["Add to composer.json (the libs/php-foundation convention): require-dev `phpunit/phpunit` "
                 "\"^9.5|^10.0|^11.0\", autoload-dev psr-4 %s: \"tests/\", and the script \"test\": \"phpunit\"."
                 % json.dumps(test_ns + "\\"),
                 "Create phpunit.xml like libs/php-foundation/phpunit.xml: bootstrap vendor/autoload.php, a Unit suite "
                 "(./tests/Unit, suffix Test.php) and a Feature suite, source ./src. Do not run composer: the rig installs."]
    return {"kind": "php", "setup": setup, "spec": spec, "check": check, "files": files, "new_files": new,
            "steps": _stage0_steps(steps, "%s (namespace %s\\Unit)" % (spec, test_ns) if not laravel else spec, check,
                                   acceptance)}


def _stage0_measure(command, acceptance):
    """Stage 0 of a task whose acceptance is a measurement: the check IS the measuring command, with its expected result
    (`check_result`) - no new test file (`rigcore.common.measurement`; vicus-e2e-60 looped 17 rounds on an invented red test)."""
    want = _measurement.result_line(acceptance)
    steps = ["Run `%s` and read its summary line." % command,
             ("The whole task aims at: %s (the base may not hold it yet: report what it prints)." % want) if want else "Compare it with the figure the acceptance states: %s" % acceptance[:150],
             "Write the measured line in your closing note. Do NOT write a new test file and do NOT change code in this stage."]
    return {"kind": "measure", "setup": False, "spec": "", "check": command, "files": [], "new_files": [], "steps": steps,
            "check_result": want, "note": "This stage measures: `%s` must run and report the current numbers, red or green (the closing note quotes them). "
                                          "Only the LAST stage is measured by the same command; each earlier stage has a check of its own." % command}


def make_stage0(root, project, task, plan, text):
    """The mandatory first stage, "make the check", of a task with no runnable check - a dict in the splitter's stage
    shape (`slug`, `title`, `files`, `new_files`, `check`, `acceptance`, `steps`) plus `check_expect: runs`, and `spec`,
    `kind`, `setup` for the record. Its `check` is the command the LATER stages are measured by. A measurement acceptance
    gets the measuring command instead of a test (`_stage0_measure`). {} when the rules refuse the stage
    (`measurement.stage0_problems`): the splitter then plans without a stage 0 and `res["stage0_refused"]` says why."""
    acceptance = " ".join((_plan.field(text, "acceptance") or plan.get("acceptance") or plan.get("summary")
                           or task).split())[:300].replace('"', "'")
    first = next(iter(list(plan.get("files") or []) + list(plan.get("new_files") or [])), "")
    command = _measurement.command_of(text)
    if _measurement.is_measurement(acceptance, _plan.field(text, "kind")) and command:
        got = _stage0_measure(command, acceptance)
        got.update({"slug": STAGE0_SLUG, "title": "measure the acceptance", "check_expect": _measurement.EXPECT_MEASURES,
                    "acceptance": "`%s` runs and reports the current numbers, whatever they are%s." % (
                        command, (" (the whole task aims at: " + got["check_result"] + ")") if got["check_result"] else "")})
    else:
        build = _stage0_php if project_kind(root) == "php" else _stage0_js
        got = build(root, task, acceptance, first, project)
        got.update({"slug": STAGE0_SLUG, "title": "make the check", "check_expect": "runs",
                    "acceptance": "The runner exists and `%s` runs the new test and reports it (red is expected for this "
                                  "stage): that command is the check of the later stages." % got["check"]})
    refused = _measurement.stage0_problems(got, acceptance, command, task, _plan.field(text, "kind"))
    return dict(got, refused=refused) if refused else got


# ------------------------------------------------------------------------------------------- the whole thing


def run_scout(root, project, task, complete, scratch_base, write=False, policy=None, date="", now=None,
              outline_py="", force_large="", assessment_note="", facts_budget_s=None):
    """Scout one task. Never raises for a model or IO problem.

    `facts_budget_s` bounds the project-facts reading by what is left of the caller's step (`projectfacts.project_facts`); a facts failure never breaks scouting (`safe_facts`).
    `assessment_note` (F1) is a short, model-free reading of the task from the gateway's Task Assessment
    door, laid on the prompt as EVIDENCE: it is the door's complexity/risk/stages, and it changes nothing
    about how the route is decided - `route()` below still reads the plan this call makes and stays the
    rule. "" (the default) keeps the prompt exactly what it was, so a rig without the assessment is
    byte-for-byte the old behaviour.

    `status`: `not-found`, `has-stages` (nothing to scout), `unavailable` (the lane did not answer: transient),
    `invalid` (two answers in a row refused by the rules: transient, the old path is used), `scouted`.
    A scouted result carries `route`, `why`, `plan`, `lane` and, when `write`, `commit` (the task file's own
    commit: fields for small/medium - `assumptions:` among them - and `blocked_on: needs a person: <contradiction>`
    for blocked). A `large` result writes nothing: the caller runs the splitter with `split_extra(res)`, and, when the
    result carries a `stage0`, `first_stage=res["stage0"]` and `assumptions=res["assumptions"]`.
    """
    policy = policy or DEFAULT_POLICY
    date = date or time.strftime("%Y-%m-%d", time.gmtime(now))
    started = time.time()
    tasks_dir = os.path.join(root, "docs", "TASKS")
    rel = "docs/TASKS/%s.md" % task
    text = _split._read(os.path.join(tasks_dir, task + ".md"))
    res = {"task": task, "project": project, "status": "", "route": "", "why": "", "plan": None, "lane": "",
           "base": base_commit(root), "attempts": 0, "stages": [], "files": {}, "elapsed_s": 0.0}
    if text is None:
        res["status"] = "not-found"
        return res
    if _split.has_stages(tasks_dir, task) or _split.owner_runs_whole(text):      # nothing to scout: split already, or the owner said whole
        res["status"] = "has-stages"
        return res
    ctx = gather(root, project, task, text, policy, outline_py, facts_budget_s)
    res["named"] = ctx["files"]
    system, user = scout_messages(task, project, ctx, policy["context_chars"])
    if assessment_note:
        # the door's reading as context for the model's own; it is appended, never a field the route reads,
        # and it is not written to the task file (so the task's brief signature - the assessment's own cache
        # key - does not move). The route is decided by `route()` from the plan, below, unchanged.
        user = user + "\n\n" + assessment_note
    exists = lambda p: os.path.isfile(os.path.join(root, *p.split("/")))           # noqa: E731
    isdir = lambda p: os.path.isdir(os.path.join(root, *p.split("/")))             # noqa: E731
    problems, plan = [], None
    for attempt in (1, 2):
        ask = user if attempt == 1 else (
            user + "\n\nYOUR PREVIOUS ANSWER WAS REFUSED BY THE RULES: " + "; ".join(problems[:6])
            + ". Answer again with a corrected JSON plan.")
        try:
            raw = complete(system, ask)
        except Exception as exc:                                                    # noqa: BLE001
            res["status"], res["why"] = "unavailable", "the %s lane did not answer: %s" % (_split.LANE, str(exc)[:120])
            res["elapsed_s"] = round(time.time() - started, 1)
            return res
        res["attempts"] = attempt
        got, why = parse_scout_reply(raw)
        if got is None:
            problems = [why]
            continue
        plan, problems = validate(got, project, exists, isdir, _measure.runner_facts(root), root)
        if not problems:
            break
    res["elapsed_s"] = round(time.time() - started, 1)
    refused = bool(problems) and all(p.startswith(TAXONOMY_PROBLEM) for p in problems)
    if problems and not refused:
        res["status"], res["why"], res["plan"] = "invalid", "; ".join(problems[:4]), plan
        return res
    # the shared taxonomy: kind and writes are settled before the route (a read-only task needs no check and is never split); the difficulty after it
    author = _taskfile.parse(text)[0] or {}
    plan["kind"], plan["writes"], taxonomy_said = settle_kind(plan, author, refused)
    read_only = not plan["writes"]
    if read_only:
        plan["check"] = ""                       # the report's own check is built in (`rigcore.gate.readonly`), never a project test
    res["plan"] = plan
    res["status"] = "scouted"
    # log mode: the size and what sizing WOULD decide are kept beside the route, to set the threshold from measured diffs later
    res["size"] = dict(_split.size_signals(text, list(plan["files"]) + list(plan["new_files"])),
                       would_split=bool(_split.size_reason(text, list(plan["files"]) + list(plan["new_files"]), task)), mode=_split.size_mode())
    accept = _plan.field(text, "acceptance") or plan.get("acceptance") or plan.get("summary") or task
    if not read_only and needs_check(plan, ctx["check"]) and _measurement.is_measurement(accept, _plan.field(text, "kind")) and not _measurement.command_of(text) \
            and not plan.get("contradiction"):
        # a measurement acceptance with no command to measure it by: an invented test would measure something else
        plan["contradiction"] = ("the acceptance is a measurement (%s) but the task names no command the rig can run; "
                                 "name it in `check:`" % " ".join(str(accept).split())[:120])
    # small or medium is decided by the WORK, from data (owner, 2026-10-21): the lines of the files the plan changes today, the kind of the check
    res["work"] = work_size(root, plan["files"], plan.get("check") or ctx["check"], policy, tests=list(plan["files"]) + list(plan["new_files"]))
    res["route"], res["route_why"] = route(plan, ctx["check"], policy, text, task, res["work"], read_only=read_only)
    if read_only and res["route"] == "large":
        # a read-only task is one report, never cut into stages (a stage would need a check that makes code)
        res["route"], res["route_why"] = "medium", "read-only %s task: one report, not split (%s)" % (plan["kind"], res["route_why"][:100])
    if force_large and res["route"] in ("small", "medium") and not read_only:
        # the rungs of the ladder rejected this task: whatever the plan called it, it is cut into stages (`rigcore.common.ladder`)
        res["route"], res["route_why"] = "large", force_large
    res["why"] = res["route_why"]
    res["lane"] = lane_for(res["route"], policy)
    plan["difficulty"], difficulty_said = plan_difficulty(plan, author, res["route"], refused, task, res.get("work"), res["lane"])
    plan["assumptions"] = (taxonomy_said + list(plan.get("assumptions") or []) + difficulty_said)[:MAX_ASSUMPTIONS]
    res["assumptions"] = list(plan.get("assumptions") or [])
    if res["route"] == "blocked":
        marked = _split.mark_parent(text, "%s: %s (rig-autodispatch scout %s)"
                                    % (NEEDS_PERSON, plan["contradiction"][:500], date))
        res["files"] = {rel: marked} if marked is not None else {}
        if write and marked is not None:
            sha, bad = _split.commit_files(root, scratch_base, "scout-" + task, {rel: marked},
                                           "scout: %s needs a person (a contradiction)" % task, rig=True)
            res["commit"], res["commit_error"] = sha, bad
    elif res["route"] == "large":
        if needs_check(plan, ctx["check"]):
            made = make_stage0(root, project, task, plan, text)
            if made.get("refused"):
                res["stage0_refused"] = "; ".join(made["refused"])
            else:
                res["stage0"] = made
    elif res["route"] in ("small", "medium"):
        changed = _taskfile.set_fields(merge_files(text, list(plan["files"]) + list(plan["new_files"])),
                                       task_fields(plan, res["lane"], res["route"], date), overwrite=False)
        res["files"] = {rel: changed} if changed is not None else {}
        if write and changed is not None:
            sha, bad = _split.commit_files(root, scratch_base, "scout-" + task, {rel: changed},
                                           "scout: plan %s as %s (%s)" % (task, res["route"], res["route_why"][:80]), rig=True)
            res["commit"], res["commit_error"] = sha, bad
    res["text_sha"] = text_sha(_split._read(os.path.join(tasks_dir, task + ".md")))
    res["base"] = base_commit(root) if res.get("commit") else res["base"]
    return res


def split_extra(res):
    """What the splitter is told when the scout found the task large: the scout's own reading, as `extra`."""
    plan = res.get("plan") or {}
    rows = ["A scout read this task and judged it large (%s)." % res.get("why", "")]
    if plan.get("summary"):
        rows.append("Summary: " + plan["summary"])
    if plan.get("files") or plan.get("new_files"):
        rows.append("Files it expects to touch: " + ", ".join(list(plan.get("files") or []) + list(plan.get("new_files") or [])))
    if plan.get("risks"):
        rows.append("Risks: " + "; ".join(plan["risks"]))
    if plan.get("complexity"):
        rows.append("Complexity it read: %s%s." % (plan["complexity"], (" - " + plan["complexity_why"]) if plan.get("complexity_why") else ""))
    if plan.get("steps"):
        # the splitter's own rule is 1-6 short steps per stage: a longer draft is shown cut, never copied whole
        rows.append("Its draft steps (a stage has at most %d): %s" % (_split.MAX_STEPS, " / ".join(plan["steps"][:5])))
    if res.get("assumptions"):
        rows.append("Assumptions it made (keep them, do not ask): " + "; ".join(res["assumptions"]))
    stage0 = res.get("stage0")
    if stage0:
        if stage0.get("kind") == "measure":
            rows.append("The acceptance is a measurement. The rig adds a stage 0, `%s`, BEFORE your stages: it only runs `%s` "
                        "(expected: %s). Do NOT plan stage 0 and do NOT invent a test; plan only the stages that make that "
                        "command give the expected result: the rig makes the LAST stage's check `%s`; every EARLIER stage needs its own check, a spec or test file of that stage alone (never `%s`)."
                        % (STAGE0_SLUG, stage0["check"], stage0.get("check_result") or "the acceptance's figure", stage0["check"], stage0["check"]))
            return "\n".join(rows)
        rows.append("The task has no runnable check. The rig adds a stage 0, `%s`, BEFORE your stages: it %s and writes "
                    "the failing test %s; its command is `%s`. Do NOT plan stage 0. Plan only the stages that make that "
                    "test pass: the rig makes the LAST stage's check `%s`; every earlier stage needs its own check, a spec or test file of that stage alone that "
                    "can go green after it (never `%s`: it needs every stage done)." % (STAGE0_SLUG, "sets the test runner up" if stage0.get("setup")
                                         else "uses the existing test runner", stage0["spec"], stage0["check"],
                                         stage0["check"], stage0["check"]))
    return "\n".join(rows)


def record(res):
    """The plan record for a scout result: the splitter's shape (`rigcore.split.plan_record`), role `scout`, plus
    `route`, the routed lane, the base commit and the estimate the statistics compare with what happened."""
    rec = _split.plan_record({"task": res.get("task"), "project": res.get("project"), "status": res.get("status"),
                              "why": res.get("why"), "reasons": [], "named": res.get("named") or [],
                              "attempts": res.get("attempts", 0), "role": "scout"}, role="scout")
    plan = res.get("plan") or {}
    rec.update({"route": res.get("route") or "", "route_why": res.get("route_why") or "", "model_lane": res.get("lane") or "",
                "base": res.get("base") or "", "elapsed_s": res.get("elapsed_s", 0.0), "text_sha": res.get("text_sha") or "",
                "committed": res.get("commit") or "", "plan": plan, "assumptions": list(res.get("assumptions") or []),
                "contradiction": plan.get("contradiction") or "",
                "taxonomy": {"kind": plan.get("kind") or "", "writes": plan.get("writes"), "difficulty": plan.get("difficulty") or "",
                             "difficulty_route": plan.get("difficulty_route") or "", "difficulty_source": plan.get("difficulty_source") or ""},
                "work": {k: (res.get("work") or {}).get(k) for k in ("lines", "heavy", "weight", "known")} if res.get("work") else None,
                "stage0": {k: res["stage0"].get(k) for k in ("kind", "setup", "spec", "check")} if res.get("stage0") else None,
                "estimate": {"files": len(plan.get("files") or []) + len(plan.get("new_files") or []),
                             "lines": plan.get("est_lines", 0), "size": plan.get("size", ""), "complexity": plan.get("complexity", "")}})
    return rec


def still_valid(entry, root, text):
    """Whether a cached scout `entry` (state["scout"][task]) still stands: same task text as the scout left it, and
    no file the plan touches has changed in the project since the plan's base commit. A new commit elsewhere in the
    project does not make a plan stale."""
    if not isinstance(entry, dict) or entry.get("status") != "scouted":
        return False
    if entry.get("route") not in ROUTES:           # an entry of the first scout (`unclear`) is planned again
        return False
    if entry.get("text_sha") and entry["text_sha"] != text_sha(text):
        return False
    base, head = entry.get("base"), base_commit(root)
    if not base or not head:
        return False
    if base == head:
        return True
    code, out = _split._git(root, "diff", "--name-only", base, head)
    if code != 0:
        return False
    changed = set(out.split())
    return not changed.intersection(entry.get("files") or [])


def assumptions_text(assumptions, limit=700):
    """The owner-facing line `Assumptions: a; b` (in the catalogue's language; the panel and the notice both use it)."""
    rows = [" ".join(str(a).split()) for a in assumptions or [] if str(a).strip()]
    return _i18n.t("scout.assumptions", items="; ".join(rows))[:limit] if rows else ""


def assumptions_notice(res):
    """The one panel/Telegram sentence a scouted task with assumptions gets, so the owner can override a default:
    write the answer into the task file's `assumptions:` list (a person's own line is never overwritten). "" when
    the scout made none."""
    said = assumptions_text(res.get("assumptions"))
    if not said:
        return ""
    return ("*rig-autodispatch: %s/%s scouted as %s.* %s. Nothing waits for an answer; to override a default, edit "
            "`assumptions:` in the task file before the room starts."
            % (res.get("project"), res.get("task"), res.get("route"), said))


def blocked_notice(res):
    """The sentence for the one case that stops a task: a real contradiction. Says what contradicts what."""
    plan = res.get("plan") or {}
    return ("*rig-autodispatch: %s/%s %s.* A scout read it and found a contradiction it cannot resolve: %s. The file "
            "says `blocked_on` until a person settles it in the task file and removes the line; nothing is "
            "dispatched meanwhile." % (res.get("project"), res.get("task"), NEEDS_PERSON,
                                       str(plan.get("contradiction") or res.get("why"))[:600]))
