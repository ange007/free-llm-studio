"""rig-stale-holds (devtools-stacks/host-scripts/rig-stale-holds): catch the next hold that outlives its
own stated expiry, the way `openrouter` did for two days (docs/research/2026-09-27-pauses-and-
cooldowns.md).

One fixture state file per hold type per scenario (fresh / stale-liftable / stale-report-only, where that
shape applies to the hold), written straight into `tmp_path` by `conftest.load_stale_holds` /
`stale_holds` - never a copy of a real host's file, always the smallest shape that exercises the check.

Three kinds of hold appear here:
  - liftable (paused, deny-temporal parks, pins): fresh, stale-and-lifted (a fake `model-daily-cap`/
    `model-repair` run that actually edits the fixture, mirroring what the real binary would do), and
    stale-with-lift-attempted-but-unchanged (the binary ran and made no difference - reported, not
    claimed fixed);
  - read-only by explicit design (LiteLLM router cooldowns): never lifted, whatever `--lift` says;
  - read-only because the owning file is off limits to this task (bridge.py, rig-autodispatch,
    review-server): `lane_wait`, `refusal_guard`, recovery, `project_backoff`, `breaker`, `dispatched`,
    paused rooms.
"""
import datetime
import json
import os
import time

import conftest

DAY = 86400.0


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)


# ------------------------------------------------------------------------------------------------ paused:

def test_paused_not_yet_due_is_fresh(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  cline_pass:\n    retry_after: 2099-01-01\n"
          "    reason: not due yet\n")
    holds = module.check_paused(time.time(), module.DEFAULT_GRACE_H)
    assert len(holds) == 1
    assert holds[0]["stale"] is False


def test_paused_past_retry_after_with_no_probe_is_stale(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n"
          "    reason: the day's allowance is spent\n")
    holds = module.check_paused(time.time(), module.DEFAULT_GRACE_H)
    assert len(holds) == 1
    hold = holds[0]
    assert hold["stale"] is True
    assert hold["liftable"] is True
    assert hold["lift_tool"] == "model-daily-cap"


def test_a_pause_on_a_zoned_provider_is_overdue_from_its_own_midnight_not_from_00_utc(stale_holds):
    """Core rule 11 (`day_window`, 2026-10-23): `model-daily-cap` lifts a pause when the PROVIDER's calendar reaches `retry_after`. `google` keeps
    the Pacific day (PDT, UTC-7, in September): 2026-09-25 begins at 07:00 UTC, so with the 1 h grace the pause is stale only after 08:00 UTC -
    not after 01:00 UTC, which would call a pause the tool is still right to hold a failure of the tool."""
    module = stale_holds
    _write(module.PROVIDERS_YAML, "enabled: {}\ntiers: {}\ndeny:\npaused:\n  google:\n    retry_after: 2026-09-25\n    reason: spent\n")

    def at(hour, minute):
        return datetime.datetime(2026, 9, 25, hour, minute, tzinfo=datetime.timezone.utc).timestamp()
    assert module.check_paused(at(7, 30), 1.0)[0]["stale"] is False        # the provider's day began 30 min ago; the grace is 1 h
    assert module.check_paused(at(8, 30), 1.0)[0]["stale"] is True
    zoneless = "enabled: {}\ntiers: {}\ndeny:\npaused:\n  cline_pass:\n    retry_after: 2026-09-25\n    reason: spent\n"
    _write(module.PROVIDERS_YAML, zoneless)
    assert module.check_paused(at(1, 30), 1.0)[0]["stale"] is True         # no zone: 00:00 UTC, as before


