#!/usr/bin/env python3
"""A working room must not read as `merged`, and the four chips must partition the list.

The measurement that forced this (2026-09-09, panel on LXC 109):

    GET /api/tasks -> 7 rooms, every one of them `ahead: 0`
      bf532be6  state=merged   ahead=0 dirty=85   vicus            openhands/bf532be6-...
      906b2a3f  state=merged   ahead=0 dirty=26   libs/@foundation openhands/906b2a3f-...
      3c5e6555  state=merged   ahead=0 dirty=85   vicus            openhands/3c5e6555-...
      a4f69e5c  state=nobranch ahead=0 dirty=129  kontrl           (no branch)
      fcca452d  state=nobranch ahead=0 dirty=26   libs/@foundation (no branch)
      cc68a54e  state=nobranch ahead=0 dirty=85   vicus            (no branch)
      48074102  state=nobranch ahead=0 dirty=40   components/pie-js (no branch)

`item_of` decided the chip from `state["ahead"] == 0` alone, and the agents on this rig commit nothing
(measured over two specified tasks), so `ahead == 0` is what a room that is *working* reports. The
dashboard opens on the `live` chip, so those rooms were off the page under the sentence
"nothing live - all merged, or the branches are gone".

The arithmetic was wrong too. `live` counted `nobranch && dirty`, `gone` counted every `nobranch`, so
the four counts over those seven rooms were live=4 merged=3 gone=4 all=7 - eleven over seven, four rooms
in two chips each.

What this patch does:
  * `git_ok()`, because `merge-base --is-ancestor` answers in its exit code and `git()` returns stdout;
  * `branch_state()` gains `merged_into_base`, asked of the base rather than inferred from a counter;
  * `canvas_rows()` carries the room's `execution_status`, which it was already reading;
  * `item_of()` classifies into exactly four states - working / live / merged / gone - with `merged`
    claimed only when the base contains the tip and the worktree is clean;
  * the page counts one chip per state name, so a card cannot be in two, and opens on `working`.

Idempotent: every edit asserts on the text it is replacing and the whole thing is a no-op once done.
"""
import ast
import io
import os
import shutil
import sys

# Overridable only so the same script can be rehearsed against a copy before it touches the live tool.
TARGET = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
SLUG = "working-room-not-merged"

GIT_OK = '''def git_ok(project, *args, timeout=60):
    """True when git exits 0.

    `merge-base --is-ancestor` answers in its exit code and prints nothing at all, so `git()` - which
    returns stdout and swallows the status - cannot be used to ask it anything.
    """
    root = os.path.join(PROJECTS_ROOT, project)
    try:
        done = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True, timeout=timeout)
        return done.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False


BASE_CACHE = {}
'''

ANCESTOR = '''        # Asked of the base rather than inferred from a counter: `ahead == 0` is also what a branch
        # that never committed anything reports, and that is the far end of a task's life from merged.
        state["merged_into_base"] = cached(
            ("ancestor", project, branch, base), CACHE_TTL,
            lambda: git_ok(project, "merge-base", "--is-ancestor", branch, base))
'''

EXEC_STATUS = '''                # What the canvas says the agent is doing. A goal record has no such field, so a
                # row from the bridge leaves it empty and git alone decides that card.
                "execution_status": str(room.get("execution_status") or ""),
'''

ITEM_OF = '''# The room states the canvas uses for "this agent has not stopped" - the same list `dispatch_task`
# refuses a second room on. A running agent settles the question whatever git says.
ACTIVE_ROOM = ("running", "idle", "paused", "stuck")

# The four chips, and the only values `state` may take. The page counts one chip per name, so this
# being a partition is the whole of why the counts sum to `all`.
CHIPS = ("working", "live", "merged", "gone")


def item_of(cid, row, created, updated):
    """One card, with its chip decided from three signals instead of from the commit count alone.

    Measured 2026-09-09: room `bf532be6` read `merged` on this page with 85 uncommitted files in its
    worktree and `execution_status: running` in the canvas, because the chip was `ahead == 0` and
    nothing else. Across two specified tasks the agents produced no commits at all, so `ahead == 0` is
    exactly what a room that is *working* reports.

    `merged` is therefore claimed only when the base actually contains the branch tip
    (`git merge-base --is-ancestor`) **and** the worktree is clean. `dirty` is the project's
    uncommitted count, not the branch's, which makes `merged` conservative: while anything in the
    checkout is uncommitted, no branch in it reads as landed. That is the direction to be wrong in.
    """
    projects = as_list(row.get("projects"))
    branch = row.get("branch") or ""
    state = branch_state(projects[0] if projects else "", branch)
    running = str(row.get("execution_status") or "").lower() in ACTIVE_ROOM
    if running:
        mark = "working"                                               # the agent is still in there
    elif not branch:
        # Nothing to ask git about. Uncommitted work in the project is the only thing that makes this
        # a room worth opening; without it there is nothing on the other side of the click.
        mark = "working" if state["dirty"] else "gone"
    elif not state["exists"]:
        mark = "gone"
    elif state["ahead"] > 0:
        mark = "live"                                                  # commits to review
    elif state["merged_into_base"] and not state["dirty"]:
        mark = "merged"                                                # the base has it, nothing pending
    else:
        mark = "working"
'''

