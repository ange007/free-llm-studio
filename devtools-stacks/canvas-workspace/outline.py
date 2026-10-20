#!/usr/bin/env python3
"""Print a file's symbol map with line ranges, so a room reads a range instead of the whole file.

    python3 /home/openhands/.openhands/hooks/outline.py FILE [FILE ...] [--depth N]

rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context, item (1). A 3,058-line
file is 35-40k tokens for one whole read, and the small models that run rooms lose the task inside it. The
outline is ~1-2k tokens: every class, function and method with its `start-end` lines (and, for TS/JS, the
exports). The room then views exactly the ranges it needs, and edits by range or by anchored replace.

Covered: Python (`ast`, so it is exact), TS/TSX/JS/JSX/MJS/CJS, PHP, Vue single-file components (the
`<template>`/`<script>`/`<style>` blocks, plus the script's own symbols, incl. Options-API `methods:` /
`computed:` members). No dependency, no network: the non-Python languages use a brace-depth scanner that
skips strings and comments, which is a cheap parser and not a real one. Known blind spots, by design:
regex literals containing an unbalanced brace, and heredocs. Where the scanner is unsure the range is
still valid to view; it may end a few lines early or late.

`outline_of(path)` returns (language, [(start, end, depth, label)]) or (None, []) for a type it does not
know; `render(...)` formats it. big-read-guard.py imports both.
"""
import ast
import os
import re
import sys

MAX_ENTRIES = 250

JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
LANG_BY_EXT = {".py": "python", ".php": "php", ".vue": "vue", **{e: "js" for e in JS_EXT}}


def language_of(path):
    return LANG_BY_EXT.get(os.path.splitext(path)[1].lower())


