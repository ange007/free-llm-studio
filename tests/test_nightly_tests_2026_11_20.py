"""The nightly full test run (`host-scripts/rig-nightly-tests`, CT 109): when it runs, how a run is compared with the one before, which task it files and
where it files none, and the units, settings and ship row that carry it. Plain and offline: no host, no panel, no test run."""
import datetime
import importlib.machinery
import importlib.util
import json
import os

import conftest
import pytest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-nightly-tests")
HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")


@pytest.fixture(autouse=True)
def _english(monkeypatch):
    """The notice is read in the language in effect (this rig's is Ukrainian): the checks read the English text.

    This checkout's rigcore first: a worker that ran a host-script test before this file holds the INSTALLED rigcore in `sys.modules` (on CT 109 one older
    than this checkout, `ModuleNotFoundError: rigcore.common.i18n` in every test here, 30 errors in the chunked baseline of b134d459, never in a narrow run)."""
    conftest.fresh_rigcore()
    import rigcore.common.i18n as i18n
    monkeypatch.setattr(i18n, "lang", lambda: "en")


def load():
    loader = importlib.machinery.SourceFileLoader("rig_nightly_tests_t", SCRIPT)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_nightly_tests_t", loader))
    loader.exec_module(mod)
    return mod


TIP, OLD = "b" * 40, "a" * 40


# ---------------------------------------------------------------- when it runs

def test_it_runs_only_when_there_are_commits_since_the_last_completed_run_and_none_finished_today_on_this_commit():
    n = load().needs_run
    assert n(TIP, "", None, False)[0] is True                                    # no completed full run yet
    assert n(TIP, OLD, 3, False)[0] is True                                      # commits since
    assert n(TIP, OLD, None, False)[0] is True                                   # the old commit is not in the tree: something new
    go, why = n(TIP, TIP, 0, False)
    assert go is False and "nothing new" in why                                  # the same commit
    assert n(TIP, OLD, 0, False)[0] is False                                     # tip is not ahead of it
    go, why = n(TIP, OLD, 5, True)
    assert go is False and "finished today" in why                               # a run on this exact commit finished today
    assert n("", OLD, 5, False)[0] is False                                      # no tip


def test_the_window_opens_at_the_start_and_closes_at_the_cutoff_even_across_midnight():
    mod = load()
    at = lambda h, m, d=21: datetime.datetime(2026, 11, d, h, m)                 # noqa: E731
    start, cutoff = mod.minutes_of("03:40", 0), mod.minutes_of("07:00", 0)
    assert (start, cutoff) == (220, 420)
    assert mod.night_of(at(3, 39), start, cutoff) == ("2026-11-21", False)
    assert mod.night_of(at(3, 40), start, cutoff) == ("2026-11-21", True)
    assert mod.night_of(at(6, 59), start, cutoff) == ("2026-11-21", True)
    assert mod.night_of(at(7, 0), start, cutoff) == ("2026-11-21", False)
    late, early = mod.minutes_of("23:00", 0), mod.minutes_of("05:00", 0)        # a window that crosses midnight belongs to the date it opened on
    assert mod.night_of(at(23, 30), late, early) == ("2026-11-21", True)
    assert mod.night_of(at(2, 0, 22), late, early) == ("2026-11-21", True)
    assert mod.night_of(at(5, 0, 22), late, early) == ("2026-11-21", False)
    assert mod.minutes_of("junk", 99) == 99


def test_the_night_is_read_on_the_rigs_clock_not_the_hosts(monkeypatch):
    mod = load()
    monkeypatch.setattr(mod.rigconf, "get", lambda name, fallback="": "Pacific/Kiritimati" if name == "RIG_TZ" else fallback)     # UTC+14 all year
    ahead = (mod.now_local() - datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)).total_seconds()
    assert abs(ahead - 14 * 3600) < 5
    monkeypatch.setattr(mod.rigconf, "get", lambda name, fallback="": "No/Such_Zone" if name == "RIG_TZ" else fallback)
    assert abs((mod.now_local() - datetime.datetime.now()).total_seconds()) < 5                  # an unknown zone is the host's clock


