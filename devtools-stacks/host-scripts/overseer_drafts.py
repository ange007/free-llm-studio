"""What `rig-overseer` knows about the task files that already exist, and where its drafts go. Installed to
`/usr/local/lib/free-llm/overseer_drafts.py` beside the script, imported the way `infra_fault` is.

rig-overseer-2026-10-18-overseer-drafts-land-untracked-and-nothing-triages-them. The pass used to write its drafts
straight into the MEGA-synced checkout (never `git add`ed) and to ask "is this already filed?" of that same
directory. Measured 2026-10-18: 20 of 20 drafts untracked and unreal (9 duplicates of existing tasks, 5 already
fixed, 6 noise), 27 stale copies of closed tasks sat beside them and counted as "filed", and a fault closed as
noise came back under a new title the next night, because the check never looked at `done/` or `rejected/`.

Two halves, both reading GIT and never the working tree:

* `read_index` - every task id the rig repo holds on its lines (`HEAD`, `installed`, `main`, and their `origin/`
  copies - the owner's triage lands on `main` and the live tree stands on `installed`): queued, proposed, and the
  closed ones with the one line of why. A closed id outranks a queued one, which outranks a proposed one.
* `land` - writes drafts (and the recurrence line on a task that already exists) as ONE commit on the branch
  `overseer-drafts`, with git plumbing and a private index: the owner's checkout, its HEAD and its working tree
  are never touched, so nothing is left untracked there and nothing races the owner's own edits. The commit is
  parented on the branch's own tip while that tip is unmerged, else on the line's tip, so a person merges the
  branch (or cherry-picks one commit) into the line to promote, and the next landing starts fresh.

The pass never writes an open task (a room dispatches from those) and never writes outside `docs/TASKS/`.
"""
import collections
import datetime
import os
import re
import subprocess
import tempfile
import time

import rigcore.common.taskfile as _taskfile

DRAFT_BRANCH = "overseer-drafts"
DRAFT_REF = "refs/heads/" + DRAFT_BRANCH
DEFAULT_REFS = "HEAD installed main origin/installed origin/main"
TASKS_REL = "docs/TASKS"
PROPOSED_REL = TASKS_REL + "/proposed"
CLOSED_DAYS = 30                 # how far back closed ids feed the prompt
AGED_DAYS = 7                    # a draft this old with no decision is named once in the daily message
NOT_TASKS = {"README.md", "BACKLOG.md"}
BLOCK_LIMITS = {"closed": 300, "open": 150, "proposed": 100}
RANK = {"closed": 0, "open": 1, "proposed": 2}
OVERSEER_ID = re.compile(r"^rig-overseer-\d{4}-\d{2}-\d{2}-(.+)$")

# ident = the file's stem; where = closed | open | proposed; state = done | rejected | ... for a closed one
Entry = collections.namedtuple("Entry", "ident where state title reason path ref author proposed_on")


def git(root, *args, data=None, env=None, timeout=90):
    """(returncode, stdout bytes, stderr text). Never raises."""
    full = dict(os.environ)
    full.update(env or {})
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args), input=data,
                              capture_output=True, env=full, timeout=timeout)
    except Exception as error:                                      # noqa: BLE001 - absence is an answer
        return 1, b"", str(error)[:200]
    return done.returncode, done.stdout, done.stderr.decode("utf-8", "replace")


def _out(root, *args, **kw):
    code, out, _err = git(root, *args, **kw)
    return out.decode("utf-8", "replace") if code == 0 else ""


def resolve_refs(root, names):
    """[(name, sha)] of the refs that exist, one per distinct commit, in the order given."""
    seen, found = set(), []
    for name in str(names or DEFAULT_REFS).replace(",", " ").split():
        sha = _out(root, "rev-parse", "--verify", "-q", name + "^{commit}").strip()
        if sha and sha not in seen:
            seen.add(sha)
            found.append((name, sha))
    return found


def cat_files(root, specs):
    """{spec: text or None} for `ref:path` specs, in one `git cat-file --batch`."""
    if not specs:
        return {}
    code, out, _err = git(root, "cat-file", "--batch", data=("\n".join(specs) + "\n").encode("utf-8"), timeout=180)
    got, pos = {}, 0
    if code != 0:
        return {spec: None for spec in specs}
    for spec in specs:
        end = out.find(b"\n", pos)
        if end < 0:
            got[spec] = None
            continue
        header = out[pos:end].decode("utf-8", "replace").split()
        pos = end + 1
        if len(header) == 3 and header[1] == "blob" and header[2].isdigit():
            size = int(header[2])
            got[spec] = out[pos:pos + size].decode("utf-8", "replace")
            pos += size + 1
        else:
            got[spec] = None
    return got


