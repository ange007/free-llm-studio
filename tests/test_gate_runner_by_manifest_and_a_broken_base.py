"""Three gate defects found live on 2026-10-12.

1. A PHP library was "mergeable" on a syntax check alone (libs/php-foundation: phpunit.xml and a composer `test` script, 186 tests
   green when run by hand): `component_gate_run` knew only `npm test`, so "Missing script" sent it to the build/syntax fallback. The
   runner now comes from the project's manifests; a project with both runs both; the fallback is for a project with no suite at all.
2. kontrl's master held a PHP parse error for thirteen days (BenefitsFieldTest.php:96): PHPUnit exited 255 before any test, every
   room's run crashed, four rooms looped on an edit they were forbidden to make. A base that does not LOAD is measured, announced once,
   held by the dispatcher, told to the running rooms - and a room whose run died of that very failure is not charged a round.
3. How a049dad merged (kontrl-tariff-34, room 16e641ba): its record read test_green True at a head of 2026-09-27 (432 passed), the tree
   was gone (`validate: 0 ok | 9 не перевірено`, every file "no such file in the tree", read as ok) and the stale-run guard answered
   "valid" for what it could not read. Each of those three now fails closed.
Everything is stubbed at the module boundary: no sk-run, no canvas, no network.
"""
import importlib
import json
import time

import conftest

PHPUNIT_OK = {"exit_code": 0, "output": "PHPUnit 11.5.1\n\nOK (186 tests, 612 assertions)\n"}
PHPUNIT_RED = {"exit_code": 1, "output": "PHPUnit 11.5.1\n\nFAILURES!\nTests: 186, Assertions: 600, Failures: 2.\n"}
NPM_MISSING = {"exit_code": 1, "output": "npm error Missing script: \"test\"\n"}
NPM_OK = {"exit_code": 0, "output": " Test Files  3 passed (3)\n      Tests  12 passed (12)\n"}
PARSE_ROOM = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected identifier \"єктів\", expecting \")\" in "
                                           "/workspace/.worktrees/6fa7fc88/kontrl/tests/Unit/Tariff/BenefitsFieldTest.php on line 96\n"}
PARSE_BASE = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected identifier \"єктів\", expecting \")\" in "
                                           "/app/tests/Unit/Tariff/BenefitsFieldTest.php on line 96\n"}
BROKEN = "tests/Unit/Tariff/BenefitsFieldTest.php:96 Parse error: syntax error, unexpected identifier \"єктів\", expecting \")\""


def _manifests(**files):
    """What the manifest probe prints: `@@@<file>` and its text for every file the project has, then `@@@END`."""
    return "".join("@@@%s\n%s\n" % (name, text) for name, text in files.items()) + "@@@END\n"


COMPOSER_AND_XML = {"composer.json": json.dumps({"scripts": {"test": "phpunit"}}), "phpunit.xml": "<phpunit/>"}
PACKAGE_TEST = {"package.json": json.dumps({"scripts": {"test": "vitest run"}})}


