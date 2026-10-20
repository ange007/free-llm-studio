# Triage 2026-10-13: host, apphost, setup, repo and docs tasks

Set: `docs/TASKS/proposed/rig-host*`, `rig-apphost*`, `rig-setup*`, `rig-repo*`, `rig-docs*` (47 files).
Method: repo HEAD fab04314 (archive: «file: docker address pools were already widened (10.200.0.0/16, /24)…») plus read-only checks on hypervisor, apphost, devtools and gateway on 2026-10-13.
Hours include tests, review and install. "unverified" means the premise could not be re-measured live, so the file stays.

Counts: done 6, obsolete 0, duplicate 0, merge 2, keep 39.

| file (date + slug) | verdict | P | h | evidence | target |
|---|---|---|---|---|---|
| apphost 09-22 foundation suite borrows kontrl | keep | P1 | 1 | apphost: `libs/@foundation/{app-kernel,app-widgets,base-state,theme-core}/vitest.config.ts` still hold `const kontrl = '/workspace/kontrl'` | |
| apphost 09-23 demo rebuilds on change only if measured | merge | - | - | `sk-follow-demos.timer` on apphost (sk-run `follow-demos`) is the base-branch follower; the open question (panel visibility) lives in the stale-demo task | apphost 09-28 merge leaves the demo stale |
| apphost 09-23 bridge and panel still read-only .rig/deploy | done | - | - | bridge.py:4924 matches `.freellm/`, `compose.demo.yaml`; the bridge no longer names `.rig/deploy`; review-server:5356 and :5874 keep it only in comments | |
| apphost 09-23 owner commits demo files pie-js/poster-gen | done | - | - | apphost: pie-js tree clean, `compose.demo.yaml` last touched in commit e977675, `.freellm` present, no `.rig`; poster-gen `git status` shows only PROJECT-MAP.md (the poster-gen demo `../src` mount fault was not re-tested) | |
| apphost 09-23 sk-run export serverkit template | keep | P2 | 3 | no `export` verb in sk-run; owner request, low urgency | |
| apphost 09-24 node20/node24 toolchains have no fonts | keep | P2 | 1 | `/usr/local/lib/sk-images/` holds only node22 and php83; repo `app-host-scripts/images/` same | |
| apphost 09-28 merge leaves the demo stale | keep | P1 | 5 | `sk-follow-demos` exists (sk-run:1064 reports a failed build), but no evidence of the panel row "fresh/stale/build failed" or the hygiene gate on compose.demo.yaml: unverified | |
| apphost 09-29 sk-run is 1500 lines of bash | keep | P2 | 10 | sk-run is now 2078 lines, sk-worktree 956: it grew; still one file | |
| apphost 10-11 package-lock change cannot run node verbs | keep | P1 | 5 | sk-run has `app_deps_guard node` (:1753, :1896) but no `SK_NODE_MODULES` overlay or node cache install | |
| docs 09-24 Telegram mandatory in setup and verify | keep | P2 | 3 | SETUP-NEW-RIG.md:44 still says `yes` required; oh-verify-infra:124 still reports unset token as `bad` | |
| host 09-14 kontrl npm ci arborist crash | keep | P2 | 1 | unverified: not re-run (touches the live dependency tree) | |
| host 09-14 sk-run install app runs npm ci in empty dir | done | - | - | sk-run:1874-1882 routes `install <app>` through the app's compose (`docker compose run --rm app npm ci`) | |
| host 09-15 deploy that installs same file reports success | keep | P1 | 3 | no same-content refusal found in deploy scripts: unverified | |
| host 09-21 preflight that proves the test server comes up | keep | P1 | 4 | dispatch preflight exists (rig-autodispatch, review-server) but no scheduled bring-up check found | |
| host 09-21 only tool that can start VM 105 runs on VM 105 | keep | P0 | 4 | hypervisor has `rig-vhost-nfs-unwedge` (manual `qm start` recovery) and the guards only notify; no automatic start of a stopped 105 proven | |
| host 09-21 twelve directories cannot hold a room | keep | P2 | 2 | apphost: auctia still not a git repo; classification table written, owner decisions and plan-paid lane cause unverified | |
| host 09-21 two safe first commits auctia and piaro-online | keep | P2 | 1 | apphost: neither auctia nor piaro-online has `.git`; owner approval pending | |
| host 09-22 canvas can start bound to an empty directory | keep | P0 | 1 | status in file: mitigations live (`rig-mega-mount-guard.timer` enabled, container Requires= the mount); the acceptance reboot test is still owner-gated | |
| host 09-22 local model shares a container with the proxy | done | - | - | hypervisor `pct list`: CT 110 `llm-local` running; file's own status says old runtime removed from CT 104 on 2026-09-23 | |
| host 09-22 worktree gc cannot see task is done | keep | P2 | 3 | sk-worktree has no `TASKS/done` lookup | |
| host 09-23 every gateway restart is a full outage | merge | - | - | gateway: litellm still listens directly on :4000 (no front); the front task states it absorbs Option A | host 10-04 front on the gateway port |
| host 09-23 pie-js workspace links into deleted room tree | keep | P2 | 1 | apphost: all 12 `node_modules/@pie-js` links now relative (`../../packages/..`); file says the third acceptance point was only half met: unverified | |
| host 09-23 rig-update reaches the hypervisor by hand | keep | P2 | 1 | rig-hv-pull MANIFEST (live and repo) holds only litellm-usage-push | |
| host 09-23 gateway carries Ubuntu GPU repositories | keep | P1 | 0.5 | gateway: `apt-get update` still errors `repo.radeon.com ... not signed`; amdgpu.list, amdgpu-proprietary.list, rocm.list present | |
| host 09-23 hypervisor guard lives in installer string | keep | P2 | 2 | rig-hv-pull MANIFEST has no guard or rig-host-memory entry | |
| host 09-24 rollback from PyPI drops local litellm fixes | keep | P2 | 2 | rig-update:1959 only warns after rollback; no post-install inside rollback | |
| host 09-27 rooms run tests on a soft NFS mount that stalls | keep | P0 | 6 | devtools mounts are still `soft,timeo=150`; hypervisor dmesg 33 `not responding` lines, last 2026-10-11 20:15; VM 105 already 4 cores | |
| host 09-27 guest disk pool thin-provisioned past free space | keep | P1 | 3 | hypervisor: `pve/data` 337.86g thin pool, 69.71% used, guests plus a 150g `backup` LV inside it; overcommit unchanged in kind | |
| host 09-29 eight scripts hand-roll UTC Z parse | keep | P2 | 2 | `replace("Z"` still in 10+ files; no `rig_time.py` | |
| host 09-29 five scripts read the panel token by hand | keep | P2 | 2 | rig-stale-holds:109 reads the token path itself; no panelauth import in the three scripts | |
| host 09-29 same notify wrapper retyped in four timers | keep | P2 | 2 | no `rig_notify_client.py` in host-scripts | |
| host 09-29 shared python modules install to three places | keep | P2 | 2 | devtools: modules in `/usr/local/lib/free-llm/` with rigconf elsewhere: unverified | |
| host 09-30 backups failed for two days | keep | P1 | 3 | file status: items 1-2 verified, panel strip (3) and off-host copy (4) open; `rig-backup-offsite-watch` unit exists in repo but not seen in hypervisor timers | |
| host 10-03 failed unit on devtools tells nobody | keep | P1 | 3 | s1 done (devtools `rig-onfailure.conf` drop-ins); s2 open: `rig-mirror-drift.service` has been failed since 2026-10-12 09:20 UTC | |
| host 10-03 backups share the thin pool | keep | P1 | 3 | hypervisor: `backup` LV is a thin volume in `pve/data` (150g, 35% used) | |
| host 10-04 front on the gateway port | keep | P1 | 8 | gateway: `ss` shows litellm on 0.0.0.0:4000, no haproxy/nginx | |
| host 10-04 shared-checkout watch blames wrong room | keep | P1 | 2 | unverified: watch script not re-measured | |
| host 10-05 back up what cannot be rebuilt | done | - | - | commits 8f3320bd (archive: «feat: state backup - restic per host, manifests per component, a…»), ef380ff8 (archive: «fix: state backup pre-install review - off-site copy reaches the…»), d4243b30 (archive: «fix: rig-backup verify walked a single-file path as a directory and…»), 9a80083f (archive: «fix: secret files are narrow, and the devtools units and scripts that…»); `devtools-stacks/rig-backup.d/*.toml` and `rig-backup` installed on hypervisor, devtools, apphost; hypervisor.toml in `/etc/rig-backup.d` | |
| host 10-05 canvas-llm-profiles waits minutes for gateway | keep | P2 | 1 | canvas call has 90 s timeout, no skip-existing-profile or short gateway probe seen: unverified | |
| host 10-05 six audits become one record and one report | keep | P2 | 14 | no `rig-report`; six audit scripts remain | |
| host 10-11 docker out of address pools at 31 networks | done | - | - | apphost `/etc/docker/daemon.json` has `default-address-pools 10.200.0.0/16 size 24`; 22 networks now; commit fab04314 (archive: «file: docker address pools were already widened (10.200.0.0/16, /24)…») filed research doc | |
| host 10-11 VM 105 reset itself and left no trace | keep | P1 | 3 | hypervisor: `serial0: socket` set but no serial log file; apphost journal is persistent (previous boot readable) but no pstore evidence | |
| repo 09-27 test hygiene finds nothing on Windows checkout | keep | P2 | 2 | unverified: local pytest forbidden by the no-local-tests rule | |
| repo 09-27 three projects no .gitattributes | keep | P2 | 1 | apphost: pie-js, poster-gen, free-llm-core have no `.gitattributes` | |
| repo 09-29 rig-ops defines same shell wrapper eight times | keep | P2 | 1.5 | `rig/mcp/rig_ops.py` still has local `def sh(` at lines 332, 357, 374, 384, 394, 497, 688 | |
| repo 09-29 task backlog severity field drifted | keep | P2 | 1.5 | proposed/ now: critical 6, high 4, low 3, normal 4, info 1 (18 off-schema) of 267 | |
| setup 10-05 scripts hard-code guest ids and addresses | keep | P1 | 4 | `GATEWAY_CT = "104"` in rig-backup-notify:50, rig-storage-guard:57, rig-health-daily:32; `pct exec 104` in rig-notify-unit-failed:20; 104/109 literals in rig-inventory | |

