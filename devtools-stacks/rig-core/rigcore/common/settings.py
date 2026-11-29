"""`rigcore.common.settings` - every owner setting in one table, and the one file that holds its value.

A key listed in `SETTINGS` has exactly one source: `/var/lib/rig/settings.json` on the panel host (`STORE`), the
directory of which is bind-mounted read-only into the containers that read it (`STORE_RO`). There is no environment
override for a registry key and no mirrored copy; `get()` never looks at `os.environ`. Standard library only, so the
panel, the bridge, rig-autodispatch and the canvas hook can all import it.

The store is one JSON object. Its top level is the flat value of each rig-wide key, plus two reserved members:
`projects` (a project's own level, parallel rooms, parallel-safe flag, priority and review-fixes flag, in the shapes rig has always kept them) and
`history` (the last `HISTORY_MAX` changes as `{at, who, key, was, now}`, which is what `undo()` reads).

A setting is generic: key, kind, default, range, the file that reads it, when a change is seen, and its labels. Nothing
here names a provider or a model.

    get(key, project=None)         the stored value if it is valid, else the default
    write(changes, who, project=None)   validate, then one atomic replace; returns (changed, refused)
    undo(key, who, project=None)   put back the `was` of the newest history entry for the key
"""
import contextlib
import os
import re
import time
from dataclasses import dataclass, field

import rigcore.common.budgets as _budgets
import rigcore.common.filestore as _fs
import rigcore.common.places as _places

STORE = "/var/lib/rig/settings.json"
STORE_RO = "/rig/settings.json"
HISTORY_MAX = 50
# The reserved member of a project's pinned base branch: {project: {branch, revision}}. It is NOT a registry key and has no page:
# a pin changes only through `base_pin_cas` below, the one narrow compare-and-set of it (design 2026-11-27, project base branch and
# sync health; `rigcore.common.basepinstore` is its one owner). A record is a branch name and the project's revision of policy
# changes - never a commit, and never `source.branch` (provisioning history); an empty branch is the unpinned tombstone. The
# revision is monotonic per project (0 only while it has never had policy), so a stale compare can never ride an unpin and a
# re-pin back onto a revision it already saw.
BASE_PINS = "base_pins"
TEXT_MAX = 4000
_TIME = re.compile(r"^([01]?[0-9]|2[0-3]):[0-5][0-9]$")
_CACHE = {"path": None, "stamp": None, "data": {}}


@dataclass(frozen=True)
class Setting:
    key: str
    kind: str                     # choice | int | float | bool | text | time | ids
    default: object
    group: str = ""               # work | notify | look | operator: what the owner decides when they set it
    options: tuple = ()           # the allowed values of a choice; their labels are in the catalogue
    min: float = None
    max: float = None             # a number's range; a text's length
    also: tuple = ()              # values allowed besides the range (a refresh of 0 means off)
    scope: str = "rig"            # rig | project | browser (a browser keeps its own copy over this default)
    reload: str = "read"          # read: the next read | tick: the next dispatcher tick | room: the next room
    owner: str = ""               # the file that reads it, in a line
    confirm_at: object = None     # a choice's value, or a number it must exceed, that asks first
    page: dict = field(default_factory=dict)      # what only the page cares about: section, widget, placeholder...

    def allowed(self):
        return self.options

    def text(self, language, part, option=None):
        """The setting's own words in one language, from the message catalogue (`common.settings.<key>.<part>`; a choice's
        label is `...choice.<value>`). Both languages are served at once (the page picks), so this is not `t()`; read at
        call time, so an edited catalogue or a `/lang` change shows without a restart. A text the language lacks falls
        back to English, then to ''."""
        import rigcore.common.i18n as _i18n        # at call time: this module stays standard-library-only to import
        text_id = "common.settings.%s.%s" % (self.key, part if option is None else "choice." + str(option))
        return _i18n.catalogue(language).get(text_id) or _i18n.catalogue("en").get(text_id) or ""

    @property
    def uk(self):
        return self.text("uk", "label")

    @property
    def en(self):
        return self.text("en", "label")

    @property
    def hint_uk(self):
        return self.text("uk", "hint")

    @property
    def hint_en(self):
        return self.text("en", "hint")

    @property
    def confirm_uk(self):
        return self.text("uk", "confirm")

    @property
    def confirm_en(self):
        return self.text("en", "confirm")

    @property
    def head_uk(self):
        return self.text("uk", "head")

    @property
    def head_en(self):
        return self.text("en", "head")

    @property
    def placeholder_uk(self):
        return self.text("uk", "placeholder")

    @property
    def placeholder_en(self):
        return self.text("en", "placeholder")

    @property
    def choices(self):
        """`(value, uk, en)` triples for a choice, labels from the catalogue."""
        return tuple((value, self.text("uk", "", value), self.text("en", "", value)) for value in self.options)


_LANGS = ("uk", "en")


def _notice(key):
    return Setting(key, "bool", True, "notify", page={"section": "messenger_what"})


LEVELS = ("off", "auto-review", "auto-merge")