def test_paused_with_a_probe_field_is_still_flagged_and_still_liftable(stale_holds):
    """The audit's fix widened `check_pauses()` to lift a no-`probe` entry on the date alone; an entry
    that *does* carry a `probe` is still that same function's ordinary, designed path - both are safe to
    trigger by running the real tool."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  cline_pass:\n    retry_after: 2020-01-01\n"
          "    probe: openai:gpt-x\n    reason: spent\n")
    holds = module.check_paused(time.time(), module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is True


def test_paused_stale_entry_actually_lifted_by_model_daily_cap_reads_as_stale_lifted(stale_holds, tmp_path):
    """The end-to-end shape: `--lift` runs the real binary once, re-reads the policy, and only then
    calls it `stale-lifted` - never on the strength of the attempt alone."""
    module = stale_holds
    block = ("  openrouter:\n    retry_after: 2020-01-01\n"
             "    reason: the day's allowance is spent\n")
    _write(module.PROVIDERS_YAML, "enabled: {}\ntiers: {}\ndeny:\npaused:\n" + block)

    def fake_runner(argv, env, timeout):
        text = open(module.PROVIDERS_YAML, encoding="utf-8").read().replace(block, "")
        _write(module.PROVIDERS_YAML, text)

        class Result:
            returncode = 0
            stdout = "PAUSE LIFTED: openrouter\n"
            stderr = ""
        return Result()

    notified = {}
    results = module.run(time.time(), module.DEFAULT_GRACE_H, True, notified,
                         lift_runner=fake_runner, notify_dry_run=True)
    paused = [h for h in results if h["kind"] == "paused"]
    assert len(paused) == 1
    assert paused[0]["status"] == "stale-lifted"


def test_paused_stale_entry_lift_attempted_but_unchanged_reads_as_stale_reported(stale_holds):
    """A lift attempt that made no difference (the tool ran, the entry is still there) must never be
    reported as fixed."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n"
          "    reason: spent\n")

    def noop_runner(argv, env, timeout):
        class Result:
            returncode = 0
            stdout = ""
            stderr = ""
        return Result()

    notified = {}
    results = module.run(time.time(), module.DEFAULT_GRACE_H, True, notified,
                         lift_runner=noop_runner, notify_dry_run=True)
    paused = [h for h in results if h["kind"] == "paused"]
    assert paused[0]["status"] == "stale-reported"


def test_no_paused_section_at_all_is_not_an_error(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML, "enabled: {}\ntiers: {}\ndeny:\n")
    assert module.check_paused(time.time(), module.DEFAULT_GRACE_H) == []


def test_missing_providers_yaml_is_skipped_not_crashed(stale_holds):
    module = stale_holds
    assert not os.path.exists(module.PROVIDERS_YAML)
    assert module.check_paused(time.time(), module.DEFAULT_GRACE_H) == []
    assert module.check_deny(time.time(), module.DEFAULT_GRACE_H) == []
    assert module.check_pins(time.time(), module.DEFAULT_GRACE_H) == []


# ------------------------------------------------------------------------------------------------ deny:

def test_deny_temporal_park_not_yet_due_is_fresh(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n  gemma-4:\n    kind: temporal\n    until: '2099-01-01'\n"
          "    reason: \"daily limit (2098-12-31), spent 20 of 20\"\n")
    holds = module.check_deny(time.time(), module.DEFAULT_GRACE_H)
    assert len(holds) == 1
    assert holds[0]["stale"] is False


