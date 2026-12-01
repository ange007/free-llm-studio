"""`rigcore.merge.squash` - how a task lands on its base: ONE squashed commit per task (owner, 2026-10-27).

The merge (`merge.finish.git_finish_branch`) and the resolver's patch (`merge.conflicts.apply_conflict_patch`) both land as one commit on
the base: the task's work and its task file's move to `done/` together, the subject the task's id, the body naming the rooms, the branch
and where its own commits are kept - `refs/rig/merged/<task>/<cid8>`, the branch head, archived before the branch is deleted (mirror-sync
carries `refs/rig/merged` to the /srv/git mirror, so the backup holds it). The commit is built on the base's head as it is NOW, and when the
base moves before the advance (another rig writer committed into it) the build is made again on the new head (`finish.MERGE_ATTEMPTS`): two
branches cut from the same base merge one after the other without anyone pressing twice.

The commit is built without a checkout (2026-11-02): a scratch index and a scratch directory under /tmp of the canvas container, git's
plumbing against the project's own object store. The squash is `git merge-tree --write-tree` (the attributes read from the base, as the
checkout of the base the old build merged in had them), the patch is `git apply --cached`; only `docs/TASKS` of the result is written out,
for the task file's move (`finish._task_close_move_commands`) and the parents it closes (`finish.parents_closed_by`); the commit is
`commit-tree` with the base as its one parent. Measured on CT 109 over the NFS projects share: the scratch worktree this replaces cost
kontrl 82 s to add and 21 s to remove (pie-js 26 + 8 s) for a 1 s squash and commit; the plumbing build is 0.55 s (pie-js 0.2 s), and it
lands the same tree. No ref moves and no hook runs here; the advance (`finish.advance_base`) is the one write of the base.

This module builds the shell and reads its answers; it moves nothing itself."""
import base64
import re
import shlex
import uuid

import rigcore.common as _common
import rigcore.common.taskconflict as _taskconflict

IDENT = "-c user.name=agent -c user.email=agent@local"
ARCHIVE_PREFIX = "refs/rig/merged"
MERGED_LINE = "file: %s merged, task moved to done/"          # the close line `mergetruth`'s probe and the throughput page find (`--grep`)
_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,180}$")
SCRATCH_PARENT = "/tmp"                                         # the canvas container's own disk, never the NFS projects share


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


# ------------------------------------------------------------------------------------------- the scratch index


def scratch_dir(kind, cid, project):
    """`/tmp/rig-<kind>-<cid8>-<project>-<token>`: the scratch index (`index`), the written-out `docs/TASKS` (`tree/`) and the message of one
    merge. The token makes it this call's own: nothing another build of the same room does can remove it."""
    clean = lambda text: re.sub(r"[^A-Za-z0-9_.-]", "_", str(text or "").strip("/"))      # noqa: E731
    return "%s/rig-%s-%s-%s-%s" % (SCRATCH_PARENT, clean(kind) or "build", clean(cid)[:8] or "room", clean(project)[:80] or "project",
                                   uuid.uuid4().hex[:8])


def scratch_tree(scratch):
    """The directory a build wrote `docs/TASKS` into: where the task file moves and where the parents' facts are read."""
    return scratch + "/tree"


def scratch_lines(canon, scratch, fresh=False, fail=""):
    """The shell prelude every step of a build starts with: git pointed at the project's own repository (`canon`) with the scratch index and
    the scratch directory as its index and work tree, the shell standing in that directory. Nothing outside `scratch` is written but objects.
    `fresh`: the scratch directory is made anew. `fail`: the mark printed with `1` when the prelude cannot be set up."""
    q = shlex.quote
    stop = ('echo "%s1"; exit 0' % fail) if fail else "exit 0"
    lines = ["export LC_ALL=C", "S=%s" % q(scratch)]
    if fresh:
        lines += ['rm -rf "$S"', 'mkdir -p "$S/tree" || { %s; }' % stop]
    return lines + [
        'GD=$(git -C %s rev-parse --path-format=absolute --git-common-dir 2>&1) || { printf "%%s\\n" "$GD" | tail -2; %s; }' % (q(canon), stop),
        'export GIT_DIR="$GD" GIT_INDEX_FILE="$S/index" GIT_WORK_TREE="$S/tree"',
        'cd "$S/tree" || { %s; }' % stop,
    ]


