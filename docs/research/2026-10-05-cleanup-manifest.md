# Clean-up manifest, 2026-10-05

Owner-approved destructive clean-up on LXC 109 (bash_events, rooms, Telegram topics). Done by an agent on 2026-10-05 between 14:30 and 15:25 UTC.
No token, key or chat id is written here; topics are masked (`t..NNN#hash`, last three digits and a short hash).

Full, unmasked records stay on 109, root-only (0600, inside the state backup's `rig-archive` component):

- `/var/lib/rig-archive/cleanup-20261005/rooms-cleanup-manifest.jsonl` - every step of every room (status before, salvage, archive, delete answer, worktree result)
- `/var/lib/rig-archive/cleanup-20261005/topic-delete-manifest.jsonl` - every topic (masked) with its result
- `/var/lib/rig-archive/cleanup-20261005/rooms_cleanup.py`, `topics_delete.py`, `.plan-rooms.json` - the scripts and the room plan that were run
- `/var/lib/rig-archive/bash-events-removed-20261005-pass1.txt.gz`, `...-pass2.txt.gz` - one `<size> <name>` line per bash_events file removed

## Summary

| action | count |
|---|---|
| bash_events files removed | 1,146,888 (pass 1: 1,139,906, pass 2 after the rooms: 6,982) |
| bash_events files kept for live rooms (pass 1) | 4,924 |
| rooms deleted | 62 of 64 planned (2 refused by the canvas, see "Skipped") |
| rooms salvaged (a commit made) | 3 (`salvage/50ab0d53`, `salvage/3420c6ab`, `salvage/566f9185`) |
| rooms archived to tar.zst | 9 (the owner's list) |
| worktrees removed with `git worktree remove` | 10 |
| worktree directories left for `rig-worktree-gc` (standalone `.git`, not a registered worktree) | 42 (its 16:01 pass tars each to `/root/salvage-gc-*.tgz` and removes it) |
| Telegram topics deleted | 53 |
| Telegram topics already gone ("topic not found") | 28 (their registry entries were removed too) |
| Telegram topics skipped | 46 (all: the kept topic of a registry entry) |
| registry alias entries removed | 38 |

## 1. bash_events

- Old = file name timestamp older than 5 days (`canvas.bash_events_keep_days`, default 5). Live room = status running, idle, paused, stuck or waiting_for_confirmation, read from the canvas API; a command whose file names a live room's id and the outputs of that command stay.
- Pass 1 (14:59 UTC): 1,144,830 old files found, 4,924 kept for 16 live rooms, **1,139,906 removed (4,195 MB of file content, 8.15 GB of disk)**. The brief said about 1.04 M files; 1.14 M is the count a day later, same order.
- Pass 2 (15:18 UTC, after the rooms were gone): 6,982 old files, none kept, 6,982 removed (18.6 MB). Nine rooms were live.
- Files in the directory: 1,838,376 before, 694,267 after (all newer than five days).
- The prune is now part of the hourly `rig-worktree-gc --apply` pass (once a day, stamp `/var/lib/rig/bash-events-prune.stamp`); no new timer. `--bash-events-only [--apply] [--manifest F]` runs it by hand.

## 2. Disk of 109 (`/`, 69 GB)

| moment | used | free | |
|---|---|---|---|
| start of the work (14:34, a test slot present) | 47,674,281,984 B | 22.5 GB | 68% |
| just before the bash_events prune | 46,998,646,784 B | 23.2 GB | 67% |
| after the bash_events prune | 38,849,335,296 B | 31.3 GB | 56% |
| after rooms, topics, second pass (15:25) | 38,778,785,792 B | 31.4 GB | 56% |

The 42 worktree directories left for `rig-worktree-gc` (mostly `node_modules`) are not yet counted as freed.

## 3. Rooms deleted

Classes: (a) duplicate = finished, and a newer room of the same task shares its branch; (b) dead = error, same test; (c) finished and merged (goal `merge_ok`, panel `merged`, or the branch merged into the default branch); (d) empty = at most 10 events, quiet for 12 h; (e) stale paused = paused over 12 h, a newer room shares its branch. (f) live or needed = running, idle, stuck, waiting_for_confirmation, or the newest room of its branch: 63 rooms, never touched. Every room's status was read again just before its salvage and again just before its delete.

Deleted through the panel's room `delete` action (which calls the canvas delete and revokes the room key and profile). Conversations are gone from the canvas (HTTP 404) and their directories from `conversations/`. The bridge dropped the bindings and supervision entries by itself within three minutes (it reads the 404): nothing in `state.json` `bindings` or `rooms` points at a deleted conversation. Branches were not touched.

"Salvage: nothing" means `git status` showed only a dependency tree (`node_modules`), `.env*` files or runtime `storage/`, which are not committed (secrets and generated files); they went with the worktree. Two cookie files in 50ab0d53 were left out of the commit for the same reason.

| cid8 | task | class | salvaged / archived | worktree |
|---|---|---|---|---|
| afc2c36c | kontrl-tariff-34-benefits-not-editable (no task record) | (a) duplicate | archived `/var/lib/rig-archive/rooms-2026-10-05/afc2c36c.tar.zst` (30 entries) | dir left for gc |
| e1b893a8 | kontrl-tariff-34-benefits-not-editable (no task record) | (a) duplicate | archived `.../e1b893a8.tar.zst` (90 entries) | dir left for gc |
| 3e0b594c | kontrl-tariff-34-benefits-not-editable | (a) duplicate | archived `.../3e0b594c.tar.zst` (1,969 entries) | dir left for gc |
| 0c6429f5 | pie-js-15-a-placed-object-is-a-dead-end | (a) duplicate | archived `.../0c6429f5.tar.zst` (1,388 entries) | dir left for gc |
| 61d5eee1 | pie-js-18-switching-tool-abandons-unapplied-points | (a) duplicate | archived `.../61d5eee1.tar.zst` (1,126 entries) | dir left for gc |
| decbf9ea | vicus-prod-47-no-checkout | (a) duplicate | archived `.../decbf9ea.tar.zst` (1,337 entries) | dir left for gc |
| 000fce89 | vicus-prod-47-s1-manual-checkout-carries-hours | (a) duplicate | archived `.../000fce89.tar.zst` (492 entries) | none |
| a600d2e7 | vicus-prod-47-s1-manual-checkout-carries-hours | (a) duplicate | archived `.../a600d2e7.tar.zst` (390 entries) | none |
| 08fe20c5 | vicus-prod-47-s2-page-says-what-happens-next | (a) duplicate | archived `.../08fe20c5.tar.zst` (225 entries) | none |
| dff94626 | foundation-i18n-15-locales-in-the-boot-bundle | (a) duplicate | none | dir left for gc |
| ada09bb7, bae59ec2 | foundation-test-12-theme-core-runs-only-beside-kontrl | (a) duplicate | none | dir left for gc |
| 53e766fa | foundation-test-13-app-kernel-startup-crash | (a) duplicate | none | dir left for gc |
| 79ddb4f4 | foundation-test-14-app-widgets-missing-vitest-and-vite | (a) duplicate | none | dir left for gc |
| 0cd140f3 | pf-03-auth-billing-tariff-have-almost-no-tests | (a) duplicate | none | none |
| d7f3fbf3 | pie-js-12-a-template-is-not-a-document | (a) duplicate | none | dir left for gc |
| 73840630 | pie-js-12-s5-loader-double-decode | (a) duplicate | none | dir left for gc |
| 0877cd56, 4e2992e4, cd00950a | pie-js-13-svg-is-an-envelope-not-vectors | (a) duplicate | none | dir left for gc |
| 4e0d1e92 | pie-js-13-svg-is-an-envelope-not-vectors | (a) duplicate | none | none |
| c6f187d3 | pie-js-20-the-refactor-task-describes-a-codebase-that-no-longer-exists | (a) duplicate | none | dir left for gc |
| 6f0a390a | pie-js-24-s15-add-image-object | (a) duplicate | none | dir left for gc |
| 030c6e08 | poster-gen-01-warnings-in-the-png | (a) duplicate | none | dir left for gc |
| 51a2492b | poster-gen-01-warnings-in-the-png | (a) duplicate | none | none |
| d096a1a4 | vicus-prod-47-no-checkout | (a) duplicate | none | dir left for gc |
| 5d79d52d, c262813d | vicus-prod-47-no-checkout | (a) duplicate | none | none |
| 15b65f2a | foundation-i18n-15-locales-in-the-boot-bundle | (b) dead | none | removed |
| 1b878ff1, 5d8b1759 | foundation-i18n-15-locales-in-the-boot-bundle | (b) dead | nothing (only node_modules) | dir left for gc |
| 70993e8b | pf-03-auth-billing-tariff-have-almost-no-tests | (b) dead | none (tree was clean) | none |
| 819c0fc8 | pie-js-04-pie-path-event | (b) dead | none | removed |
| 5ea30d19 | pie-js-12-s1-history-serialize | (b) dead | none | removed |
| 0c594f64 | pie-js-12-s2-document-is-template | (b) dead | none | removed |
| bef6cfec | pie-js-12-s5-loader-double-decode | (b) dead | nothing (only node_modules) | dir left for gc |
| 566f9185 | pie-js-24-s13-strokes-become-objects | (b) dead | **salvaged** 3 files (a staged deletion of the plan file and two `plugin-draw` sources) to `salvage/566f9185`, commit a59106a, in the canonical `components/pie-js` repo (its task branch is shared with the newer room d243f1b4) | removed |
| 3420c6ab | pie-js-24-s15-add-image-object | (b) dead | **salvaged** 1 file (a staged deletion of the plan file) to `salvage/3420c6ab`, commit 7f53ef0, in `components/pie-js` | removed |
| de9f914d | pie-js-24-s18-crisp-rendering-at-zoom-and-hidpi | (b) dead | nothing (only node_modules) | dir left for gc |
| 0f9df87c, f7e20eed | poster-gen-01-warnings-in-the-png | (b) dead | none | removed |
| b0e6559b | vicus-e2e-60-twenty-eight-red-after-yesterdays-work | (b) dead | none | removed |
| 00bb4905 | vicus-e2e-60-twenty-eight-red-after-yesterdays-work | (b) dead | nothing (only `.env`, `.env.testing`, `node_modules`, `storage/`; the tree is the `vicus.rig-aside-*` directory) | one removed, aside dir left for gc |
| 3fb8ede1 | foundation-dx-12-new-project-start | (c) merged | none | dir left for gc |
| ef712a20 | jqfsm-01-crlf-drift | (c) merged | none | dir left for gc |
| 27f165cf | kontrl-repo-35-crlf-drift | (c) merged | none | dir left for gc |
| 16e641ba | kontrl-tariff-34-benefits-not-editable | (c) merged | none | dir left for gc |
| b077f19b | kontrl-ts-16f-shared-layer-any-boundary | (c) merged | none | dir left for gc |
| f54fe6b0 | pf-03-auth-billing-tariff-have-almost-no-tests | (c) merged | none | dir left for gc |
| c9777a2d | pie-js-12-s1-history-serialize | (c) merged | none | dir left for gc |
| 955deafd | pie-js-12-s5-loader-double-decode | (c) merged | none | none |
| ebcc214f | pie-js-18-switching-tool-abandons-unapplied-points | (c) merged | none | dir left for gc |
| ee4ae6ae | vicus-prod-47-s1-manual-checkout-carries-hours | (c) merged | none | none |
| 40b95573 | vicus-web-50-server-rendering | (c) merged | none | dir left for gc |
| b803a76e | foundation-i18n-15-locales-in-the-boot-bundle | (e) stale paused | nothing (only node_modules) | dir left for gc |
| 92ef9061 | pf-03-auth-billing-tariff-have-almost-no-tests | (e) stale paused | none | dir left for gc |
| 645a601b, fd00053d | pie-js-24-s15-add-image-object | (e) stale paused | nothing (only node_modules) | dir left for gc |
| dc8598cc | pie-js-25-the-desktop-e2e-suite-has-26-standing-failures | (e) stale paused | nothing (only node_modules) | dir left for gc |
| 50ab0d53 | vicus-e2e-60-twenty-eight-red-after-yesterdays-work | (e) stale paused | **salvaged** 11 files (the controller, the tariff-orders view, the contract test, the task file, 3 design screenshots, 3 probe files) to `salvage/50ab0d53`, commit aa62367, in the canonical `vicus` repo; `cookies.txt` and `new_cookies.txt` not committed (session cookies). The tree's branch was `master` and the task branch is shared with newer rooms | dir left for gc (its `.git` is a standalone clone) |
| 479478ed | vicus-prod-47-no-checkout | (e) stale paused | nothing (only `.env`, `.env.testing`, `node_modules`, `storage/`) | dir left for gc |
| a8aba80b | vicus-prod-47-s1-manual-checkout-carries-hours | (e) stale paused | nothing (only node_modules) | dir left for gc |

(d) empty: the one candidate, 8d342789, could not be deleted (below).

## 4. Rooms skipped or not deleted

- **8d342789** (d, empty, paused, 9 events) and **4845b05b** (a, finished, duplicate): the canvas answered HTTP 500 to `DELETE` (the panel passed it on). The canvas log shows `KeyError` in `event_store.get_index` ("Event index gap detected": the two conversations' event files are not a contiguous sequence). Nothing was deleted and nothing was hand-edited; the same conversations also 500 on `/events/count`. These two need a canvas-side fix or an owner decision; they were not worked around.
- The owner's salvage list: 70993e8b (clean tree, nothing to commit; deleted as dead), 96a5463c (read `running` when the brief was written, `error` now; it is the newest room of its branch, so class (f): **kept, not touched**, its tree was clean), 50ab0d53, 566f9185, 3420c6ab (salvaged, above), 00bb4905 and 479478ed (only `.env*`/`node_modules`/`storage/`, nothing committed).
- Salvage commits were made only when `git status` showed real files. No `salvage/*` branch exists for a room that had only dependency trees or env files.
- The brief had no class counts for rooms, only the lists: the 9 duplicates were all found and archived (0c6429f5 still has its task branch in git, so it was not branch-less; it was archived anyway). The class rules above are this agent's reading of the five names, applied conservatively: they delete only a room that has a newer room on the same branch, a merge, or no events.
- 63 rooms stayed as (f).

## 5. Telegram topics

The owner's dry run listed 124 candidates (62 aliases, 40 with no task record, 22 orphans). Re-derived live on 15:10 UTC, the same rules gave: 61 aliases in the registry, 46 cards with no task record, 66 bindings with no conversation. Each was re-checked: **46 are the kept topic of a registry entry (23 of the aliases are also the kept topic of another entry, for example a `room:<cid>` entry) and were not deleted**. A topic that became a candidate only because a room was deleted today was not deleted either. What remained was deleted with `deleteForumTopic`, one a second, stopping on any error other than "topic not found"; no other error occurred. Every deleted topic was also removed from the registry (`rigcore.topics.topic_dead`, 38 entries changed). The bridge was running throughout and stayed healthy.

| class | deleted | already gone | masks |
|---|---|---|---|
| alias | 30 | 8 | deleted: t..624#95a79 t..189#7b8f2 t..195#d7c79 t..205#fc978 t..240#f1b22 t..243#87e1e t..263#b2ad1 t..296#4bdeb t..443#88876 t..507#41a6b t..510#448f5 t..559#48161 t..586#a979c t..630#b0b13 t..639#be870 t..644#54435 t..693#73949 t..695#edbca t..704#a5afe t..731#fed79 t..737#fed32 t..740#d173f t..815#314c6 t..856#993b2 t..865#13eae t..880#5a5bb t..894#62d80 t..897#97db4 t..947#e30b2 t..954#d9989; gone: t..226#abaad t..503#5e333 t..607#56695 t..616#2f230 t..661#ead05 t..689#26e2c t..700#ffe14 t..811#81a5b |
| no task record | 5 | 20 | deleted: t..736#a1578 t..300#39df1 t..434#1dbf8 t..997#1e447 t..007#82b14; gone: t..130#22560 t..144#bdbd9 t..202#48664 t..283#37d28 t..320#befdd t..329#c321c t..340#cfea1 t..355#6e6bd t..372#2b51f t..393#350c3 t..403#c90f1 t..464#208e7 t..540#ac975 t..628#12d42 t..648#d5229 t..679#1e1b9 t..773#7058e t..789#170a0 t..801#2bd49 t..807#49c9d |
| orphan (binding with no conversation) | 18 | 0 | t..193#c873f t..194#15692 t..203#253fb t..204#ca05f t..398#4a208 t..699#66d1c t..854#b0121 t..855#8903f t..863#f9bb0 t..864#97e2a t..895#00945 t..896#be586 t..945#b8e05 t..946#5729a t..952#6b338 t..953#6891d t..996#44479 t..006#c3636 |

Skipped (46, reason: the topic is the kept topic of a registry entry, so it is some task's or room's topic): t..066#13947 t..171#b3455 t..173#fd611 t..216#c9450 t..219#753c9 t..268#4e414 t..272#a52fd t..315#f2557 t..338#7302f t..341#ae268 t..378#4a570 t..390#762dc t..441#6bc46 t..464#641cb t..472#9476a t..495#63388 t..497#0b639 t..511#c67f5 t..513#0f2b6 t..525#f6a83 t..541#a4b49 t..550#565bf t..551#79b60 t..557#657a3 t..599#c2c18 t..626#f4eea t..668#1022d t..708#b7051 t..710#21a2f t..721#7ab26 t..752#00f2f t..766#57574 t..801#60a7f t..802#e52be t..881#3ceb6 t..924#62d9c t..051#b8c6a t..064#75a05 t..181#920ec t..189#d0e06 t..264#be177 t..274#8c16b t..293#631c8 t..367#e7b42 t..501#f0055 t..502#1cc09

## 6. Code and installs

- `devtools-stacks/host-scripts/rig-worktree-gc`: `prune_bash_events`, `bash_events_pass`, `live_room_ids`, `bash_events_keep_days`; `--bash-events-only`, `--manifest`.
- `devtools-stacks/rig-core/rigcore/common/settings.py`: `canvas.bash_events_keep_days` (int, default 5, 1..365). 109 reads it once its rigcore install carries the key; until then it uses 5.
- `tests/test_rig_worktree_gc_bash_events.py` (8 tests), `tests/test_bash_events_install.py` (7 tests). Run in the 109 slot `bashevt` (tier 1 whole: PASS, the two files 15 passed), then `rig-test-env remove --slot bashevt`.
- `rig/bash-events-are-pruned-daily-devtools.py`: the idempotent install ('from' md5 b5956f05303cb1fdad70bb6d576ee868 = the live file, 'to' 31fcf681bd76e3ac04a6c0b61c225d6c, backup `.bak-bash-events`, `--apply` only, "already installed" on a second run). Installed on 109 at 14:58 UTC.
- `devtools-stacks/rig-backup.d/rig-archive.toml`: a new state-backup component for `/var/lib/rig-archive` (class secret). Installed at `/etc/rig-backup.d/rig-archive.toml` on 109 (parses with the tool's own `parse_manifest`); it is not in the generated state-backup installer (`rig/state-backup/build.sh` would have to be re-run to embed it).
- `zstd` was installed on 109 with apt (needed for `tar --zstd`).
