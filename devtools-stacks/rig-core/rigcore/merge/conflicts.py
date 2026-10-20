"""`rigcore.merge.conflicts` - the conflict resolver dispatch and its patch-apply path (design
section 4.2, step 06 - the last piece of the merge package, straight after merge.finish):
`dispatch_conflict_resolver`, `collect_conflict_resolutions` and `apply_conflict_patch` (256
lines)."""
import base64
import io
import json
import os
import time

import requests

from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
from rigcore import git as _git
import rigcore.merge.dirt as _dirt
import rigcore.merge.finish as _finish
import rigcore.merge.policy as _policy
from rigcore import outcome as _outcome
from rigcore import canvas as _canvas
from rigcore import records as _records
from rigcore import notify as _notify
from rigcore import room as _room
from rigcore import roomtask as _roomtask
from rigcore import dispatch as _dispatch


CONFLICT_TOOL = "submit_conflict_resolution_v1"
CONFLICT_TOOL_SPEC = {
    "name": CONFLICT_TOOL,
    "description": (
        "Submit your conflict resolution exactly once, when the named files are clean of conflict "
        "markers or when you cannot safely resolve them. Call this instead of only saying so in "
        "text: the field is read by the pipeline, so it must not depend on the language of your "
        "report. Write `summary` in the language of the conversation; keep `state` to the listed "
        "values."),
    "parameters": {
        "type": "object",
        "properties": {
            "state": {
                "type": "string",
                "enum": ["proposed", "blocked"],
                "description": (
                    "proposed - every named file is free of conflict markers and holds your "
                    "resolution, ready for a person to review as a diff and apply; "
                    "blocked - you could not resolve it safely (say why in summary)."),
            },
            "summary": {
                "type": "string",
                "description": "One or two sentences for the person deciding whether to apply this.",
            },
        },
        "required": ["state"],
    },
}
# English, the model's own working brief; the person-facing card and log lines stay Ukrainian.
# rig-prompts-2026-10-04-fix-texts-order-git-writes-the-hook-refuses: the bridge runs the squash-merge in the
# resolver's tree before the room starts (`prepare_conflict_tree`), because `deny-git-writes` refuses a merge
# from the room. The room only checks the conflict set, edits the named files and calls its tool.
CONFLICT_BRIEF = _common.NL.join([
    "A merge conflict blocks branch %(branch)s (project %(project)s) from landing in %(base)s.",
    "You did not write either side. You propose a resolution; a person reviews it as a diff and applies it.",
    "The rig already squash-merged branch %(branch)s into your working directory.",
    "1. Run `git diff --name-only --diff-filter=U`. It must name exactly these files:",
    "%(files)s",
    "   A different set, or none: call submit_conflict_resolution_v1 with state=blocked and say what you saw. Stop.",
    "2. In those files only, resolve every conflict marker (`<<<<<<<`, `=======`, `>>>>>>>`) with your file editor.",
    "   Keep both the branch's change and what %(base)s picked up. Truly incompatible: say so in the summary.",
    "3. Touch no other file. Do not run the test suite.",
    "4. Call submit_conflict_resolution_v1 once: state=proposed when every named file is clean of markers, "
    "else state=blocked with the reason.",
    "The rig reads your working tree as it is. Write no patch file.",
    "",
    "What the branch was trying to do: %(objective)s",
    "",
    "The branch's own diff, from the commit both sides share (%(base_commit)s):",
    "%(branch_diff)s",
    "",
    "What %(base)s picked up since that commit:",
    "%(master_diff)s",
])


def prepare_conflict_tree(branch):
    """`before_brief` for a resolver: run the squash-merge the brief says the rig ran, in the room's own tree,
    before its first message. A merge that conflicts exits non-zero by design; the room checks the set."""
    def run(cid, tree):
        if not tree:
            raise RuntimeError("the resolver's tree is not known")
        out = _canvas.oh_post("/bash/execute_bash_command", {
            "command": 'git -C "%s" merge --squash "%s" >/dev/null 2>&1; git -C "%s" diff --name-only --diff-filter=U'
                       % (tree, branch, tree), "timeout": 120}) or {}
        _common.log("конфлікт:", "%s: злиття в дереві розв'язувача, конфлікти: %s"
                    % (str(cid)[:8], " ".join(str(out.get("stdout") or "").split())[:200] or "немає"))
    return run


