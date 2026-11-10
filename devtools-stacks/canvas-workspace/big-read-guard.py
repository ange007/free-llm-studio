#!/usr/bin/env python3
"""Answer a whole-file read of a large file with its outline, and ask for a line range instead.

rig-canvas-2026-09-29-a-room-reads-whole-large-files-into-a-small-models-context: three pie-js rooms ran
41-52k prompt tokens per call on a 3,058-line file (35-40k tokens for one whole read). Instructions are
advice; a `pre_tool_use` hook is not. So a whole-file read is not silently refused: the refusal carries the
file's symbol map (`outline.py`: classes, functions, methods, TS/JS exports, each with `start-end` lines),
and says to `view` a range from it. One round trip later the room has the part it needs and ~1-2k tokens
in history instead of 35k.

What is caught:
  * file_editor `view` with no range key (`view_range`, `range`, `start_line`, ...);
  * a shell `cat FILE [FILE...]` (also `cat -n`) that is the whole command: no pipe, no redirect, no `&&`.
    `cat f | head`, `cat > f <<EOF`, `head`, `tail`, `sed -n 'A,Bp'` and `grep -n` are all bounded or writes,
    and pass.

Threshold (lines; read from the file, not estimated):
  * 400 for the types `outline.py` understands (py, ts/tsx/js/jsx/mjs/cjs, php, vue). Source: the task file's
    "~400" and the workspace skill's "under about 400-600 lines"; a 400-line file is ~5k tokens, the point where
    a second round trip for a range starts to cost less than the read. Override: BIG_READ_MAX_LINES.
  * 1200 for every other type (md, json, yaml, txt, ...) - no outline exists, the refusal falls back to
    "grep -n and a range". Override: BIG_READ_MAX_LINES_OTHER.
  Measured on the retained history (2026-09-21): the largest whole-file read ever made was 271 lines, so the
  old 500 never fired; 400 stays above every read ever measured while catching the 1,000-3,000-line files
  that hurt.

Exempt, always passes:
  * a ranged view (that is the behaviour asked for), a directory, a missing file, an unreadable file;
  * a file at or under the threshold;
  * generated and vendored files - `deny-generated-reads.py` runs BEFORE this guard in hooks-dispatch's ORDER
    and refuses those on its own terms (`_ide_helper*.php`, `*.min.js`, dist/, vendor/, ...); an outline of a
    28,000-line generated file would be the wrong answer, and never reaches here;
  * after MAX_REFUSALS (10) refusals in one conversation, so a guard can never wedge an agent. The counter is
    keyed on session_id, like the de-duplicating hook.
The outline is fail-open too: if `outline.py` is missing or raises, the plain refusal is sent.
"""
import importlib.util
import json
import os
import shlex
import sys
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written, shipped beside the hooks

STATE_DIR = "/home/openhands/.openhands/hooks-state"
MAX_LINES = int(os.environ.get("BIG_READ_MAX_LINES", "400"))
MAX_LINES_OTHER = int(os.environ.get("BIG_READ_MAX_LINES_OTHER", "1200"))
MAX_REFUSALS = 10
RANGE_KEYS = ("view_range", "range", "start_line", "end_line", "lines", "offset", "limit")
OUTLINE_CHARS = 6000                                         # the outline itself must stay cheap
_outline_module = None


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh) or {}
    except (OSError, ValueError):
        return {}


def save(path, data):
    try:
        fs.write_json(path, data)
    except OSError:
        pass