def _fresh(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


class _Sk:
    """A scripted serverkit: `{tool: answer}`, every call recorded."""

    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    def __call__(self, tool, args, timeout=1000):
        self.calls.append((tool, dict(args)))
        if tool not in self.answers:
            raise AssertionError("unexpected serverkit call %s %s" % (tool, args))
        return self.answers[tool]

    @property
    def tools(self):
        return [t for t, _ in self.calls]


def _gate(bridge, manifests, sk, project="libs/php-foundation"):
    m = bridge.module
    m.oh_post = lambda path, body: {"stdout": manifests}
    m.sk_call = sk
    m.package_roots = lambda p: []
    m.changed_file_paths = lambda p, b: []
    m.changed_code_file_paths = lambda p, b: ["src/A.php"]
    return m


# ----------------------------------------------------------------------------------------------- 1. the runner by manifest

def test_manifests_decide_the_runner(bridge):
    m = bridge.module
    for files, want in ((COMPOSER_AND_XML, {"npm": False, "php": True, "e2e": False, "typecheck": False, "build": False}),
                        ({"phpunit.xml.dist": "<phpunit/>"}, {"npm": False, "php": True, "e2e": False, "typecheck": False, "build": False}),
                        (PACKAGE_TEST, {"npm": True, "php": False, "e2e": False, "typecheck": False, "build": False}),
                        (dict(PACKAGE_TEST, **COMPOSER_AND_XML), {"npm": True, "php": True, "e2e": False, "typecheck": False, "build": False}),
                        ({"package.json": "{}", "composer.json": json.dumps({"scripts": {"lint": "x"}})},
                         {"npm": False, "php": False, "e2e": False, "typecheck": False, "build": False})):
        m.oh_post = lambda path, body, files=files: {"stdout": _manifests(**files)}
        assert m.project_runners("libs/x", "task/x") == want, files
    m.oh_post = lambda path, body: {"stdout": "git: not a repository"}
    assert m.project_runners("libs/x", "task/x") is None, "an unreadable project is not read as one with no suite"


def test_the_manifests_are_read_from_the_branch(bridge):
    m, seen = bridge.module, []
    m.oh_post = lambda path, body: (seen.append(body["command"]), {"stdout": _manifests(**PACKAGE_TEST)})[1]
    m.project_runners("libs/x", "task/x-1")
    assert 'show "task/x-1:$f"' in seen[0]


def test_a_php_library_is_gated_by_its_phpunit_not_by_a_syntax_check(bridge):
    sk = _Sk(run_phpunit=PHPUNIT_OK, run_npm_script=NPM_MISSING, validate_code={"exit_code": 0, "output": "OK"})
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), sk)
    ok, line, excerpt, scope = m.component_gate_run("libs/php-foundation", "6fa7fc88", branch="task/pf-04")
    assert ok is True and scope == "повний" and "186 tests" in line, (ok, line, scope)
    assert sk.tools == ["run_phpunit"], "no npm call and no syntax fallback for a project that has a suite"
    assert sk.calls[0][1] == {"app": "php-foundation", "worktree": "6fa7fc88", "timeout": 1500}


def test_a_red_phpunit_is_red_and_is_never_forgiven_against_the_base(bridge):
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), _Sk(run_phpunit=PHPUNIT_RED))
    report = {}
    ok, line, excerpt, scope = m.component_gate_run("libs/php-foundation", "k", branch="task/x", report=report)
    assert ok is False and "FAILURES" in excerpt + line
    assert "said" not in report, "phpunit prints no per-test identities: nothing for the base comparison to forgive by"


def test_a_project_with_both_suites_runs_both(bridge):
    sk = _Sk(run_phpunit=PHPUNIT_OK, run_npm_script=NPM_OK)
    m = _gate(bridge, _manifests(**dict(PACKAGE_TEST, **COMPOSER_AND_XML)), sk)
    ok, line, _e, _s = m.component_gate_run("libs/both", "k", branch="task/x")
    assert ok is True and sorted(sk.tools) == ["run_npm_script", "run_phpunit"] and "npm:" in line and "phpunit:" in line
    red = _Sk(run_phpunit=PHPUNIT_RED, run_npm_script=NPM_OK)
    m = _gate(bridge, _manifests(**dict(PACKAGE_TEST, **COMPOSER_AND_XML)), red)
    assert m.component_gate_run("libs/both", "k", branch="task/x")[0] is False, "green npm cannot cover a red phpunit"


def test_the_syntax_fallback_is_for_a_project_with_no_suite_at_all(bridge):
    sk = _Sk(run_npm_script=NPM_MISSING, validate_code={"exit_code": 0, "output": "OK src/A.php"})
    m = _gate(bridge, _manifests(**{"package.json": "{}"}), sk)
    ok, line, _e, scope = m.component_gate_run("libs/none", "k", branch="task/x")
    assert ok is True and scope == "лише синтаксис" and "validate_code" in sk.tools
    # an unreadable manifest probe keeps the old path (npm first), it does not invent a suite
    sk = _Sk(run_npm_script=NPM_OK)
    m = _gate(bridge, "no marker", sk)
    assert m.component_gate_run("libs/none", "k", branch="task/x")[0] is True and sk.tools == ["run_npm_script"]