def test_a_project_not_measured_on_this_commit_is_not_asked_again_for_three_days_but_a_moved_base_is():
    mod = load()
    entry = {"last_status": "not_measured", "attempt_commit": TIP, "attempted": 1000.0}
    assert mod.retry_unmeasured(entry, TIP, 1000.0 + 3600) is False
    assert mod.retry_unmeasured(entry, TIP, 1000.0 + 3 * 86400) is True
    assert mod.retry_unmeasured(entry, OLD, 1000.0 + 3600) is True               # the base moved
    assert mod.retry_unmeasured({}, TIP, 5) is True


def test_the_suite_is_what_the_declaration_names_and_sk_run_offers_never_a_directory_name():
    pick = load().pick_suite
    assert pick("phpunit", {"phpunit", "tests", "deps"}) == ("phpunit", "")
    assert pick("unit", None) == ("unit", "")                                      # serverkit did not answer: the declaration decides alone
    suite, why = pick("tests", {"phpunit"})
    assert suite == "" and "does not offer" in why
    suite, why = pick("", {"unit"})
    assert suite == "" and "no whole suite is declared" in why and ".freellm/toolchain" in why
    src = open(SCRIPT, encoding="utf-8").read()
    assert "suite_for" not in src and 'startswith("libs/")' not in src


def test_the_tip_is_origin_future_unless_installed_is_ahead_of_it():
    pick = load().pick_tip
    behind = lambda old, new: (old, new) == ("i", "f")                           # noqa: E731
    assert pick("f", "i", behind) == ("f", "origin/future")
    assert pick("f", "i", lambda *_: False) == ("i", "installed")                # installed is not an ancestor of the future line: it is ahead or apart
    assert pick("", "i", behind) == ("i", "installed")


def test_the_last_completed_run_is_the_later_of_this_tools_and_a_baseline_run():
    last = load().choose_last
    assert last({"commit": "x", "finished": 5}, {"commit": "y", "finished": 9})["commit"] == "y"
    assert last({"commit": "x", "finished": 9}, {"commit": "y", "finished": 5})["commit"] == "x"
    assert last({}, {}) == {}


# ---------------------------------------------------------------- new / known / fixed

def test_new_known_and_fixed_are_told_apart():
    new, known, fixed = load().classify(["t::b", "t::c", "u::d"], ["t::a", "t::b"])
    assert (new, known, fixed) == (["t::c", "u::d"], ["t::b"], ["t::a"])
    assert load().classify([], []) == ([], [], [])


def test_failing_ids_counts_and_short_tracebacks_are_read_from_a_pytest_log():
    mod = load()
    log = ("tests/test_a.py ..F\n=================================== FAILURES ===================================\n"
           "___________________________ test_one ___________________________\n\n    def test_one():\n>       assert 1 == 2\nE       assert 1 == 2\n\n"
           "___________________________ TestK.test_two[x y] ___________________________\n\n>       raise ValueError\nE       ValueError\n\n"
           "=========================== short test summary info ============================\n"
           "FAILED tests/test_a.py::test_one - assert 1 == 2\nFAILED tests/test_a.py::TestK::test_two[x y] - ValueError\nERROR tests/test_b.py\n"
           "2 failed, 1 error, 40 passed in 3.21s\n")
    assert mod.failed_ids_of(log) == ["tests/test_a.py::TestK::test_two[x y]", "tests/test_a.py::test_one", "tests/test_b.py"]
    assert mod.counts_of(log) == {"failed": 2, "error": 1, "passed": 40}
    assert mod.counts_of("7000 passed, 3 failed, 5 skipped") == {"passed": 7000, "failed": 3, "skipped": 5}     # pt.py's own summary sentence
    traces = mod.tracebacks_of(log)
    assert "assert 1 == 2" in mod.trace_for("tests/test_a.py::test_one", traces)
    assert "ValueError" in mod.trace_for("tests/test_a.py::TestK::test_two[x y]", traces)