def conflict_context(project, branch):
    """Both sides of a real conflict: the commit both branches share, the task branch's own diff, and
    whatever the base branch picked up since. Read with the same git commands git_finish_branch()
    already runs to detect the conflict in the first place - not a second way to read a diff.
    """
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    out = _canvas.oh_post("/bash/execute_bash_command",
                  {"command": (_git.base_branch_cmd(root) +
                               'BASECOMMIT=$(git -C %s merge-base "$BASE" %s 2>/dev/null); '
                               'echo "BASECOMMIT:$BASECOMMIT"; '
                               'echo "===BRANCHDIFF==="; '
                               'git -C %s diff "$BASECOMMIT"..%s 2>/dev/null | head -c 20000; '
                               'echo "===BASEDIFF==="; '
                               'git -C %s diff "$BASECOMMIT".."$BASE" 2>/dev/null | head -c 20000'
                               % (root, branch, root, branch, root)),
                   "timeout": 120}) or {}
    text = str(out.get("stdout") or "")
    base_commit = ""
    for line in text.splitlines():
        if line.startswith("BASECOMMIT:"):
            base_commit = line.split(":", 1)[1].strip()
            break
    branch_diff, master_diff = "", ""
    if "===BRANCHDIFF===" in text:
        rest = text.split("===BRANCHDIFF===", 1)[1]
        if "===BASEDIFF===" in rest:
            branch_diff, master_diff = rest.split("===BASEDIFF===", 1)
        else:
            branch_diff = rest
    return base_commit, branch_diff.strip()[:20000], master_diff.strip()[:20000]


def conflict_dispatch_key(project, branch):
    """What exactly this conflict is: the task branch's own head plus master's head at the moment of
    the attempt - mirrors merge_ask_key()'s own shape, so the same conflict state gets exactly one
    resolver outstanding at a time, and a moved branch or a moved master is a new question.

    Both heads are read here, in the same `--short` form, rather than one of them being handed in by
    the caller: git_finish_branch() itself reads master's head with a plain `rev-parse` (a full
    40-character hash, for its own "did master move" check), and passing that mismatched form into
    this key would make apply_conflict_patch()'s later freshness check compare a full hash against a
    short one and refuse every apply as "master moved" even when it had not.
    """
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    out = _canvas.oh_post("/bash/execute_bash_command",
                  {"command": _git.base_branch_cmd(root) + ('echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"; '
                               'echo "MASTER:$(git -C %s rev-parse --short "$BASE" 2>/dev/null)"'
                               % (root, branch, root)),
                   "timeout": 60}) or {}
    marks = {"ГІЛКА": "", "MASTER": ""}
    for line in str(out.get("stdout") or "").splitlines():
        for mark in marks:
            if line.startswith(mark + ":"):
                marks[mark] = line.split(":", 1)[1].strip()
    return "%s:%s" % (marks["ГІЛКА"] or "?", marks["MASTER"] or "?")


def dispatch_conflict_resolver(cid, project, branch, title, conflict_files, key):
    """Start a fresh, no-topic room to propose a resolution for one project's conflict. Returns its
    id, or None when it could not be started.

    Modeled directly on start_reviewer(): a separate conversation that did not write either side of
    the conflict, and is invisible to the ordinary per-binding poll loop (no_topic=True) - it is
    picked up by collect_conflict_resolutions() the same way a reviewer's verdict is picked up by
    collect_reviewer_verdicts(). Unlike a reviewer it takes no claim on the project either
    (needs_claim=False): it gets its own tree instead, because unlike a reviewer it must edit files.
    """
    row = _records.recall_goal(cid) or {}
    base_commit, branch_diff, master_diff = conflict_context(project, branch)
    brief = CONFLICT_BRIEF % {
        "branch": branch,
        "project": project,
        "base": _git.base_branch_name(project) or "master",
        "files": _common.NL.join("    %s" % f for f in conflict_files) or ("    " + _i18n.tr("undetermined")),
        "objective": " ".join(str(_records.task_objective(row) or "").split())[:1200] or "(no description)",
        "base_commit": base_commit or "?",
        "branch_diff": branch_diff or "(empty)",
        "master_diff": master_diff or "(empty)",
    }
    try:
        conv = _dispatch.start_conversation(brief,
                                  title=("конфлікт: %s" % (title or row.get("title") or cid[:8]))[:60],
                                  projects=[project], tools_profile="lite",
                                  needs_claim=False, reviewer=True,        # a helper that reads a diff: no task, no place
                                  extra_tools=[CONFLICT_TOOL_SPEC],
                                  no_topic=True, role="resolver", task=_dispatch.task_of_room(cid, row),
                                  tier=_ladder.RESOLVER_LANE, of=cid,
                                  before_brief=prepare_conflict_tree(branch))
    except Exception as e:                                        # noqa: BLE001
        _common.log("конфлікт:", "розв'язувача не створив: %s" % str(e)[:120])
        return None
    rcid = conv.get("id") if isinstance(conv, dict) else conv
    if not rcid:
        return None
    # A resolver reads a real diff and proposes a real patch - closer in shape to the independent
    # reviewer than to a cheap classification call, so it runs on a real reasoning-capable tier
    # rather than the cheapest available lane, and on a minimal ("lite") toolset: it only needs a
    # terminal and a file editor, nothing this room would ever call is worth the extra tokens.
    try:
        if not (isinstance(conv, dict) and conv.get("rig_lane") == _ladder.RESOLVER_LANE):
            _dispatch.switch_profile(rcid, _ladder.RESOLVER_LANE)
    except Exception as e:                                        # noqa: BLE001
        _common.log("конфлікт:", "рівень не перемкнувся: %s" % str(e)[:120])
    try:
        fresh = _records.recall_goal(rcid) or {}
        fresh["conflict_of"] = cid
        fresh["conflict_project"] = project
        fresh["conflict_branch"] = branch
        fresh["conflict_key"] = key
        fresh["conflict_started"] = time.time()
        _records.save_goal(rcid, fresh)
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("конфлікт:", "%s читає конфлікт %s/%s" % (str(rcid)[:8], project, branch))
    return rcid


