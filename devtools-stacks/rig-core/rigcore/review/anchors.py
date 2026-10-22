"""`rigcore.review.anchors` - the rules a review's findings pass before they reach the author.

rig-bridge-2026-10-03-the-reviewer-is-the-authors-model, s2. A finding must name `file:line` inside the diff, be
`blocker` or `major`, and not be style alone; at most `MAX_FINDINGS` are kept, blockers first. Everything else is
dropped by rule and counted, so a reviewer's noise costs the author nothing and the drop is still measurable.
Pure functions, no I/O.
"""
import re

from rigcore import findings as _findings

MAX_FINDINGS = 5
KEEP_SEVERITIES = _findings.BLOCKING        # the rest (minor, and a reviewer's improvements) is dropped here and kept by `review.improvements`
SEVERITY_ALIAS = {"блокер": "blocker", "важливе": "major", "дрібне": "minor", "nit": "minor"}

_FILE_RE = re.compile(r"^\+\+\+ (?:b/)?(.+?)\s*$")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_WHERE_RE = re.compile(r"^`?(?P<path>[^\s:`#]+?)(?:[:#]L?(?P<a>\d+)(?:\s*[-,]\s*L?(?P<b>\d+))?(?::\d+)?)?`?(?:\s.*)?$")
_STYLE_RE = re.compile(r"\b(style|stylistic|naming|rename|formatting|whitespace|indent\w*|typo|spelling|comments?|"
                       r"docstrings?|readab\w*|nit\w*|cosmetic|lint\w*|trailing|import order|line length|"
                       r"could be (?:better|cleaner|simpler|nicer)|prefer|consider)\b", re.I)
_BUG_RE = re.compile(r"\b(bug|crash\w*|break\w*|broken|fail\w*|wrong|incorrect|error\w*|exception|null|undefined|"
                     r"leak\w*|injection|race|security|data loss|regress\w*|missing|never|infinite|deadlock|"
                     r"overflow|unsafe|vulnerab\w*|corrupt\w*|loses?|drops?)\b", re.I)


def diff_lines(diff_text):
    """{path: set of new-side line numbers inside a hunk} from a unified diff. A hunk with no new lines
    (a pure deletion) contributes its anchor line."""
    out, path = {}, None
    for line in str(diff_text or "").splitlines():
        found = _FILE_RE.match(line)
        if found:
            path = None if found.group(1) == "/dev/null" else found.group(1)
            if path:
                out.setdefault(path, set())
            continue
        hunk = _HUNK_RE.match(line)
        if hunk and path:
            start = int(hunk.group(1))
            length = int(hunk.group(2)) if hunk.group(2) is not None else 1
            out[path].update(range(start, start + max(length, 1)))
    return out


_GIT_FILE_RE = re.compile(r"^diff --git a/(.+?) b/(.+?)\s*$")


def diff_files(diff_text):
    """Every path the diff touches, a deleted file and a renamed one included (`diff_lines` has no entry for a file
    with no new side). A finding about a deleted file cannot name a line, but it can name the file."""
    out = set()
    for line in str(diff_text or "").splitlines():
        found = _GIT_FILE_RE.match(line)
        if found:
            out.update(found.groups())
    return out


def names_a_diff_file(where, files):
    """Whether `where` (with or without a line) names a file of the diff, by exact path or unique suffix."""
    path = parse_where(where)[0]
    return bool(path) and _match_path(path, files or ()) is not None


def parse_where(where):
    """(path, first line, last line) from a finding's `where`; line numbers are None when it has none."""
    found = _WHERE_RE.match(str(where or "").strip())
    if not found or not found.group("path"):
        return "", None, None
    first = int(found.group("a")) if found.group("a") else None
    last = int(found.group("b")) if found.group("b") else first
    return found.group("path").replace("\\", "/"), first, last


def names_a_line(where):
    """Whether `where` has the `file:line` shape at all - a caller the diff should have changed is named at its own
    line, outside the diff. A `where` with no file or no line is not an anchor of any kind."""
    path, first, _last = parse_where(where)
    return bool(path) and first is not None


def _match_path(path, files):
    if path in files:
        return path
    hits = [f for f in files if f.endswith("/" + path) or path.endswith("/" + f)]
    return hits[0] if len(hits) == 1 else None


def _ambiguous(path, files):
    """Whether a bare path (a basename, say) names two or more of `files`: it is in scope, only not resolvable to one of them."""
    return bool(path) and len([f for f in files if f.endswith("/" + path) or path.endswith("/" + f)]) > 1


def is_anchored(where, lines):
    """Whether `where` is `file:line` (or a range) overlapping a hunk of the diff `lines`. With `lines` None
    (the diff could not be read) only the `file:line` shape is checked."""
    path, first, last = parse_where(where)
    if not path or first is None:
        return False
    if lines is None:
        return True
    file = _match_path(path, lines)
    return bool(file) and any(n in lines[file] for n in range(first, max(last or first, first) + 1))


def region_touched(where, lines, slack=0):
    """Whether the diff `lines` (`diff_lines`) changed `where`'s file near its line: within `slack` lines, or anywhere in the file when
    `where` names no line. With `lines` None (the diff could not be read) nothing can be shown unchanged, so it is touched."""
    if lines is None:
        return True
    path, first, last = parse_where(where)
    file = _match_path(path, lines) if path else None
    if not file:
        return False
    if first is None:
        return bool(lines[file])
    return any(first - slack <= n <= max(last or first, first) + slack for n in lines[file])


