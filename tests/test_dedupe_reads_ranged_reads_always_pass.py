"""rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round asked why a file was
re-read "83x" in room `479478ed`. Measured directly off that room's own event files on 109
(`TariffOrdersController.php`, path
`.../vicus/app/Http/Controllers/Api/Panel/TariffOrdersController.php`): 83 `view` calls total, but 59 of
them carried a `view_range` - always allowed, by this hook's own design, because a ranged read is the
behaviour the whole guard exists to encourage - and of the 24 range-less ("whole file") calls, 17
(71%) were actually denied (`HookExecutionEvent.blocked: true`, reason text "you have read it N
times"), each denial immediately followed by a run of ranged reads recovering the same content. The
remaining 7 were the first two free reads plus the 1-in-5 relief-valve reads
(`RELIEF_EVERY=4`, which opens on the *fifth* attempt after the first refusal, not the fourth - see the
count below). This is `dedupe-reads.py` working exactly as designed, not a cache-key bug: **no fix was
made to this file** - these are regression tests pinning that finding, sized down from the real 83/24/17
numbers to a small, exact, reproducible sequence, so a future change to this hook cannot silently widen
the "ranges are always free" rule or silently break the refusal/relief counting without a test noticing.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

HOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "devtools-stacks", "canvas-workspace", "dedupe-reads.py")

_counter = itertools.count()


def _load():
    name = "dedupe_reads_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, HOOK_PATH)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    out = captured.getvalue().strip()
    return code, (json.loads(out) if out else None)


def _view(path, session_id="room0001", view_range=None):
    args = {"command": "view", "path": path}
    if view_range is not None:
        args["view_range"] = view_range
    return {"tool_name": "file_editor", "session_id": session_id, "tool_input": args}


def test_the_first_two_whole_file_reads_are_always_free(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    code1, _ = _run(mod, _view(str(target)))
    code2, _ = _run(mod, _view(str(target)))
    assert (code1, code2) == (0, 0)


def test_the_third_unchanged_whole_file_read_is_refused(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    _run(mod, _view(str(target)))
    _run(mod, _view(str(target)))
    code, body = _run(mod, _view(str(target)))
    assert code == 2
    assert body["decision"] == "deny"
    assert "read this file 3 times" in body["reason"]


def test_a_ranged_read_is_always_allowed_no_matter_how_many_times(tmp_path):
    """This is the design fact the "83x" measurement turned on: of that room's 83 views of one path,
    59 carried a range and none of the 59 were ever refused. Reproduced here at 50 repeats of the same
    range on a file that never changes."""
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {\n" + ("    // line\n" * 50) + "}\n", encoding="utf-8")

    codes = [_run(mod, _view(str(target), view_range=[1, 20]))[0] for _ in range(50)]
    assert all(code == 0 for code in codes)


def test_a_changed_file_resets_the_refusal_streak(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    _run(mod, _view(str(target)))
    _run(mod, _view(str(target)))
    code, _ = _run(mod, _view(str(target)))
    assert code == 2                                    # third unchanged read: refused

    target.write_text("<?php\nclass Controller { public function x() {} }\n", encoding="utf-8")
    code, _ = _run(mod, _view(str(target)))
    assert code == 0                                    # content actually changed: free again


def test_relief_valve_opens_on_the_fifth_repeated_attempt(tmp_path):
    """RELIEF_EVERY=4 checks the count *before* incrementing, so the valve opens on attempt 5, 10, 15
    ... after the first refusal - matching the real sequence measured in room `479478ed` (denied at
    "3 times", "4 times", "5 times", "6 times", then allowed once before "8 times" denies again)."""
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    _run(mod, _view(str(target)))                        # 1st: free (first sight)
    _run(mod, _view(str(target)))                        # 2nd: free (MIN_READS_BEFORE_REFUSING)
    results = [_run(mod, _view(str(target)))[0] for _ in range(6)]
    # attempts 3..8 overall: deny, deny, deny, deny, ALLOW (relief), deny
    assert results == [2, 2, 2, 2, 0, 2]


def test_the_measured_room_shape_83_views_59_ranged_24_whole_17_denied(tmp_path):
    """Replays the exact split measured on 109 for room `479478ed`'s `TariffOrdersController.php`: 24
    range-less views interleaved with 59 ranged views (the room's own real order, condensed - a
    range-less view every so often, several ranged reads recovering detail after each denial). Asserts
    the totals this task's own investigation found: 0 of the 59 ranged reads ever denied, 17 of the 24
    range-less reads denied - i.e. this hook, unmodified, already produces the outcome the research doc
    could only describe as "worth a closer per-file pass" before this measurement was taken.
    """
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "TariffOrdersController.php"
    target.write_text("<?php\n" + ("// line\n" * 400), encoding="utf-8")

    range_denials = 0
    whole_denials = 0
    whole_attempts = 0
    # 24 range-less attempts, each followed by a handful of ranged reads recovering content - not the
    # literal per-round split of the real event stream (this test only pins the two totals that split
    # produces: 59 ranged reads total, 0 of them ever denied), just 24 numbers that sum to it.
    ranged_per_round = [2] * 13 + [3] * 11
    assert len(ranged_per_round) == 24
    assert sum(ranged_per_round) == 59
    for round_ranged in ranged_per_round:
        whole_attempts += 1
        code, _ = _run(mod, _view(str(target)))
        if code == 2:
            whole_denials += 1
        for _ in range(round_ranged):
            code, _ = _run(mod, _view(str(target), view_range=[1, 20]))
            if code == 2:
                range_denials += 1

    assert whole_attempts == 24
    assert range_denials == 0
    # 17 before the per-path total (MAX_WHOLE_VIEWS = 6) existed: the 7th read the relief valve let through is now refused too.
    assert whole_denials == 18


# ---- 2026-10-06: the second identical read is refused when the event log shows no condensation since the first

def _room_log(tmp_path, sid="room0001"):
    events = tmp_path / "conversations" / sid.replace("-", "") / "events"
    events.mkdir(parents=True, exist_ok=True)
    return events


def _event(events, index, condensation=False):
    head = ('{"id":"e%d","timestamp":"2026-10-06T10:00:00","source":"environment","parent_id":"p",'
            '"forgotten_event_ids":["a","b"],"summary":"s","kind":"Condensation"}' if condensation
            else '{"id":"e%d","timestamp":"2026-10-06T10:00:00","source":"agent","kind":"ActionEvent"}') % index
    (events / ("event-%05d-uuid.json" % index)).write_text(head, encoding="utf-8")


def _obs(events, index, path, lines, error=False, clipped=False):
    """The room's FileEditorObservation for a full `view` of `path`, showing lines 1..`lines` the way the editor does."""
    text = "\n".join("%6d\tline %d" % (n, n) for n in range(1, lines + 1))
    if clipped:
        text += "\n<response clipped><NOTE>To save on context only part of this file has been shown to you.</NOTE>"
    body = {"id": "o%d" % index, "kind": "ObservationEvent", "source": "environment", "tool_call_id": "call-%d" % index,
            "observation": {"kind": "FileEditorObservation", "command": "view", "path": path, "is_error": error,
                            "error": "boom" if error else None, "content": [{"type": "text", "text": text}]}}
    (events / ("event-%05d-uuid.json" % index)).write_text(json.dumps(body), encoding="utf-8")