SETTINGS = (
    Setting("dispatch.mode", "choice", "dry", "work", reload="tick", owner="rig-autodispatch, at the top of every tick",
            options=("off", "dry", "on"),
            confirm_at="on",
            page={"section": "work", "widget": "segmented"}),
    # 2026-11-20 (owner): the queue was dead for hours - 0 eligible of 235 open tasks (100 tasks of one project held by one staged file, canon_dirty) - and only a
    # review noticed. A pass that finds no eligible task while open tasks exist (this rig's own repo not counted) for this many hours says so once per that
    # many hours: a journal line, `dead_queue` in last.json (the Now page's pool) and a notice; rig-health-daily's summary carries the line. 0: off.
    # 2026-11-21 (owner): the first hour is enough (was 6), and only for a queue that is long: with at most `dead_queue_min_open` open tasks a pass with none
    # eligible is a short queue, not a dead one. One notice per episode (it ends with the first pass that finds an eligible task), with the top refusal reasons.
    Setting("dispatch.dead_queue_hours", "int", 1, "work", min=1, max=72, also=(0,), reload="tick",
            owner="rig-autodispatch (rigcore.dispatcher.explain.dead_queue), every tick", page={"section": "work", "widget": "stepper"}),
    Setting("dispatch.dead_queue_min_open", "int", 50, "work", min=0, max=1000, reload="tick",
            owner="rig-autodispatch (rigcore.dispatcher.explain.dead_queue), every tick", page={"section": "work", "widget": "stepper"}),
    # With three or four rooms the agent server's own API went from 0.04 s to 60 s per read, so the range stops at 4.
    Setting("rooms.max_running", "int", 2, "work", min=1, max=4, reload="tick",
            owner="rig-autodispatch, rigcore.dispatch (a Telegram task), the dashboard's idle-lane count",
            confirm_at=2,
            page={"section": "work", "widget": "stepper"}),
    # 88 slots left by one day of test runs were 20 GB and filled the 109 root disk (2026-10-04); slotenv.gc reads both.
    # Test-infrastructure knobs: the operator of the rig sets them, not the owner deciding what work runs, so they sit in
    # their own "operator" card after the owner's cards, never in "work".
    Setting("tests.slot_ttl_hours", "int", 2, "operator", min=1, max=168, owner="slotenv.gc, run by every rig-test-env call and hourly",
            page={"section": "operator", "widget": "stepper"}),
    # 2026-11-20 (owner): the testmon baseline of `--affected` is refreshed every night by rig-nightly-tests; the daytime rebuild rig-ship started after every 4th ship
    # (rig-baseline-follow, load 20+ for half an hour at a time) stays in the code, off.
    Setting("tests.baseline_follow", "bool", False, "operator", owner="rig-baseline-follow --ship (rig-ship's step after every ship): on = the daytime baseline rebuild after 4 ships or 12 h",
            page={"section": "operator"}),
    Setting("tests.slots_max_gb", "int", 8, "operator", min=1, max=60, owner="slotenv.gc, run by every rig-test-env call and hourly",
            page={"section": "operator", "widget": "stepper"}),
    # 1.04 M terminal-log files (7.1 GB) older than five days sat in the canvas's bash_events on 2026-10-05; rig-worktree-gc prunes them daily.
    # A secret-shaped file (`.env`, `*.key`, `keys.md` ...) in MEGA's local trash `.debris` is a copy nobody reads and every backup carries (2026-10-25: five hooks.env
    # copies); rig-apphost-gc deletes those, and only those, once they are older than this.
    Setting("sync.debris_secret_keep_days", "int", 7, "operator", min=1, max=365,
            owner="rig-apphost-gc (hourly), its debris step",
            page={"section": "operator", "widget": "stepper"}),
    # Toolchain packs on demand (owner 2026-11-25, rigcore.common.ondemand): a pack's image and caches stay on the app host only while an active task
    # needs it, plus this grace (a pack used yesterday is not rebuilt today); the dispatcher publishes it in .worktrees/.needed, rig-apphost-gc evicts by it.
    Setting("packs.idle_evict_days", "int", 3, "operator", min=1, max=60,
            owner="rigcore.dispatcher.warmup (each pass's .worktrees/.needed) -> packdemand.plan_evictions in rig-apphost-gc (hourly, VM 105)",
            page={"section": "operator", "widget": "stepper"}),
    # The packs always published as needed, so never evicted: node22 and php83 for now (nearly every task needs them, their own layers are small,
    # and five demo/test stacks name rig-php-demo:8.3); take one out of the list to let it go on demand too.
    Setting("packs.pinned", "text", "node22, php83", "operator", max=200,
            owner="rigcore.dispatcher.warmup.needed_text (each pass's .worktrees/.needed) -> rig-apphost-gc on VM 105",
            page={"section": "operator"}),
    # How long a room's start waits for its toolchain's warm-up before the hold says it failed (and the owner is told once); it keeps waiting after.
    Setting("packs.warm_timeout_min", "int", 45, "operator", min=5, max=480,
            owner="rigcore.dispatcher.warmup.warm_hold (each dispatcher pass)",
            page={"section": "operator", "widget": "stepper"}),
    Setting("canvas.bash_events_keep_days", "int", 5, "operator", min=1, max=365,
            owner="rig-worktree-gc, once a day (prune_bash_events)",
            page={"section": "operator", "widget": "stepper"}),
    # 2026-10-26: 40 of 100 rooms were deleted by hand (31 reviewers on a hung route, 9 older attempts). `room-superseded-close` deletes an ended room (a superseded
    # attempt, a reviewer of an over room, a stale room of any kind) once it has been silent this long, after saving any work its tree holds; the two switches
    # turn the stale pass and the unexplained-pause pass back to "only list". The backups of saved work are kept `rooms.backup_keep_days` days.
    Setting("rooms.ended_grace_hours", "int", 24, "operator", min=1, max=720,
            owner="rigcore.superseded.run_stale (room-superseded-close): how long an ended room stands before it is deleted",
            page={"section": "operator", "widget": "stepper"}),
    # 2026-11-20 (owner): a room whose task is done or merged has nothing left to wait for and goes sooner than the other ended rooms; its Telegram topic
    # is deleted with it (`rigcore.telegram.topicgc`).
    Setting("rooms.done_grace_hours", "int", 6, "operator", min=1, max=720,
            owner="rigcore.superseded.run_stale (room-superseded-close): how long a room whose task is done or merged stands before it is deleted",
            page={"section": "operator", "widget": "stepper"}),
    Setting("updates.security_gateway_idle_only", "bool", True, "operator",
            owner="rig-update status: the idle rule in the security upgrade command it prints (--idle gateway when on)",
            page={"section": "operator"}),
    # The nightly full test run (host-scripts/rig-nightly-tests on CT 109): its window, its per-project time cap, the new-failure count past which a night is one
    # "the run broke" task instead of one task per file, and the projects it leaves out.
    Setting("nightly.enabled", "bool", True, "operator", owner="rig-nightly-tests, every ten-minute tick", page={"section": "operator"}),
    Setting("nightly.start", "time", "03:40", "operator", owner="rig-nightly-tests: the local time the night's window opens",
            page={"section": "operator", "placeholder": "03:40"}),
    Setting("nightly.cutoff", "time", "07:00", "operator", owner="rig-nightly-tests: after this local time no further project is launched (the rest waits for the next night)",
            page={"section": "operator", "placeholder": "07:00"}),
    Setting("nightly.project_cap_min", "int", 28, "operator", min=5, max=28, owner="rig-nightly-tests: minutes one project's full run may take (serverkit's run itself stops at 28)",
            page={"section": "operator", "widget": "stepper"}),
    Setting("nightly.max_new_before_single_task", "int", 10, "operator", min=1, max=1000,
            owner="rig-nightly-tests: more new failures than this in one project is one task and an urgent notice, not one task per file",
            page={"section": "operator", "widget": "stepper"}),
    Setting("nightly.excluded", "text", "", "operator", max=400, owner="rig-nightly-tests: project names (comma separated) the nightly run leaves out",
            page={"section": "operator", "placeholder": "my-app, tools/my-lib"}),
    # 2026-11-20 (owner): the rig changes of 2026-11-19/20 are measured again on these dates and the owner gets one summary notice per date (host-scripts/rig-remeasure).
    Setting("remeasure.dates", "text", "2026-11-23 09:00, 2026-11-27 09:00", "operator", max=200,
            owner="rig-remeasure (hourly): local times (the rig's RIG_TZ clock), comma separated, YYYY-MM-DD HH:MM; each runs once when it is due",
            page={"section": "operator", "placeholder": "2026-11-23 09:00, 2026-11-27 09:00"}),
    Setting("remeasure.since", "text", "2026-11-19", "operator", max=10,
            owner="rig-remeasure: the day (YYYY-MM-DD) the measured changes started; rooms before it are the 'before' side",
            page={"section": "operator", "placeholder": "2026-11-19"}),
    Setting("rooms.stale_sweep_live", "bool", True, "operator", owner="room-superseded-close, the stale-room pass: false only lists what it would delete",
            page={"section": "operator"}),
    Setting("rooms.pause_sweep_live", "bool", True, "operator", owner="room-superseded-close, the unexplained-pause pass: false only lists what it would handle",
            page={"section": "operator"}),
    Setting("rooms.backup_keep_days", "int", 30, "operator", min=1, max=365, owner="room-superseded-close: the saved work of a deleted room is pruned after this",
            page={"section": "operator", "widget": "stepper"}),
    Setting("rooms.agent_project_cleanup_minutes", "int", 45, "operator", min=30, max=60,
            owner="rigcore.panel.agentwork: archive and remove an explicitly temporary project after all its rooms end"),
    Setting("rooms.agent_project_poll_seconds", "int", 60, "operator", min=10, max=60,
            owner="rigcore.panel.agentwork: check temporary project lifecycle"),
    Setting("rooms.agent_result_max_mb", "int", 256, "operator", min=1, max=4096,
            owner="rigcore.common.agentwork: refuse oversized exports and keep the project for direct retrieval"),
    Setting("rooms.agent_upload_max_mb", "int", 16, "operator", min=1, max=256,
            owner="rigcore.panel.agentwork: maximum decoded input bytes per temporary project upload"),
    Setting("rooms.result_capture_tries", "int", _budgets.RESULT_CAPTURE_TRIES, "operator", min=1, max=100,
            owner="rigcore.panel.agentwork: failed captures of a finished room's result before the sweep gives up on it until its status or updated time changes"),
    Setting("rooms.stale_delete_tries", "int", _budgets.STALE_DELETE_TRIES, "operator", min=1, max=100,
            owner="room-superseded-close, the stale-room pass: refused deletes of one room (same cause, same record) before it is listed as undeletable and the owner is told once"),
    # 2026-11-21: a paused room whose review asked for changes kept a lane refused ("fix_first") for 13 h while 50 tasks were eligible. A round of a room idle longer
    # than this still runs when a lane frees; it just does not keep one. 0: no limit (the old behaviour).
    Setting("rooms.fix_hold_idle_h", "int", 2, "work", min=0, max=48, reload="tick",
            owner="rigcore.common.places.reserving (the start gate and the dispatcher's `fix_first`)", page={"section": "dispatch"}),
    # 2026-11-21: vbb-10 (ESLint 9: package.json + package-lock.json, green, approved, merge_ok) was refused by every auto-merge pass for 4 days ("touched forbidden
    # paths: package-lock.json") and nobody was told. A lock file changed together with the manifest beside it is one reviewed change: it no longer blocks the auto-merge.
    # rig-preview-2026-11-19: a started demo whose pages load a file it answers 4xx/5xx for (`rigcore.demo_probe`) is said on the card; with this on it is a
    # failed preview (which the gate, the review and auto-merge trust). Off by default: a project whose demo is already red is not stopped by a new probe.
    Setting("preview.probe_blocks", "bool", False, "work", reload="read",
            owner="rigcore.preview.preview_result, every preview build", page={"section": "dispatch"}),
    Setting("automerge.lockfile_with_manifest", "bool", True, "work", reload="read",
            owner="rigcore.merge.policy.automerge_diff_check", page={"section": "dispatch"}),
    # ...and a mergeable branch that auto-merge has not acted on for this many hours raises ONE notice with the reason (`decide.automerge_unacted_notice`). 0: off.
    Setting("automerge.unacted_notice_h", "int", 4, "work", min=1, max=168, also=(0,), reload="tick",
            owner="rigcore.decide.automerge_unacted_notice, every auto-merge pass", page={"section": "dispatch", "widget": "stepper"}),
    Setting("rooms.count_reviewers", "bool", True, "work", reload="tick",
            owner="rigcore.common.places.admit (every start and resume), rig-autodispatch's lane count",
            page={"section": "dispatch"}),
    # Measured 2026-10-18: the tasks that did not merge after two rejecting rooms got the same finding again in the next one; a room is ~68 M tokens.
    Setting("rooms.decide_after", "int", 2, "work", min=2, max=5, reload="tick",
            owner="rigcore.common.attempts (read by parked.attempt_decision: rig-autodispatch, the bridge's admission, review-server's lane pick)",
            page={"section": "work", "widget": "stepper"}),
    # Owner, 2026-10-23: rooms run on free models; a task estimated at 16-24 h burned several rooms. `rigcore.common.taskready` is the one reader (the readiness
    # check's `needs_split` and, through `split.size_marker`, the dispatcher's scout-first).
    Setting("tasks.split_above_h", "int", 6, "work", min=1, max=100, reload="tick",
            owner="rigcore.common.taskready (the readiness check; split.size_marker for the dispatcher's scout-first)",
            page={"section": "work", "widget": "stepper"}),
    # 2026-11-19: 15 tasks were held "its check is the whole task's check" and never reached a room; when no rule gives the stage a check of its own, a task of at most
    # this many estimated hours runs whole. `rigcore.split.whole_fallback` is the one reader.
    Setting("tasks.whole_fallback_max_h", "int", 12, "work", min=1, max=100, reload="tick",
            owner="rigcore.split.whole_fallback (run_split: a plan refused only for the whole task's check runs as one room)",
            page={"section": "work", "widget": "stepper"}),
    # 2026-11-20 (owner, the review of the split rules): a task whose ONLY split reasons are 4..this many named source files and/or an `estimate_h` above
    # `tasks.split_above_h` up to `tasks.whole_first_max_h` gets ONE room on the strong lane first; it is cut only when that room's ladder ends. The scout's
    # file-count route the same. Off: such a task is cut before its first room, as before. `rigcore.split.whole_first_why` is the one reader.
    Setting("tasks.whole_first", "bool", True, "work", reload="tick",
            owner="rigcore.split.whole_first_why (rig-autodispatch's picking; rigcore.scout.route)",
            page={"section": "work"}),
    Setting("tasks.whole_first_max_files", "int", 6, "work", min=4, max=12, reload="tick",
            owner="rigcore.split.whole_first_why (rig-autodispatch's picking; rigcore.scout.route)",
            page={"section": "work", "widget": "stepper"}),
    Setting("tasks.whole_first_max_h", "int", 12, "work", min=1, max=100, reload="tick",
            owner="rigcore.split.whole_first_why (rig-autodispatch's picking; rigcore.scout.route)",
            page={"section": "work", "widget": "stepper"}),
    # 2026-11-20 (owner): 15 stages were cut again only because their text named more than 3 source files, while a stage already touches at most 3. On: the
    # file count is no reason to cut a stage. Off: as before.
    Setting("tasks.stage_skips_file_count", "bool", True, "work", reload="tick",
            owner="rigcore.split.estimate (rig-autodispatch's picking, scout.triage, split.run_split)",
            page={"section": "work"}),
    # 2026-11-20 (owner): the shadow partition rule - when a split plan is made, its overlap (pairs of stages sharing a file, files in 3 or more stages) and
    # whether every stage has a check that is red on the base are written to the plan record with a "would keep whole" verdict. It gates nothing.
    Setting("tasks.partition_shadow", "bool", True, "work", reload="tick",
            owner="rigcore.split.plan_record (rig-autodispatch's picking: the plan record and its log line)",
            page={"section": "work"}),
    # A task file past this length is a survey, not a unit of work. Measured on the corpus: the files over 6000 words were `pie-js-02` (8905, whose own successor task says it describes a
    # codebase that no longer exists), `rig-host-32` (7790) and `rig-model-63` (9213) - none of them a thing a room can finish. `rigcore.common.taskready` is the one reader.
    Setting("tasks.max_words", "int", 6000, "work", min=500, max=100000, reload="tick",
            owner="rigcore.common.taskready (the readiness check's `too_long`; the dispatcher's judge_task reads the same rule)",
            page={"section": "work", "widget": "stepper"}),
    # 2026-11-02: 86 of 381 drafts were older than two weeks, the oldest 51 days; the Proposals page marks a draft older than this and filters by it.
    Setting("tasks.proposal_stale_days", "int", 30, "work", min=1, max=365, reload="read",
            owner="rigcore.panel.proposed (the Proposals page's stale mark and filter)",
            page={"section": "work", "widget": "stepper"}),
    # 2026-10-23: the readiness check guards every road INTO the queue, but a task already there (or put there by hand) is still picked. `shadow` only says and
    # counts what the check would hold (`last.json` `ready_shadow`); `on` holds it. Measure first, then switch.
    Setting("tasks.queue_check", "choice", "off", "operator", options=("off", "shadow", "on"), reload="tick",
            owner="rigcore.dispatcher.eligibility.judge_task (asks rigcore.common.taskready of a task already in the queue)",
            page={"section": "operator", "widget": "segmented"}),
    # 2026-11-09/10: CT 109 at load 18-28 for hours, the panel timed out; nothing lowered the work. The marks are PSI some avg60 in percent,
    # the highest of CPU and IO over CT 109, VM 105 and the hypervisor (measured that day: normal 3-10, the bad evening 15-38).
    Setting("load.governor", "choice", "on", "operator", options=("off", "shadow", "on"), reload="read",
            owner="rig-load-governor, every reading (rigcore.common.loadgov)", page={"section": "operator", "widget": "segmented"}),
    Setting("load.high_pct", "int", 20, "operator", min=1, max=100, reload="read",
            owner="rig-load-governor, every reading (rigcore.common.loadgov)", page={"section": "operator", "widget": "stepper"}),
    Setting("load.low_pct", "int", 8, "operator", min=0, max=99, reload="read",
            owner="rig-load-governor, every reading (rigcore.common.loadgov)", page={"section": "operator", "widget": "stepper"}),
    # 2026-11-10: the governor could pause rooms but not the test runs beside them - CT 109's pytest seats were a constant in rig/pt.py.
    Setting("tests.seats", "int", 2, "operator", min=1, max=2, reload="read",
            owner="CT 109's /root/pt.py (rig/pt.py) before each narrow, --affected, tier 3 or smoke run, through rigcore.common.loadgov.seat_count "
                  "(the load governor lowers it one seat a high reading, never under 1)",
            page={"section": "operator", "widget": "stepper"}),
    # 2026-10-18: nothing told the rig that an operator or an agent had taken a task by hand; a hold lapses by itself after this many hours (the longest is 72).
    Setting("holds.default_hours", "int", 4, "work", min=1, max=72, reload="read",
            owner="rigcore.common.holds (the panel's task `hold`, the MCP tool task_hold), read by every gate through parked.owner_hold_detail",
            page={"section": "work", "widget": "stepper"}),
    # A project opts out with `hygiene_autoclean: false` in its own entry and adds lines with `hygiene_junk: [...]` (the entry keeps extra fields).
    Setting("hygiene.autoclean", "bool", True, "work", reload="read", owner="rigcore.gate.hygiene.hygiene_clean_branch, at a room's ending",
            page={"section": "work"}),
    # Three pie-js stage rooms read a 3,058-line file whole and finished empty (2026-09-29); the gate only warns, 0 turns the warning off.
    Setting("hygiene.big_file_lines", "int", 600, "work", min=100, max=5000, also=(0,), reload="read",
            owner="rigcore.gate.hygiene.big_file_limit, at a room's ending",
            page={"section": "work", "widget": "stepper"}),
    # Audit 2026-11-25: the projects root collects `.agent-trees/` shots, `.salvage/` and unknown items; `rigcore.common.rootsweep` lists them (report only).
    Setting("projects.litter_min_age_days", "int", 7, "work", min=1, max=365, reload="read",
            owner="rigcore.common.rootsweep.sweep: how old a stale entry of the projects root must be to be listed (and removed, when the setting below is on)",
            page={"section": "work", "widget": "stepper"}),
    Setting("projects.litter_delete", "bool", False, "work", reload="read",
            owner="rigcore.common.rootsweep.sweep --apply: removes the stale entries it lists; off = report only, nothing is ever deleted",
            page={"section": "work"}),
    # Measured 2026-10-06: 1,159 of 12,155 room observations were over 6,000 characters. The trim was a pilot that served 20 of
    # 6,422 terminal commands; it is now the default and this is the way out. Read by obs-cap-guard.py in the canvas.
    Setting("rooms.trim_terminal_output", "bool", True, "work", reload="read", owner="the canvas hook obs-cap-guard.py, on every terminal command",
            page={"section": "work"}),
    # The fixed prompt prefix is ~15k tokens of a room's first call (docs/research/2026-10-13-repo-context-by-source.md). The A/B of the
    # trimmed system prompt is per profile (default: one) and of the on-demand rule sections is rig-wide; rig/prompt-prefix-ab.py reads both arms.
    # The defaults are repeated in canvas-workspace/rig-tools/room_prompt_switch.py (stdlib only, the canvas has no rigcore); a test pins them.
    Setting("rooms.lean_prompt_profiles", "text", "worker-lib", "work", max=200, reload="room",
            owner="the canvas launch patch (rig-tools/canvas_ui_tool.py `_apply_room_system_prompt`), on every room start",
            page={"section": "work"}),
    Setting("rooms.repo_context_on_demand", "bool", True, "work", reload="room",
            owner="the canvas patch of Skill.load (rig-tools/canvas_ui_tool.py `_apply_on_demand_sections`), on every room start",
            page={"section": "work"}),
    # `ai_command` (canvas-workspace/ai_command.py): one call to a small model with no room. Each counts against the room that
    # made it in the gateway's spend log; the cap is per room per UTC day.
    Setting("ai.room_daily_cap", "int", 30, "work", min=0, max=1000, reload="read", owner="ai_command, before every call",
            page={"section": "work", "widget": "stepper"}),
    Setting("ai.allow_paid", "bool", False, "work", reload="read", owner="ai_command, before every call",
            page={"section": "work"}),
    # The SDK's ConfirmRisky has no notion of a path, and its analyzer rates every `rm -rf` HIGH whatever the model wrote
    # (room 70993e8b waited 6 h on one inside its own worktree), so the bridge answers; rigcore.common.confine is the rule.
    Setting("rooms.auto_confirm_up_to", "choice", "medium", "work", reload="tick",
            options=("none", "low", "medium"),
            owner="the bridge, rigcore.canvas.auto_confirm, on every room that waits for confirmation",
            page={"section": "work", "widget": "segmented"}),
    Setting("project.level", "choice", "auto-review", scope="project", options=LEVELS, reload="read",
            owner="the bridge's review loop and merge policy, rig-autodispatch"),
    Setting("project.parallel_rooms", "int", _places.PARALLEL_DEFAULT, scope="project", reload="tick",
            min=_places.PARALLEL_MIN, max=_places.PARALLEL_MAX, owner="rigcore.common.places, rig-autodispatch"),
    Setting("project.priority", "int", 0, scope="project", reload="tick", min=-1000, max=1000,
            owner="rigcore.common.places.priority_of, rig-autodispatch rank()"),
    Setting("project.parallel_safe", "bool", False, scope="project", reload="tick",
            owner="rigcore.common.places, the canvas install guard"),
    # rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default: the reviewer that knows the exact fix gives it as a patch; with this on
    # the rig applies the small clean ones (findings and improvements) in a commit of its own, off only records what it would have applied. Stored only
    # when off: every project that has no such field reads on.
    Setting("project.review_fixes", "bool", True, scope="project", reload="read",
            owner="rigcore.review.patchapply, when a review round lands"),
    # Appended, never prepended, into `agent_context.system_message_suffix` - the one field the canvas already carries
    # into a room's system prompt on every request - and only in the create request itself, never written back.
    Setting("starting_instruction", "text", "", "work", max=TEXT_MAX, reload="room",
            page={"section": "dispatch"}),
    Setting("platform", "choice", "telegram", "notify",
            options=("telegram", "ntfy", "none"),
            page={"section": "messenger_where"}),
    Setting("notify_chat", "text", "", "notify", max=80,
            page={"section": "messenger_where", "kind": "choice", "choices_from": "notice_destinations"}),
    Setting("rig_topic", "text", "", "notify", max=40, owner="the panel, from the bridge's task-topics.json (`rig:topic`)"),
    _notice("notify_models"),
    _notice("notify_holds"),
    _notice("notify_rooms"),
    _notice("notify_reviews"),
    _notice("notify_worktrees"),
    _notice("notify_overseer"),
    _notice("notify_sites"),
    _notice("notify_updates"),
    _notice("notify_routing"),
    _notice("notify_infra"),
    _notice("notify_security"),
    Setting("quiet_hours", "bool", False, "notify",
            page={"section": "messenger_what"}),
    Setting("quiet_from", "time", "23:00", "notify",
            page={"section": "messenger_what", "placeholder": "23:00"}),
    Setting("quiet_to", "time", "08:00", "notify",
            page={"section": "messenger_what", "placeholder": "08:00"}),
    # Whether the rig runs the projects that import a changed library (`gate.consumers`). While it is not `on` the text a library room reads
    # says so (`prompts.consumers_rule`); only `on` may claim the rig proves the change on its consumers.
    Setting("consumer_checks", "choice", "off", "operator", options=("off", "shadow", "on"), reload="room",
            owner="rigcore.common.prompts (the library room's consumers sentence)",
            page={"section": "operator", "widget": "segmented"}),
    # rig-review-2026-10-27-a-finding-carries-its-fix: the most lines of a reviewer's patch the rig applies itself (whether it does is the project's
    # `project.review_fixes`).
    Setting("review.patch_max_lines", "int", 40, "operator", min=1, max=60, reload="read",
            owner="rigcore.review.patchapply: the most added plus removed lines of a patch the rig applies itself",
            page={"section": "operator", "widget": "stepper"}),
    # 2026-11-03 (task lifecycle plan, step A): 8 of 24 conflicts were only the task file, 3 named the task's own done/ file. On: the merge takes the base's
    # copy of task files and goes on, a task done on the base is closed as done, a moved base is a new failure, a branch the base outruns three times is one
    # owner card. Off: every conflict goes to a reconcile round as before.
    Setting("lifecycle.task_file_conflicts", "bool", True, "operator", reload="read",
            owner="rigcore.common.taskconflict (gate.landing, merge.squash, gate.refresh, common.cause, review.redgate)",
            page={"section": "operator"}),
    # Step B: the caps (rooms per version of the file, per day) are counters, and 3 of the 16 "gave up" cards were caps a dead room filled. On: a cap is a
    # wait of the rig's (its rig list, the operator digest after 7 days), counted over the rooms that worked; a park that no longer holds is not listed.
    # Off: the caps are owner parks, every opened room counts, every park entry is listed.
    Setting("lifecycle.caps_are_waits", "bool", True, "operator", reload="read",
            owner="rigcore.common.parked (_cap_hold, owner_hold_detail), common.cause.decide_end's callers, panel.states, common.parkclose.list_parks",
            page={"section": "operator"}),
    # Step C: 3 of 9 ladder parks had a green check on the room's head measured after the action-budget cut, and 8 of 16 cards were a burned stage of a
    # stage. On: at the budget edge an unmeasured head is measured once (green: no cut); a burned depth-2 stage re-cuts its PARENT once (per parent brief)
    # before the owner is asked. Off: the cut reads the record only, and a burned depth-2 stage parks for the owner at once.
    Setting("lifecycle.measure_at_budget_edge", "bool", True, "operator", reload="read",
            owner="rigcore.handover.end_over_action_budget (gate.check.check_gate_run once per room)",
            page={"section": "operator"}),
    Setting("lifecycle.parent_recut", "bool", True, "operator", reload="tick",
            owner="rigcore.common.parked.recut_state (owner_hold_detail, lanes.end_ladder), rig-autodispatch's picking (split.run_split recut)",
            page={"section": "operator"}),
    # 2026-11-11 (owner): a burned task is the owner's card only when the rig has no move left - after the re-cut, ONE room on the strongest free lane over
    # the floor of its size, once per version of the file. Off: the card comes at the ladder's end as before.
    Setting("lifecycle.final_attempt", "bool", True, "operator", reload="tick",
            owner="rigcore.common.parked.final_state (owner_hold_detail, lanes.end_ladder), panel.attemptlane.final_attempt_lane, panel.dispatching",
            page={"section": "operator"}),
    # 2026-11-20 (owner): a task room with no changed file is moved one rung up its ladder before it is ended, and given a fresh budget there; the calls it may
    # take before that are read from the merged rooms (the calls before their first changed file), held between a floor and a ceiling. The commit guard's
    # nudge is half of it. Too few merged rooms say it: the ceiling. The fresh budget is a share of the same reading, held between its own floor and ceiling;
    # a share of 0 switches nothing (the room is ended at once, as before).
    Setting("lifecycle.no_change_floor_calls", "int", 40, "operator", min=10, max=140, reload="read",
            owner="rigcore.handover.no_change_limit (the commit guard's rungs, supervise.stall.commit_progress_recover)",
            page={"section": "operator"}),
    Setting("lifecycle.no_change_ceiling_calls", "int", 100, "operator", min=10, max=140, reload="read",
            owner="rigcore.handover.no_change_limit (the commit guard's rungs, supervise.stall.commit_progress_recover)",
            page={"section": "operator"}),
    Setting("lifecycle.switch_fresh_percent", "int", 40, "operator", min=10, max=100, also=(0,), reload="read",
            owner="rigcore.handover.switch_fresh_calls (handover.switch_before_end)",
            page={"section": "operator"}),
    Setting("lifecycle.switch_fresh_floor_calls", "int", 20, "operator", min=5, max=140, reload="read",
            owner="rigcore.handover.switch_fresh_calls (handover.switch_before_end)",
            page={"section": "operator"}),
    Setting("lifecycle.switch_fresh_ceiling_calls", "int", 60, "operator", min=5, max=140, reload="read",
            owner="rigcore.handover.switch_fresh_calls (handover.switch_before_end)",
            page={"section": "operator"}),
    # 2026-11-20 (owner, the review of the split rules): the action budget, the commit guard's no-change limit and the test-stretch nudge are read from the merged
    # rooms of the room's own class - a whole task, a first-level stage, a deeper stage - each at its ceiling while its class has too few rooms. Off: pooled.
    Setting("lifecycle.budget_by_class", "bool", True, "operator", reload="read",
            owner="rigcore.handover.room_class (action_budget, no_change_limit, stretch_limit, switch_fresh_calls)",
            page={"section": "operator"}),
    # 2026-11-20 (owner, the first day of per-class budgets): a class's action budget has a FLOOR read from the POOLED merged rooms - this rank (percent) of
    # every class's merged rooms plus ACTION_BUDGET_MARGIN - so a class's own reading can only raise its budget, never take it under what the pooled budget
    # gave. Measured on CT 109, 14 days to 2026-11-20: stage p90+10% 128 (n=46, median 53, p95 130, max 252) against pooled 179 (n=96); all three first-level
    # stage cuts after the switch (02:00-11:38 UTC) were stall cuts at 88, 88 and 105 actions, under the pooled budget's 60% point (108); before it, stages
    # merged 86% (200/233) under the pooled budget. 0: no pooled floor, ACTION_BUDGET_FLOOR alone.
    Setting("lifecycle.budget_floor_whole", "int", 90, "operator", min=50, max=100, also=(0,), reload="read",
            owner="rigcore.handover.action_budget (handover.class_floor)", page={"section": "operator"}),
    Setting("lifecycle.budget_floor_stage", "int", 90, "operator", min=50, max=100, also=(0,), reload="read",
            owner="rigcore.handover.action_budget (handover.class_floor)", page={"section": "operator"}),
    Setting("lifecycle.budget_floor_deeper", "int", 90, "operator", min=50, max=100, also=(0,), reload="read",
            owner="rigcore.handover.action_budget (handover.class_floor)", page={"section": "operator"}),
    # 2026-11-20 (owner): stages of stages merged 51% (83 of 162) against 86% for first-level stages, and took 23 of 32 stall cuts. 1: a task is cut, a stage
    # whose ladder ends is parked (after its lane switch); 2: a stage is cut once more, as before.
    # 2026-11-20 (owner): under the one-cut bound a first-level stage reaches the paid last-chance rung only with the owner's yes on its card (`paid_consent`);
    # no answer within PAID_CONSENT_WAIT_S, a no, or a card that cannot be sent parks the stage. Off: the money rules alone decide, as for a stage of a stage.
    Setting("lifecycle.stage_paid_needs_consent", "bool", True, "operator", reload="read",
            owner="rigcore.common.ladder.consent_needed (money_rung; lanes.rotate_worker, lanes.paid_consent_gate, lanes.stuck_rung)",
            page={"section": "operator"}),
    # 2026-11-21 (owner): a stage ran three rooms in a row that changed no file, another was re-parked at 206 actions of 187. After this many rooms in a row that
    # changed no file or were cut by a budget with no green run, no room opens the same way: a task that can be cut is cut again with what each room tried, any other
    # is the owner's with a summary and a narrower brief to write. 0: off.
    Setting("lifecycle.dead_rooms_after", "int", 2, "operator", min=2, max=5, also=(0,), reload="tick",
            owner="rigcore.common.attempts.decide_attempts (parked.attempt_decision: the dispatcher, the ladder's end, the panel's attempt lane)", page={"section": "operator"}),
    Setting("lifecycle.cut_depth_max", "int", 1, "operator", min=1, max=2, reload="tick",
            owner="rigcore.common.ladder.cuttable (end_rung, money_rung: handover._end_burned, lanes.rotate_worker, parked.cut_state, split.run_split)",
            page={"section": "operator"}),
    # Step D2: 13 check_green_on_base cards were all files the rig wrote, 2,336 "proved nothing" base runs a week went to ~30 dead stages, 18 splits sat on
    # the owner for the plan's form. On: a rig-written file green on the base is closed as done; a check that proved nothing is measured once per base head
    # and its stage re-cut (an owner's file: one card); a split the rules refuse for form waits for the next rig version, never a person. Off: as before.
    Setting("lifecycle.who_fixes", "bool", True, "operator", reload="tick",
            owner="rigcore.dispatcher.eligibility.check_on_base, onbase.dispatch_verdict(once=), common.parked (owner_hold_detail), split.run_split(form_waits=), dispatcher.picking",
            page={"section": "operator"}),
    # 2026-11-03 (merge gate plan, steps 1-3). breaker.remeasure_red: the efi breaker tripped on a base test that is red on 9 of 16 base heads (a flap). On: a red
    # base after an automatic merge is measured once more and the baseline read again; trip only when the same new failure repeats. Off: the first look trips.
    Setting("breaker.remeasure_red", "bool", True, "operator", reload="read",
            owner="rigcore.merge.breaker (breaker_settle -> breaker_confirm)",
            page={"section": "operator"}),
    # 2026-11-05. breaker.ignore_flaky: the same efi test tripped the breaker again (merge af96b177) - red on 9 of 16 base heads, independent of merges. On: a failing
    # test red on any of the project's last 10 measured base heads (the head under judgement left out) is a known flaky one and never trips the breaker; it is named
    # once in a notice. Off: such a test trips as before.
    Setting("breaker.ignore_flaky", "bool", True, "operator", reload="read",
            owner="rigcore.merge.breaker (breaker_settle -> breaker_without_flaky)",
            page={"section": "operator"}),
    # rounds.reset_once: 80 of 192 round resets in 14 days repeated the same reset in the same room. On: a room is reset once per set of reasons; a repeat keeps the
    # head, goes on to review with the outside files named in the reviewer's brief. Off: every worse head is reset.
    Setting("rounds.reset_once", "bool", True, "operator", reload="read",
            owner="rigcore.gate.rounds.round_regression_check, rigcore.review.brief (guard_block)",
            page={"section": "operator"}),
    # rounds.scope_own_over_base: outside the task = the branch's own changes over the base minus the best round's files; docs/TASKS, prompts.PLAN_DIR and the hygiene
    # generated/junk set are never scope. Off: the two-dot round diff and the room's own task file only.
    Setting("rounds.scope_own_over_base", "bool", True, "operator", reload="read",
            owner="rigcore.gate.rounds (outside_task, worse_reasons)",
            page={"section": "operator"}),
    # 2026-11-04 (room efficiency plan, step 3): 52 refused rounds, ~40 rooms / 4.1 k calls ended `done` over a red gate. On: one refusal of a `done` ends the room as
    # `partial` and `cause.decide_end` decides what follows. Off: the room is told once and tries again (`done_refused` round).
    Setting("rooms.done_refusal_terminal", "bool", False, "operator", reload="read",
            owner="rigcore.review.claim.reject_done_over_bad_run",
            page={"section": "operator"}),
    # 2026-11-04 (merge gate plan, steps 4-5). gate.on_read: a published refusal was re-asked only on events or by its words, so 030d9a39 said "done, but no
    # acceptance quote" for days after the problem was gone, green and strongly approved. On: the gate's inputs are kept beside its answer (`merge_inputs`);
    # a refusal whose inputs moved is asked again by the bridge and read as no answer meanwhile. Off: a refusal is asked again only for the codes the rig
    # measures itself (`policy.REMEASURABLE_CODES`). The gate codes (no `blocked` for a `done`) and the readers of codes hold either way.
    Setting("gate.on_read", "bool", True, "operator", reload="read",
            owner="rigcore.common.mergecode.published_stale (merge.policy.refusal_due_again, republish_unpublished_gates; common.refusal.refusal_gate)",
            page={"section": "operator"}),
    # review.green_suite: 90 of 587 review rounds read a head whose suite was red; 56 such approvals could never merge. On: no review starts on a head
    # whose suite is red at that head (a stage 0 and the stuck-room escape aside), and a green task check over a red suite gets the red-gate round.
    # Off: the task check alone decides.
    Setting("review.green_suite", "bool", True, "operator", reload="read",
            owner="rigcore.gate.check.red_at_head (review.start.review_refused, goal-watch), common.cause.red_gate_reason",
            page={"section": "operator"}),
    Setting("theme", "choice", "system", "look", scope="browser",
            options=("dark", "light", "system"),
            page={"section": "appearance"}),
    Setting("density", "choice", "comfortable", "look", scope="browser",
            options=("comfortable", "compact"),
            page={"section": "appearance"}),
    Setting("lang", "choice", "uk", "look", options=_LANGS,
            page={"section": "appearance"}),
    Setting("refresh", "int", 60, "look", scope="browser", min=15, max=900, also=(0,),
            page={"section": "appearance"}),
    Setting("filter", "choice", "open", "look",
            options=("open", "merged", "noBranch", "all"),
            page={"section": "appearance"}),
    Setting("demos.idle_minutes", "int", 30, "operator", min=1, max=1440,
            owner="demo-idle: sleep project apps when there is no active work"),
)
BY_KEY = {item.key: item for item in SETTINGS}
RESERVED = ("projects", "history", "sync_units", "sync_projects", "sync_ignore", "base_pins")