CHIPS_JS = '''// The four states a card can be in, in the order an operator reads them: what is being worked on, what
// has commits to look at, what landed, what is not there any more. `all` is not one of them - it is the
// total the other four have to add up to.
const CHIPS = ["working", "live", "merged", "gone"];
// `working` borrows the `wip` tag colour the uncommitted count already uses, so no stylesheet changes.
const CHIP_CLASS = {working: "wip", live: "live", merged: "merged", gone: "gone"};

function stateTag(item){
  const cls = CHIP_CLASS[item.state] || "gone";
  const label = t(item.state);
'''

COUNTS_JS = '''  // Counted from one partition, so a room cannot land in two chips: a card's `state` is one of CHIPS
  // and each chip counts the cards whose state is its own name. The expressions this replaces put a
  // branchless dirty room in both `live` and `gone` - four counts summing to 11 over 7 rooms.
  const counts = {all: TASKS.length};
  CHIPS.forEach(name => { counts[name] = TASKS.filter(x => x.state === name).length; });
'''

FILL_DIRTY = '''        if((x.projects || []).indexOf(project) >= 0){
          x.dirty = answer.dirty; x.dirty_partial = false;
          // The server classified this card from the tracked-only count. A project whose only changes
          // are untracked files reads as clean there, and `merged` is the one word it must not get.
          if(x.dirty && x.state === "merged") x.state = "working";
        }
'''


def cut(lines, first, last, expect_first, expect_last, replacement):
    """Replace lines[first-1 .. last-1] after checking both ends say what they should."""
    got_first, got_last = lines[first - 1].rstrip("\n"), lines[last - 1].rstrip("\n")
    assert got_first.strip() == expect_first.strip(), "line %d is %r, not %r" % (first, got_first,
                                                                                expect_first)
    assert got_last.strip() == expect_last.strip(), "line %d is %r, not %r" % (last, got_last,
                                                                              expect_last)
    lines[first - 1:last] = [replacement] if isinstance(replacement, str) else replacement


def insert_after(lines, where, expect, text):
    got = lines[where - 1].rstrip("\n")
    assert got.strip() == expect.strip(), "line %d is %r, not %r" % (where, got, expect)
    lines.insert(where, text)


