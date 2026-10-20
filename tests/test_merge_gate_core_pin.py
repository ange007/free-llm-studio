"""The merge gate refuses a branch that changes `core/` without changing `core.pin` (design 2026-10-18, guard 3 of section 3).

`core/` is a pinned, read-only copy of another repository; `core.pin` names the commit and the tree. The rule lives in
`rigcore.merge.policy` (`core_pin_problem` is pure, `core_pin_gate` reads the diff of each project's branch), is part of `merge_gate`, and
so binds the button, the command, the watchdog and the automerge alike. It names no project: it applies wherever the base has a
`core.pin`.
"""
import conftest  # noqa: F401  (puts rigcore on sys.path)
from rigcore.merge import policy


def test_core_changed_without_the_pin_is_refused_where_the_base_has_a_pin():
    why = policy.core_pin_problem([("M", "core/litellm/model-guard"), ("M", "rig/notes.md")], True)
    assert "core.pin" in why and "core/litellm/model-guard" in why and "rig/core-pin" in why
    assert policy.core_pin_problem([("A", "core/new"), ("D", "core/old")], True) != ""


def test_core_and_pin_changed_together_is_fine_and_so_is_a_branch_that_leaves_core_alone():
    assert policy.core_pin_problem([("M", "core/litellm/model-guard"), ("M", "core.pin")], True) == ""
    assert policy.core_pin_problem([("M", "core.pin")], True) == ""
    assert policy.core_pin_problem([("M", "rig/rig-ship"), ("M", "devtools-stacks/litellm/x")], True) == ""
    assert policy.core_pin_problem([], True) == ""
    assert policy.core_pin_problem([("M", "corefile"), ("M", "core.txt"), ("M", "src/core/x.py")], True) == ""   # only the directory core/


def test_the_first_pin_adds_core_and_the_pin_together_and_a_project_with_its_own_core_dir_is_not_touched():
    assert policy.core_pin_problem([("A", "core/a"), ("A", "core.pin")], False) == ""
    assert policy.core_pin_problem([("M", "core/a")], False) == ""                # no core.pin at the base: just a directory called core


def test_deleting_the_pin_is_refused_whatever_else_changes():
    assert policy.core_pin_problem([("D", "core.pin")], True) == policy._i18n.t("merge.core_pin_deleted")
    assert policy.core_pin_problem([("D", "core.pin"), ("D", "core/a")], True) == policy._i18n.t("merge.core_pin_deleted")
    assert policy.core_pin_problem([("D", "core.pin")], False) == ""


def _post(stdout=None, boom=None):
    seen = []

    def post(path, body):
        seen.append(body["command"])
        if boom:
            raise boom
        return {"stdout": stdout}
    post.seen = seen
    return post


def test_the_gate_reads_each_projects_diff_and_its_base_for_a_pin(monkeypatch):
    post = _post("M\tcore/litellm/model-guard\nM\trig/notes.md\n===BASEPIN===\nHASPIN\n")
    monkeypatch.setattr(policy._canvas, "oh_post", post)
    ok, why = policy.core_pin_gate(["free-llm"], "task/x")
    assert ok is False and why.startswith("free-llm: ") and "core.pin" in why
    cmd = post.seen[0]
    assert "diff --name-status --no-renames" in cmd and 'cat-file -e "$BASE":core.pin' in cmd and "$BASE...task/x" in cmd.replace('"', "")
    monkeypatch.setattr(policy._canvas, "oh_post", _post("M\tcore/a\nM\tcore.pin\n===BASEPIN===\nHASPIN\n"))
    assert policy.core_pin_gate(["free-llm"], "task/x") == (True, "")
    monkeypatch.setattr(policy._canvas, "oh_post", _post("M\tcore/a\n===BASEPIN===\n"))                     # no pin at the base
    assert policy.core_pin_gate(["other-project"], "task/x") == (True, "")


def test_an_unreadable_diff_or_no_branch_is_not_a_refusal_here(monkeypatch):
    monkeypatch.setattr(policy._canvas, "oh_post", _post(boom=RuntimeError("canvas down")))
    assert policy.core_pin_gate(["free-llm"], "task/x") == (True, "")
    monkeypatch.setattr(policy._canvas, "oh_post", _post("NEMAE\n===BASEPIN===\n"))
    assert policy.core_pin_gate(["free-llm"], "task/x") == (True, "")
    monkeypatch.setattr(policy._canvas, "oh_post", _post(boom=AssertionError("must not be asked")))
    assert policy.core_pin_gate(["free-llm"], None) == (True, "") and policy.core_pin_gate([], "task/x") == (True, "")