def test_a_phpunit_run_that_printed_no_summary_is_never_green(bridge):
    sk = _Sk(run_phpunit={"exit_code": 255, "output": "PHP Fatal error: Out of memory"})
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), sk)
    ok, line, _e, _s = m.component_gate_run("libs/php-foundation", "k", branch="task/x")
    assert ok is None and "не надрукував підсумку" in line
    zero = _Sk(run_phpunit={"exit_code": 0, "output": "No tests executed!"})
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), zero)
    assert m.component_gate_run("libs/php-foundation", "k", branch="task/x")[0] is None, "exit 0 with no test is not a pass"


# ------------------------------------------------------------------------------------------------ 2. a broken base

def test_a_load_failure_reads_the_same_wherever_it_ran():
    result = _fresh("rigcore.actions.result")
    room, base = result.load_failure(PARSE_ROOM["output"]), result.load_failure(PARSE_BASE["output"])
    assert room == base == BROKEN
    assert result.load_failure("PHP Fatal error:  Uncaught Error: Class \"X\" not found in /app/app/Models/User.php:12") \
        == "app/Models/User.php:12 Fatal error: Uncaught Error: Class \"X\" not found"
    assert result.load_failure("SyntaxError: Unexpected token '}'") == "SyntaxError: Unexpected token '}'"
    assert result.load_failure("Tests: 3 failed, 9 passed") == ""
    assert result.crashed(PARSE_ROOM["output"], 255) and not result.crashed("Tests: 1 failed, 3 passed", 2)
    assert not result.crashed("OK (3 tests)", 0) and not result.crashed("whatever", None)


def test_the_base_run_names_a_suite_that_did_not_load(tmp_path, monkeypatch):
    onbase = _fresh("rigcore.onbase")
    store = str(tmp_path / "base-failures.json")
    calls = []
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=1000: (calls.append(tool), PARSE_BASE)[1])
    seen = onbase.failures_on_base("kontrl", "b1", store)
    assert seen["state"] == "unmeasured" and seen["broken"] == BROKEN
    assert onbase.base_broken("kontrl", "b1", store) == BROKEN and calls == ["run_tests"], "measured once per base head"
    # a PHP library is measured by its phpunit, under its own key
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=1000: (calls.append(tool), PARSE_BASE)[1])
    assert onbase.base_broken("libs/php-foundation", "b1", store, runner=onbase.PHP) == BROKEN and calls[-1] == "run_phpunit"
    # tests that FAIL are not a base that does not load
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=1000: PHPUNIT_RED)
    assert onbase.base_broken("vicus", "b1", store) == ""
    # and a base that loads is green
    monkeypatch.setattr(onbase._serverkit, "sk_call", lambda tool, args, timeout=1000: PHPUNIT_OK)
    assert onbase.base_broken("kontrl", "b2", store) == ""


def test_the_note_is_news_once_per_head_and_failure(tmp_path):
    parked = _fresh("rigcore.common.parked")
    folder = str(tmp_path)
    assert parked.note_base_broken(folder, "kontrl", "h1", BROKEN) is True
    assert parked.note_base_broken(folder, "kontrl", "h1", BROKEN) is False
    assert parked.read_base_broken(folder, "kontrl")["line"] == BROKEN
    assert parked.note_base_broken(folder, "kontrl", "h2", BROKEN) is True, "a moved base that is still broken is news again"
    assert parked.clear_base_broken(folder, "kontrl") is True and parked.read_base_broken(folder, "kontrl") == {}
    assert parked.clear_base_broken(folder, "kontrl") is False


