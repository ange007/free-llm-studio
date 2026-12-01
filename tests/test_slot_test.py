"""rig/pt.py (the CT 109 half of rig/slot-test): the parts that decide - argument parsing, seats, which baseline, which test
modules a changed file selects, which failures are new. The runs themselves are proven live on CT 109, not here."""
import importlib.util
import os
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load():
    spec = importlib.util.spec_from_file_location("pt_under_test", os.path.join(ROOT, "rig", "pt.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pt = _load()


def test_no_arguments_is_an_error_not_the_full_suite():
    with pytest.raises(ValueError):
        pt.parse_args([])


@pytest.mark.parametrize("args,mode,rest", [
    (["--affected"], "affected", []),
    (["--affected", "-k", "heir"], "affected", ["-k", "heir"]),
    (["-x", "--full"], "full", ["-x"]),
    (["--baseline"], "baseline", []),
    (["tests/test_a.py", "tests/test_b.py"], "narrow", ["tests/test_a.py", "tests/test_b.py"]),
    (["-k", "heir"], "narrow", ["-k", "heir"]),
])
def test_the_mode_comes_from_the_flag_and_the_rest_goes_to_pytest(args, mode, rest):
    assert pt.parse_args(args) == (mode, rest)


def test_a_full_run_has_the_single_seat_and_a_narrow_run_two():
    full_locks, full_n, full_t, _ = pt.seat_for("full")
    narrow_locks, narrow_n, narrow_t, _ = pt.seat_for("narrow")
    assert full_locks == ["suite-seat-1"] and full_n == 3 and full_t == 3000
    assert len(narrow_locks) == 2 and narrow_n == 2 and narrow_t == 600
    assert not set(full_locks) & set(narrow_locks)
    assert pt.seat_for("affected") == pt.seat_for("narrow")
    assert pt.seat_for("baseline")[0] == full_locks


def test_the_baseline_with_the_fewest_differing_files_wins_then_the_newest():
    assert pt.pick_baseline({}) is None
    assert pt.pick_baseline({"a": (40, 100), "b": (3, 50), "c": (3, 90)}) == "c"


def test_a_changed_source_selects_the_modules_that_name_its_path_or_its_file_name():
    tests = {
        "tests/test_ship.py": "subprocess.run(['rig/rig-ship', '--check'])",
        "tests/test_other.py": "calls rig-ship in a comment",
        "tests/test_none.py": "nothing here",
    }
    got = pt.static_modules({"rig/rig-ship": None}, tests)
    assert sorted(got) == ["tests/test_other.py", "tests/test_ship.py"]


def test_a_generic_file_name_is_matched_by_its_full_path_only():
    tests = {"tests/test_a.py": "see README.md", "tests/test_b.py": "reads docs/README.md"}
    assert sorted(pt.static_modules({"docs/README.md": None}, tests)) == ["tests/test_b.py"]


def test_a_changed_test_module_selects_itself():
    got = pt.static_modules({"tests/test_x.py": None}, {"tests/test_x.py": "", "tests/test_y.py": "tests/test_x.py"})
    assert sorted(got) == ["tests/test_x.py"]


def test_a_changed_file_the_database_never_met_is_blind():
    assert pt.blind_files(["a.py", "rig/rig-ship", "b.json"], {"a.py", "z.py"}) == ["b.json", "rig/rig-ship"]


def test_a_baseline_is_built_in_chunks_that_keep_every_module_once():
    mods = ["tests/test_%03d.py" % i for i in range(250)]
    parts = pt.chunks_of(mods, 100)
    assert [len(p) for p in parts] == [100, 100, 50]
    assert sum(parts, []) == mods
    assert pt.chunks_of([], 100) == []


def _full_run(monkeypatch, tmp_path, mods, rcs, testmon=False, chunked_env="", load=(0.1, 8)):
    """`run_full` over `mods` with run_pytest stubbed: the list of (modules, rest of the args) of every pytest process it started."""
    monkeypatch.setattr(pt, "read_tests", lambda d: {m: "" for m in mods})
    monkeypatch.setattr(pt, "CHUNK_FULL", 2)
    monkeypatch.setattr(pt, "host_load", lambda: load)
    monkeypatch.setattr(pt, "CHUNK_MODULES", 2)
    monkeypatch.delenv("RIG_TEST_CHUNKED", raising=False)
    if chunked_env:
        monkeypatch.setenv("RIG_TEST_CHUNKED", chunked_env)
    started, answers = [], list(rcs)

    def run_pytest(d, mode, args, log, testmon=False, noselect=False, timeout=None, env_extra=None):
        started.append(([a for a in args if a.endswith(".py")], [a for a in args if not a.endswith(".py")], timeout))
        return answers.pop(0) if answers else 0

    monkeypatch.setattr(pt, "run_pytest", run_pytest)
    rc = pt.run_full(str(tmp_path), "full", [], str(tmp_path / "log"), testmon)
    return rc, started


MODS = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/tier2/test_d.py"]


def test_a_full_run_is_one_pytest_process_per_directory_and_names_the_worker_memory_limit(monkeypatch, tmp_path):
    rc, started = _full_run(monkeypatch, tmp_path, MODS, [])
    assert rc == 0
    assert [s[0] for s in started] == [MODS[:3], MODS[3:]], "the top-level modules in one run, tier2 apart (its conftest would shadow)"
    assert all("--worker-rss-limit-mb=%d" % pt.WORKER_RSS_LIMIT_MB in s[1] for s in started)


def test_a_whole_run_that_dies_is_run_again_in_chunks_and_the_failures_of_a_finished_one_are_kept(monkeypatch, tmp_path):
    rc, started = _full_run(monkeypatch, tmp_path, MODS, [124, 0, 1, 0])      # the whole top-level run times out; its chunks: green, red; then tier2
    assert rc == 1
    assert [s[0] for s in started] == [MODS[:3], MODS[:2], MODS[2:3], MODS[3:]]
    rc, _ = _full_run(monkeypatch, tmp_path, MODS, [137, 4])                 # killed, then a chunk that cannot start: that exit code is the answer
    assert rc == 4


def test_the_chunks_are_still_there_when_asked_for_and_a_testmon_baseline_stays_in_them(monkeypatch, tmp_path):
    _, started = _full_run(monkeypatch, tmp_path, MODS, [], chunked_env="1")
    assert [s[0] for s in started] == [MODS[:2], MODS[2:3], MODS[3:]]
    _, started = _full_run(monkeypatch, tmp_path, MODS, [], testmon=True)
    assert [s[0] for s in started] == [MODS[:2], MODS[2:3], MODS[3:]]


def test_tier2_modules_never_share_a_pytest_run_with_the_top_level_ones():
    got = pt.by_dir(["tests/tier2/test_b.py", "tests/test_z.py", "tests/test_a.py", "tests/tier2/test_a.py"])
    assert got == [["tests/test_a.py", "tests/test_z.py"], ["tests/tier2/test_a.py", "tests/tier2/test_b.py"]]
    assert pt.by_dir([]) == []


def _tree(root, relpaths):
    for rel in relpaths:
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("# a test\n")


def test_a_release_only_suite_is_never_discovered_by_a_full_or_affected_run(tmp_path):
    """The two-version gate (design s4) and the mutation evidence refuse to run without the immutable
    pair of commit SHAs `cut` hands them, so a discovery run that collected them would be red for a
    missing argument rather than for the change it was asked about. `cut` runs them in its own slot; a
    narrow run may still name them by hand (that is a narrow run, not a discovery one)."""
    _tree(str(tmp_path), ["tests/test_a.py", "tests/two-version/test_two_version_gate.py",
                          "tests/mutation/test_producer_mutation.py", "tests/tier2/test_b.py"])
    found = pt.read_tests(str(tmp_path))
    assert sorted(found) == ["tests/test_a.py", "tests/tier2/test_b.py"]
    assert not any(m.startswith(pt.RELEASE_ONLY_DIRS) for m in found), "a release-only module was discovered"
    assert pt.by_dir(sorted(found)) == [["tests/test_a.py"], ["tests/tier2/test_b.py"]]


def test_the_release_only_directories_of_this_tree_are_the_ones_the_suites_name():
    """The constant and the tree agree: a release-only suite that is not named here would be collected by
    every full run, and a name without a suite would hide tests from nothing at all."""
    for rel in pt.RELEASE_ONLY_DIRS:
        assert os.path.isdir(os.path.join(ROOT, rel)), "%s is release-only but has no suite" % rel
    assert not set(pt.RELEASE_ONLY_DIRS) & {"tests", "tests/tier2", "tests/tier3"}
    assert "tests/two-version" in pt.RELEASE_ONLY_DIRS and "tests/mutation" in pt.RELEASE_ONLY_DIRS


def test_the_summary_of_several_pytest_processes_is_added_up():
    log = "x\n377 passed, 2 skipped, 69 warnings in 46.24s\nFAILED t::a - boom\n4 passed, 1 failed in 0.42s (0:00:00)\n18 deselected in 0.17s\n"
    assert pt.summary_of(log) == "381 passed, 1 failed, 2 skipped, 18 deselected"
    assert pt.summary_of("collected nothing") == "no tests ran"


def test_the_modules_that_depend_on_a_changed_file_are_read_off_the_testmon_database(tmp_path):
    import sqlite3
    db = str(tmp_path / ".testmondata")
    con = sqlite3.connect(db)
    con.executescript("""
        create table file_fp (id integer primary key, filename text);
        create table test_execution (id integer primary key, test_name text);
        create table test_execution_file_fp (test_execution_id integer, fingerprint_id integer);
        insert into file_fp values (1, 'rig/a.py'), (2, 'rig/b.py'), (3, 'tests/test_x.py'), (4, 'tests/test_y.py');
        insert into test_execution values (1, 'tests/test_x.py::test_one'), (2, 'tests/test_x.py::test_two[p]'), (3, 'tests/test_y.py::test_three');
        insert into test_execution_file_fp values (1, 1), (1, 3), (2, 2), (2, 3), (3, 2), (3, 4);
    """)
    con.commit()
    con.close()
    assert pt.db_files(db) == {"rig/a.py", "rig/b.py", "tests/test_x.py", "tests/test_y.py"}
    assert pt.db_dependents(db, ["rig/a.py"]) == {"tests/test_x.py"}
    assert pt.db_dependents(db, ["rig/b.py"]) == {"tests/test_x.py", "tests/test_y.py"}
    assert pt.db_dependents(db, ["rig/nothing.py"]) == set()
    assert pt.db_test_count(db) == 3


def test_only_failures_outside_the_baseline_are_new():
    assert pt.failures_not_in(["FAILED t::a", "FAILED t::b", "ERROR t::c"], ["FAILED t::a"]) == ["ERROR t::c", "FAILED t::b"]


@pytest.mark.skipif(os.name == "nt", reason="the client is a bash script run from a Linux or Git Bash shell on a real checkout")
def test_the_client_refuses_a_bad_slot_and_a_missing_request_before_it_touches_the_network():
    script = os.path.join(ROOT, "rig", "slot-test")
    bad = subprocess.run(["bash", script, "Bad_Slot", "tests/x.py"], capture_output=True, text=True, cwd=ROOT)
    assert bad.returncode == 2 and "lowercase" in bad.stdout
    bare = subprocess.run(["bash", script, "okslot"], capture_output=True, text=True, cwd=ROOT)
    assert bare.returncode == 2 and "asked for by name" in bare.stdout


@pytest.mark.parametrize("args,mode,rest", [
    (["--tier3"], "tier3", []),
    (["--tier3", "tests/tier3/test_task_page.py"], "tier3", ["tests/tier3/test_task_page.py"]),
    (["-k", "contrast", "--tier3"], "tier3", ["-k", "contrast"]),
    (["--panel-smoke"], "smoke", []),
    (["--panel-smoke", "https://127.0.0.1:8100"], "smoke", ["https://127.0.0.1:8100"]),
])
def test_tier3_and_the_panel_smoke_are_modes_of_their_own(args, mode, rest):
    assert pt.parse_args(args) == (mode, rest)


def test_a_tier3_run_is_one_worker_one_browser_and_a_narrow_seat():
    locks, workers, timeout, _ = pt.seat_for("tier3")
    assert locks == pt.seat_for("narrow")[0] and workers == 1, "one pytest worker = one Chromium, inside the same test cap"
    assert timeout > pt.seat_for("narrow")[2], "~260 browser tests take longer than a narrow run's ten minutes"
    assert pt.seat_for("smoke")[0] == locks


def test_tier3_runs_the_directory_unless_files_are_named():
    assert pt.tier3_args([]) == ["tests/tier3"]
    assert pt.tier3_args(["-k", "contrast"]) == ["-k", "contrast", "tests/tier3"]
    assert pt.tier3_args(["tests/tier3/test_task_page.py"]) == ["tests/tier3/test_task_page.py"]


def test_a_full_run_says_tier3_did_not_run_and_a_tier3_run_does_not(tmp_path, capsys):
    log = tmp_path / "log"
    log.write_text("100 passed in 5.0s\n", encoding="utf-8")
    pt.report("full", str(tmp_path), str(log), 0, 0)
    assert "NOT RUN" in capsys.readouterr().out
    pt.report("tier3", str(tmp_path), str(log), 0, 0)
    assert "NOT RUN" not in capsys.readouterr().out


# ---- --full --coverage: the summary, the delta and the dropped files (the measured run itself is proven live on CT 109)

def _data(root, files):
    return {"files": {"%s/%s" % (root, p): {"summary": {"num_statements": n, "covered_lines": c}} for p, (n, c) in files.items()}}


def test_the_coverage_flag_is_split_off_and_only_goes_with_the_full_suite():
    assert pt.split_coverage(["--full", "--coverage", "-x"]) == (True, ["--full", "-x"])
    assert pt.split_coverage(["--full"]) == (False, ["--full"])
    assert pt.parse_args(pt.split_coverage(["--coverage", "--full"])[1]) == ("full", [])
    with pytest.raises(SystemExit):
        pt.run("s", "0" * 40, ["--affected", "--coverage"])


@pytest.mark.parametrize("path,area", [
    ("devtools-stacks/rig-core/rigcore/git.py", "rigcore"),
    ("devtools-stacks/host-scripts/review-server", "host-scripts"),
    ("devtools-stacks/app-host-scripts/sk-run", "app-host-scripts"),
    ("devtools-stacks/canvas-workspace/hooks/x.py", "canvas-workspace"),
    ("devtools-stacks/studio-bridge/goal-watch.py", "studio-bridge"),
    ("rig/pt.py", "rig/ tools"),
    ("core/litellm/model-guard", "core/"),
    ("measurements/x.py", "other"),
])
def test_a_path_belongs_to_one_area(path, area):
    assert pt.area_of(path) == area


def test_the_table_is_cut_to_repo_paths_and_adds_up_per_area():
    t = pt.cov_table(_data("/var/lib/rig-slots/s", {"rig/pt.py": (100, 40), "rig/slot-test": (10, 10), "core/a.py": (50, 25), "rig/empty.py": (0, 0)}),
                     "/var/lib/rig-slots/s")
    assert t["files"] == {"rig/pt.py": [100, 40], "rig/slot-test": [10, 10], "core/a.py": [50, 25]}
    assert t["areas"] == {"rig/ tools": [110, 50], "core/": [50, 25]}
    assert t["total"] == [160, 75]


def test_the_summary_gives_the_total_the_areas_and_the_delta_against_the_last_record():
    prev = pt.cov_table(_data("/r", {"rig/a.py": (100, 80), "core/b.py": (100, 50)}), "/r")
    now = pt.cov_table(_data("/r", {"rig/a.py": (100, 60), "core/b.py": (100, 60), "rig/new.py": (10, 0)}), "/r")
    text = "\n".join(pt.cov_summary(now, prev, "abcdef0123456789"))
    assert "coverage: 57.14% of 210 lines in 3 files (-7.86) against abcdef01" in text   # 120/210 against 130/200
    assert "(+10.00)" in text                                                          # core/ went from 50 to 60
    assert "rig/a.py" in text and "80.0% ->  60.0%" in text and "(+20 missed lines)" in text
    assert "core/b.py" not in text.split("files that dropped")[1]


def test_without_an_earlier_record_there_is_nothing_to_compare_and_nothing_dropped():
    now = pt.cov_table(_data("/r", {"rig/a.py": (10, 5)}), "/r")
    text = "\n".join(pt.cov_summary(now))
    assert "no earlier record" in text and "dropped" not in text


def test_a_file_drops_only_when_it_lost_half_a_point_and_the_worst_come_first():
    prev = {"files": {"a": [1000, 900], "b": [100, 90], "c": [100, 90], "gone": [10, 10]}}
    now = {"files": {"a": [1000, 896], "b": [100, 50], "c": [100, 95], "new": [5, 0]}}
    assert [r[0] for r in pt.dropped_files(now, prev)] == ["b"]
    assert [r[0] for r in pt.dropped_files(now, prev, min_pts=0.3)] == ["b", "a"]
    assert pt.dropped_files(now, prev, limit=1) == [("b", 90.0, 50.0, 40)]


def test_the_record_carries_the_sha_the_totals_and_every_file():
    now = pt.cov_table(_data("/r", {"rig/a.py": (10, 5)}), "/r")
    rec = pt.cov_record("f" * 40, now, "3 passed", "2026-10-27T10:00:00+0000")
    assert rec["version"] == 1 and rec["sha"] == "f" * 40 and rec["total"] == [10, 5] and rec["files"] == {"rig/a.py": [10, 5]}
    assert set(rec) == {"version", "sha", "time", "tests", "total", "areas", "files"}


def test_the_measured_run_keeps_its_files_outside_the_tree_and_leaves_none(tmp_path, monkeypatch):
    monkeypatch.setattr(pt, "TMPROOT", str(tmp_path / "tmp"))
    tree = tmp_path / "tree"
    tree.mkdir()
    env = pt.cov_setup(str(tree), "s")
    rc = open(env["COVERAGE_PROCESS_START"]).read()
    assert "parallel = True" in rc and "source = %s" % tree in rc and "*/rig/.*.py" in rc and "*/tests/*" in rc
    assert os.path.exists(os.path.join(env["PYTHONPATH"].split(os.pathsep)[0], "sitecustomize.py"))
    (tree / ".coverage.host.1").write_text("x")
    pt.cov_cleanup("s", str(tree))
    assert not os.path.exists(pt.cov_dir("s")) and os.listdir(str(tree)) == []


def test_the_previous_record_is_the_newest_one_stored(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(pt, "BASES", str(tmp_path))
    assert pt.newest_cov_record() == (None, None)
    for i in range(7):
        p = tmp_path / ("%040d.coverage.json" % i)
        p.write_text(json.dumps({"total": [1, 1], "areas": {}, "files": {}}))
        os.utime(str(p), (1000 + i, 1000 + i))
    assert pt.newest_cov_record()[0] == "%040d" % 6


def test_a_module_that_reads_every_source_file_runs_whenever_a_source_changed():
    # 2026-11-02: a names-once check and the writes ratchet failed only in the full suite, after the ship: testmon links them to no file
    tests = {"tests/test_scan.py": pt.SCANS_MARK + "\n", "tests/test_other.py": ""}
    assert pt.scan_modules(["devtools-stacks/rig-core/rigcore/merge/squash.py"], tests) == {
        "tests/test_scan.py": ["(reads every source file)"]}
    assert pt.scan_modules(["docs/TASKS/proposed/x.md"], tests) == {}
    for name in ("test_rigcore_layers", "test_persisted_writes_ratchet", "test_task_store_readers"):
        assert pt.SCANS_MARK in open(os.path.join(ROOT, "tests", name + ".py"), encoding="utf-8").read()


def test_a_loaded_host_skips_the_whole_attempt_and_the_chunks_get_the_whole_budget(monkeypatch, tmp_path):
    """2026-11-22: at load ~25 the whole process was cut at 60% of 1500 s and the chunks ran out of time. Fake load, fake clock."""
    assert pt.whole_run_is_hopeful(load=3.0, cpus=4) and not pt.whole_run_is_hopeful(load=25.0, cpus=8)
    assert not pt.whole_run_is_hopeful(load=100.0, cpus=8) and pt.whole_run_is_hopeful(load=0.5, cpus=1)
    monkeypatch.setenv("RIG_TEST_SKIP_WHOLE_LOAD", "10")
    assert not pt.whole_run_is_hopeful(load=11.0, cpus=64) and pt.whole_run_is_hopeful(load=9.0, cpus=1)
    monkeypatch.delenv("RIG_TEST_SKIP_WHOLE_LOAD")
    assert pt.SEATS["full"][2] >= 3000 and pt.SEATS["baseline"][2] >= 3600
    clock = [1000.0]
    monkeypatch.setattr(pt.time, "time", lambda: clock[0])
    rc, started = _full_run(monkeypatch, tmp_path, MODS, [], load=(25.0, 8))
    assert rc == 0
    assert [s[0] for s in started] == [MODS[:2], MODS[2:3], MODS[3:]], "chunks only: no process over a whole directory"
    assert all(s[2] == pt.SEATS["full"][2] for s in started), "every chunk has what is left of the whole budget (clock fixed)"
    _, started = _full_run(monkeypatch, tmp_path, MODS, [], load=(0.5, 8))
    assert [s[0] for s in started] == [MODS[:3], MODS[3:]]
    assert started[0][2] == pytest.approx(pt.SEATS["full"][2] * pt.WHOLE_SHARE)
