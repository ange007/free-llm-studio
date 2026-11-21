"""Tier 1: `model-repair` never chooses a lane's model. It records what it measured and asks the planner.

rig-model-2026-10-07-model-repair-pins-what-the-planner-refuses: model-repair pinned substitutes with 6-7k request caps on
70k lanes, the planner refused the pins, model-repair reported "still dead", exited 1 and failed its unit, again and again.
Now a dead lane gets the head's failure written as a probe verdict plus one more planner run; when the planner has no
admissible head the run says so once per condition and exits 0.
"""
import os
import sys
import types

import conftest

MODEL_REPAIR = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-repair")
SYMBOLS = ["main", "repair_lanes", "announce", "record_dead_head", "TIERS", "COOLDOWN_HOURS",
           "LAST_REFUSAL", "LIVE_CALLS", "LIVE_MINUTES", "cooling", "probe_judged", "wait_ready", "SETTLE_WAIT"]
REFUSAL = "pin plan refused: the provider's tier does not accept requests of this size"


class World:
    """The gateway as model-repair sees it: lane `plan` is dead, and what the planner would do about it is a parameter."""

    def __init__(self, tmp_path, planner, dead=("plan",)):
        self.said, self.replans, self.rows, self.state, self.notified = [], [], {}, {}, []
        self.dead = set(dead)                       # the lanes that do not call until the planner heals them
        self.planner = planner                      # (call number) -> (ok, refusal) and whether the lane answers after it
        self.healed = False
        self.tmp_path = tmp_path

    def namespace(self):
        world = self

        class Store:
            @staticmethod
            def write_policy(*a, **k):
                raise AssertionError("model-repair must never write the policy")

            @staticmethod
            def serving_path(path=None):
                return path

            @staticmethod
            def copy_config(*a, **k):
                pass

            @staticmethod
            def restore_config(*a, **k):
                raise AssertionError("nothing regressed, nothing is restored")

        class Probe:
            @staticmethod
            def store_key_served(route, lane=None, path=None):
                return "basket|" + route.split("/")[-1] if route else None

            @staticmethod
            def update_probes(changes):
                world.rows.update(changes)

        def replan(tiers, verify=True, timeout=1500):
            world.replans.append((list(tiers), verify))
            ok, refusal, heals = world.planner(len(world.replans))
            world.healed = heals
            return ok, refusal

        def probe(alias, key, patience=20):
            if alias in world.dead and not world.healed:
                return False, "", 0.2, "HTTP 503 upstream down"
            return True, "prov/some-model", 0.9, "call"

        def say(text):
            world.said.append(str(text))

        ns = conftest.load_symbols_from_script(MODEL_REPAIR, names=SYMBOLS, extra_globals={
            "__doc__": "model-repair test", "argparse": __import__("argparse"), "fs": __import__("filestore"),
            "re": __import__("re"), "time": __import__("time"),
            "LOCK": str(world.tmp_path / "lock"), "CONFIG": "", "SNAPSHOT": "",
            "gateway_store": Store, "tool_probe": Probe, "env": types.SimpleNamespace(master_key=lambda *a, **k: "k"),
            "say": say, "notify": lambda title, body: world.notified.append(body),
            "fleet_paused": lambda: (0, ""),
            "live_traffic": lambda tier: (0, 0, 0.0, ""),
            "alias_routes": lambda: {lane: "prov/dead-head-" + lane for lane in world.dead},
            "probe": probe, "replan": replan, "settle": lambda why, seconds=0: True,
            "proxy_fault": lambda detail: False,
            "state_read": lambda: world.state, "state_write": lambda data: setattr(world, "state", data),
        })
        return ns

    def run(self, ns, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["model-repair"])
        return ns["main"]()


def test_a_dead_lane_with_only_small_window_substitutes_gets_no_pin_one_notice_and_exit_0(tmp_path, monkeypatch):
    world = World(tmp_path, lambda call: (True, REFUSAL, False))        # the planner has no admissible head
    ns = world.namespace()
    assert world.run(ns, monkeypatch) == 0
    notices = [s for s in world.said if "no admissible head" in s]
    assert len(notices) == 1 and "plan" in notices[0] and "does not accept requests of this size" in notices[0]
    assert world.replans == [(["plan"], True), (["plan"], False)]            # measured, then asked again on what it measured
    assert list(world.rows) == ["basket|dead-head-plan"]
    row = world.rows["basket|dead-head-plan"]
    assert row["ok"] is False and row["source"] == "model-repair"
    # The same condition on the next pass (after the pause) is not said again, and still exits 0.
    world.state["repaired"] = {}
    world.said.clear()
    assert world.run(ns, monkeypatch) == 0
    assert not [s for s in world.said if "no admissible head" in s]
    # What was said last time was another condition: this one is new and is said.
    world.state["noticed"]["plan"] = "something else"
    world.state["repaired"] = {}
    world.said.clear()
    assert world.run(ns, monkeypatch) == 0
    assert len([s for s in world.said if "no admissible head" in s]) == 1