## Top keeps

1. **host 09-27 soft NFS stalls (P0, 6 h):** 33 `not responding` events on serv1, most recent 2026-10-11; rooms' tests still run over a soft mount.
2. **host 09-21 only tool that can start VM 105 (P0, 4 h):** VM 105 reset on 10-11; recovery still needs a person (`rig-vhost-nfs-unwedge` is manual).
3. **host 09-22 canvas bound to an empty directory (P0, 1 h):** mitigations are live; only the owner-gated reboot proof is missing, so cheap to close.
4. **host 10-11 VM 105 reset left no trace (P1, 3 h):** no serial log or pstore, so the next reset is again unexplained.
5. **host 10-04 front on the gateway port (P1, 8 h):** every litellm restart is an outage (the restart-outage task merges into it).
6. **host 10-03 backups share the thin pool and 09-27 pool overcommit (P1, 3 h each):** the backup LV still lives in `pve/data`.
7. **host 09-23 gateway GPU repositories (P1, 0.5 h):** `apt-get update` fails on the gateway today, trivial fix.
8. **setup 10-05 hard-coded guest ids (P1, 4 h):** blocks a clean second-rig install; violates the universal-logic policy.
9. **apphost 10-11 package-lock change cannot run node verbs (P1, 5 h):** a branch that changes the lock cannot be tested from a room.
10. **host 10-03 failed unit on devtools (P1, 3 h):** `rig-mirror-drift` has been red for a day; s2 (exit codes) is exactly this.