def test_a_broken_base_is_announced_once_and_the_running_rooms_are_told(bridge, tmp_path, monkeypatch):
    bb = importlib.import_module("rigcore.basebroken")
    monkeypatch.setattr(bb._config, "SNAP_DIR", str(tmp_path))
    for cid, extra in (("aaaaaaaa-1", {}), ("bbbbbbbb-2", {"merged": True}), ("cccccccc-3", {}), ("dddddddd-4", {"review_of": "x"})):
        row = dict({"projects": ["kontrl"], "branch": "task/" + cid}, **extra)
        (tmp_path / ("%s.goal.json" % cid)).write_text(json.dumps(row), encoding="utf-8")
    (tmp_path / "eeeeeeee-5.goal.json").write_text(json.dumps({"projects": ["vicus"], "branch": "b"}), encoding="utf-8")
    sent, said = [], []
    monkeypatch.setattr(bb._canvas, "conversation_status", lambda cid: "idle" if cid.startswith("cccc") else "running")
    monkeypatch.setattr(bb._canvas, "send_message", lambda cid, text: sent.append((cid, text)))
    monkeypatch.setattr(bb._notify, "say_all", lambda text: said.append(text))
    assert bb.announce("kontrl", "h1", BROKEN) is True
    assert bb.announce("kontrl", "h1", BROKEN) is False
    assert len(said) == 1 and BROKEN in said[0], "ONE rig notice"
    assert [cid for cid, _t in sent] == ["aaaaaaaa-1"], "only the project's running, unmerged, non-reviewer rooms"
    assert "do NOT edit files outside your task's scope" in sent[0][1] and BROKEN in sent[0][1]


def test_a_room_run_that_died_of_the_base_failure_is_not_the_rooms(bridge, monkeypatch):
    bb = importlib.import_module("rigcore.basebroken")
    told = []
    monkeypatch.setattr(bb, "announce", lambda project, head, line, runner="": told.append((project, line)) or True)
    monkeypatch.setattr(bb, "measure", lambda project, runner="": ("h1", BROKEN))
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), _Sk(run_phpunit=PARSE_ROOM))
    report = {}
    ok, line, _e, _s = m.component_gate_run("libs/php-foundation", "k", branch="task/x", report=report)
    assert ok is None and report["base_broken"] == BROKEN and "база проєкту зламана" in line
    assert told == [("libs/php-foundation", BROKEN)]
    # another failure than the base's is the room's own: not excused
    other = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected '}' in /app/src/Mine.php on line 7\n"}
    m = _gate(bridge, _manifests(**COMPOSER_AND_XML), _Sk(run_phpunit=other))
    report = {}
    ok, line, _e, _s = m.component_gate_run("libs/php-foundation", "k", branch="task/x", report=report)
    assert ok is None and "base_broken" not in report and "не надрукував підсумку" in line


def test_the_gate_records_the_base_broken_run_on_the_room_and_a_measured_run_clears_it(bridge, monkeypatch):
    bb = importlib.import_module("rigcore.basebroken")
    monkeypatch.setattr(bb, "announce", lambda *a, **k: True)
    monkeypatch.setattr(bb, "measure", lambda project, runner="": ("h1", BROKEN))
    m = _gate(bridge, "", _Sk(run_tests=PARSE_ROOM), project="kontrl")
    m.save_goal("bb-room", {"objective": "x", "projects": ["kontrl"], "branch": "task/x", "worktree": "/w/bb-room"})
    m.branch_head = lambda cid, project: "head1"
    m.room_tree_retired = lambda cid, row=None: ""
    green, said = m.gate_run("bb-room")
    row = m.recall_goal("bb-room")
    assert green is None and "база проєкту зламана" in said, (green, said)
    assert "test_green" not in row and row["test_base_broken"].startswith("kontrl: ") and row["test_base_broken_head"] == "head1"
    m.sk_call = _Sk(run_tests=PHPUNIT_OK)
    m.branch_head = lambda cid, project: "head2"
    green, _said = m.gate_run("bb-room")
    row = m.recall_goal("bb-room")
    assert green is True and "test_base_broken" not in row


def test_a_round_charged_to_a_base_failure_is_given_back_whatever_the_cap_says():
    fixbudget = _fresh("rigcore.common.fixbudget")
    row = {fixbudget.MARK: 1, "auto_fix_rounds": 3, "fix_rounds_refunded": fixbudget.SIDE_CAP}
    assert fixbudget.refund(dict(row)) is False, "an ordinary refund is capped"
    assert fixbudget.refund(row, counted=False) is True
    assert row["auto_fix_rounds"] == 2 and row["fix_rounds_refunded"] == fixbudget.SIDE_CAP, "and it is not counted against the cap"


