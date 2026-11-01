"""Part D of the gateway no-stall work (rig-model-2026-10-04-gateway-p3, rebuilt in `model-plan` per the independent
review): a deployment's timeout and place follow its own recent latency, never removing anything.

Pure rules (`latency_plan.py`) with a fake clock and fabricated spend-log rows, then the planner's three uses of
them: `--adapt` (`adapt_main`), the carry across a regenerated lane row (`snapshot`/`restore`) and the tie-break
`tail_of` / `fast_second`. No database, no host, no model is called.
"""
import importlib.util
import json
import os
import random

import pytest

import conftest

NOW = 1791100000.0
BASE = 120
MIN = 60.0


def _lp():
    path = os.path.join(conftest.REPO_ROOT, "core", "litellm", "latency_plan.py")
    spec = importlib.util.spec_from_file_location("t_latency_plan_%d" % next(conftest._counter), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _row(group, model, timeout=BASE, **adapt):
    row = {"model_name": group, "litellm_params": {"model": model, "timeout": timeout}}
    if adapt:
        row["model_info"] = {"adapt": dict(adapt)}
    return row


def _cfg(*rows):
    return {"model_list": list(rows)}


def _ok(seconds, count, end=NOW - 60, gap=10):
    return [(end - n * gap, float(seconds)) for n in range(count)]


def _stats(model, ok=(), timeouts=(), median=None, n24=0):
    return {model: {"ok": list(ok), "timeouts": list(timeouts), "median24": median, "n24": n24}}


M = "nvidia_nim/z-ai/glm-5.3"


# --- latency derivation -----------------------------------------------------------------------------------

def test_p90_is_read_from_the_windows_successes_and_only_with_five_samples_or_more():
    lp = _lp()
    assert lp.percentile([], 0.9) is None
    assert lp.percentile([10.0], 0.9) == 10.0
    assert lp.percentile(list(range(1, 11)), 0.9) == pytest.approx(9.1)       # percentile_cont, as PostgreSQL
    cfg = _cfg(_row("code-fb2", M))
    lp.adapt_cfg(cfg, _stats(M, ok=_ok(100, 4)), NOW)                          # four samples: no p90, no change
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == BASE
    lp.adapt_cfg(cfg, _stats(M, ok=_ok(100, 5)), NOW)                          # five: 2 x 100 = 200
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 200


def test_only_the_last_thirty_minutes_count():
    lp = _lp()
    old = [(NOW - lp.WINDOW - 5, 200.0)] * 20
    cfg = _cfg(_row("code-fb2", M))
    report = lp.adapt_cfg(cfg, _stats(M, ok=old), NOW)
    assert not report["changed"] and cfg["model_list"][0]["litellm_params"]["timeout"] == BASE


def test_a_p90_below_five_samples_keeps_the_previous_value():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M, timeout=200, base=BASE, at=NOW - 7200))
    lp.adapt_cfg(cfg, _stats(M, ok=_ok(5, 3)), NOW)                            # three fast calls: not evidence
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 200


# --- the timeout ------------------------------------------------------------------------------------------

def test_the_timeout_is_clamp_of_max_base_and_two_p90_between_base_and_ceiling():
    lp = _lp()
    assert lp.next_timeout(120, 120, 240, 20.0, 0, 0) == 120                   # fast: the base
    assert lp.next_timeout(120, 120, 240, 80.0, 0, 0) == 160                   # 2 x p90
    assert lp.next_timeout(120, 120, 240, 150.0, 0, 0) == 240                  # past the ceiling: the ceiling
    assert lp.next_timeout(120, 120, 240, None, 0, 0) == 120                   # no p90: untouched


def test_the_ceiling_is_never_above_the_chain_budget_or_the_clients_limit():
    lp = _lp()
    assert lp.ceiling_for("code-fb2") == min(lp.CHAIN_SECONDS, lp.CLIENT_SECONDS) == 240
    assert lp.ceiling_for("reasoning-fb1") == 240
    assert lp.ceiling_for("reasoning") == lp.ceiling_for("strong") == lp.HEAD_SHARE * lp.CHAIN_SECONDS / (1 + lp.TIMEOUT_RETRIES) == 120   # a head group: half the budget
    assert lp.ceiling_for("lead-fb1", 300) == 300
    assert lp.ceiling_for("lead", 900) == lp.CLIENT_SECONDS == 300             # the lead budget (900 s) is not the cap
    assert lp.ceiling_for("lead", 200) == 200                                  # a lane's own cap can be lower


def test_each_timeout_raises_the_row_by_a_quarter_up_to_the_ceiling():
    lp = _lp()
    assert lp.next_timeout(120, 120, 240, None, 1, 0) == 150
    assert lp.next_timeout(120, 120, 240, None, 2, 0) == pytest.approx(187.5)
    assert lp.next_timeout(120, 120, 240, None, 9, 0) == 240
    cfg = _cfg(_row("code-fb2", M))
    lp.adapt_cfg(cfg, _stats(M, timeouts=[NOW - 100]), NOW)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 150
    assert cfg["model_list"][0]["model_info"]["adapt"]["base"] == BASE


