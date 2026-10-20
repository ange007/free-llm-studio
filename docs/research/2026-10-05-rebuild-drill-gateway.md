# Rebuild drill: the gateway (LXC 104) from zero plus state

Date: 2026-10-05 (times are the hypervisor's clock, EEST). Owner approved the drill the same day. Live 104, 109 and
105 were only read; nothing on them was stopped, restarted or written. Keys were never printed: state moved as a tar
stream from `pct exec 104` to `pct exec 190` through the hypervisor's pipe, nothing was written to a file on the
hypervisor except short-lived non-secret comparison files (all deleted), and nothing went to a synced path.

## Verdict

**Yes.** The gateway can be rebuilt from a bare Debian 13 container, the repo, and only the declared changing state.
The result matched the live gateway on every check below. It could not be done by following `SETUP-NEW-RIG.md` as it
was: the doc had no gateway rebuild at all, and `install.sh` (the repo's installer) failed or did the wrong thing in
six places on a restore. All of them are fixed in this branch and re-proven on the scratch container before it was
destroyed. What is still needed before vzdump can be dropped for 104:

1. The restic manifest must carry what section "Gaps in the inventory" lists (done in the design doc and the task).
2. Three things on 104 are in no repo and no state list: `ollama-remote.socket`, the `litellm-snapshot` and
   `model-bench-refresh` units, and the `50-notify-on-failure.conf` drop-ins (made by patch scripts). A rebuilt
   gateway lacks them (it still answers; failure notices and the local-model forward are missing).
3. The drill is a hand-run restore from the live gateway, not from restic. Acceptance (8) of the task still has to be
   repeated once with restic as the source. The spend log was not restored (the declared dump excludes its rows).

## The scratch container

| | |
|---|---|
| id, name | 190, `drill-gateway` |
| template | `debian-13-standard_13.1-2` (104 is Debian 13) |
| size | 2 cores, 3072 MB, no swap, 10 GB rootfs on `local-lvm` (104: 4 cores, 6 GB, 80 GB), unprivileged, `onboot 0` |
| address | 192.168.1.196/24, static. Verified free first: ping unanswered, ARP entry `INCOMPLETE` (nobody answers). Not 104's address (`.162`), not DHCP-assigned to anything |
| backup | in no job (`jobs.cfg` has no 190; `vmid` lists of the jobs checked) |
| rooms | nothing pointed at it; the bridge and 109's configs untouched |

## Timeline (01:27 to 01:57)

| time | step |
|---|---|
| 01:27 | `pct create 190` and start; the repo (`git archive HEAD`, 145 MB) pushed in |
| 01:29 | `install.sh --unattended --with-db` exactly as `SETUP-CORE.md` says. 5 min later: `[!!] no config was produced` (GAP 1), and it had installed litellm **1.104.0** (GAP 2) |
| 01:34 | restored state (`/etc/litellm`, sign-in dirs) and re-ran with `LITELLM_VERSION=1.99.0` after adding that to the script. It then appended a **second master key**, re-planned and rewrote the restored `config.yaml` (GAPS 3 and 4); proxy start did not finish in 60 s |
| 01:40 | reset the container's gateway, rewrote `install.sh` (`--rebuild`, version pin, role password, master key regex), restored `/etc/litellm` first, ran `install.sh --rebuild` |
| 01:44 | local fixes applied (`litellm-local-fixes`: md5 of both files equal the ones its docstring records for 104) |
| 01:45 | other state restored; database dropped and recreated; plain dump streamed from 104 (`pg_dump --exclude-table-data=LiteLLM_SpendLogs`) into it, no errors |
| 01:46 | `systemctl enable --now litellm`: crash loop, `ImportError: Could not import handler from lead_gate` (GAP 5) |
| 01:52 | `install.sh` fixed to install the callback modules and the unit drop-ins; re-run; `/health/liveliness` 200 on the first poll after |
| 01:53 to 01:56 | verification (below) |
| 01:56:52 | `pct stop 190`, `pct destroy 190 --purge`: LV `vm-190-disk-0` removed |

## Time to rebuild

- **Wall clock of the drill, from `pct create` to the first healthy proxy: 25 minutes**, of which about 14 were my
  failed attempts and the fixes for them.
- **A clean run with the fixed script, estimated from the segments I timed:** container and repo 2 min; restore of
  `/etc/litellm` seconds; `install.sh --rebuild` about 4 to 5 min (apt, uv, litellm 1.99.0, Prisma, 189 tools and
  modules); local fixes seconds; dump load about 1 min (the dump excludes the spend log); proxy start to 200 under
  1 min. About **10 to 12 minutes**. Not re-run end to end after the last fix: the last full `--rebuild` run only
  re-installed on an already built container. Treat 12 minutes as the figure and 25 as what a first attempt costs.
- Compared with a vzdump restore of 7.2 GB, the rebuild is slower by minutes and needs the repo, the internet
  (apt, PyPI, astral.sh) and the state. It needs no 80 GB disk: 10 GB held it with 8.6 GB free.

## Gaps

Each: what was missing, and the fix. "Repo" = fixed in this branch.

1. **`SETUP-NEW-RIG.md` has no gateway rebuild.** It covers the devtools host (`bootstrap.sh`, `oh-provision`) and
   upgrades (`rig-update`); the gateway's install lives only in `SETUP-CORE.md`, which assumes a first install with
   a key in the environment. Fix (repo): new section 4a-3 in `SETUP-NEW-RIG.md` and `.uk.md`, seven ordered steps.
2. **`install.sh` installs the latest LiteLLM, not the version the state was written by.** The scratch got 1.104.0
   (189 migrations); 104 runs 1.99.0 (157). A dump from 1.99.0 on 1.104.0 is the migration-ledger trap
   `SETUP-NEW-RIG.md` warns about. Fix (repo): `LITELLM_VERSION=1.99.0 install.sh` pins it. Inventory: the version is
   in `uv-receipt.toml`, now a manifest path.
3. **`install.sh` does not recognise a master key without quotes.** The live `.env` has it unquoted; the regex
   wanted `LITELLM_MASTER_KEY="..."`, so on a restored `.env` it appended a second, new key, and the new one wins in
   `EnvironmentFile`: every client holding the old master key would have been refused. Fix (repo): regex accepts
   both forms.
4. **`install.sh` re-plans and overwrites the restored `config.yaml`** (`model-plan --apply --write`), re-fetches the
   catalogue and overwrites `providers-registry.json` from the repo, and asks every provider what it serves. On a
   restore that destroys the state it should be restoring. Fix (repo): `--rebuild` installs everything and stops
   before keys, catalogue and plan, and prints the remaining steps.
5. **The proxy's callbacks are not installed.** `install.sh` copied `strip_thinking.py` and a `rpm_gate.py` that
   does not exist; the restored `config.yaml` lists nine callbacks, and the proxy exited on the first
   (`lead_gate`) in a restart loop. These are code in the repo, not state; the inventory is right that they are not
   in the backup. Fix (repo): install every `devtools-stacks/litellm/*.py` into `/etc/litellm`.
6. **The unit drop-ins are not installed.** `90-timeout-stop.conf` and `92-memory-max.conf` sat in
   `/usr/local/bin` (the tools glob copies everything), never in `litellm.service.d`, so a rebuilt gateway had no
   memory cap (the one that turns a runaway Prisma engine into a restart). Also installed, not enabled, now:
   `cloudflare-watch`, `rig-health`, `last-chance-scrub`, `quota-replan`, `litellm-engine-watch`,
   `litellm-memory-watch` (+ its `/etc/default` file), `rig-notify@`. Fix (repo).
7. **The Postgres role and its password.** Candidate from the review; confirmed needed. `pg_dump` carries no role;
   with a restored `.env` and a freshly created role the password does not match, and a second `DATABASE_URL` was
   appended. Fix (repo): `install.sh` creates the role with the password already in `.env`'s `DATABASE_URL`, so the
   `.env` must be restored **before** the installer. No role dump needed.
8. **The two local LiteLLM patches are not part of the install.** Confirmed needed: without them the Prisma engine
   write raises (`_Prisma__engine`). `litellm-local-fixes` was already in the repo and installs into `/usr/local/bin`
   by the generic copy; it just must be run. In the doc (step 4). They apply to 1.99.0 and give the md5 the script
   records.
9. **`install.sh` copies junk into `/usr/local/bin`**: `README.md`, `*.json`, `*.conf`, `*.default` (the glob
   `devtools-stacks/litellm/*`). Harmless; not fixed here.
10. **The restore of the schema.** The dump is plain SQL with the schema and no ledger (the live database has no
    `_prisma_migrations`). The installer's migrated empty database must be dropped and recreated before the load, or
    the load collides with it. In the doc (step 6). On first start LiteLLM logged `Unable to connect to DB ...
    prisma package not found`, which is the same message the live gateway logs; the database is connected (22
    virtual keys, same as live).

### Gaps in the inventory (the list the backup design gave)

Needed or restored in the drill, and not in the original gateway inventory:

| item | needed? |
|---|---|
| LiteLLM version (`uv-receipt.toml`, 1.99.0) | yes, gap 2 |
| Postgres role `litellm` | yes, but recreated from `.env`; no dump needed |
| `/root/.config/litellm`, `/var/lib/litellm-signin` (Copilot, ChatGPT sign-in tokens) | restored; 4 lanes of `config.yaml` use `github_copilot` / `chatgpt`. Not exercised by a call (limits on calls), needed for those lanes to answer |
| `/etc/litellm/opencode-session`, `provider-request.pub` | restored; the first is a file with no extension that the manifest globs miss |
| `/var/lib/litellm`, `/var/lib/model-*`, `litellm-unpin`, `litellm-reload`, `provider-requests` | restored; learned refusals and notify state. Not needed for the proxy to answer |
| `/etc/litellm/*.py` | not state, repo code, now installed by `install.sh` |
| `/etc/rig.conf`, `/etc/default/*` | `/etc/rig.conf` not restored (not used by the checks); `litellm-memory-watch.default` comes from the repo |
| `ollama-remote.socket`, `litellm-snapshot`, `model-bench-refresh` units, `50-notify-on-failure.conf` drop-ins | on 104, in no repo and no state: **open** |

Everything is added to the gateway manifest in `docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md` and to
the task `rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest.md`, except the last row, which needs a
repo home first.

## Verification (after the fixes, at 01:52 to 01:56)

| check | result |
|---|---|
| proxy starts | yes; `litellm 1.99.0`, `MemoryMax` 4608M from the restored drop-in |
| `/health/liveliness` | 200 |
| `/health/readiness` | 200, `db: connected` |
| `/v1/models`, scratch vs live | **125 model groups each, `diff` empty** |
| virtual keys (`/key/list`) | 22 on both |
| callbacks | 9 listed in `config.yaml` loaded; the boot journal (216 lines): 0 `Traceback`, 0 `ImportError` |
| `model-plan --check` | **identical: 318 lines on each, `diff` empty**, after refreshing the scratch's state files from live in the same minute |
| completions | 1 real call: alias `bulk` (NVIDIA NIM, cost 0), 20 max tokens, 200, `Ready.`, 21 tokens. The second allowed call was not used |

The first `model-plan --check` diff (taken about twenty minutes after the restore) was not empty: 138 diff lines.
They were drift, not a defect: `peak 2790/day` vs `2812/day` in the capacity text, a score `0.66` vs `0.61` for
`openrouter/free`, one fourth fallback in one tier (`@cf/meta/llama-4-scout-17b-16e-instruct` vs
`@cf/google/gemma-4-26b-a4b-it`) and one block printed in another position. The live gateway's timers keep rewriting
`usage.json`, `probe.json` and `config.yaml`; after re-copying the state files the same command printed byte-identical
output. A rebuild therefore reproduces the plan **of the state it was given**; the lane chains match as of the
snapshot, and a snapshot older than the last replan reproduces an older plan.

Not tested: timers (deliberately not enabled on the scratch, so it could not send a notice or probe a provider), the
sign-in lanes, the local-model forward, the spend-log history, Telegram notices, and a restore from restic.

## Cleanup

- `pct stop 190`, `pct destroy 190 --purge` at 01:56:52: `vm-190-disk-0` removed, `pct list` and `lvs` show no 190,
  no 190 in `/etc/pve/lxc` or `jobs.cfg`.
- Space: `pve/data` read 71.77% before and 71.97% after. The 10 GB volume (about 1.5 GB written) was freed by
  `lvremove`; the net rise is other guests' growth in the same twenty-five minutes. `fstrim` is not needed for a
  removed thin volume, and was not run.
- Secrets: no key file existed on the hypervisor; the temporary comparison files (`/root/.drill-*`,
  `/root/.drill-repo.tar`) are deleted; the repo copy and logs lived inside the destroyed container. Local
  `.scratch/*.sh` helper scripts (git-ignored) contain no keys.

## Changes in the repo

- `install.sh`: `LITELLM_VERSION` pin, `--rebuild`, master key regex, role password reuse, all callback modules, the
  proxy's two drop-ins, more unit files installed (not enabled).
- `SETUP-NEW-RIG.md`, `SETUP-NEW-RIG.uk.md`: one new section each, "4a-3" (EN) and "4а-3" (UK), inserted as one
  contiguous hunk directly before the heading `## 4b. Choosing model services` / `## 4б. Обрати сервіси моделей`.
  Nothing else in either file was touched; the owner's uncommitted edits can be merged by taking that hunk.
- `docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md`: the gateway inventory row and the manifest example.
- `docs/TASKS/proposed/rig-host-2026-10-05-back-up-what-cannot-be-rebuilt-not-the-whole-guest.md`: a corrections section.
