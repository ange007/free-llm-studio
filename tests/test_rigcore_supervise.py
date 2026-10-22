"""`rigcore.supervise` owns room supervision (step 15): `nudges` says things to a running room, `stall` watches it and recovers it.
Imported directly, not through `bridge.py`; the last tests pin that the bridge still reaches the same objects and that
`gate_caller()` still files a nudge under "rooms" by its function name (the reason no nudge is renamed)."""
import sys
from datetime import datetime, timedelta

import conftest  # noqa: F401
from rigcore.supervise import nudges, stall


def _actions(*summaries):
    return [{"kind": "ActionEvent", "tool_name": "execute_bash", "s": s} for s in summaries]


def test_a_repeated_action_is_the_last_one_seen_need_times(monkeypatch):
    monkeypatch.setattr(nudges._canvas, "tool_summary", lambda e: e["s"])
    assert nudges.repeated_action(_actions("ls", "ls", "ls")) == "ls"
    assert nudges.repeated_action(_actions("ls", "pwd", "ls")) is None
    assert nudges.repeated_action(_actions("a", "ls", "ls", "ls")) == "ls"
    assert nudges.repeated_action(_actions("ls", "ls")) is None
    assert nudges.repeated_action(_actions("ls", "ls", "ls") + [{"kind": "ActionEvent", "tool_name": "finish", "s": "x"}]) == "ls"
    assert nudges.repeated_action(None) is None


def test_the_age_of_an_event_is_read_as_utc_and_never_negative():
    stamp = (datetime.utcnow() - timedelta(seconds=90)).strftime("%Y-%m-%dT%H:%M:%S.%f")
    assert 85 <= nudges.event_age(stamp) <= 100
    assert nudges.event_age((datetime.utcnow() + timedelta(hours=2)).isoformat()) == 0.0
    assert nudges.event_age("") is None and nudges.event_age("not a time") is None


def test_a_lone_read_is_one_read_that_could_have_carried_more():
    assert nudges._lone_read("cat a.txt") and nudges._lone_read("sed -n 1,5p a")
    assert not nudges._lone_read("cat a.txt && cat b.txt") and not nudges._lone_read("cat a | head")
    assert not nudges._lone_read("python x.py")


def test_an_announcement_without_the_action_is_caught_and_a_report_is_not(monkeypatch):
    monkeypatch.setattr(nudges._canvas, "message_text", lambda e: e["t"])

    def said(text):
        return [{"kind": "MessageEvent", "source": "agent", "t": text}]
    assert nudges.announced_and_stopped(said("Let me check the config file now")).startswith("Let me check")
    assert nudges.announced_and_stopped(said("Done, everything is fixed.")) == ""
    assert nudges.announced_and_stopped(said("Let me look at it.") + [{"kind": "ActionEvent", "tool_name": "finish"}]) == ""
    assert nudges.announced_and_stopped(said("did you mean the second file?")) == ""
    assert nudges.announced_and_stopped(said("and then the build step runs the whole suite against")).startswith("(")
    assert nudges.announced_and_stopped([]) == ""


def test_letters_are_told_apart_by_script_and_a_mixture_is_not_a_language():
    assert nudges.letter_script("a") == "latin" and nudges.letter_script("ж") == "cyrillic"
    assert nudges.letter_script("7") is None and nudges.letter_script(".") is None
    assert nudges.script_profile("ab ж 1") == {"latin": 2, "cyrillic": 1}
    assert nudges.prose_script("a" * 60) == "latin"
    assert nudges.prose_script("a" * 20) is None                         # too little to judge
    assert nudges.prose_script("a" * 30 + "ж" * 30) is None             # a mixture, not a language


def test_prose_is_foreign_only_when_less_than_a_quarter_is_the_persons_script():
    assert nudges.foreign_to("a" * 80, "cyrillic") is True
    assert nudges.foreign_to("ж" * 70 + "a" * 10, "cyrillic") is False
    assert nudges.foreign_to("a" * 10, "cyrillic") is False              # too short to judge
    assert nudges.foreign_to("a" * 80, None) is False


def test_a_tool_call_written_as_text_is_a_leak():
    assert nudges.call_leaked("sure <function_calls><invoke name='x'>") is True
    assert nudges.call_leaked("a < b and c > d") is False
    assert nudges.call_leaked(None) is False


