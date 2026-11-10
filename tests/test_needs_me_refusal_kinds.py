"""A merge refused for a reason that is the ROOM's or the RIG's is not a card for the owner (owner, 2026-10-15: five cards on "needs me" that nobody
could decide). `rigcore.common.refusal` reads the kind of a refusal from the record's fields and the gate's CODE (`merge_code`), never from the `merge_why`
sentence (2026-11-04, merge gate step 4: the sentence table is gone); `cause.gate_of` and `cause.decide_end` turn that into what the rig does next. The
sentences below are the live ones, read from CT 109, each with the code the gate now publishes beside it."""
import json
import subprocess
import sys
import time

import pytest

import conftest
from rigcore.common import cause, editsig, mergecode as mc, refusal
from rigcore.panel import inbox as ib
from rigcore.panel import states as st

STALE = "\u0440\u0435\u0432'\u044e \u0441\u0445\u0432\u0430\u043b\u0438\u043b\u043e \u0433\u043e\u043b\u043e\u0432\u0443 ce6c22ed, \u0430 \u0433\u0456\u043b\u043a\u0430 \u0442\u0435\u043f\u0435\u0440 \u043d\u0430 f155f2eb - \u043f\u043e\u0442\u0440\u0456\u0431\u043d\u0435 \u043d\u043e\u0432\u0435 \u0440\u0435\u0432'\u044e"
PIE_RED = "\u043a\u0456\u043c\u043d\u0430\u0442\u0430 \u0441\u043a\u0430\u0437\u0430\u043b\u0430 done, \u0430\u043b\u0435 \u043f\u0440\u043e\u0433\u0456\u043d \u0447\u0435\u0440\u0432\u043e\u043d\u0438\u0439: components/pie-js: Tests: 1 failed | 831 passed (832) \u00b7 1 test file failed to load"
VALIDATE = ["validate: 4 ok, 1 FAIL (src/a.ts) - \u0437\u0432\u0456\u0440\u0438\u0432 \u0437 \u0431\u0430\u0437\u043e\u044e: \u0443\u0441\u0456 \u043d\u043e\u0432\u0456", "validate: 0 ok, 1 FAIL (src/b.ts) - \u0437\u0432\u0456\u0440\u0438\u0432 \u0437 \u0431\u0430\u0437\u043e\u044e: \u0443\u0441\u0456 \u043d\u043e\u0432\u0456",
            "validate: 7 ok, 1 FAIL (src/c.vue) - \u0437\u0432\u0456\u0440\u0438\u0432 \u0437 \u0431\u0430\u0437\u043e\u044e: \u0443\u0441\u0456 \u043d\u043e\u0432\u0456"]
UNREAD = "\u0433\u043e\u043b\u043e\u0432\u0443 \u0433\u0456\u043b\u043a\u0438 \u043d\u0435 \u043f\u0440\u043e\u0447\u0438\u0442\u0430\u0432 - \u0441\u0445\u0432\u0430\u043b\u0435\u043d\u043d\u044f \u0440\u0435\u0432'\u044e \u043d\u0435 \u043f\u0435\u0440\u0435\u0432\u0456\u0440\u0438\u0442\u0438"
JUNK = "\u0443 \u0433\u0456\u043b\u0446\u0456 \u0441\u043c\u0456\u0442\u0442\u044f: test-results/a.xml"
OVERLAP = "\u0437\u043b\u0438\u0442\u0442\u044f \u0442\u043e\u0440\u043a\u0430\u0454\u0442\u044c\u0441\u044f \u0444\u0430\u0439\u043b\u0456\u0432, \u044f\u043a\u0456 \u0442\u0438 \u0437\u043c\u0456\u043d\u0438\u0432 \u0456 \u043d\u0435 \u0437\u0430\u043a\u043e\u043c\u0456\u0442\u0438\u0432: app/Foo.php"
CONSUMER = "consumer check not measured: unverified"

# (live card, the merge_why sentence, the code merge_gate publishes beside it, the gate, what the cause rules do next)
TABLE = [
    ("foundation-test-12", STALE, mc.REVIEW_STALE, "review_stale", "rereview"),
    ("pie-js-32 s0", PIE_RED, mc.RED, "red", "fix_round"),
    ("pie-js-30 s1", VALIDATE[0], mc.RED, "red", "fix_round"),
    ("pie-js-40", VALIDATE[1], mc.RED, "red", "fix_round"),
    ("pie-js-41", VALIDATE[2], mc.RED, "red", "fix_round"),
    ("foundation-i18n-15", UNREAD, mc.UNMEASURED, "rig_unmeasured", "notice"),
    ("junk the rig cannot clean", JUNK, mc.OUTSIDE, "merge_refused_other", "owner"),
    ("overlap with the owner's work", OVERLAP, mc.OWNER_TREE, "merge_refused_other", "owner"),
    ("consumer check unverified", CONSUMER, mc.CONSUMER, "merge_refused_other", "owner"),
]


