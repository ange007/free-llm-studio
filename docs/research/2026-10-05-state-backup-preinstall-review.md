# Pre-install review: the state backup (`rig-backup`)

Date: 2026-10-05. This is an independent final review of branch `state-backup` at `1498b24` (archive: «feat: state backup - restic per host, manifests per component, a…»), read as
`git diff origin/main...1498b24`. The design, the design review, both rebuild drills and the task's
implementation section were also read.

Every host was read-only. Nothing was installed, started or changed. No test was run. Live facts come from
direct ssh to serv1 (192.168.1.152), from `pct exec` into 104 and 109, and from direct ssh to VM 105
(192.168.1.247). No key value was printed.

## Verdict: GO-with-fixes

The core is sound:

- The tool names no host.
- There is one repository per host behind `rest-server --private-repos --append-only --htpasswd-file`. The
  tests prove, against a real rest-server, that one host's login cannot list another host's snapshots and that
  a guest cannot `forget`.
- Secrets go through files and stdin only.
- Postgres is dumped and sqlite is read through the backup API.
- The manifests match both drills.

Three parts are not ready.

1. **There is no off-site copy.** The off-site folder lands in a directory that no MEGA sync uploads (see M1).
   Today the copy would only be a second copy on the same thin pool, and `rig-backup check` would report it
   "whole".
2. **The hypervisor installer fails partway.** `pvesh create /cluster/backup` has no `--type` option (see M2).
3. **The final drop-vzdump step is NO-GO as written.** It deletes `home-nightly`, and its own instructions
   then delete the HA and runtipi archives (see M3).

Install order after the fixes:

1. Guests (104, 109, 105) and the hypervisor, with M2, M4 and M5 fixed.
2. `rig-backup-store.timer`, only once M1 and M6 are fixed.
3. The drop script, only after M3 and M7.

## Live facts this review rests on (2026-10-05)

| Fact | Read |
|---|---|
| serv1 is PVE 9.1.2 (trixie). 104, 109 and 105 are Debian 13. All four have Python 3.13.5 and apt `restic` 0.18.0 | `pveversion`, `/etc/os-release`, `apt-cache policy` |
| restic 0.18 writes the snapshot `summary` that the prune guard reads | (0.17+ feature; older restic would make the guard refuse every prune) |
| `/mnt/pve/mega-domains` is NFSv3 from `192.168.1.247:/opt/data/cloud/mega/Domains`, mounted **soft** (`timeo=150,retrans=3`) | `findmnt` |
| **105's MEGA syncs are per project**: components, vicus, kontrl (Disabled, "Mismatch on sync root FSID"), free-llm, .shadow-git, libs, auctia, piaro-online. **`Domains/` itself is not a sync.** The remote has a `.megaignore.bak-before-root-sync` | `mega-sync`, `mega-ls /Domains` |
| `Domains/` has no `.megaignore` and no `.debris`; the project folders do have one | `ls -a` |
| MEGA quota: 22.98 GB of 50 GB used (46 %). Rubbish bin 5.1 GB, file versions 1.4 GB. The 97 % figure from 2026-09-23 is stale | `mega-df -h` |
| 105's `/` is 84 % full, 8.3 GB free | `df -h` |
| pve storage `backup` is 36.6 % full. `local-lvm` (pve/data) is 73 %. It reached 100 % on 2026-10-03 (`rig-guest-trim` header) | `pvesm status` |
| Jobs: `rig-nightly` covers 110,104,109,105 at 03:30 with `exclude-path ['/var/lib/containerd']` (a JSON list) and keep-last=1. `home-nightly` covers 100,101 at 04:30 with keep-last=1 | `pvesh get /cluster/backup` |
| `pvesh create /cluster/backup` accepts `--id`, `--node`, `--exclude-path <array>`, `--schedule`, ... and **no `--type`** | `pvesh usage ... -v` |
| `rig-guest-trim.timer` runs at 02:30 daily. Nothing listens on 8765 | `systemctl list-timers`, `ss -ltnp` |
| Drift gates all match live: `rig-notify` is 5795525d on serv1, 104 and 109 and 57a28323 on 105; `rig-backup-stale-check.service` is 414f09cf. Nothing named `rig-backup` or `/etc/rig-backup*` exists yet | `md5sum`, `ls` |
| The canvas API `127.0.0.1:8000/api/conversations/search?limit=100` answers on 109 without auth: 200, 8.4 MB, `items` + `next_page_id`. Statuses on page 1: 62 finished, 22 error, 12 paused, 3 running, 1 idle. `conversations/` is 745 MB | `curl` in 109 |
| All of 109's declared sqlite files, `keys.md`, `.bridge-hook-token` (0644) and `id_sk` exist | `ls -la` |
| **`/usr/local/bin/litellm-local-fixes` does not exist on the live 104**. On a rebuilt gateway, `install.sh` puts it there (gateway drill item 8) | `ls`, `find` |