def test_the_failures_a_baseline_stored_are_read_without_their_marker(tmp_path, monkeypatch):
    mod = load()
    monkeypatch.setattr(mod, "BASES", str(tmp_path))
    assert mod.baseline_record() == {}
    (tmp_path / ("c" * 40 + ".failed")).write_text("FAILED tests/test_a.py::test_one\nERROR tests/test_b.py\n")
    got = mod.baseline_record()
    assert got["commit"] == "c" * 40 and got["failures"] == ["tests/test_a.py::test_one", "tests/test_b.py"]


# ---------------------------------------------------------------- the task

def test_one_task_per_failing_test_file_with_ids_traceback_and_the_commit_range():
    mod = load()
    fields = mod.task_fields("free-llm-studio", "tests/test_a.py", ["tests/test_a.py::test_one", "tests/test_a.py::test_two"], TIP, OLD,
                             ["bbbbbbb fix one", "ccccccc fix two"], {"test_one": "E   assert 1 == 2"}, "2026-11-21", ran_again=True)
    assert fields["title"] == "a test that passed before fails: tests/test_a.py::test_one (+1 more in the same file)"
    body = fields["goal"]
    assert "`tests/test_a.py::test_one`" in body and "`tests/test_a.py::test_two`" in body            # the failing ids
    assert "assert 1 == 2" in body and "second run on the same commit" in body                       # a short traceback
    assert "git log --oneline aaaaaaaaa..bbbbbbbbb" in body and "bbbbbbb fix one" in body            # the range since the previous run
    assert fields["severity"] == "major" and fields["fields"]["priority"] == "high"
    assert fields["fields"]["files"] == ["tests/test_a.py"] and fields["fields"]["check"] == "rig/slot-test <slot> tests/test_a.py"
    assert mod.file_marker("free-llm-studio", "tests/test_a.py") in body                              # what the dedupe finds the next night
    single = mod.task_fields("components/pie-js", "src/a.spec.js", ["src/a.spec.js > a > works"], TIP, OLD, [], {}, "2026-11-21", suite="unit")
    assert single["title"] == "a test that passed before fails: src/a.spec.js > a > works" and single["fields"]["check"] == "proj-test pie-js unit"
    assert "the range is not known" in single["goal"]


def test_the_door_gets_the_same_body_rig_ops_task_propose_sends(monkeypatch):
    mod = load()
    seen = []
    monkeypatch.setattr(mod, "panel_call", lambda method, path, body=None: seen.append((method, path, body)) or (200, {"ok": True, "id": "free-llm-12-x"}))
    ok, task = mod.propose("free-llm-studio", {"title": "t", "goal": "g", "acceptance": "a", "severity": "major", "fields": {"priority": "high", "source": "nope"}})
    assert (ok, task) == (True, "free-llm-12-x")
    method, path, body = seen[0]
    assert (method, path) == ("POST", "/api/dash/add-task")
    assert body["project"] == "free-llm-studio" and body["strict"] is True and body["dry_run"] is False
    assert body["fields"]["generated_by"] == "agent" and body["fields"]["priority"] == "high"
    monkeypatch.setattr(mod, "panel_call", lambda *a, **k: (422, {"error": "not ready"}))
    assert mod.propose("p", {"title": "t", "acceptance": "a"}) == (False, "not ready")