def refused(why, code="", **fields):
    """A refused record as `publish_merge_gate` writes it: the sentence, its code and the inputs it was decided on (`merge_inputs`)."""
    row = dict({"review_verdict": "ok", "review_ok": True, "merge_ok": False, "merge_why": why, "merge_code": code}, **fields)
    row["merge_inputs"] = mc.inputs_key(row)
    return row


@pytest.mark.parametrize("card,why,code,gate,action", TABLE)
def test_each_live_refusal_has_its_kind_and_the_cause_rules_say_what_follows(card, why, code, gate, action):
    assert cause.gate_of(refused(why, code)) == gate, card
    assert cause.gate_of(refused(why, "")) == cause.MERGE_REFUSED_OTHER, "the same words with no code decide nothing"
    assert cause.decide_end(cause.COMMITTED, gate, {}, 0.0)["action"] == action, card


def test_the_gates_the_codes_name_are_the_causes_own():
    assert (cause.RED, cause.REVIEW_STALE, cause.RIG_UNMEASURED, cause.MERGE_REFUSED_OTHER) == ("red", "review_stale", "rig_unmeasured", "merge_refused_other")
    assert set(refusal.KIND_OF_CODE.values()) <= {"red", "review_stale", "rig_unmeasured", "merge_refused_other"}
    assert set(refusal.KIND_OF_CODE) | set(refusal.BY_FIELDS) <= set(mc.GATE_CODES) | {""}
    assert not hasattr(refusal, "REFUSAL_TABLE") and not hasattr(refusal, "refusal_text_gate"), "no sentence is matched any more"


def test_a_refusal_whose_inputs_moved_is_no_answer_until_the_gate_is_asked_again():
    row = refused("кімната сказала done, але цитати приймання немає", mc.NO_RUN, outcome="done", outcome_quote_problem="no quote", test_green=True)
    assert cause.gate_of(row) == cause.RIG_UNMEASURED
    row["outcome_quote_problem"] = ""                           # 030d9a39: the problem went away, the refusal stayed
    assert mc.published_stale(row) and cause.gate_of(row) == cause.NO_GATE
    del row["merge_inputs"]                                       # published before the inputs were kept beside it: its code is trusted on read
    assert cause.gate_of(row) == cause.RIG_UNMEASURED and mc.published_stale(row, unknown=True), "and the bridge asks it again once"


def test_a_field_is_read_before_the_code_and_the_run_fields_before_the_default():
    bound = refused("something nobody classified", review_ok_head="ce6c22ed")
    assert cause.gate_of(bound) == cause.MERGE_REFUSED_OTHER, "no head known: the field cannot be compared"
    assert refusal.refusal_gate(bound, head="f155f2eb") == "review_stale"
    assert refusal.refusal_gate(refused("something nobody classified", review_ok_head="ce6c22ed", review_overruled=True), head="f155f2eb") == "merge_refused_other", "an overrule is the owner's and is not bound to a head"
    assert cause.gate_of(refused("unclassified", validate_ok=False)) == cause.RED
    assert cause.gate_of(refused("unclassified", validate_ok=False, validate_overruled=True)) == cause.MERGE_REFUSED_OTHER
    assert cause.gate_of(refused("unclassified", test_green=False)) == cause.RED
    assert cause.gate_of(refused(JUNK, mc.OUTSIDE, test_green=False)) == cause.MERGE_REFUSED_OTHER, "the refusal's own code names junk: that is the reason"
    assert cause.gate_of(refused("", check_expect="runs", check_green=True, test_green=False)) == cause.MERGE_REFUSED_OTHER, "a stage 0 is red on purpose"


def test_a_stage_0_check_that_does_not_run_is_red_not_green():
    row = refused(PIE_RED, mc.RED, check_cmd="npx vitest run x", check_expect="runs", check_green=False)
    assert cause.gate_of(row) == cause.RED
    green = dict(row, check_green=True)
    green["merge_inputs"] = mc.inputs_key(green)
    assert cause.gate_of(green) == cause.RED, "the code says the run is red and the check ran"


def test_an_approval_of_another_head_is_a_rereview_not_a_fix_round_and_not_an_owner_card():
    step = cause.decide_end(cause.COMMITTED, cause.REVIEW_STALE, {"fix_spent": True}, 0.0)
    assert step["action"] == cause.REREVIEW and step["park_kind"] == ""