def main():
    body = io.open(TARGET, encoding="utf-8").read()
    if "def git_ok(" in body and 'const CHIPS = ["working"' in body:
        print("already patched: git_ok and the CHIPS partition are both in place")
        return 0
    assert "def git_ok(" not in body and "CHIPS" not in body, \
        "half-patched: git_ok=%s CHIPS=%s" % ("def git_ok(" in body, "CHIPS" in body)
    lines = body.splitlines(True)
    assert len(lines) == 5725, "expected the 5725-line file this was written against, got %d" % len(lines)

    # Bottom up, so the line numbers above each edit stay true.
    cut(lines, 873, 873,
        'if((x.projects || []).indexOf(project) >= 0){ x.dirty = answer.dirty; x.dirty_partial = false; }',
        'if((x.projects || []).indexOf(project) >= 0){ x.dirty = answer.dirty; x.dirty_partial = false; }',
        FILL_DIRTY)

    cut(lines, 833, 833,
        ': "<div class=empty>" + (filter === "live" ? t("nothingLive") : t("notasks")) +',
        ': "<div class=empty>" + (filter === "live" ? t("nothingLive") : t("notasks")) +',
        '    : "<div class=empty>" + (filter === "working" ? t("nothingWorking")\n'
        '        : (filter === "live" ? t("nothingLive") : t("notasks"))) +\n')

    cut(lines, 823, 826,
        'const counts = {all: TASKS.length,',
        'gone: TASKS.filter(x => x.state === "gone" || x.state === "nobranch").length};',
        COUNTS_JS)

    # `visible()` needs no special case once the states partition: the chip name is the state name.
    cut(lines, 818, 818,
        'if(filter === "live") return TASKS.filter(x => x.state === "live" || (x.state === "nobranch" && x.dirty));',
        'if(filter === "live") return TASKS.filter(x => x.state === "live" || (x.state === "nobranch" && x.dirty));',
        [])

    cut(lines, 807, 807,
        'const order = [["live", counts.live], ["merged", counts.merged], ["gone", counts.gone], ["all", counts.all]];',
        'const order = [["live", counts.live], ["merged", counts.merged], ["gone", counts.gone], ["all", counts.all]];',
        '  const order = CHIPS.concat(["all"]).map(name => [name, counts[name]]);\n')

    cut(lines, 773, 775,
        'function stateTag(item){',
        'const label = item.state === "nobranch" ? t("nobranch") : t(item.state);',
        CHIPS_JS)

    cut(lines, 712, 712,
        'let filter = localStorage.getItem("reviewFilter") || "live";',
        'let filter = localStorage.getItem("reviewFilter") || "live";',
        '// `working`, not `live`: measured 2026-09-09, all seven rooms on this rig had `ahead == 0`\n'
        '// because the agents commit nothing, so `live` was empty and the page opened on "nothing live\n'
        '// - all merged, or the branches are gone" while seven worktrees held uncommitted work.\n'
        'let filter = localStorage.getItem("reviewFilter") || "working";\n')

    cut(lines, 689, 689,
        'dirty:"{n} uncommitted", nothingLive:"nothing live — all merged, or the branches are gone",',
        'dirty:"{n} uncommitted", nothingLive:"nothing live — all merged, or the branches are gone",',
        '       dirty:"{n} uncommitted",\n'
        '       nothingLive:"nothing to review — no branch here is ahead of its base",\n'
        '       nothingWorking:"nothing being worked on — no room is running and every worktree is clean",\n')

    cut(lines, 687, 687,
        'live:"live", merged:"merged", gone:"branch gone", all:"all",',
        'live:"live", merged:"merged", gone:"branch gone", all:"all",',
        '       working:"working", live:"live", merged:"merged", gone:"branch gone", all:"all",\n')

    cut(lines, 670, 670,
        'dirty:"{n} незакомічених", nothingLive:"живого немає — усе злито або гілок уже немає",',
        'dirty:"{n} незакомічених", nothingLive:"живого немає — усе злито або гілок уже немає",',
        '       dirty:"{n} незакомічених",\n'
        '       nothingLive:"нема чого дивитися — жодна гілка не випереджає базу",\n'
        '       nothingWorking:"ніхто не працює — жодна кімната не запущена, робочі дерева чисті",\n')

    cut(lines, 668, 668,
        'live:"живе", merged:"злито", gone:"гілки немає", all:"усі",',
        'live:"живе", merged:"злито", gone:"гілки немає", all:"усі",',
        '       working:"у роботі", live:"живе", merged:"злито", gone:"гілки немає", all:"усі",\n')

    # The two new fields on the card, so the classification can be read back off the API and checked.
    insert_after(lines, 399, '"state": mark,',
                 '        "execution_status": str(row.get("execution_status") or ""),\n'
                 '        "merged_into_base": state["merged_into_base"],\n')

    cut(lines, 377, 388,
        'def item_of(cid, row, created, updated):',
        'mark = "live"',
        ITEM_OF)

    insert_after(lines, 338, '"objective": str(room.get("title") or ""),', EXEC_STATUS)

    insert_after(lines, 212, 'if base:', ANCESTOR)

    cut(lines, 204, 204,
        '"files": 0, "added": 0, "removed": 0, "dirty": 0, "dirty_partial": True, "top": []}',
        '"files": 0, "added": 0, "removed": 0, "dirty": 0, "dirty_partial": True, "top": []}',
        '             "files": 0, "added": 0, "removed": 0, "dirty": 0, "dirty_partial": True, "top": [],\n'
        '             "merged_into_base": False}\n')

    cut(lines, 75, 75, 'BASE_CACHE = {}', 'BASE_CACHE = {}', GIT_OK)

    out = "".join(lines)
    ast.parse(out)                                                     # never install something that will not run

    backup = TARGET + ".bak-" + SLUG
    if not os.path.exists(backup):
        shutil.copy2(TARGET, backup)
    temporary = TARGET + ".tmp-" + SLUG
    with io.open(temporary, "w", encoding="utf-8", newline="") as handle:
        handle.write(out)
        handle.flush()
        os.fsync(handle.fileno())
    shutil.copymode(TARGET, temporary)
    os.replace(temporary, TARGET)
    print("patched %s: %d lines -> %d, backup at %s"
          % (TARGET, 5725, out.count("\n"), backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
