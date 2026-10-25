"""`rigcore.common.codewhere` - the WHERE block of a worker brief: the lines where the names a task talks about are defined, asked of
`code-index locate` once, at dispatch, so the room does not search for them.

Measured 2026-10-23 (docs/research/2026-10-23-room-productivity.md, 43 task rooms of 5 days): 22% of a room's actions were searches
(`rg`, `grep`, `find`, `ls`) and 1031 of those 2113 searched for a name the brief itself had already named in backticks; 880 came
before the room's first edit. `code-index` answers "where is X" in two seconds and was called 0 times in those rooms. The first user
message is one of the events the condenser always keeps, so a location written there is still there after every condensation -
unlike the 1410 re-reads (15% of all actions) of code a condensation had dropped.

Pure text in, text out, except `locate`, which runs the tool. Every failure (no tool, a timeout, unreadable output) is an empty block:
the brief goes out either way.
"""
import json
import os
import re
import subprocess

ROOM_BINARY = "code-index"       # the name a room is told when the caller passes no path (the brief passes the canvas path)
MAX_NAMES = 16
MAX_CHARS = 1400
BIG_FILE_LINES = 300                               # a FILES entry this long is listed with its length even when no name is in it
_SPAN = re.compile(r"`([^`\n]{3,90})`")
_NAME = re.compile(r"^(?:this\.)?([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*(?:\(.*\))?;?$")
_FILE_EXTS = {"json", "yaml", "yml", "md", "ts", "js", "mjs", "cjs", "vue", "php", "py", "html", "css", "scss", "lock", "txt", "xml",
              "tsx", "jsx", "sh", "sql", "env"}
# Names a brief carries that are never a definition in the project: the room's own tools, outcome states, language words.
_NOT_CODE = {"validate_code", "run_unit_spec", "run_suite", "list_suites", "run_tests", "run_e2e_spec", "run_npm_script", "install_deps", "submit_task_outcome_v2",
             "acceptance_quote", "view_range", "done", "partial", "blocked", "wrong-task", "true", "false", "null", "undefined", "this",
             "self", "return", "const", "function", "class", "async", "await", "import", "export", "default", "string", "number",
             "boolean", "object", "array", "void", "describe", "expect", "afterEach", "beforeEach", "document", "window", "console",
             "git", "npm", "npx", "vitest", "phpunit", "playwright"}


def names_in(texts, limit=MAX_NAMES):
    """The code names written in backticks in `texts`, in order of first appearance, without repeats: `foo`, `foo()`,
    `renderToolFields(tool, panel)` and `this.objectTool` give their own name, `Foo.bar` gives `bar` (and `Foo` when it is a type).
    A path, a command line or a file name is not a name."""
    out = []
    for text in texts:
        for span in _SPAN.findall(str(text or "")):
            match = _NAME.match(span.strip())
            if not match:
                continue
            parts = match.group(1).split(".")
            if parts[-1].lower() in _FILE_EXTS:
                continue
            picked = [parts[-1]] + ([parts[0]] if len(parts) > 1 and parts[0][:1].isupper() else [])
            for name in picked:
                if len(name) >= 4 and name not in _NOT_CODE and name not in out:
                    out.append(name)
                    if len(out) >= limit:
                        return out
    return out