def _state(cause_fields, status="finished"):
    row = {"id": "t-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "cause": cause_fields, "room": {"status": status}}
    return st.task_state(row, None, (), False)


def test_the_panel_asks_the_owner_only_for_the_refusal_that_is_theirs():
    assert (_state({"gate": "merge_refused_other", "why": JUNK})["state"], _state({"gate": "merge_refused_other"})["next_actor"]) == ("needs", "owner")
    for gate, code in (("red", "gate_failing"), ("review_stale", "review_again"), ("rig_unmeasured", "check_unmeasured")):
        answer = _state({"gate": gate, "why": "x"})
        assert answer["next_actor"] == "rig" and answer["reason"]["code"] == code, gate
    assert _state({"gate": "merge_refused_other", "stale_brief": True})["state"] == "queued", "the owner edited the brief after that room started"
    assert _state({"gate": "review_stale", "superseded": True})["state"] == "queued", "the owner threw that work away"
    assert _state({"gate": "red"}, status="running")["state"] == "working"


def test_the_inbox_carries_only_the_refusals_that_need_a_person():
    rows = []
    for index, (_card, why, _code, gate, _action) in enumerate(TABLE):
        rows.append({"id": "t%d" % index, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5,
                     "cause": {"gate": gate, "why": why}, "room": {"status": "finished", "room_id": "%08x-0000" % index, "updated": "2026-10-15T10:00:00Z"}})
    out = ib.inbox_answer({"demo": {"open": rows}})
    assert {c["task"] for c in out["cards"]} == {"t6", "t7", "t8"}, "only the refusals a person decides are cards"
    assert {r["task"] for r in out["rig"]} == {"t0", "t1", "t2", "t3", "t4", "t5"}


# ------------------------------------------------------------------------------------------------ the host side

TEXT = "---\nid: t\nseverity: minor\nacceptance: \"it works\"\n---\n# t\n\nDo it.\n"


def _server(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    root = tmp_path / "projects" / "demo-proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / "docs" / "TASKS" / "t.md").write_text(TEXT, encoding="utf-8")
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    rs._CACHE.clear()
    rs._stores.room_audit = lambda: {}
    return rs, snaps, root


def _git(root, *args):
    done = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t"] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_a_task_reset_from_scratch_voids_its_stale_approval_and_an_edit_voids_an_older_room(tmp_path):
    rs, snaps, root = _server(tmp_path)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "checkout", "-q", "-b", "task/t")
    (root / "work.txt").write_text("work\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "work")
    approved = _git(root, "rev-parse", "HEAD")
    _git(root, "tag", "attempt/t/1", approved)
    _git(root, "reset", "-q", "--hard", "main")                      # the owner's "from scratch": the old head lives only under the tag
    row = {"task": "t", "projects": ["demo-proj"], "created": "2026-10-14T10:00:00Z", "branch": "task/t", "review_verdict": "ok", "review_ok": True,
           "review_ok_head": approved, "merge_ok": False, "merge_why": STALE, "merge_code": mc.REVIEW_STALE}
    row["merge_inputs"] = mc.inputs_key(row)
    (snaps / "aaaaaaaa-0000.goal.json").write_text(json.dumps(row), encoding="utf-8")
    rs._CACHE.clear()
    _hold, got = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert got["gate"] == "review_stale" and got["superseded"] is True and got["stale_brief"] is False
    # the same record with the approved head still on a branch is NOT superseded: the rig reviews it again
    _git(root, "branch", "keep", approved)
    rs._CACHE.clear()
    sys.modules["rigcore.common.endfacts"]._UNDER_TAG.clear()      # where a head lives is kept per sha for UNDER_TAG_TTL (3010a0d10), in the module
    # the server loaded (a server load may import rigcore afresh): the new branch is seen by a fresh reading
    _hold, got = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert got["gate"] == "review_stale" and got["superseded"] is False
    # the owner edits the task file after that room started
    projects = str(tmp_path / "projects")
    editsig.observe(str(snaps), "demo-proj", "t", editsig.file_sig(projects, "demo-proj", "t"), now=1)
    (root / "docs" / "TASKS" / "t.md").write_text(TEXT + "\nMore words from the owner.\n", encoding="utf-8")
    editsig.observe(str(snaps), "demo-proj", "t", editsig.file_sig(projects, "demo-proj", "t"), now=time.time())
    rs._CACHE.clear()
    _hold, got = rs.task_cause_fields("demo-proj", "t", "", {"status": "finished", "updated": "2026-10-14T10:05:00Z"})
    assert got["stale_brief"] is True
