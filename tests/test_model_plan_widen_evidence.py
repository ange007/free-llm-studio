"""Widening adds a link only on evidence that it works, and a plan is the same plan twice (2026-10-04).

Measured 2026-10-04 on LXC 104: `model-plan --apply --write` at 22:07 put `deep-research-max-preview` (its probe: HTTP 429
"quota exceeded") as the fb2 of reasoning, code, review and plan; a preview a minute later proposed `antigravity-preview` (its probe:
HTTP 400 "only supports Interactions API") for all four. `widen_lane` took any candidate the lane's rules admit - a listing is not
evidence - and the two runs differed because a write probes live (it dropped the 400) and a preview did not.

The rule, with no provider or model name in it: a link is added only with a successful call in the spend log (its OWN deployment,
within WIDEN_EVIDENCE_DAYS), a passed fresh probe, or a learned limit row with `usable: true`; `usable: false` is never added.
Fixtures only, never `/etc/litellm/*`. The determinism test runs the planner in separate interpreters under several PYTHONHASHSEEDs.
"""
import datetime
import json
import os
import subprocess
import sys
import time

import conftest
from test_model_plan_room_lanes_widen import LANE_TIER, _pol, _proven, _row

HEAD = "nvidia/head-model"
PAGE_400 = 'HTTP 400 [{ "error": { "code": 400, "message": "This model only supports Interactions API." } }]'
PAGE_429 = 'HTTP 429 [{ "error": { "code": 429, "message": "You exceeded your current quota" } }]'


def _today(days_ago=0):
    return (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=days_ago)).isoformat()