def _studio(monkeypatch, tmp_path, before, now, tip=TIP, limit=10, open_tasks=(), flaky=()):
    """The rig's own tree in a temporary projects root, a previous run (`before`, None = none) and a run that finds `now` failing."""
    mod = load()
    root = tmp_path / "projects" / mod.STUDIO
    (root / "docs" / "TASKS" / "proposed").mkdir(parents=True)
    for name, text in open_tasks:
        (root / "docs" / "TASKS" / name).write_text(text)
    monkeypatch.setattr(mod, "projects_root", lambda: str(tmp_path / "projects"))
    monkeypatch.setattr(mod, "studio_tip", lambda: (tip, "origin/future"))
    monkeypatch.setattr(mod, "baseline_record", lambda: {})
    monkeypatch.setattr(mod, "door_open", lambda root: True)
    monkeypatch.setattr(mod, "STATE_UNFILED", [])
    monkeypatch.setattr(mod, "commits_since", lambda *a: 4)
    monkeypatch.setattr(mod, "commit_range", lambda *a: ["bbbbbbb a change"])
    monkeypatch.setattr(mod, "run_studio", lambda commit, cap: {"completed": True, "failures": list(now), "passed": 100, "failed": len(now)})
    monkeypatch.setattr(mod, "confirm_failures", lambda commit, new, seconds: ([one for one in new if one not in flaky], {"test_x": "E boom"}, True))
    calls = []

    def door(method, path, body=None):
        calls.append((method, path, body))
        if path.startswith("/api/dash/task-edit") and method == "GET":
            return 200, {"ok": True, "evidence": ["old line"]}
        return 200, {"ok": True, "id": "free-llm-%d" % len(calls)}
    monkeypatch.setattr(mod, "panel_call", door)
    state = {"projects": {}, "runs": []}
    if before is not None:
        state["projects"][mod.STUDIO] = {"commit": OLD, "failures": list(before), "finished": 1.0, "finished_date": "2026-11-19", "attempted": 1.0}
    return mod, state, calls


def _run(mod, state, limit=10):
    return mod.work_project(mod.STUDIO, state, "2026-11-21", "2026-11-21", False, False, 1500, limit)


def test_a_new_failing_file_becomes_one_task_and_a_known_one_nothing(monkeypatch, tmp_path):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=["tests/test_known.py::test_k"],
                                now=["tests/test_known.py::test_k", "tests/test_new.py::test_a", "tests/test_new.py::test_b", "tests/test_other.py::test_c"])
    run = _run(mod, state)
    adds = [c for c in calls if c[1] == "/api/dash/add-task"]
    assert run["status"] == "ran" and len(adds) == 2                                                  # two files, not three tests, not the known one
    assert {a[2]["fields"]["files"][0] for a in adds} == {"tests/test_new.py", "tests/test_other.py"}
    assert run["known"] == ["tests/test_known.py::test_k"] and len(run["new"]) == 3 and len(run["tasks"]) == 2
    assert state["projects"][mod.STUDIO]["failures"] == sorted(["tests/test_known.py::test_k", "tests/test_new.py::test_a", "tests/test_new.py::test_b", "tests/test_other.py::test_c"])
    assert state["runs"][-1]["commit"] == TIP and state["runs"][-1]["previous"] == OLD


def test_an_open_task_that_names_the_test_gets_a_note_not_a_second_task(monkeypatch, tmp_path):
    named = ("free-llm-3-a-test-that-passed-before-fails.md", "---\nid: free-llm-3\n---\n# a test that passed before fails\n\nfailing: `tests/test_new.py::test_a`\n")
    mod, state, calls = _studio(monkeypatch, tmp_path, before=[], now=["tests/test_new.py::test_a"], open_tasks=[named])
    run = _run(mod, state)
    assert [c for c in calls if c[1] == "/api/dash/add-task"] == [] and run["tasks"] == []
    assert run["notes"][0]["task"] == "free-llm-3-a-test-that-passed-before-fails" and run["notes"][0]["kind"] == "open"
    edit = [c for c in calls if c[0] == "POST" and c[1] == "/api/dash/task-edit"][0][2]
    assert edit["evidence"][0] == "old line" and "still failing" in edit["evidence"][-1]


