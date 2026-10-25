---
id: rig-panel-2026-10-19-the-owner-cannot-make-a-project-from-the-panel
project: free-llm
source: owner
severity: moderate
evidence:
  - "The owner, 2026-10-19: the panel has no control to make a project; today it is only the Telegram `nn:` button (`rigcore/telegram/callbacks.py:cb_project_new`, then `commands.relay_message` waiting for the name)."
  - "What that door writes: nothing itself. `relay_message` checks `NEW_PROJECT_RE` and `git.known_projects()`, then starts an agent conversation with the catalogue text `create_new_project` (README.md, .gitignore, \"Commit nothing\"). The bridge has no access to /workspace and an agent room is denied `git init` there (`tests/test_deny_git_init_under_workspace_hook.py`), so the folder it makes is not a repository and `room_preflight` refuses it (`worktrees.repo_can_branch`: not a git repository)."
  - "A project is a directory under PROJECTS_ROOT (`panel/stores.project_dirs`, `git._discover_projects`); its policy entry is implicit - `settings.dispatch_level` reads an unlisted project as `off` - and `.freellm/branch` is optional (only where the working branch is not main). Nothing else is registered."
acceptance: "From /projects the owner previews a new project (the path, the files, the git steps, what is not done), confirms it, and finds `<PROJECTS_ROOT>/<name>` with README.md, .gitignore, docs/TASKS/.gitkeep and one commit by `owner` on `main`; an existing name (any case) or one outside the name rule is refused and nothing is written; the write needs the panel token and is one line in actions.log. Proven by `tests/tier2/test_panel_controls_api.py` (preview writes nothing, create without the digest is refused, the existing name is refused, nothing appears outside the root) and `tests/test_panel_project_task_controls_2026_10_19.py` (the Telegram door reads the same name rule)."
generated_by: owner
proposed_on: 2026-10-19
---

# A new project from the panel

`rigcore.common.newproject` is the one implementation: the name rule (`NAME_RE`, the Telegram prompt's own), `layout` (what a fresh folder holds), `plan` (a dry description with a digest) and `create` (the folder made with `os.mkdir`, the files through `filestore`, `git init -b main`, one commit; everything removed again if a step fails, and only what this call made). `rigcore.panel.projectnew` wires it to the host (`POST /api/dash/new-project`, `preview` / `create`), `taskctl.js` draws the two-step dialog.

## Out of scope (own tasks)
- The guard hooks (`oh-hooks-apply`), the project's test suite and the VM 105 stack registration (`sk-run`): `rig-panel-2026-10-19-a-new-project-is-not-ready-for-rooms-until-three-more-things-are-done`.
- Making the Telegram door commit: it cannot (no /workspace, `git init` denied to agents); it shares only the name rule and the promise of the minimal folder.