def locate(tree, files, names, binary, timeout=20, run=subprocess.run):
    """`code-index locate --json` for `names` in `tree`, `files` first. The parsed answer, or None when the tool is missing, slow or
    says something that is not its JSON."""
    if not (binary and os.path.isfile(binary) and os.path.isdir(tree) and (names or files)):
        return None
    cmd = ["python3", binary, "--path", tree, "locate", "--json"] + (["--in"] + list(files) if files else []) + ["--"] + list(names or ["-"])
    try:
        done = run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(done, "returncode", 1) != 0:
        return None
    try:
        answer = json.loads((done.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return answer if isinstance(answer, dict) else None


_TEST_PATH = re.compile(r"(^|/)(e2e|tests?|__tests__|spec|fixtures?)/|\.(test|spec)\.[a-z]+$")
_CALLABLE_KINDS = {"function", "method", "class", "interface", "trait", "enum", "component", "type"}


def useful(answer, files=()):
    """The definitions worth a line in a brief: a name defined in one of `files` keeps only those; a name defined only elsewhere is
    kept when it has exactly one definition outside the test trees (a fixture's `probe` or a test's `container` is noise, and a
    name with several homes is a question the room answers better than a guess). A plain lower-case word (`width`, `kind`) counts
    only as a function, method or type: as a field or a constant it is far more often the prose of the task than its code."""
    if not isinstance(answer, dict):
        return []
    wanted = set(files or ()) | set((answer.get("files") or {}).keys())
    by_name = {}
    for item in answer.get("found") or []:
        if not (isinstance(item, dict) and item.get("name") and item.get("path")):
            continue
        if item["name"].isalpha() and item["name"].islower() and item.get("kind") not in _CALLABLE_KINDS:
            continue
        by_name.setdefault(item["name"], []).append(item)
    out = []
    for name, items in by_name.items():
        inside = [i for i in items if i["path"] in wanted]
        if inside:
            out.extend(inside)
            continue
        outside = [i for i in items if not _TEST_PATH.search(i["path"])]
        if len(outside) == 1:
            out.extend(outside)
    return out


def _def_span(item):
    line, end = item.get("line"), item.get("end")
    return "%s-%s" % (line, end) if isinstance(end, int) and isinstance(line, int) and end > line else str(line)


def render_block(answer, files=(), room_binary=ROOM_BINARY, max_chars=MAX_CHARS):
    """The WHERE block for a `locate` answer, "" when it says nothing a room can use. One line per file: FILES first, in their order,
    then the other files in the order their names were found; a FILES entry of BIG_FILE_LINES or more lines is listed with its length
    even when none of the names is in it (it is read by range, never whole)."""
    if not isinstance(answer, dict):
        return ""
    lengths = answer.get("files") or {}
    by_file = {}
    for item in sorted(useful(answer, files), key=lambda i: (i["path"], i.get("line") or 0)):
        by_file.setdefault(item["path"], []).append("%s %s" % (item["name"], _def_span(item)))
    order = [rel for rel in lengths if rel in by_file or (lengths.get(rel) or 0) >= BIG_FILE_LINES]
    order += [rel for rel in by_file if rel not in order]
    if not order:
        return ""
    head = ("WHERE (the code index of your tree when you started; do not search for these. `%s show <name>` prints one with its "
            "line numbers, `where <name>` finds it again after an edit moved it):" % room_binary)
    out, used = [head], len(head)
    for rel in order:
        size = lengths.get(rel)
        line = "  %s%s%s" % (rel, (" (%d lines)" % size) if size else "", (": " + ", ".join(by_file[rel])) if rel in by_file else "")
        if used + len(line) + 1 > max_chars:
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out) if len(out) > 1 else ""


def block(tree, files, texts, binary, room_binary=ROOM_BINARY, run=subprocess.run):
    """The WHERE block for a brief: the names in `texts`, located in `tree` with `files` first. "" on any failure."""
    names = names_in(texts)
    if not names and not files:
        return ""
    return render_block(locate(tree, files, names, binary, run=run), files, room_binary=room_binary)


def binary_for(projects_root, setting=""):
    """Where `code-index` is on this host: the `CODE_INDEX_BIN` setting when given, else `<projects root>/.tools/code-index` - the same
    file the rooms run as /workspace/.tools/code-index."""
    return setting or os.path.join(str(projects_root or ""), ".tools", "code-index")


__all__ = ["BIG_FILE_LINES", "MAX_CHARS", "MAX_NAMES", "ROOM_BINARY", "binary_for", "block", "locate", "names_in", "render_block"]
