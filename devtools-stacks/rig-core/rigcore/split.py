"""`rigcore.split` - a task too big for one room is cut into stages BEFORE it is dispatched.

rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts, parts 2-4 (un-deferred by the
2026-10-03 independent review). One completion on the `strong` lane writes the stages (two redos if the rules refuse it); RULES decide whether to
trust it. On any doubt the parent is marked `wants a split by a person` - nothing is guessed.

Host-safe on purpose (it is called from `rig-autodispatch`, which runs on the host): no `requests`, no bridge globals,
only `rigcore.common`. Everything that touches the world is injected (`complete`) or an explicit argument.

The format follows the stage files the owner split by hand (pie-js-24-s15-s1.., vicus-prod-47-s1..): the stage has
`parent:`, `depends_on:` (the previous stage), `files:`, `check:`, `acceptance:`, `generated_by: split` and a short
`## Steps`; the parent gets one `blocked_on:` line, which `rig-autodispatch` and the panel already read.
"""
import inspect
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

import rigcore.common.basebranch as _basebranch
import rigcore.common.checkplan as _plan
import rigcore.common.config as _config
import rigcore.common.collected as _collected
import rigcore.common.dirtledger as _ledger
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.laneroles as _laneroles
import rigcore.common.measure as _measure
import rigcore.common.measurement as _measurement
import rigcore.common.prompts as _prompts
import rigcore.common.spendmeta as _spendmeta
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
import rigcore.common.taskstore as _taskstore
import rigcore.common.taxonomy as _taxonomy
import rigcore.common.treelease as _treelease

# rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the split asks the presiding lane `lead`
# (the owner's lead provider first, then the strongest free models, 300 s per call). `strong` stays the
# fallback for a gateway that does not have the lane yet, or whose gate refuses this key.
LANE = _laneroles.LEAD
FALLBACK_LANE = _laneroles.STRONG
# The caller names the spend log carries for the lane's three single-shot users (the panel groups by them).
SPLIT_CALLER = "rig-autodispatch-split"
SCOUT_CALLER = "lead-scout"       # a scout passes caller=SCOUT_CALLER to gateway_complete
# Measured 2026-10-12 (spend log, caller rig-autodispatch-split): 14 of 30 calls in three days ended at 4996-5000
# completion tokens - the old 5000 limit - and the plan was cut off mid-JSON. A reasoning model spends part of the limit
# thinking, so the limit is wide; the plan itself is a few hundred tokens.
MAX_TOKENS = 12000
CUT_GROWTH = 2                    # an answer the token limit cut is asked again with this many times the budget of the cut one ...
MAX_TOKENS_CEIL = 3 * MAX_TOKENS  # ... up to this one: 54 of 205 split calls in 2026-10-27..11-02 (reasoning models) spent all 12000 tokens thinking, and the next ask was cut the same way
MAX_FILES_PER_STAGE = 3
MAX_STAGES = 8
MIN_STAGES = 2
LARGE_SOURCE_FILES = 3            # "more than 3 source files named"
MAX_STEPS = 6
MAX_STEP_CHARS = 240              # a step is one short line: the worker brief prints each under STEPS
REDOS = 2                         # a plan the rules refuse is asked again this many times, each with what is still wrong
MAX_ITER_SHARE = 0.9              # a room that spent this share of its step budget "hit max iterations"
MAX_ITER_CALLS = int(_config.TASK_ITERATIONS * MAX_ITER_SHARE + 1e-9)      # 270 at the 300-step default: derived, not a second literal
BAD_CLASSES = ("context-exhausted", "big-file")
SIZE_WORDS = ("l", "xl", "large", "big", "huge")
SOURCE_EXT = (".py", ".php", ".js", ".jsx", ".ts", ".tsx", ".vue", ".mjs", ".cjs", ".css", ".scss", ".sh",
              ".go", ".rs", ".java", ".rb", ".cs")
# Sizing before the first dispatch (owner, 2026-10-12: the splitter let pf-04 and foundation-i18n-15 through cold). Three signals read from the
# task file alone, no model: the clauses of its acceptance (`(1) ... (2) ...`, else the `;`-separated parts) or its numbered steps, whichever
# is more; the areas it names (the top two directory levels of the source files, plus code identifiers like `StripeGateway::`); and the diff
# those imply - LINES_PER_CLAUSE for every clause, LINES_PER_EXTRA_AREA for every area beyond the first. A task whose estimate reaches
# LARGE_DIFF_LINES is split before any room opens on it. Calibrated on the two tasks above (pf-04: 3 clauses, 2 areas, 280 lines estimated, 261
# written; a one-clause one-file task is 80); a stage of the splitter is never judged by it (`ladder.is_stage`).
LINES_PER_CLAUSE = 80
LINES_PER_EXTRA_AREA = 40
LARGE_DIFF_LINES = 250
_ENUM = re.compile(r"\((\d{1,2})\)")
_STEP_LINE = re.compile(r"^\d{1,2}[.)][ \t]+\S")                  # a TOP-LEVEL numbered line: no indent, so no sub-step
_HEADING = re.compile(r"^#{1,6}[ \t]+(.*)$")
_STEPS_HEADING = re.compile(r"step|shape|plan|how|крок|план|порядок", re.I)         # only a numbered list under a heading like this is the work's own steps
_IDENT = re.compile(r"`?\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+)\b(?=`|::|->)")
_TOKEN = re.compile(r"`([^`\s]+)`")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{2,38}[a-z0-9]$")
_PATH = re.compile(r"^[A-Za-z0-9._@/-]+$")
PERSON_MARK = "wants a split by a person"
SPLIT_INTO = _taskfile.SPLIT_INTO          # what a parent's `blocked_on:` starts with once it is split (`rigcore.panel.stages` reads it too)


# ------------------------------------------------------------------------------------------- is it large


def _is_source(path):
    low = path.lower()
    return low.endswith(SOURCE_EXT) and not low.startswith(("docs/", ".")) and "/docs/" not in low


def named_files(fields_text, exists=None):
    """Source files a task file names: `files:` and backticked paths anywhere in it, in order of appearance.

    `exists`, when given, filters the backticked ones only (prose like `Node.js` is not a file); `files:` is the
    author's own list and counts as written.
    """
    out = []

    def add(path):
        path = re.sub(r":\d+(?:-\d+)?$", "", path.strip().strip(",.;)")).lstrip("./")
        if path and _PATH.match(path) and _is_source(path) and path not in out:
            out.append(path)
    for path in _plan.file_list(_plan.field(fields_text, "files")):
        add(path)
    for match in _TOKEN.finditer(str(fields_text or "")):
        token = re.sub(r":\d+(?:-\d+)?$", "", match.group(1)).lstrip("./")
        if exists is not None and not exists(token):
            continue
        add(token)
    return out


def size_marker(text):
    """The front-matter size marker (`size: L|large|...`, `split: needed|yes`, or an `estimate_h` above the setting `tasks.split_above_h`: the readiness
    check's `needs_split`, decided in `rigcore.common.taskready`, so the dispatcher scouts first what the check warned about), or ""."""
    size = _plan.field(text, "size").lower()
    if size in SIZE_WORDS:
        return "size: %s" % size
    if _plan.field(text, "split").lower() in ("needed", "yes", "true", "wanted"):
        return "split: needed"
    return _taskready.too_big_note(_plan.field(text, "estimate_h"))


def bad_attempt(records, task):
    """Why an earlier room on `task` ended badly in a way a smaller task fixes - or "".

    `records` are room-failures.jsonl rows. Context exhaustion and a big file are the classifier's own classes;
    "max iterations" is a room that spent almost all of its call budget (`MAX_ITER_CALLS`) without a clean ending.
    """
    for rec in records or []:
        if not isinstance(rec, dict) or rec.get("task") != task or rec.get("resolved"):
            continue
        classes = [c for c in (rec.get("classes") or []) if c in BAD_CLASSES]
        if classes:
            return "a previous room ended %s (%s)" % (classes[0], str(rec.get("cid8") or "")[:8])
        calls = rec.get("calls")
        if isinstance(calls, int) and calls >= MAX_ITER_CALLS:
            return "a previous room hit max-iterations (%d calls, %s)" % (calls, str(rec.get("cid8") or "")[:8])
        if "max-iterations" in (rec.get("ending") or []) or "max-iterations" in (rec.get("classes") or []):
            return "a previous room hit max-iterations (%s)" % str(rec.get("cid8") or "")[:8]
    return ""


def top_level_steps(body):
    """How many top-level numbered lines stand under a steps-like heading in `body` - never an evidence list, a log of what landed, or a
    sub-step (those are indented or sit under other headings)."""
    count, in_steps = 0, False
    for line in str(body or "").splitlines():
        heading = _HEADING.match(line)
        if heading:
            in_steps = bool(_STEPS_HEADING.search(heading.group(1)))
        elif in_steps and _STEP_LINE.match(line):
            count += 1
    return count


def size_mode():
    """`on` when a task large by its size signals is really split; `log` (the default) when the size and the would-split decision are only
    recorded - until about 20 dispatched tasks have both an estimate and a measured branch diff to set the threshold from (review of
    2026-10-12). `SIZE_SPLIT=on` in the dispatcher's environment turns it on."""
    return "on" if str(os.environ.get("SIZE_SPLIT") or "log").strip().lower() == "on" else "log"


def size_split_reason(text, files=None, task=""):
    """`size_reason`, but only when sizing is really on (`size_mode`); "" in log mode."""
    return size_reason(text, files, task) if size_mode() == "on" else ""


def size_signals(text, files=None):
    """`{"clauses", "areas", "est_diff"}` for a task file's text (see the sizing note above): acceptance clauses or numbered steps,
    named areas, and the diff in lines they estimate. `files` are the source files the task names (`named_files`)."""
    meta, body = _taskfile.parse(text)
    acceptance = str(_plan.field(text, "acceptance") or "")
    numbered = {m.group(1) for m in _ENUM.finditer(acceptance)}
    parts = len(numbered) or len([p for p in acceptance.split(";") if len(p.strip()) >= 12])
    clauses = max(parts, top_level_steps(body))
    areas = {"/".join(f.split("/")[:-1][:2]) for f in files or []} | {m.group(1) for m in _IDENT.finditer(str(text or ""))}
    areas.discard("")
    est = LINES_PER_CLAUSE * clauses + LINES_PER_EXTRA_AREA * max(0, len(areas) - 1)
    return {"clauses": clauses, "areas": len(areas), "est_diff": est}


def size_reason(text, files=None, task=""):
    """Why the task file is large by its own measurable signals - or "". A stage is never large by them."""
    if _ladder.is_stage(task):
        return ""
    got = size_signals(text, files)
    if got["est_diff"] < LARGE_DIFF_LINES:
        return ""
    return "estimated diff about %d lines (%d acceptance clause(s) or step(s), %d area(s); rule: %d or more)" % (
        got["est_diff"], got["clauses"], got["areas"], LARGE_DIFF_LINES)


def _owner_setting(key):
    """An owner setting (`rigcore.common.settings`), its registry default when the store cannot be read."""
    import rigcore.common.settings as _settings          # at call time, as `taskready.split_above_hours` does
    try:
        return _settings.get(key)
    except Exception:                                    # noqa: BLE001 - an unreadable store is the default
        return _settings.BY_KEY[key].default


STAGE_FILES_SETTING = "tasks.stage_skips_file_count"
# The kinds of `estimate`'s reasons, in the order they are found (`kinds`): what `whole_first_why` reads.
REASON_SIZE, REASON_FILES, REASON_HOURS, REASON_MARKER, REASON_PRIOR = "size", "files", "hours", "marker", "prior"


def estimate(text, records=None, task="", exists=None):
    """{"large": bool, "reasons": [...], "kinds": [...], "files": [...]} for one task file's text; `kinds[i]` is the kind of `reasons[i]` (`REASON_*`).
    A stage (`ladder.is_stage`) is not large for the source files its text names (owner, 2026-11-20, setting `tasks.stage_skips_file_count`): its plan
    gave it at most `MAX_FILES_PER_STAGE` to change, and the paths its text quotes (earlier stages' specs, the parent's files) are no measure of it -
    15 stages were cut again for that alone (14 days to 2026-11-20)."""
    files = named_files(text, exists)
    reasons, kinds = [], []
    sized = size_reason(text, files, task)
    log = {}
    if sized:
        if size_mode() == "on":
            reasons.append(sized)
            kinds.append(REASON_SIZE)
        else:
            log = dict(size_signals(text, files), would_split=True, reason=sized, mode="log")
    if len(files) > LARGE_SOURCE_FILES and not (_ladder.is_stage(task) and _owner_setting(STAGE_FILES_SETTING)):
        reasons.append("%d source files named (more than %d)" % (len(files), LARGE_SOURCE_FILES))
        kinds.append(REASON_FILES)
    marker = size_marker(text)
    if marker:
        reasons.append("size marker `%s`" % marker)
        kinds.append(REASON_HOURS if marker.startswith("estimate_h") else REASON_MARKER)
    prior = bad_attempt(records, task)
    if prior:
        reasons.append(prior)
        kinds.append(REASON_PRIOR)
    return {"large": bool(reasons), "reasons": reasons, "kinds": kinds, "files": files, "size_log": log}


# ------------------------------------------------------------------------------------------- whole first (owner, 2026-11-20)
#
# Most cuts happened before any room had tried the task (14 days to 2026-11-20: 35 of 43 first cuts - scout route 23, file count 9, size marker 3; the
# ladder 8), and a stage of a stage merged half as often as a first-level stage. A task whose ONLY reasons to be cut are mid-size - more than
# `LARGE_SOURCE_FILES` and at most `tasks.whole_first_max_files` named source files, and/or an `estimate_h` above `tasks.split_above_h` and at most
# `tasks.whole_first_max_h` - gets ONE room on the strong lane first (`lane: strong` in its file: its first rung; the dispatch lane gate prices that
# lane like any room's) with the whole-task budget; it is cut only after that room's ladder ends (`ladder_split_why` forces the split then).
WHOLE_FIRST_SETTING = "tasks.whole_first"
WHOLE_FIRST_FILES_SETTING = "tasks.whole_first_max_files"
WHOLE_FIRST_HOURS_SETTING = "tasks.whole_first_max_h"
WHOLE_FIRST_LANE = _laneroles.STRONG


def whole_first_hours(text):
    """`(hours, mid)` of the task file's `estimate_h`: `mid` True when it is above `tasks.split_above_h` and at most `tasks.whole_first_max_h`."""
    hours = _taskready.estimate_hours(_plan.field(text, "estimate_h"))
    if hours is None:
        return None, False
    return hours, _taskready.split_above_hours() < hours <= float(_owner_setting(WHOLE_FIRST_HOURS_SETTING))


