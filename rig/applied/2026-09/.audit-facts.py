# -*- coding: utf-8 -*-
"""The audit was about to call a room that did work "left nothing behind".

`a2adfd24` edited `Utils.php` (a colour check and a try/catch), then stopped because the wrapper refused a
command with shell metacharacters - and never wrote a line into its task file. "The task file is untouched"
is a true and useful fact; "the room produced nothing" is a different claim, and only the second one would
justify throwing the transcript away.

So the report carries three facts and judges none of them: the file was not written, whether the project has
uncommitted edits, and what the room itself says it did (`agent_final_response` - the canvas has an endpoint
for exactly that closing text). The automatic replacement stays where it is safe: a lane the guard calls
unusable, where no work was possible at all.

Every pattern is normalised to LF first - the same shell that carried this file turns newlines into CRLF, and
a multi-line pattern then matches nothing.
"""
import ast
import io

TOOL = "/usr/local/bin/room-outcome-audit"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, used twice
text = lf(io.open(TOOL, encoding="utf-8").read())

OLD = lf('''        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]''')
NEW = lf('''        lane = str((((room.get("agent") or {}).get("llm") or {}).get("model")) or "").split("/")[-1]
        edits = project_edits(project)
        closing = final_words(cid)''')
if "edits = project_edits(project)" not in text:
    assert OLD in text, "the lane line moved"
    text = text.replace(OLD, NEW, 1)

HELPERS = lf('''
def project_edits(project):
    """Whether the project has uncommitted changes at all.

    Not proof of authorship, but it separates "a room that wrote nothing" from "a room that wrote code and no
    notes", and those two deserve different answers.
    """
    import subprocess
    root = os.path.join(PROJECTS, project)
    try:
        # `safe.directory` is passed per call: these repositories sit on an NFS mount owned by another uid and
        # git refuses them outright ("dubious ownership"). `--untracked-files=no` keeps the call at 0.4 s
        # instead of the 10.6 s a full scan costs on this mount.
        result = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "status",
                                 "--porcelain", "--untracked-files=no"],
                                capture_output=True, text=True, timeout=120)
        return len([1 for line in (result.stdout or "").splitlines() if line.strip()])
    except Exception:                                             # noqa: BLE001 - a count we can live without
        return -1


def final_words(cid):
    """The room's own closing text, from the endpoint the canvas has for it."""
    try:
        answer = call(CANVAS + "/api/conversations/%s/agent_final_response" % cid, timeout=60)
        return str(answer.get("response") or "")[:600]
    except Exception:                                             # noqa: BLE001
        return ""

''')
if "def project_edits(" not in text:
    text = text.replace(lf("\ndef main():"), HELPERS + lf("\ndef main():"), 1)

OLD = lf('''            tell("*A room finished but left nothing behind.*\\n`%s` ran %d min on `%s` and `%s` has not "
                 "changed since before it started. The lane answers, so this is a judgement: read the "
                 "transcript before dispatching it again.\\n%s"
                 % (cid[:8], empty_for, lane or "?", task,
                    "http://canvas.local/canvas/conversations/" + cid))''')
NEW = lf('''            tell("*A room finished without writing into its task file.*\\n"
                 "`%s` ran %d min on `%s`; `%s` has not changed since before it started, and the project has "
                 "%s. The lane answers, so what to do with this is a judgement - and here is what the room "
                 "says it did:\\n\\n%s\\n\\n%s"
                 % (cid[:8], empty_for, lane or "?", task,
                    ("no uncommitted edits" if edits == 0 else
                     ("%d changed files" % edits if edits > 0 else "an unreadable git state")),
                    closing or "_it said nothing_",
                    "http://canvas.local/canvas/conversations/" + cid))''')
if "without writing into its task file" not in text:
    assert OLD in text, "the report block moved"
    text = text.replace(OLD, NEW, 1)

ast.parse(text)
io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
print("  the audit reports three facts and judges none")
