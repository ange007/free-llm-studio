"""The independent review of F1 step 1 / F10 step 1 (docs/research/2026-10-22-decisions-without-one-owner-audit.md): what it found, pinned.

1. The merge step's own `merged` flag is a proof: a probe that cannot be answered (an unreadable base, a record from before `merged_commit`)
   must not turn a merge the rig itself made into a "missing" branch, and the Telegram doors never write False over True.
2. A hand fast-forward merge, then `git branch -d`, is proven by the recorded head (gone-branch proof only); a branch that never committed
   still is not. A missing branch has an owner action, "mark merged", that records who and when.
3. A record with a merge commit and no `created` is still asked for that commit.
4. A gate published before it carried a code is republished once at bridge start.
7. The card's header for a missing branch says what the owner needs to know, not "the branch remained".
"""
import inspect
import time
from datetime import datetime, timedelta

import conftest
import pytest
import rigcore.common.mergecode as mergecode
import rigcore.common.mergetruth as truth
import rigcore.merge.policy as policy
from rigcore import decide
import rigcore.panel.inbox as inbox
import rigcore.telegram.callbacks as callbacks
import rigcore.telegram.commands_room as commands_room
from test_a_missing_branch_is_not_a_merged_one_2026_10_22 import _delete_branch, _row, _setup, _sibling
from test_git_finish_branch_safe_merge import _git


# ---- 1. the merge step's own record is the proof
def test_a_record_the_merge_step_flagged_merged_is_already_when_the_probe_cannot_answer(tmp_path):
    cid = "own-flag-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch, merged=True))                 # no merged_commit: a record from before it existed
    _delete_branch(scratch)
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: {"stdout": "", "stderr": "", "exit_code": 0}   # nothing can be asked

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.ALREADY)], results


def test_a_record_that_is_not_flagged_and_cannot_be_probed_is_still_missing(tmp_path):
    cid = "no-flag-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch))
    _delete_branch(scratch)
    router.routes["oh_post:/bash/execute_bash_command"] = lambda body: {"stdout": "", "stderr": "", "exit_code": 0}
    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MISSING)], results


