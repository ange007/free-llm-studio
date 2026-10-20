"""A critical notice reaches the owner whatever the panel muted, and is limited only by its incident's hour.

2026-10-03 and 2026-10-04: the thin pool filled and 109's root disk filled while `notify_infra` was off, and
the 10-04 backup failure was logged "not sent - muted". rig-notify's `critical` severity ignores the category
mute and the quiet hours; the only brake is one notice per incident key (`--kind`) per hour.

rig-notify is driven through its own main() with the Telegram send replaced, so every decision on the way
(category mute, quiet hours, the repeat counter, the hour limit) is the real code.
"""
import json
import sys
import time

import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/litellm/rig-notify"


def _notify(tmp_path, monkeypatch, settings=None, quiet_now=False, fail=False):
    """(module, sent texts) with an empty state directory and the given panel settings."""
    (tmp_path / "settings.json").write_text(json.dumps(settings or {}))
    mod = conftest._load_module_from_path(PATH, "rig_notify", {
        "RIG_NOTIFY_STATE_DIR": str(tmp_path), "RIG_NOTIFY_NOTICES": str(tmp_path / "notices.jsonl"),
        "RIG_NOTIFY_CONF": str(tmp_path / "none"), "RIG_NOTIFY_SETTINGS": str(tmp_path / "settings.json")})
    sent = []
    monkeypatch.setattr(mod, "env_value", lambda name: {"TG_BOT_TOKEN": "t", "TG_ALLOWED_CHATS": "1"}.get(name, ""))
    monkeypatch.setattr(mod, "send", lambda token, chat, text, markdown=False: ("down" if fail else sent.append(text) or ""))
    monkeypatch.setattr(mod, "quiet_status", lambda settings=None, now=None: (quiet_now, "test window"))
    return mod, sent


def _say(mod, monkeypatch, text, severity="critical", kind="disk:109"):
    monkeypatch.setattr(sys, "argv", ["rig-notify", "--quiet", "--source", "rig-storage-guard", "--kind", kind,
                                      "--severity", severity, text])
    return mod.main()


def test_a_muted_category_does_not_hold_a_critical_notice(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch, {"notify_infra": False})
    assert _say(mod, monkeypatch, "the thin pool is at 93%") == 0
    assert sent == ["the thin pool is at 93%"]


def test_the_same_mute_still_holds_a_warning(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch, {"notify_infra": False})
    _say(mod, monkeypatch, "the thin pool is at 83%", severity="warning")
    assert sent == []


def test_quiet_hours_do_not_hold_a_critical_notice_but_hold_a_warning(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch, {"quiet_hours": True}, quiet_now=True)
    _say(mod, monkeypatch, "a warning", severity="warning", kind="w")
    assert sent == [] and (tmp_path / "queue.json").exists()
    _say(mod, monkeypatch, "a critical one")
    assert sent == ["a critical one"]


def test_one_critical_notice_per_incident_per_hour(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch)
    _say(mod, monkeypatch, "root at 96%")
    _say(mod, monkeypatch, "root at 97%")                       # same incident, text changed: held
    assert sent == ["root at 96%"]
    _say(mod, monkeypatch, "pool at 91%", kind="pool")          # another incident: not held
    assert sent == ["root at 96%", "pool at 91%"]


def test_the_hour_ends_and_the_incident_is_told_again(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch)
    _say(mod, monkeypatch, "root at 96%")
    book = json.loads((tmp_path / "critical.json").read_text())
    (tmp_path / "critical.json").write_text(json.dumps({k: time.time() - 3700 for k in book}))
    _say(mod, monkeypatch, "root at 98%")                       # the repeat counter must not hold this one
    assert sent == ["root at 96%", "root at 98%"]


def test_a_telegram_outage_does_not_spend_the_hour(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch, fail=True)
    _say(mod, monkeypatch, "root at 96%")
    assert not (tmp_path / "critical.json").exists()
    mod, sent = _notify(tmp_path, monkeypatch)
    _say(mod, monkeypatch, "root at 96%")
    assert sent == ["root at 96%"]


def test_a_severity_other_than_critical_is_not_given_the_exemption(tmp_path, monkeypatch):
    mod, sent = _notify(tmp_path, monkeypatch, {"notify_infra": False})
    _say(mod, monkeypatch, "urgent but not critical", severity="urgent")
    assert sent == []
