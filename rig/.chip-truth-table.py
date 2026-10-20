#!/usr/bin/env python3
"""Drive the panel's real `item_of` over every row of the task file's table.

Why this exists next to `.chip-arithmetic-check.py`: on the rig tonight all seven rooms are `finished`
with dirty worktrees, so the live check exercises exactly one of the four branches. This one imports
the installed `review-server` (its `__main__` guard means importing starts no server), replaces
`branch_state` with a stub that answers what a given situation would answer, and calls the real
classifier - so the three branches the rig cannot show right now are still checked against the table in
`rig-panel-11-a-working-room-reads-as-merged`:

    | ahead > 0                                    | commits to review        -> live    |
    | ahead == 0 and dirty > 0                     | working, uncommitted     -> working |
    | ahead == 0, dirty == 0, the room is running   | nothing produced yet     -> working |
    | ahead == 0 and the base contains the tip      | genuinely merged         -> merged  |
"""
import importlib.machinery
import importlib.util
import sys

PATH = "/usr/local/bin/review-server"

CASES = [
    # (what it is, execution_status, branch, exists, ahead, dirty, ancestor, the chip it must get)
    ("running agent, nothing committed, clean tree", "running", "openhands/x", True, 0, 0, True, "working"),
    ("running agent, dirty tree, tip in base", "running", "openhands/x", True, 0, 85, True, "working"),
    ("finished, ahead 0, dirty 85, tip in base", "finished", "openhands/x", True, 0, 85, True, "working"),
    ("finished, ahead 0, clean, tip in base", "finished", "openhands/x", True, 0, 0, True, "merged"),
    ("finished, ahead 0, clean, tip NOT in base", "finished", "openhands/x", True, 0, 0, False, "working"),
    ("finished, 3 commits ahead", "finished", "openhands/x", True, 3, 0, False, "live"),
    ("finished, 3 commits ahead, dirty too", "finished", "openhands/x", True, 3, 40, False, "live"),
    ("branch named but gone from the repo", "finished", "openhands/x", False, 0, 12, False, "gone"),
    ("no branch, dirty worktree", "finished", "", False, 0, 129, False, "working"),
    ("no branch, clean worktree", "finished", "", False, 0, 0, False, "gone"),
    ("a bridge goal record: no status at all", "", "openhands/x", True, 0, 0, True, "merged"),
]


def main():
    spec = importlib.util.spec_from_loader(
        "reviewserver", importlib.machinery.SourceFileLoader("reviewserver", PATH))
    panel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(panel)
    print("imported %s: CHIPS = %s, ACTIVE_ROOM = %s" % (PATH, panel.CHIPS, panel.ACTIVE_ROOM))

    bad = []
    print()
    print("%-46s %-9s %-6s %-6s %-9s %-8s %s" %
          ("situation", "status", "ahead", "dirty", "ancestor", "expect", "got"))
    for name, status, branch, exists, ahead, dirty, ancestor, expect in CASES:
        panel.branch_state = lambda _project, _branch, _s=(exists, ahead, dirty, ancestor): {
            "base": "main", "exists": _s[0], "ahead": _s[1], "behind": 0, "files": 0, "added": 0,
            "removed": 0, "dirty": _s[2], "dirty_partial": False, "top": [], "merged_into_base": _s[3]}
        item = panel.item_of("cid00000", {"projects": ["p"], "branch": branch,
                                          "execution_status": status}, 0, 0)
        got = item["state"]
        print("%-46s %-9s %-6s %-6s %-9s %-8s %s%s" %
              (name[:46], status or "-", ahead, dirty, ancestor, expect, got,
               "" if got == expect else "   <-- WRONG"))
        if got != expect:
            bad.append(name)
        assert got in panel.CHIPS, "%s is not one of the four chips" % got

    print()
    print("VERDICT: " + ("every row of the task file's table classifies as the table says"
                        if not bad else "FAILED on: " + "; ".join(bad)))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