# ------------------------------------------------------------------------------------------------ reading
def _path():
    return STORE if os.path.exists(STORE) else STORE_RO


def read_store():
    """The whole store, re-read only when the file changed; a half-written or unreadable file keeps the last good one."""
    path = _path()
    try:
        info = os.stat(path)
    except OSError:
        return {}
    stamp = (info.st_mtime_ns, info.st_size, info.st_ino)
    if _CACHE["path"] != path or _CACHE["stamp"] != stamp:
        found, status = _fs.read_status(path, {}, dict)
        if status != "ok":
            return _CACHE["data"]
        _CACHE.update(path=path, stamp=stamp, data=found)
    return _CACHE["data"]


def projects():
    """Every project's own entry as stored: a level string, or a dict with level, parallel_rooms, parallel_safe, priority, review_fixes."""
    found = read_store().get("projects")
    return found if isinstance(found, dict) else {}


def check(setting, value):
    """(True, the value as the setting's own type) or (False, why not)."""
    kind = setting.kind
    if kind == "choice":
        return (True, str(value)) if str(value) in setting.allowed() else (False, "not one of " + ", ".join(setting.allowed()))
    if kind in ("int", "float"):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return False, "not a number"
        try:
            number = float(value) if kind == "float" else int(float(value))
        except (ValueError, OverflowError):
            return False, "not a number"
        if kind == "int" and isinstance(value, (float, str)) and float(value) != number:
            return False, "not a whole number"
        if number not in setting.also and not ((setting.min is None or setting.min <= number)
                                               and (setting.max is None or number <= setting.max)):
            return False, "outside %s..%s" % (setting.min, setting.max)
        return True, number
    if kind == "bool":
        return (True, value) if isinstance(value, bool) else (False, "not true or false")
    if kind == "text":
        if not isinstance(value, str):
            return False, "not text"
        return (True, value) if len(value) <= (setting.max or TEXT_MAX) else (False, "longer than %d characters" % (setting.max or TEXT_MAX))
    if kind == "time":
        return (True, str(value).strip()) if _TIME.match(str(value).strip()) else (False, "HH:MM, 24-hour")
    if kind == "ids":
        if not isinstance(value, list) or not all(isinstance(one, str) and one.isdigit() for one in value):
            return False, "a list of digit strings"
        return True, value
    return False, "unknown kind " + kind