def test_a_test_that_is_green_again_puts_a_note_on_its_open_task(monkeypatch, tmp_path):
    named = ("free-llm-4-x.md", "# x\n\n`tests/test_old.py::test_o` fails\n")
    mod, state, calls = _studio(monkeypatch, tmp_path, before=["tests/test_old.py::test_o"], now=[], open_tasks=[named])
    run = _run(mod, state)
    assert run["fixed"] == ["tests/test_old.py::test_o"] and run["notes"][0]["kind"] == "fixed"
    assert "passes again" in [c for c in calls if c[0] == "POST"][0][2]["evidence"][-1]
    assert state["projects"][mod.STUDIO]["failures"] == []


def test_the_rigs_own_tree_on_no_branch_keeps_the_task_whole_in_the_state_and_the_notice_says_so(monkeypatch, tmp_path, capsys):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=[], now=["tests/test_new.py::test_a"])
    monkeypatch.setattr(mod, "door_open", lambda root: False)                    # the panel's door refuses a tree that stands on no branch
    run = _run(mod, state)
    assert [c for c in calls if c[1] == "/api/dash/add-task"] == [] and run["unfiled"] == 1 and run["tasks"][0]["unfiled"] is True
    kept = mod.STATE_UNFILED[0]
    assert kept["project"] == mod.STUDIO and kept["fields"]["title"].startswith("a test that passed before fails: ") and kept["fields"]["acceptance"]
    text, urgent = mod.notice_text("2026-11-21", [run], [], 10)
    assert "could not be filed" in text and "rig-nightly-tests unfiled" in text and urgent is False


def test_a_flaky_test_that_passes_the_second_time_is_named_but_gets_no_task(monkeypatch, tmp_path):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=[], now=["tests/test_f.py::test_f"], flaky=["tests/test_f.py::test_f"])
    run = _run(mod, state)
    assert run["flaky"] == ["tests/test_f.py::test_f"] and run["new"] == [] and [c for c in calls if c[1] == "/api/dash/add-task"] == []


def test_more_than_the_limit_of_new_failures_is_one_environment_task_and_an_urgent_notice(monkeypatch, tmp_path):
    ids = ["tests/test_%d.py::test_t" % i for i in range(5)]
    mod, state, calls = _studio(monkeypatch, tmp_path, before=[], now=ids)
    run = _run(mod, state, limit=4)
    adds = [c[2] for c in calls if c[1] == "/api/dash/add-task"]
    assert len(adds) == 1 and adds[0]["title"] == "the nightly run broke: 5 new failures" and run["flood"] is True        # not five per-file tasks
    assert mod.broke_marker(mod.STUDIO) in adds[0]["goal"]
    text, urgent = mod.notice_text("2026-11-21", [run], [], 4)
    assert urgent is True and "URGENT" in text and "5" in text


def test_the_next_night_of_a_broken_environment_notes_the_open_task_instead_of_filing_a_second(monkeypatch, tmp_path):
    ids = ["tests/test_%d.py::test_t" % i for i in range(5)]
    mod, state, calls = _studio(monkeypatch, tmp_path, before=[], now=ids,
                                open_tasks=[("free-llm-9-the-nightly-run-broke.md", "# the nightly run broke: 5 new failures\n\n<!-- %s -->\n" % load().broke_marker(load().STUDIO))])
    run = _run(mod, state, limit=4)
    assert [c for c in calls if c[1] == "/api/dash/add-task"] == [] and run["notes"][0]["task"] == "free-llm-9-the-nightly-run-broke"


def test_the_first_run_of_a_project_only_records_its_failures(monkeypatch, tmp_path):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=None, now=["tests/test_a.py::test_a"])
    run = _run(mod, state)
    assert run["status"] == "first" and calls == [] and state["projects"][mod.STUDIO]["failures"] == ["tests/test_a.py::test_a"]


def test_a_run_that_did_not_finish_is_not_measured_and_keeps_the_last_failures(monkeypatch, tmp_path):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=["tests/test_k.py::test_k"], now=[])
    monkeypatch.setattr(mod, "run_studio", lambda commit, cap: {"completed": False, "why": "the full run did not finish (exit 124)"})
    run = _run(mod, state)
    assert run["status"] == "not_measured" and calls == []
    assert state["projects"][mod.STUDIO]["failures"] == ["tests/test_k.py::test_k"] and state["projects"][mod.STUDIO]["commit"] == OLD
    assert state["projects"][mod.STUDIO]["last_status"] == "not_measured"