def test_a_timeout_is_counted_once_not_on_every_run():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M))
    stats = _stats(M, timeouts=[NOW - 100])
    lp.adapt_cfg(cfg, stats, NOW)
    lp.adapt_cfg(cfg, stats, NOW + 300)                                        # same timeout still in the window
    lp.adapt_cfg(cfg, stats, NOW + 600)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 150


def test_five_clean_successes_step_the_timeout_back_toward_base_and_never_under_it():
    lp = _lp()
    assert lp.next_timeout(150, 120, 240, None, 0, 4) == 150
    assert lp.next_timeout(150, 120, 240, None, 0, 5) == 120
    assert lp.next_timeout(240, 120, 240, None, 0, 5) == pytest.approx(192)
    assert lp.next_timeout(240, 120, 240, None, 0, 10) == pytest.approx(153.6)
    assert lp.next_timeout(150, 120, 240, None, 0, 500) == 120                 # never under the base
    assert lp.next_timeout(240, 120, 240, 60.0, 0, 500) == 120                 # 2 x p90 = base here
    assert lp.next_timeout(240, 120, 240, 90.0, 0, 500) == 180                 # ... and 2 x p90 is a floor
    cfg = _cfg(_row("code-fb2", M, timeout=150, base=BASE, at=NOW - 3000))
    lp.adapt_cfg(cfg, _stats(M, ok=_ok(5, 6, end=NOW - 10)), NOW)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 120            # snapped back to base


def test_a_change_under_a_quarter_is_not_written_and_a_bounce_around_the_threshold_does_not_flap():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M))
    report = lp.adapt_cfg(cfg, _stats(M, ok=_ok(66, 8)), NOW)                  # 2 x 66 = 132: +10%
    assert not report["changed"] and cfg["model_list"][0]["litellm_params"]["timeout"] == BASE
    assert lp.material(120, 150) and not lp.material(120, 149)
    cfg = _cfg(_row("code-fb2", M))
    seen = []
    for step, p90 in enumerate((75, 74, 76, 75, 73, 77)):                      # 2 x p90 = 146..154 around +25%
        lp.adapt_cfg(cfg, _stats(M, ok=_ok(p90, 8, end=NOW + step * 300 - 60)), NOW + step * 300)
        seen.append(cfg["model_list"][0]["litellm_params"]["timeout"])
    assert len(set(seen)) <= 2, seen                                                   # at most one jump, no flapping


def test_lead_rows_start_at_their_own_timeout_and_may_reach_the_clients_limit():
    lp = _lp()
    cfg = _cfg(_row("lead-fb1", M, timeout=300))
    lp.adapt_cfg(cfg, _stats(M, timeouts=[NOW - 5] * 3), NOW, tier_timeouts={"lead": 300})
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 300            # base already at the ceiling


def test_local_models_and_rows_without_a_timeout_are_not_touched():
    lp = _lp()
    cfg = _cfg(_row("agent", "ollama_chat/qwen3:4b", timeout=300),
               {"model_name": "x", "litellm_params": {"model": M}},
               _row("code-fb1", "ollama/other", timeout=300))
    lp.adapt_cfg(cfg, dict(_stats("ollama_chat/qwen3:4b", timeouts=[NOW - 5] * 4), **_stats(M, timeouts=[NOW - 5])), NOW)
    assert [r["litellm_params"].get("timeout") for r in cfg["model_list"]] == [300, None, 300]


# --- demotion and restore ---------------------------------------------------------------------------------

def test_a_deployment_slower_than_twice_its_own_median_or_that_timed_out_is_marked_slow_and_later_restored():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M), _row("review-fb2", M))
    ok = _ok(50, 12)                                                           # p90 50 s against a 20 s median
    report = lp.adapt_cfg(cfg, _stats(M, ok=ok, median=20.0, n24=100), NOW)
    assert report["flags"] == [(M, True)] and lp.flags(cfg) == {M: True}
    assert all(r["model_info"]["adapt"]["slow"] for r in cfg["model_list"]), "every row of the model carries it"
    # three hours later p90 is 25 s (1.25 x median) and nothing timed out: back in its quality position
    later = NOW + 3 * 3600                                                     # past the 2 h dwell
    report = lp.adapt_cfg(cfg, _stats(M, ok=_ok(25, 8, end=later - 60), median=20.0, n24=100), later)
    assert report["flags"] == [(M, False)] and lp.flags(cfg) == {}
    # and a timeout alone marks it, whatever its median says
    cfg = _cfg(_row("code-fb2", M))
    assert lp.adapt_cfg(cfg, _stats(M, timeouts=[NOW - 30, NOW - 90]), NOW)["flags"] == [(M, True)]


