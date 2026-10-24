---
id: rig-host-2026-10-23-the-thin-pool-is-overcommitted-and-rig-storage-guard-has-no-setting-and-no-ratio
project: free-llm
source: measurement
severity: moderate
estimate_h: 3
depends_on: []
files: devtools-stacks/host-scripts/rig-storage-guard, devtools-stacks/host-scripts/rig.conf.example, tests/test_apphost_disk_bound.py
evidence:
  - "Measured 2026-10-23 on serv1 (`lvs --units g`): pool pve/data is 337.86 GB at 72.63% data and 3.03% metadata; the thin volumes on it add up to 535 GB (backup 150, vm-105-disk-0 72, vm-104 80, vm-110 80, vm-109 70, vm-100 32, vm-101 25, vm-107 10, vm-102 8, vm-103 4, vm-106 4): 158% of the pool. VM 105's disk was grown from 51 to 72 GB the same day, so the overcommit grew by 21 GB while the pool was at 73%. The volume group has 16 GB free (`vgs`)."
  - "The pool IS watched: devtools-stacks/host-scripts/rig-storage-guard (rig-storage-guard.timer, hourly on serv1) reads it with thin_pool_percent() and warns above DATA_LIMIT = 80.0 (line 61) and sends one critical notice at DATA_CRIT = 90.0 (line 63), metadata above META_LIMIT = 60.0. It was run by hand on 2026-10-23 and exited 0 with no problem (72.6% < 80%). rig-health-daily and rigguests.py do not read the pool: the owner's alert at 85% is therefore already covered by the warning at 80% and the critical at 90%."
  - "Trimming is already owned: devtools-stacks/host-scripts/rig-guest-trim (rig-guest-trim.timer, daily 02:30 on serv1) runs `pct fstrim` / `qm guest exec fstrim -a` for every running guest and logs `pve/data now N%` (journal 2026-10-19..23: 69.6, 70.2, 71.2, 70.9, 71.6%); VM 105 has discard=on. Space a guest frees between two runs stays in the pool until the next one (2026-10-23: about 12 GB, 73 -> 78% until a manual fstrim), so rig-apphost-gc now runs `fstrim -v /` in the guest right after a run that freed space; no second weekly trim is added."
  - "What the guard cannot say: the three pool limits are constants, not settings (the filesystem limits GUEST_ROOT_WARN_PCT / GUEST_ROOT_CRIT_PCT are settings, `_conf_percent`, lines 52-80), and nothing measures the OVERCOMMIT - the docstring cites 515 GiB over 338 GiB at the day the backup LV was created, 2026-09-30, and nothing has watched that ratio since."
acceptance: "tests/test_apphost_disk_bound.py::test_the_pool_limits_are_settings_and_the_overcommit_is_one_line fails before the change and passes after it, and the rest of tests/test_apphost_disk_bound.py stays green."
generated_by: agent
proposed_on: 2026-10-23
---

# rig-storage-guard: the pool limits are settings and the overcommit is said once

**Why.** The hypervisor's thin pool is promised 158% of what it holds (evidence 1). A pool that fills stops every guest at once; today it is 72.6% full and the guard is silent. The owner asked for an alert at 85%: there is one already, at 80% (warning) and 90% (critical) (evidence 2), in the one owner, `rig-storage-guard`, so no second watcher is added. What is missing is (a) the limits as settings, so 85 is a line in `/etc/rig.conf` and not an edit of the script, and (b) the overcommit ratio in the notice, so that growing a guest's disk (`qm resize`, as for VM 105 today) shows its price.

