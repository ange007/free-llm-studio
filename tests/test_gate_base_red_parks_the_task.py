"""A red task check that no room edit can turn green is the BASE's: no fix round, one note, a park for the owner, lifted when the base moves.

Room 3f81a39d (kontrl-e2e-61 s0) sat paused six days: its check died while PHPUnit loaded the suite, on a syntax error in
`tests/Unit/Tariff/BenefitsFieldTest.php:96` - a file outside the task's FILES, which the rig refuses to let the room edit. Goal audits and fix
rounds answered "NOT complete" eight times. (a) the same check dies the same way on the base head; (b) the failure is a syntax error in a file
outside the task's FILES. Everything is stubbed at the module boundary: no sk-run, no canvas, no network.
"""
import importlib
import json

import conftest  # noqa: F401
import test_stage_check_gate as G
from rigcore.common import cause, parked

PARSE = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected identifier \"x\", expecting \")\" in "
                                      "/app/tests/Unit/Tariff/BenefitsFieldTest.php on line 96\n"}
IMPORT = {"exit_code": 255, "output": "PHP Fatal error:  Uncaught Error: Class \"App\\Gone\" not found in /app/tests/Unit/Other/OtherTest.php:12\n"}
ASSERT = {"exit_code": 2, "output": "FAILED  Tests\\Feature\\Panel\\TariffCheckoutContractTest > it x\nTests:    1 failed, 4 passed (9 assertions)\n"}
TASK = "vicus-prod-47-s1-manual-checkout-carries-hours"
STAGE0 = G.VICUS_STAGE.replace("acceptance:", "check_expect: runs\nacceptance:")


class Wired:
    def __init__(self, bridge, monkeypatch, cid, answers, text=G.VICUS_STAGE):
        self.m = bridge.module
        self.cid = cid
        self.heads = {"room": "h1", "base": "b1"}
        G._room(bridge, cid, text, project="vicus", task=TASK)
        self.m.branch_head = lambda c, p: self.heads["base" if c is None else "room"]
        self.sk = G._Sk(*answers)
        self.m.sk_call = self.sk
        self.basered = importlib.import_module("rigcore.gate.basered")
        # the suite-wide base measure is its own story (test_gate_runner_by_manifest_and_a_broken_base): here it says nothing
        monkeypatch.setattr(importlib.import_module("rigcore.basebroken"), "for_crashed_run", lambda *a, **k: "")
        self.same = True                       # the base head still has the broken file the room's branch has
        monkeypatch.setattr(self.basered, "same_on_base", lambda *a, **k: self.same)
        self.notes, self.sent = [], []
        monkeypatch.setattr(self.basered._notify, "card_note", lambda cid, text, keyboard=None: self.notes.append(text))
        monkeypatch.setattr(self.basered._canvas, "send_message", lambda cid, text: self.sent.append((cid, text)))
        monkeypatch.setattr(self.basered._canvas, "conversation_status", lambda cid: "running")

    @property
    def row(self):
        return self.m.recall_goal(self.cid)

    def parks(self):
        import rigcore.common.config as config
        return parked.read_parks(config.SNAP_DIR)


def test_load_site_reads_where_the_run_died_for_each_runner():
    result = importlib.import_module("rigcore.actions.result")
    php = result.load_site(PARSE["output"])
    assert php == {"file": "tests/Unit/Tariff/BenefitsFieldTest.php", "line": 96, "kind": "parse", "syntax": True,
                   "message": php["message"]} and "syntax error" in php["message"]
    fatal = result.load_site(IMPORT["output"])
    assert fatal["file"] == "tests/Unit/Other/OtherTest.php" and fatal["line"] == 12 and fatal["kind"] == "import" and not fatal["syntax"]
    py = result.load_site("=== ERRORS ===\n_ ERROR collecting tests/test_x.py _\ntests/test_x.py:3: in <module>\n    import gone\nE   ModuleNotFoundError: No module named 'gone'\n"
                          "=== short test summary info ===\n")
    assert py["file"] == "tests/test_x.py" and py["kind"] == "collect" and not py["syntax"]
    py2 = result.load_site("_ ERROR collecting tests/test_y.py _\nE     File \"/x/tests/test_y.py\", line 4\nE       def (:\nE   SyntaxError: invalid syntax\n")
    assert py2["syntax"] is True
    js = result.load_site(" FAIL  packages/a/b.spec.ts [ packages/a/b.spec.ts ]\nError: Failed to resolve import \"./gone\" from \"packages/a/b.spec.ts\"\n"
                          " Test Files  1 failed (1)\n")
    assert js and js["file"] == "packages/a/b.spec.ts" and not js["syntax"]
    assert result.load_site(ASSERT["output"]) is None, "a failed assertion is a loaded suite"
    assert result.load_site("") is None