def test_deny_temporal_park_overdue_is_stale_and_liftable_via_model_daily_cap(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n  gemma-4:\n    kind: temporal\n    until: '2020-01-01'\n"
          "    reason: \"daily limit (2019-12-31), spent 20 of 20\"\n")
    holds = module.check_deny(time.time(), module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is True
    assert holds[0]["lift_tool"] == "model-daily-cap"


def test_deny_structural_overdue_with_no_recheck_ok_days_is_stale_report_only(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n  kimi-old:\n    kind: structural\n"
          "    recheck_after: 2020-01-01\n    reason: \"NIM returns 404\"\n")
    holds = module.check_deny(time.time(), module.DEFAULT_GRACE_H, module.DENY_RECHECK_GRACE_H)
    assert len(holds) == 1
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False, "evidence-gated - never auto-lifted by this watchdog"


def test_deny_structural_overdue_but_being_probed_is_not_flagged(stale_holds):
    """`recheck_ok_days` non-empty says the nightly job *is* reaching this entry and is gathering its own
    evidence - not stuck, just not yet over the bar. Not this watchdog's question to force."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n  kimi-old:\n    kind: structural\n"
          "    recheck_after: 2020-01-01\n    recheck_ok_days: '2026-09-20,2026-09-21'\n"
          "    reason: \"NIM returns 404\"\n")
    holds = module.check_deny(time.time(), module.DEFAULT_GRACE_H, module.DENY_RECHECK_GRACE_H)
    assert holds == []


def test_deny_structural_not_yet_past_its_recheck_grace_is_not_flagged(stale_holds):
    module = stale_holds
    tomorrow = time.strftime("%Y-%m-%d", time.gmtime(time.time() + DAY))
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n  kimi-old:\n    kind: structural\n"
          "    recheck_after: '%s'\n    reason: \"NIM returns 404\"\n" % tomorrow)
    holds = module.check_deny(time.time(), module.DEFAULT_GRACE_H, module.DENY_RECHECK_GRACE_H)
    assert holds == []


def test_deny_capability_and_policy_kinds_are_out_of_scope(stale_holds):
    """Never lifted by design, and the audit's own language ("flag if no probe logged") names only the
    probe-lifted (structural) shape - capability/policy carry no such flag at all."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\n"
          "  cap-model:\n    kind: capability\n    recheck_after: 2020-01-01\n    reason: no tool calls\n"
          "  policy-model:\n    kind: policy\n    reason: owner decision\n")
    assert module.check_deny(time.time(), module.DEFAULT_GRACE_H, module.DENY_RECHECK_GRACE_H) == []


# ------------------------------------------------------------------------------------------------ pin_head:

def test_pin_within_its_ceiling_is_fresh(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npin_head:\n  reasoning:\n    model: ministral8\n"
          "    until: '2099-01-01'\n")
    _write_json(module.MODEL_REPAIR_STATE, {"pins": {
        "reasoning": {"model": "ministral8", "was": "nvidia_nim/x", "at": time.time() - 0.1 * DAY}}})
    holds = module.check_pins(time.time(), module.DEFAULT_GRACE_H)
    assert len(holds) == 1
    assert holds[0]["stale"] is False