def test_nothing_new_logs_and_runs_nothing(monkeypatch, tmp_path, capsys):
    mod, state, calls = _studio(monkeypatch, tmp_path, before=["x"], now=[])
    state["projects"][mod.STUDIO].update(commit=TIP, finished_date="2026-11-21")
    monkeypatch.setattr(mod, "run_studio", lambda *a: (_ for _ in ()).throw(AssertionError("must not run")))
    run = _run(mod, state)
    assert run["status"] == "nothing" and "nothing new" in capsys.readouterr().out and calls == []


def test_excluded_projects_and_the_order_of_a_night():
    mod = load()
    assert mod.excluded("components/pie-js, vicus  kontrl/") == {"components/pie-js", "vicus", "kontrl"} and mod.excluded("") == set()
    state = {"projects": {"a": {"attempted": 50}, "b": {"attempted": 10}}}
    assert mod.order_projects(["a", "b", "c"], state) == ["c", "b", "a"]                                # never-run first, then the oldest attempt: a stopped night continues


def test_the_notice_says_counts_and_task_ids_in_both_languages_and_names_what_waits(monkeypatch):
    mod = load()
    run = {"project": "p", "status": "ran", "commit": TIP, "passed": 9, "failed": 2, "new": ["a"], "fixed": [], "known": ["k"], "flaky": [], "tasks": [{"id": "p-1-x", "ok": True}]}
    text, urgent = mod.notice_text("2026-11-21", [run], ["q", "r"], 10)
    assert urgent is False and "p-1-x" in text and "q, r" in text and "9 passed" in text
    assert mod.notice_text("2026-11-21", [{"status": "nothing"}], [], 10) == ("", False)
    import rigcore.common.i18n as i18n
    for key in ("head", "project", "first", "unmeasured", "broke", "stopped", "unfiled"):
        assert i18n.catalogue("en")["nightly.notice." + key] and i18n.catalogue("uk")["nightly.notice." + key]


# ---------------------------------------------------------------- the settings, the units, the ship row

def test_the_settings_have_defaults_ranges_and_labels_in_both_languages():
    import rigcore.common.settings as settings
    want = {"nightly.enabled": True, "nightly.start": "03:40", "nightly.cutoff": "07:00", "nightly.project_cap_min": 28,
            "nightly.max_new_before_single_task": 10, "nightly.excluded": ""}
    for key, default in want.items():
        setting = settings.BY_KEY[key]
        assert setting.default == default and setting.uk and setting.en and setting.hint_uk and setting.hint_en
    assert settings.BY_KEY["nightly.project_cap_min"].max == 28            # serverkit's own run stops at 28 minutes


def test_the_timer_has_its_service_a_restart_safe_schedule_and_a_row_in_the_ship_table():
    timer = open(os.path.join(HOST_SCRIPTS, "rig-nightly-tests.timer"), encoding="utf-8").read()
    service = open(os.path.join(HOST_SCRIPTS, "rig-nightly-tests.service"), encoding="utf-8").read()
    assert "OnActiveSec=" in timer and "OnUnitActiveSec=10min" in timer and "WantedBy=timers.target" in timer
    assert "Type=oneshot" in service and "ExecStart=/usr/local/bin/rig-nightly-tests run" in service
    assert open(SCRIPT, encoding="utf-8").readline().startswith("#!/usr/bin/env python3")
    from test_rig_ship import rs
    row = rs.TARGET_LISTS["host-scripts"]["109"].split()
    for name in ("rig-nightly-tests", "rig-nightly-tests.service", "rig-nightly-tests.timer"):
        assert name in row