def whole_first_why(est, text, task):
    """The sentence when `est` (`estimate` of `text`) is large ONLY for mid-size reasons and the task gets one whole room first, else "". Never for a stage
    (its ladder decides), a task with the owner's size words (`size: L`, `split: needed`), an earlier room that ended badly, or the setting off."""
    if not est.get("large") or _ladder.is_stage(task) or not _owner_setting(WHOLE_FIRST_SETTING):
        return ""
    kinds = list(est.get("kinds") or [])
    if not kinds or set(kinds) - {REASON_FILES, REASON_HOURS}:
        return ""
    said = []
    if REASON_FILES in kinds:
        count = len(est.get("files") or [])
        if not LARGE_SOURCE_FILES < count <= int(_owner_setting(WHOLE_FIRST_FILES_SETTING)):
            return ""
        said.append("%d named source files" % count)
    if REASON_HOURS in kinds:
        hours, mid = whole_first_hours(text)
        if not mid:
            return ""
        said.append("estimate_h %g h" % hours)
    return "whole first: only mid-size reasons (%s) - one room on the %s lane, cut only when its ladder ends" % (", ".join(said), WHOLE_FIRST_LANE)


def whole_first_plan_why(plan, text, task, max_lines):
    """The scout's twin of `whole_first_why`: the sentence when a scout plan routed `large` ONLY for its count of files - the files it changes on the base
    (`plan["files"]`; its new files and tests are not counted) at most `tasks.whole_first_max_files`, its lines at most `max_lines`, its size not `l` - and
    the task file's own reasons (`estimate`, no room records) are mid-size or none; else ""."""
    if _ladder.is_stage(task) or not _owner_setting(WHOLE_FIRST_SETTING):
        return ""
    changed = len(plan.get("files") or [])
    if changed > int(_owner_setting(WHOLE_FIRST_FILES_SETTING)) or int(plan.get("est_lines") or 0) > int(max_lines) or plan.get("size") == "l":
        return ""
    est = estimate(text, None, task)
    if est["large"] and not whole_first_why(est, text, task):
        return ""
    return "whole first: %d files to change (%d with its new files and tests), about %d lines - one room on the %s lane, cut only when its ladder ends" % (
        changed, changed + len(plan.get("new_files") or []), int(plan.get("est_lines") or 0), WHOLE_FIRST_LANE)


# ------------------------------------------------------------------------------------------- the shadow partition rule (owner, 2026-11-20)
#
# Logged, never acted on: a split is a fair partition when at most `PARTITION_PAIR_SHARE_MAX` percent of its stage pairs share a file, no file is in
# `PARTITION_HOT_STAGES` or more stages, and every stage has a check that is red on the base (its spec is a new file of the stage, or `check_expect`
# red/runs). Else the rule "would keep it whole". Written into the plan record (`plan_record`) beside the stages; setting `tasks.partition_shadow`.
PARTITION_SETTING = "tasks.partition_shadow"
PARTITION_PAIR_SHARE_MAX = 20
PARTITION_HOT_STAGES = 3


def stage_red_on_base(stage):
    """True when a planned stage's check is red on the base by construction: the test it runs is a new file of the stage, or it says `check_expect: red`
    (an existing test that fails) or `runs` (a stage 0's red test)."""
    if str(stage.get("check_expect") or "").strip() in ("red", "runs"):
        return True
    new = [str(p) for p in stage.get("new_files") or []]
    files = [str(p) for p in stage.get("files") or []] + new
    return any(spec in new or any(p.endswith(spec) for p in new) for spec in _measure.specs_of(str(stage.get("check") or ""), files))


def partition_stats(stages):
    """The shadow partition rule over a plan's `stages` (dicts with `files`, `new_files`, `check`, `check_expect`): `{stages, pairs, pairs_sharing,
    pair_share (percent), hot_files (in PARTITION_HOT_STAGES or more stages), red_on_base, would_keep_whole, why}`."""
    stages = [s for s in stages or [] if isinstance(s, dict)]
    sets = [set(map(str, s.get("files") or [])) | set(map(str, s.get("new_files") or [])) for s in stages]
    pairs = len(sets) * (len(sets) - 1) // 2
    sharing = sum(1 for i in range(len(sets)) for j in range(i + 1, len(sets)) if sets[i] & sets[j])
    seen = {}
    for files in sets:
        for path in files:
            seen[path] = seen.get(path, 0) + 1
    hot = sorted(path for path, n in seen.items() if n >= PARTITION_HOT_STAGES)
    red = sum(1 for s in stages if stage_red_on_base(s))
    share = round(100.0 * sharing / pairs, 1) if pairs else 0.0
    why = [said for said, bad in (("%s%% of stage pairs share a file (rule: at most %d%%)" % (share, PARTITION_PAIR_SHARE_MAX), share > PARTITION_PAIR_SHARE_MAX),
                                  ("%d file(s) in %d or more stages" % (len(hot), PARTITION_HOT_STAGES), bool(hot)),
                                  ("%d of %d stages have no check red on the base" % (len(stages) - red, len(stages)), red < len(stages))) if bad]
    return {"stages": len(stages), "pairs": pairs, "pairs_sharing": sharing, "pair_share": share, "hot_files": hot[:20], "red_on_base": red,
            "would_keep_whole": bool(why), "why": "; ".join(why) or "a fair partition: the split stands"}


def partition_line(record):
    """The compact log line of a plan record's shadow partition rule, "" when it has none."""
    got = (record or {}).get("partition") or {}
    if not got:
        return ""
    return "partition (shadow): %d stages, %d of %d pairs share a file (%s%%), %d file(s) in %d+ stages, %d of %d red on the base - %s" % (
        got["stages"], got["pairs_sharing"], got["pairs"], got["pair_share"], len(got["hot_files"]), PARTITION_HOT_STAGES, got["red_on_base"],
        got["stages"], "would keep whole (%s)" % got["why"] if got["would_keep_whole"] else "split OK")


has_stages = _taskfile.has_stages      # the predicates live in `common.taskfile`: `common.parked` asks them too (a SPLIT decision needs them)


# ------------------------------------------------------------------------------------------- the prompt

# The check forms of the runner, said to a planning model once (the scout's prompt uses them too): the script list is `checkplan.NPM_SCRIPTS` itself.
NPM_FORMS = "`npm test`, `npm run <script>` with nothing after the script name (the scripts: %s)" % ", ".join(_plan.NPM_SCRIPTS)
SPEC_FORMS = ("`npx vitest run <spec file>` or `npx playwright test <spec file>` (one spec) to run one spec - never `npm run <script> -- <spec>`, "
              "the runner passes no npm arguments on")

SYSTEM = (
    "You split ONE software task into small, independently mergeable stages for weak coding models. "
    "Answer with JSON only, no prose, exactly: "
    '{"stages":[{"slug":"kebab-case-name","title":"short","files":["existing/path.ext"],'
    '"new_files":["path/of/a/new/file.ext"],"check":"one command","acceptance":"one checkable sentence",'
    '"steps":["short imperative step"],"complexity":"low|medium|high","complexity_why":"one short sentence"}]}. '
    "`complexity` is how hard the stage's change is for a weak model, whatever its size: high = geometry or algorithms, concurrency or "
    "caching, several modules changed at once, a public interface, risk to neighbouring code; low = a mechanical or local edit; medium = "
    "between; `complexity_why` says in one sentence what makes it so. "
    "Rules: at most %d stages, in the order they must be done; each stage touches at most %d files in total "
    "(files + new_files); `files` must be paths from the list you are given; `new_files` are files the stage "
    "creates, in a directory that exists; after a stage alone the build, typecheck and tests are green and "
    "nothing that worked before breaks (an API not wired in yet is allowed only if additive and tested); "
    "every stage has its own `check`: ONE command that fails before the stage and passes after it, using only "
    "`php artisan test <TestFile.php>`, `vendor/bin/phpunit <TestFile.php>`, " + NPM_FORMS + ", " + SPEC_FORMS + " (several steps joined by &&), "
    "and only the runners named for this project "
    "below; the check's spec file must be one of the stage's own files or new_files; a stage that adds tests puts them in a NEW spec file "
    "(new_files) - a test file that already exists passes before the stage and proves nothing - unless the stage fixes that existing test "
    "because it fails on the base now: then add \"check_expect\":\"red\" to the stage; only the LAST stage may use the whole task's check (the command the rig names for it), every earlier stage's check runs only that stage's own spec file and can go green after that stage alone; 1-%d steps per stage, each "
    "step one edit or one ServerKit run; never a step that commits, pushes, installs packages, or runs php or "
    "composer in a terminal: the rig does those; cover every file the task names."
) % (MAX_STAGES, MAX_FILES_PER_STAGE, MAX_STEPS)
# rig-prompts-2026-10-04-done-when-names-a-check-the-room-cannot-run (R8): a step is printed verbatim as the
# worker's STEPS, and the hooks refuse these; a library's stage room has no artisan and no run_e2e.
_RIG_ONLY_STEP = re.compile(r"\b(git\s+(commit|push|add|merge|rebase|reset|checkout|stash)|npm\s+(install|ci|i)\b|"
                            r"yarn\s+add|pnpm\s+(add|install)|composer\s+(install|require|update)|php\s+artisan)\b",
                            re.I)
CHECK_RUNNERS = {
    "lib": (NPM_FORMS + ", " + SPEC_FORMS + "; for a PHP package (composer.json + phpunit.xml) `vendor/bin/phpunit <TestFile.php>`"),
    "app": ("`php artisan test <TestFile.php>`, `vendor/bin/phpunit <TestFile.php>`, " + NPM_FORMS + ", " + SPEC_FORMS),
}


def check_runners(project):
    """The check commands a stage room of `project` can have run for it (R8)."""
    return CHECK_RUNNERS["lib" if _plan.is_library(project) else "app"]


def build_messages(task, project, ctx, max_chars=24000):
    """(system, user) for the planning completion, from `ctx` (`gather_context`): the task text, why it is
    planned, the project map, optional `extra` (a scout's grep hits) and `outlines` (path -> (lines, head))."""
    parts = ["TASK FILE %s (project %s):\n%s" % (task, project, str(ctx["text"])[:9000]),
             "CHECK RUNNERS FOR %s: %s" % (project, check_runners(project))]
    if ctx.get("reasons"):
        parts.append("WHY IT IS SPLIT: " + "; ".join(ctx["reasons"]))
    if ctx.get("project_map"):
        parts.append("PROJECT MAP:\n" + str(ctx["project_map"])[:3000])
    if ctx.get("extra"):
        parts.append("MORE CONTEXT:\n" + str(ctx["extra"])[:4000])
    if ctx.get("listing"):
        parts.append("FILES THAT EXIST (git ls-files of the directories the task names; `files` must be from here, a new file goes in `new_files`):\n" + "\n".join(
            "%s/: %s" % (folder, ", ".join(names)) for folder, names in sorted(ctx["listing"].items()))[:3500])
    room = max_chars - sum(len(p) for p in parts)
    for path, (lines, head) in sorted((ctx.get("outlines") or {}).items()):
        block = "FILE %s (%s lines), first lines:\n%s" % (path, lines, head)
        if room - len(block) < 0:
            parts.append("FILE %s (%s lines)" % (path, lines))
            continue
        room -= len(block)
        parts.append(block)
    return SYSTEM, "\n\n".join(parts)


def _left_open(body, start):
    """True when the JSON that begins at `body[start]` is still open at the end of the text (an unclosed string,
    object or list): the mark of an answer the token limit cut off, not of a syntax slip in the middle."""
    depth, quoted, escaped = 0, False, False
    for char in body[start:]:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
    return quoted or depth > 0


def _plan_candidates(body):
    """Every `{...}` that parses as JSON in `body`, scanning left to right with the real decoder: a fence, prose before
    or after the object, and braces inside that prose cannot confuse it (the first balanced object that decodes is
    taken; its nested objects are skipped). Returns `(objects, first_error, cut_off)`; `cut_off` is True when the first
    `{` that did not decode ran into the end of the text (a truncated answer)."""
    decoder, found, first, cut = json.JSONDecoder(), [], "", False
    pos = body.find("{")
    while pos >= 0:
        try:
            obj, stop = decoder.raw_decode(body, pos)
        except ValueError as exc:
            if not first:
                first, cut = str(exc)[:60], _left_open(body, pos)
            pos = body.find("{", pos + 1)
            continue
        found.append(obj)
        pos = body.find("{", stop)
    return found, first, cut


def parse_plan(raw, finish=""):
    """The plan dict out of a model's answer, or `(None, why)`. Tolerated: ```json fences, prose before or after the
    object, braces in that prose. `finish` is the gateway's finish_reason: `length` means the model ran out of tokens,
    which is worded as such (the repair then asks for a shorter plan, not the same one again)."""
    body = str(raw or "").strip()
    if "{" not in body:
        return None, ("the answer was cut off before the JSON ended (the token limit)" if finish == "length"
                      else "the answer holds no JSON object")
    found, error, cut = _plan_candidates(body)
    for obj in found:
        if isinstance(obj, dict) and isinstance(obj.get("stages"), list):
            return obj, ""
    if finish == "length" or cut:
        return None, "the answer was cut off before the JSON ended (the token limit)"
    if error:
        return None, "the answer is not valid JSON (%s)" % error
    return None, "the JSON has no `stages` list"


SCHEMA = ('{"stages":[{"slug":"kebab-case-name","title":"short","files":["existing/path.ext"],'
          '"new_files":["path/of/a/new/file.ext"],"check":"one command","acceptance":"one checkable sentence",'
          '"steps":["short imperative step"],"complexity":"low|medium|high","complexity_why":"one short sentence"}]}')


def repair_prompt(user, why):
    """The short second ask after an unreadable answer: what was wrong, the schema, JSON only. A cut-off answer is asked
    to be smaller, otherwise the same length would be cut off again."""
    shorter = (" Keep it short: at most 3 steps per stage, no explanations." if "cut off" in why else "")
    return (user + "\n\nYOUR PREVIOUS ANSWER COULD NOT BE READ: " + why + ". Answer with JSON only - no prose, no "
            "markdown fence, nothing before `{` or after the final `}` - exactly this schema: " + SCHEMA + "." + shorter)


def budget_after_cuts(cuts):
    """The output budget of the next ask when `cuts` earlier answers were cut off by the token limit: `MAX_TOKENS`, times `CUT_GROWTH` per cut, never above
    `MAX_TOKENS_CEIL`. The same ask with the same budget is cut the same way (a reasoning model spends the whole budget thinking); a shorter prompt does not change that."""
    return min(MAX_TOKENS_CEIL, MAX_TOKENS * CUT_GROWTH ** max(0, int(cuts)))


