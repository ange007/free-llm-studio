# Rebuild drill: the devtools host (LXC 109) from zero plus state

Date: 2026-10-05 (times are the hypervisor's clock, EEST). The previous drill did the same for the gateway
(`docs/research/2026-10-05-rebuild-drill-gateway.md`). Live 109, 104 and 105 were only read. Nothing on them was
stopped, restarted or written, with one exception that is not a write to state: the `sqlite3` dump of three live
SQLite files was read through `file:...?mode=ro`. State moved as a tar stream from `pct exec 109` to `pct exec 197`
through the hypervisor's pipe; no secret was written to a file on the hypervisor and none to a synced path. The
temporary comparison files lived in `/dev/shm` and were deleted at once.

## Verdict

**Yes, with the fixes in this branch.** A bare Debian 13 container, the repo, and only the declared state gave a
devtools host whose panel, canvas and bridge matched live 109 on everything the checks could compare. rigcore is
identical file for file (76 files, empty diff). It could **not** be done by following the setup doc as it was: the doc
had no devtools rebuild at all, and five things in the repo's own installers broke it. Two of them would have
destroyed or crashed the rebuilt host (a stale `state.json` copied over the restored one; a bridge that raises
`NameError` on every review file). All are fixed here; the three installer fixes that could be run in isolation were
re-proven on the scratch container, the rest were proven by the second full run. What stays open before vzdump can be
dropped for 109:

1. The restic manifests (added to the research doc and the task) are a design, not a tested backup. This drill is a
   hand-run restore from live 109, not from restic.
2. 11 units and 10 scripts that run on 109 exist in no repo and in no state list (task filed). A rebuilt host works
   without them, but has no `goal-watch`, no overseer, no failure notices, no state backup.
3. The owner has not chosen the rooms rule: a restored `state.json` without `conversations/` releases every room
   binding (observed, below).

## The scratch container

| | |
|---|---|
| id, name | 197, `drill-devtools` (VMID at or above 190; 190 is not used, the gateway drill used it) |
| template | `debian-13-standard_13.1-2` (109 is Debian 13) |
| size | 2 cores, 6144 MB, no swap, 16 GB rootfs on `local-lvm` (109: 4 cores, 12 GB, 70 GB). 7.0 GB used |
| features | `nesting=1,keyctl=1`, privileged like 109 (`pct config 109` has no `unprivileged` line), `onboot 0` |
| address | 192.168.1.197/24, static. Ping unanswered, ARP `FAILED`, nothing else known there. Not 109's `.232`; no DNS name |
| projects share | `mp0: /mnt/pve/mega-domains,mp=/mnt/mega,ro=1`. Proven read-only: `touch /mnt/mega/x` gave `Read-only file system` |
| backup | in no job (`grep 197 /etc/pve/jobs.cfg` empty) |

Safety harness, all in place before any service started:

- **Telegram.** `TG_BOT_TOKEN` and `TG_ALLOWED_CHATS` were restored (the drill needs the file); the stack `.env` also got
  `TELEGRAM_OFF=1` and the store got `platform = none`. The bridge's `tg()` returns before any request when
  `telegram_off()` is true, and `telegram_loop()` idles. The log shows `бот: None`, which is `getMe` not having been
  sent. No webhook registration exists in the bridge for this path. Backstop: `iptables` REJECT for the Telegram
  ranges (149.154.160.0/20, 91.108.0.0/16, 95.161.64.0/20, 185.76.151.0/24) in `OUTPUT` and `DOCKER-USER`.
  Counters at the end: **0 packets from the containers**; 2 packets on the host `OUTPUT` rule, which were my own
  `/dev/tcp` test of the rule before anything started.
- **No rooms.** Canvas `/api/conversations/search` returned `{"items":[]}` throughout. `dispatch.mode` was `off` in
  the scratch store (live: `on`), except for the 40 seconds of the dry run, below (`dry`, then `off` again, read
  back). Timers were never enabled: a `systemctl` shim in front of `PATH` skipped `enable --now`, so
  `goal-watch.timer` and all the others stayed off. `OH_BASE_URL`, `SK_MCP_URL` and `PLAYWRIGHT_MCP` were pointed
  at a dead loopback address.
- **Network.** `OUTPUT` and `DOCKER-USER` accept only the scratch's own address, the router `.1` and NFS (111, 2049) to
  the application host, and reject the rest of 192.168.1.0/24. Proven before use: gateway `.162:4000`, live 109
  `.232:8099` and app host `.247:22` all blocked, internet open. Counters at the end: 44 host packets and 148
  container packets were refused, which are the canvas's profile calls to the gateway, the MCP registrations
  against `.232` and the `sk-run` probe to `.247`: the places where, unblocked, the scratch would have reached live
  hosts.
- **Space.** `lvs`: `pve/data` 71.98% at 02:02, 72.24% when the container was created, 73.88% at its peak (16 GB
  volume, 46% allocated), **71.69% after the destroy**. The net change is the other guests' growth.

## Timeline (02:02 to 02:34)

| time | step |
|---|---|
| 02:02 | `pct config 109`, `lvs`, `pct list`, template list (debian-13-standard on disk), free-address check |
| 02:03:32 | `pct create 197` and start; link and DNS up; `/mnt/mega` read-only proven |
| 02:04 | repo (`git archive` of 6ec0036 (archive: «drill: the gateway rebuilds from zero plus state; fix install.sh and…»), 145 MB) streamed into `/root/repo` |
| 02:04:34 to 02:05:04 | apt prerequisites, Docker CE from Docker's apt repository (29.8.2, compose 5.6.0; live is 29.8.1 / 5.5.1) |
| 02:05 to 02:07 | firewall and proof that live hosts, the gateway and Telegram are unreachable |
| 02:07:28 | declared state restored from live 109 (tar stream; three SQLite files as `iterdump` into new files, `integrity_check` ok); safety edits (`TELEGRAM_OFF`, platform none, mode off) |
| 02:08:30 | `./bootstrap.sh --apply`: `Permission denied` (GAP 2); `bash bootstrap.sh --apply` ran in 13 s |
| 02:09:19 | `oh-provision --apply --force`, run 1. Images pulled and built (agent-canvas 5.4 GB by digest, the pull worked; oh-telegram built); canvas healthy about 02:12; bridge up |
| 02:12 to 02:16 | `canvas-llm-profiles` waits for the blocked gateway (GAP 11); I ended it; `canvas-worker-profiles` Traceback (GAP 5); run 1 done 02:16 |
| 02:17 | restore `state.json` (GAP 4 had overwritten it) and canvas `settings.json` (I had left it out of the first restore: my own omission, it is declared state); fixed `oh-provision` pushed; run 2 |
| 02:25 | run 2 done, no Traceback. Panel `failed`: `No module named 'yaml'` (GAP 3), then `pages/dash.html` missing (GAP 6); both fixed on the scratch |
| 02:26:40 | **panel up on :8099** (`0.0.0.0` of the scratch's own address); `/etc/ssl/review-panel` restored, **:8100 up** about 02:28 |
| 02:29 to 02:33 | verification (below); bridge restarted with the restored `state.json` (GAP 10 found); `rig-autodispatch` died on a missing module (GAP 7), fixed, then ran |
| 02:34:04 | `pct stop 197`, `pct destroy 197 --purge` |

## Time to rebuild

- **Wall clock of the drill, `pct create` to the first healthy panel: 23 minutes** (02:03:32 to 02:26:40), of which
  about 12 were failed attempts, two waits on the gateway that the harness made unreachable, and fixes.
- **A clean run with the fixed scripts, estimated from the segments I timed:** container and repo 1.5 min; apt and
  Docker 30 s; state restore 20 s; `bootstrap.sh` 13 s; `oh-provision --apply --force` about 5 min for the image
  pulls and builds and the apply steps, plus `canvas-llm-profiles` (seconds with a reachable gateway, 4 to 7
  minutes with an unreachable one); panel and verification 1 min. About **10 to 12 minutes**. The fixed
  `oh-provision` was not run end to end on a fresh container: the three step fixes were run as extracted snippets
  on the scratch, `state.json` and `/etc/openhands` were proven by run 2. Treat 12 minutes as the figure and 25 as
  what a first attempt costs.
- Compared with a vzdump restore of 6.0 GB, the rebuild is slower by minutes, needs the internet (apt, Docker,
  ghcr.io, PyPI for the bridge image) and the repo, and needs 16 GB rather than 70.

## Gaps

"Repo" means fixed in this branch.

1. **`SETUP-NEW-RIG.md` has no devtools rebuild.** It covers a first deploy (`bootstrap.sh`, `oh-provision`) from a
   MEGA mirror. Nothing says how Docker is installed, which apt packages the host scripts need, what to restore and
   in which order, or that a restore-first host needs `--force`. Fix (repo): section 4a-4 in `SETUP-NEW-RIG.md` and
   `.uk.md`.
2. **`bootstrap.sh` is `100644` in git**, and the doc says `./bootstrap.sh`: `Permission denied`. Fix (repo):
   `git update-index --chmod=+x`.
3. **Nothing installs `python3-yaml`** (and `requests`, `ripgrep`, `universal-ctags`, `openssh-client`, `sqlite3`).
   `review-server` exits at `import yaml`. Fix (repo): `bootstrap.sh` checks `import yaml, requests` and prints the apt
   line; the doc lists the packages.
4. **`oh-provision --force` overwrote the restored `state.json` with the repo's copy.** The repo carries
   `devtools-stacks/oh-telegram/data/state.json` (165 KB; the live one is 916 KB). The bridge started on the stale
   pairing and bindings. Fix (repo): `copy_dir` never overwrites an existing `data/state.json`. Proven by run 2.
   Open: the stale copy is still committed and `stacks-backup` keeps refreshing it into the mirror; the owner may
   want it out of the repo.
5. **Step 3 of `oh-provision` copies two of four files** of `etc-openhands` (`app-server.env`, `system-suffix.md`).
   `worker-suffix.md` and `worker-tool-profiles.json` were missing, and `canvas-worker-profiles` died with
   `FileNotFoundError`. Fix (repo): a loop over the directory. Proven by run 2 (no Traceback).
6. **Step 3b copies only the top-level files of `review-panel/`**; `pages/*.html` (9 files) were never installed and
   `review-server` crash-looped with `FileNotFoundError: .../pages/dash.html`. Fix (repo): one more directory level.
   Proven on the scratch by running the extracted step.
7. **`provider_map.py` is installed by nothing.** `rig-autodispatch` imports it at line 208 from
   `/usr/local/lib/free-llm`; on live a rig patch script put it there. `ModuleNotFoundError`. Fix (repo): step 2b of
   `oh-provision` installs it from the mirror's `litellm/provider_map.py`. Proven by the extracted step, then the
   dry run.
8. **Step 2b read `rig-notify` from `${PROJECTS_ROOT}/${KIT_DIR}/...` and ignored `MIRROR`.** Fix (repo): `$MIRROR/litellm/`.
9. **`/etc/ssl/review-panel/` (`panel.key` 0600, `panel.crt`, `homelab-ca.crt`) is in no state list.** Without it the
   panel logs `no certificate ... https is off`, has no port 8100, and `/settings` is a full page on 8099, not the
   2172-byte hand-over stub of live. Fix (repo): in the manifest and the doc.
10. **`bridge.py` in the repo lacks `from rigcore.admission import may_resume`**, which live 109 has (a hot patch whose
    comment says `754c9a0 called it without importing it` (archive: «fix: one gate for every start and resume of a room, against…»)). The rebuilt bridge logged `name 'may_resume' is not
    defined` for every review file, three of them every 12 seconds. Fix (repo): the one import line. The file's md5 is
    now equal to live's (`233571e2...`). After pushing it, 0 `may_resume` errors in 40 s.
11. **`canvas-llm-profiles` waits minutes for an unreachable gateway** (90 s timeouts per lane through a canvas that
    holds the call). On a restore the profiles already exist from state. Not fixed; task filed.
12. **`oh-provision` enables eight timers with no off switch and starts none of the other 21 the live host runs.**
    A drill needs it off; a real rebuild needs the rest. Fix (repo): a list of the owed timers, printed with
    `[note]`, started only with `--timers`. The harness shim stays for the eight (`shadow-snap`, `shadow-mirror`,
    `env-backup`, `shared-map`, `canvas-watch`, `canvas-lane-follow`, `room-outcome-audit`, `model-watch-notify`).
13. **Units and scripts on 109 in no repo and no state list:** `container-limits`, `conv-retire`, `goal-watch`,
    `mcp-health`, `oh-context-meter`, `oh-skills-sync` (path and service), `project-map`, `project-notes`,
    `rig-mirror-drift`, `rig-overseer`, `state-backup` (units); `bridge-apply`, `container-limits`, `kit-export`,
    `oh-context-meter`, `pilot-room-flag`, `plan-coverage`, `project-notes-publish`, `rig-mirror-drift`,
    `state-backup`, `task-forge` (`/usr/local/bin`; `py-spy` is a downloaded binary); the 18 `rig-onfailure.conf`
    drop-ins and `rig-notify@.service` (made by `rig/.a-failed-unit-on-devtools-tells-nobody.py`);
    `/etc/docker/daemon.json`, `/root/.ssh/authorized_keys`; the compose files of `code-server` and `homarr` (both
    running; not in `stacks-backup`'s `STACKS`). Not fixed; task
    `rig-host-2026-10-05-devtools-has-eleven-units-and-ten-scripts-in-no-repo` filed. `oh-verify-infra` on the rebuilt
    host says `timer goal-watch: inactive`, which is true and needs the unit first.
14. **`oh-provision` step 1 says `[already here] ... left alone`** for a stack whose state was restored first, so the
    compose file, `Dockerfile` and `bridge.py` never arrive. In the doc (`--force`, and why state still survives).
15. **Smaller:** `bootstrap.sh` appends `DEV_DOMAIN=now` and `DEMO_DOMAIN=local` to a restored `/etc/rig.conf` that live
    does not have; it copies the `*.service` and `*.timer` files into `/usr/local/bin` (the same junk as the gateway
    gap 9); `rig-stack-env` creates a `serverkit-mcp/.env` with four empty names in the directory that was only
    restored for `id_sk`. None blocks anything. Not fixed.
16. **Pinned canvas image:** the design review feared the digest might not re-pull. It pulled
    (`ghcr.io/openhands/agent-canvas@sha256:37575e4e...`, 5.4 GB, about 2 minutes). That is a measurement of today, not a
    guarantee.

### Gaps in the inventory (109)

Needed or restored in the drill, and what the first design listed or missed:

| item | status |
|---|---|
| `/root/keys.md`, `serverkit-mcp/id_sk`, `/root/.bridge-hook-token` | restored 0600 (the last one is 0644 on live; fix it there) |
| ntfy `user.db`, `automations.db`, homarr `db.sqlite` | restored as a dump into a new file; `integrity_check ok`, 8, 11 and 41 tables |
| canvas `secrets.json` with `agent-canvas/.env` | restored together; **0 decrypt errors** in the canvas log. No call that reads a secret was made, so the pairing is not proven by use |
| canvas `settings.json` | needed: without it `oh-apply-config` printed `nothing was active: activated default`, a different profile id from live |
| `/etc/ssl/review-panel/panel.key` | **missed by the review**: GAP 9 |
| `/etc/docker/daemon.json`, `/root/.ssh/authorized_keys` | missed, small |
| `state.json` pointing at conversations | **observed**: with no `conversations/` restored, the bridge printed `зникла: <room> немає - привʼязку відпустив` for every bound room. So the restored `state.json` is consistent with "rooms do not survive", and the panel's room count is 0. The owner's rule is still to choose |
| bridge `data/` `trajectories`, `run-snapshots`, `backups` | not restored, not needed (history class) |
| `conversations/`, `bash_events/` | not restored on purpose |
| `/var/lib/rig-slots`, `rig-cache` | not restored (rebuildable) |

The 109 manifest content is in `docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md` (inventory rows and four
manifests) and in the task `rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest.md`.

## Verification against live (02:26 to 02:33)

| check | live 109 | scratch | result |
|---|---|---|---|
| panel `/api/now`, `/api/inbox`, `/api/projects`, `/settings` | 200 all | **200 all**, same top-level keys and nesting | shape equal |
| `/api/projects`: projects, tasks | 12 projects, 39 tasks | 12, 39 | equal (read from the shared tree) |
| `/api/now`: rooms | 15 | 0 | explained: rooms are canvas conversations, which are history class and were not restored |
| `/api/now`: `queue.open` | 5 keys (has `working`) | 4 keys (no `working`) | same cause: no working room |
| `/api/inbox`: cards, groups.decide, count, gaveup | 14, 4, 4, 10 | 9, 1, 1, 8 | drift of the notice feed and rooms |
| `/settings` body | 2172 B (hand-over stub) | 27420 B before the certs, **2172 B after** | equal after GAP 9 |
| settings store, 20 keys | | | **identical except the two I changed:** `platform` telegram to none, `dispatch.mode` on to off |
| rigcore | `.rigcore-releases/59e19eb` (archive: «feat: critical notices ignore the mute and quiet hours; a daily rig…»), 76 `.py` | `.../provision`, 76 `.py` | **md5 table of all 76 files: empty diff.** The release label differs, the content does not |
| bridge | running | running, 0 restarts, **0 Traceback** in the boot log and in 40 s after the final `bridge.py`; `TELEGRAM_OFF=1`; hook listener on 8099 inside the container; 0 `may_resume` errors after GAP 10 | ok. Not the same as live in one respect: it released the room bindings (above) |
| canvas | healthy | `healthy`, `/health` 200, `/api/settings` 200, 0 conversations | ok |
| `rig-autodispatch --dry-run` pool line | `open 39, projects 7, audit 1, eligible 1, held 33, other 4` (live `last.json`, a real tick) | `39 open task(s) across 7 project(s) - 17 eligible, 1 held, 1 excluded by an uncleared room-outcome-audit mark, 20 excluded for other reasons` | open, projects, audit mark equal; eligible and held differ because live holds 33 for rooms that failed and are not in the scratch; the lane line named the same `review` lane |

I did not run `rig-autodispatch --dry-run` on live (the brief forbids touching 109); the live side is its own
`last.json`. With `dispatch.mode = off` the script printed `refusing: the switch is off. Nothing else was read.`, which
is correct and shows no pool; that is why the dry run needed `dry` for one run.

Not exercised: any timer, the stacks I left out for size and safety (`serverkit-mcp`, `conversation-mcp`,
`websearch-mcp`, `searxng`, `ntfy`, `playwright-mcp`, `snippet-mcp`, `code-server`, `homarr`), a call to a model, the
8100 TLS handshake from a browser, a Telegram message, a restore from restic, and the decryption of a stored secret.

## Cleanup

- `pct stop 197`, `pct destroy 197 --purge` at 02:34:04: `vm-197-disk-0` removed. `pct list` shows no 197, no
  `/etc/pve/lxc/197.conf`, no 197 in `jobs.cfg`; `lvs` shows no `vm-197-disk-0`; `pve/data` 71.69%.
- Secrets: no key file existed on the hypervisor; the comparison files in `/dev/shm` were deleted (checked: none left);
  the repo copy, the restored state and the logs lived inside the destroyed container. Local `.scratch/` helper
  scripts (git-ignored) hold no key.
- One slip, disclosed: a `docker logs ... | cut` line printed the first digits of an allowed chat id once into my
  tool output (the bridge logs the allowed chat list at start). It was not written to any file; every later log read
  masked digit runs.

## Changes in the repo

- `devtools-stacks/host-scripts/oh-provision`: `etc-openhands` loop, `review-panel` subdirectories, `provider_map.py`,
  `rig-notify` path from `MIRROR`, `state.json` kept, `--timers` and the owed-timer list.
- `devtools-stacks/oh-telegram/bridge.py`: the `may_resume` import (now byte-equal to live 109's).
- `bootstrap.sh`: mode `0755`, the `yaml`/`requests` check.
- `SETUP-NEW-RIG.md`, `SETUP-NEW-RIG.uk.md`: one new section each, 4a-4 / 4а-4, one contiguous hunk directly before
  `## 4b. Choosing model services` / `## 4б. Обрати сервіси моделей`. Nothing else touched.
- `docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md`: the 109 inventory rows and four manifests.
- `docs/TASKS/proposed/`: a corrections section in the backup task; two new tasks (units and scripts in no repo;
  `canvas-llm-profiles` and the unreachable gateway).
