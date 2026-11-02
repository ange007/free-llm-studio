"""rig-bridge-2026-11-02-after-an-unclean-host-stop-the-rig-resumes-where-it-stood.

serv1 stopped uncleanly on 2026-11-01 (power or network). CT 109's journal: boot -2 ends 15:19:13 UTC, boot -1 runs 15:24:00-17:15:44, boot 0 starts
2026-11-02 08:46:38. Room fac0a94c (vbb-dx-docs-drift-readme-projectmap-examples-s5-...) made its last action at 15:18:04; the canvas came up with the
host and wrote `execution_status: error` at 15:24:20 - no AgentErrorEvent, no ConversationErrorEvent. Every reader took that for the room's own
failure: the panel carded it "ended in an error and the rig does not retry it", the dispatcher let its project go after "6 h" that ran across the
fifteen hours the host was off, the outcome audit recorded a failure ("error -> unclassified"), and nothing resumed it. The gateway's config store
(/etc/litellm/.git on 104) was left with empty objects and HEAD on an empty commit, and `litellm-snapshot` failed on "could not parse HEAD" until a
person moved master back by hand. Boot-time units failed and waited for a person (litellm-config-backup before pmxcfs answered, model-outcomes
out of time on its first pass).

(1) the host's end of a room is read once (`common.hoststop` + `common.lastevent`), resumed once, and counted as nothing - no failure, no stall, no
silence, no attempt; (2) a broken git store goes back to its last whole commit by its writer (`common.gitstore`, run before `litellm-snapshot`);
(3) the boot-time units wait for what they need and retry. Tier 1: no network; git runs on local temporary repositories.
"""
import configparser
import importlib.util
import json
import os
import subprocess
import time
import types

import conftest
from rigcore.common import gitstore, hoststop, infraend, lastevent, places, scrub, stale

E = hoststop.stamp_epoch
BOOTS = [(E("2026-10-25T22:56:18"), E("2026-11-01T13:33:48")), (E("2026-11-01T13:59:37"), E("2026-11-01T15:19:13")),
         (E("2026-11-01T15:24:00"), E("2026-11-01T17:15:44")), (E("2026-11-02T08:46:38"), E("2026-11-02T10:27:06"))]
ERROR_AT = E("2026-11-01T15:24:20")
CID = "fac0a94c31ff497abb64c71ad5f402c3"


def _state(key, value, at):
    return {"kind": "ConversationStateUpdateEvent", "source": "environment", "key": key, "value": value, "timestamp": at}


def _fac0a94c():
    """Its events as the canvas serves them (newest first), cut to what a reader sees."""
    return [_state("tags", {"task": "vbb-dx-docs-drift"}, "2026-11-02T08:52:54.1"),
            _state("goal", {"status": "interrupted", "iteration": 0}, "2026-11-01T16:30:50.3"),
            _state("agent", {}, "2026-11-01T16:30:50.2"),
            _state("goal", {"status": "running", "iteration": 0}, "2026-11-01T16:30:50.1"),
            _state("execution_status", "error", "2026-11-01T15:24:20.5"),
            _state("stats", {}, "2026-11-01T15:18:04.9"),
            {"kind": "HookExecutionEvent", "source": "hook", "timestamp": "2026-11-01T15:18:05.4"},
            {"kind": "ObservationEvent", "source": "environment", "timestamp": "2026-11-01T15:18:05.1"},
            {"kind": "ActionEvent", "source": "agent", "timestamp": "2026-11-01T15:18:04.6"},
            {"kind": "HookExecutionEvent", "source": "hook", "timestamp": "2026-11-01T15:18:04.2"}]


def _record(boots=BOOTS, now=E("2026-11-02T09:00:00")):
    """The devtools host's record, written where this test's `RIG_HOST_STOPS` points (conftest gives every test its own)."""
    record = hoststop.fold_boots({}, boots, now=now)
    with open(os.environ["RIG_HOST_STOPS"], "w", encoding="utf-8") as handle:
        json.dump(record, handle)
    return record


