"""`/diff` in Telegram asked endpoints that do not exist, and answered "no changes".

Measured 05.09.2026 against the running build (canvas 1.16.0, API 1.44.0). The bridge has:

    oh_get("/app-conversations/%s/git/changes" % cid, path="/workspace/" + project)
    oh_get("/app-conversations/%s/git/diff" % cid, path=path)

Neither path is in `/openapi.json`. The whole git surface is four server-level endpoints:

    GET /api/git/changes             ?path (required) &ref
    GET /api/git/diff                ?path (required) &ref &commit
    GET /api/git/commits             ?path (required) &limit
    GET /api/git/commits/{sha}/changes  ?path (required)

So every `/diff` call raised, and the handler's `except: continue` turned that into
«Змін у жодному з проектів немає» — a command that reports the opposite of the truth. Worse than an
error message, because it reads like an answer.

Fixed by using the real endpoints, and by asking about the **task's own tree**: a task with a worktree
does its work there, while `/workspace/<project>` is the canonical checkout that sits on master and is
almost always clean. That is the same mistake already documented at the other call site — "перевірка в
ній відповідала «нічого немає» про роботу, якої не бачила".

Adds `/diff commits` on top, from the two endpoints nothing used yet: the last commits of the task's
tree, and the files each one touched.
"""
import pathlib

PATH = pathlib.Path('/opt/stacks/oh-telegram/bridge.py')
BACKUP = pathlib.Path('/opt/stacks/oh-telegram/bridge.py.bak-gitapi')

source = PATH.read_text(encoding='utf-8')

if 'def task_repo(' in source:
    raise SystemExit('already patched')

BACKUP.write_text(source, encoding='utf-8')

OLD = '''def git_changes(cid, project):
    return oh_get("/app-conversations/%s/git/changes" % cid, path="/workspace/" + project)


def git_diff(cid, path):
    """The endpoint returns both sides, not a patch, so the patch is built here."""
    import difflib

    d = oh_get("/app-conversations/%s/git/diff" % cid, path=path)'''

NEW = '''def task_repo(cid, project=None, row=None):
    """Where this task's work actually is: its worktree, or the canonical checkout of the project.

    A task with a worktree commits there; `/workspace/<project>` stands on master and is almost always
    clean, so asking it about changes answers "nothing" about work it cannot see.
    """
    row = row if row is not None else (recall_goal(cid) or {})
    home = task_home(cid, row)
    if home:
        return home
    if not project:
        apps = row_projects(row)
        project = apps[0] if apps else ""
    return "%s/%s" % (CANVAS_PROJECT_ROOT, project)


def git_changes(cid, project):
    """Changed files, from the server rather than from a shell.

    `/api/git/changes` is server-level and takes an absolute `path`: there is no per-conversation git
    route in this build (checked in /openapi.json, 05.09.2026), and the one this used to call answered
    404 on every invocation.
    """
    return oh_get("/git/changes", path=task_repo(cid, project))


def git_commits(cid, project=None, limit=10):
    """The task tree's recent commits — `/api/git/commits`, previously unused."""
    return oh_get("/git/commits", path=task_repo(cid, project), limit=limit)


def git_commit_changes(cid, sha, project=None):
    """Which files one commit touched — `/api/git/commits/{sha}/changes`, previously unused."""
    return oh_get("/git/commits/%s/changes" % sha, path=task_repo(cid, project))


def git_diff(cid, path):
    """The endpoint returns both sides, not a patch, so the patch is built here."""
    import difflib

    d = oh_get("/git/diff", path=path)'''

if OLD not in source:
    raise SystemExit('anchor for the git helpers not found')

source = source.replace(OLD, NEW, 1)

# `/diff commits` — the listing, in front of the per-file branch of the same command.
CMD_OLD = '''        target = rest.strip()
        if target:
            try:
                kind, patch = git_diff(cid, target)'''

CMD_NEW = '''        target = rest.strip()
        if target in ("commits", "коміти"):
            try:
                rows = git_commits(cid, limit=10)
            except Exception as e:                               # noqa: BLE001
                say2(chat_id, thread, "Не дістав коміти: %s" % str(e)[:300])
                return
            items = rows if isinstance(rows, list) else (rows.get("commits") or rows.get("items") or [])
            if not items:
                say2(chat_id, thread, "Комітів у дереві задачі немає.")
                return
            lines = []
            for it in items[:10]:
                sha = str(it.get("sha") or it.get("id") or "")[:8]
                subject = " ".join(str(it.get("message") or it.get("subject") or "").split())[:70]
                touched = ""
                try:
                    changed = git_commit_changes(cid, sha)
                    names = changed if isinstance(changed, list) else (changed.get("changes") or [])
                    touched = " — %d файл(ів)" % len(names) if names else ""
                except Exception:                                # noqa: BLE001
                    pass
                lines.append("<code>%s</code> %s%s" % (sha, subject, touched))
            say2(chat_id, thread, "\\n".join(lines))
            return
        if target:
            try:
                kind, patch = git_diff(cid, target)'''

if CMD_OLD not in source:
    raise SystemExit('anchor for the /diff command not found')

source = source.replace(CMD_OLD, CMD_NEW, 1)

PATH.write_text(source, encoding='utf-8')

import ast

ast.parse(source)
print('bridge.py: git helpers point at the real endpoints, /diff commits added, parses')
print('backup:', BACKUP.name)