def _project_value(setting, entry):
    if setting.key == "project.parallel_rooms":
        return _places.parallel_of(entry)[0]
    if setting.key == "project.parallel_safe":
        return _places.parallel_of(entry)[1]
    if setting.key == "project.priority":
        return _places.priority_of(entry)
    if setting.kind == "bool":                 # a flag the entry keeps by its own name (`review_fixes`), the default when it is not a bool there
        found = entry.get(setting.key.split(".", 1)[1]) if isinstance(entry, dict) else None
        return found if isinstance(found, bool) else setting.default
    level = entry.get("level") if isinstance(entry, dict) else entry
    return level if level in setting.allowed() else setting.default


def project_entry(project, policy=None):
    """(level, parallel rooms, parallel-safe) of one project out of `policy` (the store's own by default)."""
    entry = (projects() if policy is None else policy).get(project)
    return tuple(_project_value(BY_KEY["project." + name], entry) for name in ("level", "parallel_rooms", "parallel_safe"))


def dispatch_level(project, policy=None):
    """The level rig-autodispatch goes by: a project nobody LISTED is `off` - the dispatcher opens no room there by itself (the owner
    works on five projects; the default `auto-review` gave components/poster-gen 8 rooms nobody asked for, 2026-10-06). A listed
    project has its own level. This is ONLY about who starts rooms: a room someone starts by hand in an unlisted project behaves as
    always (`project.level`'s default, `auto-review`: fix rounds, hygiene, sweeps), and `records.project_policy` still says so."""
    listed = projects() if policy is None else policy
    return project_entry(project, listed)[0] if project in listed else "off"


