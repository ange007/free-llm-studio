"""The bridge's own mirrored chatter lands as unread `warn` notices - measured live 2026-09-29: 35
bridge/say_conv, 25 bridge/card_note, 14 bridge/send_card of 143 unread (74, more than half). All
three already say the same thing a second time: `say_conv` mirrors into the room's own topic,
`card_note`/`send_card` write the review card the panel already shows. `gate_severity()` gives these
three `info` instead of `warning` - kept, just no longer counted as actionable unread
(`review-server`'s own `countable_unread` only counts `warn`/`action`, and `NOTICE_TIER` maps
`info` -> `info` already, unchanged here) - while a real failure or escalation (any other speaker)
still reads `warning` -> `warn`, unchanged.
"""
import conftest


def test_gate_severity_info_for_the_three_named_speakers(bridge):
    assert bridge.module.gate_severity("say_conv") == "info"
    assert bridge.module.gate_severity("card_note") == "info"
    assert bridge.module.gate_severity("send_card") == "info"


def test_gate_severity_stays_warning_for_a_real_failure_speaker(bridge):
    assert bridge.module.gate_severity("escalate_broken_tools") == "warning"
    assert bridge.module.gate_severity("refusal_streak_recover") == "warning"
    assert bridge.module.gate_severity("bridge") == "warning"


def test_gate_row_uses_info_severity_for_say_conv(bridge):
    row = bridge.module.gate_row("hello", "rooms", "say_conv")
    assert row["severity"] == "info"
    assert row["kind"] == "bridge/say_conv"


def test_gate_row_keeps_warning_for_an_unlisted_speaker(bridge):
    row = bridge.module.gate_row("something broke", "rooms", "escalate_broken_tools")
    assert row["severity"] == "warning"


def test_notice_gate_row_uses_info_severity_for_card_note(bridge):
    """Exercises the inline row built inside `notice_gate()` itself (a separate construction from
    `gate_row()`) - stubs `gate_caller()` to look like a call from `card_note`, the shape a live
    sendMessage call arrives in."""
    bridge.module.gate_caller = lambda: ("reviews", "card_note")
    bridge.module.gate_quiet = lambda: (False, "")
    recorded = []
    bridge.module.gate_record = lambda row, outcome, detail: recorded.append((row, outcome))
    bridge.module.notice_gate("sendMessage", {"text": "рев'ю на картці"})
    assert recorded
    row, outcome = recorded[0]
    assert row["severity"] == "info"
    assert row["kind"] == "bridge/card_note"
    assert outcome == "sent"


def test_notice_gate_row_keeps_warning_for_an_escalation(bridge):
    bridge.module.gate_caller = lambda: ("rooms", "escalate_broken_tools")
    bridge.module.gate_quiet = lambda: (False, "")
    recorded = []
    bridge.module.gate_record = lambda row, outcome, detail: recorded.append((row, outcome))
    bridge.module.notice_gate("sendMessage", {"text": "інструмент зламався"})
    assert recorded
    row, _outcome = recorded[0]
    assert row["severity"] == "warning"


def test_review_server_maps_info_severity_out_of_countable_unread(review_server):
    """Closes the loop end to end: `notice_tier("info")` (unchanged review-server code, `commit
    7193f5a`) must still read `info`, which the panel's own unread count already excludes."""
    assert review_server.notice_tier("info") == "info"
    assert review_server.notice_tier("warning") == "warn"