def in_files(path, files):
    """Whether `path` is one of the task's `files` (exact, by suffix either way, or under a listed `dir/`)."""
    path = str(path or "").replace("\\", "/").strip()
    for item in (files or ()):
        item = str(item or "").replace("\\", "/").strip()
        if not path or not item:
            continue
        if path == item or path.endswith("/" + item) or item.endswith("/" + path):
            return True
        if item.endswith("/") and (path.startswith(item) or ("/" + item) in ("/" + path)):
            return True
    return False


def in_scope(where, diff_paths, files):
    """The one scope rule: a finding may name a file of the diff or one of the task's `files`. With `diff_paths` None
    (the diff could not be read) nothing is out of scope."""
    if diff_paths is None:
        return True
    path = parse_where(where)[0]
    return names_a_diff_file(where, diff_paths) or in_files(path, files) or _ambiguous(path, diff_paths)


_IDENT = re.compile(r"[A-Za-z_$][\w$]{3,}")
_CODE_NAME = re.compile(r"`([A-Za-z_$][\w$.]{3,})`|\b([A-Za-z_$][\w$]*(?:_[\w$]+|[a-z][A-Z][\w$]*))\b|\b([A-Za-z_$][\w$]{3,})\(")
_RELATION = re.compile(r"\b(?:callers?|calls?|called|calling|uses?|used|users?|using|imports?|imported|importers?|depends?|"
                       r"references?|referenced|still (?:expects?|reads?|passes?))\b", re.I)


def _changed_idents(diff_text):
    """The identifiers on the added and removed lines of a unified diff."""
    out = set()
    for line in str(diff_text or "").splitlines():
        if line[:1] in "+-" and not line.startswith(("+++", "---")):
            out.update(_IDENT.findall(line[1:]))
    return out


def _names_changed_symbol(text, changed):
    """The caller heuristic: the finding says it is a caller, user or importer of something (`_RELATION`) AND names a code-shaped
    identifier (backticked, `snake_case`/`camelCase`, or `name(`) that sits on a changed line of the diff. Deliberately plain: it only
    keeps a finding the file filter would drop; it proves nothing about the code."""
    text = str(text or "")
    if not _RELATION.search(text):
        return False
    return any(name in changed for found in _CODE_NAME.findall(text) for name in found if name)


def split_scope(findings, diff_text, files):
    """(inside, outside): a blocker or major that names a file of its own (`path:line`, or a path with a dot or slash) which is
    neither in the diff nor in the task's `files` is `outside` - the author may not touch it, so it is never his to fix. A finding
    with no usable path stays inside (the anchor rule handles it). Two exceptions stay inside: a bare name that matches two files of
    the diff (in scope, only ambiguous), and a broken caller - a finding whose text calls itself a caller/user/importer of a symbol
    that a changed or removed line of the diff names (`_names_changed_symbol`): the diff broke it, so the author is told, even
    though the file is not his to edit freely (`brief.FINDING_RULE` asks the reviewer to name the caller's line)."""
    if not diff_text:
        return list(findings or []), []
    diff_paths = diff_files(diff_text)
    changed = _changed_idents(diff_text)
    inside, outside = [], []
    for item in (findings or []):
        where = item.get("where") if isinstance(item, dict) else None
        path = parse_where(where)[0]
        named = bool(path) and (names_a_line(where) or bool(re.search(r"[./]", path)))
        if named and finding_severity(item) in KEEP_SEVERITIES and not in_scope(where, diff_paths, files) \
                and not _names_changed_symbol(item.get("what") if isinstance(item, dict) else "", changed):
            outside.append(item)
        else:
            inside.append(item)
    return inside, outside


def is_style_only(text):
    """True when the text talks about style, naming or comments and names no defect."""
    return bool(_STYLE_RE.search(str(text or ""))) and not _BUG_RE.search(str(text or ""))


def finding_severity(finding):
    raw = str((finding or {}).get("severity") or "").strip().lower()
    return SEVERITY_ALIAS.get(raw, raw)


def filter_findings(findings, diff_text=None, limit=MAX_FINDINGS):
    """(kept, counts): the findings that may reach the author, and what was dropped and why.

    `diff_text` None or empty means the diff could not be read: anchors are then checked for shape only and
    `counts["anchor_checked"]` is False. Order of rules: severity, anchor, style, then the cap.
    """
    lines = diff_lines(diff_text) if diff_text else None
    counts = {"dropped_minor": 0, "dropped_unanchored": 0, "dropped_style": 0, "dropped_over_cap": 0,
              "anchor_checked": lines is not None}
    kept = []
    for item in (findings or []):
        if not isinstance(item, dict):
            continue
        level = finding_severity(item)
        if level not in KEEP_SEVERITIES:
            counts["dropped_minor"] += 1
        elif not is_anchored(item.get("where"), lines):
            counts["dropped_unanchored"] += 1
        elif level != "blocker" and is_style_only(item.get("what")):
            counts["dropped_style"] += 1
        else:
            kept.append(dict(item, severity=level))
    kept.sort(key=lambda f: 0 if f["severity"] == "blocker" else 1)
    counts["dropped_over_cap"] = max(0, len(kept) - limit)
    return kept[:limit], counts


__all__ = ["region_touched", "in_files", "in_scope", "split_scope", "KEEP_SEVERITIES", "diff_files", "names_a_diff_file","MAX_FINDINGS", "names_a_line", "finding_severity", "diff_lines", "parse_where", "is_anchored", "is_style_only", "filter_findings"]