# the task files of what the index holds, written out as a checkout writes them (filters, line endings): what the move works on
TASKS_OUT = "git ls-files -z -- docs/TASKS | git checkout-index -f -z --stdin"

_SQUASH = r'''git read-tree @BASE@ || { echo "RIG_ADDED:1"; exit 0; }
echo "RIG_ADDED:0"
echo "RIG_BRANCH:$(git rev-parse --verify -q @BRANCH@)"
OUT=$(git --attr-source=@BASE@ merge-tree --write-tree --name-only --no-messages @BASE@ @BRANCH@ 2>&1); MRC=$?
if [ "$MRC" != 0 ] && [ "$MRC" != 1 ]; then printf '%s\n' "$OUT" | tail -3; exit 0; fi
git read-tree "$(printf '%s\n' "$OUT" | head -1)" || exit 0
CONF=""
[ "$MRC" = 1 ] && CONF=$(printf '%s\n' "$OUT" | tail -n +2 | grep -v '^$' | tr '\n' ' ')
if [ -n "$CONF" ]; then
  ALLGEN=1
  for f in $CONF; do HIT=0; for g in @GENERATED@; do [ "$f" = "$g" ] && HIT=1; done; rig_task_path "$f" && HIT=1; [ "$HIT" = 0 ] && ALLGEN=0; done
  # a generated file or a task file (`common.taskconflict`) takes the base's copy; a task file the base no longer has is removed
  if [ "$ALLGEN" = 1 ] && ( for f in $CONF; do E=$(git ls-tree @BASE@ -- "$f"); if [ -n "$E" ]; then printf '%s\n' "$E" | git update-index --index-info || exit 1;
                             elif rig_task_path "$f"; then git update-index --force-remove -- "$f" || exit 1; else exit 1; fi; done ); then
    echo "RIG_AUTOGEN:$CONF"
  else
    echo "RIG_CONFLICTS:$CONF"
  fi
fi'''


def build_script(canon, scratch, base_sha, branch, generated, task="", strip=()):
    """The scratch index at `base_sha` with the branch squashed onto it (`git merge-tree --write-tree`, nothing checked out), `docs/TASKS` of
    the result written into `scratch_tree(scratch)`, NOT committed. A conflict whose every path is a generated one (`finish.generated_paths_for`)
    or a task file (`common.taskconflict`: under `docs/TASKS/`, not `task`'s own `done/` file) takes the base's copy; any other prints its paths.
    `strip` (design C5): paths a cut-over project's merge must not carry - `docs/TASKS` and any tracked `docs/plans/PLAN-<task>*` of a branch
    cut before the cut-over - removed from the scratch index before the tree is written out, so the base never gains them back.
    Prints `RIG_ADDED:<rc>` (the scratch index), `RIG_BRANCH:<branch head>`, `RIG_AUTOGEN:<paths>` or `RIG_CONFLICTS:<paths>`, then `RIG_BUILT`;
    a merge git cannot make at all (no such branch, unrelated histories) ends before `RIG_BUILT`."""
    q = shlex.quote
    body = (_SQUASH.replace("@BASE@", q(base_sha)).replace("@BRANCH@", q(branch))
            .replace("@GENERATED@", " ".join(q(g) for g in generated) or "''"))
    strip_lines = ([("git rm -r -q --cached --ignore-unmatch %s" % " ".join(q(path) for path in strip))] if strip else [])
    return _common.NL.join(scratch_lines(canon, scratch, fresh=True, fail="RIG_ADDED:") + [_taskconflict.shell(task), body]
                           + strip_lines + [TASKS_OUT, 'echo "RIG_BUILT"'])