def _mod_with_log(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    mod.CONV_ROOT = str(tmp_path / "conversations")
    return mod


def test_the_second_unchanged_read_is_refused_with_a_pointer_when_nothing_was_condensed(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    for i in range(3):
        _event(events, i)
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 3, str(target), 2)                     # the room really got both lines
    code, body = _run(mod, _view(str(target)))
    assert code == 2
    assert "Unchanged since your read at step 1 (lines 1-2)" in body["reason"]
    assert "still in your context" in body["reason"] and "view_range" in body["reason"]


def test_a_read_after_a_condensation_is_a_fresh_read_not_a_refusal(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    _event(events, 0)
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 1, str(target), 2)
    _event(events, 2, condensation=True)                # the condenser dropped the copy the room read
    assert _run(mod, _view(str(target)))[0] == 0        # so reading it again is not a repeat
    _obs(events, 3, str(target), 2)
    assert _run(mod, _view(str(target)))[0] == 2        # ... but the copy it just made is


def test_an_edit_between_two_reads_resets_the_count(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    _event(events, 0)
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 1, str(target), 2)
    target.write_text("<?php\nclass Controller { /* edited */ }\n", encoding="utf-8")
    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 2, str(target), 2)
    assert _run(mod, _view(str(target)))[0] == 2


