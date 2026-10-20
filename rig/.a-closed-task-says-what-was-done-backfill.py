#!/usr/bin/env python3
"""One-off backfill for tasks already in `docs/TASKS/done/` before the Outcome-writer existed
(docs/TASKS/proposed/rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done.md, item 4).

For every `docs/TASKS/done/<id>.md` under a project that has no `## Outcome (rig, <date>)` section
yet, finds the commit that actually added it at that path (`git log -1 --format=%H -- <path>` - for a
file already sitting in `done/`, this is the move-to-done commit itself, whether it was a plain
`git mv` or a squash/rebase that still lands the file there in one commit) and builds the same
`## Outcome (rig, <date>)` section `move_task_file_committed()` (review-server) and
`_task_close_move_commands()` (bridge.py) now write on every new close - `how: merged (backfilled from
git history)`, the commit's own date and sha, a `git diff --shortstat` of what that commit changed, and
a closing note naming the commit and its subject line, since there is no room's own note left to read
for a task this old.

**Dry-run by default, and dry-run only in this task** - `--apply` exists for a deliberate follow-up run,
never used here: this script must not write into any project's own repository (owner tree) as part of
rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done. Read-only against git history
either way (no `git mv`, no commit, no push) - `--apply` only rewrites the file on disk, the same as the
person running it would with a text editor, for whatever commits it next.

Usage:
    python3 .a-closed-task-says-what-was-done-backfill.py components/pie-js
    python3 .a-closed-task-says-what-was-done-backfill.py components/pie-js --apply   # writes; not run here
    python3 .a-closed-task-says-what-was-done-backfill.py components/pie-js --projects-root /mnt/mega
"""
import argparse
import os
import subprocess
import sys
import time

OUTCOME_MARKER = "## Outcome (rig,"


def _git(root, *args, timeout=60):
    out = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args),
                         capture_output=True, text=True, timeout=timeout)
    return out.returncode, out.stdout, out.stderr


def _trim_note(note, max_lines=15):
    lines = [ln.rstrip() for ln in str(note or "").splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines[:max_lines]).strip()


def render_outcome_section(fields):
    """Duplicated a third time (review-server, bridge.py, here) rather than imported - none of the
    three run in the same process or share a module, and this one in particular must not import
    review-server wholesale (it binds a port and starts background threads at import time)."""
    fields = fields or {}
    date = str(fields.get("closed_at") or time.strftime("%Y-%m-%d"))
    lines = ["", "%s %s)" % (OUTCOME_MARKER, date), ""]
    lines.append("- how: %s" % (fields.get("how") or "closed"))
    if fields.get("merged_sha"):
        lines.append("- merged commit: `%s` into `%s`"
                     % (str(fields["merged_sha"])[:12], fields.get("target_branch") or "?"))
    rooms = [str(r) for r in (fields.get("rooms") or []) if r]
    if rooms:
        lines.append("- rooms: " + ", ".join("`%s`" % r[:8] for r in rooms))
    if fields.get("diffstat"):
        lines.append("- diff: %s" % str(fields["diffstat"]).strip())
    if fields.get("test_summary"):
        lines.append("- tests: %s" % str(fields["test_summary"]).strip())
    if fields.get("review_verdict"):
        rv = str(fields["review_verdict"]).strip()
        if fields.get("reviewer"):
            rv += " (reviewer: %s)" % fields["reviewer"]
        lines.append("- review: %s" % rv)
    note = _trim_note(fields.get("closing_note"))
    if note:
        lines.append("")
        lines.append(note)
    return ("\n".join(lines)).rstrip("\n") + "\n"


def find_done_files(root):
    done_dir = os.path.join(root, "docs", "TASKS", "done")
    if not os.path.isdir(done_dir):
        return []
    return sorted(f for f in os.listdir(done_dir) if f.endswith(".md"))


def plan_for(root, name):
    """(name, path, section, why_skipped) - `section` is "" and `why_skipped` non-empty when this
    file cannot be backfilled (already has one, or git has nothing to say about it)."""
    path = os.path.join(root, "docs", "TASKS", "done", name)
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError as error:
        return name, path, "", "could not read: %s" % error
    if OUTCOME_MARKER in text:
        return name, path, "", "already has an Outcome section"

    rel = "docs/TASKS/done/%s" % name
    rc, out, err = _git(root, "log", "-1", "--format=%H", "--", rel)
    sha = out.strip()
    if rc != 0 or not sha:
        return name, path, "", "git has no commit for %s (%s)" % (rel, (err or "").strip()[:120])

    _, subject, _ = _git(root, "log", "-1", "--format=%s", sha)
    _, date_out, _ = _git(root, "log", "-1", "--format=%ad", "--date=short", sha)
    _, branch_out, _ = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    parents_rc, parents_out, _ = _git(root, "rev-list", "--parents", "-1", sha)
    parents = parents_out.split()
    diffstat = ""
    if len(parents) >= 3:                                   # a real merge commit: first parent vs it
        _, diffstat, _ = _git(root, "diff", "--shortstat", parents[1], sha)
    elif len(parents) == 2:                                 # an ordinary commit: against its own parent
        _, diffstat, _ = _git(root, "diff", "--shortstat", parents[1], sha)
    fields = {
        "how": "merged (backfilled from git history)",
        "closed_at": date_out.strip(),
        "merged_sha": sha,
        "target_branch": branch_out.strip(),
        "diffstat": diffstat.strip(),
        "closing_note": "backfilled from %s: %s" % (sha[:12], subject.strip()),
    }
    return name, path, render_outcome_section(fields), ""


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", help="project name under --projects-root, e.g. components/pie-js")
    parser.add_argument("--projects-root", default=os.environ.get("PROJECTS_ROOT", "/mnt/mega"))
    parser.add_argument("--apply", action="store_true",
                        help="actually write the sections (default: dry-run, report only)")
    args = parser.parse_args()

    root = os.path.join(args.projects_root, args.project)
    if not os.path.isdir(root):
        sys.exit("no such project directory: %s" % root)
    files = find_done_files(root)
    if not files:
        print("no docs/TASKS/done/*.md files under %s" % root)
        return 0

    already, would_write, skipped = [], [], []
    for name in files:
        name, path, section, why = plan_for(root, name)
        if section:
            would_write.append((name, path, section))
        elif why == "already has an Outcome section":
            already.append(name)
        else:
            skipped.append((name, why))

    print("%s: %d done/ file(s); %d already have an Outcome section; %d would get one; %d skipped"
         % (args.project, len(files), len(already), len(would_write), len(skipped)))
    for name, why in skipped:
        print("  skip: %s (%s)" % (name, why))
    for name, path, section in would_write:
        print("=" * 78)
        print(name)
        print("-" * 78)
        print(section)

    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply to write for real.")
        return 0

    for name, path, section in would_write:
        text = open(path, encoding="utf-8").read()
        sep = "" if text.endswith("\n") else "\n"
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + sep + section)
        print("wrote: %s" % name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
