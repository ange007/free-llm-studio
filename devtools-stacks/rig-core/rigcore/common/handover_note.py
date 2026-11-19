"""`rigcore.common.handover_note` - the handover note of a clean round, as pure rules (no I/O, HOST_SAFE).

rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices, stage s4. A clean round
starts in a fresh room; the note is all that room knows. Three parts: the prompt for ONE completion on a
strong gateway lane (`build_prompt`), the check that keeps only what can be verified (`parse_reply`,
`file_mentions`, `verify_lines`), and the note itself (`render_note`), at most `NOTE_TOKENS` tokens.

Facts never come from the model: the task, the open findings and the round history are copied from the
goal record. The model only adds "what was tried" and a "do not" list; a line of either that names a file
absent from the branch is dropped. `rule_note` is the same note built with no model at all.
"""
import json
import re

NOTE_TOKENS = 2000
CHARS_PER_TOKEN = 4
NOTE_CHARS = NOTE_TOKENS * CHARS_PER_TOKEN
FILE_EXTS = ("php", "py", "js", "jsx", "ts", "tsx", "mjs", "vue", "json", "md", "yml", "yaml", "xml", "lock",
             "sh", "css", "scss", "html", "sql", "txt", "toml", "ini", "twig")
_FILE_RE = re.compile(r"(?<![\w./-])([\w][\w./-]*\.(?:%s))\b" % "|".join(FILE_EXTS))
# Always in the note, whatever the model says: the three things the rig itself measured rounds worse for.
STANDING_DO_NOT = (
    "Do not delete or empty test files.",
    "Do not touch files outside the task and the findings below.",
    "Do not add a dependency that is not in the lock file.",
)