def _world(tmp_path, *, probes=None, calls=None, learned=None, extra=()):
    """A planner module, a head with a measured big-bench record, and one unrated candidate on another provider."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    module = conftest.load_model_plan(tmp_path)
    _proven(module, ("nim", HEAD))
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump({"nim|%s" % HEAD: {"ok": True, "ts": time.time()}, **(probes or {})}, fh)
    with open(module.RELIABILITY, "w", encoding="utf-8") as fh:
        json.dump({"_daily": {"deployments": calls or {}}}, fh)
    module.LEARNED.clear()
    if learned:
        module.LEARNED.update({"version": 1, "plans": {}, "models": learned})
    rows = [_row("nim", HEAD, agentic=66.0), _row("mistral", "cand")] + list(extra)
    return module, rows


def _ids(module, rows, lane="code"):
    picked, _full = module.plan_lane(lane, LANE_TIER, rows, _pol(lane, enabled=["nim", "mistral", "google", "groq"]))
    return [m["id"] for m in picked]


def _learned(module, provider, model, **fields):
    key = module.provider_map.env_of(provider) or module.plan_limits.KEYLESS
    return {"%s|%s" % (key, model): dict({"key": key, "model": model, "provider": provider, "at": time.time()}, **fields)}


def test_a_candidate_with_no_evidence_is_not_added_and_the_lane_says_why(tmp_path, capsys):
    module, rows = _world(tmp_path)
    assert _ids(module, rows) == [HEAD]
    said = capsys.readouterr().out
    assert "code: stays narrower - 1 candidate(s) have no evidence" in said
    assert "no evidence it works on this plan" in said
    assert any(w == module.NO_EVIDENCE for _i, _p, w in module.WIDEN_NOTES["code"]["dropped"])


def test_a_successful_call_in_the_spend_log_is_evidence_but_only_its_own_and_only_recent(tmp_path):
    module, rows = _world(tmp_path, calls={"mistral/cand": {_today(1): [10, 4]}})
    assert "cand" in _ids(module, rows)
    old = _world(tmp_path / "old", calls={"mistral/cand": {_today(30): [10, 4]}})
    assert "cand" not in _ids(*old)
    failed = _world(tmp_path / "failed", calls={"mistral/cand": {_today(1): [10, 0]}})
    assert "cand" not in _ids(*failed)
    # the provider's other model answering says nothing about this one
    other = _world(tmp_path / "other", calls={"mistral/another": {_today(0): [50, 50]}})
    assert "cand" not in _ids(*other)


def test_a_passed_fresh_probe_is_evidence_a_stale_or_failed_one_is_not(tmp_path):
    passed = _world(tmp_path / "a", probes={"mistral|cand": {"ok": True, "ts": time.time() - 3600}})
    assert "cand" in _ids(*passed)
    stale = _world(tmp_path / "b", probes={"mistral|cand": {"ok": True, "ts": time.time() - 40 * 3600}})
    assert "cand" not in _ids(*stale)
    for name, error in (("c", PAGE_400), ("d", PAGE_429)):
        failed = _world(tmp_path / name, probes={"mistral|cand": {"ok": False, "ts": time.time(), "error": error}})
        assert "cand" not in _ids(*failed), error


def test_a_learned_usable_row_is_evidence_and_an_unusable_one_is_never_added(tmp_path):
    module, rows = _world(tmp_path / "a")
    module.LEARNED.update({"version": 1, "plans": {}, "models": _learned(module, "mistral", "cand", usable=True)})
    assert "cand" in _ids(module, rows)
    # unusable on this plan beats every other proof: a successful call and a passed probe included
    module, rows = _world(tmp_path / "b", calls={"mistral/cand": {_today(0): [9, 9]}},
                          probes={"mistral|cand": {"ok": True, "ts": time.time()}})
    module.LEARNED.update({"version": 1, "plans": {}, "models": _learned(module, "mistral", "cand", usable=False)})
    assert "cand" not in _ids(module, rows)
    assert any("not on this plan" in w for _i, _p, w in module.WIDEN_NOTES["code"]["dropped"])


def test_a_lane_with_one_proven_and_one_unproven_candidate_takes_only_the_proven(tmp_path):
    module, rows = _world(tmp_path, probes={"google|proven": {"ok": True, "ts": time.time()}},
                          extra=[_row("google", "proven"), _row("google", "blind")])
    ids = _ids(module, rows)
    assert "proven" in ids and "blind" not in ids and "cand" not in ids, ids


def test_a_preview_without_probes_does_not_admit_what_a_write_would_drop(tmp_path):
    """A stored failing probe that is not a busy answer keeps a link out of a run that makes no live call, as a write's would."""
    module, rows = _world(tmp_path, calls={"mistral/cand": {_today(0): [20, 20]}},
                          probes={"mistral|cand": {"ok": False, "ts": time.time(), "error": PAGE_400}})
    assert "cand" not in _ids(module, rows)
    module, rows = _world(tmp_path / "busy", calls={"mistral/cand": {_today(0): [20, 20]}},
                          probes={"mistral|cand": {"ok": False, "ts": time.time(), "error": PAGE_429}})
    assert "cand" in _ids(module, rows)


# ---- determinism -------------------------------------------------------------------------------------------------

LANES = ("reasoning", "code", "review", "plan")
SEEDS = ("0", "1", "2", "3", "4242", "random")


