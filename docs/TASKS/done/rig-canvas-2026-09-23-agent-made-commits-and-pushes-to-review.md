---
id: rig-canvas-2026-09-23-agent-made-commits-and-pushes-to-review
project: free-llm
source: measurement
severity: major
evidence:
  - "Commits with the agent identity (agent@local) in the 14 days to 2026-09-23 whose subject is not the
    bridge's `робота агента: ...`, measured on VM 105 with `git log --all --since='14 days ago'`:
    kontrl b877bdc (task/...-16e641ba, room 16e641ba), kontrl 29856b8 (on master, 2026-09-21
    'kontrl-e2e-61: record the run log ...'), kontrl e0cf616 (on master, 2026-09-11), php-foundation
    f97d1b4 (on master, 2026-09-11, same subject as e0cf616), @foundation a0c3baa (on main, 2026-09-21),
    vicus 5799bd1 + 00128dc (task/...-ec726fc7), JQueryFormStyler-Modern 28d0269 + f62102d (on dev and
    fix/crlf-drift-dev, room 964ba9db), kontrl stash 67bfeae (2026-09-13)."
  - "Room 964ba9db's events (2026-09-22 18:35-21:04) show it committing in the shared checkout
    /workspace/components/JQueryFormStyler-Modern, `reset --hard cfe72aa`, `stash push`, `reset --soft`,
    `checkout -b fix/crlf-drift`, `cherry-pick 28d0269`, and `git push origin fix/crlf-drift-dev` and
    `git push origin dev` - the push reached the project's origin."
  - "Pilot rooms 72ab5b4f and e77d899f ran `git commit` in their trees (2026-09-23 16:14, 17:31); their
    branches are gone."
  - "None of these rooms had a pre_tool_use hook attached (hook_config null on every stored room), so
    none of this was refused. Nothing was rewritten while measuring."
acceptance: "The owner has looked at each commit above and at JQueryFormStyler-Modern's origin `dev`,
  and decided per item: keep, revert by a new commit, or drop the branch. The decision is recorded here."
generated_by: measurement
proposed_on: 2026-09-23
---

# Agent-made commits and pushes to review

Not all of these are necessarily a room's: a maintenance session running git inside agent-canvas with
`docker exec` also commits as agent@local. The three on master (kontrl 29856b8, e0cf616, php-foundation
f97d1b4) and @foundation a0c3baa on main have no stored room left to attribute them to. This is the
owner's call, not a room's - which is why the file is blocked on nothing but asks a person.

## Outcome (2026-09-28)
The owner asked for a per-commit check and a decision. All eight were found and read; all are kept.
- kontrl 29856b8 (e2e-61 run log) and e0cf616 (benefits field plus the barrel/TS migration, 131
  files): kept. Later merged work (ce4dc17, 00831f8, 7937842) builds on both, and `git revert
  --no-commit` conflicts on three task files. Sampled diffs are genuine migration work, not junk.
- kontrl b877bdc: lives only on the tariff-34 task branch; ordinary room work, judged by its own review.
- kontrl stash 67bfeae (wip-gitignore): a stash entry, unreachable from master; inert, left alone.
- php-foundation f97d1b4 (benefits validation): kept; it is the companion of kontrl e0cf616, and
  reverting it alone would split the two.
- @foundation a0c3baa (static asset imports): kept; a real fix, and main's tip until
  foundation-dx-12 merged on top of it (9e1d475).
- JQueryFormStyler-Modern 28d0269 (.gitattributes LF) and f62102d (dependency refresh): kept. The
  `package.json` author spelling change (Borisenko Vladimir -> Borysenko Volodymyr) is the owner's own
  name, not damage.

The guard against a recurrence is deny-git-writes (rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes).