def test_the_mark_has_hysteresis_in_at_two_x_out_at_one_and_a_half_x_with_a_quiet_window():
    lp = _lp()
    verdict = lp.slow_verdict                                                  # (was, p90, samples, median, timeouts, age)
    assert verdict(False, 41.0, 12, 20.0, 0) is True                          # p90 over 2 x the median
    assert verdict(False, 39.0, 12, 20.0, 0) is False
    assert verdict(False, 41.0, 6, 20.0, 0) is False                          # five or six calls cannot mark anything
    assert verdict(False, 70.0, 12, 20.0, 0, usual=100.0) is False            # a heavy-tailed model behaving as usual
    assert verdict(False, 120.0, 12, 20.0, 0, usual=100.0) is True            # ... is slow only when worse than its tail
    assert verdict(True, 29.0, 6, 20.0, 0) is False                           # under 1.5 x and quiet: restored
    assert verdict(True, 31.0, 12, 20.0, 0) is True                           # between the two: stays marked
    assert verdict(True, 25.0, 12, 20.0, 1) is True                           # calm, but a timeout in the quiet window
    assert verdict(False, 9.0, 12, 2.0, 0) is False                           # under SLOW_FLOOR is never slow
    assert verdict(False, None, 0, None, 1) is False                          # one timeout in 90 minutes is noise
    assert verdict(False, None, 0, None, 2) is True                           # two are not
    assert verdict(True, None, 0, 20.0, 0, age=3600) is True, "no calls at all is not evidence of recovery"
    assert verdict(True, None, 0, 20.0, 0, age=lp.SLOW_MAX_AGE) is False, "but a mark is not kept for ever"
    flips = [verdict(state, p90, 12, 20.0, 0) for state, p90 in ((False, 39), (False, 41), (True, 39), (True, 35),
                                                                  (True, 41), (True, 31), (True, 29))]
    assert flips == [False, True, True, True, True, True, False], "a bounce around the threshold does not flap"


def test_at_most_one_latency_driven_reorder_per_thirty_minutes():
    lp = _lp()
    other = "nvidia_nim/moonshotai/kimi-k3"
    cfg = _cfg(_row("code-fb2", M), _row("code-fb3", other))
    m_bad = _stats(M, timeouts=[NOW - 30, NOW - 90])                          # still inside the 90 minute window later
    first = lp.adapt_cfg(cfg, m_bad, NOW)
    assert first["flags"] == [(M, True)]
    second = lp.adapt_cfg(cfg, dict(m_bad, **_stats(other, timeouts=[NOW + 200, NOW + 250])), NOW + 300)
    assert second["flags"] == [] and second["held"] == [other], "the second flip waits for the gap"
    third = lp.adapt_cfg(cfg, dict(m_bad, **_stats(other, timeouts=[NOW + 1750, NOW + 1800])), NOW + 1810)
    assert third["flags"] == [(other, True)], "M still has timeouts inside the quiet window: it stays marked"
    assert lp.last_reorder(cfg) == NOW + 1810


def test_every_flip_of_one_run_is_one_batch():
    lp = _lp()
    other = "nvidia_nim/moonshotai/kimi-k3"
    cfg = _cfg(_row("code-fb2", M), _row("code-fb3", other))
    stats = dict(_stats(M, timeouts=[NOW - 30, NOW - 60]), **_stats(other, timeouts=[NOW - 30, NOW - 60]))
    assert sorted(lp.adapt_cfg(cfg, stats, NOW)["flags"]) == sorted([(M, True), (other, True)])


def test_a_mark_does_not_flip_back_within_the_dwell_and_an_unmarked_deployment_with_no_evidence_stays_unmarked():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M))
    assert lp.adapt_cfg(cfg, _stats(M, ok=_ok(50, 12), median=20.0, n24=100), NOW)["flags"] == [(M, True)]
    calm = _stats(M, ok=_ok(22, 12, end=NOW + 3600 - 60), median=20.0, n24=100)
    held = lp.adapt_cfg(cfg, calm, NOW + 3600)
    assert held["flags"] == [] and held["held"] == [M] and lp.flags(cfg) == {M: True}, "an hour is inside the dwell"
    assert lp.adapt_cfg(cfg, _stats(M), NOW + 3600 + 600)["flags"] == [], "no calls at all is no evidence of recovery"
    assert lp.adapt_cfg(cfg, _stats(M, ok=_ok(22, 12, end=NOW + 7500 - 60), median=20.0, n24=100),
                        NOW + 7500)["flags"] == [(M, False)]
    quiet = _cfg(_row("code-fb2", M))
    assert lp.adapt_cfg(quiet, _stats(M), NOW)["flags"] == [] and lp.flags(quiet) == {}