def one_line(text, limit=110):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _kind(path):
    """(where, state-word) of one path under docs/TASKS, or None for what is not a task file."""
    if not path.startswith(TASKS_REL + "/") or not path.endswith(".md"):
        return None
    rest = path[len(TASKS_REL) + 1:]
    parts = rest.split("/")
    if parts[-1] in NOT_TASKS:
        return None
    if len(parts) == 1:
        return "open", ""
    if len(parts) == 2 and parts[0] in ("proposed", "done", "rejected"):
        return ("proposed", "") if parts[0] == "proposed" else ("closed", parts[0])
    return None


def _day_of(ident, proposed_on):
    for text in (proposed_on, ident):
        found = re.search(r"(\d{4}-\d{2}-\d{2})", str(text or ""))
        if found:
            try:
                return datetime.datetime.strptime(found.group(1), "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
            except ValueError:
                continue
    return None


class Index:
    """Every task id the repo's lines hold. Built by `read_index`; the prompt block and the lookups read it."""

    def __init__(self, entries, error=""):
        self.error = error
        self.by_id = {}
        # a closed id outranks a queued one; of two copies of one closed task, the one whose text was read (it names why)
        for entry in sorted(entries, key=lambda e: (RANK[e.where], e.reason is None)):
            self.by_id.setdefault(entry.ident, entry)
        self.by_slug = {}
        for entry in self.by_id.values():
            found = OVERSEER_ID.match(entry.ident)
            if found:
                self.by_slug.setdefault(found.group(1), entry)
        self.order = [e for e in entries if self.by_id.get(e.ident) is e]

    def get(self, ident="", slug=""):
        return self.by_id.get(ident) or (self.by_slug.get(slug) if slug else None)

    def block(self):
        """The ALREADY FILED text of the prompt: closed (with why), queued, proposed. Bounded: the digest is the expensive part."""
        if self.error:
            return "(the task index could not be read from git: %s)" % self.error
        sections = (("closed", "CLOSED in the last %d days (a finding that restates one is a recurrence: same_as = its id)"
                               % CLOSED_DAYS),
                    ("open", "QUEUED as work (same_as = its id; nothing is written for it)"),
                    ("proposed", "PROPOSED drafts waiting for a decision (same_as = its id)"))
        out = []
        for where, head in sections:
            rows = [e for e in self.order if e.where == where and (where != "closed" or e.reason is not None)]
            if where != "closed":
                rows = sorted(rows, key=lambda e: e.ident, reverse=True)
            cap = BLOCK_LIMITS[where]
            out.append("%s:" % head)
            for entry in rows[:cap]:
                tail = {"closed": " | %s%s" % (entry.state, (": " + entry.reason) if entry.reason else ""),
                        "open": "", "proposed": (" | " + one_line(entry.title, 90)) if entry.title else ""}[where]
                out.append(entry.ident + tail)
            if not rows:
                out.append("(none)")
            elif len(rows) > cap:
                out.append("(+ %d more not shown)" % (len(rows) - cap))
        return "\n".join(out)

    def aged(self, now, reported, days=AGED_DAYS):
        """[(ident, age in days)] of the overseer's own drafts still undecided after `days` and not yet named."""
        out = []
        for entry in self.by_id.values():
            if entry.where != "proposed" or entry.author != "rig-overseer" or entry.ident in reported:
                continue
            born = _day_of(entry.ident, entry.proposed_on)
            age = int((now - born.timestamp()) // 86400) if born else 0
            if born and age >= days:
                out.append((entry.ident, age))
        return sorted(out, key=lambda row: -row[1])


def read_index(root, now, refs=DEFAULT_REFS):
    """The task index of the repo at `root`, from git. Never the working tree: a stale copy that MEGA sync brought back
    is not a filed task, and an untracked file is not a decision."""
    # the drafts branch is always read: a draft nobody has merged yet is a filed draft
    found = resolve_refs(root, "%s %s" % (refs or DEFAULT_REFS, DRAFT_BRANCH))
    if not found:
        return Index([], "no readable ref (%s)" % one_line(refs, 60))
    since = now - CLOSED_DAYS * 86400
    plan = []                                    # (ref name, path, where, state, read it?)
    for name, _sha in found:
        # The commit time is filtered here, not by `git log --since`: that stops walking at the first commit older than
        # the limit, and a rebased or imported history is not in date order.
        recent, stamp = set(), 0
        for line in _out(root, "log", "--diff-filter=AR", "--name-only", "--format=@%ct", name, "--",
                         TASKS_REL + "/done", TASKS_REL + "/rejected").splitlines():
            if line.startswith("@"):
                stamp = int(line[1:] or 0)
            elif line.strip() and stamp >= since:
                recent.add(line.strip())
        for path in _out(root, "ls-tree", "-r", "--name-only", name, "--", TASKS_REL).splitlines():
            kind = _kind(path)
            if kind:
                where, state = kind
                plan.append((name, path, where, state, where == "proposed" or (where == "closed" and path in recent)))
    texts = cat_files(root, ["%s:%s" % (name, path) for name, path, _w, _s, read in plan if read])
    entries = []
    for name, path, where, state, read in plan:
        ident = os.path.basename(path)[:-3]
        text = texts.get("%s:%s" % (name, path)) if read else None
        meta = _taskfile.flat(_taskfile.parse(text)[0]) if text else {}
        title = ""
        for row in (text or "").splitlines():
            if row.startswith("# "):
                title = row[2:].strip()
                break
        reason = None                                         # None: a closed task outside the window, found by id only
        if where == "closed" and read:
            word = (re.split(r"[\s:,;(]+", meta.get("status", "").strip().strip("\"'").lower()) or [""])[0]
            state = word if word in ("done", "rejected", "superseded", "resolved") else state
            reason = one_line(meta.get("outcome") or meta.get("triage") or "", 110)
        entries.append(Entry(ident, where, state, title, reason, path, name, meta.get("generated_by", ""),
                             meta.get("proposed_on", "")))
    return Index(entries)


def draft_path(name):
    """The only path a draft may take: `docs/TASKS/proposed/<basename>.md`. The confirmation gate, structurally."""
    base = os.path.basename(str(name))
    if base != str(name) or not base.endswith(".md") or base.startswith("."):
        raise RuntimeError("refusing to write outside %s: %r" % (PROPOSED_REL, name))
    return PROPOSED_REL + "/" + base


def recurrence_text(old, day, escalate_after, where):
    """`(text, count, raised)` with a dated "Seen again" line appended; None when `day` already has its line.
    A proposed minor draft that keeps coming back is raised to major; a closed task is only annotated."""
    if "> Seen again on %s" % day in old:
        return None
    count = len(re.findall(r"^> Seen again on ", old, re.M)) + 1
    raised = False
    text = old
    if where == "proposed" and count >= escalate_after and _taskfile.field(text, "severity") == "minor":
        bumped = _taskfile.set_fields(text, {"severity": "major"})
        if bumped:
            text, raised = bumped, True
    after = " after it was closed" if where == "closed" else ""
    text = text.rstrip("\n") + "\n\n> Seen again on %s%s - the overseer's daily pass reported the same fault again (recurrence %d%s).\n" % (
        day, after, count, ", severity raised to major" if raised else "")
    return text, count, raised


def land(root, writes, message, refs=DEFAULT_REFS):
    """Commit `writes` ({repo path: text, or a function of the old text returning the new one or None}) as one commit on
    the branch `overseer-drafts`. Returns (sha, "") - sha "" when nothing changed - or ("", why).

    Plumbing only: a private index file, `hash-object`, `write-tree`, `commit-tree`, and one compare-and-swap
    `update-ref`. The checkout's HEAD, index and working tree are never read or written."""
    found = resolve_refs(root, refs)
    if not found:
        return "", "no readable ref to build the commit on"
    line = found[0][1]
    tip = _out(root, "rev-parse", "--verify", "-q", DRAFT_REF + "^{commit}").strip()
    parent = line
    if tip and git(root, "merge-base", "--is-ancestor", tip, line)[0] != 0:
        parent = tip                                         # drafts nobody merged yet: this commit goes on top of them
    scratch = tempfile.mkdtemp(prefix="overseer-index-")
    env = {"GIT_INDEX_FILE": os.path.join(scratch, "index"),
           "GIT_AUTHOR_NAME": "rig-overseer", "GIT_AUTHOR_EMAIL": "rig-overseer@localhost",
           "GIT_COMMITTER_NAME": "rig-overseer", "GIT_COMMITTER_EMAIL": "rig-overseer@localhost"}
    try:
        code, _o, err = git(root, "read-tree", parent, env=env)
        if code != 0:
            return "", "read-tree: " + one_line(err, 120)
        changed = 0
        for path, new in writes.items():
            code, old_bytes, _e = git(root, "show", "%s:%s" % (parent, path))
            old = old_bytes.decode("utf-8", "replace") if code == 0 else None
            text = new(old) if callable(new) else new
            if text is None or text == old:
                continue
            code, sha, err = git(root, "hash-object", "-w", "--stdin", data=text.encode("utf-8"))
            if code != 0:
                return "", "hash-object: " + one_line(err, 120)
            code, _o, err = git(root, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (sha.decode().strip(), path), env=env)
            if code != 0:
                return "", "update-index: " + one_line(err, 120)
            changed += 1
        if not changed:
            return "", ""
        code, tree, err = git(root, "write-tree", env=env)
        if code != 0:
            return "", "write-tree: " + one_line(err, 120)
        code, commit, err = git(root, "commit-tree", tree.decode().strip(), "-p", parent, "-m", message, env=env)
        if code != 0:
            return "", "commit-tree: " + one_line(err, 120)
        commit = commit.decode().strip()
        code, _o, err = git(root, "update-ref", "-m", "overseer drafts", DRAFT_REF, commit, tip or "0" * 40)
        if code != 0:
            return "", "update-ref: " + one_line(err, 120)
        return commit, ""
    finally:
        for name in os.listdir(scratch):
            try:
                os.remove(os.path.join(scratch, name))
            except OSError:
                pass
        try:
            os.rmdir(scratch)
        except OSError:
            pass