def resolver_patch_script(canon, scratch, base_sha, branch, patch, strip=()):
    """The scratch index at `base_sha` with a resolver's `patch` applied to it (`git apply --cached`), `docs/TASKS` written out as in
    `build_script`, NOT committed. `strip` (design C5) removes the paths a cut-over project's merge must not carry - `docs/TASKS` and any
    tracked `docs/plans/PLAN-<task>*` of a branch cut before the cut-over - from the index after the patch, before the tree is written out.
    Prints `RIG_ADDED:<rc>`, `RIG_BRANCH:<branch head>`, `RIG_APPLIED:yes|no` (git's reason after `no`), then the files
    the patch changes after `RIG_FILES` and its `--shortstat` after `RIG_STAT`."""
    q = shlex.quote
    b64 = base64.b64encode(str(patch).encode("utf-8")).decode("ascii")
    strip_lines = ([("git rm -r -q --cached --ignore-unmatch %s" % " ".join(q(path) for path in strip))] if strip else [])
    return _common.NL.join(scratch_lines(canon, scratch, fresh=True, fail="RIG_ADDED:") + [
        'git read-tree %s || { echo "RIG_ADDED:1"; exit 0; }' % q(base_sha),
        'echo "RIG_ADDED:0"',
        'echo "RIG_BRANCH:$(git rev-parse --verify -q %s)"' % q(branch),
        'echo %s | base64 -d > "$S/patch"' % b64,
        'if git apply --cached "$S/patch" 2>"$S/patch.err"; then',
        '  echo "RIG_APPLIED:yes"',
        "else",
        '  echo "RIG_APPLIED:no"',
        '  tail -c 2000 "$S/patch.err"',
        "fi",
    ] + strip_lines + [
        TASKS_OUT,
        'echo "RIG_FILES"',
        "git diff --cached --name-only %s" % q(base_sha),
        'echo "RIG_STAT"',
        "git diff --cached --shortstat %s" % q(base_sha),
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


def commit_script(canon, scratch, base_sha, text, move_lines=()):
    """In the scratch index a build left: the task file's move (`move_lines`, `finish._task_close_move_commands(..., into="$RIGMSG")`, which
    adds the close line to the message when the file moved), then ONE commit of the index on top of `base_sha` (`commit-tree`; the message
    cleaned as `git commit -F` cleans it). A squash that adds nothing (the branch only touched a generated file the base's copy won) is still
    the task's one commit, empty: the merge is recorded where it landed. Prints `RIG_HEAD:<sha>` after a commit that was made."""
    b64 = base64.b64encode(str(text).encode("utf-8")).decode("ascii")
    return _common.NL.join(scratch_lines(canon, scratch) + [
        'RIGMSG="$S/message"',
        'echo %s | base64 -d > "$RIGMSG"' % b64,
    ] + list(move_lines) + [
        'TREE=$(git write-tree) && C=$(git stripspace < "$RIGMSG" | git %s commit-tree "$TREE" -p %s) && echo "RIG_HEAD:$C"'
        % (IDENT, shlex.quote(base_sha)),
    ])


def read_commit(text):
    """The commit `commit_script` made, "" when none was."""
    for line in str(text or "").splitlines():
        if line.startswith("RIG_HEAD:"):
            return line.split(":", 1)[1].strip()
    return ""


def prune_script(scratch):
    """The scratch directory gone: it is the whole of a build's state (no worktree is registered, no ref names its commit)."""
    return "rm -rf %s" % shlex.quote(scratch)


__all__ = ["ARCHIVE_PREFIX", "IDENT", "MERGED_LINE", "SCRATCH_PARENT", "TASKS_OUT", "resolver_patch_script", "archive_ref", "build_script",
           "commit_script", "message", "prune_script", "read_build", "read_commit", "scratch_dir", "scratch_lines", "scratch_tree"]