def _drive(tmp):
    """Plan the four lanes the way `main()` does - one pass, shared `HEADS_TAKEN` - over a candidate set full of ties (the same
    rating, capacity and evidence on one provider), print what the lanes got and what the run said."""
    from pathlib import Path
    import contextlib
    import io
    tmp = Path(tmp)
    module = conftest.load_model_plan(tmp)
    names = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel"]
    rows = [_row("nim", HEAD, agentic=66.0)]
    rows += [_row("mistral", "m-%s" % n, agentic=64.0) for n in names]
    rows += [_row("google", "g-%s" % n) for n in names]
    rows += [_row("groq", "q-%s" % n) for n in names]
    _proven(module, ("nim", HEAD))
    stamp = time.time()
    with open(module.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        json.dump({"%s|%s" % (r["provider"], r["id"]): {"ok": True, "ts": stamp} for r in rows}, fh)
    pol = _pol("code", enabled=["nim", "mistral", "google", "groq"], provider_request_cap={},
               tiers={lane: LANE_TIER for lane in LANES}, require_tool_calls=list(LANES))
    out, chains = io.StringIO(), {}
    heads = set()
    with contextlib.redirect_stdout(out):
        for lane in LANES:
            picked, _full = module.plan_lane(lane, LANE_TIER, [dict(r) for r in rows], pol, heads_taken=heads)
            chains[lane] = [(m["provider"], m["id"], m.get("_relaxed")) for m in picked]
    print(json.dumps({"chains": chains, "said": out.getvalue()}, sort_keys=True))


def _run(tmp, seed):
    env = dict(os.environ, PYTHONHASHSEED=seed)
    done = subprocess.run([sys.executable, os.path.abspath(__file__), "--drive", str(tmp)], env=env,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-1500:]
    return done.stdout.strip().splitlines()[-1]


def test_the_planner_gives_byte_identical_lanes_across_runs_and_hash_seeds(tmp_path):
    outputs = {}
    for seed in SEEDS:
        for turn in (1, 2):
            work = tmp_path / ("%s-%d" % (seed, turn))
            work.mkdir()
            outputs[(seed, turn)] = _run(work, seed)
    first = next(iter(outputs.values()))
    assert json.loads(first)["chains"]["code"], "the fixture planned nothing"
    assert any(len(c) > 1 for c in json.loads(first)["chains"].values()), "the fixture never widened or chained"
    different = {key: out for key, out in outputs.items() if out != first}
    assert not different, "plans differ across runs/seeds: %s" % sorted(different)


def test_tied_candidates_are_ordered_by_name_not_by_input_order(tmp_path):
    module, rows = _world(tmp_path, probes={"mistral|b": {"ok": True, "ts": time.time()},
                                            "mistral|a": {"ok": True, "ts": time.time()}},
                          extra=[_row("mistral", "b"), _row("mistral", "a")])
    one = _ids(module, rows)
    module2, rows2 = _world(tmp_path / "again", probes={"mistral|b": {"ok": True, "ts": time.time()},
                                                        "mistral|a": {"ok": True, "ts": time.time()}},
                            extra=[_row("mistral", "a"), _row("mistral", "b")])
    assert one == _ids(module2, rows2)


def test_a_preview_and_a_verifying_write_agree_on_the_same_stored_probes(tmp_path):
    """The 22:07 write and the 22:08 preview differed because only the write asked the probe; both now see the stored verdicts."""
    class Stub:
        def __init__(self, module):
            self.module = module

        def probe_cached(self, provider, model, timeout=30, force=False, store=None):
            return self.module.stored_probe({"provider": provider, "id": model}) or {"ok": True}

    probes = {"google|dead": {"ok": False, "ts": time.time(), "error": PAGE_400},
              "google|busy": {"ok": False, "ts": time.time(), "error": PAGE_429},
              "google|fine": {"ok": True, "ts": time.time()}}
    calls = {"google/dead": {_today(0): [5, 5]}, "google/busy": {_today(0): [5, 5]}}
    extra = [_row("google", "dead"), _row("google", "busy"), _row("google", "fine")]
    seen = []
    for name, use_prober in (("preview", False), ("write", True)):
        module, rows = _world(tmp_path / name, probes=probes, calls=calls, extra=extra)
        pol = _pol("code", enabled=["nim", "mistral", "google", "groq"])
        picked, _full = module.plan_lane("code", LANE_TIER, rows, pol, prober=Stub(module) if use_prober else None)
        seen.append([m["id"] for m in picked])
    assert seen[0] == seen[1], seen
    assert "dead" not in seen[0], seen


class _Verifying:
    """What `model-probe` does for a verifying run: a verdict under a day old is reused; a provider that is spent is NOT asked and
    nothing is stored for it; any other route is asked and its verdict stored."""

    def __init__(self, store, spent):
        self.store, self.spent = store, spent

    def _spent_note(self, provider, model):
        return "skipped: allowance spent - not asked until tomorrow" if provider in self.spent else ""

    def probe_cached(self, provider, model, timeout=30, force=False, store=None):
        key = "%s|%s" % (provider, model)
        old = self.store.get(key)
        if old and time.time() - old.get("ts", 0) < 86400:
            return dict(old, cached=True)
        note = self._spent_note(provider, model)
        if note:
            return {"ok": False, "skipped": True, "latency": 0, "error": note}
        row = {"ok": True, "latency": 700, "ts": int(time.time())}
        self.store[key] = row
        return dict(row, cached=False)


def _four_lanes(module, rows, prober, store=None):
    heads, out = set(), {}
    pol = _pol("code", enabled=["nim", "mistral", "openrouter", "google"], provider_request_cap={},
               tiers={lane: LANE_TIER for lane in LANES}, require_tool_calls=list(LANES))
    for lane in LANES:
        picked, _full = module.plan_lane(lane, LANE_TIER, [dict(r) for r in rows], pol, prober=prober, store=store,
                                         heads_taken=heads)
        out[lane] = [(m["provider"], m["id"]) for m in picked]
    return out


def test_a_write_followed_by_a_preview_plans_the_same_lanes(tmp_path):
    """2026-10-04 23:05: a write and the preview straight after it differed in 31 lane groups on the same inputs. The write probes its
    shortlist and drops a link it cannot ask (a provider whose allowance is spent: nothing is stored for it), so a preview that only
    reads probe.json cannot know. The preview now reads the stored verdicts AND asks the same spent-provider question."""
    stale = time.time() - 50 * 3600
    old = {"mistral|m1": {"ok": True, "ts": stale, "latency": 300}, "openrouter|o1": {"ok": True, "ts": stale, "latency": 900},
           "mistral|m2": {"ok": True, "ts": stale, "latency": 300}}
    rows = [_row("nim", HEAD, agentic=66.0), _row("mistral", "m1", agentic=70.0), _row("mistral", "m2", agentic=64.0),
            _row("openrouter", "o1", agentic=62.0), _row("openrouter", "o2", agentic=61.0), _row("google", "g1")]

    def world(name):
        module, _rows = _world(tmp_path / name, probes=old)
        return module

    written = world("write")
    live = _Verifying(dict(json.load(open(written.PROBE_STORE_FILE))), spent={"mistral"})
    after_write = _four_lanes(written, rows, live, store=live.store)
    flat = [i for chain in after_write.values() for _p, i in chain]
    assert "m1" not in flat and "o1" in flat, after_write          # the premise: the write dropped the spent provider's links
    with open(written.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:        # what `prober.save(store)` leaves behind
        json.dump(live.store, fh)
    stored = open(written.PROBE_STORE_FILE).read()

    preview = world("preview")
    with open(preview.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        fh.write(stored)
    assert _four_lanes(preview, rows, preview.StoredProbes(_Verifying({}, spent={"mistral"}))) == after_write
    # without the spent-provider question the preview keeps what the write dropped: the defect
    blind = world("blind")
    with open(blind.PROBE_STORE_FILE, "w", encoding="utf-8") as fh:
        fh.write(stored)
    assert "m1" in [i for chain in _four_lanes(blind, rows, blind.StoredProbes()).values() for _p, i in chain]


def test_main_builds_the_stored_prober_with_the_loaded_model_probe_when_it_does_not_verify():
    source = conftest.model_plan_source()                  # the phase that builds the prober is `preview.prepare_plan` now
    assert "prober = _evidence.StoredProbes(_stores.load_prober())" in source
    assert "if prober is None:\n        prober = _evidence.StoredProbes()" in source


if __name__ == "__main__" and sys.argv[1:2] == ["--drive"]:
    _drive(sys.argv[2])
