"""`rigcore.common.taskreplay` - the task store's history, built from the base branch's (bookkeeping design 2026-10-23, step 3).

`replay` walks `git rev-list --first-parent --reverse <base> -- docs/TASKS docs/plans`. For each commit it builds the tree of the STORE paths
from that commit's own subtrees (`mktree`: its `docs/TASKS` without the derived `index.json`, plus the room plans `docs/plans/PLAN-<task>*.md`
under `docs/TASKS/plans/`) and writes a `commit-tree` with the original author, committer and dates, the original subject and a body line
`base <sha12>`. First parent keeps "when it reached the base" exact (a room's `--no-ff` merge is one commit), and a history of many commits, not
one import commit, is what `taskfile.open_at_close` and `state.inputs._reopened` need: one import would make every follow-up "obsolete".

`shadow` is the dry run: it does the same into a SCRATCH repository that borrows the project's objects (an alternates file), then compares, commit
by commit, the files the store holds with `<base commit>:docs/TASKS` read another way (`ls-tree -r`), and reports. It writes nothing in the project.

Standard library plus `taskstore`.
"""
import os
import re
import shutil
import subprocess
import tempfile

import rigcore.common.basebranch as _basebranch
import rigcore.common.filestore as _fs
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskstore as _store

SOURCE_PATHS = ("docs/TASKS", "docs/plans")
PLANS = "plans"
BASE_LINE = re.compile(r"^base ([0-9a-f]{12})$", re.M)
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
SHOWN = 12                                     # mismatches named per run in `shadow_lines`


def _cleaned(out):
    return out.decode("utf-8", "replace").strip()


def _ls(src, tree, recursive=False, paths=()):
    """`[(mode, type, sha, name)]` of `tree` (`-z`: names are never quoted)."""
    args = ["ls-tree", "-z"] + (["-r"] if recursive else []) + [tree] + (["--"] + list(paths) if paths else [])
    code, out, _err = _store.git(src, *args, timeout=120)
    rows = []
    for row in (out.decode("utf-8", "replace").split("\0") if code == 0 else []):
        meta, _tab, name = row.partition("\t")
        parts = meta.split()
        if len(parts) == 3:
            rows.append((parts[0], parts[1], parts[2], name))
    return rows


def _mktree(dst, rows):
    data = "".join("%s %s %s\t%s\0" % row for row in rows).encode("utf-8")
    code, out, err = _store.git(dst, "mktree", "-z", data=data)
    return (_cleaned(out), "") if code == 0 else ("", "mktree: " + err.strip()[:120])


def _task_ids(task_paths):
    return sorted({os.path.basename(path)[:-3] for path in task_paths if path.endswith(".md")}, key=len, reverse=True)


def room_plan_names(plan_names_in, ids):
    """The `PLAN-*.md` files among `plan_names_in` that are a task's room plan: `PLAN-<id>*.md` for an id of a task file of the same commit."""
    out = []
    for name in plan_names_in:
        stem = name[len("PLAN-"):-3] if name.startswith("PLAN-") and name.endswith(".md") else ""
        if stem and any(stem.startswith(task) for task in ids):
            out.append(name)
    return out


def store_tree(src, dst, commit):
    """`(tree id in dst, why)`: the store's tree of `commit` of `src` (see the module text)."""
    found = {name: (kind, sha) for _mode, kind, sha, name in _ls(src, commit, paths=SOURCE_PATHS)}
    tasks = found.get("docs/TASKS", ("", ""))
    entries, ids = [], []
    if tasks[0] == "tree":
        entries = [row for row in _ls(src, tasks[1]) if row[3] not in {os.path.basename(path) for path in _taskfile.DERIVED}]
        ids = _task_ids(name for _m, kind, _s, name in _ls(src, tasks[1], recursive=True) if kind == "blob")
    plans = found.get("docs/plans", ("", ""))
    if plans[0] == "tree" and ids:
        rows = [row for row in _ls(src, plans[1]) if row[1] == "blob"]
        wanted = set(room_plan_names([row[3] for row in rows], ids))
        kept = [row for row in rows if row[3] in wanted]
        if kept:
            sub, why = _mktree(dst, kept)
            if not sub:
                return "", why
            entries = [row for row in entries if row[3] != PLANS] + [("040000", "tree", sub, PLANS)]
    if not entries:
        return EMPTY_TREE, ""
    docs_tasks, why = _mktree(dst, entries)
    if not docs_tasks:
        return "", why
    docs, why = _mktree(dst, [("040000", "tree", docs_tasks, "TASKS")])
    if not docs:
        return "", why
    return _mktree(dst, [("040000", "tree", docs, "docs")])