def test_a_new_task_needs_length_a_declared_task_and_no_continuation_word(monkeypatch):
    monkeypatch.setattr(nudges._records, "_stage", lambda key: {"task_text": "old task"})
    long_text = "please build a whole new thing with many parts " * 4
    assert nudges.looks_like_new_task("k", long_text) is True
    assert nudges.looks_like_new_task("k", "ok") is False
    assert nudges.looks_like_new_task("k", "далі " + long_text) is False
    monkeypatch.setattr(nudges._records, "_stage", lambda key: {"task_text": ""})
    assert nudges.looks_like_new_task("k", long_text) is False


def test_the_loop_advice_names_the_action_and_ends_with_a_tail():
    ev = {"what": "cat missing.txt", "count": 4, "output": "No such file", "klass": "missing", "tool": "bash", "shape": "identical"}
    text = stall.loop_advice(ev)
    assert "cat missing.txt" in text and text.endswith(stall._i18n.tr("loop_tail"))
    assert "cat x" in stall.loop_advice("cat x")                         # the old string call style still works
    assert stall.loop_advice(dict(ev, klass="never-heard-of")) != stall.loop_advice(ev)


def test_the_host_line_reads_the_numbers_it_is_given():
    line = stall.host_line({"total_mb": 8000, "available_mb": 1200, "verdict": "tight"})
    assert "8000" in line or "1200" in line


def test_the_host_line_names_memory_and_the_root_disk_and_the_short_one_leads():
    """2026-10-22: «мало місця на диску - вільно 7873 МБ із 10892» put the memory numbers under a disk headline and called the disk figure a bare
    «диск 1798 МБ». Memory and disk are now each labelled, and a disk verdict leads with the disk."""
    state = {"total_mb": 10892, "available_mb": 7873, "disk_free_mb": 1798, "disk_total_mb": 52204, "verdict": "disk_tight",
             "containers": [{"name": "lampac-nextgen", "mb": 1086}], "last_reclaim": {"freed_mb": 8, "disk_freed_mb": 0, "level": "light"}}
    line = stall.host_line(state).split("\n")[0]
    assert line.startswith("⚠️ Хост застосунків: мало місця на диску - диск (/): вільно 1798 МБ із 52204; памʼять: вільно 7873 МБ із 10892")
    assert "найбільший за памʼяттю: lampac-nextgen 1086 МБ" in line
    assert "8 МБ памʼяті й 0 МБ диска" in stall.host_line(state)
    tight = stall.host_line(dict(state, verdict="tight", available_mb=900, swap_used_mb=300))
    assert tight.index("памʼять: вільно 900 МБ із 10892, своп 300 МБ") < tight.index("диск (/): вільно 1798 МБ із 52204")


def test_the_host_line_still_reads_a_collector_that_does_not_report_the_disk_size_yet():
    line = stall.host_line({"total_mb": 8000, "available_mb": 1200, "disk_free_mb": 1500, "verdict": "disk_tight"})
    assert "диск (/): вільно 1500 МБ;" in line and "із 1500" not in line


def test_the_stall_constants_name_the_events_that_count():
    assert "MessageEvent" in stall.STALL_PROGRESS_KINDS and "ServerErrorEvent" in stall.STALL_ERROR_KINDS
    assert stall.RECOVERY_LIMIT >= 1


def test_the_bridge_reaches_the_same_objects(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    owner_nudges, owner_stall = sys.modules["rigcore.supervise.nudges"], sys.modules["rigcore.supervise.stall"]   # the load re-imports
    for name in ("nudge_silent_finish", "nudge_language", "repeated_action", "push_unfinished", "hint_due", "handoff_ready"):
        assert getattr(module, name) is getattr(owner_nudges, name), name
    for name in ("stall_watch", "stuck_recover", "report_finished", "recover_conversation", "host_watch", "loop_advice"):
        assert getattr(module, name) is getattr(owner_stall, name), name
    assert module.RECOVERY_LIMIT == owner_stall.RECOVERY_LIMIT


def test_a_nudge_is_still_filed_under_rooms_by_its_function_name(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    notify = sys.modules["rigcore.notify"]
    seen = []

    def nudge_probe():
        seen.append(notify.gate_caller())
    nudge_probe()
    assert seen == [("rooms", "nudge_probe")]
