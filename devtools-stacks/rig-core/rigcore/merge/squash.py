"""`rigcore.merge.squash` - how a task lands on its base: ONE squashed commit per task (owner, 2026-10-27).

The merge (`merge.finish.git_finish_branch`) and the resolver's patch (`merge.conflicts.apply_conflict_patch`) both land as one commit on
the base: the task's work and its task file's move to `done/` together, the subject the task's id, the body naming the rooms, the branch
and where its own commits are kept - `refs/rig/merged/<task>/<cid8>`, the branch head, archived before the branch is deleted (mirror-sync
carries `refs/rig/merged` to the /srv/git mirror, so the backup holds it). The commit is built in a scratch worktree cut from the base's
head as it is NOW, and when the base moves before the advance (another rig writer committed into it) the build is made again on the new
head (`finish.MERGE_ATTEMPTS`): two branches cut from the same base merge one after the other without anyone pressing twice.

This module builds the shell and reads its answers; it moves nothing itself."""
import base64
import re
import shlex

import rigcore.common as _common

IDENT = "-c user.name=agent -c user.email=agent@local"
ARCHIVE_PREFIX = "refs/rig/merged"
MERGED_LINE = "file: %s merged, task moved to done/"          # the close line `mergetruth`'s probe and the throughput page find (`--grep`)
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")


def archive_ref(task_slug, branch, cid):
    """`refs/rig/merged/<task>/<cid8>`: where the room's own commits are kept once its branch is gone. The task's id when it is a safe ref
    word, else the branch's last segment."""
    name = task_slug if _SAFE.match(str(task_slug or "")) else str(branch or "").rsplit("/", 1)[-1]
    name = name if _SAFE.match(name) else "task"
    return "%s/%s/%s" % (ARCHIVE_PREFIX, name, str(cid)[:8])


def message(subject, title, rooms, branch, head, ref, why):
    """The squashed commit's message: the subject (the task's id), then the title when it says more, the rooms, the branch at its head and its
    archive ref, the gate it passed. The task-file close line is added by the move itself (`MERGED_LINE`), only when the file moved."""
    lines = [" ".join(str(subject or "task").split())[:200], ""]
    title = " ".join(str(title or "").split())
    if title and title != lines[0]:
        lines += [title, ""]
    lines.append("rooms: %s" % ", ".join(str(r)[:8] for r in rooms if r))
    lines.append("branch: %s at %s, its commits kept as %s" % (branch, str(head or "?")[:12], ref))
    if str(why or "").strip():
        lines.append("gate: %s" % " ".join(str(why).split())[:300])
    return _common.NL.join(lines) + _common.NL


def build_script(canon, merge_root, merge_checkout, base_sha, branch, generated):
    """The scratch worktree at `base_sha` with the branch squashed onto it, staged and NOT committed. A conflict whose every path is a
    generated one (`finish.generated_paths_for`) takes the base's copy; any other prints its paths. Prints `RIG_ADDED:<rc>`, `RIG_BRANCH:<branch head>`,
    `RIG_AUTOGEN:<paths>` or `RIG_CONFLICTS:<paths>`, then `RIG_BUILT`."""
    q = shlex.quote
    genset = " ".join(q(g) for g in generated) or "''"
    return _common.NL.join([
        "export LC_ALL=C",
        "mkdir -p %s" % q(merge_root),
        "git -C %s worktree remove --force %s >/dev/null 2>&1 || true" % (q(canon), q(merge_checkout)),
        "OUT=$(git -C %s worktree add --detach %s %s 2>&1); RC=$?; printf '%%s\\n' \"$OUT\" | tail -3; echo \"RIG_ADDED:$RC\"" % (q(canon), q(merge_checkout), q(base_sha)),
        "[ \"$RC\" = 0 ] || exit 0",
        "cd %s || exit 0" % q(merge_checkout),
        "echo \"RIG_BRANCH:$(git rev-parse --verify -q %s)\"" % q(branch),
        "git %s merge --squash %s 2>&1 | tail -5" % (IDENT, q(branch)),
        'CONF=$(git diff --name-only --diff-filter=U | tr "\\n" " ")',
        'if [ -n "$CONF" ]; then',
        '  ALLGEN=1',
        '  for f in $CONF; do HIT=0; for g in %s; do [ "$f" = "$g" ] && HIT=1; done; [ "$HIT" = 0 ] && ALLGEN=0; done' % genset,
        '  if [ "$ALLGEN" = 1 ] && git checkout --ours -- $CONF && git add -- $CONF; then echo "RIG_AUTOGEN:$CONF"; else echo "RIG_CONFLICTS:$CONF"; fi',
        'fi',
        'echo "RIG_BUILT"',
    ])


def read_build(text):
    """`{added, head, autogen, conflicts, done}` out of `build_script`'s output."""
    got = {"added": "", "head": "", "autogen": "", "conflicts": "", "done": False}
    for line in str(text or "").splitlines():
        for mark, key in (("RIG_ADDED:", "added"), ("RIG_BRANCH:", "head"), ("RIG_AUTOGEN:", "autogen"), ("RIG_CONFLICTS:", "conflicts")):
            if line.startswith(mark):
                got[key] = line.split(":", 1)[1].strip()
        if line.strip() == "RIG_BUILT":
            got["done"] = True
    return got


def commit_script(merge_checkout, text, move_lines=()):
    """In the scratch worktree: the task file's move (`move_lines`, `finish._task_close_move_commands(..., into="$RIGMSG")`, which adds the
    close line to the message when the file moved), then ONE commit of everything staged. A squash that adds nothing (the branch only touched
    a generated file the base's copy won) is still the task's one commit, empty: the merge is recorded where it landed. Prints `RIG_HEAD:<sha>`
    after a commit that was made."""
    b64 = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
    return _common.NL.join([
        "export LC_ALL=C",
        "cd %s || exit 0" % shlex.quote(merge_checkout),
        'RIGMSG=$(mktemp)',
        'echo %s | base64 -d > "$RIGMSG"' % b64,
    ] + list(move_lines) + [
        'BEFORE=$(git rev-parse HEAD)',
        'git %s commit -q --allow-empty -F "$RIGMSG" 2>&1 | tail -3' % IDENT,
        'AFTER=$(git rev-parse HEAD); [ "$AFTER" != "$BEFORE" ] && echo "RIG_HEAD:$AFTER"',
        'rm -f "$RIGMSG"',
    ])


def read_commit(text):
    """The commit `commit_script` made, "" when none was."""
    for line in str(text or "").splitlines():
        if line.startswith("RIG_HEAD:"):
            return line.split(":", 1)[1].strip()
    return ""


__all__ = ["ARCHIVE_PREFIX", "IDENT", "MERGED_LINE", "archive_ref", "build_script", "commit_script", "message", "read_build", "read_commit"]
