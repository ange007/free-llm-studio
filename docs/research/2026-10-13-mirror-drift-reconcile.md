# Mirror drift reconcile, 2026-10-13

## Mechanism

- `rig-mirror-drift` (CT 109, `/usr/local/bin/rig-mirror-drift`, installed by `rig/.mirror-drift-is-loud.py`) runs
  `git -C /mnt/mega/free-llm status --porcelain -- devtools-stacks` and fails when tool/config files are
  uncommitted. Rolling telemetry (usage, guard, quality-index, reliability, providers-state, health, bench*) is
  counted but never raises the alarm. It also warns if the carrier (`rig-carry-tools`, hourly) has not written for 3 h.
- The carrier copies live files (`pct pull` from 104 and other hosts, `pct push` into 109's mirror path). Nothing commits them.
- **Key finding: CT 109 does not see the same git repo as the WSL main checkout.** On 109, `/mnt/mega/free-llm/.git`
  is a stale MEGA-synced copy: branch `main` at `825c971` (2026-09-21, 241 commits, 4 branches, no `installed`),
  an object that does NOT exist in the WSL repo. Its `.git/HEAD` and `refs/heads/main` have not changed since September;
  only `index` moves. Its status shows 207 tool/config files uncommitted (the WSL tree has 202 entries of all kinds).
  So committing in the WSL repo, or moving the WSL checkout to `installed`, cannot by itself turn the check green:
  the check compares the live files against 109's own stale HEAD.
- The WSL checkout is also a stale view of the mirror files: on 109 `litellm/config.yaml` is dated 2026-10-13 15:51
  (41877 bytes), the WSL copy is 2026-10-11 21:56 (40260 bytes). The carrier is alive ("last wrote 0h ago").
- Line: `installed` = `fix/flaky-tests` = `dc6ffd8e` (archive: «Merge branch 'p1-gw-merged' into fix/flaky-tests») (0 commits apart). `main` (WSL, `b107fa8b` (archive: «file: the daily evidence run overwrites the usage file the planner…»)) is NOT an ancestor: 1060 commits on
  `installed` are not in `main`, 3 on `main` are not in `installed` (merge-base `ee143adb` (archive: «file: the local model shares a container with the proxy every room…»); the three are `6268fb31` (archive: «fix: a runaway Prisma engine takes down the proxy, not the gateway…») Prisma-engine fix,
  `63568796` (archive: «docs: which external model ratings are worth feeding the planner») docs, `b107fa8b` file task). The deployed line is `installed`; `main` is behind it.
  (The session's git status snapshot said `fix/flaky-tests`; the WSL main checkout is actually on `main`.)

## Classes (202 entries in the WSL main checkout)

| class | meaning | count |
|---|---|---|
| a | working file byte-identical to `installed` | 46 |
| b | equals an OLDER commit of the line (live behind; not installed yet): not committed | 42 |
| c | equals no commit | 25 |
| d | deleted tracked files (exist in `installed`) | 2 |
| d | tracked in `main` only, absent in `installed` (modified, from the 3 main-only commits) | 6 |
| d | untracked | 81 |

(The 3 staged `rig/mcp/` additions and `docs/providers-registry.json` are in b: equal to `5b85a8fe` (archive: «feat: give the operator a structured MCP server instead of ad-hoc ssh…»), `8c6e6dbf` (archive: «fix: a local model the host has no memory to load is no longer placed…»).)

### b (42, not committed): live is older than the line
SETUP-NEW-RIG(.uk).md, app-host-scripts/sk-run, host-scripts/{canvas-lane-follow,oh-provision,review-server,room-outcome-audit,room_keys.py,stack-update.sh},
litellm/{litellm-reload,litellm-unpin,model-autoroute,model-daily-cap,model-guard,model-health,model-plan,model-refusals,model-repair,model-widen,policy-drift,provider-apply,provider-audit,provider-state},
oh-skills/01-workspace.md.tmpl, oh-telegram/bridge.py, openhands-canvas/skills/ws-sites, openhands/skills/ws-sites, openhands/oh-subagents/*.md (7), serverkit-mcp/server.py,
docs/core/manifest.json, docs/providers-registry.json, rig/core-manifest.py, rig/mcp/{README.md,hosts.toml,rig_ops.py}.
Notable: `model-plan` (994e4fd6 (archive: «fix: the condense lane's window is the measured size of its calls…»)), `review-server` (40f3583e (archive: «fix: a waiting fix round gets a freed lane before a new task, and a…»)), `bridge.py` (818ae096 (archive: «feat: the merge knows who wrote a file in a main tree - canvas hook…»)) and `serverkit-mcp/server.py` are old versions: those hosts are
not running the installed line's code, or the mirror copy is stale. Verify with `deploy_parity` before trusting.

### c (25): committed 6, skipped 19
Committed on branch `drift-sync`; each is additions only on top of the line:
- host-scripts/rig.conf: live `/etc/rig.conf` on devtools has `CANVAS_UI_URL` set (confirmed read-only); 3-way merged, the line's `RIG_API_PORT` kept (live lacks it).
- docs/TASKS/done/ two files ("Done" sections) and docs/TASKS/proposed/ three files ("Seen again" notes), 3-way merged so the line's newer triage front matter is kept.

Skipped, with reasons:
- Rolling/generated telemetry, not edits: litellm/{usage,guard,health,bench-big,quality-index,reliability,providers-state}.json, litellm/model-catalog.json (675 KB),
  measurements/{context-meter.tsv,mega-revert-watch.json}, model-audit.md, shared-map.md ("Do not edit by hand").
- oh-telegram/data/state.json (1 MB of chat state, tracked at the line; chat content, not for git).
- litellm/config.yaml: planner-generated and diverges both ways (239 line-only lines, 1050 live-only): needs a fresh carry, not a commit.
- litellm/providers.yaml: stale mirror. The WSL copy has the panel's enabled additions (cloudflare 09-30, sambanova 10-02, modelscope 10-05, opencode-go 10-07) but lacks
  the line's `lanes:` block (reconciled from live 2026-10-11); a 3-way merge gave 3 conflicts. Owner decision after a fresh carry.
- openhands(-canvas)/skills/{01-workspace.md,project-selection/SKILL.md}: generated from the template; the live copy (6 KB) is older than the line's (22 KB), same class as b.
- Secret scan of all 25 c files: no key patterns found; the committed diff was scanned too.

### d
- Deleted: host-scripts/sk-worktree-rooms.{service,timer}: exist in `installed`; the carrier removed them live. Owner decision (likely retired on the host); not committed.
- Tracked in main only (6 docs/TASKS/proposed files modified): belong to the 3 main-only commits; not in the line. Nothing to do here.
- Untracked (81): litellm/requests/* (17), 38 docs/TASKS/proposed drafts, rig/ (6), review-panel (2), systemd (2), local-model, LOCAL-MODEL.md, install-local-model.sh, ws-demo skills,
  .claude, evidence, plus odd names `...` and `fix`. Not touched; the task drafts and local-model files deserve a separate commit once the owner confirms.

## Making the check green (owner runs; nothing was changed in the main checkout)

The check is evaluated by 109's own `.git`. Do these in order.

1. Land the work: fast-forward the line to `drift-sync` (one fix commit plus this note), in a worktree of the line, not in the dirty main checkout:
   `git switch fix/flaky-tests && git merge --ff-only drift-sync && git branch -f installed fix/flaky-tests`
   (if `fix/flaky-tests` is checked out in a worktree, run it there).
2. Point 109's repo at the real history, keeping its working files. On 109:
   `cd /mnt/mega/free-llm && git remote set-url origin <app-host mirror>/free-rig.git && git fetch origin installed && git reset --mixed origin/installed`
   (the mirror push is `rig/.push-the-rig-mirror.sh`, remote `ssh://root@192.168.1.247/srv/git/free-rig.git`; it pushes `main`, so push `installed` there first.)
   `--mixed` moves only HEAD and the index; working files stay. The check then reports only real differences.
   Expect it to stay red until class b is installed and the skipped c files are refreshed: those are genuinely different from the line, which is the check working.
   Alternative: change the check to compare against a dedicated mirror branch.

For the WSL main checkout (optional; it holds the mirrored files and is dirty by design):

    cd ~/Domains/free-llm
    git switch -c drift-backup-20261013          # carries the working tree along; nothing lost
    git add -u                                   # tracked changes only; untracked files stay put
    git commit -m "drift-backup 2026-10-13: mirror state before moving to installed"
    git switch installed                         # refuses on a colliding untracked file; nothing is overwritten

Safe because the backup commit holds every tracked change before the switch, and git refuses to overwrite untracked files.
Caveat: `git add -u` also stages `oh-telegram/data/state.json` (chat state); keep that backup branch local, never push it.
After the switch the carrier re-dirties the tree on its next run, so the mirror needs its own tree or the check goes red again by design.