def _infra_fault(events):
    spec = importlib.util.spec_from_file_location("infra_fault_host_stop", conftest.INFRA_FAULT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.recent_events = lambda cid, canvas=None, timeout=0: events
    module.restart_times = lambda path=None: []
    return module


# ------------------------------------------------------------------------------------------------ (1) the one reading

def test_the_record_holds_every_boot_as_a_start_and_every_gap_as_down_time():
    record = _record()
    assert E("2026-11-01T15:24:00") in hoststop.starts(record)
    assert (E("2026-11-01T17:15:44"), E("2026-11-02T08:46:38")) in hoststop.down(record)
    assert len(hoststop.down(record)) == 3
    text = json.dumps([{"first_entry": int(a * 1e6), "last_entry": int(b * 1e6)} for a, b in BOOTS])
    assert hoststop.journal_boots(text) == BOOTS


def test_the_canvas_error_written_at_its_start_over_a_room_mid_turn_is_the_hosts_end():
    _record()
    event = lastevent.last_event(_fac0a94c())
    assert event["kind"] == "ConversationErrorEvent" and event["code"] == hoststop.HOST_STOP
    assert event["classification"]["retryable"] is True
    assert scrub.fail_kind("%s %s" % (event["code"], event["detail"])) == "restart"
    assert infraend.infra_error(event["code"], event["detail"]) == (True, "restart")
    assert _infra_fault(_fac0a94c()).infra_fault(CID) == (True, hoststop.HOST_STOP), "the breaker, the auto-resume and model-outcomes read this"


def test_without_a_start_on_record_or_with_an_error_of_its_own_it_is_not_the_hosts():
    events = _fac0a94c()
    assert lastevent.last_event(events)["kind"] == "ObservationEvent", "no record: read as before"
    _record()
    own = dict(kind="ConversationErrorEvent", code="LLMTimeoutError", detail="timed out", timestamp="2026-11-01T15:18:30")
    assert lastevent.last_event(events[:5] + [own] + events[5:]) is own, "the room's own error after its last action is its own"
    late = events[:4] + [_state("execution_status", "error", "2026-11-01T16:24:20")] + events[5:]
    assert lastevent.last_event(late)["kind"] == "ObservationEvent", "an error written an hour after the start is not the start's"
    after = [{"kind": "ActionEvent", "source": "agent", "timestamp": "2026-11-01T15:24:10"}] + events[4:]
    assert lastevent.last_event([events[4]] + after)["kind"] == "ActionEvent", "it acted after the start: the error is not the host's"
    moved = [_state("execution_status", "running", "2026-11-02T09:40:00")] + events
    assert lastevent.last_event(moved) is None, "resumed: nothing to read"


def _row(**extra):
    return dict({"cid": CID, "status": "error", "project": "components/vue-block-builder", "task": "vbb-dx-docs-drift", "fail_code": hoststop.HOST_STOP,
                 "fail_kind": "restart", "fail_retryable": True, "last_step": ERROR_AT, "updated": "2026-11-02T08:52:54"}, **extra)


def test_it_is_resumed_once_from_where_it_stood(canvas_lane_follow):
    _record()
    module = canvas_lane_follow
    module.infra_fault = _infra_fault(_fac0a94c())
    module.req = lambda path, method="GET", body=None: {"items": [{"id": CID, "execution_status": "error", "tags": {"task": "vbb-dx-docs-drift"}}]}
    module.tell = lambda text, room="": None
    runs = []
    module._run_room = lambda cid: runs.append(cid) or {"ok": True}
    guard = {"usable_lanes": ["code"], "recommended_unfit": False, "paused_until": 0}
    known = {}
    assert module.resume_infra_error_rooms(guard, known) == [(CID[:8], "vbb-dx-docs-drift", hoststop.HOST_STOP)]
    # the room runs again: its newest state is `running` and it acts, so the host's end is behind it and nothing resumes it a second time
    module.infra_fault = _infra_fault([{"kind": "ActionEvent", "source": "agent", "timestamp": "2026-11-02T09:41:00"},
                                       _state("execution_status", "running", "2026-11-02T09:40:00")] + _fac0a94c())
    module.resume_infra_error_rooms(guard, known)
    assert runs == [CID], "resumed once, through the panel's own `run` of the same room: no new room, so no attempt"
    # the dispatcher keeps it first in line for a lane meanwhile (its project held, new rooms after it)
    assert [w["cid"] for w in stale.transient_waiting([_row()], now=E("2026-11-02T09:30:00"))] == [CID]


def test_neither_the_error_nor_the_down_time_counts_against_it(tmp_path, monkeypatch):
    _record()
    from test_rigcore_dispatcher import _load
    _ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["optional"], "infra_fault", _infra_fault(_fac0a94c()))
    bad, why = mods["rooms"].room_ended_badly("components/vue-block-builder", {"cid": CID, "status": "error"})
    assert bad is False and hoststop.HOST_STOP in why, "the failure breaker"
    failures = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "room-failures"),
                                               "room_failures_host_stop", {})
    oldest_first = list(reversed(_fac0a94c()))
    meta = {"status": "error", "task": "vbb-dx-docs-drift", "project": "components/vue-block-builder"}
    assert failures.build_record(CID, meta, {}, oldest_first, None, None, {}, {}) is None, "the failure digest records nothing"
    # the same room on a fresh host stop: the pages say the rig resumes it, not that it gave up
    from rigcore.panel import states
    fresh = _row(last_step=time.time() - 600)
    task = {"id": "vbb-dx-docs-drift", "boxes": 0, "todo": 0, "blocked_on": "", "depends_on": "", "owner_hold": None}
    answer = states.task_state(task, fresh)
    assert (answer["state"], answer["reason"]["code"], answer["next_actor"]) == ("waiting", "resuming", "rig")
    assert states.room_state(fresh)["reason"]["code"] == "resuming"