def get(key, project=None):
    """The value in force: the store's if it is valid for the key, else the default. Never `os.environ`."""
    setting = BY_KEY[key]
    if setting.scope == "project":
        return _project_value(setting, projects().get(project))
    stored = read_store().get(key)
    ok, value = check(setting, stored) if key in read_store() else (False, None)
    return value if ok else setting.default


def quiet_window():
    """`(from, to)` as `HH:MM` strings while quiet hours are switched on, else None. The one reading of the three keys,
    so a caller carries no quiet-hours default of its own."""
    return (get("quiet_from"), get("quiet_to")) if get("quiet_hours") else None


def notice_enabled(category):
    """False only when the owner switched this category's notices off (`notify_<category>`); a category the registry
    does not list is on."""
    key = "notify_" + str(category)
    return get(key) if key in BY_KEY else True


def values():
    """Every rig-wide key with the value in force."""
    return {item.key: get(item.key) for item in SETTINGS if item.scope != "project"}


def history(limit=HISTORY_MAX):
    """The newest changes first."""
    found = read_store().get("history")
    return list(reversed(found if isinstance(found, list) else []))[:limit]


def needs_confirm(key, value):
    """The sentence the page asks before saving this value, or ""."""
    setting = BY_KEY[key]
    if not setting.confirm_uk or setting.confirm_at is None:
        return ""
    over = value > setting.confirm_at if setting.kind in ("int", "float") else value == setting.confirm_at
    return setting.confirm_uk.replace("{value}", str(value)) if over else ""


