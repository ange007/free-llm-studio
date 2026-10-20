# -*- coding: utf-8 -*-
"""Sections of a project's rules file that a room reads on demand instead of on every call.

rig-room-2026-10-13-the-repo-context-block-is-a-fifth-of-every-prompt. The always-on rules a room is given
(a project's AGENTS.md / CLAUDE.md, the workspace skill) are resent on every model call. A project can mark a
section as on demand by ending its heading with a comment:

    ## Rate limits: policy <!-- on-demand: docs/agents/rate-limits.md | read when adding or changing a route's throttle -->

The prompt then carries the heading and one stable line in place of the body:

    ## Rate limits: policy
    (more: docs/agents/rate-limits.md - read when adding or changing a route's throttle)

The body belongs in the named file, which the project's owner writes; the rig never edits project files. The
section runs from its heading to the next heading of the same or a higher level (headings inside code fences
do not count). The output depends only on the text and on whether the file exists, so the prompt prefix stays
byte-identical from call to call and from room to room, and prompt caching is not disturbed.

A path may also start with `@rig/`: the file is `<rig_dir>/<rest>`, a directory of the rig's own (the canvas's
`prompts/`). That is how the rig's workspace skill, which belongs to no project, moves a section out. The pointer
then names the absolute path, which the room can open. `extract()` returns the text of those sections, grouped by
file, so the one template stays the single source of both halves (oh-workspace-skill writes the files).

A section stays inline, marker stripped, when
  - the marker lacks a path or a trigger, or the path is absolute or leaves the project (`..`);
  - `base_dir` is given and `base_dir/<path>` is not a file, or an `@rig/` file is not in `rig_dir` (never point a
    room at a file that is not there);
  - `inline=True` (the owner's switch `rooms.repo_context_on_demand` is off);
  - the heading or body carries a safety rule (SAFETY below): the rules about secrets, destructive commands
    and credentials are never moved out of the prompt, whatever the marking says.
"""
import os
import re

MARKER = re.compile(r"^(?P<head>(?P<hashes>#{1,6})[ \t]+.*?)[ \t]*<!--[ \t]*on-demand:(?P<spec>.*?)-->[ \t]*$")
HEADING = re.compile(r"^(#{1,6})[ \t]+\S")
FENCE = re.compile(r"^[ \t]*(```|~~~)")
RIG = "@rig/"

# Rules that stay in the prompt. Matched against the section's heading and body, case-insensitively.
SAFETY = re.compile(r"\bnever\b|\bsecrets?\b|credential|api[ _-]?keys?|ніколи|секрет", re.I)


def _spec(raw):
    """`path | trigger` -> (path, trigger), or None when it is not usable."""
    path, sep, trigger = raw.partition("|")
    path, trigger = path.strip(), trigger.strip()
    trigger = re.sub(r"^read when\s+", "", trigger, flags=re.I)        # `read when` is written once, by pointer()
    if not sep or not path or not trigger or "\n" in raw:
        return None
    rel = path[len(RIG):] if path.startswith(RIG) else path
    if not rel or os.path.isabs(rel) or rel.startswith(("/", "\\", "~")) or ".." in re.split(r"[\\/]", rel):
        return None
    return path, trigger


def pointer(path, trigger):
    return "(more: %s - read when %s)" % (path, trigger)


def _walk(content):
    """The text as ("line", text) and ("section", marker match, body lines): a marked heading and what it holds."""
    lines = content.split("\n")
    i, fenced = 0, False
    while i < len(lines):
        line = lines[i]
        if FENCE.match(line):
            fenced = not fenced
        found = None if fenced else MARKER.match(line)
        if not found:
            yield "line", line, None
            i += 1
            continue
        level = len(found.group("hashes"))
        end, in_fence = i + 1, False
        while end < len(lines):
            if FENCE.match(lines[end]):
                in_fence = not in_fence
            elif not in_fence:
                nxt = HEADING.match(lines[end])
                if nxt and len(nxt.group(1)) <= level:
                    break
            end += 1
        yield "section", found, lines[i + 1:end]
        i = end


def _safe_to_move(found, body):
    return not SAFETY.search(found.group("head") + "\n" + "\n".join(body))


def apply(content, base_dir=None, rig_dir=None, inline=False):
    """Return `content` with its marked sections replaced by pointers; text without a marker is returned as is."""
    if "on-demand:" not in content:
        return content
    out = []
    for kind, found, body in _walk(content):
        if kind == "line":
            out.append(found)
            continue
        spec = _spec(found.group("spec"))
        head = found.group("head")
        keep = inline or spec is None or not _safe_to_move(found, body)
        shown = None
        if not keep and spec[0].startswith(RIG):
            shown = os.path.join(rig_dir or "", spec[0][len(RIG):])
            keep = not rig_dir or not os.path.isfile(shown)
        elif not keep:
            shown = spec[0]
            keep = base_dir is not None and not os.path.isfile(os.path.join(base_dir, shown))
        if keep:
            out.append(head)
            out.extend(body)
        else:
            tail = 0
            while tail < len(body) and body[len(body) - 1 - tail].strip() == "":
                tail += 1
            out.extend([head, pointer(shown, spec[1])] + [""] * tail)
    return "\n".join(out)


def extract(content):
    """`{file under rig_dir: text}` of the `@rig/` sections `apply` would move: each heading, marker stripped, and its body."""
    files = {}
    for kind, found, body in _walk(content):
        if kind != "section":
            continue
        spec = _spec(found.group("spec"))
        if spec is None or not spec[0].startswith(RIG) or not _safe_to_move(found, body):
            continue
        text = "\n".join([found.group("head")] + body).rstrip("\n") + "\n"
        name = spec[0][len(RIG):]
        files[name] = files[name] + "\n" + text if name in files else text
    return files