def test_no_input_ever_removes_a_row_or_shortens_a_list_or_zeroes_a_timeout():
    """The last live link is never removed: a property loop over random evidence."""
    lp = _lp()
    rng = random.Random(10042026)
    models = [M, "nvidia_nim/moonshotai/kimi-k3", "mistral/mistral-code-latest"]
    for trial in range(60):
        cfg = _cfg(_row("reasoning", models[0]), _row("reasoning-fb1", models[1]), _row("reasoning-fb2", models[2]),
                   _row("lead", models[0], timeout=300))
        cfg["router_settings"] = {"fallbacks": [{"reasoning": ["reasoning-fb1", "reasoning-fb2"]}]}      # a head with fallbacks: the head cap applies
        names = [(r["model_name"], r["litellm_params"]["model"]) for r in cfg["model_list"]]
        now = NOW
        for step in range(30):
            now += rng.choice((60, 300, 900, 1800, 3600))
            stats, expected = {}, {}
            for model in models:
                seconds, count = rng.choice((1, 20, 90, 400)), rng.randint(0, 12)
                ok = _ok(seconds, count, end=now - 30)
                stats.update(_stats(model, ok=ok, timeouts=[now - rng.randint(0, 2000) for _ in range(rng.randint(0, 3))],
                                    median=rng.choice((None, 5.0, 25.0)), n24=rng.choice((0, 50))))
                stats[model]["lanes"] = {}
                for lane in ("reasoning", "lead"):
                    n24, p90_24 = rng.choice((0, 49, 50, 400)), rng.choice((None, 5.0, 40.0))
                    stats[model]["lanes"][lane] = {"ok": ok, "n24": n24, "p90_24": p90_24}
                    known = [v for v in (float(seconds) if count >= lp.MIN_SAMPLES else None, p90_24) if v is not None]
                    # the rule written out again, by hand: 50 samples, a p90 known, three times it, never under a minute; never in `lead`
                    expected[(model, lane)] = (int(round(max(60.0, 3.0 * max(known)))) if n24 >= 50 and known and lane != "lead" else None)
            lp.adapt_cfg(cfg, stats, now, tier_timeouts={"lead": 300})
            assert [(r["model_name"], r["litellm_params"]["model"]) for r in cfg["model_list"]] == names
            for r in cfg["model_list"]:
                state = r.get("model_info", {}).get("adapt", {})
                base = state.get("base", BASE if r["model_name"] != "lead" else 300)
                timeout = r["litellm_params"]["timeout"]
                want = expected[(r["litellm_params"]["model"], "lead" if r["model_name"] == "lead" else "reasoning")]
                assert state.get("hang") == want                                       # stored on every pass, dropped when there is none
                low = base if want is None else min(base, want)
                assert isinstance(timeout, int) and timeout >= low >= 1 and base >= 1
                assert timeout <= max(base, lp.ceiling_for(r["model_name"], 300))
                if r["model_name"] == "lead":
                    assert timeout >= base                                             # a lead row is never taken under its base


# --- the row is the state ---------------------------------------------------------------------------------

def test_a_regenerated_lane_row_carries_the_timeout_and_the_mark_of_its_previous_version():
    lp = _lp()
    cfg = _cfg(_row("code-fb2", M, timeout=180, base=BASE, at=NOW, slow=True, flag_at=NOW, p90=70.0),
               _row("code", "mistral/x", timeout=120))
    before = lp.snapshot(cfg)
    fresh = _cfg(_row("code-fb2", M, timeout=120), _row("code-fb3", "other/y", timeout=120), _row("code", "mistral/x"))
    assert lp.restore(fresh, before) == 1
    row = fresh["model_list"][0]
    assert row["litellm_params"]["timeout"] == 180 and row["model_info"]["adapt"]["slow"] is True
    assert fresh["model_list"][1].get("model_info") is None, "a new row starts at its base"
    assert lp.flags(fresh) == {M: True}
    # a changed base (the policy moved it) is the new floor of the carried value
    moved = _cfg(_row("code-fb2", M, timeout=200))
    lp.restore(moved, before)
    assert moved["model_list"][0]["litellm_params"]["timeout"] == 200 and moved["model_list"][0]["model_info"]["adapt"]["base"] == 200


def test_there_is_no_state_file_and_nothing_else_is_written(tmp_path):
    lp = _lp()
    before = set(os.listdir(str(tmp_path)))
    cfg = _cfg(_row("code-fb2", M))
    lp.adapt_cfg(cfg, _stats(M, timeouts=[NOW - 5]), NOW)
    assert set(os.listdir(str(tmp_path))) == before
    assert set(cfg["model_list"][0]["model_info"]["adapt"]) <= {"base", "at", "p90", "slow", "flag_at"}


# --- the spend log ----------------------------------------------------------------------------------------