def _ask(complete, system, user, max_tokens):
    """`complete(system, user)`, with `max_tokens=` when the budget was raised and the completion takes one (the dispatcher's do; a plain two-argument one is called as it is)."""
    if max_tokens > MAX_TOKENS:
        try:
            params = inspect.signature(complete).parameters
        except (TypeError, ValueError):
            params = {}
        if "max_tokens" in params or any(p.kind == p.VAR_KEYWORD for p in params.values()):
            return complete(system, user, max_tokens=max_tokens)
    return complete(system, user)


def attempts_sentence(history):
    """`no usable plan after 3 attempts (1: ...; 2: ...)` - what a person reads in `blocked_on`."""
    return "no usable plan after %d attempts (%s)" % (len(history), "; ".join(
        "%d: %s" % (n, why) for n, why in history))


def is_parse_park(blocked, form=False):
    """True for the `blocked_on` the OLD splitter wrote when one unreadable answer was enough to park a task: the
    machine reason `wants a split by a person: the answer ...`. Those were the model's formatting, not a task that
    needs a person; `unpark` lifts them so the (now repairing) splitter asks again. `form` (`lifecycle.who_fixes`): every mark of
    the splitter's own (`PERSON_MARK`: the rules refused the plan's form, or no lane gave a readable one) - never a person's question."""
    said = str(blocked or "")
    return said.startswith(PERSON_MARK) if form else said.startswith(PERSON_MARK + ": the answer ")


def unpark(root, task, scratch_base, form=False):
    """Remove an old parse-failure mark (with `form`, any mark of the splitter's own: `is_parse_park`) from `docs/TASKS/<task>.md` and commit it.
    Returns `(sha, "")`, or `("", why)` when the file carries another reason (a person's own block is never touched)."""
    path = os.path.join(root, "docs", "TASKS", task + ".md")
    text = _read(path)
    if text is None:
        return "", "no such task file"
    if not is_parse_park(_taskfile.parse(text)[0].get("blocked_on"), form):
        return "", "not blocked by an unreadable split answer"
    new = _taskfile.set_fields(text, {"blocked_on": None})
    if new is None:
        return "", "no front matter"
    return commit_files(root, scratch_base, "unpark-" + task, {"docs/TASKS/%s.md" % task: new},
                        "split: %s asked again - the old mark was %s, not a task for a person" % (
                            task, "the splitter's own refusal of a plan's form" if form else "an unreadable answer"), rig=True)


# ------------------------------------------------------------------------------------------- the rules


def _clean_path(path):
    path = str(path or "").strip()
    return path if _PATH.match(path) and ".." not in path and not path.startswith(("/", "-")) else ""


_TEST_FILE = re.compile(r"\.(?:spec|test)\.[cm]?[jt]sx?$")


def own_check(stage, project):
    """A check this stage alone can turn green, derived from the spec file it names and run alone through the runner's filter:
    `npx playwright test <e2e spec>`, `npx vitest run <unit spec>` or `php artisan test <TestFile.php>` (`vendor/bin/phpunit` for a
    package); "" when the stage names no test file (or none `checkplan` can run)."""
    for path in list(stage.get("new_files") or []) + list(stage.get("files") or []):
        base = os.path.basename(str(path))
        cmd = ""
        if _TEST_FILE.search(base):
            cmd = ("npx playwright test " if "e2e" in str(path).lower() else "npx vitest run ") + path
        elif base.endswith("Test.php"):
            cmd = ("vendor/bin/phpunit " if _plan.is_library(project) else "php artisan test ") + path
        if cmd and _plan.plan_check(cmd)[0]:
            return cmd
    return ""


def derive_spec(source, project, exists, root=""):
    """A spec path for the source file `source`, by the convention the project's own runner collects (`rigcore.common.collected`: its config's
    include globs, else the dominant naming of its existing tests; without `root` the rig's default, a script's `__tests__/<name>.spec.ts|js`
    and a PHP class's `tests/Unit|Feature/<Name>Test.php`). "" when `source` is no such file, or the spec already exists (then it is no new
    file to write)."""
    stem, ext = os.path.splitext(os.path.basename(str(source)))
    if ext not in (".ts", ".tsx", ".vue", ".js", ".jsx", ".mjs", ".php"):
        return ""
    spec = _collected.collected_spec_path(project, source, stem, root)
    return "" if exists(spec) else spec


def _renamed(text, renames):
    """`text` with every renamed test path (and its bare file name) spelled the new way."""
    for old, new in renames.items():
        text = text.replace(old, new).replace(os.path.basename(old), os.path.basename(new))
    return text


def _writes(path):
    return "Write %s: the test this stage's check runs; it must fail before the change and pass after it." % path


def _is_test(path):
    return bool(_TEST_FILE.search(os.path.basename(path)) or str(path).endswith("Test.php"))


MAX_EARLIER_SPECS = 3             # at most this many earlier stages' tests join a later stage's FILES


def earlier_specs(stage, before):
    """The tests of EARLIER stages that a later `stage` may have to bring up to date: those that sit on a source file the stage changes too.

    rig-split-2026-10-21 (pie-js-32): stage 3 changed what stage 2's spec asserted (two expectations of three repaints became two), the spec
    was not in stage 3's FILES, four rooms (~15 h) left it alone per the brief and the full-suite gate refused each. A stage runs after the
    ones before it have merged, so a test they wrote that covers the same source as this stage is the one its change can make stale. The
    stage's own files and tests are never repeated; `before` is the stages before it, nearest last, without the make-the-check stage (its
    test is red on purpose and is not to be changed). Nearest stage first, at most MAX_EARLIER_SPECS."""
    mine = list(stage.get("files") or []) + list(stage.get("new_files") or [])
    sources = {p for p in mine if _is_source(p) and not _is_test(p)}
    out = []
    for earlier in reversed(list(before or [])):
        theirs = list(earlier.get("files") or []) + list(earlier.get("new_files") or [])
        if not sources.intersection(p for p in theirs if _is_source(p) and not _is_test(p)):
            continue
        for path in theirs:
            if _is_test(path) and path not in mine and path not in out and len(out) < MAX_EARLIER_SPECS:
                out.append(path)
    return out


# ------------------------------------------------------------------------ form, not substance: what a rule mends before a person is asked
# Measured 2026-10-27..30 (CT 109 journal, `split result: person`): "steps must be 1-6 short lines" (4 stages of 2 tasks), a check written with a pipe,
# `;` or a redirect, and `grep -q <text> <file>` (no runner) sent tasks to the owner. The plan was right; its FORM was not the rig's.
_NUMBERED = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*])\s+")
STEPS_IN_FULL = "Steps in full (as planned)"


def _trim_step(text, width=MAX_STEP_CHARS):
    """`text` cut at a word boundary to at most `width` characters, saying where the rest is."""
    if len(text) <= width:
        return text
    tail = " ... (see %s)" % STEPS_IN_FULL
    head = text[:width - len(tail)]
    head = head[:head.rfind(" ")] if " " in head else head
    return head.rstrip(" ,;:.") + tail