def conflict_tool_call(ev):
    """The resolver's own claim from a tool call: (state, summary), or None."""
    if (ev.get("tool_name") or "") != CONFLICT_TOOL or ev.get("kind") != "ActionEvent":
        return None
    args = ev.get("action") or {}
    if not args.get("state"):
        try:
            args = json.loads((ev.get("tool_call") or {}).get("arguments") or "{}")
        except Exception:                                        # noqa: BLE001
            args = {}
    state = str(args.get("state") or "").strip().lower()
    if state not in ("proposed", "blocked"):
        return None
    return state, str(args.get("summary") or "").strip()[:600]


def conflict_resolver_verdict(rcid):
    """The resolver's own claim: (proposed|blocked|no_verdict|None, the text). None means still
    working - same shape as reviewer_verdict().

    Carries the same rig-bridge-50 guard: a `finished` status arriving before
    `conflict_started + REVIEW_MIN_SECONDS` is not trusted as terminal - a room can report finished
    before it has done any of the work it was asked for, and that is not the same as a real refusal.
    """
    try:
        status = (_canvas.oh_get("/conversations/" + rcid) or {}).get("execution_status")
    except Exception:                                            # noqa: BLE001
        return None, ""
    text = ""
    try:
        text = _room.last_agent_text(rcid) or ""
    except Exception:                                            # noqa: BLE001
        pass
    try:
        evs = _canvas.oh_get("/conversations/%s/events/search" % _canvas.events_target(rcid), limit=40,
                     sort_order="TIMESTAMP_DESC") or {}
        items = evs.get("items") if isinstance(evs, dict) else evs
        for ev in (items or []):
            got = conflict_tool_call(ev)
            if got:
                return got
    except Exception as e:                                        # noqa: BLE001
        _common.log("конфлікт:", "виклик інструмента не прочитався: %s" % str(e)[:100])
    if status == "finished":
        started = None
        try:
            started = float((_records.recall_goal(rcid) or {}).get("conflict_started") or 0) or None
        except Exception:                                        # noqa: BLE001
            started = None
        if started is not None and (time.time() - started) < _config.REVIEW_MIN_SECONDS:
            return None, text
        return "no_verdict", text
    return None, text


def conflict_resolver_patch(rcid, row=None):
    """The resolver's own uncommitted edit, as a unified diff, read from its own working tree.

    `git diff HEAD` rather than a plain `git diff`: the squash it ran already staged everything that
    did not conflict, and a plain worktree-vs-index diff would miss that - HEAD is the base branch's
    own commit, untouched by the squash attempt, so this is the full patch a person applies on top of
    it to land the completed, resolved merge.
    """
    row = row if row is not None else (_records.recall_goal(rcid) or {})
    where = _git.task_home(rcid, row)
    if not where:
        return ""
    out = _canvas.oh_post("/bash/execute_bash_command",
                  {"command": "git -C %s diff HEAD" % where, "timeout": 120}) or {}
    return str(out.get("stdout") or "")


def retire_conflict_resolver(rcid):
    """Remove a resolver conversation whose claim has already been taken, together with its own
    throwaway tree and branch. Mirrors retire_reviewer(), plus the tree cleanup a reviewer never
    needed: a reviewer only reads, this room edits files in a worktree of its own that nothing else
    will ever use again. drop_empty_branch() already refuses (and leaves everything in place) if the
    room somehow committed something despite the brief - never destroys work it is unsure about.
    """
    row = _records.recall_goal(rcid) or {}
    project = row.get("conflict_project")
    branch = row.get("branch")
    if project and branch:
        try:
            note = _git.drop_empty_branch(rcid, projects=[project], branch=branch)
            _common.log("конфлікт:", "%s гілку розв'язувача прибрав: %s" % (str(rcid)[:8], str(note)[:100]))
        except Exception as e:                                    # noqa: BLE001
            _common.log("конфлікт:", "гілку розв'язувача не прибрав: %s" % str(e)[:100])
    for path in ("/conversations/%s/goal/stop", "/conversations/%s/pause"):
        try:
            _canvas.oh_post(path % rcid, {})
        except Exception:                                        # noqa: BLE001
            pass
    try:
        resp = requests.delete(_backend.api_base() + "/conversations/" + str(rcid), timeout=60,
                               headers=_canvas.oh_headers())
        if resp.status_code < 300:
            _common.log("конфлікт:", "розмову %s прибрано - пропозиція вже в записі задачі" % str(rcid)[:8])
    except Exception as e:                                        # noqa: BLE001
        _common.log("конфлікт:", "розмову %s не видалив: %s" % (str(rcid)[:8], str(e)[:80]))