def test_down_time_is_not_silence(tmp_path, monkeypatch):
    _record()
    now = E("2026-11-02T09:30:00")                       # 18.1 h after the error by the wall clock, 2.6 h of it with the host up
    assert 2.5 * 3600 < hoststop.quiet_age(ERROR_AT, now) < 2.7 * 3600
    assert not places.stale({}, ERROR_AT, now), "a silent room keeps its place: HOLD_SILENT_MIN counts up time"
    assert stale.error_hold_left_h(_row(), now) > 3, "an errored room the restart stopped holds its project ERROR_HOLD_H of up time"
    assert stale.error_hold_left_h(_row(fail_kind="timeout"), now) == 0, "a plain transient error keeps its short hold"
    assert stale.resumes_itself(_row(), now) and not stale.resumes_itself(_row(), E("2026-11-02T14:00:00"))
    # the stall guard and every nudge read silence through `event_age`: an event 4 h old with 2 h of down time between is 2 h silent
    import rigcore.supervise.nudges as nudges
    real = time.time()
    monkeypatch.setenv("RIG_HOST_STOPS", str(tmp_path / "host-stops-now.json"))
    _record(boots=[(real - 30 * 3600, real - 3 * 3600), (real - 1 * 3600, real)], now=real)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(real - 4 * 3600))
    assert 1.9 * 3600 < nudges.event_age(stamp) < 2.1 * 3600


def test_the_canvas_restart_pause_reads_the_same_starts(canvas_lane_follow):
    """canvas-lane-follow's own docker read of the canvas start is gone: a pause near ANY start on record (not only the container's latest) is read."""
    assert not hasattr(canvas_lane_follow, "canvas_started_at") and hasattr(canvas_lane_follow, "_hoststop")
    _record()
    assert hoststop.start_near(E("2026-11-01T15:30:00")) == E("2026-11-01T15:24:00")
    assert hoststop.start_near(E("2026-11-01T16:30:00")) is None


# ------------------------------------------------------------------------------------------------ (2) a broken git store

