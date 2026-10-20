"""The review's changes to the gateway writers and the latency/ordering code (p1-gw-merged): a removal that goes live when its
replacement reuses the name, one lock round both publish paths, a duplicate-key merge refused, a spent allowance read only when it
is the one thing wrong, the head cap only for a group with fallbacks, a slow live head never held back at the head, and the three
copies of the chain budget agreeing."""
import importlib.util
import json
import os
import re
import sys
import threading
import time

import yaml

import conftest
from test_model_plan_quality_first import LANE, REASONING, _pol, _row                       # noqa: F401
from test_the_running_proxy_never_reconciles_a_write_that_needs_a_restart import (Proxy, START, _install, _lane,  # noqa: F401
                                                                                    _row as _cfg_row, _running)

LITELLM = conftest.GATEWAY_DIR
sys.path.insert(0, LITELLM)
import gateway_store                                                     # noqa: E402
import plan_gate                                                         # noqa: E402


# --- A1, A3 --------------------------------------------------------------------------------------------------
def test_a_removed_member_stops_serving_when_its_replacement_reuses_the_name(tmp_path):
    path = _install(tmp_path, _lane(START))
    proxy = Proxy(_running(path))
    before = gateway_store.load_config(path)
    members = [_cfg_row("code", "p/b"), _cfg_row("code", "p/e"), _cfg_row("code", "p/d")]      # c out, e in
    names = gateway_store.link_names(before, "code", members)
    assert names == ["code-fb1", "code-fb2", "code-fb3"], "the newcomer takes the slot c just freed"
    gateway_store.write_config(_lane(["p/a", "p/b", "p/e", "p/d"], names), "model-plan", path=path, preserve_order=False)
    live = _running(path)
    served = sorted(row["litellm_params"]["model"] for row in live["model_list"])
    assert served == ["p/a", "p/b", "p/d"], "c is gone at once; e waits for its restart"
    proxy.reconcile(live)
    assert proxy.unserved() == [] and proxy.chain("code") == ["code-fb1", "code-fb3"]


def test_a_lane_head_whose_row_changed_keeps_its_old_row_until_the_restart(tmp_path):
    path = _install(tmp_path, _lane(START))
    gateway_store.write_config(_lane(["p/x", "p/b", "p/c", "p/d"]), "model-plan", path=path, preserve_order=False)
    assert [r["litellm_params"]["model"] for r in _running(path)["model_list"] if r["model_name"] == "code"] == ["p/a"]


def test_an_alias_onto_a_group_that_is_not_served_is_not_copied(tmp_path):
    path = _install(tmp_path, _lane(START))
    cfg = _lane(["p/a", "p/b", "p/c", "p/d", "p/e"], ["code-fb1", "code-fb2", "code-fb3", "code-fb4"])    # an addition: waits
    cfg["router_settings"]["model_group_alias"] = {"old-name": "code", "new-name": "code-fb4"}
    gateway_store.write_config(cfg, "model-plan", path=path, preserve_order=False)
    assert _running(path)["router_settings"]["model_group_alias"] == {"old-name": "code"}


# --- A2 ------------------------------------------------------------------------------------------------------
def test_the_non_force_publish_waits_for_the_restarts_copy_and_then_reads_it(tmp_path):
    path = _install(tmp_path, _lane(START))
    new = _lane(["p/a", "p/b", "p/c", "p/d", "p/e"], ["code-fb1", "code-fb2", "code-fb3", "code-fb4"])
    gateway_store.write_config(new, "model-plan", path=path, preserve_order=False)       # an addition: the copy is partial
    running = gateway_store.running_path(path)
    assert _running(path) != gateway_store.load_config(path)
    done = threading.Event()
    with gateway_store._publish_lock(running):                           # the restart's ExecStartPre is mid-copy
        worker = threading.Thread(target=lambda: (gateway_store.publish(path), done.set()))
        worker.start()
        assert not done.wait(0.5), "the non-force publish must not run while the full copy is being made"
        gateway_store._fs.atomic_write(running, open(path, encoding="utf-8").read())
    worker.join(10)
    assert done.is_set()
    assert _running(path) == gateway_store.load_config(path), "the proxy starts on the whole file, not a partial one"


# --- A4 ------------------------------------------------------------------------------------------------------
def test_two_insertions_of_one_key_at_one_line_are_refused_not_merged_into_a_duplicate():
    base = "deny:\n  a: x\ntiers: 1\n"
    mine = "deny:\n  b: one\n  a: x\ntiers: 1\n"
    theirs = "deny:\n  b: two\n  a: x\ntiers: 1\n"
    assert gateway_store.merge_text(base, mine, theirs) is None
    other = "deny:\n  c: two\n  a: x\ntiers: 1\n"
    merged = gateway_store.merge_text(base, mine, other)
    assert yaml.safe_load(merged)["deny"] == {"b": "one", "c": "two", "a": "x"}, "different keys still merge"