def say_conflict_card(cid, project, branch, entry):
    """Show a proposed conflict resolution, with an apply/reject choice. Modeled on say_verdict()/
    ask_merge(): a summary, the actual patch as a file a person can open, and two buttons whose
    consequence is predictable from the label alone without reading code - rig-bridge-60 closed
    exactly the opposite mistake on the verdict card, and this does not repeat it.
    """
    chat, thread = _notify.conv_target(cid)
    patch = entry.get("patch") or ""
    files = entry.get("files") or []
    path = os.path.join(_config.REVIEW_DIR, "conflict-%s-%s.patch" % (cid[:8], str(project).split("/")[-1]))
    try:
        _fs.atomic_write(path, patch)
    except Exception as e:                                        # noqa: BLE001
        _common.log("конфлікт:", "патч не зберігся у файл: %s" % str(e)[:100])
    if chat is not None:
        try:
            # rig-core-2026-09-29-step-09: through notify's own Transport seam, not `_legacy` - one
            # of the design's own 31 upward Telegram edges (section 3.2), the "merge 1" edge.
            _notify.transport().send_document(chat, path,
                         caption="Пропозиція розв'язання конфлікту - %s, гілка %s" % (project, branch),
                         thread=thread)
        except Exception as e:                                    # noqa: BLE001
            _common.log("конфлікт:", "патч-файл не надіслався: %s" % str(e)[:100])
    body = _common.NL.join([
        "**Конфлікт має пропозицію розв'язання** — проєкт `%s`, гілка `%s`" % (project, branch),
        "",
        "Файли: %s" % (", ".join(files) or "-"),
        "",
        (entry.get("summary") or "").strip()[:1200],
        "",
        "Патч — файлом вище. «Застосувати» завершить злиття цим розв'язанням; «відхилити» лишить усе",
        "так, як і без пропозиції - гілку скинуто й збережено, з поясненням чому.",
    ])
    rows = []
    if _config.REVIEW_URL:
        rows.append([{"text": "переглянути зміни",
                      "url": "%s/?cid=%s" % (_config.REVIEW_URL.rstrip("/"), cid[:8])}])
    rows.append([
        {"text": "застосувати й завершити злиття", "callback_data": "cfapply:" + cid[:8]},
        {"text": "відхилити, лишити гілку", "callback_data": "cfreject:" + cid[:8]},
    ])
    with _notify.notice_as("say_conflict_card"):                  # a decision is asked of the owner: it rings (rigcore.common.noticerules)
        return _notify.say_conv(cid, body, {"inline_keyboard": rows})


def collect_conflict_resolutions():
    """Turn a finished resolver's claim into a card in its task's own topic, and retire the resolver.

    Same shape as collect_reviewer_verdicts(): walks the same kind of record this file already walks
    for reviewers (a goal row naming its parent by a dedicated field), because a resolver is created
    with no_topic=True and is therefore invisible to the ordinary per-binding poll loop.
    """
    acted = 0
    for rcid, row in _records.iter_goals():
        parent = row.get("conflict_of")
        if not parent:
            continue
        if row.get("conflict_taken"):
            continue
        state, spoken = conflict_resolver_verdict(rcid)
        if state is None:
            continue                    # still working - unlike a reviewer, no separate nudge: a
                                         # resolver that hangs simply times out at max_iterations
        project = row.get("conflict_project")
        key = row.get("conflict_key")
        branch = row.get("conflict_branch") or ""
        prow = _records.recall_goal(parent) or {}
        conflicts = dict(prow.get("conflicts") or {})
        entry = dict(conflicts.get(project) or {})
        row["conflict_taken"] = True
        _records.save_goal(rcid, row)
        if entry.get("key") != key:
            # The conflict this resolver was reading is not the one the task record still names (the
            # branch or master moved on since dispatch) - the claim is stale, and saying nothing is
            # more honest than a card about a conflict that no longer exists in this shape.
            _common.log("конфлікт:", "%s: ключ застарів, пропозицію не показую" % str(rcid)[:8])
            retire_conflict_resolver(rcid)
            continue
        if state == "proposed":
            patch = conflict_resolver_patch(rcid, row)
            if not patch.strip():
                entry["state"] = "blocked"
                entry["summary"] = ("сказав «готово», але дифу в робочій теці немає - "
                                    "не довіряю голослівному вердикту")
                _common.log("конфлікт:", "%s: proposed без диффу - вважаю blocked" % str(rcid)[:8])
            else:
                entry["state"] = "proposed"
                entry["patch"] = patch
                entry["summary"] = spoken or "(без опису)"
        else:
            entry["state"] = "blocked"
            entry["summary"] = spoken or "розв'язувач завершився без вердикту"
        conflicts[project] = entry
        prow["conflicts"] = conflicts
        _records.save_goal(parent, prow)
        try:
            if entry["state"] == "proposed":
                say_conflict_card(parent, project, branch, entry)
            else:
                _notify.say_conv(parent, "Розв'язання конфлікту (%s, гілка `%s`) не готове: %s"
                        % (project, branch, entry["summary"][:500]))
        except Exception as e:                                    # noqa: BLE001
            _common.log("конфлікт:", "картку не показав: %s" % str(e)[:100])
        retire_conflict_resolver(rcid)
        acted += 1
    return acted