def _who(src, commit):
    code, out, _err = _store.git(src, "show", "-s", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd%x00%s", commit)
    parts = _cleaned(out).split("\0") if code == 0 else []
    return parts if len(parts) == 7 else None


def _last_base(root, ref):
    """The base commit the newest store commit of `ref` was replayed from, "" when it names none."""
    head = _store.tip(root, ref)
    if not head:
        return ""
    code, out, _err = _store.git(root, "log", "-1", "--format=%B", head)
    found = BASE_LINE.findall(_cleaned(out)) if code == 0 else []
    if not found:
        return ""
    code, full, _err = _store.git(root, "rev-parse", "--verify", "--quiet", found[-1] + "^{commit}")
    return _cleaned(full) if code == 0 else ""


def replay_base(root, base=""):
    """The base branch to replay: the argument, else the project's (`basebranch.working_base`)."""
    return base or _basebranch.working_base(_basebranch.subprocess_runner(str(root)))


def replay(src, base="", dst=None, ref=_store.REF, incremental=False, force=False):
    """Build (or continue) the store at `ref` of repository `dst` (default `src`) from `base`'s first-parent history in `src`. Returns
    `{"commits", "skipped", "tip", "base", "why"}`: `commits` store commits written, `skipped` base commits whose store tree was the previous one
    (a commit that touched only `index.json`), `why` when refused. An existing store is refused unless `incremental` (continue after the last
    `base <sha12>` it names) or `force` (start again; the old tip is the compare-and-swap's expected value, so a store that moved is refused)."""
    dst = dst or src
    result = {"commits": 0, "skipped": 0, "tip": "", "base": "", "why": ""}
    name = replay_base(src, base)
    code, head, _err = _store.git(src, "rev-parse", "--verify", "--quiet", "refs/heads/%s^{commit}" % name)
    if not name or code != 0:
        result["why"] = "the base branch %r does not resolve" % name
        return result
    head = _cleaned(head)
    result["base"] = head
    old = _store.tip(dst, ref)
    since = ""
    if old and not (incremental or force):
        result["why"] = "the store exists (continue it with --incremental, replace it with --force)"
        return result
    if old and incremental:
        since = _last_base(dst, ref)
        if since and _store.git(src, "merge-base", "--is-ancestor", since, head)[0] != 0:
            since = ""
        if not since:
            result["why"] = "the store does not say which base commit it was built from (or the base was rewritten): replay it with --force"
            return result
    common = _store.git_dir(dst)
    if not common:
        result["why"] = "not a git repository"
        return result
    revs = "%s..%s" % (since, head) if since else head
    code, out, err = _store.git(src, "rev-list", "--first-parent", "--reverse", revs, "--", *SOURCE_PATHS, timeout=300)
    if code != 0:
        result["why"] = "rev-list: " + err.strip()[:120]
        return result
    parent = old if incremental and old else ""
    previous = _cleaned(_store.git(dst, "rev-parse", parent + "^{tree}")[1]) if parent else ""
    try:
        with _store._store_locked(common):
            for commit in _cleaned(out).split():
                who = _who(src, commit)
                tree, why = store_tree(src, dst, commit)
                if not who or not tree:
                    result["why"] = "%s: %s" % (commit[:12], why or "unreadable")
                    break
                if tree == previous or (not previous and tree == EMPTY_TREE):
                    result["skipped"] += 1
                    continue
                sha, why = _store.make_commit(dst, tree, [parent] if parent else [], "%s\n\nbase %s\n" % (who[6], commit[:12]),
                                              author=(who[0], who[1], who[2]), committer=(who[3], who[4], who[5]))
                if not sha:
                    result["why"] = "%s: %s" % (commit[:12], why)
                    break
                parent, previous = sha, tree
                result["commits"] += 1
            if parent and parent != old and not result["why"]:
                code, _out, err = _store.git(dst, "update-ref", "-m", "task store: replay", ref, parent, old or _store.ZERO)
                if code != 0:
                    result["why"] = "update-ref: " + err.strip()[:120]
    except TimeoutError as error:
        result["why"] = str(error)
    result["tip"] = _store.tip(dst, ref)
    return result


def expected_files(src, commit):
    """`{store path: blob}` the base `commit` should be in the store, read WITHOUT `store_tree`: `ls-tree -r` of its `docs/TASKS` and plans."""
    rows = _ls(src, commit, recursive=True, paths=SOURCE_PATHS)
    tasks = {name: sha for _m, kind, sha, name in rows if kind == "blob" and name.startswith("docs/TASKS/") and name not in _taskfile.DERIVED}
    ids = _task_ids(tasks)
    plans = {name[len("docs/plans/"):]: sha for _m, kind, sha, name in rows if kind == "blob" and name.startswith("docs/plans/") and "/" not in name[len("docs/plans/"):]}
    for name in room_plan_names(list(plans), ids):
        tasks["docs/TASKS/%s/%s" % (PLANS, name)] = plans[name]
    return tasks


def _compare(want, have):
    found = []
    for path in sorted(set(want) | set(have)):
        if path not in have:
            found.append({"path": path, "kind": "missing from the store"})
        elif path not in want:
            found.append({"path": path, "kind": "only in the store"})
        elif want[path] != have[path]:
            found.append({"path": path, "kind": "differs"})
    return found


def shadow(src, base="", limit=0):
    """The dry run (see the module text). `{"base", "tip", "commits", "skipped", "compared", "mismatches": [{"commit", "path", "kind"}],
    "final": [...], "why"}`; `limit` compares only the newest N store commits. Nothing in `src` is written: the store is built in a scratch
    repository that reads `src`'s objects through an alternates file, and removed."""
    scratch = tempfile.mkdtemp(prefix="rig-shadow-")
    report = {"base": "", "tip": "", "commits": 0, "skipped": 0, "compared": 0, "mismatches": [], "final": [], "why": ""}
    try:
        common = _store.git_dir(src)
        if not common:
            report["why"] = "not a git repository"
            return report
        if _store.git(scratch, "init", "--bare", "-q")[0] != 0:
            report["why"] = "could not make the scratch repository"
            return report
        _fs.atomic_write(os.path.join(scratch, "objects", "info", "alternates"), os.path.join(common, "objects") + "\n")
        done = replay(src, base, dst=scratch)
        report.update({key: done[key] for key in ("commits", "skipped", "tip")})
        report["base"] = done["base"]
        if done["why"]:
            report["why"] = done["why"]
            return report
        code, out, _err = _store.git(scratch, "log", "--reverse", "--format=%H%x01%B%x02", _store.REF)
        rows = [row for row in (out.decode("utf-8", "replace").split("\x02") if code == 0 else []) if row.strip()]
        pairs = []
        for row in rows:
            sha, _sep, body = row.strip().partition("\x01")
            found = BASE_LINE.findall(body)
            if found:
                pairs.append((sha, found[-1]))
        for sha, b12 in pairs[-limit:] if limit else pairs:
            have = {path: blob for path, blob in _store.paths(scratch, "", sha).items()}
            for item in _compare(expected_files(src, b12), have):
                report["mismatches"].append(dict(item, commit=b12))
            report["compared"] += 1
        if done["base"]:
            have = _store.paths(scratch, "", done["tip"]) if done["tip"] else {}
            report["final"] = _compare(expected_files(src, done["base"]), have)
            report["mismatches"] += [dict(item, commit="base tip") for item in report["final"]]
        return report
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def shadow_lines(report):
    """The report as lines for `rig-taskstore shadow`."""
    lines = ["base %s: %d store commit(s) built (%d base commit(s) with no change of the store), %d compared with the base commit by commit"
             % (str(report.get("base"))[:12] or "-", report.get("commits", 0), report.get("skipped", 0), report.get("compared", 0))]
    if report.get("why"):
        lines.append("REFUSED: %s" % report["why"])
    mismatches = report.get("mismatches") or []
    lines.append("tree equal to docs/TASKS of the base on every commit and at its tip: %s" % ("YES" if not mismatches and not report.get("why") else "NO (%d mismatch(es))" % len(mismatches)))
    for item in mismatches[:SHOWN]:
        lines.append("  %-9s %-24s %s" % (item["commit"], item["kind"], item["path"]))
    if len(mismatches) > SHOWN:
        lines.append("  ... and %d more" % (len(mismatches) - SHOWN))
    return lines


__all__ = ["BASE_LINE", "expected_files", "replay", "replay_base", "room_plan_names", "shadow", "shadow_lines", "store_tree"]
