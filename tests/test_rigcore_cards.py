"""`rigcore.cards` owns the room's card (step 14): the facts, the buttons, the footer, the tick. Imported directly, not through
`bridge.py`, so a card change is provable without loading the whole bridge; the last test pins that the bridge still reaches
the same objects the event loop and the old-style tests use."""
import sys

import conftest  # noqa: F401
from rigcore import cards, findings, preview


def test_a_merge_card_offers_minors_only_when_there_is_something_minor():
    assert cards.card_actions("merge", {}) == ["merge", "park", "reviewer"]
    assert cards.card_actions("merge", {"smells": ["x"]})[-1] == "minors"
    assert cards.card_actions("merge", {"findings": [{"severity": "minor", "text": "t"}]})[-1] == "minors"
    assert "minors" not in cards.card_actions("merge", {"findings": [{"severity": "major", "text": "t"}]})


def test_a_verdict_card_offers_the_task_button_only_with_findings():
    assert cards.card_actions("verdict", {}) == ["fix", "overrule", "reviewer", "park"]
    assert cards.card_actions("verdict", {"findings": [{"text": "t"}]}) == ["fix", "overrule", "task", "reviewer", "park"]


def test_a_failed_preview_always_gets_its_own_button_and_only_once():
    for kind in ("merge", "verdict", "automerge"):
        acts = cards.card_actions(kind, {"preview_failed": True})
        assert acts.count("buildfix") == 1, kind
    assert cards.card_actions("automerge", {}) == ["automerge_stop"]


def test_the_run_line_says_green_red_unmeasured_or_not_yet():
    assert cards.run_state_line({"test_green": True, "test_line": "12 passed"}).startswith("Прогін (міряв місток): зелений")
    assert "ЧЕРВОНИЙ" in cards.run_state_line({"test_green": False})
    assert cards.run_state_line({"test_unmeasured": "no suite"}) == "Прогін: не виміряно - no suite"
    assert cards.run_state_line({}) == "Прогін: ще не міряно"
    assert "(unit)" in cards.run_state_line({"test_green": True, "test_scope": "unit"})
    assert "(повний)" not in cards.run_state_line({"test_green": True, "test_scope": "повний"})


def test_card_facts_carry_the_verdict_and_cap_the_lists(monkeypatch):
    monkeypatch.setattr(cards._git, "merge_target", lambda projects: "main")
    monkeypatch.setattr(cards._policy, "merge_allowed", lambda cid: (True, "ok"))
    row = {"branch": "task/x", "title": "  a\n title  ", "review_ok": True, "review_findings": list(range(30)),
           "merge_smells": list(range(9))}
    facts = cards.card_facts("cid", row, ["p"])
    assert facts["into"] == "main" and facts["gate"] == {"open": True, "why": "ok"}
    assert facts["title"] == "a title" and facts["verdict"] == "ok" and facts["review_ok"] is True
    assert len(facts["findings"]) == 20 and len(facts["smells"]) == 6


def test_card_facts_survive_a_failing_gate(monkeypatch):
    def boom(cid):
        raise RuntimeError("no store")
    monkeypatch.setattr(cards._git, "merge_target", boom)
    monkeypatch.setattr(cards._policy, "merge_allowed", boom)
    facts = cards.card_facts("cid", {}, [])
    assert facts["into"] == "" and facts["gate"]["open"] is False and "no store" in facts["gate"]["why"]


def test_every_verdict_has_a_human_word():
    for verdict in (findings.VERDICT_OK, findings.VERDICT_CHANGES, findings.VERDICT_DIAGNOSIS, findings.VERDICT_NONE):
        assert cards.VERDICT_HUMAN[verdict]


def test_a_card_resolved_clears_the_tick_so_the_drive_runs_at_once(monkeypatch):
    preview._CARD_TICK[0] = 123.0
    monkeypatch.setattr(cards._records, "card_update", lambda cid, change: None)
    cards.card_resolved("cid", "parked", False)
    assert preview._CARD_TICK[0] == 0.0


def test_the_bridge_reaches_the_same_objects(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    owner, owner_preview = sys.modules["rigcore.cards"], sys.modules["rigcore.preview"]      # the load re-imports the package
    for name in ("send_card", "card_facts", "card_footer", "drive_cards", "card_resolved", "say_verdict", "card_actions"):
        assert getattr(module, name) is getattr(owner, name), name
    assert module.VERDICT_HUMAN is owner.VERDICT_HUMAN and module._CARD_BUSY is owner._CARD_BUSY
    assert module._CARD_TICK is owner_preview._CARD_TICK
