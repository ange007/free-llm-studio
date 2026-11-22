# Global rules for every OpenCode agent

## Tests: only what the change touches
Run the tests of the files you changed, the tests of their direct callers, and the project's quick guard checks. Run the
whole suite only for a global change (a shared module used everywhere, a dependency upgrade, many branches at once).
Say which tests ran and why that set is enough.

## Scratch directories and test data
Do not create new directories (next to repositories, in the home directory, in a shared temp folder) for tests,
experiments or documents unless the task needs one. Use what exists: the project's own `tests/` fixtures and
`docs/`, a fresh temporary directory for throwaway data, a git worktree for branch work. Name anything you do create
for its purpose (`tmp-<task>-<date>`), never `test`, `smoke` or `base`.

When the work ends, also on failure, remove what you made: scratch directories, temporary worktrees, test projects,
helper scripts, and restore any configuration you changed for a test. Before deleting, check that nothing unique is
inside (uncommitted changes, unpushed commits); if there is, report it instead of deleting.
