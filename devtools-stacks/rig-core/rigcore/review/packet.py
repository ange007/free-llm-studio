"""`rigcore.review.packet` - the review packet: everything an agent reviewer would spend its first thirty steps finding out, read once by the rig.

rig-review-2026-10-22-an-efficient-agent-reviewer. Measured over 47 reviewer rooms of 14 days (spend rows by room key): the median review
made 13 model calls, the quarter that did not finish early made 39-112, and the two live second reviews of 2026-10-22 made 58 and 44 on a diff of
4 files (+238/-25) and needed the budget nudges. What those steps did - the few recorded reviews that survive their rooms' deletion are the evidence - was locating files
(`find`, `ls`, a wrong directory), reading the diff in pieces, `cat`-ing the touched files, and looking for how to run the check. All of that is
known to the rig before the reviewer starts, so the rig reads it once and the reviewer reads one file.

The packet is one markdown text: the task (DONE, the files its author may change), the check and its result ON THIS HEAD, the project's own validate and lint
result on this head (`checks_section`: what the gate already measured with the checkers the project declares, none invented), the earlier findings,
the three-dot diff (regenerated files left out, as the brief's own diff line leaves them), and for each changed file its post-change text with line
numbers when it is at most `FILE_FULL_LINES` long - else the hunks with `HUNK_CONTEXT_LINES` lines of context and an outline. It stays under
`PACKET_MAX_CHARS`: the agent's tool output is cut at 30000 characters (`max_message_chars`), and a packet read in one call must not be cut. A
packet at most `PACKET_INLINE_CHARS` long goes into the brief itself; a larger one is written beside the reviewed tree (`<tree root>/REVIEW-PACKET-
<task>-<head>.md`, outside every repository, so no author ever commits it) and the brief names that path. Whatever is written passes
`scrub.mask_known` first, and a file whose path says "secrets" is not shown, only named.

Pure functions (`render_packet`, `check_section`, `prior_section`, `fit_file`, `outline`, `parse_files`) and, below them, the reads and the write
(`read_parts`, `prepare`, `discard_file`), which go through the canvas shell the static review's bundle already uses."""
import base64
import re
import shlex

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.scrub as _scrub
from rigcore import git as _git
import rigcore.review.brief as _brief
import rigcore.review.recheck as _recheck
import rigcore.review.static as _static

# The knobs, as data. One packet read in one tool call: the agent's output cut is 30000 characters (`max_message_chars` in the conversation's
# own llm settings), so the whole packet stays under it with room for the command line.
PACKET_MAX_CHARS = 28000
PACKET_INLINE_CHARS = 6000          # at most this long: in the brief itself, no file
FILE_FULL_LINES = 400               # a changed file this short is shown whole; a longer one as hunks and an outline
HUNK_CONTEXT_LINES = 15             # lines of context round a hunk of a long file
DIFF_MAX_CHARS = 14000              # the diff, before it is cut (a cut diff says how to read the rest)
DIFF_MIN_CHARS = 3000               # the diff is never cut below this to make room for file bodies
LINE_MAX_CHARS = 240                # a longer line (a bundle, a data row) is cut in the numbered text
OUTLINE_MAX = 60                    # entries of a file's outline
CHECK_TAIL_CHARS = 1200             # the tail of a red check's output
LINT_SHOWN = 25                     # lint notes of the changed files shown (the gate keeps 60)
CHECKS_MAX_CHARS = 3500             # the project's validate and lint section, cut here
PACKET_NAME = "REVIEW-PACKET-%s-%s.md"      # task id (8), head (8)
MARK = "@@RIGPKT@@"
# A declaration line in any of the languages the rig's projects use: a function, class, type or test block, or a markdown heading. POSIX ERE, run by `grep -nE`.
OUTLINE_PATTERN = (r"^[[:space:]]*((((export|default|public|private|protected|static|async|abstract|final|pub)[[:space:]]+)*"
                   r"(function|class|interface|enum|trait|def|fn|func|struct|impl|type|const)[[:space:]]+[A-Za-z_$])"
                   r"|#{1,4}[[:space:]]|(describe|it|test)[[:space:]]*\()")