def test_pin_past_its_own_ceiling_is_stale_and_liftable_via_model_repair(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npin_head:\n  reasoning:\n    model: ministral8\n"
          "    until: '2020-01-01'\n")
    _write_json(module.MODEL_REPAIR_STATE, {"pins": {
        "reasoning": {"model": "ministral8", "was": "nvidia_nim/x", "at": time.time() - 5 * DAY}}})
    holds = module.check_pins(time.time(), module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is True
    assert holds[0]["lift_tool"] == "model-repair"


def test_pin_with_no_state_json_entry_falls_back_to_the_policy_date(stale_holds):
    """A fixture (or a fresh install) with a `pin_head` entry but no matching `model-repair` state row -
    the date in the policy is still checked, at day resolution."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npin_head:\n  reasoning:\n    model: ministral8\n"
          "    until: '2020-01-01'\n")
    _write_json(module.MODEL_REPAIR_STATE, {"pins": {}})
    holds = module.check_pins(time.time(), module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True


def test_pin_actually_lifted_by_model_repair_reads_as_stale_lifted(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npin_head:\n  reasoning:\n    model: ministral8\n"
          "    until: '2020-01-01'\n")
    _write_json(module.MODEL_REPAIR_STATE, {"pins": {
        "reasoning": {"model": "ministral8", "was": "nvidia_nim/x", "at": time.time() - 5 * DAY}}})

    def fake_runner(argv, env, timeout):
        _write_json(module.MODEL_REPAIR_STATE, {"pins": {}})
        _write(module.PROVIDERS_YAML, "enabled: {}\ntiers: {}\ndeny:\npin_head:\n")

        class Result:
            returncode = 0
            stdout = "reasoning is back on the planned model\n"
            stderr = ""
        return Result()

    notified = {}
    results = module.run(time.time(), module.DEFAULT_GRACE_H, True, notified,
                         lift_runner=fake_runner, notify_dry_run=True)
    pins = [h for h in results if h["kind"] == "pin"]
    assert pins[0]["status"] == "stale-lifted"


# ------------------------------------------------------------------------------------------------ cooldowns (read-only)

def test_cooldown_within_its_bound_is_fresh(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.COOLDOWNS_JSON, {"version": 1, "written": now, "ceiling": 900,
                                        "cooldowns": [{"id": "m1", "model_name": "m1", "since": now - 10,
                                                       "held": 60, "until": now + 50}]})
    holds = module.check_cooldowns(now, module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is False
    assert holds[0]["liftable"] is False


def test_cooldown_past_its_own_until_is_stale_report_only_never_liftable(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.COOLDOWNS_JSON, {"version": 1, "written": now - 3 * 3600, "ceiling": 900,
                                        "cooldowns": [{"id": "m1", "model_name": "m1",
                                                       "since": now - 10800, "held": 900,
                                                       "until": now - 9900}]})
    holds = module.check_cooldowns(now, module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False
    # even with --lift, a read-only hold must never gain a lift_tool
    assert holds[0]["lift_tool"] is None


# ------------------------------------------------------------------------------------------------ bridge (109, read-only)

def test_lane_wait_within_its_bound_is_fresh(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.BRIDGE_STATE, {"lane_wait": {"room-1": {"since": now - 60}}})
    holds = module.check_lane_wait(now)
    assert holds[0]["stale"] is False


def test_lane_wait_past_lane_wait_max_is_stale_report_only(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.BRIDGE_STATE, {"lane_wait": {
        "56a1145e-1e55-4487-b270-396050d79084": {"since": now - (module._config.LANE_WAIT_MAX + 5 * DAY)}}})
    holds = module.check_lane_wait(now)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False, "bridge.py is off limits - read-only by design"


def test_lane_wait_with_unreadable_since_is_skipped_not_crashed(stale_holds):
    module = stale_holds
    _write_json(module.BRIDGE_STATE, {"lane_wait": {"room-x": {"since": None}}})
    assert module.check_lane_wait(time.time()) == []


def test_refusal_guard_told_is_reported_no_clock_involved(stale_holds):
    module = stale_holds
    _write_json(module.BRIDGE_STATE, {"refusal_guard": {"room-1": {"switches": 2, "told": True}}})
    holds = module.check_refusal_guard()
    assert len(holds) == 1
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False


def test_refusal_guard_not_yet_told_is_not_reported(stale_holds):
    module = stale_holds
    _write_json(module.BRIDGE_STATE, {"refusal_guard": {"room-1": {"switches": 1, "told": False}}})
    assert module.check_refusal_guard() == []


def test_recovery_stage_at_its_limit_is_reported(stale_holds):
    module = stale_holds
    _write_json(module.BRIDGE_STATE, {"stage_by_conv": {"room-1": {"recovery": "2026-09-27T00:00:00|4"}}})
    holds = module.check_recovery_stage(recovery_limit=4)
    assert len(holds) == 1
    assert holds[0]["liftable"] is False


def test_recovery_stage_under_its_limit_is_not_reported(stale_holds):
    module = stale_holds
    _write_json(module.BRIDGE_STATE, {"stage_by_conv": {"room-1": {"recovery": "2026-09-27T00:00:00|1"}}})
    assert module.check_recovery_stage(recovery_limit=4) == []


# ------------------------------------------------------------------------------------------------ rig-autodispatch (109, read-only)

def test_project_backoff_within_its_ladder_is_fresh(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.AUTODISPATCH_STATE, {"project_backoff": {
        "components/x": {"level": 1, "at": now - 60, "minutes": 30}}})
    holds = module.check_project_backoff(now, module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is False


def test_project_backoff_past_its_own_bound_is_stale_report_only(stale_holds):
    module = stale_holds
    now = time.time()
    _write_json(module.AUTODISPATCH_STATE, {"project_backoff": {
        "components/JQueryFormStyler-Modern": {"level": 3, "at": now - 20 * 3600, "minutes": 240}}})
    holds = module.check_project_backoff(now, module.DEFAULT_GRACE_H)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False, ("rig-autodispatch is off limits - it lifts itself on the next "
                                           "successful dispatch, nothing external forces that")


def test_breaker_tripped_is_always_reported_never_liftable(stale_holds):
    module = stale_holds
    _write_json(module.AUTODISPATCH_STATE, {"breaker": {"tripped": True, "at": time.time() - 100,
                                                        "rooms": ["a", "b", "c"]}})
    holds = module.check_breaker()
    assert len(holds) == 1
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False, "never lifts automatically, by the tool's own design"


def test_breaker_not_tripped_is_not_reported(stale_holds):
    module = stale_holds
    _write_json(module.AUTODISPATCH_STATE, {"breaker": {}})
    assert module.check_breaker() == []


def test_dispatched_log_is_never_flagged_stale(stale_holds):
    """A rolling record, capped at 60, carries no expiry of its own - reported for visibility, never as
    a stale hold."""
    module = stale_holds
    _write_json(module.AUTODISPATCH_STATE, {"dispatched": [{"day": "2020-01-01", "at": 1, "project": "x",
                                                            "task": "y"}]})
    holds = module.check_dispatched()
    assert len(holds) == 1
    assert holds[0]["stale"] is False


# ------------------------------------------------------------------------------------------------ panel-side paused rooms

def test_paused_room_within_paused_hold_h_is_fresh(stale_holds):
    module = stale_holds
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 60))
    rooms = [{"cid": "room-1", "status": "paused", "updated": now_iso}]
    holds = module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=rooms)
    assert holds[0]["stale"] is False


def test_paused_room_past_paused_hold_h_is_stale_report_only(stale_holds):
    module = stale_holds
    stale_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 20 * 3600))
    rooms = [{"cid": "room-2", "status": "paused", "updated": stale_iso}]
    holds = module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=rooms)
    assert holds[0]["stale"] is True
    assert holds[0]["liftable"] is False, ("the release happens inside rig-autodispatch's own pass; "
                                           "review-server/rig-autodispatch are off limits to this task")


def test_paused_room_handed_over_is_never_stale_even_if_old(stale_holds):
    module = stale_holds
    stale_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 20 * 3600))
    rooms = [{"cid": "room-3", "status": "paused", "updated": stale_iso}]
    _write_json(os.path.join(module.GOAL_SNAP_DIR, "room-3.goal.json"), {"handed_over": True})
    holds = module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=rooms)
    assert holds[0]["stale"] is False


def test_non_paused_rooms_are_ignored(stale_holds):
    module = stale_holds
    rooms = [{"cid": "room-4", "status": "running", "updated": "2020-01-01T00:00:00"}]
    assert module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=rooms) == []


# ------------------------------------------------------------------------------------------------ notify dedup

def test_notify_fires_once_then_holds_for_24h(stale_holds):
    module = stale_holds
    hold = module.Hold("104", "paused", "openrouter", True, "stale")
    calls = []
    notified = {}
    fired_1 = module.notify_if_due(hold, "stale-reported", notified,
                                   runner=lambda argv: calls.append(argv))
    fired_2 = module.notify_if_due(hold, "stale-reported", notified,
                                   runner=lambda argv: calls.append(argv))
    assert fired_1 is True
    assert fired_2 is False
    assert len(calls) == 1
    assert calls[0][:4] == [module.RIG_NOTIFY_BIN, "--quiet", "--category", "infra"]


def test_notify_fires_again_after_the_repeat_window(stale_holds):
    module = stale_holds
    hold = module.Hold("104", "paused", "openrouter", True, "stale")
    notified = {"104/paused/openrouter": time.time() - 25 * 3600}
    calls = []
    fired = module.notify_if_due(hold, "stale-reported", notified, repeat_s=24 * 3600,
                                 runner=lambda argv: calls.append(argv))
    assert fired is True
    assert len(calls) == 1


# ------------------------------------------------------------------------------------------------ orchestration / main()

def test_run_read_only_by_default_never_invokes_a_lift_tool(stale_holds):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n"
          "    reason: spent\n")
    calls = []
    notified = {}
    results = module.run(time.time(), module.DEFAULT_GRACE_H, False, notified,
                         lift_runner=lambda *a, **k: calls.append(a), notify_dry_run=True)
    assert calls == [], "read-only mode must never run a lift tool"
    assert results[0]["status"] == "stale-reported"


def test_run_dedupes_one_tool_invocation_across_several_stale_entries_of_the_same_kind(stale_holds):
    """Two overdue `paused:` entries must still only run `model-daily-cap` once per pass."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n"
          "  openrouter:\n    retry_after: 2020-01-01\n    reason: spent\n"
          "  another-basket:\n    retry_after: 2020-01-01\n    reason: spent\n")
    calls = []

    def fake_runner(argv, env, timeout):
        calls.append(argv)

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""
        return Result()

    notified = {}
    module.run(time.time(), module.DEFAULT_GRACE_H, True, notified, lift_runner=fake_runner,
              notify_dry_run=True)
    assert len(calls) == 1, "one model-daily-cap run must cover every stale paused: entry this pass"