def _git(repo, *args):
    done = subprocess.run(["git", "-c", "safe.directory=*", "-c", "user.email=rig@localhost", "-c", "user.name=rig", "-C", str(repo)] + list(args),
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _store(tmp_path):
    repo = tmp_path / "litellm"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "master")
    (repo / "config.yaml").write_text("a: 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "snapshot 1")
    whole = _git(repo, "rev-parse", "HEAD")
    (repo / "config.yaml").write_text("a: 2\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "snapshot 2")
    broken = _git(repo, "rev-parse", "HEAD")
    (repo / "config.yaml").write_text("a: 3\n", encoding="utf-8")       # what a guard wrote since: the next snapshot's to commit
    return repo, whole, broken


def _empty(repo, sha):
    path = repo / ".git" / "objects" / sha[:2] / sha[2:]
    os.chmod(str(path), 0o644)
    path.write_bytes(b"")


def test_a_store_whose_head_commit_a_crash_emptied_goes_back_to_its_last_whole_commit(tmp_path, monkeypatch):
    repo, whole, broken = _store(tmp_path)
    assert gitstore.repair(str(repo), keep_dir=str(tmp_path / "keep")) == (True, ""), "a whole store is left alone"
    _empty(repo, broken)
    assert "empty object" in gitstore.damaged(str(repo))
    said = []
    ok, line = gitstore.repair(str(repo), keep_dir=str(tmp_path / "keep"), log=said.append)
    assert ok and said == [line] and whole[:12] in line and "working files untouched" in line
    assert _git(repo, "rev-parse", "HEAD") == whole
    assert (repo / "config.yaml").read_text(encoding="utf-8") == "a: 3\n", "the working files are never touched"
    assert len(os.listdir(str(tmp_path / "keep"))) == 1, "a tarball of .git is kept"
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "snapshot 3")                    # the writer's next commit works again
    assert gitstore.damaged(str(repo)) == ""


def test_an_emptied_head_file_names_its_branch_again(tmp_path):
    repo, whole, broken = _store(tmp_path)
    _empty(repo, broken)
    (repo / ".git" / "HEAD").write_bytes(b"")
    ok, _line = gitstore.repair(str(repo), keep_dir=str(tmp_path / "keep"), log=lambda line: None)
    assert ok and _git(repo, "rev-parse", "HEAD") == whole and _git(repo, "symbolic-ref", "HEAD") == "refs/heads/master"


def test_the_gateway_store_is_repaired_before_every_snapshot_and_the_ship_lays_both_files():
    dropin = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "systemd", "rig-dropins", "litellm-snapshot.service.d", "20-git-store-repair.conf")
    with open(dropin, encoding="utf-8") as handle:
        assert "ExecStartPre=/usr/bin/python3 /usr/local/lib/free-llm/gitstore.py repair /etc/litellm" in handle.read()
    ship = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "rig", "rig-ship"), "rig_ship_gitstore", {})
    prefix = "devtools-stacks/"
    assert [(t.host, t.live) for t in ship.resolve(prefix + "rig-core/rigcore/common/gitstore.py").targets] == [("104", "/usr/local/lib/free-llm/gitstore.py")]
    assert [(t.host, t.live) for t in ship.resolve(prefix + "systemd/rig-dropins/litellm-snapshot.service.d/20-git-store-repair.conf").targets] == [
        ("104", "/etc/systemd/system/litellm-snapshot.service.d/20-git-store-repair.conf")]


# ------------------------------------------------------------------------------------------------ (3) the units a boot starts

def _unit(name):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", name), encoding="utf-8")
    return parser


def test_the_units_a_boot_starts_wait_for_what_they_need_and_retry():
    backup = _unit("litellm-config-backup.service")
    assert {"pve-cluster.service", "pve-guests.service"} <= set(backup["Unit"]["After"].split()), "pct exec needs pmxcfs and the guests"
    for unit in (backup, _unit("model-outcomes.service")):
        assert unit["Service"]["Restart"] == "on-failure" and unit["Service"]["RestartSec"]
        assert int(unit["Unit"]["StartLimitBurst"]) >= 2, "bounded: a pass that keeps failing still reaches the failure hook"
