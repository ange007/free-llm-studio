"""rig-bridge-2026-09-27-a-room-that-ends-triggers-the-next-dispatch: a room that ends starts one dispatcher pass now.

The rules, without a systemd, a thread or a sleep (`Nudger` takes a fake `run` and a fake clock):
  - the events of one ending coalesce into ONE pass, due `debounce` after the first of them; later ones ride along and never push it later;
  - two passes the nudger started are never closer than `spacing`;
  - a pass already running is waited out (it may have read the rooms before the seat freed), up to `max_wait`, then dropped;
  - the timer not being active (the owner's off switch, a ship in progress) means nothing is started;
  - the reason travels to the pass through `nudge.json`, which `take_nudge_note` consumes, and which a failed start does not leave behind.
And the two ends of the door: the client (`nudge`) posts the panel token and the reason, never raises and never blocks; the dispatcher says
why it ran. The bridge's room-end detector asks only for a room it saw running.
"""
import http.server
import json
import threading

import pytest

import conftest
import rigcore.common.dispatchnudge as dn

NOW = 1_000_000.0


class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


class Systemctl:
    """A fake `systemctl`: `states[unit]` is what `is-active` answers; `start` is recorded (and may be made to fail)."""

    def __init__(self, timer="active", service="inactive", start_rc=0):
        self.states = {dn.TIMER: timer, dn.SERVICE: service}
        self.calls = []
        self.start_rc = start_rc

    def __call__(self, argv):
        self.calls.append(list(argv))
        if argv[0] == "is-active":
            return (0 if self.states[argv[1]] == "active" else 3), self.states[argv[1]]
        if argv[0] == "start":
            return self.start_rc, "" if self.start_rc == 0 else "Failed to start"
        return 1, ""

    def starts(self):
        return [c for c in self.calls if c[0] == "start"]


def nudger(tmp_path, ctl=None, clock=None, **kw):
    ctl = ctl or Systemctl()
    clock = clock or Clock()
    said = []
    n = dn.Nudger(run=ctl, clock=clock, state_dir=str(tmp_path), debounce_s=10, spacing_s=30, busy_recheck_s=5, max_wait_s=300,
                  say=said.append, **kw)
    return n, ctl, clock, said


def test_a_reason_is_one_short_plain_line():
    assert dn.clean_reason("room ended (finished)") == "room ended (finished)"
    assert dn.clean_reason("a\nb\x00c") == "a b c"
    assert dn.clean_reason("") == "unspecified"
    assert "x" * 40 not in dn.clean_reason("key " + "x" * 40)
    assert len(dn.clean_reason("w " * 200)) <= 80


def test_nothing_is_started_before_the_debounce_is_over(tmp_path):
    n, ctl, clock, _ = nudger(tmp_path)
    assert n.fire() == "idle"
    n.schedule("room ended (finished)")
    clock.t += 9
    assert n.fire() == "wait"
    assert not ctl.starts()


def test_the_events_of_one_ending_become_one_pass(tmp_path):
    n, ctl, clock, said = nudger(tmp_path)
    n.schedule("room ended (finished)")
    clock.t += 4
    n.schedule("merge landed")
    clock.t += 3
    n.schedule("review landed")
    n.schedule("merge landed")                       # the same reason twice is said once
    assert n.due_in() == pytest.approx(3.0)          # the first wish fixed the time: later ones did not push it
    clock.t += 3
    assert n.fire() == "started"
    assert ctl.starts() == [["start", "--no-block", dn.SERVICE]]
    assert n.fire() == "idle"                        # nothing left over: one pass for all three
    assert "room ended (finished), merge landed, review landed" in said[-1]


def test_the_note_names_the_reasons_and_take_consumes_it(tmp_path):
    n, ctl, clock, _ = nudger(tmp_path)
    n.schedule("merge landed")
    clock.t += 10
    assert n.fire() == "started"
    assert (tmp_path / dn.FILE).exists()             # written before the start, so the pass finds it
    said = dn.take_nudge_note(str(tmp_path), now=clock.t + 2)
    assert said.startswith("triggered by: merge landed") and "12 s ago" in said
    assert not (tmp_path / dn.FILE).exists()
    assert dn.take_nudge_note(str(tmp_path), now=clock.t + 3) == ""          # a timer tick or a manual run finds nothing


