#!/usr/bin/env python3
"""The fixed prefix of a room, part by part: what a room pays before it has done anything.

rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window. Runs INSIDE the agent-canvas
container, where the SDK that builds the prompt and `tiktoken` are installed and the conversations are
mounted at /home/openhands/.openhands/agent-canvas/conversations:

    ssh root@<hypervisor> "pct exec 109 -- docker exec -i agent-canvas python3 - <cid8> [<cid8>...]" \
        < rig/prefix-measure.py

Per room it prints the static system prompt, the tool schemas as the model receives them
(`to_openai_tool()`), `dynamic_context` split into its blocks, the first user message and the
keyword-triggered skill text attached to it (`extended_content`), each in characters and in o200k_base
tokens, next to the room's own first-call `prompt_tokens` from base_state.json. A provider counts with its
own tokenizer, so the o200k count is the comparable number and the provider's is a cross-check.

`--after <profile> --sample <cid8> --skill F --suffix F --brief F` prints the same table for a room that
does not exist yet: the sample room's system prompt, secrets and worktree block, only the tools the
profile keeps, `dynamic_context` rebuilt from the new skill and suffix, and the new brief. The files must
be readable inside the container (`docker cp` them to /tmp first). Read-only: nothing is written.
"""
import glob
import json
import os
import re
import sys

ROOT = os.environ.get("CONV_ROOT", "/home/openhands/.openhands/agent-canvas/conversations")
os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")

try:
    import tiktoken
    ENC = tiktoken.get_encoding("o200k_base")
except Exception:                                                  # noqa: BLE001 - chars/3.5 then
    ENC = None


def toks(text):
    return len(ENC.encode(text)) if ENC else int(round(len(text) / 3.5))


def _register_tools():
    """Importing the tool packages registers their kinds, so the event's tools validate."""
    for mod in ("terminal", "file_editor", "task_tracker", "browser_use", "task", "delegate"):
        try:
            __import__("openhands.tools." + mod)
        except Exception:                                          # noqa: BLE001
            pass


def tool_schema(raw):
    """The function schema the model receives for one tool record of a SystemPromptEvent."""
    from openhands.sdk.event import SystemPromptEvent
    try:
        ev = SystemPromptEvent.model_validate({"source": "agent", "system_prompt": {"type": "text", "text": ""},
                                                "tools": [raw]})
        return json.dumps(ev.tools[0].to_openai_tool(), ensure_ascii=False)
    except Exception:                                              # noqa: BLE001
        # A client tool (submit_task_outcome_v1) has a dynamic action kind; its record is close enough.
        return json.dumps({"name": raw.get("title"), "description": raw.get("description"),
                           "annotations": raw.get("annotations")}, ensure_ascii=False)


def room_dir(cid):
    found = glob.glob(os.path.join(ROOT, cid + "*"))
    if not found:
        sys.exit("no conversation %s under %s" % (cid, ROOT))
    return found[0]


def first_events(path):
    sp, msg = None, None
    for p in sorted(glob.glob(os.path.join(path, "events", "*.json")))[:40]:
        e = json.load(open(p, encoding="utf-8"))
        if e.get("kind") == "SystemPromptEvent" and sp is None:
            sp = e
        if e.get("kind") == "MessageEvent" and e.get("source") == "user" and msg is None:
            msg = e
        if sp and msg:
            break
    return sp, msg


def text_of(block):
    if isinstance(block, dict):
        return block.get("text") or ""
    return str(block or "")


def split_dynamic(dc):
    """dynamic_context by block: each always-on skill, memory, the skill list, the suffix, secrets."""
    parts = []
    repo = re.search(r"<REPO_CONTEXT>.*?</REPO_CONTEXT>", dc, re.S)
    rest = dc
    if repo:
        body = repo.group(0)
        for m in re.finditer(r"\[BEGIN context from \[([^\]]+)\]\].*?\[END Context\]", body, re.S):
            parts.append(("dc: skill %s" % m.group(1), m.group(0)))
        skills_text = "".join(t for _, t in parts)
        parts.append(("dc: repo-context wrapper", body.replace(skills_text, "") if skills_text in body
                      else body[:600]))
        rest = rest.replace(body, "")
    for tag in ("MEMORY_CONTEXT", "SKILLS", "CUSTOM_SECRETS", "CURRENT_DATETIME"):
        m = re.search(r"<%s>.*?</%s>" % (tag, tag), rest, re.S)
        if m:
            parts.append(("dc: " + tag.lower(), m.group(0)))
            rest = rest.replace(m.group(0), "")
    wt = re.search(r"This conversation uses a dedicated git worktree\..*?(?=\n\n|\Z)", rest, re.S)
    if wt:
        parts.append(("dc: worktree block", wt.group(0)))
        rest = rest.replace(wt.group(0), "")
    parts.append(("dc: system_message_suffix", rest.strip()))
    return parts


def first_call_tokens(path):
    try:
        bs = json.load(open(os.path.join(path, "base_state.json"), encoding="utf-8"))
    except Exception:                                              # noqa: BLE001
        return {}
    out = {}
    for usage, m in ((bs.get("stats") or {}).get("usage_to_metrics") or {}).items():
        tu = m.get("token_usages") or []
        if tu:
            out[usage] = tu[0].get("prompt_tokens")
    return out


