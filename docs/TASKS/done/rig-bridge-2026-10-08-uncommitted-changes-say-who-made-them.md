# Uncommitted changes in a project say who made them, and the rig resolves agent leftovers itself

## Why
Owner, 2026-10-08: «та не робив я ніяких змін, там працюють лише агенти. Може варто якось відмічати хто де я що змінював ... якщо це змінював не я вручну то й я там не особливо що можу вирішувати, і треба автоматизувати або щоб вирішував агент».

Two merges in vicus (rooms 46776e81 and 7d08653d) are refused with «злиття торкається файлів, які ти змінив і не закомітив: vicus: resources/js/src/views/panel/tariff-orders/Index.vue, tests/e2e/tariff-change.spec.ts». The owner did not touch vicus; only agents work there. The gate assumes every uncommitted change in the main tree is the owner's and waits for a person who has nothing to decide.

## Acceptance
- **Every write to a project's main (canonical) tree is attributed:** a room (cid, task), a rig tool, or a person. The source is the hooks and tools that already see writes (deny-git-writes, shared-checkout-write-watch, room worktrees, MEGA sync events). A file changed with no attributable writer is reported as "unknown", never as "you".
- **The merge gate names the writer** in `merge_why`: "changed by room <cid8> (task …)" or "changed by the owner".
- **Agent leftovers are resolved without the owner.** An uncommitted change made by a room in the main tree, outside its worktree:
  - is moved aside (stashed into a named ref or patch file kept with the room's record);
  - goes to that room's branch if the room still exists;
  - or is dropped once it is proven equal to what the branch already has.

  The merge then proceeds. Only owner changes, or unknown changes that cannot be proven safe, wait for a person, and the card says which file and why.
- **Measured before and after:** merges refused for uncommitted changes, by writer.

## Closed 2026-10-11

Done by 86449470 (archive: «fix: an uncommitted change in a project tree names its writer, and a…»), c6a4e6f3 (archive: «fix: a file's mtime reaches the writer check, and bytes the merge…»), a3254b26 (archive: «fix: the merge card does not tell the owner a room's change is…»), db0f7759 (archive: «fix: the unknown-writer sentence carries the words the tests and the…»), 818ae096 (archive: «feat: the merge knows who wrote a file in a main tree - canvas hook…»): rigcore/merge/dirt.py attributes every uncommitted file in a main tree (room / tool / person / unknown, never 'you' for an unknown writer), names the writer in the merge card, and saves a room's leftover as a patch and clears it so the merge proceeds; the ledger is rigcore/common/dirtledger.py. The before/after count of merges refused by writer was not separately measured.