def test_an_old_unconsumed_note_is_not_taken_for_a_trigger(tmp_path):
    (tmp_path / dn.FILE).write_text(json.dumps({"at": NOW, "first": NOW, "reasons": ["merge landed"]}))
    said = dn.take_nudge_note(str(tmp_path), now=NOW + dn.STALE_S + 60)
    assert "stale nudge" in said
    assert not (tmp_path / dn.FILE).exists()


def test_a_broken_note_is_consumed_and_says_nothing(tmp_path):
    (tmp_path / dn.FILE).write_text("{not json")
    assert dn.take_nudge_note(str(tmp_path), now=NOW) == ""
    assert not (tmp_path / dn.FILE).exists()


def test_two_passes_it_started_are_never_closer_than_the_spacing(tmp_path):
    n, ctl, clock, _ = nudger(tmp_path)
    n.schedule("room ended (finished)")
    clock.t += 10
    assert n.fire() == "started"
    clock.t += 1
    assert n.schedule("room ended (error)") == pytest.approx(29.0)     # due at the first start + 30, not +10
    clock.t += 28
    assert n.fire() == "wait"
    clock.t += 2
    assert n.fire() == "started"
    assert len(ctl.starts()) == 2


def test_a_running_pass_is_waited_out_then_one_more_is_started(tmp_path):
    ctl = Systemctl(service="activating")
    n, ctl, clock, _ = nudger(tmp_path, ctl=ctl)
    n.schedule("room ended (finished)")
    clock.t += 10
    assert n.fire() == "wait"                        # the running pass may have read the rooms before this seat freed
    assert not ctl.starts()
    clock.t += 5
    assert n.fire() == "wait"
    ctl.states[dn.SERVICE] = "inactive"
    clock.t += 5
    assert n.fire() == "started"
    assert len(ctl.starts()) == 1


def test_a_pass_that_never_ends_drops_the_wish_and_leaves_it_to_the_timer(tmp_path):
    ctl = Systemctl(service="activating")
    n, ctl, clock, said = nudger(tmp_path, ctl=ctl)
    n.schedule("room ended (finished)")
    clock.t += 10
    results = []
    for _ in range(80):
        results.append(n.fire())
        if results[-1] != "wait":
            break
        clock.t += 5
    assert results[-1] == "dropped"
    assert n.due_in() is None and not ctl.starts()
    assert "timer is the fallback" in said[-1]


def test_a_timer_that_is_not_active_is_the_owners_off_switch(tmp_path):
    n, ctl, clock, said = nudger(tmp_path, ctl=Systemctl(timer="inactive"))
    n.schedule("room ended (finished)")
    clock.t += 10
    assert n.fire() == "timer-off"
    assert not ctl.starts() and not (tmp_path / dn.FILE).exists()
    assert n.due_in() is None
    assert "off on purpose" in said[-1]


def test_a_failed_start_leaves_no_note_behind(tmp_path):
    n, ctl, clock, said = nudger(tmp_path, ctl=Systemctl(start_rc=1))
    n.schedule("merge landed")
    clock.t += 10
    assert n.fire() == "failed"
    assert not (tmp_path / dn.FILE).exists()         # it would have mislabelled the next tick
    assert n.started == 0 and "could not start" in said[-1]
    clock.t += 1
    assert n.schedule("merge landed") == pytest.approx(10.0)   # a failed start is not a start: no spacing owed


