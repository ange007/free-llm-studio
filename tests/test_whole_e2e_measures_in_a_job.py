"""docs/research/2026-10-14-role-contracts.md P5: the whole-e2e "already holds on the base" run leaves the dispatcher's tick.

rig-autodispatch.service ends at `TimeoutStartSec=420`; a whole e2e suite measured on the base takes 10-16 minutes. Run inline by
`onbase.dispatch_verdict` it killed the tick. Now the tick starts a job (`rigcore.common.measurejob`: a job file plus the unit
`rig-measure-job@<key>.service`) when none is on record for (project, base head, command, expectation), holds the task as "measuring on base",
and reads the cached result on a later tick. A count-based short run stays inline. Nothing here starts a unit or a ServerKit run: the launcher
and the runner are stubs.
"""
import importlib
import os
import re
import time

import conftest
import test_check_measurable_before_dispatch as base_tests
from test_role_contracts_split import PW_62, PW_RED, WHOLE, _text

ACCEPT = "the e2e suite measures 61 passed / 18 skipped"
APP = "kontrl"


def _mod(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


class _Launcher:
    def __init__(self, ok=True):
        self.keys, self.ok = [], ok

    def __call__(self, key):
        self.keys.append(key)
        return self.ok


def _tick(onbase, sk, root, text, cache, jobs, launch):
    onbase._serverkit.sk_call = sk
    return onbase.dispatch_verdict(APP, root, text, cache, True, jobs=str(jobs), launch=launch)


# ------------------------------------------------------------------------------------------------ the job file

def test_a_job_is_started_once_read_while_it_runs_and_answers_when_it_ends(tmp_path):
    job = _mod("rigcore.common.measurejob")
    launch = _Launcher()
    spec = {"project": APP, "cmd": WHOLE, "want": "0 failed", "base": "abc"}
    key = job.job_key(APP, "abc", WHOLE, "0 failed")
    state, record = job.job_ensure(str(tmp_path), key, spec, launch=launch)
    assert state == "started" and launch.keys == [key] and record["spec"] == spec
    state, _record = job.job_ensure(str(tmp_path), key, spec, launch=launch)
    assert state == "running" and launch.keys == [key], "a second tick starts nothing while the first job runs"
    job.job_finish(str(tmp_path), key, {"state": "green", "holds": True})
    state, record = job.job_ensure(str(tmp_path), key, spec, launch=launch)
    assert state == "done" and record["result"]["holds"] is True and launch.keys == [key]


def test_a_lost_job_is_started_again_and_an_unlaunchable_one_says_so(tmp_path):
    job = _mod("rigcore.common.measurejob")
    launch = _Launcher()
    key = job.job_key("p", "h", "c", "w")
    job.job_ensure(str(tmp_path), key, {}, launch=launch, now=1000.0)
    assert job.job_ensure(str(tmp_path), key, {}, launch=launch, now=1000.0 + job.JOB_MAX_AGE_S - 1)[0] == "running"
    assert job.job_ensure(str(tmp_path), key, {}, launch=launch, now=1000.0 + job.JOB_MAX_AGE_S + 1)[0] == "started" and len(launch.keys) == 2
    refused = _Launcher(ok=False)
    other = job.job_key("p", "h2", "c", "w")
    assert job.job_ensure(str(tmp_path), other, {}, launch=refused)[0] == "unavailable"
    assert job.job_ensure(str(tmp_path), other, {}, launch=_Launcher())[0] == "started", "the failed start left no 'running' record behind"


def test_an_old_job_file_is_removed_when_the_next_one_starts(tmp_path):
    job = _mod("rigcore.common.measurejob")
    old = tmp_path / "0000000000000000.json"
    old.write_text("{}", encoding="utf-8")
    long_ago = time.time() - job.JOB_KEEP_S - 60
    os.utime(str(old), (long_ago, long_ago))
    job.job_ensure(str(tmp_path), job.job_key("a"), {}, launch=_Launcher())
    assert not old.exists()


# ------------------------------------------------------------------------------------------------ the tick

def test_a_whole_e2e_measurement_is_held_as_measuring_then_closes_the_task_from_the_cached_result(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    text, cache, jobs, launch = _text(ACCEPT, "61 passed, 18 skipped"), {}, tmp_path / "jobs", _Launcher()
    sk = base_tests._Sk()
    code, why, _mark = _tick(onbase, sk, root, text, cache, jobs, launch)
    assert code == "check_measuring_on_base" and "measurement is running on the base" in why
    assert sk.calls == [], "the tick ran nothing itself"
    assert len(launch.keys) == 1
    assert _tick(onbase, sk, root, text, cache, jobs, launch)[0] == "check_measuring_on_base" and len(launch.keys) == 1, "and started no second job"
    # the unit's body: it runs the measurement through the same ServerKit runner and writes the result
    onbase._serverkit.sk_call = base_tests._Sk(PW_62)
    summary = onbase.run_job(launch.keys[0], str(jobs))
    assert "62 passed" in summary and "holds: True" in summary
    sk2 = base_tests._Sk()
    code, why, _mark = _tick(onbase, sk2, root, text, cache, jobs, launch)
    assert code == "check_holds_on_base" and "62 passed" in why and sk2.calls == [] and len(launch.keys) == 1
    # kept per base head like every other answer: the job file is not needed any more
    os.remove(os.path.join(str(jobs), launch.keys[0] + ".json"))
    assert _tick(onbase, sk2, root, text, cache, jobs, launch)[0] == "check_holds_on_base" and len(launch.keys) == 1


def test_a_red_whole_suite_result_means_the_task_goes_to_a_room_not_a_hold(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    text, cache, jobs, launch = _text(ACCEPT, "61 passed, 18 skipped"), {}, tmp_path / "jobs", _Launcher()
    _tick(onbase, base_tests._Sk(), root, text, cache, jobs, launch)
    onbase._serverkit.sk_call = base_tests._Sk(PW_RED)
    onbase.run_job(launch.keys[0], str(jobs))
    assert _tick(onbase, base_tests._Sk(), root, text, cache, jobs, launch)[:2] == ("", "")


def test_a_unit_that_cannot_be_started_holds_nothing_and_a_dry_run_or_no_jobs_dir_changes_nothing(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    text = _text(ACCEPT, "61 passed, 18 skipped")
    assert _tick(onbase, base_tests._Sk(), root, text, {}, tmp_path / "jobs", _Launcher(ok=False))[:2] == ("", ""), "the rig's own fault holds nothing"
    inline = base_tests._Sk(PW_62)                                  # no jobs dir: the old inline run, for any other caller
    onbase._serverkit.sk_call = inline
    assert onbase.dispatch_verdict(APP, root, text, {}, True)[0] == "check_holds_on_base" and len(inline.calls) == 1
    quiet = base_tests._Sk()
    onbase._serverkit.sk_call = quiet
    assert onbase.dispatch_verdict(APP, root, text, {}, False, jobs=str(tmp_path / "j2"), launch=_Launcher())[0] == "", "a dry run asks nothing"
    assert quiet.calls == [] and not (tmp_path / "j2").exists()


def test_a_count_based_short_run_stays_inline_even_when_a_jobs_dir_is_given(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, base_tests.COMPONENT, [], base_tests._component)
    text = ("---\nid: t-1\nproject: x\nseverity: major\nfiles:\ncheck: npm test\ncheck_expect: runs\ncheck_result: 3 passed\n"
            "acceptance: \"npm test measures 3 passed\"\n---\n\n# t\n")
    launch = _Launcher()
    sk = base_tests._Sk({"exit_code": 0, "output": " Test Files  1 passed (1)\n      Tests  3 passed (3)"})
    onbase._serverkit.sk_call = sk
    code, why, _mark = onbase.dispatch_verdict(base_tests.COMPONENT, root, text, {}, True, jobs=str(tmp_path / "jobs"), launch=launch)
    assert code == "check_holds_on_base" and "3 passed" in why and len(sk.calls) == 1 and launch.keys == []


# ------------------------------------------------------------------------------------------------ the dispatcher and the unit

def test_the_dispatcher_hands_its_jobs_dir_to_the_verdict_and_words_the_hold(autodispatch, tmp_path):
    ad = autodispatch
    seen = {}

    def verdict(project, root, text, cache, run, jobs=None, launch=None, base="", once=False):
        seen["jobs"], seen["base"] = jobs, base
        return "check_measuring_on_base", "its measurement is running on the base (started 2 min ago, `e2e kontrl`): the task waits for the result, no room is opened", ""
    ad.rig_onbase = type("O", (), {"dispatch_verdict": staticmethod(verdict)})
    code, why, _mark = ad.check_verdict("kontrl", "---\ncheck: e2e kontrl\n---\n", {}, True)
    assert seen["base"] == "", "no task named: today's checkout"
    assert seen["jobs"] == ad.MEASURE_JOBS and code == "check_measuring_on_base" and ad.hold_code(why) == "check_measuring_on_base"
    holds = _mod("rigcore.panel.holds")
    assert holds.line("check_measuring_on_base", why) and "check_measuring_on_base" in holds.UNBLOCK


def test_the_job_body_is_the_dispatcher_with_one_argument(autodispatch, monkeypatch):
    ad, ran = autodispatch, []
    ad.rig_onbase = type("O", (), {"run_job": staticmethod(lambda key, jobs: ran.append((key, jobs)) or "done")})
    monkeypatch.setattr("sys.argv", ["rig-autodispatch", "--measure-job", "0123456789abcdef"])
    assert ad.main() == 0 and ran == [("0123456789abcdef", ad.MEASURE_JOBS)]
    monkeypatch.setattr("sys.argv", ["rig-autodispatch", "--measure-job"])
    assert ad.main() == 2


def test_the_unit_outlives_the_e2e_run_and_the_tick_does_not():
    root = conftest.REPO_ROOT
    unit = open(os.path.join(root, "devtools-stacks", "systemd", "rig-measure-job@.service"), encoding="utf-8").read()
    tick = open(os.path.join(root, "devtools-stacks", "systemd", "rig-autodispatch.service"), encoding="utf-8").read()
    onbase, job = _mod("rigcore.onbase"), _mod("rigcore.common.measurejob")
    timeout = int(re.search(r"^TimeoutStartSec=(\d+)", unit, re.M).group(1))
    assert "ExecStart=/usr/local/bin/rig-autodispatch --measure-job %i" in unit and "Type=oneshot" in unit
    assert timeout > onbase.WHOLE_E2E_TIMEOUT_S and job.JOB_MAX_AGE_S > timeout, "a job is called lost only after its unit was killed"
    assert int(re.search(r"^TimeoutStartSec=(\d+)", tick, re.M).group(1)) == 420 < onbase.WHOLE_E2E_TIMEOUT_S


# ------------------------------------------------------------------------------------------------ a measurement that keeps dying

def test_a_job_lost_twice_is_not_launched_a_third_time(tmp_path):
    job = _mod("rigcore.common.measurejob")
    launch = _Launcher()
    key = job.job_key("p", "h", "c", "w")
    now = 1000.0
    assert job.job_ensure(str(tmp_path), key, {}, launch=launch, now=now)[0] == "started"
    now += job.JOB_MAX_AGE_S + 1
    assert job.job_ensure(str(tmp_path), key, {}, launch=launch, now=now)[0] == "started"        # the second attempt
    now += job.JOB_MAX_AGE_S + 1
    state, record = job.job_ensure(str(tmp_path), key, {}, launch=launch, now=now)
    assert state == "failed" and len(launch.keys) == job.JOB_MAX_ATTEMPTS and record["attempts"] == job.JOB_MAX_ATTEMPTS
    assert "no attempt left a result" in job.job_why_failed(record)
    refused = _Launcher(ok=False)
    other = job.job_key("p", "h2", "c", "w")
    job.job_ensure(str(tmp_path), other, {}, launch=refused)
    assert job.job_read(str(tmp_path), other)["attempts"] == 0, "a unit that could not be started was no attempt"


def test_the_tick_holds_a_twice_lost_measurement_with_its_own_reason(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    job = _mod("rigcore.common.measurejob")
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    text, cache, jobs, launch = _text(ACCEPT, "61 passed, 18 skipped"), {}, tmp_path / "jobs", _Launcher()
    sk = base_tests._Sk()
    assert _tick(onbase, sk, root, text, cache, jobs, launch)[0] == "check_measuring_on_base"
    key = launch.keys[0]
    for _n in range(job.JOB_MAX_ATTEMPTS - 1):                          # each later "lost" attempt: the file says it started long ago
        path = os.path.join(str(jobs), key + ".json")
        data = job.job_read(str(jobs), key)
        data["started"] = time.time() - job.JOB_MAX_AGE_S - 10
        import json
        open(path, "w", encoding="utf-8").write(json.dumps(data))
        _tick(onbase, sk, root, text, cache, jobs, launch)
    data = job.job_read(str(jobs), key)
    data["started"] = time.time() - job.JOB_MAX_AGE_S - 10
    import json
    open(os.path.join(str(jobs), key + ".json"), "w", encoding="utf-8").write(json.dumps(data))
    code, why, _mark = _tick(onbase, sk, root, text, cache, jobs, launch)
    assert code == "check_measure_failed" and why.startswith("base measurement failed twice: ") and len(launch.keys) == job.JOB_MAX_ATTEMPTS
    holds = _mod("rigcore.panel.holds")
    assert holds.line("check_measure_failed", why) and "check_measure_failed" in holds.UNBLOCK


def test_a_job_that_finds_the_checkout_moved_stores_a_stale_result_for_the_head_it_found(tmp_path):
    _measure, onbase, _plan = base_tests._mods()
    root = base_tests._repo(tmp_path, APP, ["a.txt"], base_tests._application)
    text, cache, jobs, launch = _text(ACCEPT, "61 passed, 18 skipped"), {}, tmp_path / "jobs", _Launcher()
    _tick(onbase, base_tests._Sk(), root, text, cache, jobs, launch)
    key = launch.keys[0]
    import json
    path = os.path.join(str(jobs), key + ".json")
    data = json.loads(open(path, encoding="utf-8").read())
    head = onbase._git_out(root, "rev-parse", "HEAD").strip()
    data["spec"]["base"] = "0" * 40                                      # the tick asked about a commit the checkout has left
    open(path, "w", encoding="utf-8").write(json.dumps(data))
    sk = base_tests._Sk(PW_62)
    onbase._serverkit.sk_call = sk
    onbase.run_job(key, str(jobs))
    result = json.loads(open(path, encoding="utf-8").read())["result"]
    assert result["state"] == "stale" and result["base"] == head[:12] and result["holds"] is False and sk.calls == []