def test_a_first_read_that_failed_put_nothing_in_the_context_so_the_next_read_is_free(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    _event(events, 0)
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")
    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 1, str(target), 0, error=True)
    assert _run(mod, _view(str(target)))[0] == 0        # starts over: this is the first real read
    _obs(events, 2, str(target), 2)
    assert _run(mod, _view(str(target)))[0] == 2


def test_a_clipped_first_read_is_named_as_clipped_with_the_range_for_the_rest(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    _event(events, 0)
    target = tmp_path / "big.ts"
    target.write_text("".join("line %d\n" % n for n in range(1, 501)), encoding="utf-8")
    assert _run(mod, _view(str(target)))[0] == 0
    _obs(events, 1, str(target), 120, clipped=True)
    code, body = _run(mod, _view(str(target)))
    assert code == 2
    assert "only lines 1-120 of 500" in body["reason"] and "[121, 500]" in body["reason"]
    assert "still in your context" not in body["reason"]


def test_without_the_first_reads_observation_the_cautious_limit_stays(tmp_path):
    mod = _mod_with_log(tmp_path)
    events = _room_log(tmp_path)
    _event(events, 0)
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")
    assert [_run(mod, _view(str(target)))[0] for _ in range(3)] == [0, 0, 2]


def test_without_a_readable_log_the_third_read_stays_the_first_refusal(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    mod.CONV_ROOT = str(tmp_path / "no-such-dir")
    target = tmp_path / "Controller.php"
    target.write_text("<?php\nclass Controller {}\n", encoding="utf-8")

    assert [_run(mod, _view(str(target)))[0] for _ in range(3)] == [0, 0, 2]


# ---- rig-room-brief-tests: a total per path that an edit, a condensation or the relief valve never resets

def test_the_seventh_whole_view_of_one_path_is_refused_even_when_the_file_changes_between_reads(tmp_path):
    """Room a5a2c17d opened one file 161 times: every edit reset the streak, so no read was ever 'a repeat'."""
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    target = tmp_path / "Big.php"
    codes = []
    for i in range(mod.MAX_WHOLE_VIEWS + 2):
        target.write_text("<?php // version %d\n" % i, encoding="utf-8")
        codes.append(_run(mod, _view(str(target))))
    assert [c for c, _b in codes] == [0] * mod.MAX_WHOLE_VIEWS + [2, 2]
    reason = codes[-1][1]["reason"]
    assert "view_range" in reason and "rg -n" in reason and str(target) in reason


def test_the_total_is_per_path_and_per_conversation_and_a_range_is_always_free(tmp_path):
    mod = _load()
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    one, two = tmp_path / "One.php", tmp_path / "Two.php"
    for n, path in enumerate((one, two)):
        path.write_text("<?php // %d\n" % n, encoding="utf-8")
    for i in range(mod.MAX_WHOLE_VIEWS):
        one.write_text("<?php // %d\n" % i, encoding="utf-8")
        assert _run(mod, _view(str(one)))[0] == 0
    one.write_text("<?php // last\n", encoding="utf-8")
    assert _run(mod, _view(str(one)))[0] == 2
    assert _run(mod, _view(str(one), view_range=[1, 5]))[0] == 0     # the way out is never refused
    assert _run(mod, _view(str(two)))[0] == 0                        # another path
    assert _run(mod, _view(str(one), session_id="another-room"))[0] == 0   # another conversation