def test_nudge_without_a_panel_or_a_token_is_a_quiet_no_op(monkeypatch, tmp_path):
    monkeypatch.setattr(dn._config, "PANEL_BASE_URL", "")
    assert dn.nudge("room ended (finished)") is False
    monkeypatch.setattr(dn._config, "PANEL_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(dn._config, "PANEL_TOKEN_FILE", str(tmp_path / "no-such-token"))
    assert dn.nudge("room ended (finished)") is False


def test_nudge_inside_the_panel_schedules_directly(monkeypatch):
    seen = []
    monkeypatch.setattr(dn, "schedule_pass", seen.append)
    monkeypatch.setattr(dn, "_LOCAL", [True])
    assert dn.nudge("room deleted") is True
    assert seen == ["room deleted"]


def test_nudge_posts_the_reason_with_the_panel_token(monkeypatch, tmp_path):
    got = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, self.headers.get("X-Panel-Token"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    token = tmp_path / "panel-token"
    token.write_text("t-0123\n")
    monkeypatch.setattr(dn._config, "PANEL_BASE_URL", "http://127.0.0.1:%d/" % server.server_address[1])
    monkeypatch.setattr(dn._config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.setattr(dn, "_LOCAL", [False])
    try:
        assert dn.nudge("merge landed") is True
        dn._drain()                                   # what a short-lived process does at exit
    finally:
        server.shutdown()
    assert got == [("/api/dash/dispatch-nudge", "t-0123", {"reason": "merge landed"})]


def test_a_panel_that_is_down_costs_the_caller_nothing(monkeypatch, tmp_path):
    token = tmp_path / "panel-token"
    token.write_text("t-0123")
    monkeypatch.setattr(dn._config, "PANEL_BASE_URL", "http://127.0.0.1:9")          # nothing listens on the discard port
    monkeypatch.setattr(dn._config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.setattr(dn, "_LOCAL", [False])
    assert dn.nudge("merge landed") is True           # handed on; the failure is the poster's own, said once
    dn._drain()


def test_the_panel_route_answers_ok_and_schedules(monkeypatch):
    seen = []
    monkeypatch.setattr(dn, "schedule_pass", lambda reason: seen.append(reason) or 10.0)
    body, status = dn.nudge_action({"reason": "room ended (error)"})
    assert status == 200 and body == {"ok": True, "due_in": 10.0}
    assert seen == ["room ended (error)"]


def test_the_bridge_asks_only_for_a_room_it_saw_running():
    import rigcore.loop as rigloop
    rigloop._SEEN_RUNNING.clear()
    asked = []
    note = lambda key, status: rigloop.note_room_left_running(key, status, nudge=asked.append)      # noqa: E731
    assert note("a", "finished") is False                    # first seen already finished: nothing was freed just now
    assert note("a", "running") is False
    assert note("a", "idle") is False                        # a turn boundary, not an ending
    assert note("a", "running") is False
    assert note("a", "waiting_for_confirmation") is False
    assert note("a", "finished") is True
    assert note("a", "finished") is False                    # once per ending
    assert asked == ["room ended (finished)"]
    for status in ("error", "stuck", "paused"):
        note("b", "running")
        assert note("b", status) is True
    assert asked[1:] == ["room ended (error)", "room ended (stuck)", "room ended (paused)"]
    rigloop._SEEN_RUNNING.clear()


def test_the_dispatcher_says_why_it_ran_and_a_dry_run_leaves_the_note(tmp_path, capsys):
    mod = conftest.load_autodispatch(tmp_path)
    mod.mode = lambda: ("off", "test")                       # the pass ends right after the line under test
    state_dir = tmp_path / "autodispatch-state"
    (state_dir / dn.FILE).write_text(json.dumps({"at": dn.time.time(), "first": dn.time.time() - 7, "reasons": ["merge landed"]}))
    mod.run(True)
    assert "triggered by" not in capsys.readouterr().out
    assert (state_dir / dn.FILE).exists()
    mod.run(False)
    out = capsys.readouterr().out
    assert out.index("triggered by: merge landed") < out.index("mode: off")
    assert not (state_dir / dn.FILE).exists()
    mod.run(False)
    assert "triggered by" not in capsys.readouterr().out


def test_the_timer_stays_a_three_minute_fallback():
    text = open(conftest.REPO_ROOT + "/devtools-stacks/systemd/rig-autodispatch.timer", encoding="utf-8").read()
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
    assert "OnUnitActiveSec=3min" in lines
    assert not any(l.startswith("OnUnitActiveSec=") and l != "OnUnitActiveSec=3min" for l in lines)


@pytest.mark.parametrize("needle", [
    '_nudge.schedule_pass("room deleted")', '_nudge.schedule_pass("room requeued")', '_nudge.schedule_pass("room abandoned")',
    '_nudge.schedule_pass("room stopped")', '_nudge.nudge_action(data)', "_nudge.serve_nudges_here()",
])
def test_the_panel_wires_every_room_action_that_frees_a_seat(needle):
    import glob
    text = open(conftest.REPO_ROOT + "/devtools-stacks/host-scripts/review-server", encoding="utf-8").read()
    for path in sorted(glob.glob(conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/panel/routes*.py")):     # the POST routes live there now (2026-11-21)
        text += open(path, encoding="utf-8").read()
    assert needle in text


def test_a_landed_merge_and_a_landed_review_ask_for_a_pass():
    for path, needle in (("merge/finish.py", '_dispatchnudge.nudge("merge landed")'), ("review/landing.py", '_dispatchnudge.nudge("review landed")')):
        text = open(conftest.REPO_ROOT + "/devtools-stacks/rig-core/rigcore/" + path, encoding="utf-8").read()
        assert needle in text