def test_a_rejection_over_a_broken_base_does_not_move_the_ladder():
    ladder = _fresh("rigcore.common.ladder")
    rounds = [{"verdict": "changes", "base_broken": True}, {"verdict": "changes", "base_broken": True}]
    base = {"model_ladder": {"lanes": ["code", "strong"]}, "review_rounds_history": rounds}
    assert ladder.state_of(base)["rejections"] == 0
    own = {"model_ladder": {"lanes": ["code", "strong"]}, "review_rounds_history": rounds + [{"verdict": "changes"}]}
    assert ladder.state_of(own)["rejections"] == 1


def test_the_dispatcher_holds_a_project_whose_base_is_broken_and_lifts_it(autodispatch, tmp_path):
    ad = autodispatch
    parked = importlib.import_module("rigcore.common.parked")
    ad.GOAL_DIR = str(tmp_path)
    assert parked.note_base_broken(ad.GOAL_DIR, "kontrl", "h1", BROKEN, "") is True
    usable, why, category = ad.project_usable("kontrl", {}, {}, {}, {})
    assert usable is False and category == "held" and "its base is broken" in why and BROKEN in why
    assert ad.hold_code(why) == "base_broken"
    holds = importlib.import_module("rigcore.panel.holds")
    assert holds.line("base_broken", why) and BROKEN.split(" ")[0] in holds.line("base_broken", why)
    assert holds.UNBLOCK["base_broken"]
    # the next look, after RETRY: the base loads again (a suite that reports failing tests loads too) - the hold is lifted
    entry = parked.read_base_broken(ad.GOAL_DIR, "kontrl")
    parked.note_base_broken(ad.GOAL_DIR, "kontrl", "h1", BROKEN, "", now=time.time() - 3600)
    assert entry
    ad.rig_onbase.recheck_broken = lambda project, runner="": ("red", "")
    usable, why, _category = ad.project_usable("kontrl", {}, {}, {}, {})
    assert "base is broken" not in why and parked.read_base_broken(ad.GOAL_DIR, "kontrl") == {}
    # still broken: the hold stays and is not re-measured again for a while
    parked.note_base_broken(ad.GOAL_DIR, "kontrl", "h1", BROKEN, "", now=time.time() - 3600)
    ad.rig_onbase.recheck_broken = lambda project, runner="": ("red", BROKEN)
    usable, why, _category = ad.project_usable("kontrl", {}, {}, {}, {})
    assert usable is False and "its base is broken" in why
    ad.rig_onbase.recheck_broken = lambda project, runner="": (_ for _ in ()).throw(AssertionError("measured again at once"))
    assert ad.project_usable("kontrl", {}, {}, {}, {})[0] is False


# ------------------------------------------------------- 3. how a049dad merged: three reads that fell open, now closed

def _tariff_34_row(**extra):
    """The shape of room 16e641ba's record at the merge (2026-09-29): a green run of an OLDER head, an approval, validate ok."""
    row = {"branch": "task/kontrl-kontrl-tariff-34-benefits-no-16e641ba", "projects": ["kontrl"], "review_ok": True, "review_rounds": 3,
           "test_green": True, "test_scope": "повний", "test_head": "b877bdcd8bc799df2fb91afe3249be598ca86dcc",
           "test_line": "kontrl: Tests: 432 passed (1254 assertions)", "validate_ok": True}
    row.update(extra)
    return row


def _wire_the_rest(m):
    m.review_approval_stale = lambda cid, row=None: ""
    m.branch_without_source_change = lambda *a, **k: (False, "")
    m.hygiene_gate = lambda cid, row=None: (True, "")
    m.owner_merge_overlap = lambda projects, branch: (True, "")