# ------------------------------------------------------------------------------------------------ writing
def _save(store):
    """One atomic replace, mode 0644. A directory (not a file) is what a container mounts, so this survives it."""
    _fs.write_json(STORE, store, mode=0o644, keep=False, ensure_ascii=False, indent=1)


def _with_project_field(setting, entry, value):
    """The project's stored entry after one field changed, in the shape rig has always kept it: nothing at all when
    every field is at its default, the bare level when only the level differs, else a dict."""
    level, rooms, safe = project_entry(None, {None: entry})
    optional = {"priority": 0, "review_fixes": BY_KEY["project.review_fixes"].default}     # stored only when not the default
    now = {"level": level, "parallel_rooms": rooms, "parallel_safe": safe, "priority": _places.priority_of(entry),
           "review_fixes": _project_value(BY_KEY["project.review_fixes"], entry)}
    now[setting.key.split(".", 1)[1]] = value
    extra = {k: v for k, v in entry.items() if k not in now} if isinstance(entry, dict) else {}
    for name, default in optional.items():
        if now[name] == default:
            del now[name]                      # a project without one keeps the shape it always had
    bare = not extra and not set(now) & set(optional)
    if bare and (now["level"], now["parallel_rooms"], now["parallel_safe"]) == tuple(
            BY_KEY[k].default for k in ("project.level", "project.parallel_rooms", "project.parallel_safe")):
        return None
    if bare and now["parallel_rooms"] == _places.PARALLEL_DEFAULT and not now["parallel_safe"]:
        return now["level"]
    return dict(extra, **now)


