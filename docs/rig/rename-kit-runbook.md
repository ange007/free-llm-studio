# Runbook: this repository `free-llm` becomes `free-llm-studio` (phase B of the rename window)

Task `docs/TASKS/proposed/rig-repo-2026-10-23-the-agent-repo-is-free-llm-studio-and-the-core-is-free-llm.md`, step 1. Design
`docs/design/2026-10-25-project-sources-and-sync.md` 8.1 and 8.3 (phase B). Phase A (the root `/opt/data/projects`) is live. The core's
rename to `free-llm` is a later window. Until that window, nothing may call this repository `free-llm` by path.

Every piece installs through a script of this repository:

| Piece | Installer |
|---|---|
| quiesce / unquiesce (autodispatch, timers, stacks, CT 109, MEGAcmd) | `rig/rig-layout quiesce` / `unquiesce` |
| VM 105: the MEGAcmd pair, `mega-mv` of the MEGA folder, `mv -T` of the directory, the root's links, the mirror (+ old-name symlink), the kit's origin, the pull key, config files, the two host-only scripts, KIT_DIR | `rig/rig-rename-kit move` (app) |
| serv1: KIT_DIR; CT 109 started again | `rig/rig-rename-kit move` (hv) |
| CT 109: KIT_DIR, oh-telegram's binds, the canvas's workspace list and settings, safe.directory | `rig/rig-rename-kit move` (dev) |
| the repository's live literals (scripts, units, compose, skills, docs, open tasks' `project:`) | `rig/rig-rename-kit repo --apply` (a commit) |
| installed code, units, skills, the gateway's hooks.env | `rig/rig-ship` of that commit |
| the slot-test server on CT 109 (`/root/pt.py` reads the checkout) | `rig/pt-install.sh` |
| the owner's PC: origin URL, worktree links, Claude project folders | `rig/rig-rename-kit pc --apply` |
| `dispatch.mode` off / back | the panel (Settings > work) |
| memory notes and CLAUDE.md files | by hand: the owner, or the operator at his request (never a tool) |

## Before the window (any day, the rig live)

1. **Fix the MEGAcmd blocker** (found 2026-10-25). A `mega-cmd-server` runs outside its unit on VM 105. It was spawned at 14:54:53 by a
   client call while phase A had the unit stopped. The unit has crash-looped beside it since 14:55:17 (`NRestarts` 345 at 16:22).
   `rig-rename-kit check` reports it as a BLOCKER and `move` refuses. See
   `docs/TASKS/proposed/rig-host-2026-10-25-a-megacmd-server-runs-outside-its-unit.md`.
2. **Prepare the rename commit** on a branch of `installed`:
   `rig/rig-rename-kit repo` (dry: 266 files on 2026-10-25), then `repo --apply`, commit, then `rig/slot-test kitrename --full`.
   Fix what the mechanical rewrite cannot know, by hand, on the branch. Known: the `rig_owned` set in `tests/test_projectsource_2026_10_25.py`
   (`{..., "free-llm"}`) and anything the suite names. Do not merge yet. Re-run `repo` just before the window: other work lands meanwhile.
3. **The owner's PC.** The checkout `~/Domains/free-llm` has 10 other worktrees (2026-10-25). Finish or remove every one you can. Their
   `.git` links name the old path. `rig/rig-rename-kit pc` lists them.
4. `rig/rig-rename-kit check` (WSL, `RIG_SHIP_HV` and `RIG_SHIP_APPHOST` set as for rig-ship). Expect no BLOCKER.
5. A fresh `rig-backup`. Take `qm snapshot 105 pre-kit-rename` and `pct snapshot 109 pre-kit-rename`. Write down the current `dispatch.mode`.

## The window

6. Panel: `dispatch.mode` = off. Wait for no live room.
7. `rig/rig-layout quiesce --apply`. It sets the rig-wide hold (no room of any kind starts or resumes: dispatch, reviewer, fix round, resolver,
   heir, clean round) and pauses every live room through the panel's "stop" (resumable, ids journaled), so it needs minutes, not "until the
   rooms end". If it still reports a live room (one the canvas had not marked paused yet), run it again. Step 12's unquiesce lifts the hold and
   continues exactly the rooms it paused. A dry run (no `--apply`) lists the rooms it would pause.
