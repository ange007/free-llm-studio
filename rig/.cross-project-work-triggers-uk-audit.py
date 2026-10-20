#!/usr/bin/env python3
"""rig-i18n-2026-09-22-a: cross-project-work's Ukrainian triggers re-run through 98fbdc0's own test.

98fbdc0 (2026-09-22) removed the English triggers `shared`, `dependency`, `both`, `refactor` from
cross-project-work/SKILL.md because they matched the rig's own boilerplate (DISPATCH_BRIEF's
"Boundaries: no new dependency... no refactor...", the code-index limits paragraph's "invisible to
both") and so fired on every ordinary room, not on a genuine cross-project question. It never checked
the Ukrainian equivalents left in the same `triggers:` list.

Re-running that same test (grep the rig's own English+Ukrainian boilerplate that a model actually
reads - not a person-facing UI string or a Telegram operator message) found two literal hits, both in
bridge.py text sent straight into a room's own conversation:

  - "спільна" - worktree_shared_folder ("`%s` - спільна тека проєкту, яку правлять усі інші задачі"),
    sent by worktree_brief() as part of every dispatched room's own assignment message, and
    loop_extra_errors ("причина зазвичай спільна"), sent by send_message() as a stuck-loop nudge.
  - "залежності" - worktree_vendor_note ("гілка справді змінює залежності") and
    project_brief_commission ("локальні залежності, що вже написано в репо"), both also sent via
    send_message()/worktree_brief() to every room.

Every other Ukrainian trigger in the list (спільний, спільного, спільне, перетин, перетинається,
залежність, залежить, використовує, використовується, "хто ще", вплив, рефактор, пакет) was grepped
across the same corpus (DISPATCH_NOTES, DISPATCH_BRIEF, bridge.py's MSG_EN/MSG_UK in full, the
workspace skill, claude-commands/rig-scan.md and rig-tasks.md as the task-file templates) and found
only in human-facing text (review-server's own browser-UI dictionary, bridge.py say2() operator
messages, a Telegram-input complexity classifier never shown to a model) or not at all - so per "keep
or drop on evidence, not on suspicion" they stay.

Only `спільна` and `залежності` are dropped; every other trigger is unchanged.

No ast.parse (this is Markdown front matter, not Python); the check instead is that the file still
parses as one `---`-delimited front matter block with a `triggers:` line, done by the caller reading
the result back. Idempotent (checked against the new line), .bak- beside the changed file, atomic
replace after fsync, mode preserved via shutil.copystat.
"""
import os
import pathlib
import shutil
import sys

LIVE = "/root/.openhands-canvas/skills/cross-project-work/SKILL.md"
SLUG = "cross-project-work-triggers-uk-audit"

target = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else LIVE)
src = original = target.read_text(encoding="utf-8")

OLD = (
    "triggers: [спільний, спільного, спільне, спільна, перетин, перетинається, залежність, "
    "залежності, залежить, dependencies, dependents, consumers, використовує, використовується, "
    "хто ще, вплив, impact, monorepo, sibling, рефактор, breaking, components, foundation, пакет, "
    "package]"
)
NEW = (
    "triggers: [спільний, спільного, спільне, перетин, перетинається, залежність, залежить, "
    "dependencies, dependents, consumers, використовує, використовується, хто ще, вплив, impact, "
    "monorepo, sibling, рефактор, breaking, components, foundation, пакет, package]"
)
if NEW not in src:
    if OLD not in src:
        sys.exit('anchor missing')
    src = src.replace(OLD, NEW, 1)

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

assert src.startswith("---\n") and "\n---\n" in src, "front matter block broken"
assert "triggers: [" in src.split("\n---\n", 1)[0]

backup = target.with_name(target.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(target, backup)

tmp = target.with_name(target.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(src)
    fh.flush()
    os.fsync(fh.fileno())
shutil.copystat(target, tmp)
os.replace(tmp, target)

installed = target.read_text(encoding="utf-8")
trig_line = next(l for l in installed.splitlines() if l.startswith("triggers:"))
assert "спільна," not in trig_line and "залежності," not in trig_line, "drop did not take"
assert "спільний," in trig_line and "залежність," in trig_line, "an unrelated word got dropped too"
print("%s: installed into %s (backup %s)" % (SLUG, target, backup.name))