def _grouped(items, lines):
    """`items` joined into at most `lines` lines, in order, each line the same number of consecutive items (the last one fewer)."""
    per = -(-len(items) // max(1, lines))
    return ["; then ".join(items[i:i + per]) for i in range(0, len(items), per)]


def normal_steps(steps, keep=()):
    """`(short, full)`: the steps as at most MAX_STEPS lines of at most MAX_STEP_CHARS (consecutive steps merged, a long line cut at a word),
    and the steps as the model wrote them (`full`, None when nothing had to change), which the stage file keeps under `STEPS_IN_FULL`: nothing
    the plan said is lost. A file name in `keep` (a new test the check runs) that a cut would hide gets a first line of its own.
    A step list that is not there at all is not invented: `short` is then what was given."""
    raw = steps.splitlines() if isinstance(steps, str) else steps if isinstance(steps, list) else []
    items = [_NUMBERED.sub("", " ".join(str(s).split())) for s in raw]
    items = [s for s in items if s]
    if not items:
        return raw, None
    if len(items) <= MAX_STEPS and all(len(s) <= MAX_STEP_CHARS for s in items):
        return items, None
    short = [_trim_step(s) for s in _grouped(items, MAX_STEPS)]
    lost = [k for k in keep if any(k in s for s in items) and not any(k in s for s in short)]
    if lost:
        short = [_trim_step("Write %s (see %s)." % (", ".join(lost), STEPS_IN_FULL))] + [_trim_step(s) for s in _grouped(items, MAX_STEPS - 1)]
    return short, items


_REDIRECT = re.compile(r"\s+(?:[12]?>&[12]|&>\s*/dev/null|[12]?>\s*/dev/null)(?=\s|$)")
_TRIMMER = re.compile(r"^\s*(?:tail|head|cat)(?:\s+-{1,2}[A-Za-z0-9=-]+(?:\s+\d+)?)*\s*$")
_GREP_FLAGS = re.compile(r"^-[qEFiwx]+$")


def _grep_expectation(seg):
    """`{"file", "pattern", "regex", "case", "negated"}` for one `[!] grep [-qEFiwx] <pattern> <file>` step, or None for anything else."""
    try:
        tokens = shlex.split(seg)
    except ValueError:
        return None
    negated = tokens[:1] == ["!"]
    tokens = tokens[1:] if negated else tokens
    if tokens[:1] != ["grep"]:
        return None
    flags = "".join(t[1:] for t in tokens[1:] if _GREP_FLAGS.match(t))
    rest = [t for t in tokens[1:] if not _GREP_FLAGS.match(t)]
    if len(rest) != 2 or not _clean_path(rest[1]) or not rest[0] or "w" in flags or "x" in flags:
        return None
    pattern = rest[0]
    if "F" not in flags and "E" not in flags and re.search(r"[+?(){}|\\]", pattern):
        return None                         # a basic grep reads these differently from a test's regular expression: not a rule's call
    regex = "F" not in flags and bool(re.search(r"[.*+?^$\[\](){}|\\]", pattern))
    return {"file": rest[1], "pattern": pattern, "regex": regex, "case": "i" not in flags, "negated": negated}


def _expect_words(want):
    verb = ("not " if want["negated"] else "") + ("to match the regular expression /%s/m" % want["pattern"] if want["regex"]
                                                  else "to contain the text `%s`" % want["pattern"])
    return "%s %s%s" % (want["file"], verb, "" if want["case"] else " (ignoring case)")


def runnable_check(stage, project, exists, root="", isdir=None):
    """`stage` with a check written in a form the runner cannot take rewritten into one it can, where the meaning is not in doubt (else
    `stage` as it was): a redirect (`2>&1`, `>/dev/null`) is dropped, an output trimmer piped after a step (`| tail -n 20`, `| head`, `| cat`)
    is dropped, `;` between steps is `&&`, and `grep -q <text> <file>` (also `-E`/`-F`/`-i`, and `! grep`) becomes a NEW spec in the
    project's runner (`collected.collected_spec_path`) that reads the file and expects what the grep asked, with a first step that writes
    it - only where a vitest spec runs and the stage still has room for one more file. Nothing is run."""
    check = " ".join(str(stage.get("check") or "").split())
    if not check or _plan.plan_check(check)[0]:
        return stage
    line = _REDIRECT.sub("", " " + check).strip()
    segs, greps = [], []
    for seg in re.split(r"\s*(?:&&|;)\s*", line):
        if not seg:
            continue
        if "|" in seg and "||" not in seg:
            first, *after = seg.split("|")
            if not all(_TRIMMER.match(part) for part in after):
                return stage
            seg = first.strip()
        want = _grep_expectation(seg)
        if want:
            greps.append(want)
        else:
            segs.append(seg)
    new = list(stage.get("new_files") or [])
    steps = list(stage.get("steps") or []) if isinstance(stage.get("steps"), list) else stage.get("steps")
    if greps:
        files = list(stage.get("files") or [])
        stem = re.sub(r"[^a-z0-9]+", "-", str(stage.get("slug") or "stage").lower()).strip("-")[:40] or "stage"
        near = next((p for p in files + new if _is_source(p) and not _is_test(p)), "")         # the spec sits with the stage's code
        spec = _collected.collected_spec_path(project, near, stem + "-content", root, kind="js")
        known = set(files + new)
        isdir = isdir or (lambda p: bool(root) and os.path.isdir(os.path.join(root, *p.split("/"))))
        if len(files) + len(new) >= MAX_FILES_PER_STAGE or exists(spec) or spec in new or not _anchored(spec, isdir) \
                or not all(exists(w["file"]) or w["file"] in known for w in greps) or not isinstance(steps, list):
            return stage
        run = "npx vitest run " + spec
        if _measure.unmeasurable(run, project, _measure.runner_facts(root) if root else None):
            return stage
        new.append(spec)
        steps = ["Write %s: a test that reads (from the project root) and expects %s - the plan's check, as a test." % (
            spec, "; and ".join(_expect_words(w) for w in greps))] + steps
        segs.append(run)
    rewritten = " && ".join(segs)
    if not segs or not _plan.plan_check(rewritten)[0]:
        return stage
    return dict(stage, check=rewritten, new_files=new, steps=steps)


def _same_check(a, b):
    return bool(str(a or "").strip()) and " ".join(str(a).split()) == " ".join(str(b or "").split())


# the scripts a pure refactor stage is measured by when it has no test of its own: the project's syntax or build check, in this order
STAGE_BUILD_SCRIPTS = ("typecheck", "type-check", "build")


def derive_stage_check(stage, whole_text, project, exists, scripts):
    """The stage with a check of its own, for a stage whose check the plan made the whole task's, by rule and in this order; None when no rule applies (the plan
    is then refused, or the task runs whole: `whole_fallback`).
      1. the stage's own test file (a new one in `new_files`, else one it lists in `files`) run alone - not the file the whole task's check runs;
      2. a stage that CREATES the test the whole task is proved by: that same check with `check_expect: runs` (the command must run and report the test; the
         later stages are measured by it, exactly as a stage 0);
      3. a pure refactor stage (no test file in it): the project's own syntax or build script, `npm run typecheck|type-check|build` (never lint: a lint-only stage is a regression check that proves nothing), as its package.json has it.
    Nothing is run; the validator judges the result as it judges any stage."""
    files, new = list(stage.get("files") or []), list(stage.get("new_files") or [])
    tests = [p for p in new + files if _is_test(p)]
    for path in [p for p in tests if p in new or not exists(p)]:        # a test that already exists is not taken: whether it is red on the base is unmeasured here, and the dispatcher holds a stage whose test is green on the base
        cmd = own_check({"new_files": [path]}, project)
        if cmd and not _same_check(cmd, whole_text):
            return dict(stage, check=cmd)
    for path in [p for p in tests if p in new]:
        if _same_check(own_check({"new_files": [path]}, project), whole_text):
            return dict(stage, check=whole_text, check_expect="runs")
    if not tests and any(_is_source(p) for p in files + new):          # a refactor of source; a docs-only stage has nothing a build would measure
        for script in STAGE_BUILD_SCRIPTS:
            cmd = "npm run %s" % script
            if scripts.get(script) and not _same_check(cmd, whole_text) and _plan.plan_check(cmd)[0] and not _measure.unmeasurable(cmd, project):
                return dict(stage, check=cmd)
    return None


def whole_fallback(problems, text, setting=None):
    """True when the plan's ONLY refusals are "this stage carries the whole task's check" and the task is small enough for one room: its `estimate_h` (the task file's
    own number) is at most `tasks.whole_fallback_max_h`. The task is then dispatched as it is (`run_whole`) instead of waiting for a rig version. An estimate the task
    does not state, or one above the limit, keeps the refusal (with its sentence)."""
    stages = {str(p).split(":", 1)[0] for p in problems if "whole task" in str(p)}
    # the same fault shows in a second sentence of the same stage: the whole task's spec is not one of its own files, or no step of it writes it
    sides = ("not one of the stage's own files", "no step writes", "which does not exist; list it in new_files")
    if not stages or any(str(p).split(":", 1)[0] not in stages or not ("whole task" in str(p) or any(s in str(p) for s in sides)) for p in problems):
        return False
    hours = _taskready.estimate_hours(_taskfile.parse(text)[0].get("estimate_h"))
    if hours is None:
        return False
    return hours <= _whole_fallback_hours(setting)


def _whole_fallback_hours(setting=None):
    if setting is not None:
        return float(setting)
    import rigcore.common.settings as _settings          # at call time, as `taskready.split_above_hours` does
    try:
        return float(_settings.get("tasks.whole_fallback_max_h"))
    except Exception:                                    # noqa: BLE001 - an unreadable store is the default
        return float(_settings.BY_KEY["tasks.whole_fallback_max_h"].default)


def _repair_stage(stage, whole, project, exists, root="", isdir=None, scripts=None, whole_text=""):
    """`stage` with the mechanical faults mended, no model: a test file listed as an existing file that is not there is a new file, and so
    is any other absent file whose directory exists and that a step names (the model meant to create it); `npm run <script> -- <spec>` is
    written as the runner's direct form (`scripts`: the package.json's); a check in a form the runner cannot take is rewritten into one it
    can where its meaning is clear (`runnable_check`); a stage that carries the whole task's check gets the check of its
    own spec (one derived from a source it names when it names no spec: `derive_spec`); every new test file gets a first step that
    writes it; and steps that are too many or too long are merged and cut by rule, the full text kept (`normal_steps`)."""
    isdir = isdir or (lambda p: bool(root) and os.path.isdir(os.path.join(root, *p.split("/"))))
    stage = runnable_check(stage, project, exists, root, isdir)
    files, new = list(stage["files"]), list(stage["new_files"])
    for path in [p for p in files if not exists(p) and (_is_test(p) or (isdir(os.path.dirname(p)) and any(os.path.basename(p) in str(s) for s in stage["steps"])))]:
        files.remove(path)
        new.append(path)
    # a file the plan names where the tree has none, which the tree holds once under another directory (pie-js dark-theme s2: the element's file one directory up,
    # 263 actions burned): the file the tree has, by name - ambiguity is left refused. A refusal the rig can mend is mended, never handed to a person.
    missing = [p for p in files if root and not exists(p) and not _is_test(p)]
    if missing:
        held = _taskready.tracked_files(root)
        renames_files = {}
        for path in missing:
            same = [t for t in held if t.rsplit("/", 1)[-1] == os.path.basename(path)]
            if len(same) == 1 and same[0] not in files + new:
                renames_files[path] = same[0]
        if renames_files:
            files = [renames_files.get(p, p) for p in files]
            stage = dict(stage, steps=[_renamed(str(s), renames_files) for s in stage["steps"]], check=_renamed(str(stage.get("check") or ""), renames_files))
    # the check runs a NEW spec the stage forgot to list (6 parks on 2026-10-27, "the check's test X is not one of the stage's own files"): it is the
    # stage's new file - a spec that already exists on the base stays refused (it proves nothing), and so does one with no room or no directory
    for step in _plan.plan_check(stage.get("check"))[0]:
        spec = str(step["args"].get("spec") or "")
        if spec and _is_test(spec) and spec not in files + new and not exists(spec) and len(files) + len(new) < MAX_FILES_PER_STAGE \
                and _anchored(spec, isdir):
            new.append(spec)
    if scripts:
        stage = dict(stage, check=_plan.direct_check(stage.get("check"), scripts))
    renames = {}
    for path in [p for p in new if root and _is_test(p)]:             # a new test the runner would not collect is named the way it does
        better = _collected.rename_to_collected(project, path, root)
        if better != path and better not in new and not exists(better):
            renames[path] = better
    new = [renames.get(p, p) for p in new]
    if renames:
        stage = dict(stage, steps=[_renamed(str(s), renames) for s in stage["steps"]], check=_renamed(str(stage.get("check") or ""), renames))
    if whole and not own_check(dict(stage, files=files, new_files=new), project):
        source = next((p for p in files if _is_source(p) and not _is_test(p)), "")
        spec = derive_spec(source, project, exists, root) if source else ""
        if spec and spec not in new and len(files) + len(new) < MAX_FILES_PER_STAGE:
            new.append(spec)
    fixed = dict(stage, files=files, new_files=new)
    if whole:
        fixed["check"] = own_check(fixed, project) or stage.get("check")
        if fixed["check"] != stage.get("check") and _measure.existing_on_base(fixed["check"], files, exists):
            # an existing test of a whole task whose check is red on the base (else it would not be split): the stage fixes it. The dispatcher's
            # measurement on the base is the proof (`onbase.dispatch_verdict`: green there holds the stage)
            fixed["check_expect"] = "red"
        if whole_text and _same_check(fixed.get("check"), whole_text):
            fixed = derive_stage_check(fixed, whole_text, project, exists, scripts or {}) or fixed       # still the whole task's check: a rule gives it one of its own
    steps = list(stage["steps"])
    for path in reversed([p for p in new if _is_test(p) and not any(os.path.basename(p) in str(step) for step in steps)]):
        steps.insert(0, _writes(path))
    steps, full = normal_steps(steps, keep=[os.path.basename(p) for p in new if _is_test(p)])
    if full:
        fixed["steps_full"] = list(stage.get("steps_full") or full)
    return dict(fixed, steps=steps)


def _package_scripts(root):
    """The `scripts` of the checkout's package.json ({} when there is none or it cannot be read). Read only: nothing in it is run."""
    try:
        got = json.loads(_read(os.path.join(root, "package.json")) or "")
    except ValueError:
        return {}
    return got["scripts"] if isinstance(got, dict) and isinstance(got.get("scripts"), dict) else {}


def _fix_slugs(stages, flagged):
    """`stages` with the slug of each stage number in `flagged` made valid and unique: kebab case, cut to the length `_SLUG` allows (4-40),
    a counter on a repeat."""
    seen, out = set(), []
    for number, stage in enumerate(stages, 1):
        if isinstance(stage, dict) and number in flagged:
            base = re.sub(r"[^a-z0-9]+", "-", str(stage.get("slug") or "").lower()).strip("-")[:40].strip("-")
            base = base if len(base) >= 4 else "stage-%d" % number
            slug, count = base, 1
            while slug in seen:
                count += 1
                slug = base[:40 - len("-%d" % count)].strip("-") + "-%d" % count
            stage = dict(stage, slug=slug)
        if isinstance(stage, dict):
            seen.add(str(stage.get("slug") or ""))
        out.append(stage)
    return out


def repair_plan(plan, problems, project, exists, root="", isdir=None, whole=""):
    """`plan` with the stages `problems` name mended (the validator's own messages say what is wrong, and these are the ones a rule can fix:
    `_repair_stage`'s - a check that runs a spec no step writes, a spec or another file not yet there that a step writes, `npm run <script>
    -- <spec>`, the whole task's check on an early stage, a check in a form the runner cannot take (`runnable_check`), steps too many or too
    long (`normal_steps`) - and a slug that is too long or repeated, `_fix_slugs`). `isdir` answers for the
    directories a new file may sit in (default: those under `root`); `root` also gives the package.json the npm mend reads."""
    mine = {}
    for problem in problems:
        for number in re.findall(r"^stage (\d+): ", problem):
            mine[int(number)] = mine.get(int(number), False) or "whole task" in problem
    scripts = _package_scripts(root) if root else {}
    stages = []
    for number, stage in enumerate(plan.get("stages") or [], 1):
        if number in mine and isinstance(stage, dict):
            # the same lists in the shape the rules read: a step text in one string is its lines, an absent file list is empty
            stage = dict(stage, **{k: [] for k in ("files", "new_files") if stage.get(k) is None})
            if isinstance(stage.get("steps"), str):
                stage["steps"] = stage["steps"].splitlines()
        if number in mine and isinstance(stage, dict) and all(isinstance(stage.get(k), list) for k in ("files", "new_files", "steps")) \
                and all(isinstance(p, str) for k in ("files", "new_files") for p in stage[k]):
            stage = _repair_stage(stage, mine[number], project, exists, root, isdir, scripts, " ".join(str(whole or "").split()))
        stages.append(stage)
    slugs = {int(n) for p in problems if "bad or repeated slug" in p for n in re.findall(r"^stage (\d+): ", p)}
    return dict(plan, stages=_fix_slugs(stages, slugs) if slugs else stages)


DOOR_TEXT_RULES = ("scratch", "other_repo", "outside_project", "consumer_proof")      # the door's rules about what a stage's text names (the others are asked by their own lines)


def stage_door_findings(project, stage, files, new, exists, root):
    """`taskready.check_ready` of one stage as `render_stage` will write it (its front matter and its steps as the body), read against `exists` - the base the stage
    is cut for - and the checkout `root`: the findings the queue's door would refuse the stage by, minus the ones a stage cannot have (`no_check`: it always has a
    check; `evidence_missing`: it has no evidence; `needs_split`: a warning)."""
    meta = {"project": project, "files": ", ".join(files), "new_files": ", ".join(new) or None, "check": str(stage.get("check") or ""),
            "check_expect": stage.get("check_expect") or None, "acceptance": str(stage.get("acceptance") or ""), "generated_by": "split"}
    body = "\n".join(str(s) for s in stage["steps"]) if isinstance(stage.get("steps"), list) else ""
    found = _taskready.check_ready(root, meta, body, tree=_taskready.project_tree(root, exists))
    return [item for item in _taskready.refusals(found) if item["code"] not in ("no_check", "evidence_missing")]


def validate_plan(plan, project, named, exists, isdir, max_stages=MAX_STAGES, min_stages=MIN_STAGES, known_specs=(),
                  facts=None, gaps=None, whole="", root=""):
    """The list of problems with `plan` - empty means the rules trust it. Rules, not taste:

    stage count in range; per stage a unique kebab slug, 1..3 files in total, every `files` entry exists and every
    `new_files` entry does not exist yet and sits at most two directories below one that does; a `check` that
    `measure.unmeasurable` accepts for the project (`facts`: its checkout's runners) and whose spec file is one of the stage's own files; 1..MAX_STEPS
    short steps; an acceptance. `named` is kept for callers; a named file left out is reported by `uncovered`.
    `known_specs`: spec files a stage-0 ("make the check") stage creates - a later stage may be measured by them.
    `whole`: the whole task's check; a stage other than the last that carries it is refused (it cannot go green on its own).
    """
    problems = []
    # a phpunit check names a class (`--filter PosterGenTest`), a vitest one a path: both are the stage-0 test
    known_stems = set()
    for known in known_specs:
        leaf = os.path.basename(known)
        known_stems.update((leaf, os.path.splitext(leaf)[0]))
    stages = plan.get("stages") if isinstance(plan, dict) else None
    if not isinstance(stages, list) or not stages:
        return ["no stages"]
    if len(stages) < min_stages:
        problems.append("one stage is not a split")
    if len(stages) > max_stages:
        problems.append("%d stages (at most %d)" % (len(stages), max_stages))
    whole = " ".join(str(whole or "").split())
    seen, covered = set(), set()
    for number, stage in enumerate(stages[:max_stages + 1], 1):
        tag = "stage %d" % number
        if not isinstance(stage, dict):
            problems.append("%s is not an object" % tag)
            continue
        slug = str(stage.get("slug") or "")
        if not _SLUG.match(slug) or slug in seen:
            problems.append("%s: bad or repeated slug %r" % (tag, slug[:30]))
        seen.add(slug)
        raw_files, raw_new = stage.get("files") or [], stage.get("new_files") or []
        files = [_clean_path(p) for p in raw_files] if isinstance(raw_files, list) else None
        new = [_clean_path(p) for p in raw_new] if isinstance(raw_new, list) else None
        if files is not None and new is not None:
            # a task file (its own, or its parent's) is never a source file of a stage (`taskfile.is_task_path`): it moves to done/, and the stage that
            # named it could never be queued (owner, 2026-11-20)
            files, new = [p for p in files if not _taskfile.is_task_path(p)], [p for p in new if not _taskfile.is_task_path(p)]
            stage["files"], stage["new_files"] = files, new
        if files is None or new is None or "" in files or "" in new:
            problems.append("%s: files are not a clean list of relative paths" % tag)
            continue
        if not files and not new:
            problems.append("%s names no file" % tag)
        if len(files) + len(new) > MAX_FILES_PER_STAGE:
            problems.append("%s touches %d files (at most %d)" % (tag, len(files) + len(new), MAX_FILES_PER_STAGE))
        check = str(stage.get("check") or "").strip()
        # the queue's own readiness rules (`taskready.check_ready`: paths, collected specs, a check green on the base, scratch, other repos, host paths, a consumer's
        # suite), asked here of the stage as it will be written, so the door never refuses what was cut. One call: the splitter keeps no copy of any rule.
        door = stage_door_findings(project, stage, files, new, exists, root)
        for found in door:
            code, detail = found["code"], found["detail"]
            if code in ("files_missing", "check_not_collected") and detail["path"] in known_specs:
                continue                                       # a spec an earlier stage 0 creates: that stage is judged for it
            if code == "files_missing":
                problems.append("%s: %s does not exist" % (tag, detail["path"]))
            elif code == "check_not_collected" and root:
                problems.append("%s: its check runs a test that is never collected: %s" % (tag, _collected.spec_problem(project, detail["path"], root)))
            elif code in DOOR_TEXT_RULES:
                problems.append("%s: the queue's door would refuse it (%s: %s) - leave it out of the stage" % (tag, code, ", ".join(str(v) for v in detail.values())[:120]))
        for path in new:
            if exists(path):
                problems.append("%s: %s is listed as new but already exists" % (tag, path))
            elif not _anchored(path, isdir):
                problems.append("%s: the directory of new file %s does not exist" % (tag, path))
        covered.update(files)
        covered.update(new)
        # a stage that creates the test the whole task is proved by, with `check_expect: runs`, is a stage 0 of its own: it carries the whole check
        makes_it = str(stage.get("check_expect") or "") == "runs" and bool(set(_measure.specs_of(check, files + new)) & set(new))
        if whole and " ".join(check.split()) == whole and number < len(stages) and not makes_it:
            problems.append("%s: its check is the whole task's check `%s`; only the LAST stage carries it - give this stage a check "
                            "that runs only its own spec file" % (tag, whole[:80]))
        bad = _measure.unmeasurable(check, project, facts)
        if bad:
            problems.append("%s: check is not runnable (%s)" % (tag, bad[1]))
            gap = _measure.gap_of(check, project) if _measure.is_rig_gap(bad[0]) else _measure.npm_gap(check, project) if bad[0] == "no_runner" else None
            if gaps is not None and gap:
                gaps.append(gap)
        else:
            steps, _ = _plan.plan_check(check)
            specs = [s["args"].get("spec") or s["args"].get("filter") for s in steps
                     if s["tool"] in ("run_unit_spec", "run_tests", "run_phpunit", "run_e2e")]
            s_tool = {(s["args"].get("spec") or s["args"].get("filter")): s["tool"] for s in steps}
            for spec in [s for s in specs if s]:
                stem = os.path.basename(spec)
                own = any(os.path.basename(p).startswith(stem) or p.endswith(spec) for p in files + new)
                if spec in known_specs or stem in known_stems:
                    if not own and number < len(stages) and not any("whole task's check" in p and p.startswith(tag) for p in problems):
                        problems.append("%s: its check runs the test of the whole task (%s) - only the LAST stage carries the whole "
                                        "task's check; give this stage a check that runs only its own spec file" % (tag, stem[:60]))
                elif not own:
                    problems.append("%s: the check's test %s is not one of the stage's own files" % (tag, stem[:60]))
                else:
                    problems.extend(_spec_file_problems(tag, spec, files, new, exists, stage.get("steps")))
            # the readiness rule of the queue's door (`taskready.check_on_base`), for the stages the splitter writes past that door
            if str(stage.get("check_expect") or "") not in ("", "red") and not makes_it:
                problems.append("%s: check_expect may only be \"red\" (the stage fixes an existing test that fails on the base)" % tag)
            on_base = [f["detail"]["path"] for f in door if f["code"] == "check_on_base"
                       and f["detail"]["path"] not in known_specs and os.path.basename(f["detail"]["path"]) not in known_stems]
            if on_base:
                problems.append("%s: its check runs %s, which already exists on the base - it passes before the stage and proves nothing; "
                                "put a NEW spec file in new_files and make the check run that" % (tag, ", ".join(on_base)[:120]))
        if not str(stage.get("acceptance") or "").strip() or len(str(stage.get("acceptance"))) > 700:
            problems.append("%s: acceptance is empty or too long" % tag)
        steps_list = stage.get("steps")
        if not isinstance(steps_list, list) or not 1 <= len(steps_list) <= MAX_STEPS \
                or any(not str(s).strip() or len(str(s)) > MAX_STEP_CHARS for s in steps_list):
            problems.append("%s: steps must be 1-%d short lines" % (tag, MAX_STEPS))
        else:
            for n, step in enumerate(steps_list, 1):
                found = _RIG_ONLY_STEP.search(str(step))
                if found:
                    problems.append("%s: step %d says `%s`, which the rig does or the room cannot run"
                                    % (tag, n, found.group(0)))
    return problems


def _spec_file_problems(tag, spec, files, new, exists, steps):
    """The check's own spec file must exist on the base, or be a `new_files` entry that some step writes (names by basename)."""
    stem = os.path.basename(spec)
    problems = []
    for path in [p for p in files + new if os.path.basename(p).startswith(stem) or p.endswith(spec)]:
        if path in new:
            if not any(os.path.basename(path) in str(step) for step in steps if isinstance(steps, list)):
                problems.append("%s: its check runs %s, which no step writes; add a step that writes it (name %s in a step)"
                                % (tag, path, os.path.basename(path)))
        elif not exists(path):
            problems.append("%s: its check runs %s, which does not exist; list it in new_files and add a step that writes it"
                            % (tag, path))
    return problems


def uncovered(plan, named):
    """Source files the task names that no stage touches. Not a refusal: a task often names a file that is already
    fixed (measured on vicus-settings-59: Kernel.php, "fixed under vicus-billing-58"), and the model leaving it out
    is right. The note goes into stage 1 so a person or the room sees it."""
    covered = set()
    for stage in (plan.get("stages") or []) if isinstance(plan, dict) else []:
        if not isinstance(stage, dict):
            continue
        for key in ("files", "new_files"):
            if isinstance(stage.get(key), list):
                covered.update(str(p) for p in stage[key])
    return [p for p in named if p not in covered]


def _anchored(path, isdir, max_new_levels=2):
    """A new file's directory may itself be new (`tests/Feature/Settings/` under an existing `tests/Feature/`), but
    only up to `max_new_levels` levels below a directory that exists - a path that touches nothing real is a guess."""
    parent, missing = os.path.dirname(path), 0
    if not parent:
        return True
    while parent and not isdir(parent):
        parent, missing = os.path.dirname(parent), missing + 1
    return bool(parent) and missing <= max_new_levels


# ------------------------------------------------------------------------------------------- the files


_CUT_MARK = re.compile(r"(?:^|-)s\d+(?=-|$)")


def stage_slug(task, number, slug):
    """The planner's `slug` as the last part of a stage id: kebab case, with an echo of the parent's id taken off - the parent's whole id at its head,
    or a slug that is only the head of that id (the planner answering the parent's id, cut to the slug's length) - and no `s<N>` cut mark left in it,
    so the id holds one cut more than its parent and no more (2026-11-05: 5 of 16 re-cuts wrote `<parent>-s4-<the parent's id>`, read as a deeper cut).
    `stage-<N>` when nothing of its own is left."""
    slug, parent = re.sub(r"[^a-z0-9]+", "-", str(slug or "").lower()).strip("-"), str(task or "")
    if slug == parent or slug.startswith(parent + "-"):
        slug = slug[len(parent):]
    elif parent.startswith(slug):
        slug = ""
    slug = re.sub(r"-{2,}", "-", _CUT_MARK.sub("", slug)).strip("-")
    return slug if len(slug) >= 4 else "stage-%d" % number


def stage_id(task, number, stage):
    """`<task>-s<N>-<slug>`, within `taskfile.TASK_ID_NEW_MAX`: a long id keeps the parent's id and `s<N>` whole when they fit and gives up the slug's
    end for `-<hash>` (2026-11-20: two stage ids grew to 156 and 158 characters, past what the task door takes); a parent too long for that is cut
    short at its end - the stage's `parent:` field, not its name, says whose stage it is."""
    slug = stage_slug(task, number, stage["slug"])
    full = "%s-s%d-%s" % (task, number, slug)
    if len(full) <= _taskfile.TASK_ID_NEW_MAX:
        return full
    base = "%s-s%d-" % (task, number)
    mark = _taskfile.id_hash(full)
    room = _taskfile.TASK_ID_NEW_MAX - len(base) - len(mark) - 1
    if room >= 4:
        return "%s%s-%s" % (base, slug[:room].strip("-"), mark)
    return _taskfile.capped_id(task, "-s%d-%s" % (number, mark))


def recut_stages(tasks_dir, task):
    """`({rel path: text}, next number)` for the re-cut of split parent `task`: its stages still open (`docs/TASKS/<task>-s<N>-*.md`, the files the
    re-cut retires to `rejected/`) and the number its first new stage takes - one past every stage it ever had, open, done or rejected, so no id is
    used twice. Unreadable folders count as empty."""
    own = re.compile(r"^%s-s(\d+)(?:-[^/]*)?\.md$" % re.escape(task))
    numbers, retire = [0], {}
    for sub in ("", "done", "rejected"):
        where = os.path.join(tasks_dir, sub) if sub else tasks_dir
        try:
            names = sorted(os.listdir(where))
        except OSError:
            continue
        for name in names:
            found = own.match(name)
            if not found:
                continue
            numbers.append(int(found.group(1)))
            if not sub:
                body = _read(os.path.join(where, name))
                if body is not None:
                    retire["docs/TASKS/" + name] = body
    return retire, max(numbers) + 1


def recut_note(tasks_dir, task, burned, told="", why=""):
    """What the planner is told when it re-cuts parent `task`: which of its stages are done (they stay merged: the new stages build on them), which are
    retired, and what the burned stage `burned` found (`told`: the burned rooms' findings and branch, `dispatcher.taskstate.ladder_split_extra`). `why`
    replaces "burned its rooms" when the stage is cut again for another reason (its check proved nothing on the base, `lifecycle.who_fixes`)."""
    own = re.compile(r"^%s-s\d+(?:-[^/]*)?\.md$" % re.escape(task))

    def listed(sub):
        try:
            return sorted(n[:-3] for n in os.listdir(os.path.join(tasks_dir, sub) if sub else tasks_dir) if own.match(n))
        except OSError:
            return []
    done, open_ = listed("done"), listed("")
    lines = [("THIS IS A RE-CUT. The task was split into stages before and its stage %s %s." % (burned, why)) if why else
             ("THIS IS A RE-CUT. The task was split into stages before and its stage %s burned its rooms (its own stage of a stage could not be cut "
              "further)." % burned),
             "Already done and merged (do NOT plan them again; the new stages build on what they landed): %s." % (", ".join(done) or "none"),
             "Still open and replaced by your new stages: %s." % (", ".join(open_) or "none"),
             "Cut what is LEFT of the task into new stages, smaller than the one that burned, each with its own check; the LAST stage's check is the "
             "task's own."]
    # the burned rooms' findings (`told`, from `dispatcher.taskstate.ladder_split_extra`) are bounded by their own caps (F3); this is the note's
    # own final bound so the re-cut brief cannot outgrow its budget no matter what a caller passes (the split's one completion is token-bounded).
    # each LINE is collapsed (runs of spaces) but the lines stay lines: the findings are a list, and flattening them into one paragraph loses where one
    # ends and the next begins. Runs of blank lines become one; the whole stays inside the same 2400-character cap.
    kept, blank = [], False
    for raw in str(told or "").splitlines():
        line = " ".join(raw.split())
        if line:
            kept.append(line)
            blank = False
        elif kept and not blank:
            kept.append("")
            blank = True
    told = "\n".join(kept).strip()[:2400].rstrip()
    return "\n".join(lines) + ("\n\n" + told if told else "")


def clean_assumptions(assumptions):
    """A task's `assumptions:` as a list of one-line strings - the scout's defaults for what only a person could
    settle. The worker brief and the panel read them; a person overrides by editing them."""
    return [" ".join(str(a).split()) for a in assumptions or [] if str(a).strip()]


COMPLEXITIES = ("low", "medium", "high")


def clean_complexity(value):
    """`low`, `medium` or `high` from whatever a model or a person wrote, else "" (never a refusal: an unreadable value is no value)."""
    value = str(value or "").strip().lower()
    return value if value in COMPLEXITIES else ""


def clean_why(value, width=240):
    """One short line of `complexity_why`."""
    return " ".join(str(value or "").split())[:width]


def render_stage(task, project, severity, number, stage, previous, reasons, date, note="", assumptions=None, carried=None, earlier=None, lane="", parent=None):
    """One stage file's text, in the shape the hand-made stages use. A stage with `check_expect` (stage 0, "make the
    check") carries it as a front-matter field the gate reads; `assumptions` ride on every stage of the task.
    `carried` = `{"id", "files"}` of the stage-0 stage, given to the LAST stage only: stage 0 is never merged alone
    (docs/research/2026-10-14-role-contracts.md P7 (b)); the room of the last stage is cut from the base, which already holds the stages before
    it, and the approved stage-0 head is merged into it (`review-server carried_base`). So the test file stage 0 wrote is part of this stage's
    diff and is listed among its files, `carried_from:` names the stage, and `depends_on` names the previous stage and stage 0 (its approval).
    `earlier` = the tests of earlier stages on a source this stage changes too (`earlier_specs`): listed among the files, and the body says
    they may be brought up to date, nothing more. `lane` = the lane the stage's first attempt starts on when the size of its work routes it
    there (`rigcore.scout.stage_lane_for`, owner 2026-10-21: a medium stage starts on `strong`); written as `lane:`, which `ladder.first_rung` reads."""
    sid = stage_id(task, number, stage)
    files = list(stage.get("files") or []) + list(stage.get("new_files") or [])
    new = list(stage.get("new_files") or [])           # written as `new_files:`: the queue's readiness check (`taskready.path_findings`) reads a `files:` path the base lacks as an error unless it is declared
    if carried:
        new += [f for f in carried.get("files") or [] if f not in files and f not in new]           # the stage-0 head is merged into this stage's branch: its files are not on the base
        files += [f for f in carried.get("files") or [] if f not in files]
    earlier = [f for f in earlier or [] if f not in files]
    files += earlier
    depends = ", ".join(dict.fromkeys(d for d in (previous, (carried or {}).get("id")) if d))
    tax = _taxonomy.stage_fields(parent or {}, stage)                       # the shared vocabulary: a stage of a change task is a change that writes
    # `steps:` as a YAML list is what worker_brief() prints under STEPS: - the brief IS the plan, not "figure it out"
    fields = [("id", sid), ("project", project), ("source", "analysis"), ("severity", severity),
              ("depends_on", depends or None), ("carried_from", (carried or {}).get("id") or None), ("parent", task), ("files", ", ".join(files)), ("new_files", ", ".join(new) or None),
              ("lane", lane or None), ("complexity", clean_complexity(stage.get("complexity")) or None),
              ("complexity_why", (clean_why(stage.get("complexity_why")) if clean_complexity(stage.get("complexity")) else "") or None),
              ("kind", tax["kind"]), ("writes", "true" if tax["writes"] else "false"), ("difficulty", tax["difficulty"]),
              ("check", stage["check"].strip()), ("check_expect", stage.get("check_expect") or None),
              ("check_result", stage.get("check_result") or None),
              ("acceptance", str(stage["acceptance"]).strip()), ("assumptions", clean_assumptions(assumptions)),
              ("steps", [str(s).strip() for s in stage["steps"]]), ("generated_by", "split"), ("proposed_on", date)]
    body =["# %s stage %d - %s" % (task, number, str(stage.get("title") or stage["slug"]).strip()), "",
            "Split from %s by rig-autodispatch on %s (%s). The check above is the definition of done; touch only "
            "the files listed." % (task, date, "; ".join(reasons) or "large scope"), "", "## Steps"]
    body += ["%d. %s" % (i, str(s).strip()) for i, s in enumerate(stage["steps"], 1)]
    if stage.get("steps_full"):                  # the plan's own steps, which `normal_steps` merged or cut into the short lines above
        body += ["", "## %s" % STEPS_IN_FULL, ""] + ["%d. %s" % (i, str(s).strip()) for i, s in enumerate(stage["steps_full"], 1)]
    if carried:
        body += ["", "The approved branch of %s is merged into this stage's branch: its test is red on purpose, it is not merged alone and reaches the base "
                     "together with this stage. Make it green; do not change what it asserts." % carried["id"]]
    if earlier:
        body += ["", "Earlier stages' tests on the same source are in FILES (%s). They are merged and green on the base. If this stage's change "
                     "makes one of their expectations stale, update that expectation (and the comment that describes it) and nothing else in "
                     "the file; run those tests (not the whole suite) before `done`. A failing test that is in no stage's files is not yours." % ", ".join(earlier)]
    if note:
        body += ["", note]
    return _taskfile.render_task(fields, "\n".join(body) + "\n")


CLOSED_MEASURED = ("the acceptance already holds on the base", "already measures as its acceptance says")
# `lifecycle.who_fixes`: a file the rig wrote (a stage, an improvement) whose check is green on the base before any work is done - never the owner's card
CLOSED_GREEN = ("its check is green on the base before any work, and the rig wrote this task file", "is green on the base and the rig wrote it")


def close_measured(root, scratch_base, task, text, line, date, said=CLOSED_MEASURED):
    """(sha, why): the task file of `task` moved to `docs/TASKS/done/` with the measured `line` as its outcome - a task the base already
    satisfies is closed, not dispatched: a measurement task whose acceptance holds (`rigcore.onbase`, `CLOSED_MEASURED`), or a file the rig wrote
    whose check is green there (`CLOSED_GREEN`). `said` is (the outcome's reason, the commit's)."""
    body = (text.rstrip("\n") + "\n\n## Outcome (rig, %s)\n\nClosed without a room: %s. "
            "Measured: %s\n" % (date, said[0], line))
    return commit_files(root, scratch_base, "close-" + task,
                        {"docs/TASKS/%s.md" % task: None, "docs/TASKS/done/%s.md" % task: body},
                        "close: %s %s (rig-autodispatch)" % (task, said[1]))


def close_nothing_left(root, scratch_base, task, text, outcome):
    """(sha, why): the task file of an improvement task moved to `docs/TASKS/done/` with `outcome` (`improvements.outcome_section`: the items its room found already
    applied or not applicable) - ONE commit; the room left none, and the task has nothing left to do."""
    body = text.rstrip("\n") + "\n\n" + outcome
    return commit_files(root, scratch_base, "close-" + task, {"docs/TASKS/%s.md" % task: None, "docs/TASKS/done/%s.md" % task: body},
                        "close: %s has nothing left to do, its room found every item in place (rig)" % task)


def blocked_line(kind, ids, reason, date):
    if kind == "split":
        return "%s %s (rig-autodispatch %s)" % (SPLIT_INTO, ", ".join(ids), date)
    return "%s: %s (rig-autodispatch %s)" % (PERSON_MARK, reason, date)


def mark_parent(text, line):
    """`text` with `blocked_on: <line>` added to its front matter - or None when it already has one (a person's
    own block is never overwritten; this rig's earlier `wants a split by a person` is) or the file has no front matter."""
    if owner_runs_whole(text):                          # the owner ruled: run whole - no mark of ours overrules it
        return None
    said = str(_taskfile.parse(text)[0].get("blocked_on") or "")
    if said and not said.startswith(PERSON_MARK):        # this rig's own earlier mark may be written over; nobody else's is
        return None
    return _taskfile.set_fields(text, {"blocked_on": line})


RUN_WHOLE = _taskfile.RUN_WHOLE
owner_runs_whole = _taskfile.owner_runs_whole
says_split = _taskfile.says_split


# ------------------------------------------------------------------------------------------- git


def _git(root, *args, timeout=60, ident=False):
    cmd = ["git", "-c", "safe.directory=" + root]
    if ident:                                               # True: the dispatcher's own name; a (name, email) pair: that author
        name, email = ident if isinstance(ident, tuple) else ("rig-autodispatch", "rig-autodispatch@rig")
        cmd += ["-c", "user.name=" + name, "-c", "user.email=" + email]
    out = subprocess.run(cmd + ["-C", root] + list(args), capture_output=True, text=True, timeout=timeout)
    return out.returncode, (out.stdout or "") + (out.stderr or "")


def working_branch(root):
    """The branch the project's own checkout stands on when it is the project's base (`basebranch.working_base`, the one rule); "" on a room's
    branch, a detached head or any other branch."""
    code, head = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    head = head.strip() if code == 0 else ""
    if not head or head.startswith(_basebranch.ROOM_BRANCH_PREFIXES):
        return ""
    return head if _basebranch.working_base(_basebranch.subprocess_runner(root)) == head else ""


def _note_rig_writes(root, files):
    """Register the brief hashes a rig write of task files is about to produce (`editsig.note_rig_write`), before it lands. Best effort: a hash
    that was not registered reads as an owner edit, which the caps bound (design 11)."""
    project = _ledger.project_of(root)
    for rel, body in files.items():
        found = re.fullmatch(r"docs/TASKS/([^/]+)[.]md", rel)
        if not found or body is None:
            continue
        try:
            _editsig.note_rig_write(_config.SNAP_DIR, project, found.group(1), _read(os.path.join(root, *rel.split("/"))), body)
        except (OSError, ValueError, TimeoutError):
            pass


# one rig write into a checkout at a time: the tree lease (`rigcore.common.treelease`), see commit_files
ADVANCE_WAIT_S = 300
RIG_IDENT = ("rig-autodispatch", "rig-autodispatch@rig")       # the author of a commit no person asked for


def commit_object(root, head, files, message, author, key="commit"):
    """`(sha, why)`: a commit of `files` ({rel path: text or bytes; None removes it}) on top of `head`, made with a scratch index and git's object
    plumbing - nothing is checked out and no ref moves (the caller lands it). Measured 2026-11-02 on CT 109 over the NFS projects share: the scratch
    worktree this replaces took 88 s to check out kontrl's 1878 files and 22 s to remove them (pie-js 28 + 16 s), while the commit itself took 1 s, so
    every panel edit of a kontrl task took about two minutes. A blob is hashed with its path (`--path`: the project's clean filters and line endings,
    as `git add`), a file keeps its mode, a new one is 100644. No commit hook runs: none of the projects defines one (yorkie hooks with no
    `gitHooks` in package.json), and a task file is never a project's code."""
    scratch = tempfile.mkdtemp(prefix="rig-%s-" % (re.sub(r"[^A-Za-z0-9_.-]", "_", key)[:60] or "commit"))
    env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
    fail = lambda step, err: ("", "%s failed: %s" % (step, str(err).strip()[:160]))          # noqa: E731
    try:
        code, _out, err = _taskstore.git(root, "read-tree", head, env=env)
        if code != 0:
            return fail("read-tree", err)
        code, out, _err = _taskstore.git(root, "ls-files", "-s", "-z", "--", *files.keys(), env=env)
        modes = {row.split("\t", 1)[1]: row.split(" ", 1)[0] for row in out.decode("utf-8", "replace").split("\0") if "\t" in row} if code == 0 else {}
        rows = []
        for rel, body in files.items():
            if body is None:                       # a file the commit removes (a task closed by moving it to done/)
                rows.append("0 %s\t%s\n" % (_taskstore.ZERO, rel))
                continue
            code, out, err = _taskstore.git(root, "hash-object", "-w", "--stdin", "--path", rel, data=body if isinstance(body, bytes) else str(body).encode("utf-8"))
            if code != 0:
                return fail("hash-object", err)
            rows.append("%s %s\t%s\n" % (modes.get(rel, "100644"), out.decode("ascii", "replace").strip(), rel))
        code, _out, err = _taskstore.git(root, "update-index", "--index-info", data="".join(rows).encode("utf-8"), env=env)
        if code != 0:
            return fail("update-index", err)
        code, out, err = _taskstore.git(root, "write-tree", env=env)
        if code != 0:
            return fail("write-tree", err)
        tree = out.decode("ascii", "replace").strip()
        if tree == _taskstore.git(root, "rev-parse", head + "^{tree}")[1].decode("ascii", "replace").strip():
            return "", "git commit failed: nothing to commit, the files are as the branch has them"
        text = str(message)
        return _taskstore.make_commit(root, tree, [head], text if text.endswith("\n") else text + "\n", tuple(author)[:2])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def commit_files(root, scratch_base, key, files, message, rig=False, author=None):
    """Write `files` ({rel path: text; None removes the file}) into the project's working branch as ONE commit, built beside the checkout
    (`commit_object`: a scratch index, no checkout) and landed by `merge --ff-only` - the owner's checkout is never written by hand. Returns (sha, "")
    or ("", why). `author` is a (name, email) pair for a commit that is a person's (the panel's `owner`); none: the dispatcher's own name.
    `scratch_base` names nothing on disk any more (kept for the callers); `key` names the scratch index's folder.

    `rig` is the CALLER's word that this write is the rig's (the scout, the splitter): the brief hash it produces is registered
    (`editsig.note_rig_write`), so only a hash nobody registered reads as an owner edit. This function is shared with the owner's panel edit,
    which never passes it.

    Refuses when the checkout is not on its working branch or when a file it would change has uncommitted edits.
    """
    # One writer at a time per checkout (2026-10-25: five panel splits at once, three in pie-js - two `merge --ff-only` raced, HEAD took one
    # commit and the index the other's tree, and every later write refused the "uncommitted edits"). flock: the writers share one host.
    if not os.path.isdir(os.path.join(root, ".git")):
        return "", "not a git checkout"
    # The tree lease (`rigcore.common.treelease`) is the one lock: it excludes the other rig writers (they wait, up to ADVANCE_WAIT_S) and a project sync
    # (never waited for: the answer says how long, and the caller - a panel write: 409; the dispatcher: its next pass - tries again).
    try:
        with _treelease.held(root, wait=ADVANCE_WAIT_S):
            return _commit_files_unlocked(root, scratch_base, key, files, message, rig, author)
    except _treelease.TreeBusy as busy:
        return "", str(busy)
    except OSError as e:
        return "", "the tree lease cannot be taken: %s" % str(e)[:120]


def _commit_files_unlocked(root, scratch_base, key, files, message, rig, author):
    branch = working_branch(root)
    if not branch:
        return "", "the checkout is not on the project's working branch"
    for rel in files:
        code, dirty = _git(root, "status", "--porcelain", "--", rel)
        dirty = "\n".join(row for row in dirty.splitlines() if not row.startswith("warning:"))     # a directory not made yet
        if code == 0 and dirty.strip() and not dirty.startswith("??"):
            return "", "%s has uncommitted edits" % rel
        if code == 0 and dirty.startswith("??"):
            return "", "%s already exists untracked" % rel
    if rig:
        _note_rig_writes(root, files)
    code, head = _git(root, "rev-parse", "HEAD")
    if code != 0:
        return "", "could not read HEAD"
    sha, why = commit_object(root, head.strip(), files, message, author or RIG_IDENT, key)
    if not sha:
        return "", why
    _clear_stale_index_lock(root)
    # The advance writes these files into the owner's checkout: the ledger says the rig did it, so a leftover of a
    # refused advance reads as the rig's own (rigcore.merge.dirt), not as somebody's edit.
    _ledger.record_writes(_ledger.project_of(root), list(files), _ledger.KIND_TOOL, note="split commit")
    code, out = _git(root, "merge", "--ff-only", sha, timeout=120, ident=True)
    if code != 0:
        undone = _taskstore.undo_failed_advance(root, head.strip(), files)
        # The last line is git's reason; the first is only "Updating a..b", which is all the log showed for six days.
        return "", "advance refused: %s%s" % ((out.strip().splitlines() or [""])[-1][:200], ("; put back: %s" % ", ".join(undone)) if undone else "")
    return sha, ""


STALE_INDEX_LOCK_S = 1800      # no git operation on a checkout holds its index this long; a lock this old is a dead one's


def _clear_stale_index_lock(root):
    """Remove `.git/index.lock` once it is older than STALE_INDEX_LOCK_S. kontrl's split failed every 6 h from
    2026-10-04 to 10-11 on an empty lock a killed git left behind (the checkout is shared over NFS by several hosts,
    so no process list can prove it dead - its age can)."""
    lock = os.path.join(root, ".git", "index.lock")
    try:
        if time.time() - os.stat(lock).st_mtime > STALE_INDEX_LOCK_S:
            os.remove(lock)
    except OSError:
        pass


# ------------------------------------------------------------------------------------------- the model


class Answer(str):
    """A completion's text that also knows why the model stopped (`finish`: `length` = cut off by the token limit)."""
    finish = ""


def read_key(path, name="LITELLM_KEY"):
    """The gateway key out of an env-style file. Returned, never printed or logged."""
    try:
        for line in io.open(path, encoding="utf-8", errors="replace"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def gateway_complete(url, key, system, user, task="", lane=LANE, max_tokens=MAX_TOKENS, timeout=600, attempts=3,
                     caller="rig-autodispatch-split", reasoning_ok=True, deadline=None):
    """ONE chat completion on `lane` through the gateway. Raises on any failure (the caller decides what that
    means); the key goes only into the Authorization header.

    The default `timeout` is the whole walk of the lane `lead` (a 300 s link, then a fallback), not one link.
    When `lane` is the presiding lane and the gateway has none (400/404) or its gate refuses this key (403), the
    one call is made again on `FALLBACK_LANE`: a split must not stop because the lane is not installed yet.
    `caller` names this call in the gateway's spend log - the panel groups the lead lane's spend by it.
    `reasoning_ok`: a model that answers with an empty `content` and only `reasoning_content` is taken for the JSON in its reasoning text (the splitter's and the
    scout's answers are JSON, which that text may hold); a caller that wants prose (the plan, `rigcore.roomplan`) passes False and gets an error instead of a
    thought process.
    `deadline` (a `time.time()` value, or None): the wall time the whole call - every attempt and the fallback lane - must end by. An attempt's `timeout` is
    cut to what is left, none starts with under `MIN_ATTEMPT_S` left, and `TimeoutError` is raised when the time is spent (the dispatcher's tick has one
    budget under its unit's timeout: `rigcore.dispatcher.scouting`).
    """
    if not url or not key:
        raise RuntimeError("no gateway url/key configured")
    meta = _spendmeta.spend_metadata(caller, task=task)[_spendmeta.SPEND_HEADER]
    try:
        return _complete_once(url, key, system, user, lane, max_tokens, timeout, attempts, meta, reasoning_ok, deadline)
    except urllib.error.HTTPError as exc:
        if lane == LANE and lane != FALLBACK_LANE and exc.code in (400, 403, 404):
            return _complete_once(url, key, system, user, FALLBACK_LANE, max_tokens, timeout, attempts, meta, reasoning_ok, deadline)
        raise


MIN_ATTEMPT_S = 20          # under this many seconds left of a `deadline` no attempt starts: a lane cannot answer in less
LINKS_IN_WAIT = 2           # an attempt asks the gateway to give each link of the lane at most 1/LINKS_IN_WAIT of the attempt's own wait
MIN_LINK_S = 60             # ... but never less than this: a strong model's plan takes a minute (kimi-k3.1-pro, 59-95 s on a 20k-character split prompt)


def link_timeout(wait):
    """The per-link timeout an attempt that waits `wait` seconds sends the gateway (the request's `timeout`, which the router puts above the row's own
    and the chain's clock still caps). Measured 2026-10-28..31 (CT 109 journal, spend log): 11 of 16 `lead lane did not answer: timed out` splits had
    one link that hung for its row's whole 300 s timeout (step-5-preview, glm-5.3-flash, gemini-3.8-flash) while the split waited 300 s: the gateway
    moved to the next link just as the splitter hung up, and that link's answer was produced and thrown away. With LINKS_IN_WAIT links in the wait a
    hung link leaves time for the next one."""
    return int(max(min(MIN_LINK_S, wait), wait // LINKS_IN_WAIT))


def _complete_once(url, key, system, user, lane, max_tokens, timeout, attempts, meta, reasoning_ok=True, deadline=None):
    # No `temperature`: a model that allows only its own refuses the call (2026-10-26..31: the head of `lead`, kimi-k3.1-pro, answered every split,
    # scout and lead review with HTTP 400 "invalid temperature: only 1 is allowed for this model", so every one fell to the free fallbacks).
    request_body = {"model": lane, "max_tokens": max_tokens,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    # The strong lane is a reasoning model: measured 2026-10-04, it sometimes finishes with `stop`, an empty `content`
    # and only `reasoning_content`. One more try, then the reasoning text if it holds the JSON, then a clear error. An empty answer the
    # token limit cut (`length`: the reasoning spent all of `max_tokens`, 60-250 s a time, measured 2026-10-28) is not asked again here:
    # the same ask is cut the same way, so the caller gets it as a cut-off answer and asks shorter (or another lane).
    last = ""
    for _attempt in range(attempts):
        wait = timeout
        if deadline is not None:
            wait = min(timeout, int(deadline - time.time()))
            if wait < MIN_ATTEMPT_S:
                raise TimeoutError("%s: the call's deadline is spent" % lane)
        body = json.dumps(dict(request_body, timeout=link_timeout(wait))).encode("utf-8")
        request = urllib.request.Request(
            url.rstrip("/") + "/v1/chat/completions", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                     _spendmeta.SPEND_HEADER: meta})
        try:
            with urllib.request.urlopen(request, timeout=wait) as answer:
                data = json.loads(answer.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # 408/429/5xx from a loaded reasoning lane is "try again", not "the lane is gone" (measured 2026-10-04:
            # HTTP 408 twice in a row on `strong`, then an answer)
            if exc.code in (408, 429, 500, 502, 503, 504) and _attempt + 1 < attempts:
                last = ""
                continue
            raise
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        content = str(message.get("content") or "").strip()
        finish = str(choice.get("finish_reason") or "")
        if content:
            out = Answer(content)
            out.finish = finish
            return out
        last = str(message.get("reasoning_content") or "")
        if finish == "length":
            out = Answer(last if reasoning_ok and "{" in last and "}" in last else "")
            out.finish = finish
            return out
    if reasoning_ok and "{" in last and "}" in last:
        return last
    raise RuntimeError("%s answered with nothing (%d tries)" % (lane, attempts))


# ------------------------------------------------------------------------------------------- the whole thing


def _read(path, limit=200000):
    try:
        with io.open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return None


def outlines_for(root, files, head_lines=60):
    out = {}
    for path in files[:12]:
        text = _read(os.path.join(root, *path.split("/")), 400000)
        if text is None:
            continue
        lines = text.splitlines()
        out[path] = (len(lines), "\n".join(lines[:head_lines])[:2500])
    return out


def listing_for(root, text, files, per_dir=40, total=160):
    """`git ls-files` of the directories the task names, as `{directory: [file names]}`: those of its named files, a `dir/` the text writes, and the
    testDir of each Playwright config (where an e2e spec must sit). The planner picks `files` from this list instead of inventing a path
    (measured 2026-10-31: stages named a directory file and an editor file inside it that were absent; a spec under a `test/e2e` the runner never reads)."""
    if not root or not os.path.isdir(root):
        return {}
    dirs = [os.path.dirname(p) for p in files if os.path.dirname(p)]
    dirs += [m.group(1).strip("/") for m in re.finditer(r"(?<![\w./-])((?:[\w@.-]+/)+)(?![\w.-])", str(text or ""))]
    dirs += [folder for _cfg, folder in _collected.playwright_dirs(root) if folder]
    wanted = list(dict.fromkeys(d for d in dirs if d and _PATH.match(d) and ".." not in d))
    if not wanted:
        return {}
    by_dir = {}
    for path in _taskready.tracked_files(root):
        folder, _, name = path.rpartition("/")
        if folder in wanted:
            by_dir.setdefault(folder, []).append(name)
    out, left = {}, total
    for folder in wanted:
        names = sorted(by_dir.get(folder) or [])[:min(per_dir, left)]
        if names:
            out[folder] = names
            left -= len(names)
    return out


def gather_context(root, text, files, reasons=None, extra=""):
    """The planner's whole input, gathered by a script - the planner is ONE completion, not an agent. A scout
    passes `extra` (grep hits, the check command it found); the splitter passes nothing more."""
    return {"text": str(text), "reasons": list(reasons or []), "extra": str(extra or ""),
            "project_map": _read(os.path.join(root, "PROJECT-MAP.md"), 6000) or "",
            "outlines": outlines_for(root, files), "listing": listing_for(root, text, files)}


def plan_record(res, role="split"):
    """The plan as data - what the split writes and a later scout writes too (same shape, `role` tells them apart).
    JSON-serialisable; `save_plan_record` puts it next to the panel's own state."""
    plan = res.get("plan") if isinstance(res.get("plan"), dict) else {}
    stages = []
    for number, stage in enumerate(plan.get("stages") or [], 1):
        if isinstance(stage, dict) and res.get("status") == "split" and number <= len(res.get("stages") or []):
            stages.append({"id": res["stages"][number - 1], "files": list(stage.get("files") or []),
                           "new_files": list(stage.get("new_files") or []), "check": stage.get("check"),
                           "steps": list(stage.get("steps") or []), "acceptance": stage.get("acceptance"),
                           "complexity": clean_complexity(stage.get("complexity"))})
    record = {"v": 1, "role": res.get("role") or role, "task": res.get("task"), "project": res.get("project"), "lane": LANE,
              "status": res.get("status"), "why": res.get("why") or "", "reasons": list(res.get("reasons") or []),
              "named_files": list(res.get("named") or []), "left_out": list(res.get("warnings") or []),
              "attempts": res.get("attempts", 0), "stages": stages, "at": time.time()}
    if stages and _owner_setting(PARTITION_SETTING):
        # the shadow partition rule (owner, 2026-11-20): logged with the plan, gates nothing
        planned = [s for s in plan.get("stages") or [] if isinstance(s, dict)]
        record["partition"] = partition_stats([dict(s, check_expect=planned[n].get("check_expect")) if n < len(planned) else s
                                               for n, s in enumerate(stages)])
    return record


def save_plan_record(directory, record):
    """`<directory>/<task>.plan.json`, written atomically. Returns the path, or "" when it could not be written
    (a record is evidence, never a reason to stop a dispatch)."""
    try:
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", str(record.get("task") or "task"))
        path = os.path.join(directory, name + ".plan.json")
        _fs.write_json(path, record, ensure_ascii=False, indent=1, sort_keys=True)
        return path
    except OSError:
        return ""


# What a person must decide when a refusal is left after every mend: the first rule a problem matches names it (one line per kind of question).
_DECISIONS = (
    (("does not exist", "listed as new but already exists", "directory of new file"),
     "which existing files each stage changes and which it creates"),
    (("check is not runnable",), "a check the rig can run for each stage (one spec through vitest or playwright, a phpunit test, or an allowed npm script)"),
    (("never collected",), "where each stage's test goes so that the project's runner collects it"),
    (("not one of the stage's own files", "whole task", "already exists on the base", "no step writes", "check_expect"),
     "which new test proves each stage on its own"),
    (("touches", "stages (at most"), "how to cut the work into stages of at most %d files" % MAX_FILES_PER_STAGE),
    (("steps must be",), "what each stage's steps are"),
    (("which the rig does",), "the stages' steps without commits, installs or artisan runs (the rig does those)"),
    (("acceptance",), "each stage's acceptance"),
)


def person_decides(problems, unreadable=False):
    """`a person decides: ...` for the refusals left after every mend - what the owner must settle, not the rule that refused."""
    if unreadable:
        return ("a person decides: nothing about the task - no lane gave a readable plan; press `resplit` to ask again, "
                "or split it by hand (rig/operator-split)")
    said = []
    for problem in problems:
        for needles, question in _DECISIONS:
            if any(n in problem for n in needles) and question not in said:
                said.append(question)
                break
    return "a person decides: " + ("; ".join(said[:3]) if said else "how to split it")


def _run_whole(res, root, scratch_base, task, text, date, write):
    """The plan was one stage where a split was asked for: the task is not cut. Its file gets `run_whole:` (what the card's `whole` door writes,
    said to be the splitter's) and loses a `wants a split by a person` mark of ours, so the dispatcher sends it to a room as it is."""
    fields = {RUN_WHOLE: "%s by the splitter (its plan was one stage)" % date}
    if str(_taskfile.parse(text)[0].get("blocked_on") or "").startswith(PERSON_MARK):
        fields["blocked_on"] = None
    marked = _taskfile.set_fields(text, fields)
    parent_rel = "docs/TASKS/%s.md" % task
    res["status"], res["why"] = "whole", "the plan was one stage: the task runs whole"
    res["files"] = {parent_rel: marked}
    if write:
        sha, bad = commit_files(root, scratch_base, "whole-" + task, {parent_rel: marked},
                                "split: %s runs whole - the plan was one stage (rig-autodispatch)" % task, rig=True)
        res["commit"] = sha
        if not sha:
            res["status"], res["why"] = "failed", bad
    return res


def run_split(root, project, task, complete, scratch_base, write=False, records=None, date="", now=None,
              force=False, min_stages=MIN_STAGES, extra="", role="split", first_stage=None, assumptions=None,
              complete_alt=None, stage_lane=None, burned="", ended=False, recut=None, form_waits=False):
    """Decide, and when `write`, perform, the split of one task. Never raises for a model/IO problem.

    `recut` (`{"stage": <the burned stage of a stage>}`, owner 2026-11-03): `task` is a parent that was split already and one of its stages' stages
    burned its rooms. It is cut ONCE more from its brief (its `blocked_on:` taken off, nothing else of the file changed - the brief hash stays, so
    `parked.recut_state` never asks twice for the same brief), `extra` telling the planner what is done and what the stage found: the new stages number
    on after every stage it ever had, its stages still open are moved to `rejected/` with the reason (`recut_stages`), and the parent's `blocked_on:` names
    the new ones. A plan that fails asks no person and writes nothing (status `person`): the burned stage is then the owner's one card.

    `burned` is what the task's burned rooms left (`handover_note.burned_sections`: their branch and the review's findings), written into the
    body of EVERY stage, so each stage's room starts from it (a task or a stage cut after its ladder ended, owner 2026-10-24).
    `ended`: the task's ladder ended (its rooms burned) - the split is its next rung.

    ONE STAGE (owner, 2026-10-31: "one stage is not a split" sent tasks to the owner): a valid plan of one stage, where at least two were asked
    for, says the task need not be cut. A task whose ladder `ended` (and whose id may still be cut, `ladder.cuttable`) gets that one stage
    written as its next brief - a new stage file with its own check, steps and the burned rooms' sections, so its next room is not the burned
    brief again; any other task is marked to run whole (`run_whole: <date> by the splitter`, what the card's `whole` door writes) and
    dispatched as it is: status `whole`. Neither asks a person.

    `force` plans a task the size rules call small (a scout plans every task; `min_stages=1` lets it answer with one
    stage); `extra` is more context a scout gathered; `role` is only recorded in the plan record.
    `first_stage` is a stage the rules built, written as stage 0 before the model's own stages (the scout's "make the
    check", `rigcore.scout.make_stage0`): the model plans stages 1..n, the LAST stage's check becomes
    `first_stage["check"]` (the test stage 0 wrote is the proof of the whole task) and any stage may name its spec.
    `assumptions` are the scout's defaults: they go into every stage file and into the parent's front matter.
    `stage_lane(stage)` answers the lane a planned stage starts on by the size of its work ("" for the code lane): it is written into the stage
    file as `lane:` (`rigcore.scout.stage_lane_for`).
    `complete_alt` is the same ask on ANOTHER lane: an unreadable answer (no JSON, cut off, invalid) is asked again
    with a short repair prompt, then once more through `complete_alt`; only then is the parent parked, and its
    `blocked_on` names the attempts.

    Returns a dict: `status` is one of
      `not-found`  - no task file;                `has-stages` - already split;   `small` - not large;
      `unavailable`- the model could not be asked (transient, nothing marked);
      `rig_gap`    - every refusal is the rig's limit: a check it cannot run for this project's kind, or an npm script or arguments outside the runner's list: nothing is written;
                     `res["gap"]`/`res["why"]` name it and the dispatcher holds the task, asking again every pass;
      `person`     - any doubt: the parent is marked `wants a split by a person` (when `write`);
      `split`      - stage files written (when `write`) or ready to be (`dry`);
      `whole`      - the plan was one stage: the parent says `run_whole` (when `write`) and is dispatched as it is;
      `failed`     - the plan was fine but could not be committed (transient, nothing marked);
      `refused`    - (`form_waits`, setting `lifecycle.who_fixes`) the rules refused the plan's form after every mend and redo: nothing is written and no
                     person is asked - the rig's own limit, asked again for the next rig version or brief. With `form_waits` an unreadable answer is
                     `unavailable` (the planner's, retried), never `person`.
    plus `reasons`, `why`, `stages` (ids), `files` ({rel: text}) and `plan`.
    `recut["why"]`: why the parent is cut again when it is not a burned stage (a stage whose check proved nothing on the base).
    """
    date = date or time.strftime("%Y-%m-%d", time.gmtime(now))
    tasks_dir = os.path.join(root, "docs", "TASKS")
    parent_rel = "docs/TASKS/%s.md" % task
    text = _read(os.path.join(tasks_dir, task + ".md"))
    res = {"task": task, "project": project, "status": "", "reasons": [], "why": "", "stages": [], "files": {},
           "plan": None, "role": role, "assumptions": list(assumptions or [])}
    if text is None:
        res["status"] = "not-found"
        return res
    retire, recut_from = {}, None
    recut_why = str((recut or {}).get("why") or "burned its rooms")
    if recut:
        if not says_split(text):
            res["status"], res["why"] = "not-split", "the parent does not say it was split: there is nothing to re-cut"
            return res
        # the parent as it was before its cut (its `blocked_on:` line is the rig's, outside the brief hash); its open stages are retired below
        text = _taskfile.set_fields(text, {"blocked_on": None}) or text
        retire, recut_from = recut_stages(tasks_dir, task)
        res["recut_of"] = str(recut.get("stage") or "")
    elif has_stages(tasks_dir, task) or says_split(text):
        res["status"] = "has-stages"
        return res
    if owner_runs_whole(text):
        res["status"], res["why"] = "small", "the owner decided it runs whole (run_whole)"
        return res
    est = estimate(text, records, task, exists=lambda p: os.path.isfile(os.path.join(root, *p.split("/"))))
    res["reasons"], res["named"] = est["reasons"], est["files"]
    if not est["large"] and not force:
        res["status"] = "small"
        return res
    severity = _taskfile.severity(_plan.field(text, "severity")) or "major"

    def person(why, decide=""):
        why = "%s - %s" % (why, decide) if decide else why
        res["status"], res["why"] = "person", why
        if recut:                                    # a re-cut that failed writes nothing: the burned stage becomes the owner's one card (`parked.recut_state`)
            return res
        marked = mark_parent(text, blocked_line("person", [], why, date))
        if write and marked is not None:
            sha, bad = commit_files(root, scratch_base, "person-" + task, {parent_rel: marked},
                                    "split: %s wants a split by a person (%s)" % (task, why[:120]), rig=True)
            res["commit"], res["commit_error"] = sha, bad
        res["files"] = {parent_rel: marked} if marked is not None else {}
        return res

    if mark_parent(text, "") is None:           # nothing could be written to the parent: no answer of the model would be kept
        return person("the parent already has a blocked_on line, or no front matter")
    system, user = build_messages(task, project, gather_context(root, text, est["files"], est["reasons"], extra))
    # One completion; when the rules refuse it, REDOS redos with what is still wrong handed back (the 2026-09-29 task: "the
    # planner rejects and redoes a split that violates this"). Still refused after them is doubt: a person (or the rig's gap).
    problems, plan, gaps = [], None, []
    # what stage 0 creates exists by the time a later stage runs: its files, and the directories above them
    made = set((first_stage or {}).get("new_files") or [])
    made_dirs = set()
    for path in made:
        parent = os.path.dirname(path)
        while parent:
            made_dirs.add(parent)
            parent = os.path.dirname(parent)
    history, unreadable = [], False
    cuts, alt_used = 0, False                        # answers the token limit cut so far (each raises the next ask's budget); whether the other lane already answered for a lane that did not
    whole = (first_stage or {}).get("check") or _plan.field(text, "check")      # the proof of the whole task: the LAST stage's check alone

    def exists(path):
        return os.path.isfile(os.path.join(root, *path.split("/"))) or path in made

    def isdir(path):
        return os.path.isdir(os.path.join(root, *path.split("/"))) or path in made_dirs

    def check_plan(candidate):
        del gaps[:]
        return validate_plan(
            candidate, project, est["files"], exists=exists, isdir=isdir,
            min_stages=1, known_specs=(first_stage or {}).get("spec") and (first_stage["spec"],) or (),        # one stage: decided below
            facts=None if first_stage else _measure.runner_facts(root), gaps=gaps, whole=whole, root=root)        # stage 0 builds the runner

    for attempt in range(1, REDOS + 2):
        if attempt == REDOS + 1 and unreadable and not complete_alt:
            break                                   # a refusal by the rules gets REDOS redos; the other lane is for unreadable answers
        alt = attempt == REDOS + 1 and unreadable
        if attempt == 1:
            ask = user
        elif unreadable:
            ask = repair_prompt(user, history[-1][1])
        else:
            ask = (user + "\n\nYOUR PREVIOUS ANSWER WAS REFUSED BY THE RULES: " + "; ".join(problems[:6])
                   + ". Answer again with a corrected JSON plan.")
        ask_with = complete_alt if alt else complete
        budget = budget_after_cuts(cuts)
        # A lead lane that does not answer (timed out, refused, its share of the deadline spent) is not the end while the other lane can still be asked in the time
        # left (measured 2026-10-27..11-02: 23 of 66 splits ended "the lead lane did not answer" and the other lane was never asked).
        order = [(ask_with, alt)] + ([(complete_alt, True)] if (not alt and complete_alt and not alt_used) else [])
        raw, failed = None, []
        for ask_fn, other in order:
            try:
                raw = _ask(ask_fn, system, ask, budget)
                alt_used = alt_used or other
                break
            except Exception as exc:                               # noqa: BLE001
                failed.append((other, str(exc)))
        if raw is None:
            if alt:
                history.append((attempt, "the other lane did not answer: %s" % failed[-1][1][:80]))
                break
            res["status"], res["why"] = "unavailable", "the %s lane did not answer: %s" % (LANE, failed[0][1][:120])
            if len(failed) > 1:
                res["why"] += "; the %s lane: %s" % (FALLBACK_LANE, failed[-1][1][:80])
            return res
        res["attempts"] = attempt
        plan, why = parse_plan(raw, getattr(raw, "finish", ""))
        if plan is None:
            problems, unreadable = [why], True
            cuts += 1 if "cut off" in why else 0
            history.append((attempt, why))
            continue
        unreadable = False
        res["plan"] = plan
        problems = check_plan(plan)
        for _pass in (1, 2):             # what a rule can mend is mended before the model is asked again; a mend can show the next fault
            fixed = repair_plan(plan, problems, project, exists, root, isdir, whole) if problems else plan
            if fixed == plan:
                break
            plan = res["plan"] = fixed
            problems = check_plan(plan)
        if not problems:
            break
        history.append((attempt, "the rules refused it: " + "; ".join(problems[:2])[:120]))
    if problems and gaps and len(gaps) == len(problems):
        # every refusal is the rig's own gap (sk-run will not run that verb for this kind): not a task to split by hand
        res["status"], res["gap"], res["why"] = "rig_gap", gaps[0], _measure.gap_sentence(gaps[0])
        return res
    if problems and not unreadable and not recut and not first_stage and whole_fallback(problems, text):
        # every refusal is "this stage carries the whole task's check" and no rule could give it one of its own: a task of at most `tasks.whole_fallback_max_h` hours
        # runs as ONE room (what a one-stage plan does), never held for a rig version (15 tasks, 2026-11-19)
        return _run_whole(res, root, scratch_base, task, text, date, write)
    if problems and unreadable and form_waits:
        res["status"], res["why"] = "unavailable", attempts_sentence(history)      # the planner's answer, not the task: asked again after the retry window
        return res
    if problems and unreadable:
        return person(attempts_sentence(history), person_decides([], unreadable=True))
    refused = "; ".join(problems[:4]) + (" (+%d more)" % (len(problems) - 4) if len(problems) > 4 else "")
    if problems and form_waits:
        # the rules refused the plan's FORM after every mend and redo: the rig's own limit, never a person; nothing is written, the caller waits for
        # the next rig version or brief (`parked.split_wait_key`)
        res["status"], res["why"] = "refused", refused
        return res
    if problems:
        return person(refused, person_decides(problems))
    depth = _ladder.cut_depth(task, lambda name: _taskfile.parent_of(os.path.join(tasks_dir, name + ".md")))      # the files' `parent:` chain
    if len(plan["stages"]) == 1 and min_stages > 1 and not first_stage and not (ended and _ladder.cuttable(task, depth)):
        return _run_whole(res, root, scratch_base, task, text, date, write)
    files, ids, previous = {}, [], ""
    left_out = uncovered(plan, est["files"])
    res["warnings"] = ["%s is named by the task but in no stage" % p for p in left_out]
    note = ("Note: the task also names %s, which no stage touches - check whether it still needs work."
            % ", ".join(left_out)) if left_out else ""
    ordered = list(plan["stages"])
    if first_stage:
        # the proof of the whole task is the test stage 0 writes: the last stage is measured by it
        ordered[-1] = dict(ordered[-1], check=first_stage["check"], **({"check_result": first_stage["check_result"]}
                                                                         if first_stage.get("check_result") else {}))
        ordered = [dict(first_stage)] + ordered
        plan = dict(plan, stages=ordered)                  # the plan record then lists stage 0 too
        res["plan"] = plan
    stage0_note = ("This stage makes the check the later stages are measured by. The gate (`check_expect: runs`) only asks that the "
                   "command runs and reports the test. " + _prompts.STAGE0_RULE)
    first_number = recut_from if recut_from is not None else (0 if first_stage else 1)       # a re-cut numbers on after every stage the parent ever had
    carried = None                                        # stage 0 of this split, once rendered: the last stage takes its approved head in
    last_number = first_number + len(ordered) - 1
    for number, stage in enumerate(ordered, first_number):
        sid = stage_id(task, number, stage)
        stage_note = ((first_stage.get("note") or stage0_note) if (first_stage and number == 0) else (note if number == 1 else ""))
        stage_note = "\n\n".join(part for part in (stage_note, str(burned or "").strip()) if part)
        files["docs/TASKS/%s.md" % sid] = render_stage(task, project, severity, number, stage, previous,
                                                       est["reasons"], date, stage_note, assumptions,
                                                       carried=carried if number == last_number else None,
                                                       earlier=earlier_specs(stage, [s for n, s in enumerate(ordered[:number - first_number], first_number)
                                                                                      if not (first_stage and n == 0)]),
                                                       lane=stage_lane(stage) if stage_lane else "", parent=_taskfile.parse(text)[0])
        if first_stage and number == 0 and first_stage.get("check_expect") != _measurement.EXPECT_MEASURES:
            # a measurement stage 0 adds no red test: it is a plain stage that merges on its own, and the last stage carries nothing
            carried = {"id": sid, "files": list(first_stage.get("new_files") or []) + list(first_stage.get("files") or [])}
        ids.append(sid)
        previous = sid
    marked = mark_parent(text, blocked_line("split", ids, "", date))
    if assumptions:
        marked = _taskfile.set_fields(marked, {"assumptions": clean_assumptions(assumptions)}, overwrite=False) or marked
    files[parent_rel] = marked
    for rel, body in retire.items():                       # a re-cut retires the parent's open stages: moved to rejected/ with the reason, replaced by `ids`
        files[rel] = None
        files["docs/TASKS/rejected/" + rel.rsplit("/", 1)[-1]] = body.rstrip("\n") + (
            "\n\n## Outcome (rig, %s)\n\nRetired: its parent %s was cut again after %s %s; replaced by %s.\n"
            % (date, task, res.get("recut_of") or "a stage", recut_why, ", ".join(ids)))
    res["stages"], res["files"], res["retired"] = ids, files, sorted(retire)
    if not write:
        res["status"] = "split"
        return res
    sha, bad = commit_files(root, scratch_base, task, files,
                            ("split: re-cut %s after %s %s, into %d stages (rig-autodispatch)" % (task, res["recut_of"], recut_why, len(ids))) if recut
                            else "split: %s into %d stages (rig-autodispatch)" % (task, len(ids)), rig=True)
    res["commit"] = sha
    if not sha:
        res["status"], res["why"] = "failed", bad
        return res
    res["status"] = "split"
    return res


def notice(res):
    """The one Telegram/panel sentence for a result (English; rig-notify carries it as it is)."""
    task, project = res.get("task"), res.get("project")
    if res.get("status") == "split":
        stage0 = bool(res.get("stages")) and re.search(r"-s0-", str(res["stages"][0]))
        said = ("*rig-autodispatch: split %s/%s before dispatch.* %s. %d stages, each with its own check: %s. "
                "The parent now says `blocked_on: split into ...`; %s is dispatched first.%s"
                % (project, task, "; ".join(res.get("reasons") or []), len(res.get("stages") or []),
                   ", ".join(res.get("stages") or []), "stage 0 (make the check: the task had none)" if stage0
                   else "stage 1", (" Left out: %s." % "; ".join(res["warnings"])) if res.get("warnings") else ""))
        plan_assumptions = [a for a in res.get("assumptions") or [] if str(a).strip()]
        if plan_assumptions:
            said += _i18n.t("split.assumptions_tail", items="; ".join(" ".join(str(a).split()) for a in plan_assumptions))
        return said
    if res.get("status") == "rig_gap":
        return ("*rig gap: %s.* Task %s/%s needs a check the rig cannot run, so it is held (not a split for a person); it goes on "
                "by itself once the rig can." % (res.get("why"), project, task))
    if res.get("status") == "person":
        return ("*rig-autodispatch: %s/%s %s.* It looked too big (%s) but the split could not be trusted: %s. "
                "The file says `blocked_on` until a person splits it or removes the line."
                % (project, task, PERSON_MARK, "; ".join(res.get("reasons") or []), res.get("why")))
    return ""