def test_a_run_that_cannot_be_compared_with_the_head_is_not_valid(bridge):
    m = bridge.module
    _wire_the_rest(m)
    m.save_goal("t34", _tariff_34_row())
    row = m.recall_goal("t34")
    # 1. the head cannot be read (the room's tree is gone): was "nothing moved", so valid
    m.branch_head = lambda cid, project: None
    assert m.run_still_valid("t34", row)[0] is False
    assert m.merge_allowed("t34")[0] is False
    # 2. the diff command fails (an unknown revision answers nothing): was "no code changed"
    m.branch_head = lambda cid, project: "9c7c334fb1e3f4c353a5c098528c6e0ac0d86114"
    m.oh_post = lambda path, body: {"stdout": ""}
    assert m.run_still_valid("t34", row)[0] is False
    # 3. the diff answers: a code change after the run is stale, text only is not
    m.oh_post = lambda path, body: {"stdout": "docs/TASKS/x.md\nREADME.md\nRIG_DIFF_OK\n"}
    assert m.run_still_valid("t34", row) == (True, "")
    m.oh_post = lambda path, body: {"stdout": "tests/Unit/Tariff/BenefitsFieldTest.php\nRIG_DIFF_OK\n"}
    fresh, why = m.run_still_valid("t34", row)
    assert fresh is False and "BenefitsFieldTest.php" in why
    allowed, why = m.merge_allowed("t34")
    assert allowed is False and "BenefitsFieldTest.php" in why, "the green of 2026-09-27 does not vouch for the 2026-09-29 head"


def test_a_validate_that_saw_no_file_is_not_ok(bridge):
    m = bridge.module
    m.save_goal("t34v", {"branch": "task/t34", "projects": ["kontrl"], "worktree": "/w/t34v"})
    m.branch_head = lambda cid, project: "9c7c334"
    m.changed_code_file_paths = lambda project, branch: ["tests/Unit/Tariff/BenefitsFieldTest.php", "app/Models/User.php"]
    refused = "\n".join("REFUSED %s: no such file in the tree t34v" % p for p in m.changed_code_file_paths("kontrl", "b"))
    m.sk_call = _Sk(validate_code={"exit_code": 0, "output": refused})
    ok, line = m.validate_gate_run("t34v")
    row = m.recall_goal("t34v")
    assert ok is None and row["validate_unchecked"] is True and not row.get("validate_head"), "not cached: asked again next pass"
    allowed, why = m.validate_gate("t34v", row)
    assert allowed is False and "невідоме не є зеленим" in why
    # once the tree is back and the file is really parsed, the PARSE ERROR is what it says
    parse = "FAIL tests/Unit/Tariff/BenefitsFieldTest.php:96: Parse error: syntax error  [php -l]\nOK app/Models/User.php"
    m.sk_call = _Sk(validate_code={"exit_code": 1, "output": parse})
    m.validate_card_publish = lambda *a, **k: None
    ok, line = m.validate_gate_run("t34v")
    row = m.recall_goal("t34v")
    assert ok is False and "validate_unchecked" not in row
    assert m.validate_gate("t34v", row)[0] is False
    # a refusal that is not "the tree has no such file" (no checker for a type) still never fails a merge
    m.sk_call = _Sk(validate_code={"exit_code": 0, "output": "REFUSED a.php: no checker\nREFUSED b.php: no checker"})
    m.branch_head = lambda cid, project: "a-newer-head"
    assert m.validate_gate_run("t34v")[0] is True


def test_a_phpunit_crash_with_exit_255_is_never_a_green_run_of_an_application(bridge):
    bb = importlib.import_module("rigcore.basebroken")
    bb.measure = lambda project, runner="": ("h1", "")
    m = _gate(bridge, "", _Sk(run_tests={"exit_code": 255, "output": PARSE_ROOM["output"] + "#0 vendor/phpunit/Application.php(182)\n"}),
              project="kontrl")
    m.save_goal("t34g", {"objective": "x", "projects": ["kontrl"], "branch": "task/t34", "worktree": "/w/t34g"})
    m.branch_head = lambda cid, project: "9c7c334"
    m.room_tree_retired = lambda cid, row=None: ""
    green, said = m.gate_run("t34g")
    row = m.recall_goal("t34g")
    assert green is None and "test_green" not in row and row["test_unmeasured"]
    _wire_the_rest(m)
    m.validate_gate = lambda cid, row=None: (True, "")
    row["review_ok"] = True
    m.save_goal("t34g", row)
    allowed, why = m.merge_allowed("t34g")
    assert allowed is False and "без виміряного прогону" in why or "прогін" in why