def test_the_spend_log_rows_become_stats_and_a_failed_read_raises():
    lp = _lp()
    stats = lp.build_stats([[M, NOW - 10, 12.5], [M, NOW - 20, None], ["m/other", NOW - 5, 3.0]], {M: [150, 11.0, 90.0]})
    assert stats[M]["ok"] == [(NOW - 10, 12.5)] and stats[M]["timeouts"] == [NOW - 20]
    assert stats[M]["median24"] == 11.0 and stats[M]["n24"] == 150 and stats["m/other"]["n24"] == 0
    assert stats[M]["p90_24"] == 90.0 and "p90_24" not in stats["m/other"]
    calls = []

    def run(url, sql):
        calls.append(sql)
        if "-- per-lane" in sql:
            return {M: {"strong": [60, 8.0]}}
        return [[M, NOW - 10, 12.5, "strong"]] if "json_agg" in sql else {M: [150, 11.0]}

    got = lp.load_stats(url="postgresql://x", run=run)
    assert got[M]["ok"] and len(calls) == 3
    assert got[M]["lanes"]["strong"]["n24"] == 60 and got[M]["lanes"]["strong"]["ok"] == [(NOW - 10, 12.5)]
    assert all(word in calls[0] for word in ("LiteLLM_SpendLogs", "status = 'success'", "Timeout")), calls[0]
    assert "insert" not in " ".join(calls).lower() and "update" not in " ".join(calls).lower()
    lp.ENV_FILE = "/nonexistent/.env"
    with pytest.raises(RuntimeError):
        lp.load_stats(url=None, run=run)


# --- model-plan: --adapt, the tie-break, the callback --------------------------------------------------

def _plan(tmp_path):
    return conftest.load_model_plan(tmp_path)


def _write_cfg(module, cfg):
    import yaml
    with open(module.gateway_store.CONFIG, "w", encoding="utf-8") as handle:
        yaml.safe_dump(cfg, handle, sort_keys=False)