8. The owner closes VS Code and Claude on `~/Domains/free-llm`. The MEGA client stays running.
   Its root sync (`~/Domains` <-> `/Domains`) turns the server's `mega-mv` into a local rename.
9. From a WSL shell **outside** the checkout (`cd ~`):
   `~/Domains/free-llm/rig/rig-rename-kit move`, read it, then `... move --apply`.
   The tool reads all its sources once at start, because MEGA renames the folder it runs from.
   - Order: app, hv, dev. On VM 105 the steps run in this order:
     1. start MEGAcmd;
     2. wait for the pair to be Running/Synced;
     3. delete the pair;
     4. `mega-mv`;
     5. `mv -T`;
     6. the links, the mirror, the key, the config and KIT_DIR;
     7. the pair again, with the proof (up to 20 min): Running/Synced, the remote file and folder counts as before, no transfer seen.
   - On serv1 (hv) the tool starts the projects mount before CT 109. The quiesce holds the mount unit masked, and CT 109's start waits for
     it (`pve-container@109.service.d/10-wait-for-mega.conf`, 90 s). Two journaled steps, in this order, each with its undo:
     1. unmask and start the projects mount (the unit name comes from rigconf, `rigconf.mount_unit(rigconf.projects_mount())`);
     2. `pct start 109`.
   - If the proof fails, **stop**. Look at `mega-transfers` and the debris before deciding anything. The rollback is below.
   - **A window script's desktop popups** (the operator's script outside this repository, `msg.exe`): keep each popup to one short line. On
     2026-10-26 `msg.exe` answered "Invalid parameter(s)" and nothing showed, because the message was longer than it accepts. The detail
     goes to the script's log, never into the popup.
10. The owner's PC: wait until `~/Domains/free-llm-studio` exists, `~/Domains/free-llm` is gone, and `~/Domains/free-llm-studio/.git` is there.
    `.git` is excluded from MEGA, but it moves with the folder.
    If the MEGA client stalls on the rename: pause the sync, run `mv ~/Domains/free-llm ~/Domains/free-llm-studio` in WSL, then resume it.
11. Close Claude, then run `~/Domains/free-llm-studio/rig/rig-rename-kit pc` and `pc --apply`. This does three things:
    - the origin becomes `.../free-llm-studio.git`;
    - `git worktree repair` runs for the WSL-made worktrees;
    - Claude's project folders are renamed.
    The Windows-made agent worktrees (`//wsl.localhost/...`) are repaired from Windows git, or removed.
    WSL git cannot resolve their links (memory note "worktree-agents-host-route").
12. `rig/rig-layout unquiesce --apply`. It recreates agent-canvas, oh-telegram and code-server. oh-telegram picks up its new binds.
13. Merge the rename branch, then `rig/rig-ship <sha>` from `~/Domains/free-llm-studio`. Its record step moves CT 109's checkout through
    KIT_DIR. Then `rig/pt-install.sh`.
14. **Gate B**:
    - `rig/rig-rename-kit check`: 0 changes and no `literal` line on any host;
    - `rig/rig-layout check` clean;
    - on VM 105, `mega-sync` (the whole list, never one ID) shows `/opt/data/projects/free-llm-studio <-> /Domains/free-llm-studio`
      Running/Synced, `mega-transfers` is empty after 10 min, and `mega-sync-issues` is the baseline;
    - both `/srv/git/free-llm-studio.git` and `/srv/git/free-rig.git` answer, and `rig-hv-pull` on serv1 passes once;
    - the panel lists every project, with no `free-llm` and no duplicate; `rig/slot-test x --panel-smoke` passes;
    - `shared-map-gen` writes `/opt/data/projects/free-llm-studio/shared-map.md`;
    - one room runs end to end on a small project;
    - `rig/slot-test kitrename --full` passes, and `test_no_old_kit_literal_outside_history_once_the_window_has_run` now runs instead of skipping.
15. Panel: `dispatch.mode` back to the recorded value.
16. Update the memory notes and CLAUDE.md lines listed below.

## If CT 109 does not come up

Panel, bridge and canvas are off until it does. Run these on serv1 (`ssh root@<hv>`), in order, and stop at the first that fixes it:

1. `pct status 109`, then `journalctl -u pve-container@109 -n 40`. A `start-pre` timeout after 90 s means the projects mount is not active.
2. The mount unit, read through rigconf and never typed from memory:
   `U=$(python3 -c "import sys; sys.path.insert(0, '/usr/local/lib'); import rigconf; print(rigconf.mount_unit(rigconf.projects_mount()))")`,
   then `systemctl is-active $U`.
3. If it is masked or stopped (the quiesce's state): `systemctl unmask $U; systemctl start $U`, then `findmnt $(python3 /usr/local/lib/rigconf.py mount)`.
   If the start hangs, the app host's NFS export is down: fix VM 105 first (see the memory note "NFS hard deadlock" before any reboot).
4. `pct start 109`, then `pct exec 109 -- systemctl is-system-running`.
5. When it is up: `rig/rig-layout unquiesce --apply` (step 12) or, to retry the tool, `rig/rig-rename-kit move --apply` again. It sees the
   mount active and CT 109 running and has nothing left to do for them.

Do **not** run `rollback --apply` for a CT that merely did not start. Its journaled undo of the mount step stops and masks the mount
again, which is right only when the whole move is being undone.

## Rollback (the rig still quiesced)

Run `rig/rig-rename-kit rollback --apply` (dev, hv, app; each step's undo from the journal, in reverse). On VM 105 that does three things:
- the new pair is deleted, the directory is renamed back and `mega-mv` moves the folder back;
- the old pair is re-added at its old local path, read from `/var/lib/rig-layout/kit-pair.before`;
- MEGAcmd is stopped and masked again, as the quiesce left it.

The owner's PC follows the remote move back. A `pc --apply` already run is undone by hand: rename the Claude folders back and run
`git remote set-url origin` with the old URL. Last resort: the two snapshots.

## What stays for one release, and what is left (s11)

- `/srv/git/free-rig.git` stays as a symlink to `free-llm-studio.git` for one release. The old `safe.directory` entries stay too.
  `rig-rename-kit`'s `ALIASES` lists both. s11 removes them, before the core window takes the name `free-llm`.
- **No filesystem alias** `free-llm -> free-llm-studio` in the projects root. Every root scan (the project list, shared-map-gen, the backups)
  would list the kit twice, and the next window needs the name for the core.
- **Not changed:**
  - the product's name `free-llm`;
  - `/usr/local/lib/free-llm`;
  - the `FREE_LLM_*` settings;
  - the User-Agent `free-llm/`;
  - the history: done and rejected tasks, research, designs, `log.md`, applied patches, and the evidence lines of open tasks.

## Memory notes and CLAUDE.md (the owner's machine; no tool edits them)

- **Claude project folders.** Claude Code names a project's folder after its path:
  - `C:\Users\sluggard.DESKTOP-2SI02EV\.claude\projects\--wsl-localhost-Ubuntu-24-04-home-ange007-Domains-free-llm` (63 notes, used by
    VS Code on Windows);
  - `~/.claude/projects/-home-ange007-Domains-free-llm` (59 notes, Claude inside WSL).

  `pc --apply` **renames** both, with the transcripts, to `...-Domains-free-llm-studio`. It renames rather than copies: in the core window
  the old name would otherwise hand the rig's memory to the core. `~/.claude.json` (WSL) holds a project entry for
  `/home/ange007/Domains/free-llm`. Claude makes a new entry for the new path, so trust and MCP approvals are asked once again.
- **Notes that name the old path** (2026-10-25):
  - `free-llm-core-rig-split.md:32`;
  - `handoff-2026-10-15.md:11`;
  - `free-llm-history-squash-plan.md:34,48`;
  - `git-mirrors-on-app-host.md:20,24`;
  - `installed-line-branch.md:30,33`;
  - `keys-on-the-mega-mirror.md:11`;
  - `rig-record-lives-in-the-repo.md:17`;
  - `shared-code-map.md:11,12`.

  `rig-rename-kit pc` lists them again with counts. Notes that use `free-llm` as the repository's *name* also follow:
  `MEMORY.md`'s line "free-llm=rig, free-llm-core=core" and `free-llm-core-rig-split.md`.
- **CLAUDE.md.** This repository's `CLAUDE.md` names the repo (`# free-llm (the rig)`), not a path. The owner decides its title. The two
  global CLAUDE.md files name no path.
- **VS Code.** The folder is reopened at `\\wsl.localhost\Ubuntu-24.04\home\ange007\Domains\free-llm-studio`. Recent-folder entries go stale.