def test_files_outside_the_task_are_told_from_the_ones_it_may_change():
    basered = importlib.import_module("rigcore.gate.basered")
    files = ["tests/Feature/A.php", "src/dir/", "src/*.ts"]
    assert basered.path_in_files("tests/Feature/A.php", files) and basered.path_in_files("/x/tests/Feature/A.php", files)
    assert basered.path_in_files("src/dir/deep/B.php", files) and basered.path_in_files("src/c.ts", files)
    assert not basered.path_in_files("tests/Unit/Tariff/BenefitsFieldTest.php", files)


def test_a_syntax_error_outside_the_files_is_base_red_without_a_base_run(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-b", [PARSE])
    assert w.m.check_gate_run("br-b")[0] is None
    row = w.row
    assert len(w.sk.calls) == 1, "no run on the base: a syntax error in a file the room may not edit needs none"
    assert row["base_red"]["why"] == "outside_files" and row["base_red"]["file"] == "tests/Unit/Tariff/BenefitsFieldTest.php"
    assert row["base_red"]["line_no"] == 96 and row["base_red"]["base_head"] == "b1"
    assert row["check_state"] == "unmeasured" and row["check_cause"] == cause.BASE_RED and row["task_parked"] == cause.PARK_BASE_RED
    assert cause.red_gate_reason(row) == [], "no fix round is sent for it"


def test_a_file_the_base_has_since_repaired_is_a_stale_branch_not_a_base_red(bridge, monkeypatch):
    for same in (False, None):                                        # the base's copy differs (repaired after the room branched) / git did not answer
        w = Wired(bridge, monkeypatch, "br-st-%s" % same, [PARSE])
        w.same = same
        w.m.check_gate_run("br-st-%s" % same)
        assert w.row["check_state"] == "red" and "base_red" not in w.row and not w.parks() and not w.notes


def test_same_on_base_compares_the_file_on_the_branch_with_the_base_head(bridge, monkeypatch):
    basered = importlib.import_module("rigcore.gate.basered")
    seen = []

    def bash(out):
        return lambda path, body: (seen.append(body["command"]), {"stdout": out})[1]
    monkeypatch.setattr(basered._canvas, "oh_post", bash("BASE:aaa\nBRANCH:aaa\n"))
    assert basered.same_on_base("vicus", "task/x", "b1", "tests/Unit/A.php") is True
    assert "b1:tests/Unit/A.php" in seen[0] and "task/x:tests/Unit/A.php" in seen[0]
    monkeypatch.setattr(basered._canvas, "oh_post", bash("BASE:bbb\nBRANCH:aaa\n"))
    assert basered.same_on_base("vicus", "task/x", "b1", "tests/Unit/A.php") is False
    monkeypatch.setattr(basered._canvas, "oh_post", bash("BASE:none\nBRANCH:aaa\n"))
    assert basered.same_on_base("vicus", "task/x", "b1", "tests/Unit/A.php") is False, "the base does not have the file"
    monkeypatch.setattr(basered._canvas, "oh_post", bash("BASE:aaa\nBRANCH:none\n"))
    assert basered.same_on_base("vicus", "task/x", "b1", "tests/Unit/A.php") is None
    assert basered.same_on_base("vicus", "", "b1", "tests/Unit/A.php") is None


def test_the_park_carries_file_line_and_base_head_and_the_room_and_card_are_told_once(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-p", [PARSE, PARSE])
    w.m.check_gate_run("br-p")
    park = w.parks()["vicus/" + TASK]
    assert park["kind"] == cause.PARK_BASE_RED and park["cid"] == "br-p"[:8]
    assert "BenefitsFieldTest.php:96" in park["why"] and "b1" in park["why"]
    assert len(w.notes) == 1 and "BenefitsFieldTest.php:96" in w.notes[0]
    assert len(w.sent) == 1 and "BenefitsFieldTest.php:96" in w.sent[0][1] and "do NOT edit" in w.sent[0][1]
    assert w.m.check_gate_run("br-p")[0] is None and len(w.sk.calls) == 1, "parked: the check is not run again"
    assert len(w.notes) == 1 and len(w.sent) == 1, "told once"
    sweeps = importlib.import_module("rigcore.review.sweeps")
    assert [c for c in sweeps.red_gate_candidates() if c[0] == "br-p"] == [], "the sweep sends the parked room nothing"


def test_an_import_error_outside_the_files_needs_the_base_to_die_of_it_too(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-i", [IMPORT, ASSERT])        # the room's run, then the base's run of the same check (green-ish: assertions only)
    w.m.check_gate_run("br-i")
    assert "base_red" not in w.row and not w.parks(), "the base does not die of it: a room can break another file's import"
    assert w.row["check_state"] == "red"
    w2 = Wired(bridge, monkeypatch, "br-i2", [IMPORT, IMPORT])      # the base dies of the very same failure
    w2.heads["base"] = "b9"                                         # another base head: the first one's base run is kept per head
    w2.m.check_gate_run("br-i2")
    assert w2.row["base_red"]["why"] == "outside_files" and w2.row["base_red"]["file"] == "tests/Unit/Other/OtherTest.php"


def test_a_file_the_task_may_change_is_the_rooms_even_when_the_base_dies_of_it_too(bridge, monkeypatch):
    own = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected '}' in /app/tests/Feature/Panel/TariffCheckoutContractTest.php on line 7\n"}
    w = Wired(bridge, monkeypatch, "br-f", [own, own])
    w.m.check_gate_run("br-f")
    assert len(w.sk.calls) == 1 and "base_red" not in w.row and w.row["check_state"] == "red", "a task that repairs a broken test is red on the base by design"


def test_the_same_check_dying_the_same_way_on_the_base_is_base_red_when_no_file_is_named(bridge, monkeypatch):
    own = {"exit_code": 1, "output": "Error: no vitest alias host found - run install_deps for kontrl and/or vicus\n"}
    w = Wired(bridge, monkeypatch, "br-a", [own, own])
    w.m.check_gate_run("br-a")
    assert len(w.sk.calls) == 2 and w.sk.calls[1][1].get("worktree") is None, "the second call is the check on the canonical tree"
    assert w.row["base_red"]["why"] == "same_on_base" and w.row["task_parked"] == cause.PARK_BASE_RED
    w.heads["base"] = "b1"
    seen = w.basered.check_run_on_base("vicus", "b1", w.row["check_cmd"], w.basered._plan.plan_check(w.row["check_cmd"])[0])
    assert seen["state"] == "red" and len(w.sk.calls) == 2, "one base run per (head, check), kept"


def test_a_failing_assertion_of_the_room_is_never_base_red(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-n", [ASSERT])
    w.m.check_gate_run("br-n")
    assert w.m.recall_goal("br-n")["check_state"] == "red" and "base_red" not in w.row and not w.parks()
    own = {"exit_code": 255, "output": "PHP Parse error:  syntax error, unexpected '}' in /app/tests/Feature/Panel/TariffCheckoutContractTest.php on line 7\n"}
    w = Wired(bridge, monkeypatch, "br-n2", [own, G.OK])             # the base loads: it is the room's own parse error, in its own file
    w.m.check_gate_run("br-n2")
    assert w.row["check_state"] == "red" and "base_red" not in w.row


def test_a_suite_wide_broken_base_the_gate_already_knew_now_parks_the_task_too(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-s", [PARSE])
    bb = importlib.import_module("rigcore.basebroken")
    broken = "tests/Unit/Tariff/BenefitsFieldTest.php:96 Parse error: syntax error"
    monkeypatch.setattr(bb, "for_crashed_run", lambda *a, **k: broken)
    w.m.check_gate_run("br-s")
    assert w.row["base_red"]["why"] == "same_on_base" and w.parks()["vicus/" + TASK]["kind"] == cause.PARK_BASE_RED


def test_an_old_red_check_that_died_before_any_test_is_looked_at_again_once_per_head(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-o", [PARSE])
    excerpt = "#6 /app/vendor/phpunit/phpunit/phpunit(104): PHPUnit\\TextUI\\Application->run(Array)\n#7 {main}"
    importlib.import_module("rigcore.records").update_goal("br-o", lambda r: r.update(check_cmd="php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php", check_read=True,
                                                check_files=["tests/Feature/Panel/TariffCheckoutContractTest.php"],
                                                check_ran="php artisan test tests/Feature/Panel/TariffCheckoutContractTest.php",
                                                check_green=False, check_state="red", check_head="h1", check_excerpt=excerpt) or r)
    w.m.check_gate_run("br-o")
    assert w.row["base_red"]["file"] == "tests/Unit/Tariff/BenefitsFieldTest.php", "measured again: the output names the file the stored tail did not"


def test_the_park_lifts_when_the_base_moves_and_the_check_no_longer_dies_that_way(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-l", [PARSE])
    monkeypatch.setattr(w.basered._admission, "task_file_state", lambda project, task: ({}, "", False))
    w.m.check_gate_run("br-l")
    assert w.basered.base_red_lifted("br-l", w.row) is False, "the base head is the one the park names"
    w.heads["base"] = "b2"
    w.sk.answers = [PARSE]                                            # b2 still dies the same way: the park follows the head, stays
    assert w.basered.base_red_lifted("br-l", w.row) is False and w.row["base_red"]["base_head"] == "b2"
    assert "vicus/" + TASK in w.parks()
    w.heads["base"] = "b3"
    w.sk.answers = [G.OK]                                             # b3 is repaired
    assert w.basered.base_red_lifted("br-l", w.row) is True
    row = w.row
    assert not row.get("task_parked") and "base_red" not in row and "check_base_broken" not in row and "check_unmeasured_head" not in row
    assert "vicus/" + TASK not in w.parks()
    assert len(w.notes) == 2, "the park note, then the lift note"
    w.sk.answers = [G.OK]
    assert w.m.check_gate_run("br-l")[0] is True, "the check is measured again on the next pass"


def test_the_owner_clearing_the_task_lifts_the_park_without_a_base_run(bridge, monkeypatch):
    w = Wired(bridge, monkeypatch, "br-c", [PARSE])
    w.m.check_gate_run("br-c")
    monkeypatch.setattr(w.basered._admission, "task_file_state", lambda project, task: ({"cleared_on": "2999-01-01"}, "", False))
    assert w.basered.base_red_lifted("br-c", w.row) is True and len(w.sk.calls) == 1
    assert "vicus/" + TASK not in w.parks() and not w.row.get("task_parked")
    # a park somebody else replaced (another room of the task) is not this room's to hold: it lifts the record, never the other room's entry
    w2 = Wired(bridge, monkeypatch, "br-d", [PARSE])
    w2.m.check_gate_run("br-d")
    import rigcore.common.config as config
    parked.park(config.SNAP_DIR, "vicus", TASK, cause.PARK_BASE_RED, "other", "other-room")
    monkeypatch.setattr(w2.basered._admission, "task_file_state", lambda project, task: ({}, "", False))
    assert w2.basered.base_red_lifted("br-d", w2.row) is True
    assert w2.parks()["vicus/" + TASK]["cid"] == "other-ro"
    json.dumps(w2.row)