def _read_cfg(module):
    import yaml
    with open(module.gateway_store.CONFIG, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def _adapt_env(module, tmp_path, monkeypatch, stats, now=NOW):
    monkeypatch.setattr(module.gateway_store, "PLAN_LOCK", str(tmp_path / "plan.lock"))
    monkeypatch.setattr(module.gateway_store, "POLICY", str(tmp_path / "providers.yaml"))
    with open(module.gateway_store.POLICY, "w", encoding="utf-8") as handle:
        handle.write("tiers: {}\n")
    lp = module.load_module("latency_plan", module.installed("latency_plan.py"))
    monkeypatch.setattr(lp, "load_stats", lambda url=None, now=None, run=None, window=0: stats)
    conftest.fake_modules(monkeypatch, module, {"latency_plan": lp})
    return lp


def test_adapt_writes_a_materially_moved_timeout_and_asks_for_no_replan(tmp_path, monkeypatch, capsys):
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    _adapt_env(module, tmp_path, monkeypatch, _stats(M, ok=_ok(80, 8)))
    assert module.adapt_main(now=NOW) == 0
    assert _read_cfg(module)["model_list"][0]["litellm_params"]["timeout"] == 160
    assert "timeout 120 -> 160 s" in capsys.readouterr().out


def test_adapt_asks_quota_replan_for_the_planner_when_a_mark_moves(tmp_path, monkeypatch, capsys):
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    lp = _adapt_env(module, tmp_path, monkeypatch, _stats(M, timeouts=[NOW - 30, NOW - 90]))
    assert module.adapt_main(now=NOW) == lp.ADAPT_REPLAN == 10
    assert lp.flags(_read_cfg(module)) == {M: True}
    # only the lanes holding the moved row are re-planned (quota-replan reads this line)
    assert "adapt: re-plan lanes code\n" in capsys.readouterr().out


def test_adapt_writes_nothing_when_nothing_moved_and_nothing_when_the_log_cannot_be_read(tmp_path, monkeypatch, capsys):
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    lp = _adapt_env(module, tmp_path, monkeypatch, _stats(M, ok=_ok(30, 8)))
    stamp = os.stat(module.gateway_store.CONFIG).st_mtime_ns
    assert module.adapt_main(now=NOW) == 0 and os.stat(module.gateway_store.CONFIG).st_mtime_ns == stamp

    def broken(url=None, now=None, run=None, window=0):
        raise RuntimeError("psql failed (exit 2)")

    monkeypatch.setattr(lp, "load_stats", broken)
    assert module.adapt_main(now=NOW) == 0 and os.stat(module.gateway_store.CONFIG).st_mtime_ns == stamp
    assert "left as it is" in capsys.readouterr().out


def test_adapt_makes_no_model_call_and_reads_only_the_spend_log(tmp_path, monkeypatch):
    import socket
    import subprocess
    module = _plan(tmp_path)
    _write_cfg(module, _cfg(_row("code-fb2", M)))
    _adapt_env(module, tmp_path, monkeypatch, _stats(M, ok=_ok(80, 8)))

    def refuse(*args, **kwargs):
        raise AssertionError("--adapt may not open a connection or run a program: %r" % (args,))

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    assert module.adapt_main(now=NOW) == 0


def _item(provider, id_):
    return {"provider": provider, "id": id_, "quality": 60, "context": 200000, "latency": 900, "capacity": 5000,
            "free": True, "tool_call": True, "bench": None, "checked": None, "price_in": 0.0, "price_out": 0.0,
            "categories": {"agentic": 70.0}}


def test_a_marked_deployment_is_slow_for_the_planner_and_a_faster_equal_takes_its_place_nothing_is_dropped(tmp_path):
    module = _plan(tmp_path)
    pol = {"require_tool_calls": ["code"], "tiers": {}}
    head, slow, fast, last = (_item("nim", "nvidia/a"), _item("nim", "z-ai/glm-5.3"), _item("mistral", "m/fast"),
                              _item("groq", "g/last"))
    # the faster equal is timed and rated for the lane: an untimed or unrated route does not take the standby (core `fast_second`)
    fast["categories"]["coding"] = 70.0
    (tmp_path / "not-etc-litellm" / "reliability.json").write_text(json.dumps({"_latency": {"deployments": {
        module.provider_map.route_prefix("mistral") + "m/fast": {"n": 50, "p50": 1.0, "p95": 3.0}}}}))
    assert module.tail_of(slow, "code", pol) == 0
    module.ADAPT_SLOW[M] = True
    assert module.tail_of(slow, "code", pol) == 1 and module.tail_of(fast, "code", pol) == 0
    chain = [head, slow, fast, last]
    again = module.fast_second("code", chain, pol)
    assert [m["id"] for m in again] == ["nvidia/a", "m/fast", "z-ai/glm-5.3", "g/last"], "demoted, not dropped"
    assert sorted(m["id"] for m in again) == sorted(m["id"] for m in chain)
    module.ADAPT_SLOW.clear()                                                  # recovered: its quality position
    assert module.fast_second("code", chain, pol) is chain
    only = [slow]
    module.ADAPT_SLOW[M] = True
    assert module.fast_second("code", only, pol) is only, "a lane's last link is never removed"


def test_lane_wait_takes_the_place_of_rpm_gate_in_the_callbacks_and_never_both(tmp_path, monkeypatch):
    module = _plan(tmp_path)
    present = tmp_path / "lane_wait.py"
    present.write_text("handler = None\n")
    monkeypatch.setattr(module, "LANE_WAIT_MODULE", str(present))
    cfg = {"litellm_settings": {"callbacks": ["strip_thinking.handler", "rpm_gate.handler", "chain_deadline.handler"]}}
    row = next(r for r in module.callback_rows() if r[0] == module.LANE_WAIT_MODULE)
    _file, handler, options, _sentence = row
    assert (handler, options) == ("lane_wait.handler", {"replace": "rpm_gate.handler"}), "the planner's table says it takes rpm_gate's place"
    hooked = lambda cfg: module.ensure_callback(cfg, module.LANE_WAIT_MODULE, handler, **options)    # noqa: E731
    assert hooked(cfg) is True
    assert cfg["litellm_settings"]["callbacks"] == ["strip_thinking.handler", "lane_wait.handler", "chain_deadline.handler"]
    assert hooked(cfg) is False, "already there: nothing changes"
    fresh = {"litellm_settings": {"callbacks": ["strip_thinking.handler"]}}
    assert hooked(fresh) is True and fresh["litellm_settings"]["callbacks"][-1] == "lane_wait.handler"
    both = {"litellm_settings": {"callbacks": ["lane_wait.handler", "rpm_gate.handler"]}}
    hooked(both)
    assert both["litellm_settings"]["callbacks"] == ["lane_wait.handler"]
    monkeypatch.setattr(module, "LANE_WAIT_MODULE", str(tmp_path / "missing.py"))
    assert hooked({"litellm_settings": {"callbacks": ["rpm_gate.handler"]}}) is False, "no module: untouched"


def test_the_callback_count_does_not_grow():
    path = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "config.yaml")
    import yaml
    with open(path, encoding="utf-8") as handle:
        callbacks = yaml.safe_load(handle)["litellm_settings"]["callbacks"]
    assert "lane_wait.handler" in callbacks and "rpm_gate.handler" not in callbacks
    assert not os.path.exists(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "rpm_gate.py"))


# --- the hang timeout: a fast link that hangs does not hold the chain for its configured timeout -------------

def _lane(ok=(), n24=0, p90_24=None):
    return {"ok": list(ok), "n24": n24, "p90_24": p90_24}


def _with_lanes(model, lanes, **kw):
    stats = _stats(model, **kw)
    stats[model]["lanes"] = lanes
    return stats


def test_the_hang_timeout_is_three_p90_with_a_floor_and_needs_a_day_of_samples():
    lp = _lp()
    assert lp.hang_timeout(8.0, 7.0, 500) == 60                                # floor: 3 x 8 = 24
    assert lp.hang_timeout(8.0, 30.0, 500) == 90                               # the larger of window and 24 h p90
    assert lp.hang_timeout(40.0, 7.0, 500) == 120
    assert lp.hang_timeout(None, 30.0, 500) == 90                              # no window samples: the 24 h value
    assert lp.hang_timeout(None, None, 500) is None                            # nothing measured
    assert lp.hang_timeout(8.0, 8.0, lp.HANG_MIN_SAMPLES - 1) is None          # few samples: today's behaviour


