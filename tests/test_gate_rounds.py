"""s1 and s2 of rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices, against a
fixture shaped like room 8d7a5ef7: failed tests 0 -> 6 -> 7 -> 12, tests deleted in round 2, a dependency
missing from composer.lock in round 4. Git and the room are stubbed; the decisions are the real code."""
import json
import os

import conftest
import pytest

FIX = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                                  "round_regression_8d7a5ef7.json"), encoding="utf-8"))


def parsed(r):
    return {"changed": r["base_changed"], "deleted_tests": r["base_deleted_tests"], "emptied_tests": []}


@pytest.fixture
def rounds(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as R
    store = {"row": {"branch": "task/vicus-prod-47", "projects": ["vicus"], "objective": FIX["objective"]},
             "card": {}, "sent": [], "notes": [], "resets": [], "checkpoints": [], "head": "", "mp": monkeypatch}
    monkeypatch.setattr(R._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(R._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(R._records, "row_projects", lambda row: row.get("projects") or [])
    monkeypatch.setattr(R._records, "card_update", lambda cid, ch: ch(store["card"]))
    monkeypatch.setattr(R._git, "branch_head", lambda cid, p: store["head"])
    monkeypatch.setattr(R._room, "deliver_review", lambda cid, b, t: store["sent"].append(t) or True)
    monkeypatch.setattr(R._notify, "card_note", lambda cid, t, keyboard=None: store["notes"].append(t))
    monkeypatch.setattr(R, "_reset_to", lambda cid, row, br, sha, head: store["resets"].append((sha, head)) or True)
    monkeypatch.setattr(R, "_set_checkpoint", lambda cid, p, sha: store["checkpoints"].append(sha))
    monkeypatch.setattr(R, "scan_dependencies", lambda *a: [])
    return R, store


def stub_scan(R, store, r, since_facts=True):
    store["mp"].setattr(R, "scan_branch", lambda cid, p, br, since=None: (
        parsed(r), {"changed": r["round_changed"], "deleted_tests": r["base_deleted_tests"],
                    "emptied_tests": []} if since_facts else {}))


def feed(R, store, r):
    store["row"].update(auto_fix_rounds=r["round"], regression_rounds=0, test_green=r["test_green"],
                        test_line=r["test_line"],
                        test_head=r["head"])
    store["head"] = r["head"]
    stub_scan(R, store, r)
    return R.round_regression_check("cid")


def test_replaying_the_8d7a5ef7_rounds_marks_every_round_after_zero_worse(rounds):
    R, store = rounds
    assert feed(R, store, FIX["rounds"][0]) is False
    assert store["checkpoints"] == ["a000000"]
    assert [feed(R, store, r) for r in FIX["rounds"][1:]] == [True, True, True, True]
    ev = store["row"]["round_regressions"]
    assert [e["round"] for e in ev] == [1, 2, 3, 4]
    assert {e["best_round"] for e in ev} == {0}
    assert {sha for sha, _head in store["resets"]} == {"a000000"}
    assert "більше червоних тестів: 6 проти 0" in ev[0]["reasons"][0]
    assert any("PaymentGatewayTest.php" in x for x in ev[1]["reasons"])
    assert any("більше червоних тестів: 12 проти 0" in x for x in ev[2]["reasons"])
    assert any(x.startswith("файли поза межами") and "composer.json" in x for x in ev[3]["reasons"])
    assert store["card"]["round_regression"]["line"] == "коло 4 гірше: повернуто до кола 0"
    assert any("Round 1 was worse than round 0" in t for t in store["sent"])
    assert "коло 1 гірше: повернуто до кола 0" in store["notes"][0]


def test_a_round_that_is_no_worse_moves_the_checkpoint(rounds):
    R, store = rounds
    feed(R, store, FIX["rounds"][0])
    better = dict(FIX["rounds"][0], round=1, head="f555555", test_line="Tests: 305 passed",
                  round_changed=["app/Services/ReadPoints.php"])
    assert feed(R, store, better) is False
    assert store["checkpoints"] == ["a000000", "f555555"] and not store["resets"]


def test_the_same_head_is_judged_once(rounds):
    R, store = rounds
    feed(R, store, FIX["rounds"][0])
    assert feed(R, store, FIX["rounds"][1]) is True
    assert feed(R, store, FIX["rounds"][1]) is False


def test_a_failed_reset_does_not_condemn_the_head(rounds):
    R, store = rounds
    feed(R, store, FIX["rounds"][0])
    store["mp"].setattr(R, "_reset_to", lambda *a: False)
    assert feed(R, store, FIX["rounds"][1]) is False
    assert not store["row"].get("round_regressions")


def test_scope_named_and_locked_files(rounds):
    R, store = rounds
    store["row"]["objective"] = "touch src/Named.php"
    best, cur = {"files": ["app/A.php"], "failed": 0}, {"failed": 0}
    facts = {"changed": ["app/B.php", "composer.lock", "src/Named.php"], "deleted_tests": [], "emptied_tests": []}
    got = R.worse_reasons(best, cur, facts, store["row"])
    assert len(got) == 1 and "app/B.php" in got[0] and "Named" not in got[0] and "composer.lock" not in got[0]


def test_parse_diff_test_paths_and_lock_matching():
    import rigcore.gate.rounds as R
    d = R.parse_diff("D\ttests/Feature/PaymentGatewayTest.php\nM\tapp/X.php\nM\ttests/Unit/YTest.php\nD\tapp/Old.php",
                     "0\ttests/Unit/YTest.php\n120\tapp/X.php")
    assert d["deleted_tests"] == ["tests/Feature/PaymentGatewayTest.php"]
    assert d["emptied_tests"] == ["tests/Unit/YTest.php"]
    assert R.failed_count("Tests: 12 failed, 285 passed") == 12
    assert R.failed_count("Tests: 301 passed", True) == 0 and R.failed_count("?", None) is None
    assert R.in_lock("bensampo/laravel-enum", '"name": "bensampo/laravel-enum",')
    assert not R.in_lock("bensampo/laravel-enum", '"name": "laravel/framework",')
    assert R.in_lock("left-pad", "  node_modules/left-pad@1.0.0:")
    assert R.in_lock("left-pad", '"node_modules/left-pad": {')


def test_s2_fires_on_round_2_deleted_tests(rounds):
    R, store = rounds
    stub_scan(R, store, FIX["rounds"][2], since_facts=False)
    got = R.pre_review_blockers("cid", "vicus", "b", store["row"])
    assert [b["kind"] for b in got] == ["test_deleted", "test_deleted"]
    assert sorted(b["path"] for b in got) == ["tests/Feature/PaymentGatewayTest.php",
                                              "tests/Feature/ReadPointsTest.php"]


def test_s2_fires_on_the_round_4_dependency_missing_from_the_lock(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as R

    def fake_sh(script, timeout=150):
        if "===B===" in script:
            return "===B===\n%s\n===H===\n%s\n===E===" % (json.dumps(FIX["round4_composer_base"]),
                                                          json.dumps(FIX["round4_composer_head"]))
        return "===L composer.lock===\nEXISTS\n" + "\n".join(FIX["composer_lock_lines"]) + "\n===LEND==="

    monkeypatch.setattr(R, "_sh", fake_sh)
    monkeypatch.setattr(R._git, "base_branch_cmd", lambda root: "BASE=master; ")
    blockers = R.scan_dependencies("cid", "vicus", "task/x", FIX["rounds"][4]["base_changed"])
    assert [b["kind"] for b in blockers] == ["dep_not_locked"]
    assert "bensampo/laravel-enum" in blockers[0]["what"]


def test_a_dependency_that_is_in_the_lock_is_not_a_blocker(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as R

    def fake_sh(script, timeout=150):
        if "===B===" in script:
            return "===B===\n{}\n===H===\n%s\n===E===" % json.dumps({"dependencies": {"left-pad": "1"}})
        return "===L package-lock.json===\nEXISTS\n\"node_modules/left-pad\": {\n===L pnpm-lock.yaml===\n===LEND==="

    monkeypatch.setattr(R, "_sh", fake_sh)
    monkeypatch.setattr(R._git, "base_branch_cmd", lambda root: "BASE=master; ")
    assert R.scan_dependencies("cid", "p", "b", ["web/package.json"]) == []


def test_pre_review_gate_sends_once_per_head_and_starts_no_reviewer(rounds):
    R, store = rounds
    store["head"] = "c222222"
    store["row"]["auto_fix_rounds"] = 0
    stub_scan(R, store, FIX["rounds"][2], since_facts=False)
    assert R.pre_review_gate("cid") is True
    assert R.pre_review_gate("cid") is True
    assert len(store["sent"]) == 1 and "PaymentGatewayTest.php" in store["sent"][0]
    assert store["row"]["prereview_rounds"] == 1 and store["row"].get("auto_fix_rounds", 0) == 0   # its own counter
    assert store["card"]["prereview"]["ok"] is False


def test_pre_review_gate_passes_a_clean_branch(rounds):
    R, store = rounds
    store["head"] = "a000000"
    stub_scan(R, store, FIX["rounds"][0], since_facts=False)
    assert R.pre_review_gate("cid") is False and not store["sent"]