@contextlib.contextmanager
def _locked():
    """The store's writer lock: one writer at a time across processes (the panel, a patch), no lock file left in the
    directory a container mounts."""
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    with _fs.dir_lock(STORE):
        yield


def write(changes, who, project=None):
    """Validate every change, write the ones that differ in one atomic replace, record each in `history`.

    Returns (changed, refused): both `{key: value or why}`. A refused key never stops the others. A project-scope
    key needs `project`. A store that cannot be locked or written is a refusal under "the file", never a crash.
    """
    try:
        return _write(changes, who, project)
    except (OSError, TimeoutError) as error:
        return {}, {"the file": str(error)[:120]}


def _write(changes, who, project=None):
    """Validate every change, write the ones that differ in one atomic replace, record each in `history`.

    Returns (changed, refused): both `{key: value or why}`. A refused key never stops the others. A project-scope
    key needs `project`.
    """
    changed, refused = {}, {}
    with _locked():
        store = dict(read_store())
        store["projects"] = dict(projects())
        trail = list(store.get("history") or [])
        for key, value in (changes or {}).items():
            setting = BY_KEY.get(key)
            if setting is None:
                refused[key] = "no such setting"
                continue
            ok, value = check(setting, value)
            if not ok:
                refused[key] = value
                continue
            if setting.scope == "project":
                if not project:
                    refused[key] = "which project?"
                    continue
                was = get(key, project)
                entry = _with_project_field(setting, store["projects"].get(project), value)
                if entry is None:
                    store["projects"].pop(project, None)
                else:
                    store["projects"][project] = entry
            else:
                was = get(key)
                store[key] = value
            if was == value:
                continue
            changed[key] = value
            trail.append(dict(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), who=str(who)[:20], key=key,
                              was=was, now=value, **({"project": project} if setting.scope == "project" else {})))
        if changed:
            store["history"] = trail[-HISTORY_MAX:]
            try:
                _save(store)
            except OSError as error:
                return {}, dict(refused, **{"the file": str(error)[:120]})
    return changed, refused