def test_a_dead_lane_with_an_admissible_alternative_is_replanned_and_healed(tmp_path, monkeypatch):
    # The first (measuring) plan leaves it dead; the second, which reads the recorded verdict, leads with a head that answers.
    world = World(tmp_path, lambda call: (True, "", call >= 2))
    ns = world.namespace()
    assert world.run(ns, monkeypatch) == 0
    assert world.replans == [(["plan"], True), (["plan"], False)]
    assert "basket|dead-head-plan" in world.rows                              # what it measured went to the planner first
    assert not [s for s in world.said if "no admissible head" in s]
    assert any(s.startswith("=== repaired: plan") for s in world.said)
    assert "plan" not in (world.state.get("repaired") or {})


def test_three_dead_tiers_are_one_planner_run_and_one_more_for_the_ones_still_dead(tmp_path, monkeypatch):
    # Measured 2026-10-10 09:36-09:39 on 104: one run per tier, three restarts in three minutes (review, reasoning, fast).
    world = World(tmp_path, lambda call: (True, "", call >= 2), dead=("review", "reasoning", "fast"))
    ns = world.namespace()
    assert world.run(ns, monkeypatch) == 0
    assert world.replans == [(["review", "reasoning", "fast"], True), (["review", "reasoning", "fast"], False)]
    assert sorted(world.rows) == ["basket|dead-head-fast", "basket|dead-head-reasoning", "basket|dead-head-review"]


def test_replan_asks_through_the_one_door_with_each_tiers_dead_head(monkeypatch):
    asked = []

    class Store:
        @staticmethod
        def request_plan(**kwargs):
            asked.append(kwargs)
            return type("Done", (), {"returncode": 0, "stdout": "Wrote /etc/litellm/config.yaml\n", "stderr": ""})()

    ns = conftest.load_symbols_from_script(MODEL_REPAIR, names=["replan"], extra_globals={
        "gateway_store": Store, "say": lambda text: None,
        "alias_routes": lambda: {"code": "prov/code-head", "fast": "prov/fast-head"}})
    assert ns["replan"](["code", "fast"], verify=True) == (True, "")
    assert asked == [{"lanes": ["code", "fast"], "urgent": {"code": "prov/code-head", "fast": "prov/fast-head"},
                      "verify": True, "reprobe": True, "probe_timeout": 20, "timeout": 1500}]


def test_the_source_has_no_pin_writer_left():
    text = open(MODEL_REPAIR, encoding="utf-8").read()
    for gone in ("def pin(", "def unpin(", "def recover_pins(", "def candidates(", "write_policy("):
        assert gone not in text, gone
    assert "return 1 if still" not in text


def test_a_probe_that_fails_because_the_proxy_is_restarting_is_asked_again_and_not_judged(tmp_path, monkeypatch):
    # Measured 2026-10-13: 7 of 8 repair episodes read "Connection refused" as dead tiers, re-planned without a hold, restarted again.
    world = World(tmp_path, lambda call: (True, "", True), dead=())
    ns = world.namespace()
    state = {"up": False, "asked": 0}

    def probe(alias, key, patience=20):
        state["asked"] += 1
        if not state["up"]:
            return False, "", 0.1, "<urlopen error [Errno 111] Connection refused>"
        return True, "prov/some-model", 0.9, "call"

    ns.update({"probe": probe, "proxy_fault": lambda detail: "refused" in str(detail),
               "proxy_ready": lambda: state.__setitem__("up", True) or True})
    assert world.run(ns, monkeypatch) == 0
    assert world.replans == []                                              # nothing was judged broken
    assert state["asked"] == len(ns["TIERS"]) + 1                           # the first tier: the refused ask, then the real one; the proxy is back for the rest
    assert any("every tier calls" in s for s in world.said)