def _stub_telegram(monkeypatch, mod, row, result):
    saved = []
    monkeypatch.setattr(mod._records, "goal_row_by_short", lambda short: ("cid-flag", dict(row)))
    monkeypatch.setattr(mod._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(mod._records, "save_goal", lambda cid, r: saved.append(dict(r)))
    monkeypatch.setattr(mod._policy, "merge_allowed", lambda cid: (True, "green"))
    monkeypatch.setattr(mod._finish, "git_finish_branch", lambda *a, **kw: result)
    monkeypatch.setattr(mod._notify, "say2", lambda *a, **kw: None)
    monkeypatch.setattr(mod._git, "release_claims", lambda cid: [])
    return saved


def _card_tap(data):
    """A press of a Telegram card button: `cb_card` reads `data`, `msg`, `chat_id`, `prefix` and `toast`."""
    class Tap:
        msg, chat_id, thread = {}, "1", None

        def toast(self, *a, **kw):
            pass
    tap = Tap()
    tap.data, tap.prefix = data, data.split(":", 1)[0]
    return tap


def _stub_card_plumbing(monkeypatch):
    """What `decide.card_act` writes beside the action (the card's outcome, its note, its resolved mark): `[(action, state, source)]`."""
    d = callbacks._decide
    outcomes = []
    monkeypatch.setattr(d._records, "card_record_outcome", lambda cid, action, state, text, source, payload=None: outcomes.append((action, state, source)))
    monkeypatch.setattr(d._records, "card_update", lambda cid, change: None)
    monkeypatch.setattr(d._cards, "card_resolved", lambda *a, **kw: None)
    monkeypatch.setattr(d._notify, "card_note", lambda *a, **kw: True)
    return outcomes


def test_the_telegram_merge_button_never_writes_false_over_the_merge_steps_true(monkeypatch):
    """The Telegram card's merge is `cb_card` -> `decide.card_act` -> `card_merge`, the panel's own code (2026-10-26: its copy, `cb_mrg_nomrg`, was unreachable and is gone)."""
    row = {"branch": "task/x", "projects": ["p"], "title": "t", "merged": True}
    saved = _stub_telegram(monkeypatch, callbacks, row, [("p", mergecode.MISSING, "task/x")])
    outcomes = _stub_card_plumbing(monkeypatch)
    callbacks.cb_card(_card_tap("mrg:abcd1234"))
    assert outcomes == [("merge", "refused", "telegram")]
    assert not any(r.get("merged") is False for r in saved), saved
    saved.clear()
    monkeypatch.setattr(callbacks._finish, "git_finish_branch", lambda *a, **kw: [("p", mergecode.ALREADY, "task/x")])
    monkeypatch.setattr(callbacks._decide._git, "merge_target", lambda projects: "master")
    callbacks.cb_card(_card_tap("mrg:abcd1234"))
    assert outcomes[-1] == ("merge", "merged", "telegram") and saved and all(r.get("merged") is True for r in saved), saved


def test_the_telegram_overrule_button_is_the_panels_overrule(monkeypatch):
    """`rvskip:` is `card_act("overrule")`: who overruled and the hygiene override are recorded (the deleted `cb_rvfix_rvskip` wrote neither)."""
    row = {"branch": "task/x", "projects": ["p"], "title": "t", "review_ok": False, "hygiene_findings": ["junk.log"]}
    saved = _stub_telegram(monkeypatch, callbacks, row, [])
    outcomes = _stub_card_plumbing(monkeypatch)
    callbacks.cb_card(_card_tap("rvskip:abcd1234"))
    assert outcomes == [("overrule", "done", "telegram")]
    assert saved[-1]["review_ok"] is True and saved[-1]["review_overruled"] is True
    assert saved[-1]["review_overruled_by"] == "telegram" and saved[-1]["hygiene_overruled"] is True


def test_every_card_button_is_cb_cards_alone():
    """No per-button copy is left behind `cb_card` for a prefix of `CARD_BUTTONS`: the first match of the table is the only handler."""
    for prefix in callbacks.CARD_BUTTONS:
        data = prefix + ":abcd1234"
        handlers = [h for matches, h in callbacks.CALLBACKS_ANY if matches(data, prefix)]
        assert handlers == [callbacks.cb_card], (prefix, handlers)


def test_the_merge_command_never_writes_false_over_the_merge_steps_true(monkeypatch):
    row = {"branch": "task/x", "projects": ["p"], "title": "t", "merged": True}
    saved = _stub_telegram(monkeypatch, commands_room, row, [("p", mergecode.MISSING, "task/x")])
    commands_room.cmd_merge_park_fix("1", "/merge abcd1234", None, "/merge", "abcd1234")
    assert saved and all(r.get("merged") is True for r in saved), saved


# ---- 2. a fast-forward merge, then the branch deleted
def test_a_hand_fast_forward_merge_then_branch_d_is_proven_by_the_recorded_head(tmp_path):
    cid = "ff-room"
    scratch, module, router = _setup(tmp_path, cid)
    tip = _git(scratch["project_root"], "rev-parse", scratch["branch"]).strip()
    module.save_goal(cid, _row(scratch, review_head=tip))
    sib = _sibling(module, router, scratch)
    _git(scratch["project_root"], "merge", "--ff-only", "-q", scratch["branch"])
    _git(scratch["project_root"], "worktree", "remove", "--force", str(scratch["room_path"]).replace("\\", "/"))
    _git(scratch["project_root"], "branch", "-d", scratch["branch"])
    assert _git(scratch["project_root"], "rev-parse", "master").strip() == tip, "a real fast-forward: the head IS the base's tip"

    results = module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.ALREADY)], results
    assert module.recall_goal(sib).get("superseded_by") == cid[:8]


def test_a_branch_cut_from_the_base_that_never_committed_is_still_not_merged_by_the_fast_forward_route(tmp_path):
    """The recorded head is the base's own tip, older than the room: `inbase` needs the head to be newer than the room."""
    cid = "never-ff-room"
    scratch, module, router = _setup(tmp_path, cid)
    base_tip = _git(scratch["project_root"], "rev-parse", "master").strip()
    branch = "task/%s-never-0003" % scratch["project"]
    _git(scratch["project_root"], "branch", branch, "master")
    _git(scratch["project_root"], "branch", "-D", branch)
    created = (datetime.utcnow() + timedelta(minutes=10)).isoformat()          # the room began after the base's tip was written
    module.save_goal(cid, _row(scratch, branch=branch, review_head=base_tip, created=created))

    results = module.git_finish_branch(cid, [scratch["project"]], branch, "demo fix")

    assert [(p, s) for p, s, _d in results] == [(scratch["project"], mergecode.MISSING)], results


def test_a_missing_branch_is_marked_merged_by_the_owner_with_who_and_when(tmp_path):
    cid = "mark-room"
    scratch, module, router = _setup(tmp_path, cid)
    module.save_goal(cid, _row(scratch))
    sib = _sibling(module, router, scratch)
    _delete_branch(scratch)
    module.git_finish_branch(cid, [scratch["project"]], scratch["branch"], "demo fix")
    row = module.recall_goal(cid)
    assert row.get("merge_missing") == scratch["branch"] and not row.get("merged")

    import importlib
    decide = importlib.import_module("rigcore.decide")        # the copy the loaded bridge uses: its records live under this test's directory
    before = time.time()
    state, text = decide.card_mark_merged(cid, row, [scratch["project"]], "panel")

    assert state == "merged" and scratch["branch"] in text and "panel" in text
    done = module.recall_goal(cid)
    assert done["merged"] is True and done["merged_via"] == "owner" and done["merged_by"] == "panel" and done["merged_at"] >= before
    assert "merge_missing" not in done
    assert module.recall_goal(sib).get("superseded_by") == cid[:8]
    assert decide.card_mark_merged(cid, done, [scratch["project"]], "panel")[0] == "refused", "a second press is refused"