## Must fix

| # | Where | Problem | Fix |
|---|---|---|---|
| M1 | `rig/state-backup/hypervisor.part.py:41` (`OFFSITE`), and the same line in `rig/state-backup-hypervisor.py` | `/mnt/pve/mega-domains/.rig-backup-offsite` is `/opt/data/cloud/mega/Domains/.rig-backup-offsite` on 105. No MEGA sync covers `Domains/`, so nothing reaches MEGA. The copy sits on 105's disk, inside the same pve/data pool it is meant to survive. `cmd_check` (`rig-backup:958-962`) runs `restic check` on that local folder, so the monthly check would say the off-site copy is whole. Putting the folder inside a project sync instead would be wrong too: those folders are two-way synced to the PC and every other machine. | Give it its own sync pair on 105, for example `mega-sync /opt/data/cloud/mega/Domains/.rig-backup-offsite /rig-backup-offsite`. Nothing syncs `Domains/` itself, so a nested sync is allowed. Add a proof that it uploaded: a check **on 105** (`mega-sync` state for that path is Synced with no error, and `mega-ls` lists the newest `snapshots/` file). It should raise a critical notice when this fails. Until then, call this "a second copy on 105", not off-site. |
| M2 | `rig/state-backup/hypervisor.part.py:201`; `rig/state-backup-drop-nightly-vzdump.py:74-87` | `pvesh create /cluster/backup` has no `--type` option. `weekly_do` passes `--type vzdump`, so the install exits at the `rig-weekly` step. By then rest-server, the repository and the files are already in place, but there is no weekly job, no `bash_events` exclude and no timers. `job_to_argv` copies `type` (and `id`) from `pvesh get`, so the drop script's `--rollback` fails the same way and the dropped jobs cannot be recreated. The tests mock `pvesh`, so they cannot see this. | Remove `--type vzdump` from `weekly_do`. Skip `type` in `job_to_argv` as well as `next-run`. Prove both commands with one real `pvesh create` and `pvesh delete` of a disabled scratch job on serv1. |
| M3 | `rig/state-backup-drop-nightly-vzdump.py:35` (`DROP`), `:4`, `:15-21` | It deletes `home-nightly`, which is the only job for HA (100) and runtipi (101). The task says these "keep their own plan" (`...back-up-what-cannot-be-rebuilt...md:52`). Its printed after-steps go further: `rm ... vzdump-qemu-100-* vzdump-lxc-101-*` deletes their last archives. | Use `DROP = ["rig-nightly"]`. Remove 100 and 101 from the docstring and from the `rm` line. Fix the test at `tests/test_state_backup_installers.py:207`. **The script must keep `home-nightly`.** Retiring it needs its own task and plan. |
| M4 | `devtools-stacks/host-scripts/rig-rest-server.service:10` | Nothing limits how much the repository host accepts. Any enrolled login can append until `/mnt/backup` (150 G thin LV, 89 GB free) fills pve/data. That needs a compromised guest or one bad manifest edit, such as dropping the `bash_events` exclude (14 GB). pve/data reached 100 % on 2026-10-03, and the guests took write errors. | Add `--max-size` (for example 10 GiB: today's total is about 0.45 GB stored) and `RequiresMountsFor=/mnt/backup`. Also stop `DIRS` (`hypervisor.part.py:46`) from creating `/mnt/backup/restic` before `repo_do` has checked `ismount`. |
| M5 | `rig/state-backup/common.py:200-221` (`rollback`) | Rollback deletes the unit files first and only then runs the step undos (`systemctl disable --now ... rig-rest-server`). `disable` fails on a unit whose file is gone and `--now` does not stop it. rest-server and the timers stay loaded and running as "not-found" units, with dangling `.wants` links. | Run the step undos (reversed) **before** the file loop, then `daemon-reload`. Add a test that the order is undo steps, then files. |
| M6 | `devtools-stacks/host-scripts/rig-backup:976-1023` (`cmd_offsite`, `mirror_repo`) | `mirror_repo` deletes every destination file the source does not list. If the source repository is missing or empty, `os.walk` yields nothing and the **whole off-site copy is deleted**. That happens if `/mnt/backup` is not mounted, the LV is lost, or the directory was recreated empty, and that is the very disaster the copy exists for. `repo_dirs` takes repository names from the key directory on the root filesystem, not from the store, so this path is live. | Refuse to mirror, with a critical notice, when `src/config` is missing or `src/snapshots` is empty. Refuse when the source has fewer than half as many `snapshots/` files as the destination. Only then run the removal phase. Also delete leftover `*.part` files on failure. |
| M7 | `rig/state-backup-drop-nightly-vzdump.py:108-121` (preconditions) | Its gates are a fresh `last-verify.json` per host and the existence of `rig-weekly`. It does not check four things. First, that `rig-weekly` has ever produced an archive for 104, 109 and 105. Second, that every repository has the owner's passphrase slot: `cmd_check` writes no record to read. Third, that the off-site copy reached MEGA (M1). Fourth, that 110 has any backup at all once `rig-nightly` is gone. No ollama manifest ships, although the task's acceptance item (2) lists one and the design review keeps 110's identity key and `ollama list` as not rebuildable. | Make `rig-backup check` write `last-check.json` (with `owner_slots_ok` and `offsite_ok`) and require it to be under 35 days old and ok. Require a `rig-weekly` archive under 8 days old for each of 104, 109 and 105. Then either ship an `ollama` manifest for 110 or have the owner record in the task that 110 goes with no backup. |

## Should fix (not blocking the guest and hypervisor install)

- **The prune guard is noisy on canvas.** `guard_group` (`rig-backup:813-836`) compares the newest snapshot
  with the largest one kept. `canvas` is about 55 MB of live rooms, and the room count swings by more than half
  from day to day. When that happens, the whole devtools repository is refused prune with a critical notice,
  which ignores the mute and quiet hours, at 05:30. One `accept` is also not enough. After it, keep-daily 2 still
  holds yesterday's large snapshot, so the next night is refused again. This trains the owner to accept blindly.
  Fix: move the `[path.live]` conversations into their own component, for example `canvas-rooms`, and exempt
  that tag from the size test on the store host (`guard_skip_tags`). This has a second benefit: a canvas outage
  would then no longer stop `secrets.json` and its key from being backed up (today the whole `canvas` component
  fails).
- **A missing sqlite file crashes the whole run.** `stage_dump` (`rig-backup:493`) calls `sqlite3.connect` outside
  its `try`. A missing or unreadable file raises `sqlite3.OperationalError`, and `cmd_run` (`:728-731`) catches
  only `Refusal` and `OSError`. The whole run then dies with a traceback: no later component runs, there is no
  `last-run.json` and no notice. The store host's 36 h stale check is the only backstop, and a host that never
  made a snapshot has nothing to go stale. Catch `Exception` per component and record it as a failure.
- **A failed `before` step leaves the gateway stopped.** In `cmd_restore` (`rig-backup:1181-1185`), `stop` has
  already run when a failed `before` returns, and `start` never runs. On the live 104 `litellm-local-fixes` is
  absent, so `restore gateway --in-place --yes` there today stops litellm and leaves it stopped. Check that every
  `before` and `start` program exists before `stop`, and run `start` on a failed `before`.
- **The gateway `check` does not follow the drill.** `gateway.toml:116` checks readiness only. The drill required
  `/health/liveliness` plus a `/v1/models` count.
- **The stale check is relaxed too early.** `rig-backup-stale-check.service:11` (192 h, without 110) is installed
  together with the weekly job, while `rig-nightly` still runs nightly. That loosens the existing alarm from the
  day of install and stops checking 110 while 110 is still in a job. Move this change into the drop step.
- **`cmd_receive` does not check the configured synced roots.** At `rig-backup:1116` it calls `refuse_synced` with
  `synced_roots=[]`. It writes the key before `cmd_run` would ever refuse, so a misconfigured `password_file`
  under 105's MEGA root is written there first. Pass `load_config()`'s roots, including `rig.conf`.
- **rest-server has no TLS.** It speaks HTTP basic auth on `:8765` to the whole LAN, including room containers
  NATed through 109. A sniffed login gives ciphertext and append only, never a key, but with M4 unfixed append
  means filling the pool. The homelab CA exists. Add `--tls --tls-cert --tls-key` and use `https` in `rest_url`
  with the CA in the guests' trust store.

## Answers to the six questions

**1. Secrets.**
- No secret reaches argv:
  - restic gets `RESTIC_PASSWORD_FILE`, and the rest login goes through the env of the child process (root-only
    `/proc/<pid>/environ`).
  - `enroll` sends the bundle on stdin (over `pct exec` or ssh).
  - Postgres dumps use peer auth or `docker exec` with no password.
- The units hold no `Environment=`.
- The modes are right:
  - `/etc/rig-backup` and `/etc/rig-backup/repos` are 0700.
  - Keys, the `rest-auth` file, `htpasswd` and `config.toml` are 0600.
  - Staging and state are 0700/0600, and the units set `UMask=0077`.
  - Secret-class files are re-moded to 0600 on restore.
- Error text is the last line of restic or pg stderr. Neither prints a password, and the repository URL carries
  no credentials.
- The diff contains no secret-shaped string.
- **The owner's passphrase is never generated, stored or seen.** The installer only prints a `restic key add
  --user owner` loop, and restic asks at its own prompt.
- The synced-folder refusal does work on 105, through the configured root `synced_roots =
  ["/opt/data/cloud/mega"]` (apphost config). The marker walk alone would not: `Domains/` and
  `/opt/data/cloud/mega` have no marker, only the project folders do.
- Remaining exposure: the owner's passphrase slot is scrypt-wrapped in `keys/`, so it would be offline-guessable
  from MEGA. The passphrase must be strong.

**2. Network exposure.**
- The auth is real: htpasswd `{SHA}` over 256-bit random passwords.
- There is no TLS, and the server listens on all interfaces on the home LAN (should-fix).
- `--private-repos` and `--append-only` are real and tested with a real rest-server.
- A compromised guest still cannot read another host's repository and cannot delete its own history over the
  API. It **can** defeat the prune guard, though. The size the guard compares comes from the snapshot `summary`,
  which the client writes, so a guest with its own key can forge it. Even without forging, two nightly snapshots
  at 51 % of the size each pass the guard and push the good ones out under `--keep-daily 2` within two days.
  Accepted below.

**3. Correctness.**
- The manifests match both drills: the gateway's version record, sign-ins, `opencode-session`, roles, restore
  order, and the devtools TLS key, keys, sqlite dumps, units and scripts, compose files, and the `secrets.json`
  pairing. The one exception is the gateway `check`.
- Live selection fails the component when the canvas does not answer. That is loud and correct, but it also
  costs that night's `secrets.json` (should-fix: split).
- The guard does compare with the largest snapshot kept (`rig-backup:827`).
- For "1 to 2 snapshots", `--keep-daily 2` with `--group-by host,tags` is the right flag. It keeps the newest
  snapshot of each of the last two days that have one. Failed nights do not count down the history, and manual
  runs do not push out a nightly.
- Postgres patterns are quoted (`_pg_pattern`) and passed as one argv element without a shell. `pg_dumpall
  --globals-only` gives the roles, staged as secret class.
- sqlite uses `Connection.backup` from a read-only URI.

**4. Install safety.**
- The installers are idempotent: each step has a `done()` test, files are md5-gated, and drift writes nothing.
- The drift gates were checked against the live md5s above, and all of them match.
- Rollback is incomplete (M5), and the hypervisor install aborts at M2.
- Installing touches no running service of a room or the gateway. The guests only gain new files, apt
  `restic` and timers. The hypervisor gains rest-server on a free port, and its one change to a live object is
  `pvesh set` on `rig-nightly`.
- **Replacing 105's `rig-notify` is safe for its callers.** The only caller there is `mega-revert-watch`. The
  command-line interface is unchanged. The settings path moves from `/var/lib/rig-notify/panel-settings.json` to
  `/var/lib/rig/settings.json`, and neither exists on 105 today, so the defaults stay the same. What changes:
  critical notices now ignore the mute and quiet hours (one per incident per hour), and `quiet_mute_all` is gone.
- **The `bash_events` exclude is safe.** `pvesh set` resends the existing list plus the new path, so
  `/var/lib/containerd` stays (the value is a JSON list, as the code assumes). The exclude does not apply to
  VMs and does not match on 104 or 110. A 109 restored from such an archive has no `bash_events` directory, so
  rooms continue without their event logs, as the owner chose.

**5. The drop-vzdump step.** NO-GO as written:
- It must keep `home-nightly` (M3).
- Its rollback cannot work (M2).
- Its preconditions miss the weekly archive, the owner's passphrase slot, the off-site upload and 110 (M7).

The `--i-have-seen-the-restore-check-pass` flag and the saved job definitions are good.

**6. MEGA free space.** Today the account is at 46 %, not 97 %. Behaviour when space is short:
- **105's disk full (local).** `shutil.copyfile` raises, and each repository gets its own critical notice. The
  copy stays usable, because snapshots are written last and removals only follow a full pass. A `.part` file is
  left behind (M6).
- **MEGA account full or upload stalled.** This is invisible: the local write succeeds, `offsite` and `check`
  report success, and nothing reaches MEGA. Worse, an over-quota MEGA account stops uploads for **every** sync,
  including the project syncs that carry the task hand-off. The check on 105 asked for in M1 must also read
  `mega-df` and refuse to grow the copy when free space is under 2× the repository size.

## Risks accepted (by the owner's decisions, or reasonable for a home lab)

- **Retention is short.** Two daily snapshots (owner, 2026-10-05): a bad change noticed on day 3 is gone from
  restic. `/etc/litellm/.git` and `litellm-config-backup` still cover the gateway's files.
- **A compromised guest can rotate out its own history.** It can do this within about two days, by forged
  summaries or by snapshots just over half the size. It still cannot read another host's repository or delete
  over the API. Real protection would need longer count-free retention (`--keep-within`), which the owner
  declined.
- **A leaked host key is a permanent key to that host's repository.** Revocation means a new repository.
  Per-host repositories limit the damage to one host.
- **The verify's row counts can fail on fast-growing tables.** The 5 % / 10-row slack applies against the live
  database, up to 24 h after the dump.
- **The monthly verify still never starts a restored gateway.** The drills, repeated after upgrades, cover that.
- **No TLS on the LAN**, while the should-fix above is open.