def test_merge_gate_refuses_before_it_looks_at_tests_and_names_the_way_out(bridge):
    """Through the bridge module, which loads its own copy of rigcore: `oh_post` set on it reaches the gate's call."""
    cid = "gate-core-pin"
    bridge.module.save_goal(cid, {"branch": "task/demo", "projects": ["free-llm"], "review_ok": True, "review_rounds": 1, "test_green": True})
    bridge.module.oh_post = _post("M\tcore/lib/filestore.py\n===BASEPIN===\nHASPIN\n")
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False and "core.pin" in why and "rig/core-pin" in why
    # the same branch with the pin changed in the diff is not stopped by this rule
    bridge.module.oh_post = _post("M\tcore/lib/filestore.py\nM\tcore.pin\n===BASEPIN===\nHASPIN\n")
    allowed, why = bridge.module.merge_allowed(cid)
    assert "rig/core-pin" not in why         # some later gate answers, not this one


# ---- the tree the branch's core.pin names must be the tree of the branch's core/ (the gate's side of rig-ship's tree guard)

TREE, OTHER_TREE = "a" * 40, "b" * 40
PIN = "commit %s\ntree %s\nsubject core: pin\n" % ("1" * 40, TREE)


def test_a_core_pin_that_names_another_tree_than_the_branchs_core_is_refused_whatever_the_diff_says():
    why = policy.core_pin_problem([("M", "core/a"), ("M", "core.pin")], True, OTHER_TREE, PIN)
    assert TREE[:12] in why and OTHER_TREE[:12] in why and "rig/core-pin" in why
    assert policy.core_pin_problem([("A", "core/a"), ("A", "core.pin")], False, OTHER_TREE, PIN) == why          # the first pin too
    assert "none" in policy.core_pin_problem([("M", "core.pin")], True, "", PIN)                            # a pin and no core/ at all
    assert policy.core_pin_problem([("M", "core/a"), ("M", "core.pin")], True, TREE, PIN) == ""
    assert policy.core_pin_problem([("M", "core/a"), ("M", "core.pin")], True, TREE, PIN.replace("tree ", "tree: ")) == ""


def test_the_diff_rules_still_come_first_and_a_branch_without_a_pin_text_is_judged_by_its_diff_alone():
    assert policy.core_pin_problem([("M", "core/a")], True, OTHER_TREE, PIN) == policy.core_pin_problem([("M", "core/a")], True)
    assert policy.core_pin_problem([("D", "core.pin")], True, TREE, "") == policy._i18n.t("merge.core_pin_deleted")
    assert policy.core_pin_problem([("M", "core/a")], True, OTHER_TREE, "") != ""             # core/ changed, no pin change: the diff rule
    assert policy.core_pin_problem([("M", "src/x")], False, OTHER_TREE, "") == ""             # a project with no pin: nothing to check
    assert policy.core_pin_problem([("M", "src/x")], False, OTHER_TREE, "commit abc\ntree def\n") == ""   # not a 40-hex tree line: no pin read


def test_the_gate_reads_the_branchs_core_tree_and_pin_and_refuses_a_mismatch(monkeypatch):
    out = "M\tcore/a\nM\tcore.pin\n===BASEPIN===\nHASPIN\n===BRTREE===\n%s\n===BRPIN===\n%s" % (OTHER_TREE, PIN)
    post = _post(out)
    monkeypatch.setattr(policy._canvas, "oh_post", post)
    ok, why = policy.core_pin_gate(["free-llm"], "task/x")
    assert ok is False and why.startswith("free-llm: ") and OTHER_TREE[:12] in why and TREE[:12] in why
    cmd = post.seen[0].replace('"', "")
    assert "rev-parse -q --verify task/x:core" in cmd and "show task/x:core.pin" in cmd and cmd.index("===BASEPIN===") < cmd.index("===BRTREE===") < cmd.index("===BRPIN===")
    monkeypatch.setattr(policy._canvas, "oh_post", _post(out.replace(OTHER_TREE + "\n", TREE + "\n")))
    assert policy.core_pin_gate(["free-llm"], "task/x") == (True, "")
    # an old-shaped answer (no tree, no pin text) is judged by the diff alone, as before
    monkeypatch.setattr(policy._canvas, "oh_post", _post("M\tcore/a\nM\tcore.pin\n===BASEPIN===\nHASPIN\n"))
    assert policy.core_pin_gate(["free-llm"], "task/x") == (True, "")
    # a branch that removes core.pin while core/ stays is the deletion rule, not the tree rule
    monkeypatch.setattr(policy._canvas, "oh_post", _post("D\tcore.pin\n===BASEPIN===\nHASPIN\n===BRTREE===\n%s\n===BRPIN===\n" % TREE))
    ok, why = policy.core_pin_gate(["free-llm"], "task/x")
    assert ok is False and why == "free-llm: " + policy._i18n.t("merge.core_pin_deleted")