MEMBERS = ("sync_units", "sync_projects", "sync_ignore")     # reserved members a module owns in full (rigcore.common.projectsource reads them)


def put_members(values, who):
    """Replace whole reserved members (`MEMBERS`: the sync registry and the global ignore list) in one atomic write under the store's lock; a
    value of None removes the member. Each change is one `history` line with the member's name, never its value. "" when written, else why not."""
    try:
        with _locked():
            store = dict(read_store())
            trail = list(store.get("history") or [])
            for name, value in (values or {}).items():
                if name not in MEMBERS:
                    return "no such member: %s" % name
                if store.get(name) == value:
                    continue
                if value is None:
                    store.pop(name, None)
                else:
                    store[name] = value
                trail.append({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "who": str(who)[:20], "key": name, "was": "", "now": "changed"})
            store["history"] = trail[-HISTORY_MAX:]
            _save(store)
    except (OSError, TimeoutError) as error:
        return str(error)[:120]
    return ""


def valid_project_key(project):
    """Whether `project` may key a record in this store (a `BASE_PINS` entry): a non-empty name without whitespace or
    a NUL (the rig's own project names, which may carry a `/`). The ONE keying rule of the store: `base_pin_cas`
    (below) applies it to what it is asked to write, and `rigcore.common.basepinstore` applies the same rule to what
    it reads, so a name the store cannot hold cannot be written and cannot be misread as an unpinned project either."""
    return isinstance(project, str) and bool(project) and "\x00" not in project and not any(c in project for c in " \t\n\r")


def base_pin_cas(project, branch, expected_revision, who):
    """The one narrow compare-and-set of `BASE_PINS` (design 2026-11-27, project base branch and sync health): set one
    project's pin record, or mark it unpinned when `branch` is None. `rigcore.common.basepinstore` is its one owner;
    nothing else in the rig writes this member.

    The store is read fresh under the writer lock - the last-good cache of `read_store()` is deliberately not asked,
    so a damaged store can never be read as empty or as pinned. Refusals, each with the store left exactly as found:
    a name that cannot key a record (the shared `valid_project_key` rule above, the one the reader applies too),
    the store missing / corrupt / unreadable, the member or the project's record malformed, a branch that is not a
    name, a `expected_revision` that is not a number 0 or up, and "stale" when it is not the revision the store holds
    (a project without a record stores 0). The same branch at the same revision, and an unpin of an already-unpinned
    project, are no-ops (nothing written, no history line); every other landing is one atomic replace of the whole
    store and one `history` line (`was`/`now` are the branch names, never a commit, plus the project).

    The revision is MONOTONIC per project: 0 only while the project has never had policy, and from the first pin on
    it only grows - a pin and an unpin each bump it by one, and an unpin writes the unpinned tombstone (branch "")
    rather than deleting the record. Deleting would reset the revision, and a stale preview or guard that saw the
    pin at revision 1 could ride an unpin and a re-pin back onto a record at revision 1 again (the ABA). Returns
    ("", the revision now stored) or (why, None).
    """
    try:
        with _locked():
            if not valid_project_key(project):
                return "no such project", None
            store, status = _fs.read_status(_path(), {}, dict)
            if status != "ok":
                return "the settings store is %s" % status, None
            held = store.get(BASE_PINS)
            if held is not None and not isinstance(held, dict):
                return "base_pins is malformed", None
            held = held or {}
            record = held.get(project)
            if record is not None and (not isinstance(record, dict) or set(record) != {"branch", "revision"}
                                       or not isinstance(record.get("branch"), str)
                                       or isinstance(record.get("revision"), bool) or not isinstance(record.get("revision"), int)
                                       or record["revision"] < 1):
                return "the pin for %s is malformed" % project, None
            if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 0:
                return "not a revision", None
            if branch is not None and (not isinstance(branch, str) or not branch):
                return "not a branch", None
            revision = record["revision"] if record is not None else 0
            if expected_revision != revision:
                return "stale", None
            if branch is None and (record is None or record["branch"] == ""):
                return "", revision                       # already unpinned (or never had policy): nothing to do
            if branch is not None and record is not None and record["branch"] == branch:
                return "", revision                        # the same branch at the same revision: nothing to do
            was = record["branch"] if record is not None else ""
            held[project] = {"branch": branch or "", "revision": revision + 1}   # an unpin writes the tombstone (branch "")
            store[BASE_PINS] = held
            trail = list(store.get("history") or [])
            trail.append(dict(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), who=str(who)[:20], key=BASE_PINS,
                              was=was, now=branch or "", project=project))
            store["history"] = trail[-HISTORY_MAX:]
            _save(store)
            return "", revision + 1
    except (OSError, TimeoutError) as error:
        return str(error)[:120], None


def list_project(project, level, who):
    """Record `project` in the store at `level` even when that is the default, which `write` never stores. A project
    nobody LISTED is not dispatched to (`dispatch_level`), so a project that runs on the default has to be listed by
    name. A project that already has an entry, in any shape, is left exactly as it is. Returns True when it wrote."""
    with _locked():
        store = dict(read_store())
        listed = dict(projects())
        if project in listed or level not in BY_KEY["project.level"].allowed():
            return False
        listed[project] = level
        trail = list(store.get("history") or [])
        trail.append(dict(at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), who=str(who)[:20], key="project.level",
                          was=BY_KEY["project.level"].default, now=level, project=project))
        _save(dict(store, projects=listed, history=trail[-HISTORY_MAX:]))
    return True


def undo(key, who, project=None):
    """Put back what the newest change to `key` (of `project`) replaced; (changed, refused) as `write`."""
    for entry in history():
        if entry.get("key") == key and entry.get("project") == project:
            return write({key: entry["was"]}, who, project)
    return {}, {key: "nothing to undo"}
