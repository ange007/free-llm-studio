"""`rigcore.review.static` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import re
import shlex

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.laneroles as _laneroles
import rigcore.common.taskfile as _taskfile
from rigcore import findings as _findings
import rigcore.gate.hygiene as _hygiene
from rigcore import gateway as _gateway
from rigcore import git as _git
import rigcore.merge.finish as _finish
from rigcore import records as _records
from rigcore import room as _room
import rigcore.review.brief as _brief
import rigcore.review.recheck as _recheck
from rigcore import cards as _cards
import rigcore.gate.tests as _tests


# The signs in a diff worth seeing before a merge. Each is a question, not a sentence: a removed guard is often
# right. But today a branch brought an invented invoice line instead of a refusal, removed signature
# initialisations and a test file with one stub — and not one of the three was shown by anything except my own
# eye. A green run does not react to them: it says the code works, not that the change is appropriate.
DIFF_SMELLS = (
    (r"^-\s*(return|throw|abort\()", "review.static.smell_early_exit"),
    (r"^-\s*if\s*\(", "review.static.smell_condition"),
    (r"^-.*(assertEquals|assertTrue|assertNotNull|expect\(|shouldReceive)", "review.static.smell_test_check"),
    (r"^\+.*(TODO|FIXME|dd\(|var_dump|dump\()", "review.static.smell_debug"),
    (r"^\+\+\+ .*\.(bak|orig|tmp)$", "review.static.smell_temp_file"),
)


def removed_not_replaced(diff, keyword):
    """How many times `keyword` disappeared rather than changed.

    We count per hunk (`@@`): if within the same hunk the word both disappeared and was added, the line was changed,
    not removed. The first rule caught any `-` line with the word `return`, so a renamed variable inside a return
    read as a deleted guard, and the sign shouted on a clean branch. A check that shouts for nothing is worse than
    one absent: people stop reading it.
    """
    hits = 0
    minus, plus = 0, 0
    for line in str(diff or "").splitlines():
        if line.startswith("@@"):
            if minus > plus:
                hits += minus - plus
            minus, plus = 0, 0
            continue
        if line.startswith("---") or line.startswith("+++"):
            continue
        low = line.lower()
        if line.startswith("-") and re.search(keyword, low):
            minus += 1
        elif line.startswith("+") and re.search(keyword, low):
            plus += 1
    if minus > plus:
        hits += minus - plus
    return hits


def code_hunks(diff):
    """The diff without non-code files and without files deleted entirely.

    A file that no longer exists is not a place where a guard was removed: its disappearance is already visible as
    the separate sign "a large deletion", and counting its contents a second time adds nothing.
    """
    keep, take = [], False
    deleted = False
    for line in str(diff or "").splitlines():
        if line.startswith("diff --git"):
            take, deleted = False, False
            low = line.lower()
            take = any(low.endswith(ext) or (ext + " ") in low for ext in _tests.CODE_EXT)
            continue
        if line.startswith("deleted file mode"):
            deleted = True
            continue
        if take and not deleted:
            keep.append(line)
    return _common.NL.join(keep)


def diff_smells(projects, branch):
    """The signs in a branch a person must see before merging.

    The base comes from `base_branch_cmd`, not from the literal `master`: against a project whose default
    branch is `main` (components/pie-js) the diff command itself failed, `code_hunks` had nothing to parse,
    and the function returned an empty list — which reads as "this branch is clean", not as "the diff could
    not be read". rig-canvas-26, measured live 2026-09-12: `master..future` answered "unknown revision"
    while `main..future` carried 294 lines of code hunks and a real sign.
    """
    found = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": _git.base_branch_cmd(root) +
                                      "git -C %s diff -U0 %s 2>/dev/null | head -4000"
                                      % (root, _git.diff_range(branch)), "timeout": 180}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("signs:", str(e)[:100])
            continue
        diff = code_hunks(str(out.get("stdout") or ""))
        for pattern, label in DIFF_SMELLS:
            # For a removal we count only what disappeared without a replacement in the same hunk.
            if pattern.startswith("^-"):
                word = pattern.split("(", 1)[1].rstrip(")") if "(" in pattern else pattern[2:]
                count = removed_not_replaced(diff, word)
            else:
                count = len([ln for ln in diff.splitlines() if re.search(pattern, ln)])
            if count:
                found.append("%s - %s (%d)" % (project, _i18n.t(label), count))
        try:
            big = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": _git.base_branch_cmd(root) +
                                      "git -C %s diff --numstat %s 2>/dev/null"
                                      " | awk '$2 > 100 {print $3}' | head -4"
                                      % (root, _git.diff_range(branch)), "timeout": 120}) or {}
            for row in str(big.get("stdout") or "").splitlines():
                if row.strip():
                    found.append(_i18n.t("review.static.big_removal", project=project, path=row.strip()[-60:]))
        except Exception:                                        # noqa: BLE001
            pass
    return found


def model_family(model_str):
    """A loose family name for a model string - `openrouter/deepseek/deepseek-chat-v3.1:free` and
    `nvidia_nim/deepseek-ai/deepseek-v4.1-flash` should both read as "deepseek"; the provider
    directory and the version/size tail are noise for "is this the same maker's model as the
    implementer's". Takes the last path segment, drops the `:free` suffix and anything from the
    first digit or `-`/`_` boundary before one, and lowercases what is left.
    """
    tail = str(model_str or "").split("/")[-1].split(":")[0]
    match = re.match(r"[a-zA-Z]+", tail)
    return (match.group(0) if match else tail).lower()


def lane_model_family(lane, tiers=None):
    """`model_family()` of whatever `lane` currently routes to on the gateway, or None when the
    lane is not known - `tiers` lets a caller that already has `litellm_tiers()` in hand (rotation
    picks several lanes in one pass) avoid asking the proxy again for each one."""
    rows = tiers if tiers is not None else _gateway.litellm_tiers()
    for row in (rows or []):
        if str(row.get("alias") or "") == lane:
            return model_family(row.get("model"))
    return None


def lane_available(name, tiers=None):
    """Whether `name` is a lane the gateway currently answers for - `litellm_tiers()` reads
    `/model/info` live, so a lane not yet deployed (or since removed) answers False here rather than
    a `chat/completions` 400 three calls downstream. Constraint from the brief: `review-static` and
    `arbiter` may not exist on the gateway yet - everything below must degrade cleanly when they do
    not, never raise.
    """
    rows = tiers if tiers is not None else _gateway.litellm_tiers()
    return any(str(row.get("alias") or "") == name for row in (rows or []))


# The lanes a review round can run on. `review-static` leads the pool on purpose (item 3 of the task:
# "static reviewer first") even though the design note's own prose lists `review` before it - the
# ordering here is what `next_review_lane` actually walks, and the explicit priority rule wins over an
# incidental listing order. Extended later (rig-model-2026-09-27-...-compressors-have-no-lane) with a
# `helper` lane for small-context models - not in this task.
STATIC_REVIEW_LANE = _laneroles.REVIEW_STATIC
REVIEW_CAPABLE_LANES = _laneroles.FALLBACK["review_rotation"]       # the name old readers keep; the live rotation is `laneroles.lanes("review_rotation")`


def next_review_lane(prow, implementer_family=None, pool=None):
    """The lane round N of this task's review runs on: the earliest lane in `pool` (default
    `REVIEW_CAPABLE_LANES`) that this task has not already used (`prow["review_models"]`) and whose
    current model family is not the implementer's own. `switch_profile`/`switch_and_verify` can only
    ever hand a room *a lane*, never a specific deployment inside one - LiteLLM's own router picks the
    live deployment within a lane at request time - so this is the actual granularity rotation can
    reach; see the task report for that stated plainly.

    When every lane in the pool has already been used, the "not the implementer's family" rule is
    relaxed first (a repeat lane still beats asking the implementer's own family to grade itself), and
    only if that still finds nothing does this return the pool's first lane again - reviewing on a
    lane already used this task beats not reviewing at all.
    """
    pool = tuple(pool or _laneroles.lanes("review_rotation"))
    if not pool:
        return "review"
    used = set(prow.get("review_models") or [])
    tiers = _gateway.litellm_tiers()
    for lane in pool:
        if lane in used:
            continue
        family = lane_model_family(lane, tiers)
        if implementer_family and family and family == implementer_family:
            continue
        return lane
    for lane in pool:
        if lane not in used:
            return lane
    return pool[0]


def implementer_family_for(cid, tiers=None):
    """The model family of the task room's own current lane, at the moment a reviewer is being
    chosen - read straight off the conversation (`conversation_model`), not off any goal-record field,
    so a room that has itself been switched (recovery, a hand-over) is read as it actually stands."""
    try:
        lane = str(_room.conversation_model(cid) or "").strip()
    except Exception:                                            # noqa: BLE001
        return None
    if not lane:
        return None
    return lane_model_family(lane, tiers)


# rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is (R6): the same finding rule as the agent
# reviewer's brief and the review tool (`brief.FINDING_RULE`), as JSON.
STATIC_REVIEW_SYSTEM = "\n".join([
    "You review one branch. You have no tools. Everything is in this message: the task, its check result, the diff, "
    "the touched files.",
    "Judge only against the task's DONE line.",
    _brief.FINDING_RULE,
    "Edits, of a finding or of an improvement - " + _brief.EDITS_RULE,
    _brief.IMPROVEMENT_RULE,
    "Answer one JSON object and nothing else:",
    '{"verdict": "ok" or "changes" or "diagnosis", "findings": [{"severity": "blocker" or "major", '
    '"where": "path:line", "what": "what is wrong -> the exact fix", "edits": [{"file": "path", "find": "exact text", "replace": "new text"}]}], "improvements": [{"kind": "refactor", '
    '"where": "path:line", "what": "the weak spot -> the exact change", "edits": [{"file": "path", "find": "exact text", "replace": "new text"}]}], "need_more": ["path"]}',
    "diagnosis: the diff and the task describe different things.",
    "need_more: only paths you must see to decide. Otherwise leave it out.",
])
# ~4 chars/token is the same rough conversion `model-context-bench` and `model-plan` already use
# elsewhere in this rig for a token budget with no tokenizer on hand.
BUNDLE_CHARS_PER_TOKEN = 4


def _bundle_task_file_text(cid, projects):
    """The task's own `docs/TASKS/<slug>.md` (goal, acceptance), read off the base branch - the same
    slug `_task_file_slug_for` already reads from the room's tags for the merge path."""
    for project in (projects or []):
        slug = _finish._task_file_slug_for(cid, project)
        if not slug:
            continue
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        script = _taskfile.show_script(_git.base_branch_cmd(root), root, slug + ".md")
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("static review:", "%s: the task file could not be read: %s" % (project, str(e)[:100]))
            continue
        body = str(out.get("stdout") or "").strip()
        if body:
            return body[:6000]
    return ""


MAX_PATHSPECS = 300         # a diff narrowed to more paths than this is read as it is


def _diff_pathspec(paths, generated):
    """The git pathspec that leaves `generated` out of the diff of `paths`: the real files by name, or - when those are more
    than the generated ones - everything but the generated names."""
    kept = [p for p in paths if p not in generated]
    if len(kept) <= len(generated):
        return " ".join(shlex.quote(":(literal)" + p) for p in kept)
    return "." + "".join(" " + shlex.quote(":(exclude,literal)" + p) for p in generated)


def _branch_diff_and_files(cid, project, branch, cap_chars=200000, since=None, info=None):
    """(diff text, [touched paths]) for `branch` against its base in `project` - one shell round-trip,
    the same `base_branch_cmd()`/`diff_range()` convention `hygiene_scan_project` already uses. The diff
    itself is capped with `head -c` in the shell, not just in Python, so a huge diff never crosses the
    wire in full only to be thrown away here. `since` (a commit id) narrows it to what the branch changed after
    that commit - a re-review's range (`review.recheck`).

    rig-review-2026-10-11-a-review-reads-the-branch: a path `hygiene.path_is_generated` classifies (built bundles, vendored
    code, the base's `.freellm/readignore`) is not part of the diff and not a touched file - pie-js branches were 99 % regenerated
    `examples/*.js`, and the cut held nothing else. A second round-trip reads the diff of the real files only. `info`, when
    given, is filled with `generated` (the paths left out) and `cut` (the diff still did not fit `cap_chars`)."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    info = info if info is not None else {}
    info.update(generated=[], cut=False)
    span = '"%s".."%s"' % (since, branch) if since and re.fullmatch(r"[0-9a-fA-F]{7,40}", str(since)) \
        else _git.diff_range(branch)
    prelude = _git.base_branch_cmd(root)

    def run(lines):
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": prelude + _common.NL.join(lines), "timeout": 150}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("static review:", "%s: the diff could not be read: %s" % (project, str(e)[:100]))
            return None
        return str(out.get("stdout") or "")

    def diff_command(pathspec=""):
        # one character over the cap: that is how a diff that was cut is told from one that just fits
        return 'git -C "%s" diff --no-renames %s%s 2>/dev/null | head -c %d' % (
            root, span, " -- " + pathspec if pathspec else "", cap_chars + 1)

    text = run(['echo ===NAMES===',
                'git -C "%s" diff --no-renames --name-status %s 2>/dev/null' % (root, span),
                'echo ===READIGNORE===',
                'git -C "%s" show "$BASE":.freellm/readignore 2>/dev/null' % root,
                'echo ===DIFF===', diff_command(), 'echo ===END==='])
    if text is None:
        return "", []
    names_part = text.split("===NAMES===", 1)[-1].split("===READIGNORE===", 1)[0]
    ignore_part = text.split("===READIGNORE===", 1)[-1].split("===DIFF===", 1)[0]
    diff_part = text.split("===DIFF===", 1)[-1].split("===END===", 1)[0]
    readignore = [ln.strip() for ln in ignore_part.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    paths, touched = [], []
    for line in names_part.splitlines():
        bits = line.split("\t")
        if len(bits) >= 2:
            path = _hygiene.unquote_path(bits[-1])
            paths.append(path)
            if bits[0] in ("A", "M"):
                touched.append(path)
    generated = [p for p in paths if _hygiene.path_is_generated(p, readignore)]
    if generated:
        info["generated"] = generated
        touched = [p for p in touched if p not in generated]
        real = [p for p in paths if p not in generated]
        if not real:
            diff_part = ""
        elif len(paths) <= MAX_PATHSPECS:
            again = run([diff_command(_diff_pathspec(paths, set(generated))), "echo ===END==="])
            if again is None:
                return "", []
            diff_part = again.split("===END===", 1)[0]
    diff_part = diff_part[1:] if diff_part.startswith("\n") else diff_part
    info["cut"] = len(diff_part) > cap_chars
    return diff_part[:cap_chars].strip(), touched


def _bundle_touched_files(cid, project, branch, paths, budget_chars):
    """As many of `paths`' full contents (at `branch`) as fit in `budget_chars` - one `git show` per
    file, each itself capped so one large file cannot eat the whole budget alone. Returns
    (blocks, more_than_fit): `more_than_fit` is True when at least one path had to be skipped or
    truncated, the signal `build_review_bundle` folds into "trim around the hunks instead" rather than
    a hard over-cap refusal - the diff itself (already included in full, up to its own cap) is
    already hunk-centred; a file this could not fully include is not fatal to the bundle.
    """
    if budget_chars <= 0:
        return [], bool(paths)
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    parts, used, skipped = [], 0, False
    for path in paths:
        remaining = budget_chars - used
        if remaining <= 200:                    # not enough left for a heading and a useful excerpt
            skipped = True
            break
        per_file_cap = min(20000, remaining)
        script = 'git -C "%s" show "%s:%s" 2>/dev/null | head -c %d' % (root, branch, path, per_file_cap)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("static review:", "%s: %s could not be read: %s" % (project, path, str(e)[:80]))
            continue
        body = str(out.get("stdout") or "")
        if not body:
            continue
        if len(body) >= per_file_cap:
            skipped = True
        block = "### %s\n```\n%s\n```" % (path, body)
        parts.append(block)
        used += len(block)
    if len(parts) < len(paths):
        skipped = True
    return parts, skipped


def build_review_bundle(cid, row=None, recheck=None):
    """The static reviewer's one-shot context: task file, diff against base, the full touched files
    (capped, trimmed by skipping/truncating the least-fitting files first when the total would run
    over `STATIC_REVIEW_TOKEN_CAP`), the test line and failure excerpt, hygiene items, and the preview
    build error if any. Returns (bundle_text, over_cap): `over_cap` is True only when the *required*
    part (task, diff, test, hygiene, preview - nothing here is trimmable) already exceeds the cap by
    itself; the touched files are the one part allowed to shrink to make room, per item 3's own
    wording ("trim around the hunks when bigger").
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    projects = _records.row_projects(row)
    branch = row.get("branch")
    parts = []
    task_text = _bundle_task_file_text(cid, projects)
    if task_text:
        parts.append("## Task\n" + task_text)
        if _brief.read_only_note(task_text):                 # a read-only task: the reviewer reads the report, not code (`gate.readonly`)
            parts.append("## Read-only task\n" + _brief.read_only_note(task_text))
    diff_text, touched = ("", [])
    if recheck:
        # a re-review: the previous findings and only what changed since the head they were made on
        parts.append("## Re-review\n" + _recheck.brief_block(recheck, branch))
    diff_info = {}
    if projects and branch:
        diff_text, touched = _branch_diff_and_files(cid, projects[0], branch, info=diff_info,
                                                    **({"since": recheck["since"]} if recheck else {}))
    if diff_info.get("generated"):
        shown = diff_info["generated"]
        parts.append("## Regenerated files (left out of the diff)\n%s%s" % (
            ", ".join(shown[:12]), " and %d more" % (len(shown) - 12) if len(shown) > 12 else ""))
    if diff_text:
        parts.append(("## Diff since the last reviewed head %s" % recheck["since"][:12] if recheck
                      else "## Diff against base") + "\n```diff\n" + diff_text + "\n```")
    guard = _brief.guard_block(row, (_git.branch_head(cid, projects[0]) or "") if projects and row.get("round_guard") else "")
    if guard:
        parts.append("## Round guard\n" + guard)
    test_line = _findings.clean_test_line(row.get("test_line")) or ""
    if test_line:
        parts.append("## Test\n" + test_line)
    if row.get("test_fail_excerpt"):
        parts.append("## Test failure excerpt\n```\n" + str(row.get("test_fail_excerpt"))[:1500] + "\n```")
    # rig-bridge-2026-09-29-changed-files-are-not-checked-before-review: validate's own verdict, so the
    # reviewer sees the same syntax/type-check result the gate already blocked (or passed) on, instead
    # of re-discovering a broken import or a missing brace by reading the diff by eye.
    if row.get("validate_line"):
        parts.append("## Validate (syntax/type check)\n" + str(row.get("validate_line"))[:300])
    if row.get("validate_excerpt"):
        parts.append("## Validate FAIL excerpt (first lines, verbatim)\n```\n"
                     + _common.NL.join(str(row.get("validate_excerpt")).splitlines()[:20]) + "\n```")
    if row.get("lint_line"):
        parts.append("## Lint (warnings, per the project's own configured linter - not blocking)\n"
                     + str(row.get("lint_line"))[:300])
    hyg = row.get("hygiene_findings") or []
    if hyg:
        parts.append("## Hygiene (deterministic, not a model's opinion)\n" + _hygiene.hygiene_findings_text(hyg))
    preview_err = ""
    try:
        pv = _records.card_load(cid).get("preview") or {}
        if pv.get("state") == "failed":
            preview_err = _common.NL.join((pv.get("errors") or [])[:20]) or str(pv.get("reason") or "build failed")
    except Exception:                                            # noqa: BLE001
        pass
    if preview_err:
        parts.append("## Preview build error\n```\n" + preview_err[:1200] + "\n```")
    budget = _config.STATIC_REVIEW_TOKEN_CAP * BUNDLE_CHARS_PER_TOKEN
    core_len = sum(len(p) for p in parts)
    # A diff that still did not fit the read cut once the generated files were left out is not reviewed from its prefix:
    # the bundle counts as over the cap and the round goes to the agent reviewer, who reads the branch itself.
    over_cap = core_len > budget or bool(diff_info.get("cut"))
    file_parts = []
    if not over_cap and projects and branch and touched:
        file_parts, _skipped = _bundle_touched_files(cid, projects[0], branch, touched,
                                                      max(budget - core_len, 0))
    if file_parts:
        parts.append("## Touched files\n" + "\n\n".join(file_parts))
    bundle = (_common.NL + _common.NL).join(parts)
    return bundle, over_cap


def run_static_review(cid, projects, branch, title=None, row=None, lane=STATIC_REVIEW_LANE):
    """Try the static reviewer for this round: one chat completion on `review-static` (JSON,
    validated against a schema), one retry on invalid JSON, and one `need_more` second pass with the
    requested files folded into the same bundle. That whole exchange - at most two completions -
    counts and is recorded as ONE review round, the same granularity an agent reviewer's own single
    verdict is: `need_more` is exploratory, like an agent reviewer still reading files, not a verdict
    of its own.

    Returns (verdict, findings, spoken, STATIC_REVIEW_LANE) on a landed verdict, or None when the
    caller should fall back to the agent reviewer instead - the lane is missing on the gateway, the
    bundle is over the cap, or two attempts (plus the one `need_more` pass) never validated. Logs the
    missing-lane case once per task, not once per poll, per the brief's "log it once".
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    # rig-model-2026-10-04-a-presiding-service-for-planning-and-review: the same one-completion review can run on
    # the presiding lane `lead` (a slow strong model, 300 s per link). It is a single-shot call on the bridge
    # key, which the lane's gate admits, and its spend is told apart in the spend log by its caller name.
    extra = {} if lane == STATIC_REVIEW_LANE else {"caller": "lead-review", "timeout": 600}
    if not lane_available(lane):
        if not row.get("static_lane_missing_told"):
            _common.log("static review:", "%s: lane %s is not on the gateway - straight to an agent reviewer"
                % (str(cid)[:8], lane))
            fresh = _records.recall_goal(cid) or row
            fresh["static_lane_missing_told"] = True
            _records.save_goal(cid, fresh)
        return None
    recheck = _recheck.state(row, row.get("review_started_head"))
    bundle, over_cap = build_review_bundle(cid, row, **({"recheck": recheck} if recheck else {}))
    # rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them:
    # recorded regardless of what happens next - `automerge_diff_check()` reads this off the goal
    # record, not off this function's return value, so it must be true the moment it is known, not
    # only on a landed verdict. A round that falls through to the agent reviewer overwrites this via
    # `land_review_round()` once that one lands (an agent reads the real repo, unbounded).
    try:
        fresh = _records.recall_goal(cid) or row
        fresh["review_bundle_truncated"] = bool(over_cap)
        _records.save_goal(cid, fresh)
    except Exception:                                              # noqa: BLE001
        pass
    if over_cap or not bundle.strip():
        if over_cap:
            _common.log("static review:", "%s: the bundle is over the limit (%d tokens) - straight to an agent reviewer"
                % (str(cid)[:8], _config.STATIC_REVIEW_TOKEN_CAP))
        return None
    parsed = None
    for attempt in range(2):
        try:
            reply = _gateway.gateway_chat_completion(lane, STATIC_REVIEW_SYSTEM, bundle,
                                            room=cid, task="review-static", **extra)
        except Exception as e:                                    # noqa: BLE001
            _common.log("static review:", "%s: the completion did not answer: %s" % (str(cid)[:8], str(e)[:120]))
            return None
        parsed = _findings.parse_static_review(reply)
        if parsed is not None:
            break
        _common.log("static review:", "%s: the JSON failed validation (attempt %d/2)" % (str(cid)[:8], attempt + 1))
    if parsed is None:
        return None
    verdict, findings, need_more = parsed
    if need_more and projects and branch:
        extra_parts, _skipped = _bundle_touched_files(cid, projects[0], branch, need_more,
                                                       _config.STATIC_REVIEW_TOKEN_CAP * BUNDLE_CHARS_PER_TOKEN // 4)
        if extra_parts:
            second_bundle = bundle + (_common.NL + _common.NL) + "## Additional files requested\n" + (_common.NL + _common.NL).join(extra_parts)
            try:
                reply2 = _gateway.gateway_chat_completion(lane, STATIC_REVIEW_SYSTEM, second_bundle,
                                                 room=cid, task="review-static-more", **extra)
                parsed2 = _findings.parse_static_review(reply2)
            except Exception as e:                                # noqa: BLE001
                parsed2 = None
                _common.log("static review:", "%s: the second pass did not answer: %s" % (str(cid)[:8], str(e)[:100]))
            if parsed2 is not None:
                verdict, findings, _more2 = parsed2
    spoken = _findings.findings_text(findings, _findings.BLOCKING) or _i18n.t("review.static.no_remarks", verdict=_cards.VERDICT_HUMAN.get(verdict, verdict))
    return verdict, findings, spoken, lane


__all__ = ['BUNDLE_CHARS_PER_TOKEN', 'DIFF_SMELLS', 'REVIEW_CAPABLE_LANES', 'STATIC_REVIEW_LANE', 'STATIC_REVIEW_SYSTEM', '_branch_diff_and_files', '_bundle_task_file_text', '_bundle_touched_files', 'build_review_bundle', 'code_hunks', 'diff_smells', 'implementer_family_for', 'lane_available', 'lane_model_family', 'model_family', 'next_review_lane', 'removed_not_replaced', 'run_static_review']