# --------------------------------------------------------------------------------------------- python
def _python(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    out = []

    def walk(body, depth, in_class):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                if isinstance(node, ast.ClassDef):
                    kind = "class"
                else:
                    kind = ("async " if isinstance(node, ast.AsyncFunctionDef) else "") + \
                           ("method" if in_class else "def")
                out.append((start, node.end_lineno, depth, "%s %s" % (kind, node.name)))
                if isinstance(node, ast.ClassDef):
                    walk(node.body, depth + 1, True)
                # functions nested inside functions are noise in a map: not descended into
            elif isinstance(node, (ast.If, ast.Try)) and depth == 0:
                walk(node.body, depth, in_class)             # `if TYPE_CHECKING:` / try-import blocks

    walk(tree.body, 0, False)
    return out


# ------------------------------------------------------------------------------- brace-depth scanner
def _scan(lines, hash_comments=False):
    """(code, depth_before, depth_after): each line with strings/comments blanked, and brace depth around it."""
    code, before, after = [], [], []
    depth = 0
    in_block = False
    in_tpl = False
    for raw in lines:
        before.append(depth)
        out = []
        i, n = 0, len(raw)
        quote = ""
        while i < n:
            c = raw[i]
            nxt = raw[i + 1] if i + 1 < n else ""
            if in_block:
                if c == "*" and nxt == "/":
                    in_block = False
                    i += 2
                    continue
                i += 1
                continue
            if in_tpl:
                if c == "\\":
                    i += 2
                    continue
                if c == "`":
                    in_tpl = False
                i += 1
                continue
            if quote:
                if c == "\\":
                    i += 2
                    continue
                if c == quote:
                    quote = ""
                i += 1
                continue
            if c == "/" and nxt == "*":
                in_block = True
                i += 2
                continue
            if (c == "/" and nxt == "/") or (hash_comments and c == "#" and nxt != "["):
                break
            if c in "'\"":
                quote = c
                out.append('""')
                i += 1
                continue
            if c == "`":
                in_tpl = True
                out.append('""')
                i += 1
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            out.append(c)
            i += 1
        code.append("".join(out))
        after.append(depth)
    return code, before, after


def _block_end(i, code, before, after):
    """0-based index of the line where the declaration starting at line `i` ends."""
    base = before[i]
    opened = False
    for j in range(i, len(code)):
        if after[j] > base or (j > i and before[j] > base):
            opened = True
        elif "{" in code[j]:
            opened = True
        if opened and after[j] <= base:
            return j
        if not opened and code[j].rstrip().endswith(";"):
            return j
        if not opened and j > i + 40:
            return i
    return len(code) - 1


# ------------------------------------------------------------------------------------------ TS / JS
_JS_MOD = r"(?:(?:export|default|declare|abstract|async)\s+)*"
_JS_TOP = [
    (re.compile(r"^" + _JS_MOD + r"(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)"), "function"),
    (re.compile(r"^" + _JS_MOD + r"class\s+([A-Za-z_$][\w$]*)"), "class"),
    (re.compile(r"^" + _JS_MOD + r"interface\s+([A-Za-z_$][\w$]*)"), "interface"),
    (re.compile(r"^" + _JS_MOD + r"(?:const\s+)?enum\s+([A-Za-z_$][\w$]*)"), "enum"),
    (re.compile(r"^" + _JS_MOD + r"type\s+([A-Za-z_$][\w$]*)\s*[<=]"), "type"),
    (re.compile(r"^" + _JS_MOD + r"namespace\s+([A-Za-z_$][\w$]*)"), "namespace"),
    (re.compile(r"^" + _JS_MOD + r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*"
                r"(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]+)?=>|[A-Za-z_$][\w$]*\s*=>)"), "function"),
    (re.compile(r"^" + _JS_MOD + r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*[{\[]"), "const"),
]
_JS_EXPORT_LIST = re.compile(r"^export\s+(?:type\s+)?(\{[^}]*\}|\*(?:\s+as\s+\w+)?)\s*(?:from\s+(.+?))?;?\s*$")
_JS_DEFAULT_OBJ = re.compile(r"^export\s+default\s+(?:defineComponent\(|Vue\.extend\()?\s*\{")
_JS_MEMBER = re.compile(
    r"^\s+(?:(?:public|private|protected|static|readonly|override|abstract|async|get|set|declare)\s+)*"
    r"(\*?\s*[A-Za-z_$#][\w$]*)\s*(?:<[^>(]*>)?\s*(\(|:\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|\{)|=\s*(?:async\s*)?\()")
_JS_SKIP = {"if", "for", "while", "switch", "catch", "return", "else", "do", "try", "with", "new", "await", "typeof"}
_VUE_SECTIONS = {"methods", "computed", "watch", "setup", "data", "props", "components", "mixins"}


def _js(lines, first_line=1):
    code, before, after = _scan(lines)
    out = []
    n = len(lines)
    containers = []                                          # (end_index, depth_of_body, is_object_literal)
    for i in range(n):
        line = code[i]
        while containers and i > containers[-1][0]:
            containers.pop()
        if not line.strip():
            continue
        d = before[i]
        text = line.strip()
        if d == 0:
            exp = _JS_EXPORT_LIST.match(lines[i].strip())    # the raw line: `from './x'` is blanked in `code`
            if exp:
                out.append((first_line + i, first_line + i, 0, "export %s%s" % (
                    re.sub(r"\s+", " ", exp.group(1)), " from " + exp.group(2).strip() if exp.group(2) else "")))
                continue
            if _JS_DEFAULT_OBJ.match(text):
                end = _block_end(i, code, before, after)
                out.append((first_line + i, first_line + end, 0, "export default {...}"))
                containers.append((end, 1, True))
                continue
            for regex, kind in _JS_TOP:
                m = regex.match(text)
                if m:
                    end = _block_end(i, code, before, after)
                    if kind == "const" and end == i:
                        break                                # a one-line literal is not worth a row
                    exported = "export " if re.match(r"^export\b", text) else ""
                    out.append((first_line + i, first_line + end, 0, "%s%s %s" % (exported, kind, m.group(1))))
                    if kind in ("class", "interface"):
                        containers.append((end, 1, False))
                    break
            continue
        if containers and d in (1, 2):
            body_depth, is_obj = containers[-1][1], containers[-1][2]
            if d == body_depth or (is_obj and d == body_depth + 1 and _in_section(out, i, first_line)):
                m = _JS_MEMBER.match(line)
                if m and m.group(1).strip("* ") not in _JS_SKIP:
                    name = m.group(1).replace(" ", "")
                    end = _block_end(i, code, before, after)
                    is_section = is_obj and d == body_depth and name in _VUE_SECTIONS and m.group(2).startswith(":")
                    label = "%s %s" % ("section" if is_section else "method", name)
                    out.append((first_line + i, first_line + end, d, label))
    return out


def _in_section(out, i, first_line):
    """True when the nearest depth-1 entry printed so far is a Vue Options-API section (methods:, computed:)."""
    for start, end, depth, label in reversed(out):
        if depth == 1:
            return label.startswith("section ") and start <= first_line + i <= end
        if depth == 0:
            return False
    return False


# ----------------------------------------------------------------------------------------------- PHP
_PHP_TYPE = re.compile(r"^(?:(?:abstract|final|readonly)\s+)*(class|interface|trait|enum)\s+([A-Za-z_]\w*)")
_PHP_FUNC = re.compile(r"^(?:(?:public|protected|private|static|final|abstract)\s+)*function\s+&?\s*([A-Za-z_]\w*)")
_PHP_NS = re.compile(r"^namespace\s+([\w\\]+)\s*[;{]")


def _php(lines):
    code, before, after = _scan(lines, hash_comments=True)
    out = []
    type_stack = []                                          # end indices of enclosing type declarations
    for i, line in enumerate(code):
        text = line.strip()
        while type_stack and i > type_stack[-1]:
            type_stack.pop()
        if not text:
            continue
        ns = _PHP_NS.match(text)
        if ns and not type_stack:
            out.append((i + 1, i + 1, 0, "namespace " + ns.group(1)))
            continue
        t = _PHP_TYPE.match(text)
        if t and not type_stack:
            end = _block_end(i, code, before, after)
            out.append((i + 1, end + 1, 0, "%s %s" % (t.group(1), t.group(2))))
            type_stack.append(end)
            continue
        f = _PHP_FUNC.match(text)
        if f:
            end = _block_end(i, code, before, after)
            if type_stack:
                out.append((i + 1, end + 1, 1, "method " + f.group(1)))
            elif before[i] == 0:
                out.append((i + 1, end + 1, 0, "function " + f.group(1)))
    return out


# ----------------------------------------------------------------------------------------------- Vue
_VUE_OPEN = re.compile(r"^<(template|script|style)\b([^>]*)>")


def _vue(lines):
    out = []
    i, n = 0, len(lines)
    while i < n:
        m = _VUE_OPEN.match(lines[i])
        if not m:
            i += 1
            continue
        tag = m.group(1)
        j = i
        while j < n and not lines[j].startswith("</%s>" % tag):
            j += 1
        if j >= n:
            j = n - 1
        attrs = " ".join(m.group(2).split())
        out.append((i + 1, j + 1, 0, "<%s%s>" % (tag, " " + attrs if attrs else "")))
        if tag == "script" and j > i + 1:
            for start, end, depth, label in _js(lines[i + 1:j], first_line=i + 2):
                out.append((start, end, depth + 1, label))
        i = j + 1
    return out


# ------------------------------------------------------------------------------------------- driver
def outline_of(path, text=None):
    """(language, entries) with entries = [(start, end, depth, label)] sorted by start; (None, []) if unknown."""
    lang = language_of(path)
    if not lang:
        return None, []
    if text is None:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            return lang, []
    lines = text.splitlines()
    if lang == "python":
        entries = _python(text) or []
    elif lang == "php":
        entries = _php(lines)
    elif lang == "vue":
        entries = _vue(lines)
    else:
        entries = _js(lines)
    entries.sort(key=lambda e: (e[0], e[2]))
    return lang, entries


def render(path, lang, entries, total_lines, max_depth=None, max_entries=MAX_ENTRIES):
    shown = [e for e in entries if max_depth is None or e[2] <= max_depth]
    head = "%s  (%d lines, %s)" % (path, total_lines, lang)
    if not shown:
        return head + "\n  (no top-level symbols found - use `grep -n` to locate what you need)"
    dropped = 0
    if len(shown) > max_entries:
        shallow = [e for e in shown if e[2] == 0]
        shown = shallow if len(shallow) <= max_entries else shallow[:max_entries]
        dropped = len(entries) - len(shown)
    width = len(str(total_lines))
    rows = [head]
    for start, end, depth, label in shown:
        rows.append("  %*d-%-*d %s%s" % (width, start, width, end, "  " * depth, label))
    if dropped:
        rows.append("  ... %d more nested symbols hidden; run outline.py on the file with --depth 9 for all" % dropped)
    return "\n".join(rows)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    depth = None
    if "--depth" in argv:
        k = argv.index("--depth")
        try:
            depth = int(argv[k + 1])
        except (IndexError, ValueError):
            print("usage: outline.py FILE [FILE ...] [--depth N]", file=sys.stderr)
            return 2
        del argv[k:k + 2]
    if not argv:
        print("usage: outline.py FILE [FILE ...] [--depth N]", file=sys.stderr)
        return 2
    code = 0
    for path in argv:
        if not os.path.isfile(path):
            print("%s: not a file" % path, file=sys.stderr)
            code = 1
            continue
        lang, entries = outline_of(path)
        if lang is None:
            print("%s: no outline for this file type (python, ts/js, php, vue); use `grep -n` and a line range"
                  % path)
            continue
        with open(path, "rb") as handle:
            total = sum(1 for _ in handle)
        cap = 100000 if depth is not None else MAX_ENTRIES
        print(render(path, lang, entries, total, max_depth=depth, max_entries=cap))
    return code


if __name__ == "__main__":
    sys.exit(main())