def test_state_is_one_small_json_a_status_command_reads(monkeypatch, tmp_path, capsys):
    mod = load()
    path = str(tmp_path / "state.json")
    monkeypatch.setattr(mod, "STATE", path)
    assert mod.load_state()["projects"] == {}
    state = {"projects": {}, "runs": [], "night": {"date": "2026-11-21", "finished": True}}
    mod.record_run(state, "p", {"project": "p", "night": "2026-11-21", "commit": TIP, "finished": 9.0, "finished_date": "2026-11-21", "completed": True,
                                "failures": ["a"], "passed": 5, "failed": 1, "status": "ran", "new": ["a"], "tasks": [{"id": "p-1"}]})
    mod.save_state(state)
    assert json.load(open(path))["projects"]["p"]["commit"] == TIP
    assert mod.cmd_status(None) == 0
    out = capsys.readouterr().out
    assert "night 2026-11-21: complete" in out and "p: last completed run 2026-11-21" in out and "p-1" in out


def _repo(tmp_path, name="app"):
    import subprocess
    repo = tmp_path / "projects" / name
    repo.mkdir(parents=True)
    run = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), check=True, capture_output=True, text=True).stdout.strip()   # noqa: E731
    run("init", "-q")
    (repo / "a.txt").write_text("committed")
    run("add", "a.txt")
    run("commit", "-q", "-m", "one")
    return repo, run, run("rev-parse", "HEAD")


def test_an_application_runs_in_a_clean_worktree_of_its_tip_and_the_worktree_is_gone_after(monkeypatch, tmp_path):
    import rigcore.serverkit as serverkit
    mod = load()
    repo, run, tip = _repo(tmp_path)
    (repo / "a.txt").write_text("uncommitted work in the canonical tree")                  # must not matter, must not be in the tree that is tested
    monkeypatch.setattr(mod, "projects_root", lambda: str(tmp_path / "projects"))
    seen = []

    def answer(tool, args, timeout=0):
        tree = tmp_path / "projects" / ".worktrees" / args["worktree"] / args["app"]
        seen.append((args["suite"], args["worktree"], (tree / "a.txt").read_text()))
        return {"exit_code": 0, "output": "Tests  3 passed (3)\n"}
    monkeypatch.setattr(serverkit, "sk_call", answer)
    got = mod.run_app("app", "unit", 600, tip, offered={"unit", "deps"})
    assert got["completed"] is True and got["failures"] == []
    assert [one[0] for one in seen] == ["deps", "unit"] and {one[1] for one in seen} == {"nightly-app"}      # dependencies first, one tree key
    assert {one[2] for one in seen} == {"committed"}                                         # the tip's file, not the dirty one
    assert not (tmp_path / "projects" / ".worktrees" / "nightly-app").exists() and "nightly-app" not in run("worktree", "list")


def test_the_clean_worktree_is_removed_when_the_run_fails_and_a_bad_tip_is_not_measured(monkeypatch, tmp_path):
    import rigcore.serverkit as serverkit
    mod = load()
    repo, run, tip = _repo(tmp_path)
    monkeypatch.setattr(mod, "projects_root", lambda: str(tmp_path / "projects"))

    def boom(*a, **k):
        raise RuntimeError("serverkit fell over")
    monkeypatch.setattr(serverkit, "sk_call", boom)
    try:
        mod.run_app("app", "unit", 600, tip)
        raise AssertionError("must raise")
    except RuntimeError:
        pass
    assert not (tmp_path / "projects" / ".worktrees" / "nightly-app").exists()              # also after a failure
    got = mod.run_app("app", "unit", 600, "f" * 40)
    assert got["completed"] is False and "clean worktree" in got["why"] and not (tmp_path / "projects" / ".worktrees" / "nightly-app").exists()


def test_an_undeclared_project_is_named_in_the_notice_once_not_every_night(monkeypatch):
    mod = load()
    text, _urgent = mod.notice_text("2026-11-21", [], [], 10, ["p", "q"])
    assert "no whole test suite declared" in text and "p, q" in text and ".freellm/toolchain" in text
    assert mod.notice_text("2026-11-21", [], [], 10, []) == ("", False)