def _cleanup_merged_branch(cid, project, root, branch, head_now, master_commit):
    """Record a landed merge and clean up its branch/tree. A deliberate duplicate of the tail
    git_finish_branch() already runs after a clean squash merge (worktree remove, branch -D,
    merged_head/merged_commit on the record), not an extraction of it: this task's own scope is the
    conflict path, and refactoring a merge function this delicate for a second caller was judged a
    larger, riskier change than repeating ~15 already-tested lines. If the two drift apart later,
    that is the trade this made - noted here on purpose so it can be found again.
    """
    try:
        done_row = _records.recall_goal(cid) or {}
        done_row["merged"] = True
        done_row["merged_head"] = head_now or _git.branch_head(cid, project)
        done_row["merged_commit"] = master_commit or ""
        _records.save_goal(cid, done_row)
    except Exception as e:                                        # noqa: BLE001
        _common.log("merge:", "запис про злиття не зберігся: %s" % str(e)[:80])
    home = (_records.recall_goal(cid) or {}).get("worktree") or ("%s/%s" % (_config.WORKTREE_ROOT, cid))
    cleanup = []
    if home and not _canvas.stop_before_removal(cid, who="merge-conflict-cleanup"):   # stop-before-remove: never a running room over a deleted tree
        _common.log("merge:", "%s: room %s still running after the stop - its tree is kept" % (project, str(cid)[:8]))
        home = ""                                                 # the branch is deleted below (it refuses while a tree holds it); gc takes the tree
    if home:
        canon = _records.project_on_host(project)
        host_home = _records.worktree_on_host(str(home).rstrip("/"))
        cleanup.append(_git.unlock_tree_script(canon, _records.tree_checkout(host_home, project)).strip())
        cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"
                       % (canon, _records.tree_checkout(host_home, project)))
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: never a
        # bare `git worktree prune` on `canon` - see rigcore.git.safe_prune_command's own docstring.
        cleanup.append(_git.safe_prune_command(canon))
        if host_home.startswith(_config.CANON_ROOT + "/.worktrees/"):
            cleanup.append("rm -f %s/.sk-worktree-* 2>/dev/null || true" % host_home)
            cleanup.append("rmdir %s 2>/dev/null || true" % host_home)
    cleanup.append("git -C %s branch -D %s 2>&1 | tail -1" % (root, branch))
    gone = _canvas.oh_post("/bash/execute_bash_command",
                   {"command": "; ".join(cleanup), "timeout": 90}) or {}
    _common.log("merge:", "%s злито в master патчем, гілка: %s"
        % (project, " ".join(str(gone.get("stdout") or "").split())[:60]))