def test_mark_merged_is_refused_when_nothing_is_missing_and_is_a_card_action():
    assert decide.card_mark_merged("c", {"branch": "task/x"}, ["p"], "panel")[0] == "refused"
    assert "mark_merged" in decide.CARD_ACTIONS and "mark_merged" in decide.CARD_KEEP and callbacks.CARD_BUTTONS["mkmrg"] == "mark_merged"


def test_the_inbox_offers_mark_merged_only_beside_a_card_whose_branch_is_missing():
    card = {"room": "r", "room_status": "finished", "project": "p", "task": "t", "task_open": True, "working": False, "merge_missing": ""}
    assert "mark_merged" not in [a["key"] for a in inbox._actions("merge", card, {})]
    shown = {a["key"]: a for a in inbox._actions("merge", dict(card, merge_missing="task/x"), {})}
    assert shown["mark_merged"]["on"] is True and "merge" in shown
    assert "mark_merged" not in [a["key"] for a in inbox._actions("verdict", dict(card, merge_missing="task/x"), {})]


# ---- 3. a merge commit and no `created`
def _repo_with_merge(tmp_path):
    from test_a_merge_leaves_a_record_of_its_gate import _branch_and_merge, _repo
    root = _repo(tmp_path)
    tip, merge = _branch_and_merge(root, "task/by-rig", "2026-10-02T10:00:00")
    return root, tip, merge


def _probe(root, row):
    import subprocess
    run = lambda script: subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout
    return truth.merged_in_git(row, str(root), run, "BASE=master; ", "", "")


def test_a_merge_commit_the_base_holds_is_asked_for_even_without_created(tmp_path):
    root, tip, merge = _repo_with_merge(tmp_path)
    assert _probe(root, {"merged_commit": merge}) == (True, "commit")
    assert _probe(root, {"merged_commits": {"p": merge}, "created": "garbage"}) == (True, "commit")


def test_without_created_nothing_else_is_asked_and_nothing_is_called_not_merged(tmp_path):
    root, tip, merge = _repo_with_merge(tmp_path)
    assert _probe(root, {"merged_commit": "deadbeef0000"}) == (None, "unknown"), "a commit the base does not hold proves nothing"
    assert _probe(root, {"review_head": tip}) == (None, "unknown"), "a head cannot be dated without created"
    assert truth.probe_script("BASE=master; ", str(root), {"review_head": tip}) == ""


# ---- 4. a gate published before it carried a code
def test_a_gate_published_before_the_code_existed_is_republished_once(monkeypatch):
    rows = {"old": {"merge_ok": False, "merge_why": "останній прогін червоний", "branch": "task/a"},
            "coded": {"merge_ok": False, "merge_why": "x", "merge_code": "red", "branch": "task/b"},
            "unpublished": {"branch": "task/c"},
            "merged": {"merge_ok": True, "branch": "task/d", "merged": True},
            "reviewer": {"merge_ok": False, "branch": "task/e", "review_of": "old"},
            "no_branch": {"merge_ok": False}}
    asked = []

    def publish(cid):
        asked.append(cid)
        rows[cid]["merge_code"] = "red"
        rows[cid]["merge_inputs"] = mergecode.inputs_key(rows[cid])

    monkeypatch.setattr(policy._records, "iter_goals", lambda *a, **kw: iter(list(rows.items())))
    monkeypatch.setattr(policy, "publish_merge_gate", publish)
    # gate.on_read (2026-11-04): a coded refusal written before its inputs were kept beside it is asked again once too
    assert policy.republish_unpublished_gates() == 2 and asked == ["old", "coded"]
    assert policy.republish_unpublished_gates() == 0 and asked == ["old", "coded"], "idempotent: the second pass finds nothing"


def test_the_bridge_starts_that_pass_once_at_start():
    import rigcore.loop as loop
    assert "republish_unpublished_gates" in inspect.getsource(loop.main)


# ---- 7. the header for a missing branch
def test_the_card_says_a_missing_branch_is_not_proven_merged_not_that_it_remained(monkeypatch):
    offered = []
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (True, "green"))
    monkeypatch.setattr(decide._finish, "git_finish_branch", lambda *a, **kw: [("p", mergecode.MISSING, "task/x")])
    monkeypatch.setattr(decide, "_offer_mark_merged", lambda cid: offered.append(cid))
    state, text = decide.card_merge("cid-card", {}, ["p"], "task/x", "t")
    assert state == "refused" and "task/x" in text
    assert "лишилась як була" not in text and "remained" not in text, "the branch is not visible: it did not 'remain'"
    assert offered == ["cid-card"], "the card gets its way out"