def est_tokens(text):
    return (len(str(text or "")) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def file_mentions(text):
    """File paths a line names (`app/Foo.php`, `Foo.php`), in order, without repeats."""
    seen, out = set(), []
    for m in _FILE_RE.finditer(str(text or "")):
        p = m.group(1).strip(".")
        if p and p not in seen:
            seen.add(p)
            out.append(p)
    return out


def verify_lines(lines, exists):
    """(kept, dropped): a line naming any file that `exists(path)` denies is dropped. A line naming no file stays."""
    kept, dropped = [], []
    for line in lines:
        (dropped if any(not exists(p) for p in file_mentions(line)) else kept).append(line)
    return kept, dropped


def clean_lines(value, limit=8, width=240):
    """A model's list of strings -> short, single-line, non-empty strings; anything else -> []."""
    if isinstance(value, str):
        value = [value]
    out = []
    for item in value if isinstance(value, (list, tuple)) else []:
        text = " ".join(str(item or "").split())
        if text:
            out.append(text[:width])
    return out[:limit]


def parse_reply(text):
    """The model's JSON answer -> {"tried": [...], "do_not": [...]} or None when it is not usable JSON."""
    body = str(text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", body, re.S)
    if fence:
        body = fence.group(1).strip()
    if not body.startswith("{"):
        start, end = body.find("{"), body.rfind("}")
        if start < 0 or end <= start:
            return None
        body = body[start:end + 1]
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    out = {"tried": clean_lines(data.get("tried")), "do_not": clean_lines(data.get("do_not"), limit=6)}
    return out if (out["tried"] or out["do_not"]) else None


def finding_lines(findings, limit=12, width=300):
    """Open review findings, verbatim from the goal record, one line each."""
    out = []
    for f in (findings or [])[:limit]:
        where = str((f or {}).get("where") or "").strip()
        what = cut_words((f or {}).get("what"), width)
        if what:
            out.append((where + " - " if where else "") + what)
    return out


def regression_lines(events, limit=3, width=240):
    """`round_regressions` of the goal record -> "round N was worse than round M: reasons" lines."""
    out = []
    for e in (events or [])[-limit:]:
        why = "; ".join(str(r) for r in (e.get("reasons_en") or e.get("reasons") or []))[:width]
        out.append("round %s was worse than round %s: %s" % (e.get("round"), e.get("best_round"), why))
    return out


def round_lines(row, limit=5):
    """What the rounds measured, from `round_snapshots` and `fix_rounds_history`: facts only."""
    out = []
    for s in (row.get("round_snapshots") or [])[-limit:]:
        out.append("round %s: %s%s" % (s.get("round"), s.get("line") or "not measured",
                                       " (rolled back as worse)" if s.get("worse") else ""))
    for h in (row.get("fix_rounds_history") or [])[-limit:]:
        out.append("fix round %s: lane %s, model %s" % (h.get("round"), h.get("lane") or "the same",
                                                        h.get("model") or "?"))
    return out


def build_prompt(row, findings, extra_lines=()):
    """(system, user) for the single completion. The user part is facts from the record; the model is asked
    for JSON with `tried` and `do_not` only, so it has nothing to invent a finding with."""
    system = ("You write a short handover for an engineer who takes over a coding task in a fresh session. "
              "Use ONLY the facts given. Never invent file paths, test names or findings. Answer with one JSON "
              "object and nothing else: {\"tried\": [up to 6 short lines: what earlier rounds already did or "
              "attempted and how it ended], \"do_not\": [up to 5 short lines: concrete things the new engineer "
              "must not do, learned from the rounds below]}. Each line under 200 characters.")
    task = str(row.get("task_block") or "").strip() or ("TASK: " + " ".join(
        str(row.get("objective") or row.get("task") or row.get("title") or "").split())[:2500])
    parts = [task, "BRANCH: " + str(row.get("branch") or "")]
    if row.get("test_line"):
        parts.append("LAST RUN: " + " ".join(str(row.get("test_line")).split())[:200])
    for title, lines in (("ROUNDS", round_lines(row)), ("OPEN FINDINGS", finding_lines(findings)),
                         ("WORSE ROUNDS", regression_lines(row.get("round_regressions"))),
                         ("OTHER", list(extra_lines))):
        if lines:
            parts.append(title + ":\n" + "\n".join("- " + line for line in lines))
    return system, "\n\n".join(parts)


def _section(title, lines, budget):
    """`title` + bullet lines that fit `budget` characters, first lines first."""
    if not lines:
        return ""
    out, used = [title], len(title)
    for line in lines:
        room = budget - used - 3
        if room < 20:
            break
        line = cut_words(line, room) if len(line) > room else line
        out.append("- " + line)
        used += len(line) + 3
    return "\n".join(out) if len(out) > 1 else ""


def render_note(row, findings, tried=(), do_not=(), branch="", checkpoint=""):
    """The handover note, at most `NOTE_CHARS` characters (`NOTE_TOKENS` tokens). Sections, in the order they
    are cut last to first: task, open findings, do-not list, what was tried, worse rounds."""
    # rig-prompts-2026-10-04 (R10): the task section is the task block (TASK / DONE WHEN / FILES), never the
    # objective, which used to hold nothing but stacked fix rounds.
    task = str(row.get("task_block") or "").strip() or ("TASK: " + " ".join(
        str(row.get("objective") or row.get("task") or row.get("title") or "").split()))
    do = list(STANDING_DO_NOT) + [d for d in do_not if d not in STANDING_DO_NOT]
    head = "This is a clean round: you continue earlier work in a new conversation. Everything you need is below."
    tail = ("Task branch: `%s`%s. It is checked out in your tree. Read the state from the repository "
            "(`git log`, `git diff`); do not re-plan finished work." %
            (branch or row.get("branch") or "?", (", checkpoint commit %s" % str(checkpoint)[:7]) if checkpoint else ""))
    blocks = [head, "## Task\n" + task[:2200],
              _section("## Open review findings", finding_lines(findings), 2400),
              _section("## Do not", do, 900),
              _section("## Already tried", list(tried), 1300),
              _section("## Worse rounds", regression_lines(row.get("round_regressions")), 500)]
    body = "\n\n".join(b for b in blocks if b)
    return body[:NOTE_CHARS - len(tail) - 2] + "\n\n" + tail


def heir_sections(findings, branch="", ahead=None):
    """What a ceiling-handover heir must read in its FIRST message besides the task: the open review findings (file:line and
    what, verbatim from the record) and the branch's state. Measured 2026-10-06: an heir that got neither asked twice "please give
    me the files", and the review brief reached it 2h33m later. "" when there is nothing to add."""
    state = branch_state_line(branch, ahead) if branch else ""
    return "\n\n".join(part for part in (_section("## Open review findings (fix these first)", finding_lines(findings), 2400), state) if part)


def branch_state_line(branch, ahead=None):
    """The one sentence of where a task branch stands against its base - an heir's brief and a continued dispatch's say it in these words."""
    said = ("" if ahead is None else ", the branch is missing in the project" if ahead < 0     # `branch_load`: -1 is "no such branch"
            else ", %d commit%s ahead of the base" % (ahead, "" if ahead == 1 else "s"))
    return "Branch state: `%s`%s." % (branch, said)


def _work_lines(work, subjects=12, files=40):
    """The commits (newest first) and the changed files of `work` (`basebranch.branch_work`), as the brief's lines; [] for none. Bounded (F3):
    a long-lived branch would otherwise dump every commit subject and file name into every cut stage's brief (`burned_sections`, `branch_holds`)
    with no cap - the stage body is written straight to the task file and is not token-cut the way the heir note is. The first `subjects` commits
    and `files` files stand; the rest are named by count, like `finding_lines` caps the findings."""
    out = []
    got = [str(s) for s in (work or {}).get("subjects") or [] if str(s).strip()]
    shown = [cut_words(s, 200) for s in got[:subjects]]
    if shown:
        line = "Its commits, newest first:\n" + "\n".join("- " + s for s in shown)
        if len(got) > len(shown):
            line += "\n(and %d more)" % (len(got) - len(shown))
        out.append(line)
    names = [str(n) for n in (work or {}).get("files") or [] if str(n).strip()]
    if names:
        more = int((work or {}).get("more") or 0)
        shown_names = names[:files]
        if len(names) > len(shown_names):
            more += len(names) - len(shown_names)
        out.append("Files its commits change: " + ", ".join("`%s`" % n for n in shown_names) + (" and %d more" % more if more > 0 else "") + ".")
    return out


def branch_holds(branch, work, findings=(), source=""):
    """What a room that continues a branch with work on it reads first: where the branch stands (`branch_state`), what its commits and
    changed files are (`work`: `basebranch.branch_work`'s answer, None when git could not say), what the review asked (the open `findings` of the
    earlier room `source`) and what is left. Measured 2026-10-22: room 3059ae98 read a brief for an empty branch, with the findings at its very end,
    and spent 281 actions on reading with no edit. "" when `branch` is empty."""
    if not branch:
        return ""
    work = work or {}
    parts = ["## The branch already holds part of this task (read this first)",
             branch_state_line(branch, work.get("ahead") if work else None)] + _work_lines(work)
    asked = _section("## What the review of the earlier room %s asked (open, fix these first)" % str(source)[:8], finding_lines(findings), 2400) if findings else ""
    if asked:
        parts.append(asked)
    parts.append("What is left is the task minus this: check each step of the plan below against these files before you do it, and do only what the branch does not have."
                 if not asked else "Everything else of the plan below is on the branch already unless the findings say otherwise: check a step against these files before you do it.")
    return "\n\n".join(parts)


def burned_sections(task, branch, work, findings=(), source="", kept=""):
    """What every stage cut from `task` after its rooms burned (owner, 2026-10-24) carries in its body, so its room does not start blind: the
    branch those rooms left (`branch_state_line`; its commits and files from `work`, `basebranch.branch_work` of that branch) and the open findings
    of the newest rejected room `source`. The branch is not merged and the stage starts from the base: it is there to read and take from. `kept`
    is the newest checkpoint head of that room the branch does not contain (`checkpointref.off_branch`: work a round reset or a lost tree left
    only under `refs/rig/checkpoint/<cid>/<n>`); it is named so the stage can `git show` it. "" when the rooms left no branch, finding or head."""
    asked = _section("## What the review of room %s asked (the cut task's last rejection: do not repeat it)" % str(source)[:8],
                     finding_lines(findings), 2400) if findings else ""
    if not branch and not asked and not kept:
        return ""
    parts = ["## What the rooms of %s left before this cut" % task]
    if kept:
        parts.append("Work of the room %s that its branch does not hold is kept at commit `%s` (ref `refs/rig/checkpoint/%s/`): read it with `git show %s` "
                     "and `git diff <base>..%s`, and take what fits this stage." % (str(source)[:8], str(kept)[:12], source or "<room>", str(kept)[:12], str(kept)[:12]))
    if branch:
        work = work or {}
        parts.append(branch_state_line(branch, work.get("ahead") if work else None)
                     + " It is not merged: this stage starts from the base - read the branch (`git log`, `git show`) and take what fits this stage.")
        parts += _work_lines(work)
    if asked:
        parts.append(asked)
    return "\n\n".join(parts)


def cut_words(text, width):
    """`text` on one line, at most `width` characters, cut at a word boundary with an ellipsis (never inside a word)."""
    text = " ".join(str(text or "").split())
    if len(text) <= width:
        return text
    head = text[:max(width - 1, 0)]
    if width > 0 and not text[width - 1].isspace() and " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,;:-") + "…"


def attempt_sections(findings, source="", continued=False):
    """What a NEW room of a task (a dispatch, not an heir) reads after its brief: the findings the review gave the task's last
    rejected room (`parked.carried_findings`). On that room's own branch (`continued`) they are open work; on a fresh branch they
    are the mistakes not to repeat. Measured 2026-10-10: pie-js-24-s18's fourth attempt was rejected for the third attempt's
    findings, which nobody had told it. "" when there are none."""
    if continued:
        title = "## Open review findings of the earlier room %s on this branch (fix these first)" % str(source)[:8]
    else:
        title = ("## The review rejected the earlier room %s of this task for these (its branch is not continued - "
                 "do not repeat them)" % str(source)[:8])
    return _section(title, finding_lines(findings), 2400)


def rule_note(row, findings, branch="", checkpoint=""):
    """The note with no model: task + open findings + `round_regressions` + the standing do-not list."""
    return render_note(row, findings, tried=round_lines(row), do_not=(), branch=branch, checkpoint=checkpoint)


__all__ = ["CHARS_PER_TOKEN", "FILE_EXTS", "NOTE_CHARS", "NOTE_TOKENS", "STANDING_DO_NOT", "attempt_sections", "branch_holds", "burned_sections", "branch_state", "build_prompt", "cut_words",
           "clean_lines", "est_tokens", "file_mentions", "finding_lines", "parse_reply", "regression_lines",
           "heir_sections", "render_note", "round_lines", "rule_note", "verify_lines"]