def test_a_hang_timeout_takes_a_row_under_its_base_and_never_over_it_for_the_way_up():
    lp = _lp()
    assert lp.next_timeout(120, 120, 240, 8.0, 0, 0, hang=60) == 60            # a fast link: cut at the hang timeout
    assert lp.next_timeout(120, 120, 240, 8.0, 0, 0, hang=None) == 120         # no hang timeout: today
    assert lp.next_timeout(120, 120, 240, 8.0, 0, 0, hang=200) == 120          # above base: nothing changes
    assert lp.next_timeout(240, 120, 240, 8.0, 0, 0, hang=200) == 200          # ... but a grown row is held at it
    assert lp.next_timeout(60, 120, 240, 8.0, 3, 0, hang=60) == 60             # timeouts do not grow it past the hang timeout
    assert lp.next_timeout(60, 120, 240, 8.0, 0, 500, hang=60) == 60           # decay stops at the hang timeout, not at base


def test_the_hang_timeout_is_per_lane_of_a_deployment_not_one_per_deployment():
    """One deployment, fast in `strong` (p90 3 s) and slow in `reasoning` (p90 40 s): each row follows its own lane."""
    lp = _lp()
    fast, slow = _ok(3, 4), _ok(40, 8)
    cfg = _cfg(_row("strong-fb1", M), _row("reasoning", M))
    stats = _with_lanes(M, {"strong": _lane(fast, 500, 3.5), "reasoning": _lane(slow, 100, 38.0)},
                        ok=fast + slow, median=40.0, n24=600)
    lp.adapt_cfg(cfg, stats, NOW)
    by = {r["model_name"]: r for r in cfg["model_list"]}
    # strong: 4 window samples are too few for a p90, the 24 h one is 3.5 -> max(60, 3 x 3.5 = 10.5) = 60
    assert by["strong-fb1"]["litellm_params"]["timeout"] == 60 and by["strong-fb1"]["model_info"]["adapt"]["hang"] == 60
    # reasoning: p90 of 8 samples of 40 s = 40, the 24 h one 38 -> max(60, 3 x 40) = 120 = base: not lowered
    assert by["reasoning"]["litellm_params"]["timeout"] == 120 and by["reasoning"]["model_info"]["adapt"]["hang"] == 120


def test_a_lane_with_fewer_than_fifty_samples_has_no_hang_timeout_whatever_the_deployment_does_elsewhere():
    lp = _lp()
    cfg = _cfg(_row("strong-fb1", M), _row("code-fb2", M), _row("review-fb1", M))
    fast = _ok(3, 8)
    stats = _with_lanes(M, {"strong": _lane(fast, 600, 3.0), "code": _lane(fast, lp.HANG_MIN_SAMPLES - 1, 3.0)},
                        ok=fast, median=3.0, n24=800)                          # `review`: not in the log at all
    lp.adapt_cfg(cfg, stats, NOW)
    by = {r["model_name"]: r for r in cfg["model_list"]}
    assert by["strong-fb1"]["litellm_params"]["timeout"] == 60
    for name in ("code-fb2", "review-fb1"):
        assert by[name]["litellm_params"]["timeout"] == BASE and "hang" not in by[name].get("model_info", {}).get("adapt", {})


def test_a_lead_row_is_never_taken_under_its_base_and_the_reason_is_its_ceiling_not_its_name():
    lp = _lp()
    assert lp.ceiling_for("lead-fb5", 300) > lp.CHAIN_SECONDS >= lp.ceiling_for("strong-fb1", 300)
    fast = _ok(8, 8)
    lanes = {"lead": _lane(fast, 900, 9.0), "strong": _lane(fast, 900, 9.0)}
    cfg = _cfg(_row("lead-fb5", M, timeout=300), _row("strong-fb1", M))
    lp.adapt_cfg(cfg, _with_lanes(M, lanes, ok=fast, median=3.0, n24=900), NOW, tier_timeouts={"lead": 300})
    by = {r["model_name"]: r for r in cfg["model_list"]}
    assert by["lead-fb5"]["litellm_params"]["timeout"] == 300 and "hang" not in by["lead-fb5"].get("model_info", {}).get("adapt", {})
    assert by["strong-fb1"]["litellm_params"]["timeout"] == 60                 # the same samples cut a row of a lane with the chain budget


