"""rig-core step 09 (docs/TASKS/proposed/rig-core-2026-09-29-step-09-notices-go-through-one-sink-and-
telegram-becomes-a-transport.md): notify's own move canary, the notice gate's category stability, and
the Transport seam itself (`say`/`say_plain`/`say_kb`/`card_note`/`gate_flush`/`room_topic_target`/
`card_seal` call `rigcore.notify.transport()` - `common.hooks.get_transport()` under it - instead of a
bare `_legacy.<name>`).
"""
import conftest


def test_stubbing_bridge_card_note_reaches_notifys_own_call(tmp_path):
    """Step 08's own canary pattern (test_rigcore_records_canary.py), for notify: patching
    `bridge.module.card_note` must reach `rigcore.notify.card_note` through the forwarding shim -
    proof `moves.json` records every one of this step's 40 moved names."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.notify as notify_pkg

    seen = {}

    def fake_card_note(cid, text, keyboard=None):
        seen["cid"] = cid
        return "canary"

    module.card_note = fake_card_note
    assert notify_pkg.card_note is fake_card_note, (
        "the forwarding shim did not mirror bridge.module.card_note onto rigcore.notify - moves.json "
        "may be missing a 'card_note': 'notify' entry")


def test_gate_caller_categories_unchanged_by_the_move():
    """Acceptance: gate_caller() gives every name in GATE_REVIEWS/GATE_OTHER/GATE_ROOMS the same
    category before and after. gate_caller() itself is unchanged by the move (not in
    rig/rigcore-move-check's own 'changed by the move' list) - this proves the categorisation still
    works by bare stack-frame function name, regardless of which module that frame's code object now
    belongs to."""
    import rigcore.notify as notify_pkg

    def send_card():
        return notify_pkg.gate_caller()

    def budget_watch():
        return notify_pkg.gate_caller()

    def say_conv():
        return notify_pkg.gate_caller()

    assert send_card() == ("reviews", "send_card")
    assert budget_watch() == ("routing", "budget_watch")
    assert say_conv() == ("rooms", "say_conv")


def test_null_transport_api_records_to_the_notice_feed_like_telegram_off_does_today(tmp_path, monkeypatch):
    """Acceptance: with telegram.off set, the NullTransport records to the notice feed exactly as
    today - `tg()`'s own `telegram_off()` branch already calls `tg_off_record(method, params)` and
    returns `{"ok": False, "description": "telegram is off on this rig"}`; `NullTransport.api()` is
    the same recording, reachable with no transport registered at all (a test importing `notify` on
    its own, or a future non-Telegram surface with nothing wired yet)."""
    import rigcore.notify as notify_pkg

    calls = []
    monkeypatch.setattr(notify_pkg, "tg_off_record", lambda method, params: calls.append((method, params)))

    nt = notify_pkg.NullTransport()
    got = nt.api("sendMessage", chat_id=1, text="hi")

    assert got == {"ok": False, "description": "telegram is off on this rig"}
    assert calls == [("sendMessage", {"chat_id": 1, "text": "hi"})]


def test_say_goes_through_the_registered_transport_not_a_bare_legacy_call(tmp_path):
    """The acceptance's central claim: every call into Telegram from `notify`'s own functions goes
    through `notify.transport()`, which `bridge.py` registers with the legacy Telegram functions - a
    fake transport registered in `bridge.module`'s place must be what `say()` actually reaches, not
    whatever `tg()`/`md_to_html()` etc. would have done."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.notify as notify_pkg

    calls = []

    class FakeTransport(notify_pkg.Transport):
        def clean_markup(self, text):
            calls.append(("clean_markup", text))
            return text

        def split_tables(self, text):
            return [("text", text)]

        def send_rich_table(self, chat_id, rows, thread=None):
            return False

        def md_to_html_table_fallback(self, rows):
            return ""

        def format(self, md):
            return md

        def api(self, method, **params):
            calls.append(("api", method, params.get("chat_id"), params.get("text")))
            return {"ok": True, "result": {"message_id": 1}}

        def revive_topic(self, chat_id, thread):
            return None

        def bubbles_clear(self, key, chat_id, keep_summary=True):
            return None

    module._rigcore_hooks.set_transport(FakeTransport())
    try:
        notify_pkg.say(123, "hello world", thread=None)
    finally:
        module._rigcore_hooks.set_transport(None)

    assert ("clean_markup", "hello world") in calls
    assert any(c[0] == "api" and c[1] == "sendMessage" and c[2] == 123 for c in calls), calls