def table(title, rows, measured=None):
    print("== %s" % title)
    tc = tt = 0
    for name, text in rows:
        c, t = len(text), toks(text)
        tc += c
        tt += t
        print("  %-38s %8d chars %7d tok %7d c/3.5" % (name[:38], c, t, round(c / 3.5)))
    print("  %-38s %8d chars %7d tok %7d c/3.5" % ("TOTAL", tc, tt, round(tc / 3.5)))
    if measured:
        print("  first call as the room's provider counted it: %s" % measured)
    return tt


def before(cid):
    path = room_dir(cid)
    sp, msg = first_events(path)
    if not sp:
        sys.exit("%s: no SystemPromptEvent" % cid)
    rows = [("system prompt (SDK static)", text_of(sp.get("system_prompt")))]
    tools = sp.get("tools") or []
    schemas = [(t.get("title") or "?", tool_schema(t)) for t in tools]
    rows.append(("tools: %d schemas" % len(schemas), "".join(s for _, s in schemas)))
    rows += split_dynamic(text_of(sp.get("dynamic_context")))
    if msg:
        llm = msg.get("llm_message") or {}
        rows.append(("first message (brief)", "".join(text_of(c) for c in llm.get("content") or [])))
        rows.append(("extended_content (keyword skills %d)" % len(msg.get("activated_skills") or []),
                     "".join(text_of(c) for c in msg.get("extended_content") or [])))
    table("room %s" % cid, rows, first_call_tokens(path))
    big = sorted(((toks(s), n) for n, s in schemas), reverse=True)
    print("  tools by tokens: " + ", ".join("%s %d" % (n, t) for t, n in big))


def after(argv):
    opts = dict(zip(argv[::2], argv[1::2]))
    profile = json.load(open(opts["--profiles"], encoding="utf-8"))["profiles"][opts["--after"]]
    path = room_dir(opts["--sample"])
    sp, _ = first_events(path)
    # Tool sets as the profile names them -> the tool titles they put in front of the model. finish,
    # think and the outcome client tool come with every worker room.
    sets = {"terminal": ["terminal"], "file_editor": ["file_editor"], "task_tool_set": ["task"],
            "task_tracker": ["task_tracker"]}
    keep_builtin = {"finish", "think", "submit_task_outcome_v1", "submit_task_outcome_v2", "submit_review_v1",
                    "submit_review_v2", "submit_review_v3", "submit_review_v4", "submit_review_v5", "submit_review_v6"}
    for name in profile.get("tools") or []:
        keep_builtin.update(sets.get(name, [name]))
    browser = "browser_tool_set" in (profile.get("tools") or [])
    keep_sk = set(profile.get("serverkit") or [])
    tools = []
    for t in sp.get("tools") or []:
        name = t.get("title") or ""
        is_mcp = t.get("kind") == "MCPToolDefinition"
        if is_mcp and name in keep_sk:
            tools.append((name, tool_schema(t)))
        elif not is_mcp and (name in keep_builtin or (browser and name.startswith("browser_"))):
            tools.append((name, tool_schema(t)))
    old = dict(split_dynamic(text_of(sp.get("dynamic_context"))))
    skill = open(opts["--skill"], encoding="utf-8").read()
    skill = re.sub(r"\A---\n.*?\n---\n", "", skill, flags=re.S).strip()
    wrapper = old.get("dc: repo-context wrapper", "")
    keep = set(json.load(open(opts["--profiles"], encoding="utf-8")).get("keep_skills") or []) - {"01-workspace"}
    kept = [(name, text) for name, text in old.items()
            if name.startswith("dc: skill ") and name[len("dc: skill "):] in keep]
    rows = [("system prompt (SDK static)", text_of(sp.get("system_prompt"))),
            ("tools: %d schemas" % len(tools), "".join(s for _, s in tools)),
            ("dc: repo-context wrapper", wrapper)] + kept + [
            ("dc: skill 01-workspace (new)", "[BEGIN context from [01-workspace]]\n" + skill + "\n[END Context]"),
            ("dc: memory_context", old.get("dc: memory_context", "")),
            ("dc: system_message_suffix (new)", open(opts["--suffix"], encoding="utf-8").read().strip()),
            ("dc: worktree block", old.get("dc: worktree block", "")),
            ("dc: custom_secrets", old.get("dc: custom_secrets", "")),
            ("dc: current_datetime", old.get("dc: current_datetime", "")),
            ("first message (brief, new)", open(opts["--brief"], encoding="utf-8").read())]
    total = table("after: profile %s (sample room %s)" % (opts["--after"], opts["--sample"]), rows)
    print("  tools kept: " + ", ".join(n for n, _ in tools))
    missing = sorted((keep_builtin | keep_sk) - {n for n, _ in tools} - {"browser_tool_set"})
    if missing:
        print("  not in the sample room, not counted: " + ", ".join(missing))
    print("  target <= 25000 o200k tokens: %s" % ("met" if total <= 25000 else "NOT met"))


def main(argv):
    _register_tools()
    print("tokenizer: %s" % ("tiktoken o200k_base" if ENC else "chars/3.5 (tiktoken unavailable)"))
    if "--after" in argv:
        after(argv)
        return
    for cid in argv or []:
        before(cid)


if __name__ == "__main__":
    main(sys.argv[1:])