# A path that is a secret by its name: its text is not put in the packet (its diff lines are still masked by `scrub.mask_known`).
WITHHELD_PATH = re.compile(r"(^|/)(\.env(\.[^/]*)?|[^/]*\.(pem|key|p12|pfx|crt)|id_(rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*secrets?[^/]*|\.npmrc|\.netrc|\.pgpass)$",
                           re.I)


def _fence_for(text):
    """The backtick run that can fence `text`: longer than any run inside it."""
    longest = max([len(m) for m in re.findall(r"`+", text)] or [0])
    return "`" * max(3, longest + 1)


def _fenced(text, lang=""):
    fence = _fence_for(text)
    return "%s%s\n%s\n%s" % (fence, lang, text.rstrip("\n"), fence)


def number_lines(text):
    """`text` with its line numbers, a line over `LINE_MAX_CHARS` cut."""
    lines = str(text or "").split("\n")
    if len(lines) > 1 and lines[-1] == "":            # the empty piece after a final newline is no line
        lines.pop()
    return "\n".join("%5d  %s" % (n, ln if len(ln) <= LINE_MAX_CHARS else ln[:LINE_MAX_CHARS] + " [...]") for n, ln in enumerate(lines, 1))


def tail_lines(text, limit):
    """The last `limit` characters of `text`, from a line start."""
    text = str(text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[-limit:]
    return "[...]\n" + cut[cut.find("\n") + 1:] if "\n" in cut else cut


def outline(lines):
    """`[(number, line)]` -> the outline text of a long file: `N: declaration`, at most `OUTLINE_MAX`."""
    shown = ["%5s  %s" % (n, " ".join(str(t).split())[:120]) for n, t in lines[:OUTLINE_MAX]]
    if len(lines) > OUTLINE_MAX:
        shown.append("       ... and %d more declarations" % (len(lines) - OUTLINE_MAX))
    return "\n".join(shown)


# ------------------------------------------------------------------------------------------------------ the task, the check, the findings
def check_section(row, check, expect, head):
    """(text, missing): what the rig measured of the task's check on THIS head, and whether a reviewer has to run it itself.
    A result of an older head is no result (`brief.check_measured`); a red run carries the tail of its output."""
    row = row or {}
    text = _brief.check_result(row, check, expect, head=head)
    measured = _brief.check_measured(row, check, head)
    if measured and check and str(row.get("check_state") or "") == "red" and row.get("check_excerpt"):
        text += "\nOutput, the last lines:\n" + _fenced(tail_lines(row["check_excerpt"], CHECK_TAIL_CHARS))
    elif measured and check:
        text += " A green run keeps no output; the line above is all there is."
    if not measured:
        text += " It has NO result on this head (%s)." % (str(head or "")[:12] or "unknown head")
    return text, not measured


def checks_section(row, head):
    """The project's OWN validate (syntax / type check) and lint result on THIS head, from what the gate already measured (`gate.validate`: the checkers the
    project's files declare - eslint, tsc, phpstan, phpcs, ruff; none is invented), or "" when the gate measured neither. A result recorded on another head is
    said to be no result for this one, as the check's is (`check_section`): a reviewer is never shown a lint of code that has since changed. Lint notes name
    their file and, when the checker gave one, their line, at most `LINT_SHOWN`."""
    row = row or {}
    if not row.get("validate_line") and not row.get("lint_line"):
        return ""
    lines = ["The checks the project itself declares, run by the rig on the changed files (a lint note is a warning, never a finding by itself):"]
    if row.get("validate_line"):
        on_head = bool(head) and str(row.get("validate_head") or "") == str(head)
        lines.append("- validate: %s%s" % (" ".join(str(row["validate_line"]).split())[:300], "" if on_head else " (NOT measured on this head)"))
        if on_head and row.get("validate_excerpt"):
            lines.append(_fenced("\n".join(str(row["validate_excerpt"]).splitlines()[:20])))
    if row.get("lint_line"):
        on_head = bool(head) and str(row.get("lint_head") or "") == str(head)
        lines.append("- lint: %s%s" % (" ".join(str(row["lint_line"]).split())[:300], "" if on_head else " (NOT measured on this head)"))
        notes = [f for f in (row.get("lint_findings") or []) if isinstance(f, dict)] if on_head else []
        for note in notes[:LINT_SHOWN]:
            lines.append("  - %s%s: %s" % (note.get("path") or "?", (":%s" % note["line"]) if note.get("line") else "", " ".join(str(note.get("what") or "").split())[:200]))
        if len(notes) > LINT_SHOWN:
            lines.append("  - ... and %d more" % (len(notes) - LINT_SHOWN))
    return "\n".join(lines)[:CHECKS_MAX_CHARS]


def prior_section(prior):
    """The earlier findings of this task, one per line, or ""."""
    prior = [f for f in (prior or []) if isinstance(f, dict)]
    return _recheck.prior_text(prior) if prior else ""


# ------------------------------------------------------------------------------------------------------ one file's text, at the size it can have
def fit_file(info, room):
    """(block, mode): the packet text of one changed file within `room` characters. `info` is {path, lines, full, hunks, outline, binary, withheld}.
    The best that fits, in this order: `full` (every line, numbered), `hunks` (the diff with context, and the outline), `outline`, `named`."""
    path, lines = info["path"], info.get("lines") or 0
    if info.get("binary"):
        return "### %s\n(binary: not shown)" % path, "named"
    if info.get("withheld"):
        return "### %s\n(a secrets file by its name: its text is not shown; its diff is above, masked)" % path, "named"
    candidates = []
    if info.get("full") is not None:
        candidates.append(("full", "### %s (whole file, %d lines)\n%s" % (path, lines, _fenced(number_lines(info["full"])))))
    if info.get("hunks"):
        body = "### %s (%d lines; the changed hunks with %d lines of context, then the outline)\n%s" % (
            path, lines, HUNK_CONTEXT_LINES, _fenced(info["hunks"].strip("\n"), "diff"))
        if info.get("outline"):
            body += "\nOutline:\n" + _fenced(outline(info["outline"]))
        candidates.append(("hunks", body))
    if info.get("outline"):
        candidates.append(("outline", "### %s (%d lines; too big to show - outline only; read a part with `sed -n 'A,Bp'`)\n%s" % (
            path, lines, _fenced(outline(info["outline"])))))
    for mode, block in candidates:
        if len(block) <= room:
            return block, mode
    return "### %s (%d lines; no room in the packet - read it with `git show BRANCH:%s`)" % (path, lines, path), "named"


def parse_files(out):
    """`read_parts`'s one shell answer -> [{path, lines, full, hunks, outline, binary}]."""
    files, cur, part = [], None, None
    lines = str(out or "").split("\n")
    if lines and lines[-1] == "":              # the empty piece after the last newline is no line
        lines.pop()
    for raw in lines:
        if raw.startswith(MARK + " "):
            word, _, rest = raw[len(MARK) + 1:].partition(" ")
            if word == "FILE":
                cur = {"path": rest, "lines": 0, "full": None, "hunks": "", "outline": [], "binary": False, "withheld": False}
                files.append(cur)
                part = None
            elif cur is not None and word == "BINARY":
                cur["binary"] = True
            elif cur is not None and word == "LINES":
                cur["lines"] = int(rest) if rest.strip().isdigit() else 0
            elif cur is not None and word in ("FULL", "HUNKS", "OUTLINE"):
                part = word
                cur["full"] = "" if word == "FULL" else cur["full"]
            continue
        if cur is None or part is None:
            continue
        if part == "FULL":
            cur["full"] += raw + "\n"
        elif part == "HUNKS":
            cur["hunks"] += raw + "\n"
        elif part == "OUTLINE":
            num, sep, text = raw.partition(":")
            if sep and num.strip().isdigit():
                cur["outline"].append((int(num), text))
    for item in files:
        if item["full"] is not None:
            item["full"] = item["full"][:-1] if item["full"].endswith("\n") else item["full"]
    return files


# ------------------------------------------------------------------------------------------------------ the whole text
def render_packet(facts, limit=PACKET_MAX_CHARS):
    """The packet text. `facts`: branch, base, head, done, check_text, check_missing, files (the task's), prior (text), regenerated, and `parts` -
    one per project: {project, diff, diff_cut, files: [info of `fit_file`]}. Everything but the file bodies is written first; the diff is cut
    (never under `DIFF_MIN_CHARS`) when that alone is over `limit`; the file bodies then take what is left, the smallest first, each at the
    best size that still fits."""
    parts = facts.get("parts") or []
    head = str(facts.get("head") or "")
    top = ["# Review packet",
           "Branch `%s` against `%s`, head %s. Everything below was read by the rig; the line numbers are those of the branch's files." % (
               facts.get("branch"), facts.get("base"), head[:12] or "unknown"),
           "", "## Task", facts.get("done") or "(no acceptance recorded)", "", "## Check",
           facts.get("check_text") or "(the task declares no check)"]
    if facts.get("checks"):
        top += ["", "## The project's own validate and lint on the changed files", facts["checks"]]
    if facts.get("files"):
        top += ["", "## Files the task allows its author to change", ", ".join(str(f) for f in facts["files"])]
    if facts.get("prior"):
        top += ["", "## Earlier findings of this task", facts["prior"]]
    if facts.get("regenerated"):
        shown = list(facts["regenerated"])
        top += ["", "## Regenerated files (left out, never read)", ", ".join(shown[:12]) + (" and %d more" % (len(shown) - 12) if len(shown) > 12 else "")]
    top_text = "\n".join(top)

    def diff_block(part, cap):
        text = str(part.get("diff") or "")
        cut = bool(part.get("diff_cut"))
        if len(text) > cap:
            text, cut = text[:cap].rsplit("\n", 1)[0], True
        label = "## Diff%s" % (" of %s" % part["project"] if len(parts) > 1 else "")
        if not text.strip():
            return label + "\n(empty: nothing but regenerated files changed)"
        note = "\n[cut: the rest of the diff is not here - read it with `git diff` for the named files]" if cut else ""
        return label + "\n" + _fenced(text, "diff") + note
    diff_cap = DIFF_MAX_CHARS
    blocks = [diff_block(p, diff_cap) for p in parts]
    fixed = len(top_text) + sum(len(b) + 2 for b in blocks)
    while fixed > limit - 600 and diff_cap > DIFF_MIN_CHARS:
        diff_cap = max(DIFF_MIN_CHARS, diff_cap - 1500)
        blocks = [diff_block(p, diff_cap) for p in parts]
        fixed = len(top_text) + sum(len(b) + 2 for b in blocks)
    room = max(limit - fixed, 0)
    # the smallest file first: a short file shown whole beats a long one shown whole
    order = sorted(((p_i, f_i) for p_i, p in enumerate(parts) for f_i in range(len(p.get("files") or []))),
                   key=lambda ix: len(parts[ix[0]]["files"][ix[1]].get("full") or "") or 10 ** 9)
    placed = {}
    for p_i, f_i in order:
        info = parts[p_i]["files"][f_i]
        block, mode = fit_file(info, room - 2)
        placed[(p_i, f_i)] = (block, mode)
        room -= len(block) + 2
    out = [top_text]
    for p_i, part in enumerate(parts):
        out += ["", blocks[p_i]]
        shown = [placed[(p_i, f_i)] for f_i in range(len(part.get("files") or []))]
        if shown:
            out += ["", "## Changed files%s" % (" of %s" % part["project"] if len(parts) > 1 else "")]
            for block, _mode in shown:
                out += ["", block]
    return "\n".join(out).strip() + "\n"


def modes_of(text):
    """{path: mode} of a rendered packet, for a test or a log: `whole`, `hunks`, `outline` or `named`."""
    found = {}
    for m in re.finditer(r"^### (\S+)(?: \((.*)\))?$", str(text or ""), re.M):
        label = m.group(2) or ""
        found[m.group(1)] = ("whole" if label.startswith("whole file") else "hunks" if "changed hunks" in label
                             else "outline" if "outline only" in label else "named")
    return found


# ------------------------------------------------------------------------------------------------------ the reads
def _span(branch, since=None):
    return '"%s".."%s"' % (since, branch) if since and re.fullmatch(r"[0-9a-fA-F]{7,40}", str(since)) else _git.diff_range(branch)


def files_script(project, branch, paths, since=None):
    """The one shell script that reads every path's text at `branch`: per file, a binary mark, its line count, and its whole text when it is at most
    `FILE_FULL_LINES` long, else its hunks with context and its outline. The answer is `parse_files`'s."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    span = _span(branch, since)
    q = shlex.quote
    lines = [_git.base_branch_cmd(root).rstrip("\n"), "root=" + q(root), "branch=" + q(branch)]
    for path in paths:
        p = q(path)
        lines += [
            'echo "%s FILE "%s' % (MARK, p),
            'if git -C "$root" diff --numstat %s -- %s 2>/dev/null | head -1 | cut -f1 | grep -qx -- -; then echo "%s BINARY"; else' % (span, p, MARK),
            '  n=$(git -C "$root" show "$branch":%s 2>/dev/null | wc -l); echo "%s LINES $n"' % (p, MARK),
            '  if [ "$n" -le %d ]; then echo "%s FULL"; git -C "$root" show "$branch":%s 2>/dev/null' % (FILE_FULL_LINES, MARK, p),
            '  else echo "%s HUNKS"; git -C "$root" diff -U%d --no-renames %s -- %s 2>/dev/null | head -c %d; echo' % (
                MARK, HUNK_CONTEXT_LINES, span, p, DIFF_MAX_CHARS),
            '    echo "%s OUTLINE"; git -C "$root" show "$branch":%s 2>/dev/null | grep -nE %s | head -n %d; fi' % (
                MARK, p, q(OUTLINE_PATTERN), OUTLINE_MAX + 1),
            "fi"]
    return "\n".join(lines) + "\n"


def read_parts(cid, projects, branch, since=None):
    """[{project, diff, diff_cut, files: [...], generated}] for each project: the diff (`static._branch_diff_and_files`, regenerated files left out) and
    the text of each added or modified file in one more shell call. A project that cannot be read is left out."""
    parts = []
    for project in (projects or []):
        info = {}
        diff, touched = _static._branch_diff_and_files(cid, project, branch, cap_chars=DIFF_MAX_CHARS, since=since, info=info)
        files = []
        if touched:
            try:
                out = _canvas.oh_post("/bash/execute_bash_command", {"command": files_script(project, branch, touched, since), "timeout": 150}) or {}
            except Exception as e:                                # noqa: BLE001
                _common.log("review packet:", "%s: the files could not be read: %s" % (project, str(e)[:100]))
                out = {}
            files = parse_files(out.get("stdout") or out.get("output") or "")
            for item in files:
                item["withheld"] = bool(WITHHELD_PATH.search(item["path"]))
                if item["withheld"]:
                    item.update(full=None, hunks="", outline=[])
        if diff or files:
            parts.append({"project": project, "diff": diff, "diff_cut": bool(info.get("cut")), "files": files,
                          "generated": list(info.get("generated") or [])})
    return parts


def secrets_in_force():
    """The values this process holds that must never reach a packet (the gateway key, the bot token, the webhook token)."""
    return [getattr(_config, name, "") for name in ("LITELLM_KEY", "TOKEN", "WEBHOOK_TOKEN", "DB_RESET_TOKEN")]


def mask_secrets(text):
    """`text` through the masking guards: `scrub.mask_known` (the secrets in force, a bot token, a long `sk-` key) and the shapes the commit gate
    refuses (`git.SECRET_SHAPES`: provider keys, a private key's header)."""
    out = _scrub.mask_known(text, secrets_in_force())
    for shape in _git.SECRET_SHAPES:
        out = re.sub(shape, _scrub.MASK, out)
    return out


def build_text(row, branch, base, head, done, check, expect, files, recheck=None, parts=None, limit=PACKET_MAX_CHARS):
    """(text, check_missing) for one task from what `read_parts` read: the render of `facts`, masked."""
    check_text, missing = check_section(row, check, expect, head)
    parts = parts or []
    prior = (recheck or {}).get("prior") if recheck else (row or {}).get("review_findings")
    regenerated = [p for part in parts for p in (part.get("generated") or [])]
    facts = {"branch": branch, "base": base, "head": head, "done": done, "check_text": check_text, "files": list(files or []),
             "prior": prior_section(prior), "regenerated": regenerated, "parts": parts, "checks": checks_section(row, head)}
    return mask_secrets(render_packet(facts, limit)), missing


# ------------------------------------------------------------------------------------------------------ the delivery
def packet_path(home, cid, head):
    """Where a packet that does not fit the brief is written: beside the reviewed tree (its parent directory), outside every repository."""
    parent = str(home or "").rstrip("/").rsplit("/", 1)[0]
    return "%s/%s" % (parent, PACKET_NAME % (str(cid)[:8], str(head or "")[:8] or "nohead")) if parent else ""


def write_file(path, text):
    """Write `text` at `path` through the canvas shell (base64: no quoting of the text), world-readable. True when it is there."""
    if not path:
        return False
    q = shlex.quote
    script = "mkdir -p %s && printf %%s %s | base64 -d > %s && chmod 644 %s && echo RIG_PACKET:ok" % (
        q(path.rsplit("/", 1)[0]), q(base64.b64encode(text.encode("utf-8")).decode("ascii")), q(path), q(path))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("review packet:", "the file was not written: %s" % str(e)[:100])
        return False
    return "RIG_PACKET:ok" in str(out.get("stdout") or out.get("output") or "")


def discard_file(path):
    """Remove a packet file once its reviewer is retired. Best effort."""
    if not path or not re.search(r"/REVIEW-PACKET-[0-9a-f]{8}-[0-9a-z]{1,8}\.md$", path):
        return False
    try:
        _canvas.oh_post("/bash/execute_bash_command", {"command": "rm -f -- %s" % shlex.quote(path), "timeout": 30})
    except Exception:                                             # noqa: BLE001
        return False
    return True


def prepare(cid, row, projects, branch, base, head, home, done, check="", expect="", files=(), recheck=None):
    """The packet of this review, delivered: `{"text", "path", "inline", "chars", "check_missing", "head"}`, or None when it could not be made
    (the brief then keeps its own reading rules). Inline (`path` ""): the text is small enough for the brief. Otherwise it is written at
    `packet_path` and the brief names that path; a failed write is no packet. Never raises."""
    try:
        parts = read_parts(cid, projects, branch, since=(recheck or {}).get("since"))
        if not parts:
            return None
        text, missing = build_text(row, branch, base, head, done, check, expect, files, recheck=recheck, parts=parts)
        packet = {"text": text, "path": "", "inline": len(text) <= PACKET_INLINE_CHARS, "chars": len(text), "check_missing": missing,
                  "head": str(head or "")}
        if packet["inline"]:
            return packet
        path = packet_path(home, cid, head)
        if not write_file(path, text):
            return None
        packet["path"] = path
        return packet
    except Exception as e:                                        # noqa: BLE001
        _common.log("review packet:", "%s: no packet - %s" % (str(cid)[:8], str(e)[:120]))
        return None


__all__ = ["CHECKS_MAX_CHARS", "LINT_SHOWN", "checks_section", "CHECK_TAIL_CHARS", "DIFF_MAX_CHARS", "FILE_FULL_LINES", "HUNK_CONTEXT_LINES", "OUTLINE_PATTERN", "PACKET_INLINE_CHARS", "PACKET_MAX_CHARS",
           "WITHHELD_PATH", "build_text", "check_section", "discard_file", "files_script", "fit_file", "read_parts", "mask_secrets", "modes_of",
           "number_lines", "outline", "packet_path", "parse_files", "prepare", "prior_section", "render_packet", "tail_lines", "write_file"]
