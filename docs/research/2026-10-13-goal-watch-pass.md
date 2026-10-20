# One goal-watch pass: where the 20 minutes go, and the change

Task: `docs/TASKS/rig-core-2026-10-13-one-goal-watch-pass-takes-thirty-minutes.md`. Measured on CT 109 on 2026-10-13
from `journalctl -u goal-watch.service -o short-iso` over 24 h, plus timed calls inside the `oh-telegram` container.

## Measured

- 65 passes in 24 h, started by the 5-minute timer and running back to back. Duration: median 20.6 min, p95 38.8 min,
  max 48 min. The passes add up to 22.8 h of the 24 h: the unit is busy nearly all day.
- 87 goal records, 10 merged, 75 tasks and 2 reviewers. Every unmerged room is walked on every pass.
- **Gate runs (real measurements): 264 in 66 passes (4 per pass), plus 56 runs of a task's own `check:`.** They hold
  about a third of the pass time. A vicus run takes ~4.7 min wall (the suite is 40-70 s; the rest is the runner's
  seat and sk-run), a task check 5-6 min, a pie-js or @foundation run ~10 s.
- **Re-measuring an unchanged head: none found.** `gate_run` returns the stored result when `test_head` matches,
  `check_gate_run` when `check_head` matches. In the rooms that repeat most (94209042: 30 gate and 30 check runs,
  1e1a45d4: 25 and 23) every run is on a different head: `check_history` shows twelve different heads in twelve passes.
  The head moves because the bridge commits one file each pass: a task file flips between `docs/TASKS/` and
  `docs/TASKS/done/` (`git log` in the room's tree: `bb015c8`, `396817f`, `a942c06`, ... each reverting the previous).
  That is a separate fault, filed as `docs/TASKS/rig-bridge-2026-10-13-a-room-task-file-flips-and-moves-the-head-every-pass.md`.
- **The rest of the pass is not gates: 54,600 s of 82,000 s (two thirds), median 15 min per pass.** Each room costs
  remote reads, one `sk-run`/serverkit round trip of 3-8 s apiece (timed in the container): `branch_head` 2.9 s,
  `branch_is_empty` 4.0 s, `room_tree_retired` 4.0 s, `tree_dirty` 7.9 s, `open_plan_items` 7.8 s. A room that is
  already settled still pays `open_plan_items` and `branch_head` (~11 s), an unsettled one 30-60 s before its gates,
  and about 75 rooms are walked one at a time.

So a pass is (number of rooms) x (reads per room) + (gates), all in a single line. Skipping unchanged heads removes
nothing (they are not repeated), and moving only the gates out of the pass would leave ~15 min of reads.

## The three options

| option | removes | leaves |
|---|---|---|
| skip unchanged heads | nothing measured (no unchanged head is re-run; the cache exists) | all |
| gates run concurrently inside the pass | gate time, down to the slowest gate (~5 min) | 15 min of serial reads; the pass still ends with its slowest room |
| **per-room jobs, the pass only starts them** | the serial walk, the reads, the gates, the barrier | nothing in the pass but a listing |

**The main win is the third: move the room's work into per-room jobs.** It is the only one that makes the pass short,
because the pass is long mostly for reasons that are not gates. It is also the smallest code change: the room loop in
`goal-watch.py` is unchanged (`GOAL_WATCH_ONLY=<room>` makes it serve one room), the gate code is untouched, so the
checks, the records (`test_history`, `check_history`, `rig_step` stamps) and the red-check review gate
(`red_at_head`) are exactly what they were. Fewer real measurements are not made: a room is served every pass, as before.

## What changed

- `goal-watch.service` (the tick) runs `goal-watch-run`, which asks the container for the rooms
  (`goal-watch.py --list`: `pass` plus every unmerged room), starts the `pass` job (always: it is not counted against
  the limit), then a `goal-watch-job@<room>.service` for each room that has no job running, the room served longest ago
  first, at most `GOAL_WATCH_JOBS` room jobs at once. **As a job ends its place goes to the next room** (the tick polls
  every 3 s) until every room has been started once or `GOAL_WATCH_FILL_MAX` (240 s) is spent. The timer fires 30 s after
  a tick ENDED (`OnUnitInactiveSec=30s`), so ticks never overlap and the longest-waiting room is always next. systemd
  gives each job its own journal, a run-once guarantee per room, and reaping.
  (First version: at most 4 jobs per tick, no refill, tick every 5 min: 76 entries took ~95 min and the `pass` entry
  rotated with the rooms, so the queue ran every ~95 min. The review of that version measured it.)
- `goal-watch-job@.service` runs `goal-watch-run --room <id>`: `goal-watch.py` for that room only. `pass` is the work no
  room owns (adopting panel rooms, the overlap report, the queue).
- The seats stay the limit on parallelism: sk-run's heavy semaphore and `E2E_SEATS` throttle the test runs; the job count
  bounds the container's goal-watch processes **only since the second review's R1** (below): until then the bridge's
  wake-ups started their own `goal-watch.py` beside the jobs, uncounted. The container has **1 GB of memory and no CPU limit** (`compose.yaml` sets only
  `mem_limit`; an earlier draft of this note said "4 CPUs", which is the host's count, not a cap) - so on a busy host the
  jobs compete with the room runners for CPU, which is why the default is 2 jobs, not 4.
- **Who serves a room.** A room's job holds `/tmp/goal-watch-<cid>.lock`; the work no room owns (adopting panel rooms, the
  overlap report, the queue) holds ONE shared `/tmp/goal-watch-shared.lock`, taken by the `pass` job. A run with no room
  set (a hand run) takes each room's lock without waiting and skips a room whose job holds it, and the shared lock the
  same way. So two reviewers on one branch, one gate twice, a notice told twice and a queued task started twice cannot
  come from two runs.
- **Wake-ups start nothing (second review, R1).** The first round made `wake_watcher` and `kick_watchdog` start one
  `goal-watch.py` for the waking room, holding only that room's lock. Measured on 109 over 24 h: 525 wake-ups, up to ~40
  overlapping, ~77 MB each, in a 1 GiB container - and not counted by `GOAL_WATCH_JOBS` nor visible to quiesce. Now a wake
  touches `<DUE_DIR>/<room>` (`/data/goal-watch-due`, `rigcore.common.due`); `goal-watch.py --list` prints `<room> due` for
  marked rooms; `goal-watch-run` sorts due rooms before the longest-waiting ones and starts them as ordinary counted
  jobs on its next refill (the timer fires 30 s after a tick ends); the room's job removes its mark when it starts.
  So the number of goal-watch processes in the container is `GOAL_WATCH_JOBS` + the `pass` job + a hand run, and quiesce
  sees all of them. The debounce is per room (45 s, `WATCH_DEBOUNCE`; the duplicate 30 s definition is removed).
- **The reviewer limit** is a slot reserved in `/data/goal-watch-reviews.json` under the file's lock BEFORE
  `start_reviewer`, and given back if no reviewer started. The window is `REVIEW_WINDOW_S` = 1200 s: one reviewer per
  window, which keeps the rate of one per ~20 min pass that the old limit gave. (The first version counted after the
  start, with a 300 s window: 4x looser, and two jobs could both start one.)
- **Admission** (`rigcore.admission`): the grants (a start approved, not yet visible as a lane) are in
  `admission-grants.json` beside the state file, read and written under `filestore.path_lock`, with the same 600 s life.
  They were process memory, so four jobs plus the bridge could each see one free lane and exceed `rooms.max_running`.
- A job exits before acting when the `rigcore` release installed now is not the one it loaded (`rigcore._read_version()`
  vs `__version__`), so two releases do not mix in one room's ending; the next tick serves the room again.
- `goal-watch-quiesce pause` writes its state file first; `goal-watch-run` stops handing out places when it sees it. It
  waits for the tick (seconds) and then for the jobs, at most 90 s, and then NAMES the rooms still running; a job still
  running is served again by the next tick after the restart (every step is idempotent per head, as when a restart
  killed a pass before). **"Killed by the restart" holds only when the container restarts.** An install that does not
  restart `oh-telegram` leaves the job running, and stopping a unit kills only its `docker exec` client; so the job's
  command runs under `timeout -k 30 GOAL_WATCH_JOB_TIMEOUT` (10500 s) inside the container, below the unit's 3 h.
- A quiesce state file left by an install that died before `resume` is ignored once it is older than
  `QUIESCE_WAIT + JOBS_WAIT + 15 min` (default 1990 s), with one `rig-notify` notice (before this, it stopped goal-watch
  until someone deleted it).
- `goal-watch-job@.service` gets the same `OnFailure=rig-notify@%n.service` drop-in as `goal-watch.service`
  (`oh-provision` installs `rig-onfailure.conf` to the template as well).
- No code was kept for the old inline pass in the host script. `goal-watch.py` run bare still serves every room in one
  process (hand runs, the tests).

## Expected

- The pass (`goal-watch.service`): `docker exec ... --list` (~3 s to load the bridge) plus a few `systemctl start` calls:
  about 5-10 s, p95 under 20 s, against a 20.6 min median.
- A room is served about every (75 rooms x ~20 s of reads + gate time) / jobs: with 4 jobs 6-10 min, with the default 2
  jobs 12-20 min (the old pass: 20 min median, and every room behind the slowest). The `pass` entry runs every tick
  (about every minute), not every cycle. A room never waits behind another room's gate: its place is freed when its own
  job ends.
- **Install plan.** Install with the default `GOAL_WATCH_JOBS=2`; watch `journalctl -u 'goal-watch-job@*'`, the load of
  CT 109 and the oh-telegram container's memory for a day; then set `GOAL_WATCH_JOBS=4` (a drop-in on
  `goal-watch.service`: `Environment=GOAL_WATCH_JOBS=4`). Rollback: put back `goal-watch.timer`
  (`OnUnitActiveSec=5min`) and the previous release of the host scripts and `goal-watch.py`; the job units can stay.
- Install waits: the pass is seconds and jobs are waited for at most 90 s, so well under 2 min (against 11-15 min).
  The 90 s bound is a wait, not a kill: whether a still-running job dies depends on the container being restarted.
- Side effect to watch: the job journal is per unit (`journalctl -u 'goal-watch-job@*'`; `rig/mcp/hosts.toml` has the
  new `goal-watch-jobs` log); `goal-watch.service`'s own journal now holds only one line per pass.