# --- A6 ------------------------------------------------------------------------------------------------------
def test_a_spent_allowance_is_not_dead_only_when_it_is_the_one_thing_wrong(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    daily_reason = "daily limit (2026-10-13), spent 20 of 20"
    row = _row("nim", "daily", agentic=72.0)
    only = {"daily": {"kind": "temporal", "reason": daily_reason}}
    assert module.member_dead(row, LANE, REASONING, _pol(deny=only)) == ""
    # a second deny that also names it, behind the daily one: the first reason is not the whole story
    both = {"daily": {"kind": "temporal", "reason": daily_reason}, "dail": {"kind": "capability", "reason": "answered wrongly"}}
    assert module.member_dead(row, LANE, REASONING, _pol(deny=both)), "a spent allowance does not hide a refusal behind it"
    spent = _row("nim", "spent", agentic=72.0, _spent=time.time() + 3600)
    assert module.member_dead(spent, LANE, dict(REASONING, exclude_providers=["nim"]), _pol()), "a lane that excludes the provider"
    assert module.member_dead(spent, LANE, dict(REASONING, request_tokens=900000), _pol()), "context under the floor"


# --- B2, B4 --------------------------------------------------------------------------------------------------
def _lp():
    path = os.path.join(LITELLM, "latency_plan.py")
    spec = importlib.util.spec_from_file_location("t_gw_latency_plan_%d" % next(conftest._counter), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_head_cap_binds_only_a_group_that_has_fallbacks():
    lp = _lp()
    cfg = {"router_settings": {"fallbacks": [{"strong": ["strong-fb1"]}, {"strong-fb1": ["strong-fb2"]}]}}
    chained = lp.chained_heads(cfg)
    assert chained == {"strong", "strong-fb1"}
    assert lp.ceiling_for("strong", chained=chained) == 120
    for alone in ("code-local", "image-pro", "transcribe", "code-was"):
        assert lp.ceiling_for(alone, chained=chained) == lp.CHAIN_SECONDS, alone + " has no fallback to leave time for"
    assert lp.ceiling_for("strong-fb1", chained=chained) == lp.CHAIN_SECONDS


def test_the_chain_budget_and_timeout_retries_have_one_value_in_every_copy(tmp_path):
    lp = _lp()
    module = conftest.load_model_plan(tmp_path)
    source = open(os.path.join(LITELLM, "chain_deadline.py"), encoding="utf-8").read()
    deadline = float(re.search(r'CHAIN_SECONDS = float\(os\.environ\.get\("CHAIN_DEADLINE_SECONDS", "([\d.]+)"\)\)', source).group(1))
    assert lp.CHAIN_SECONDS == module.CHAIN_BUDGET_SECONDS == deadline
    config = yaml.safe_load(open(os.path.join(conftest.RIG_GATEWAY_DIR, "config.yaml"), encoding="utf-8"))
    assert lp.TIMEOUT_RETRIES == module.TIMEOUT_RETRIES == config["router_settings"]["retry_policy"]["TimeoutErrorRetries"]


# --- B5 ------------------------------------------------------------------------------------------------------
RULES = plan_gate.policy({})


def _held(picked, live, slow=()):
    rows = {name: {"id": name} for name in "xnma"}
    said = []
    out = plan_gate.hold_members([rows[n] for n in picked], live, rows, lambda row: row["id"], lambda row: "",
                                 lambda challenger, member: "", RULES, 1791100000.0, said.append,
                                 head_ok=lambda row: row["id"] not in slow)
    return [row["id"] for row in out], said


def test_a_slow_live_head_is_not_put_back_at_the_head_for_the_dwell():
    live = [("x", None), ("a", None)]
    assert _held(["n", "a"], live)[0] == ["x", "a"], "without the bound the live head is held at the head (the old behaviour)"
    assert _held(["n", "a"], live, slow=("x",))[0] == ["n", "a"], "over the bound: the newcomer leads"
    out, _said = _held(["n", "m", "a"], live, slow=("x",))
    assert out == ["n", "x", "a"], "it may stay as a fallback"


# --- a rest that is nearly over, or only just past the threshold, does not remove a live member ---------------------------
def test_a_member_with_a_short_rest_left_is_held_and_a_long_or_clearly_broken_rest_removes_it(tmp_path):
    # Measured 2026-10-12: a member left with 5 minutes of rest left and a lower bound exactly at the threshold, back within the hour.
    module = conftest.load_model_plan(tmp_path)
    row = _row("nim", "rested", agentic=72.0)

    def rest(minutes, blame_lower):
        record = {"rest_until": int(time.time() + minutes * 60), "rest_reason": "10 of 16 attempts broke", "blame_lower": blame_lower}
        with open(module.HEALTH_FILE, "w", encoding="utf-8") as fh:
            json.dump({"version": 2, "routes": {"nim|rested": record}}, fh)
        module._JSON_CACHE.pop(module.HEALTH_FILE, None)

    rest(5, 0.35)
    assert module.member_dead(row, LANE, REASONING, _pol()) == "", "5 minutes left, at the threshold: held"
    rest(25, 0.39)
    assert module.member_dead(row, LANE, REASONING, _pol()) == "", "the first half hour is never worth a restart"
    rest(90, 0.35)
    assert "resting" in module.member_dead(row, LANE, REASONING, _pol()), "a long rest removes it"
    rest(5, 0.7)
    assert "resting" in module.member_dead(row, LANE, REASONING, _pol()), "clearly below the threshold removes it"