def outline_module():
    """outline.py from this file's own directory, or None. Loaded by path: the dispatcher does not touch sys.path."""
    global _outline_module
    if _outline_module is None:
        try:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outline.py")
            spec = importlib.util.spec_from_file_location("hook_outline", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _outline_module = module
        except Exception:                                    # noqa: BLE001 - no outline is not a reason to block
            _outline_module = False
    return _outline_module or None


def count_lines(path):
    try:
        with open(path, "rb") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 0


def threshold_for(path):
    module = outline_module()
    return MAX_LINES if module is not None and module.language_of(path) else MAX_LINES_OTHER


def whole_cat_targets(text):
    """File arguments when the whole command is a plain `cat [-n] FILE...`, else []."""
    if not text or "\n" in text.strip():
        return []
    try:
        tokens = shlex.split(text)
    except ValueError:
        return []
    if not tokens or os.path.basename(tokens[0]) != "cat":
        return []
    files = []
    for token in tokens[1:]:
        if token in ("-n", "-b", "-A", "-s", "-v", "-E", "-T"):
            continue
        if any(ch in token for ch in "|&;<>()$`*?"):         # a pipe, redirect, chain, substitution or glob
            return []
        if token.startswith("-"):
            return []
        files.append(token)
    return files


def build_reason(path, lines, limit):
    outline = ""
    module = outline_module()
    if module is not None and module.language_of(path):
        try:
            lang, entries = module.outline_of(path)
            if entries:
                outline = module.render(path, lang, entries, lines, max_entries=120)
        except Exception:                                    # noqa: BLE001
            outline = ""
    if outline:
        if len(outline) > OUTLINE_CHARS:
            outline = outline[:OUTLINE_CHARS].rsplit("\n", 1)[0] + "\n  ... (outline cut)"
        return ("%s has %d lines (over %d): reading it whole would put a whole context of tokens into your "
                "history. Here is its outline instead. Call `view` again with `view_range: [start, end]` for "
                "the part you need (or `sed -n 'A,Bp' FILE`), and change it by that range or by an anchored "
                "`str_replace`. Full map with nested members: `python3 /home/openhands/.openhands/hooks/"
                "outline.py FILE --depth 9`.\n\n%s" % (path, lines, limit, outline))
    # rig-prompts-2026-10-04 (R12): both ways to read a range, since a reviewer has no `view`; no "say so out
    # loud", which changed nothing - the guard refuses again either way.
    return ("%s has %d lines (over %d): a whole read is refused. Find the place with `rg -n <symbol> %s`, "
            "then read that range with `view` and `view_range: [start, end]`, or `sed -n 'A,Bp' %s`."
            % (path, lines, limit, path, path))


def refusal_budget_left(event):
    # conversation_id is never present in this event (see dedupe-reads.py's matching comment), so the
    # counter is keyed on session_id.
    conv = str(event.get("session_id") or event.get("conversation_id")
               or "session").replace("/", "_")[:64]
    store = os.path.join(STATE_DIR, "%s.json" % conv)
    state = load(store)
    refusals = int(state.get("big_read_refusals") or 0)
    if refusals >= MAX_REFUSALS:
        return False
    state["big_read_refusals"] = refusals + 1
    save(store, state)
    return True


def deny(reason):
    print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
    return 2


def check_path(event, path):
    if not path or not os.path.isfile(path):
        return 0
    lines = count_lines(path)
    limit = threshold_for(path)
    if lines <= limit:
        return 0
    if not refusal_budget_left(event):
        return 0
    return deny(build_reason(path, lines, limit))


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:                                        # noqa: BLE001
        return 0

    tool = (event.get("tool_name") or "").lower()
    args = event.get("tool_input") or {}
    if not isinstance(args, dict):
        return 0
    try:
        if "editor" in tool:
            if str(args.get("command") or "").lower() != "view":
                return 0
            if any(args.get(key) for key in RANGE_KEYS):
                return 0                                     # a range is exactly what we want
            return check_path(event, str(args.get("path") or ""))
        if any(word in tool for word in ("terminal", "bash", "shell", "exec", "cmd")):
            working_dir = str(event.get("working_dir") or "")
            for name in whole_cat_targets(str(args.get("command") or "")):
                path = name if os.path.isabs(name) else os.path.join(working_dir, name)
                if check_path(event, path) == 2:
                    return 2
    except Exception:                                        # noqa: BLE001 - fail open, like every guard here
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