def test_adapt_cuts_a_fast_link_and_leaves_a_slow_one_and_a_thin_history_alone():
    lp = _lp()
    fast, slow = "p/fast", "p/slow"
    cfg = _cfg(_row("strong-fb1", fast), _row("strong-fb2", slow), _row("strong-fb3", "p/thin"))
    stats = {}
    stats.update(_with_lanes(fast, {"strong": _lane(_ok(8, 8), 600, 9.0)}, ok=_ok(8, 8), median=3.0, n24=600))
    stats.update(_with_lanes(slow, {"strong": _lane(_ok(90, 8), 600, 100.0)}, ok=_ok(90, 8), median=60.0, n24=600))
    stats.update(_with_lanes("p/thin", {"strong": _lane(_ok(8, 8), 10, 9.0)}, ok=_ok(8, 8), median=3.0, n24=10))
    lp.adapt_cfg(cfg, stats, NOW)
    by = {r["model_name"]: r for r in cfg["model_list"]}
    assert by["strong-fb1"]["litellm_params"]["timeout"] == 60 and by["strong-fb1"]["model_info"]["adapt"]["hang"] == 60
    assert by["strong-fb2"]["litellm_params"]["timeout"] == 180                # 2 x 90, over base: the old rule
    assert by["strong-fb2"]["model_info"]["adapt"]["hang"] == 300              # max(60, 3 x 100)
    assert by["strong-fb3"]["litellm_params"]["timeout"] == BASE               # 10 successes in 24 h: unchanged


def test_hangs_on_a_cut_row_do_not_grow_it_back_and_the_carried_value_survives_a_regenerate():
    lp = _lp()
    cfg = _cfg(_row("strong-fb1", M))
    stats = _with_lanes(M, {"strong": _lane(_ok(8, 8), 600, 9.0)}, ok=_ok(8, 8), median=3.0, n24=600)
    lp.adapt_cfg(cfg, stats, NOW)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 60
    stats[M]["timeouts"] = [NOW + 200, NOW + 210]
    lp.adapt_cfg(cfg, stats, NOW + 300)
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == 60             # two hangs: still the hang timeout
    before = lp.snapshot(cfg)
    fresh = _cfg(_row("strong-fb1", M, timeout=120))
    lp.restore(fresh, before)
    assert fresh["model_list"][0]["litellm_params"]["timeout"] == 60


def test_the_hang_value_is_refreshed_on_every_pass_without_that_alone_causing_a_write():
    lp = _lp()
    cfg = _cfg(_row("strong-fb1", M, base=BASE, at=NOW - 5000, slow=False, hang=60))
    quiet = _with_lanes(M, {"strong": _lane(_ok(40, 8), 600, 60.0)}, ok=_ok(40, 8), median=40.0, n24=600)
    report = lp.adapt_cfg(cfg, quiet, NOW)
    adapt = cfg["model_list"][0]["model_info"]["adapt"]
    assert adapt["hang"] == 180                                                # max(60, 3 x 60): refreshed from 60
    assert cfg["model_list"][0]["litellm_params"]["timeout"] == BASE and report["changed"] is False
    lp.adapt_cfg(cfg, _with_lanes(M, {"strong": _lane((), 3)}, ok=(), median=40.0, n24=600), NOW + 10)
    assert "hang" not in cfg["model_list"][0]["model_info"]["adapt"]           # the lane thinned out: no hang timeout


def test_the_spend_log_is_read_per_lane_with_the_link_suffix_stripped():
    lp = _lp()
    assert "model_group" in lp.RECENT_SQL and "-fb[0-9]+$" in lp.RECENT_SQL and "-fb[0-9]+$" in lp.LANE_SQL
    stats = lp.build_stats([[M, NOW - 10, 8.0, "strong"], [M, NOW - 20, 9.0, "strong"], [M, NOW - 30, 4.0, "code"],
                            [M, NOW - 40, None, "strong"], [M, NOW - 50, 7.0]],
                           {M: [900, 5.0, 20.0]}, {M: {"strong": [700, 21.0], "code": [200, 6.0]}})
    assert [d for _t, d in stats[M]["lanes"]["strong"]["ok"]] == [8.0, 9.0]
    assert stats[M]["lanes"]["strong"]["n24"] == 700 and stats[M]["lanes"]["strong"]["p90_24"] == 21.0
    assert stats[M]["lanes"]["code"]["n24"] == 200 and len(stats[M]["ok"]) == 4 and len(stats[M]["timeouts"]) == 1


def test_the_stats_queries_use_the_links_own_seconds_and_fall_back_to_the_requests():
    lp = _lp()
    for sql in (lp.RECENT_SQL, lp.MEDIAN_SQL, lp.LANE_SQL):
        assert "rig_link_start" in sql and "<link>" not in sql
        assert 'extract(epoch from ("endTime" - "startTime"))' in sql          # the fallback for a row with no stamp
    assert lp.LINK_SECONDS.startswith("least(")                                # never longer than the request itself


def test_a_head_row_does_not_grow_past_half_the_chain_budget_however_slow_it_is():
    lp = _lp()
    head = lp.ceiling_for("strong")
    assert lp.next_timeout(120, 120, head, 350.0, 3, 0) == 120                 # p90 350 s and three timeouts: held at the head cap
    assert lp.next_timeout(120, 120, lp.ceiling_for("strong-fb1"), 350.0, 3, 0) == 240   # a later link may still use the budget
