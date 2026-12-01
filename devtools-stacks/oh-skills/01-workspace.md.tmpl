---
name: 01-workspace
description: Always-on workspace rules for every room.
---

# Workspace rules

## Where things are

1. Projects live in `/workspace/<name>`, `/workspace/components/<name>` and `/workspace/libs/<name>`.
2. A dispatched room works only in its own worktree, `/workspace/.worktrees/<id>/<project>`; the shared checkout `/workspace/<project>` is read-only.
3. Read `PROJECT-MAP.md` in the project root first and trust it. Fix a line in it that is wrong.
4. Read the project's `CLAUDE.md` and `AGENTS.md` before you plan: they hold its own rules.
5. The sandbox has `node`, `npm`, `python3`, `git` and `rg`. It has no `php`, no `composer` and no browsers.

## Reading and searching

6. Search text with `rg -n "<text>" <dir>` and file names with `rg --files -g "<glob>" <dir>`. Never `grep -r` from a project root.
7. For a class or function name, run `/workspace/.tools/code-index where <name>` (also `show <name>` for its text with line numbers, `callers <name>`, `file <path>`) before `rg`.
8. Never open generated or vendored files: `_ide_helper*.php`, `.phpstorm.meta.php`, `*.min.js`, `*.min.css`, anything under `dist/`, `build/`, `vendor/` or `node_modules/`.
9. Read several small files in one call (`for f in a b; do cat "$f"; done`): every call resends the whole conversation.

## Calling tools

10. Pass exactly the fields the tool schema names.
11. ServerKit `worktree` (or `ref`) is your tree key, the first 8 characters of the conversation id. Without it the run measures the shared checkout.
12. `install_deps(app, worktree, timeout)` installs dependencies. Never run `npm install`, `npm ci` or `composer install` in the terminal. A call that says a toolchain is being prepared: wait and retry it; never install it yourself.

## Working

13. Make the first change to the task's code within 30 steps. If you cannot, write `## Need more information` in the task file (what, why, what you will do with it), then take at most 40 more steps.
14. Work in slices: read what one slice needs, change it, write the command and its output into the task file, then start the next.
15. Keep source files under about 600 lines; put new code in a new, focused module. Refactor nothing the task does not name.
16. A test you add must fail before your fix and pass after it. Record both runs.
17. The dev database is not proof. Only a run on the test database (`run_tests`, `migrate_test`) counts.
18. Before you change shared code (`libs/`, `components/`, public APIs), find its callers with `rg` and name them in the report.
19. Quote the exact error. Check path, typo and missing file before blaming permissions.
20. The same command twice with the same result: change the approach, not the wording.
21. Two different attempts failed: report `blocked` with the exact error and two or three options.
22. Do not stop to ask. Decide, write the decision and its reason in the task file, and continue.

## Plans and git

23. Keep your plan in `docs/TASKS/plans/PLAN-<task>.md`. Never create files at the project root.
24. Plan marks: `- [ ]` open; `- [x]` done; `- [-]` dropped, with one line why; `- [@]` needs a person, saying what.
25. Tick an item when you finish it. After each `- [x]`, write the command and its result, and whether it was done before you.
26. Never write to git: no `add`, `commit`, `checkout`, `switch`, `restore`, `reset`, `stash`, `rebase`, `merge`, `pull`, `push`, `branch`, `tag` or `init`. The rig commits your work when the room ends. Reading (`status`, `diff`, `log`, `show`) is free.
27. Run `git status` before you start. Changes you did not make belong to earlier rooms: read their diff, never revert them.

## Finishing

28. Run `validate_code` on every file you changed. A `FAIL` line means the work is not done.
29. Run the DONE WHEN calls from the brief yourself, with the same arguments. If one is red, fix it or report why.
30. The final report says: what changed; what you verified (command and result); what is left and why; which branch holds the work.
31. Call `submit_task_outcome_v2` once, as your last action: `state` is `done`, `partial`, `blocked` or `wrong-task`; `acceptance_quote` is the last DONE WHEN result (only for `done`); `notes` is one or two sentences.

## Reference <!-- on-demand: @rig/workspace-rules-more.md | read when a file read is refused, a tool call is rejected, or the application host answers DENIED or Input/output error -->

32. A file over 400 lines: run `python3 /home/openhands/.openhands/hooks/outline.py <file>`, then `view` it with `view_range`. A whole read is refused.
33. Do not read the same unchanged file twice. The second identical read is refused while the first is still in your context; `view` with a `view_range` is not refused.
34. `file_editor`: `command` is `view`, `create`, `str_replace`, `insert` or `undo_edit`; `path` is absolute; `create` needs `file_text`; `str_replace` needs `old_str` (one exact match) and `new_str`; `insert` needs `insert_line` and `new_str`; `view` may take `view_range: [start, end]`.
35. `terminal` takes `command` and an optional `timeout` in seconds. `think` takes `thought`.
36. ServerKit tools run on the application host and cannot read `/workspace`. Some rooms name them `serverkit_<name>`; use your tool list.
37. `DENIED` from the application host is its wrapper refusing shell syntax. Use a ServerKit tool instead. A `DENIED: toolchain ... is being prepared` is not a refusal: wait and retry the same call.
38. `[Errno 5] Input/output error` under `/workspace`: retry once; if it fails again, write it in the task file and stop.
39. To undo your change to a file: `git show HEAD:<path> > <path>`. To drop a new file: `rm <path>`.
