"""`rigcore.common.measurejob` - a long measurement runs OUTSIDE the dispatcher's tick.

rig-autodispatch is a oneshot unit with `TimeoutStartSec=420`; a whole e2e suite measured on the base takes 10-16 minutes
(`onbase.WHOLE_E2E_TIMEOUT_S`), so run inline it killed the tick (docs/research/2026-10-14-role-contracts.md, P5). The tick instead starts a JOB
for (project, base head, command, expected result) when none is on record, and reads its result on later ticks; the task is held as "measuring
on base" until the result is there.

A job is one small JSON file `<jobs dir>/<key>.json` (`spec`, `started`, then `result` when it ends) and one transient-style systemd unit
`rig-measure-job@<key>.service` (`systemd/rig-measure-job@.service`, `ExecStart=rig-autodispatch --measure-job <key>`), the same shape as
`goal-watch-job@.service`. The job takes no seat of its own: the run goes through the same ServerKit runner (`sk-run`) as every other
measurement, which already queues on the host's heavy lock and its e2e seats (`slotenv.e2e_seat_acquire`), so a measurement here waits for a
seat exactly like a room's own e2e run does.

Host-safe, no model. The launcher is a parameter, so a test starts nothing.
"""
import hashlib
import os
import subprocess
import time

import rigcore.common.filestore as _fs

JOBS_DIR = os.environ.get("RIG_MEASURE_JOBS", "/var/lib/rig-autodispatch/measure-jobs")
JOB_UNIT = "rig-measure-job@%s.service"
JOB_MAX_AGE_S = 2700                   # `TimeoutStartSec=2400` of the unit plus slack: a job without a result after this was killed or lost
JOB_MAX_ATTEMPTS = 2                   # a job is launched this many times for one key; then it is `failed` until its file is pruned
JOB_KEEP_S = 2 * 86400                 # a job file this old is removed when the next one starts


def job_key(*parts):
    """The job's name: the same hash `onbase` keys its cache with, so a finished job's answer is cached under the key the next tick asks."""
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def job_path(jobs, key):
    return os.path.join(jobs, "%s.json" % key)


def job_read(jobs, key):
    """The job's record `{spec, started, result?}`, or {} when there is none."""
    return _fs.read_json(job_path(jobs, key), default={}, want=dict) or {}


def job_start_unit(key):
    """Start `rig-measure-job@<key>.service` without waiting for it. True when systemd accepted it."""
    try:
        done = subprocess.run(["systemctl", "start", "--no-block", JOB_UNIT % key], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def _prune_jobs(jobs, now):
    for name in _fs.names(jobs, ".json"):
        path = os.path.join(jobs, name)
        try:
            if now - os.path.getmtime(path) > JOB_KEEP_S:
                os.remove(path)
        except OSError:
            pass


def job_ensure(jobs, key, spec, launch=job_start_unit, usable=None, now=None):
    """`(state, record)` for the measurement `key`: `done` (its `result` is in the record and `usable(result)` agrees), `running` (started
    within `JOB_MAX_AGE_S`, no result yet), `started` (none on record, or a lost one: written and launched now), `failed` (it was launched
    `JOB_MAX_ATTEMPTS` times and neither attempt left a usable result: nothing is launched again, the record says why), or `unavailable`
    (the unit could not be started: the rig's own fault, so the caller holds nothing). The attempts are counted in the job file, so a
    measurement that always dies does not keep the task held for ever."""
    now = time.time() if now is None else now
    record = job_read(jobs, key)
    result = record.get("result")
    if isinstance(result, dict) and (usable is None or usable(result)):
        return "done", record
    if not isinstance(result, dict) and record.get("started") and now - float(record["started"]) <= JOB_MAX_AGE_S:
        return "running", record
    tries = int(record.get("attempts") or (1 if record.get("started") else 0))
    if tries >= JOB_MAX_ATTEMPTS:
        return "failed", record
    record = {"spec": spec, "started": now, "attempts": tries + 1}
    _fs.write_json(job_path(jobs, key), record)
    if not launch(key):
        def forget(data):
            data.pop("started", None)                      # not running: the next tick asks again
            data["attempts"] = tries                       # and this was no attempt
        _fs.update_json(job_path(jobs, key), forget, default={})
        return "unavailable", record
    _prune_jobs(jobs, now)
    return "started", record


def job_finish(jobs, key, result):
    """The job's end: its `result` goes into the record (`ensure` then answers `done`)."""
    def put(data):
        data["result"] = result
        data["finished"] = time.time()
    _fs.update_json(job_path(jobs, key), put, default={})


def job_why_failed(record):
    """One line for a `failed` job: the last result's own line, else that no attempt left one."""
    last = record.get("result")
    line = str((last or {}).get("line") or "").strip() if isinstance(last, dict) else ""
    return line[:140] or "no attempt left a result (the unit was killed or lost)"


__all__ = ["JOBS_DIR", "JOB_KEEP_S", "JOB_MAX_AGE_S", "JOB_MAX_ATTEMPTS", "job_why_failed", "JOB_UNIT", "job_ensure", "job_finish", "job_key", "job_path", "job_read", "job_start_unit"]