## What changes
1. `devtools-stacks/host-scripts/rig-storage-guard`: read the pool limits through the existing `_conf_percent` as `POOL_DATA_WARN_PCT` (default 80), `POOL_DATA_CRIT_PCT` (default 90) and `POOL_META_WARN_PCT` (default 60), with the same guard against an inverted pair that FS_LIMIT/FS_CRIT already have; `DATA_LIMIT`, `DATA_CRIT` and `META_LIMIT` become their values.
2. Same file: a function `pool_overcommit(pool)` that runs `lvs --noheadings --units g -o lv_name,lv_size,pool_lv <vg>`, sums the sizes of the thin volumes whose `pool_lv` is the pool and returns `(sum_gb, pool_gb)`. In `collect()`, when the pool is over its warning limit, or the sum is more than `POOL_OVERCOMMIT_WARN_PCT` (default 150) percent of the pool, add one sentence to the notice: `thin volumes promise 535 GB on a 338 GB pool (158%)`. Over the warning limit only: below it the ratio alone says nothing (it is 158% today, by design), unless the setting is set lower by the owner.
3. `devtools-stacks/host-scripts/rig.conf.example`: document the four settings beside `GUEST_ROOT_WARN_PCT`.
4. `tests/test_apphost_disk_bound.py`: add `test_the_pool_limits_are_settings_and_the_overcommit_is_one_line` (settings read from a temporary rig.conf; a stubbed `run` returning the `lvs` output of evidence 1 gives the sentence `535 GB on a 338 GB pool (158%)`; a pool at 72% with the default limits gives no problem).

## How to verify
`rig/slot-test <slot> tests/test_apphost_disk_bound.py` on CT 109: the new test fails before the change and passes after, the rest stays green. After `rig-ship`, on serv1: `rig-storage-guard` prints nothing and exits 0 at 72%; with `POOL_DATA_WARN_PCT=70` in a copy of rig.conf (`RIG_CONF=/tmp/x rig-storage-guard`) it prints the pool sentence with the overcommit.

## Out of scope
A new timer or a second script, reading the pool in rig-health-daily or rigguests.py, shrinking or moving any volume, the guests' own filesystems (their limits exist), and any automatic action on a full pool.

## Outcome

`rig-storage-guard`: the pool limits are settings read by the existing `_conf_percent` (`POOL_DATA_WARN_PCT` 80, `POOL_DATA_CRIT_PCT`
90 - an inverted pair falls back to the defaults through the same `_conf_pair` the guest-root pair now uses - and
`POOL_META_WARN_PCT` 60). `pool_overcommit(pool)` sums the `lvs` sizes of the pool's thin volumes; with the pool over its warning
limit the pool sentence (warning or critical notice, the guard's existing `notify` path: CT 104 rig-notify, serv1's own as the
fallback) ends with `thin volumes promise 535 GB on a 338 GB pool (158%)`; the sentence alone is a warning only above
`POOL_OVERCOMMIT_WARN_PCT`. Its default is 160, not the 150 written above: with 150 the evidence's own 158% would warn at 72% and
the acceptance's "a pool at 72% with the default limits gives no problem" could not hold. 160 is just above the highest ratio
measured (152% 2026-09-30, 158% 2026-10-23), so growing a disk past what the rig has lived with is said and the state it lives in is
not. `rig.conf.example` documents the four.

Tests (tests/test_apphost_disk_bound.py): `test_the_pool_limits_are_settings_and_the_overcommit_is_one_line` (fails before: no
`OVERCOMMIT_LIMIT`, constants not settings) and `test_an_unreadable_volume_list_costs_the_pool_sentence_nothing`; the file is
green (28 passed with tests/test_rigcore_layers.py).

Measured 2026-10-25 00:30 EEST on serv1 (read-only `lvs --units g`, `vgs`): pool pve/data 337.86 GB at 71.64% data, 2.95% metadata;
the thin volumes now add up to 433 GB (backup 150, vm-105-disk-0 72, vm-109 70, vm-104-disk-1 40, vm-110-disk-1 40, vm-100 32,
vm-101 25, vm-106 4, three volumes of 4 MB) = 128% of the pool - vm-104 and vm-110 are 40 GB each now (80 on 2026-10-23) and
vm-102, vm-103, vm-107 are gone. VG pve 16 GB free. The guard last ran 00:00:09 (hourly timer). With the defaults it says nothing
today. Not run live after install (it would send a notice with a lowered limit): `RIG_CONF=/tmp/x rig-storage-guard` with
`POOL_DATA_WARN_PCT=70` is the operator's check.
