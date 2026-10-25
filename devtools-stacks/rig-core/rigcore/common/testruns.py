"""`rigcore.common.testruns` - reading a room's test runs from its own events (pure, HOST_SAFE).

A room that cannot tell a finished check from an unfinished one runs the suite again. Reviewer 180df90e (2026-10-18) made 22 `run_tests` calls
in 80 steps, 13 of them for the same filter with nothing changed between them, and never reached its verdict. Three readings of the events:

    repeated_run(events, need)  the test call made `need` times or more since the last change to the tree, as loop evidence
    last_run(events)            the newest run that ran: its command, exit code and the tail of its output (for the next reviewer's brief)
    is_edit(event)              whether an action may have changed a file

Two calls are the same call when they name the same tool and the same arguments apart from where and how long (`timeout`, `worktree`, `in`,
`cwd`, and a `--in=<id>` word inside a filter). No tool, project or model is named here except the test tools' own names."""
import json
import re

TEST_TOOLS = ("run_tests", "run_phpunit", "run_unit_spec", "run_suite")
E2E_TOOLS = ("run_e2e",)
SERVERKIT_PREFIX = "serverkit"
_IGNORED_ARGS = frozenset({"timeout", "worktree", "in", "cwd"})
_IN_WORD = re.compile(r"--in(?:=|\s+)\S+")
_EDIT_TOOLS = ("file_editor", "str_replace")
_TERMINAL_WRITE = re.compile(
    r"(?:^|[\s;&|(])(?:sed\s+-[a-z]*i|tee|patch|mv|cp|rm|touch|truncate|"
    r"git\s+(?:apply|checkout|restore|stash|commit|reset|merge|rebase|cherry-pick|pull|clean|am))\b"
    r"|(?:^|\s)>{1,2}\s*(?!/dev/null)[^\s&]")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
OUTPUT_TAIL_CHARS = 900
LOOP_OUTPUT_CHARS = 560           # `stall.loop_advice` quotes the first 600 characters: the end of a run is the part worth quoting, so it must fit


def _call_args(event):
    """The arguments of an action event: `action.data` for a server-side tool, `action` itself for a built-in one, else the raw call."""
    action = event.get("action")
    if isinstance(action, dict):
        data = action.get("data")
        if isinstance(data, dict):
            return data
        if any(k != "kind" for k in action):
            return {k: v for k, v in action.items() if k != "kind"}
    try:
        got = json.loads((event.get("tool_call") or {}).get("arguments") or "{}")
        return got if isinstance(got, dict) else {}
    except (TypeError, ValueError):
        return {}


def _is_action_event(event):
    return str(event.get("kind")) == "ActionEvent" and not str(event.get("tool_name") or "").startswith("finish")


def is_test_call(event):
    return _is_action_event(event) and str(event.get("tool_name") or "") in TEST_TOOLS


def ran_a_check(event):
    """Whether this action ran something that checks the work: a test tool (`TEST_TOOLS`), a browser suite (`run_e2e`) or any ServerKit tool (`SERVERKIT_PREFIX`) -
    the reading the stretch stamp was measured with (`common.teststretch`), wider than `is_test_call`, which is the loop evidence's."""
    if not _is_action_event(event):
        return False
    tool = str(event.get("tool_name") or "")
    return tool in TEST_TOOLS or tool in E2E_TOOLS or tool.startswith(SERVERKIT_PREFIX)


def is_edit(event):
    """Whether this action may have changed a file: a file-editor call that is not a read, or a terminal command that writes."""
    if not _is_action_event(event):
        return False
    tool = str(event.get("tool_name") or "").lower()
    args = _call_args(event)
    if any(name in tool for name in _EDIT_TOOLS):
        return str(args.get("command") or "") != "view"
    if "terminal" in tool or "bash" in tool:
        return bool(_TERMINAL_WRITE.search(str(args.get("command") or "")))
    return False


def signature(event):
    """What makes two test calls the same call."""
    args = {}
    for key, value in _call_args(event).items():
        if key in _IGNORED_ARGS:
            continue
        args[key] = " ".join(_IN_WORD.sub("", value).split()) if isinstance(value, str) else value
    return "%s|%s" % (event.get("tool_name"), json.dumps(args, sort_keys=True, default=str))


def _answer_text(event):
    blob = event.get("observation") or {}
    content = blob.get("content") if isinstance(blob, dict) else ""
    if isinstance(content, list):
        return " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    return str(content or "")


def _run_result(text):
    """The JSON a server-side test tool answers with, or {}."""
    text = str(text or "")
    start = text.find("{")
    if start < 0:
        return {}
    try:
        got, _end = json.JSONDecoder().raw_decode(text[start:])
        return got if isinstance(got, dict) else {}
    except ValueError:
        return {}


def _run_answers(events):
    """action id -> observation event, for the observations in `events`."""
    return {e.get("action_id"): e for e in events if str(e.get("kind")) == "ObservationEvent" and e.get("action_id")}


def _run_tail(text, limit=OUTPUT_TAIL_CHARS):
    text = _ANSI.sub("", str(text or "")).strip()
    return text if len(text) <= limit else "..." + text[-limit:]


def _run_label(event):
    args = {k: v for k, v in _call_args(event).items() if k not in _IGNORED_ARGS}
    return "%s(%s)" % (event.get("tool_name"), ", ".join("%s=%s" % (k, " ".join(str(v).split())[:80]) for k, v in sorted(args.items())))


def repeated_run(events, need=3):
    """Loop evidence (the shape `supervise.stall.loop_advice` reads) for the test call made `need` times or more since the last edit, else None.

    `events` are chronological action and observation events. The count is of the whole window since the last edit, not of a run of
    neighbours: a room that reads a file between two identical runs has not changed anything either. The call counted is the newest
    one's."""
    events = list(events or [])
    since_edit, last = {}, None
    for event in events:
        if is_edit(event):
            since_edit, last = {}, None
        elif is_test_call(event):
            sig = signature(event)
            since_edit.setdefault(sig, []).append(event)
            last = sig
    runs = since_edit.get(last) or []
    if len(runs) < need:
        return None
    newest = runs[-1]
    answer = _run_answers(events).get(newest.get("id"))
    out = _run_tail(_run_result(_answer_text(answer)).get("output") or _answer_text(answer), LOOP_OUTPUT_CHARS) if answer else ""
    return {"what": _run_label(newest), "count": len(runs), "output": out, "klass": "same_output" if out else "unknown",
            "tool": newest.get("tool_name") or "", "shape": "identical", "signature": last}


def last_run(events):
    """The newest test run that ran (not denied, not unanswered): `{"call", "exit_code", "output"}`, or None."""
    events = list(events or [])
    answers = _run_answers(events)
    for event in reversed(events):
        if not is_test_call(event):
            continue
        answer = answers.get(event.get("id"))
        if answer is None:
            continue
        text = _answer_text(answer)
        got = _run_result(text)
        if got.get("denied") or (got and got.get("exit_code") is None):
            continue
        return {"call": str(got.get("command") or _run_label(event)), "exit_code": got.get("exit_code"),
                "output": _run_tail(got.get("output") or text)}
    return None


__all__ = ["LOOP_OUTPUT_CHARS", "OUTPUT_TAIL_CHARS", "TEST_TOOLS", "is_edit", "is_test_call", "last_run", "ran_a_check", "repeated_run", "signature"]