def test_main_smoke_read_only_exits_zero_when_nothing_is_stale(stale_holds, capsys):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  cline_pass:\n    retry_after: 2099-01-01\n"
          "    reason: not due\n")
    code = module.main([])
    out = capsys.readouterr().out
    assert code == 0
    assert "fresh" in out
    assert "hold(s) checked" in out


def test_main_exits_zero_after_reporting_a_stale_hold_and_nonzero_only_with_strict(stale_holds, capsys):
    """rig-host-2026-10-03: a report that was made is a success. A unit that exits 1 whenever a hold is
    stale keeps `systemctl --failed` permanently red, so a real failure cannot be told from it."""
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n"
          "    reason: spent\n")
    assert module.main([]) == 0
    assert "stale-reported" in capsys.readouterr().out
    assert module.main(["--strict"]) == 1


def test_main_json_mode_prints_one_parseable_object_per_hold(stale_holds, capsys):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  openrouter:\n    retry_after: 2020-01-01\n"
          "    reason: spent\n")
    module.main(["--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["kind"] == "paused"
    assert row["status"] == "stale-reported"


def test_main_quiet_mode_hides_fresh_rows(stale_holds, capsys):
    module = stale_holds
    _write(module.PROVIDERS_YAML,
          "enabled: {}\ntiers: {}\ndeny:\npaused:\n  cline_pass:\n    retry_after: 2099-01-01\n"
          "    reason: not due\n")
    module.main(["--quiet"])
    out = capsys.readouterr().out
    assert "fresh" not in out.split("hold(s) checked")[0]


def test_a_paused_room_the_rig_ended_is_overdue_only_when_the_sweep_has_not_deleted_it(stale_holds):
    """2026-11-19: 34 paused rooms the rig had ended (ladder split/park, told) were reported every hour for up to 8 days: they hold nothing and the stale-room
    sweep ends them once they stood still for `rooms.ended_grace_hours` (rule `ended`); the alarm is for a sweep that has not."""
    module = stale_holds
    ended = {"ceiling_cut": True, "ladder_state": {"rung": "split", "told": True}}
    for cid in ("room-8", "room-9"):
        _write_json(os.path.join(module.GOAL_SNAP_DIR, cid + ".goal.json"), ended)
    day = float(module._settings.get("rooms.ended_grace_hours"))
    young = [{"cid": "room-8", "status": "paused", "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 20 * 3600))}]
    old = [{"cid": "room-9", "status": "paused", "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - (day + 3) * 3600))}]
    assert module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=young)[0]["stale"] is False, "inside the sweep's own wait"
    assert module.check_paused_rooms(time.time(), module.DEFAULT_GRACE_H, rooms=old)[0]["stale"] is True, "past it: the sweep is not ending rooms"