@_records.rig_step("conflict_patch", ttl_s=1800)
def apply_conflict_patch(cid, project, branch, entry, title):
    """Complete a merge using a resolver's proposed patch, instead of a fresh merge attempt. The
    explicit "apply" step a person takes separately from the resolver's own proposal.

    rig-bridge-2026-09-28: same design `git_finish_branch()` got (rig-bridge-writeup-2026-09-28) -
    the patch is applied in a temporary, detached integration worktree of our own, never the owner's
    main checkout (`root`). Nothing there is switched, reset or stashed to get here. The target then
    advances safely: `git update-ref` (compare-and-swap) when it is not checked out in `root`, or
    `git merge --ff-only` in `root` itself when it is - which lets git refuse, named, only when a
    real uncommitted edit of the owner's overlaps a file the patch (or the task-file move riding
    with it) actually touches, and leaves every non-overlapping local edit untouched.

    Returns (ok, detail, master_commit).
    """
    # The same gate every other merge asks (`git_finish_branch`): this is the second door into the base branch, and a patch
    # applied to a branch whose validate FAILs or whose run is red is exactly the merge the gate exists to refuse.
    allowed, why = _policy.merge_allowed(cid)
    if not allowed:
        return False, ("ворота не пускають: %s. Патч не застосовано. Що робити: виправ назване (зелений прогін, validate без FAIL) "
                       "у гілці й застосуй пропозицію знову, або відхили її - тоді злиття піде звичайним шляхом і скаже, чому стоїть." % why), None
    no_task = _roomtask.merge_refusal(cid, None, branch)       # the same refusal as `git_finish_branch`: a task room with no task merges to nothing named
    if no_task:
        _common.log("merge:", "ERROR %s: patch refused, no task: %s" % (str(cid)[:8], no_task))
        return False, no_task, None
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    canon = _records.project_on_host(project)
    key = entry.get("key") or ""
    branch_head_then, _, master_head_then = key.partition(":")
    # Labeled lines, not position: a `rev-parse` on a branch that vanished between the proposal and
    # this press prints nothing at all rather than an empty line, and reading by position would then
    # silently shift every field one row up - the same `marks` pattern git_finish_branch() uses.
    state = _canvas.oh_post("/bash/execute_bash_command",
                    {"command": _common.NL.join([
                        "export LC_ALL=C",
                        _git.base_branch_cmd(root),
                        'echo "БАЗА:$BASE"',
                        'echo "ГІЛКА:$(git -C %s rev-parse --short %s 2>/dev/null)"' % (root, branch),
                        'echo "MASTER:$(git -C %s rev-parse --short "$BASE" 2>/dev/null)"' % root,
                        'echo "MASTER-ГОЛОВА:$(git -C %s rev-parse "$BASE" 2>/dev/null)"' % root,
                        'echo "ТУТ:$(git -C %s branch --show-current 2>/dev/null)"' % root,
                        'echo "СТАТУС-СТАРТ"',
                        'git -C %s status --porcelain' % root,
                        'echo "СТАТУС-КІНЕЦЬ"',
                        'git -C %s diff --ignore-cr-at-eol --quiet; echo "CRDIFF:$?"' % root,
                        'git -C %s diff --cached --ignore-cr-at-eol --quiet; echo "CRDIFFCACHED:$?"' % root,
                    ]), "timeout": 90}) or {}
    base_name, branch_head_now, master_head_now, master_head_full, here = "", "", "", "", ""
    dirty, crdiff_ok, crdiff_cached_ok, in_status = [], False, False, False
    for line in str(state.get("stdout") or "").splitlines():
        if line.startswith("БАЗА:"):
            base_name = line.split(":", 1)[1].strip()
        elif line.startswith("ГІЛКА:"):
            branch_head_now = line.split(":", 1)[1].strip()
        elif line.startswith("MASTER-ГОЛОВА:"):
            master_head_full = line.split(":", 1)[1].strip()
        elif line.startswith("MASTER:"):
            master_head_now = line.split(":", 1)[1].strip()
        elif line.startswith("ТУТ:"):
            here = line.split(":", 1)[1].strip()
        elif line.strip() == "СТАТУС-СТАРТ":
            in_status = True
        elif line.strip() == "СТАТУС-КІНЕЦЬ":
            in_status = False
        elif line.startswith("CRDIFF:"):
            crdiff_ok = line.split(":", 1)[1].strip() == "0"
        elif line.startswith("CRDIFFCACHED:"):
            crdiff_cached_ok = line.split(":", 1)[1].strip() == "0"
        elif in_status and line.strip():
            dirty.append(line)
    if not base_name or not master_head_full:
        return False, "базової гілки не визначив", None
    # a-room-ends-with-a-card-the-owner-can-open: the button is labelled with the merge target.
    if branch_head_then and branch_head_now and branch_head_then != branch_head_now:
        into = _git.base_branch_name(project) or "master"
        return False, ("гілка зрушила з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "%s» ще раз, це перевірить конфлікт заново" % (branch_head_then, branch_head_now, into)), None
    if master_head_then and master_head_now and master_head_then != master_head_now:
        into = _git.base_branch_name(project) or "master"
        return False, ("%s зрушив з %s на %s відколи розв'язувач це читав - натисни «злити в "
                       "%s» ще раз, це перевірить конфлікт заново" % (into, master_head_then, master_head_now, into)), None
    patch = entry.get("patch") or ""
    if not patch.strip():
        return False, "у пропозиції немає диффу", None
    # CR-only drift (rig-apphost-2026-09-27) is restored first, before anything is measured against
    # it - a stray line-ending rewrite must not itself look like an overlap with the patch, nor like
    # a real refusal at the ff-only step below. A real edit is never touched.
    crlf_note = ""
    if dirty:
        safe, restore_paths = _policy.crlf_only_dirt(dirty, crdiff_ok, crdiff_cached_ok)
        if safe and restore_paths:
            quoted = " ".join(_finish._crlf_sh_quote(p) for p in restore_paths)
            fix = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "export LC_ALL=C; cd %s && git checkout -- %s && git status --porcelain"
                           % (root, quoted), "timeout": 90}) or {}
            still = [ln for ln in str(fix.get("stdout") or "").splitlines() if ln.strip()]
            if still:
                detail = "дерево на %s незакомічене: %s" % (project, ", ".join(d.strip()[:40] for d in still))
                return False, detail, None
            crlf_note = "crlf-only відновлено: %s" % ", ".join(restore_paths)
            dirty = []
        elif safe:
            crlf_note = "лише реген. untracked-файли (CR-only)"
            dirty = []
    ident = "-c user.name=agent -c user.email=agent@local"
    message = _policy.readable_subject(cid, branch, title).replace(chr(34), chr(39))
    cid8 = str(cid)[:8]
    merge_root = "%s/.worktrees/_cfapply-%s" % (_config.CANON_ROOT, cid8)
    merge_checkout = _records.tree_checkout(merge_root, project)

    def _prune_merge_worktree():
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: never a bare
        # `git worktree prune` on `canon` - it is the project's whole registry, shared with every
        # other room's own worktree, not just this apply's own scratch one. See
        # rigcore.git.safe_prune_command's own docstring.
        _canvas.oh_post("/bash/execute_bash_command",
                {"command": "git -C %s worktree remove --force %s 2>&1 | tail -1; %s"
                             % (canon, merge_checkout, _git.safe_prune_command(canon)),
                 "timeout": 90})

    # Step 1 (design): build away from the owner's tree - a fresh, detached worktree of our own,
    # cut from master's current head, under the same rig-owned path family the room worktrees use.
    patch_path = "/tmp/.conflict-apply-%s.patch" % cid8
    b64 = base64.b64encode(patch.encode("utf-8")).decode("ascii")
    build_script = _common.NL.join([
        "export LC_ALL=C",
        "mkdir -p %s" % merge_root,
        "git -C %s worktree remove --force %s >/dev/null 2>&1 || true" % (canon, merge_checkout),
        "git -C %s worktree add --detach %s %s 2>&1 | tail -3" % (canon, merge_checkout, master_head_full),
        'echo "ДОДАВ:$?"',
        "cd %s" % merge_checkout,
        "echo %s | base64 -d > %s" % (b64, patch_path),
        "if git apply --index %s 2>%s.err; then" % (patch_path, patch_path),
        "  git %s commit -q -m \"%s\" -m \"розв'язання конфлікту, гілка %s\" 2>&1 | tail -2"
        % (ident, message, branch),
        '  echo "ЗАСТОСУВАВ:так"',
        "else",
        '  echo "ЗАСТОСУВАВ:ні"',
        "  tail -c 2000 %s.err" % patch_path,
        "fi",
        "rm -f %s %s.err" % (patch_path, patch_path),
    ])
    built = _canvas.oh_post("/bash/execute_bash_command", {"command": build_script, "timeout": 180}) or {}
    btext = str(built.get("stdout") or "") + str(built.get("stderr") or "")
    badd, applied = "", False
    for line in btext.splitlines():
        if line.startswith("ДОДАВ:"):
            badd = line.split(":", 1)[1].strip()
        elif line.startswith("ЗАСТОСУВАВ:"):
            applied = line.split(":", 1)[1].strip() == "так"
    if badd != "0":
        _prune_merge_worktree()
        return False, "інтеграційне дерево не створилось: %s" % " ".join(btext.split())[:180], None
    if not applied:
        _prune_merge_worktree()
        return False, "патч не застосувався: %s" % " ".join(btext.split())[-300:], None
    # The files the patch itself really touches, read off the commit it just made - the same idea
    # git_finish_branch() uses for the merge's own "candidate_files", just built from a diff instead
    # of a branch merge.
    files_out = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": _common.NL.join([
                            "export LC_ALL=C",
                            "git -C %s diff --name-only %s..HEAD" % (merge_checkout, master_head_full),
                            'echo "===СТАТИСТИКА==="',
                            "git -C %s diff --shortstat %s..HEAD" % (merge_checkout, master_head_full),
                        ]), "timeout": 60}) or {}
    files_text, _, patch_diffstat = str(files_out.get("stdout") or "").partition("===СТАТИСТИКА===")
    patch_diffstat = patch_diffstat.strip()
    patch_files = set(ln.strip() for ln in files_text.splitlines() if ln.strip())
    # Design item 4 (same as git_finish_branch): the task file's move to done/ rides in the same
    # integration worktree, before the target ever advances - an overlap on it refuses exactly like
    # any other file the patch touches.
    task_slug = _finish._task_file_slug_for(cid, project)
    if task_slug:
        patch_files.add("docs/TASKS/%s.md" % task_slug)
    real_dirty = _policy.owner_real_dirt(dirty, crdiff_ok, crdiff_cached_ok)
    overlap = sorted(set(real_dirty) & patch_files)
    if overlap:
        # same rule as `git_finish_branch`: machine leftovers are saved as a patch and cleared, the rest names its writer
        writers = _dirt.attribute_dirt(project, root, overlap, cid, branch)
        freed, _kept = _dirt.free_agent_leftovers(project, root, cid, branch, overlap, writers, _dirt.dirt_codes(dirty))
        overlap = sorted(set(overlap) - set(freed))
    if overlap:
        _prune_merge_worktree()
        return False, _dirt.say_dirt(project, writers, overlap[:12]), None
    final_out = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "export LC_ALL=C; git -C %s rev-parse HEAD" % merge_checkout,
                         "timeout": 60}) or {}
    final_sha = str(final_out.get("stdout") or "").strip()
    if not final_sha:
        _prune_merge_worktree()
        return False, "не визначив голову інтеграційного дерева", None
    if task_slug:
        # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: same rationale as
        # `git_finish_branch()`'s own copy of this block - `recall_goal()` is a local read (the
        # bridge's own goal store), not a network call, so this costs nothing extra.
        row_now = _records.recall_goal(cid) or {}
        outcome_text = _outcome.render_outcome_section({
            "how": "merged (conflict resolved by patch)",
            "merged_sha": final_sha,
            "target_branch": base_name,
            "rooms": [str(cid)[:8]] + ([str(row_now.get("inherit_of"))[:8]]
                                       if row_now.get("inherit_of") else []),
            "diffstat": patch_diffstat,
            "review_verdict": row_now.get("review_verdict") or "",
            "reviewer": row_now.get("review_verdict_model") or "",
            "closing_note": row_now.get("outcome_note") or "",
        })
        move_script = _common.NL.join([
            "export LC_ALL=C",
            "cd %s" % merge_checkout,
        ] + _finish._task_close_move_commands(
            task_slug, ident, "file: %s merged, task moved to done/" % task_slug, outcome_text,
            _finish.parents_closed_by(task_slug, merge_checkout)
        ) + [
            'echo "ГОЛОВА2:$(git rev-parse HEAD)"',
        ])
        moved = _canvas.oh_post("/bash/execute_bash_command", {"command": move_script, "timeout": 90}) or {}
        mtext = str(moved.get("stdout") or "") + str(moved.get("stderr") or "")
        for line in mtext.splitlines():
            if line.startswith("ГОЛОВА2:"):
                final_sha = line.split(":", 1)[1].strip() or final_sha
        if "ЗАДАЧА-ПЕРЕНЕСЕНА" in mtext:
            _common.log("merge:", "%s: задачу %s перенесено в done/ (патч, в інтеграційному дереві)" % (project, task_slug))
    # Step 2 (design): advance the target branch safely.
    if here and here != base_name:
        # Not checked out in the owner's tree - nobody's working tree stands on it, so there is
        # nothing to conflict with. A plain compare-and-swap on the ref itself.
        adv = _canvas.oh_post("/bash/execute_bash_command",
                     {"command": "export LC_ALL=C; git -C %s update-ref refs/heads/%s %s %s; echo \"RC:$?\""
                      % (canon, base_name, final_sha, master_head_full), "timeout": 60}) or {}
        atext = str(adv.get("stdout") or "") + str(adv.get("stderr") or "")
        arc = ""
        for line in atext.splitlines():
            if line.startswith("RC:"):
                arc = line.split(":", 1)[1].strip()
        if arc != "0":
            _prune_merge_worktree()
            return False, ("update-ref не пройшов (%s тим часом зрушила?): %s"
                           % (base_name, " ".join(atext.split())[:160])), None
    else:
        # Step 2 (design), normal case: `git merge --ff-only` in the owner's own checkout - git
        # itself refuses when a local uncommitted change touches a file the patch changes, and
        # keeps every non-overlapping local change intact, byte for byte.
        _dirt.record_writes(project, sorted(patch_files), "tool", cid=cid, note="conflict patch fast-forward")

        def _run_ff():
            out = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "export LC_ALL=C; cd %s && git %s merge --ff-only %s 2>&1; echo \"RC:$?\""
                         % (root, ident, final_sha), "timeout": 180}) or {}
            text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
            rc = ""
            for line in text.splitlines():
                if line.startswith("RC:"):
                    rc = line.split(":", 1)[1].strip()
            return rc, text

        frc, ftext = _run_ff()
        # git names the files a local change blocks. What a room or a rig tool left there is saved as a patch and
        # cleared, then the advance is tried once more; a person's change (or one nobody can name) still stops it.
        if frc != "0" and _dirt.clear_blocked(project, root, cid, branch, ftext):
            frc, ftext = _run_ff()
        if frc != "0":
            # Step 3 (design): on this refusal nothing is done - the integration commit is left
            # exactly alone, only the scratch worktree is pruned.
            overlap_files, capture = [], False
            for line in ftext.splitlines():
                if "would be overwritten" in line:
                    capture = True
                    continue
                if capture:
                    stripped = line.strip()
                    if not stripped or stripped.startswith(("Please commit", "Aborting")):
                        capture = False
                        continue
                    overlap_files.append(stripped)
            _prune_merge_worktree()
            if overlap_files:
                detail = _dirt.say_dirt(project, _dirt.attribute_dirt(project, root, overlap_files, cid, branch),
                                        overlap_files)
                return False, detail, None
            return False, "не злилось: %s" % " ".join(ftext.split())[:200], None
    _prune_merge_worktree()
    detail = "застосовано"
    if crlf_note:
        detail = "%s (%s)" % (detail, crlf_note)
    # The patch has landed: nothing from here on may turn that into a failure the caller would retry.
    def _save_record():
        done_row = _records.recall_goal(cid) or {}
        if _finish.record_merge(done_row, cid, project, "conflict-patch", [final_sha], why, "resolver patch"):
            _records.save_goal(cid, done_row)
    _finish.after_merge_landed(project, patch_files, _save_record)
    return True, detail, final_sha[:12]


__all__ = ['prepare_conflict_tree', 'CONFLICT_BRIEF', 'CONFLICT_TOOL', 'CONFLICT_TOOL_SPEC', '_cleanup_merged_branch', 'apply_conflict_patch', 'collect_conflict_resolutions', 'conflict_context', 'conflict_dispatch_key', 'conflict_resolver_patch', 'conflict_resolver_verdict', 'conflict_tool_call', 'dispatch_conflict_resolver', 'retire_conflict_resolver', 'say_conflict_card']
