# MEGA two-way sync — how to add a new folder

The sync runs through **MEGAcmd** (not rclone, not the MEGAsync desktop app). It lives on the docker VM
(192.168.1.247). Every folder is its own sync pair (rather than one big pair over all of `Domains`) — that
way each project can keep its own ignore rules.

## The current state

To see what is being synced right now:

```
ssh root@192.168.1.247
mega-sync
```

It prints a table: ID, LOCALPATH, REMOTEPATH, RUN_STATE, STATUS.

## Adding a new folder to the sync

1. Make sure the folder already exists locally:
   `/opt/data/cloud/mega/Domains/<name>`

2. Create a `.megaignore` inside it (the rules for what NOT to sync). Copy the template from an existing
   project as a base:

   ```
   cp /opt/data/cloud/mega/Domains/kontrl/.megaignore \
      /opt/data/cloud/mega/Domains/<name>/.megaignore
   ```

   Adjust it to the actual stack (for a non-PHP project, for example, drop `storage/debugbar` and
   `storage/framework` — those are Laravel-specific).

   `.megaignore` syntax (gitignore-like, with its own prefixes):
   - `-:pattern` — a plain exclusion (a file or a directory, exact match)
   - `-dnG:name` — a directory by name, case-insensitive (G), recursively
   - `-fnG:*.log` — files by a name mask
   - `-dpG:path/sub` — a directory by relative path

   The base set used everywhere already: `node_modules`, `vendor` (add it for PHP), `.git`, `.idea`,
   `.vscode`, `dist`, `build`, `__pycache__`, `.venv`, `Thumbs.db`, `*.log`, `*.tmp`.

3. Create the remote directory — `mega-sync` does NOT create it for you, and without it you get
   `Remote directory ... does not exist`:

   ```
   mega-mkdir /Domains/<name>
   ```

4. Add the sync pair:

   ```
   mega-sync /opt/data/cloud/mega/Domains/<name> /Domains/<name>
   ```

   Success looks like this: `Added sync: /opt/... to /Domains/<name>`

5. Check the status (it should go `Syncing` → `Synced`):

   ```
   mega-sync
   ```

## Managing an existing sync

```
mega-sync --pause <ID|path>     # suspend
mega-sync --enable <ID|path>    # resume
mega-sync --delete <ID|path>    # remove the sync pair (files are NOT deleted)
```

## Where an npm script finds its binaries

The rule, once, so the next project does not rediscover it:

**`node_modules` is excluded from the sync and exists exactly once per project — in that project's
canonical checkout on the application host. Nothing else has a copy, and nothing should make one.**

`npm run <script>` finds `vite`, `cross-env`, `playwright` and the rest through
`node_modules/.bin/`, which is a directory of symlinks npm writes at install time. Two facts about
this rig decide everything else:

- `.megaignore` carries `-dnG:node_modules` in every project, so the tree never travels. kontrl syncs
  87.56 MB / 4,078 files; its `node_modules` alone is 846 MB / 1,175 packages. Its `.bin` is complete
  and correct — 87 packages declare a bin, 88 entries are present, none missing — because MEGA has
  never touched it. **A missing `.bin` is never a sync problem; it means you are looking at a
  directory that is not the canonical checkout.**
- A **git worktree** (`.worktrees/<key>/<project>`, what every agent room works in) cannot have one:
  `node_modules` is in `.gitignore`, so `git worktree add` does not bring it, and 846 MB per room is
  impossible on a 32 GB disk.

So a worktree borrows the canonical tree, by two routes, and both are already in place:

- **In the tree itself**: `sk-worktree` creates a *relative* symlink
  `<tree>/node_modules -> ../../../<project>/node_modules`. Relative on purpose — the same directory
  is read at `/opt/data/cloud/mega/Domains` on both hosts, and at `/workspace` and `/projects` inside
  the canvas container; an absolute path is right at one of those and wrong at the other two. This is
  what an agent room uses when it runs `npm`/`npx` in its own workdir. It is created when the tree is
  made, and backfilled for every existing tree by the hourly `sk-worktree-gc.timer`; `sk-worktree
  repair` does it on demand.
- **In a container**: `docker-compose.worktree.yml` bind-mounts the canonical `node_modules`,
  `vendor` and `public/build` over `/app/...` **read-only**. `sk-run` appends that overlay to
  `$COMPOSE_FILES` whenever `--in=<key>` names a tree, so every `docker compose ... run --rm app`
  gets it. A `docker compose` call in `sk-run` that forgets `$COMPOSE_FILES` while `$SRC` points at a
  tree is a bug — it is what left `kontrl-ssr-1` crash-looping 2,540 times behind a build that could
  not run.

Consequences worth knowing:

- The symlink is **shared and writable** where the container overlay is read-only. A room that runs
  `npm install` in its worktree writes into the project's one real `node_modules`, for everybody. Rooms
  should not install; `sk-run install` exists for that and knows where to put things.
- Two lanes building the same project at once share `node_modules/.vite`, vite's cache. Not observed
  biting yet; if a build ever fails oddly while another is running, look here first.
- A tree that has a **real** `node_modules` directory of its own (a room that did install) is left
  alone — that copy wins, and nothing overwrites it with a link.

## Keeping secrets out of the cloud

A file can be kept locally and NOT synced to the cloud, through a rule in that directory's
`.megaignore`:

```
-fnG:keys.md
```

That is how `free-llm/keys.md` is handled: it sits on the server (mode 600) and never travels to MEGA. To
check what actually went up: `mega-ls /Domains/<name>`.

## Important

- Removing a sync pair (`--delete`) does NOT delete files, locally or in MEGA — it only breaks the link.
- A new folder without a `.megaignore` syncs absolutely everything, `node_modules`/`vendor` included —
  which is slow and eats the quota for nothing. Always create `.megaignore` BEFORE `mega-sync add`, not
  after.
- On the PC (WSL) the MEGAcmd logic and the account are the same — a folder added here appears there by
  itself after the PC side's next login/sync.
- The watchdogs `~/.local/bin/mega-watchdog.sh` (PC, cron every 5 min) and `mega-cmd.service` (server,
  systemd) restart mega-cmd-server if it dies. Do not touch these units without a reason.
