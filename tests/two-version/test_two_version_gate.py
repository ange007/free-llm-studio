"""The s4 two-version gate (design step 4): each surface's files are really written at one revision and
really read at the other, with observables, in a subprocess per (revision, role). A planted field
removal by the producer is red; an additive field by the producer is green (design s6, expand-only).

`rig/releasecut.py:check_two_version` runs this in its own slot and passes the two immutable commit SHAs.
The strict-pair resolution (conftest.resolve_pair), the gate-hook refusals and the mandatory-scenario
coverage all FAIL rather than skip, so an incomplete or mis-wired gate refuses the cut instead of
waving it through.

What ran is judged at the end of the session from the run's own reports (conftest.pytest_sessionfinish,
tv2_reports): no surface may be missing, skipped or half-run, and no earlier run's output can be earned.
The producer's own source lines - the mutation of design step 4 - are exercised in tests/mutation, which
is release-only for the same reason this suite is and is run after the pair is proven here.
"""
import json
import os
import subprocess

import pytest
import yaml
from conftest import run_actor, resolve_pair, verify_pair, MANDATORY_SCENARIOS

EXPECT = {
    "settings": lambda o: o["rooms.max_running"] == 3 and o["dispatch.mode"] == "off"
                          and "rooms.max_running" in o["history_keys"],
    "bridge": lambda o: o["bindings"] == {"topic-1": {"topic": 1, "chat": "111"}}
                       and o["tg_offset"] == 5 and o["rooms_present"],
    "policy-providers": lambda o: "provider_rpm" in o["top_keys"] and bool(o["provider_rpm"]),
    "guard": lambda o: o["version"] == 1 and o["has_lanes_key"]
                      and o["published_lanes"] == ["code"] and o["readable"],
    "usage-json": lambda o: o["version"] == 2 and o["forwarded"] and not o["refusal_sentence"]
                          and isinstance(o["age_minutes"], (int, float))
                          # the spend log the reader really received: fixture rows the writer carried,
                          # so the version check compares two revisions and not two empty files
                          and "openrouter/code-x" in o["spend_rows"],
    # the panel reads the fallback ORDER out of the written config, and the gateway's own heads beside it
    "config-yaml": lambda o: o["chains"] == [{"alias": "code", "chain": ["code-fb1", "code-fb2"]},
                                            {"alias": "review", "chain": ["review-fb1"]}]
                            and o["deployments"].get("code") == "openrouter/code-x" and not o["error"],
    # resting first, then what answers least: the order the queue itself cares about, and the producer's
    # own purposes carried through. `resting` is 0 on purpose: the run is `--no-rest` (ratings only), so
    # a rest decision here would mean the argv did not reach the producer.
    "health": lambda o: o["version"] == 2 and not o.get("error")
                      and [r["key"] for r in o["rows"]] == ["prov|model-b", "prov|model-a"]
                      and o["purposes"] == {"work": 40, "liveness": 6, "bench": 2}
                      and o["answering_all"] == 1 and o["resting"] == 0,
    # the report is read, its version and shape are accepted, and the notice goes through the one
    # channel with the kind the panel routes on
    "watch-report": lambda o: o["rc"] == 0 and o["noticed_the_problem"] and o["seen_written"]
                            and o["notice_kind"] and "model-watch-notify/models" in o["notice_kind"][0],
}
# (field a producer omitted, observable that proves the reader lost it) - the planted field removal.
DROP = {
    "settings": ("rooms.max_running", lambda o: o["rooms.max_running"] != 3),
    "bridge": ("tg_offset", lambda o: o["tg_offset"] != 5),
    "policy-providers": ("provider_rpm", lambda o: not o["provider_rpm"]),
    "guard": ("version", lambda o: o["version"] != 1),
    "usage-json": ("version", lambda o: o["refusal_sentence"] or not o["forwarded"]),
    "config-yaml": ("router_settings", lambda o: o["chains"] != [{"alias": "code", "chain": ["code-fb1", "code-fb2"]},
                                                                 {"alias": "review", "chain": ["review-fb1"]}]),
    "health": ("version", lambda o: "refuses to guess" in o.get("error", "") and not o.get("rows")),
    "watch-report": ("version", lambda o: o["rc"] == 1 and "docs/contract.md" in o["said"]
                                   and not o["noticed_the_problem"]),
}


@pytest.mark.parametrize("surface", MANDATORY_SCENARIOS)
def test_crosswise_reader_of_the_other_ref(pair, srcdir, tmp_path, surface):
    prev, cand, mode = pair
    # the candidate's reader reads what the previous revision's writer produced
    wrote_prev = run_actor(surface, "produce", prev, tmp_path, case="%s-prev-writes" % surface)
    assert wrote_prev["ok"], wrote_prev
    read_by_cand = run_actor(surface, "consume", cand, tmp_path, case="%s-prev-writes" % surface)
    assert read_by_cand["ok"] and EXPECT[surface](read_by_cand["observables"]), read_by_cand
    # the previous revision's reader reads what the candidate's writer produced
    wrote_cand = run_actor(surface, "produce", cand, tmp_path, case="%s-cand-writes" % surface)
    assert wrote_cand["ok"], wrote_cand
    read_by_prev = run_actor(surface, "consume", prev, tmp_path, case="%s-cand-writes" % surface)
    assert read_by_prev["ok"] and EXPECT[surface](read_by_prev["observables"]), read_by_prev
    # and a writer that omits the field is red: the other version's reader must not wave it through
    field, lost = DROP[surface]
    wrote_short = run_actor(surface, "produce", prev, tmp_path, case="%s-writer-omits" % surface,
                            drop=field)
    assert wrote_short["ok"], wrote_short
    read_short = run_actor(surface, "consume", cand, tmp_path, case="%s-writer-omits" % surface)
    assert read_short["ok"], read_short
    assert lost(read_short["observables"]), (
        "the reader did not lose %s when its writer stopped writing it: %r" % (field, read_short["observables"]))


# A producer that stops writing a field, or adds one, is proven twice: on the artifact it wrote (the file
# on disk carries, or no longer carries, the field) and by the other revision's reader. The surfaces here
# are the ones whose writers lay down a file of their own and can change what it carries: the settings
# store, which validates its keys, and the watch report, which is a plain contract document. The
# producer's OWN source lines are mutated in tests/mutation; this is the writer's change, not its code.
#
# `settings` has no "add" case, and that is the writer's own doing, not an omission: its store refuses a
# key its registry does not name, so a producer that invents one is refused before anything is on disk.
PERSISTENT = (("settings", "remove"), ("watch-report", "remove"), ("watch-report", "add"))


@pytest.mark.parametrize("surface,kind", PERSISTENT)
def test_a_writer_change_is_persisted_on_disk_and_seen_by_the_other_version(pair, srcdir, tmp_path,
                                                                           surface, kind):
    prev, cand, mode = pair
    case = "%s-%s" % (surface, kind)
    wrote = run_actor(surface, "produce", prev, tmp_path, case=case, additive=(kind == "add"),
                      drop=DROP[surface][0] if kind == "remove" else None)
    assert wrote["ok"], wrote
    artifact = tmp_path / case / wrote["produced"]["artifact"]
    assert artifact.is_file(), "the %s writer wrote no artifact for %s" % (surface, case)
    keys = _keys_of(artifact)
    if kind == "remove":
        assert DROP[surface][0] not in keys, ("the writer still carries %s on disk (%s)"
                                              % (DROP[surface][0], sorted(keys)[:8]))
    else:
        assert any(key.startswith("_candidate_new_") for key in keys), ("the writer's addition is not on "
                                                                       "disk (%s)" % sorted(keys)[:8])
    read = run_actor(surface, "consume", cand, tmp_path, case=case)
    assert read["ok"], read
    observables = read["observables"]
    if kind == "remove":
        assert DROP[surface][1](observables), ("the reader did not lose the field the writer stopped "
                                               "writing: %r" % (observables,))
    else:
        assert EXPECT[surface](observables), ("the reader did not tolerate the writer's addition: %r"
                                              % (observables,))


def _keys_of(path):
    """Every key the artifact on disk carries, walked: the writer's own proof about the file it wrote."""
    text = path.read_text(encoding="utf-8")
    try:
        doc = json.loads(text)
    except ValueError:
        doc = yaml.safe_load(text) or {}
    out = []

    def walk(node):
        if isinstance(node, dict):
            out.extend(str(key) for key in node.keys())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return set(out)


def test_the_gate_reported_every_surface_through(request):
    """The session-end ledger is wired, and this run's own reports reach it: the setup of this very case
    is already on the controller, so a surface that never ran cannot hide behind a ledger that was never
    filled. What the session's end then refuses is tested in tests/mutation, where a missing case is red."""
    reports = getattr(request.config, "tv2_reports", {})
    nodeid = request.node.nodeid
    assert reports.get(nodeid) == "passed", ("this run's reports do not carry %s: %r"
                                             % (nodeid, sorted(reports)))


def test_the_frozen_pair_is_this_repositorys_head_against_an_ancestor(pair):
    """The pair the release cut freezes, as the suite really reads it: the candidate IS HEAD (not a ref
    that moved on) and the previous release is an ancestor of it, so the two versions ran in that order.
    The `pair` fixture calls verify_pair; this test is the belt that proves it is wired into every
    scenario rather than only into the refusals below."""
    prev, cand, mode = pair
    assert cand == _sha("HEAD"), ("the frozen candidate is not this repository's HEAD: %s" % cand)
    out = subprocess.run(["git", "merge-base", "--is-ancestor", prev, cand], cwd=os.getcwd(),
                         capture_output=True, timeout=60)
    assert out.returncode == 0, ("previous %s is not an ancestor of candidate %s" % (prev, cand))
    assert mode in ("two-version", "bootstrap") and not (prev == cand and mode != "bootstrap")


def test_a_pair_that_is_not_head_or_not_an_ancestor_is_refused():
    with pytest.raises(ValueError, match="is not this repository's HEAD"):
        verify_pair(_sha("installed"), "0" * 40, "two-version")          # a candidate that is not HEAD
    with pytest.raises(ValueError, match="is not an ancestor of candidate"):
        verify_pair("0" * 40, _sha("HEAD"), "two-version")               # HEAD against a previous that is not one


# ------------------------------------------------------------------ the gate hook itself

def _sha(rev="installed"):
    out = subprocess.run(["git", "rev-parse", "--verify", "%s^{commit}" % rev], cwd=os.getcwd(),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


# Each refusal is asserted with the sentence it must print: a refusal whose wording drifts is a
# different refusal, and the release run is the only place these sentences are ever seen.
def test_gate_refuses_an_invalid_candidate_sha():
    with pytest.raises(ValueError, match="is not an immutable 40-hex commit SHA"):
        resolve_pair(prev=_sha("installed"), cand="HEAD", bootstrap=False)   # not an immutable commit SHA


def test_gate_refuses_a_candidate_not_in_the_repo():
    with pytest.raises(ValueError, match="candidate 0{40} is not a commit in this repository"):
        resolve_pair(prev=_sha("installed"), cand="0" * 40, bootstrap=False)   # well-formed but absent


def test_gate_refuses_a_previous_not_in_the_repo():
    with pytest.raises(ValueError, match="previous 0{40} is not a commit in this repository"):
        resolve_pair(prev="0" * 40, cand=_sha("installed"), bootstrap=False)


def test_gate_refuses_missing_code_at_a_commit(tmp_path):
    empty = _empty_commit()
    with pytest.raises(ValueError, match="carries no rigcore/core code"):
        resolve_pair(prev=_sha("installed"), cand=empty, bootstrap=False)     # a commit with no rigcore/core


def test_gate_refuses_a_pair_named_neither_by_sha_nor_bootstrap():
    with pytest.raises(ValueError, match="no previous commit SHA was passed"):
        resolve_pair(prev="", cand=_sha("installed"), bootstrap=False)


def test_gate_refuses_a_missing_candidate():
    with pytest.raises(ValueError, match="no candidate commit SHA was passed"):
        resolve_pair(prev=_sha("installed"), cand="", bootstrap=False)


def test_gate_bootstrap_falls_back_to_installed_and_is_labelled():
    prev, cand, mode = resolve_pair(prev="", cand=_sha("installed"), bootstrap=True)
    assert mode == "bootstrap"
    assert prev == _sha("installed")
    # a same-SHA pair is never presented as a two-version pair
    _, _, mode2 = resolve_pair(prev=_sha("installed"), cand=_sha("installed"), bootstrap=False)
    assert mode2 == "bootstrap"


def _empty_commit():
    tree = subprocess.run(["git", "hash-object", "-t", "tree", "-w", "--stdin"], cwd=os.getcwd(),
                          input="", capture_output=True, text=True).stdout.strip()
    out = subprocess.run(["git", "-c", "user.name=tv2", "-c", "user.email=tv2@localhost",
                          "commit-tree", tree, "-m", "tv2 empty tree, no rigcore"], cwd=os.getcwd(),
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


# ------------------------------------------------------------------ the s4 surface list is fully covered
#
# Design step 4 names the four families of state a release cannot roll back: the settings store, the
# bridge state, the gateway policy files and the contract files, and says the fixture coverage decides
# this test's worth. This file used to carry a fail-closed line naming the surfaces that had no real
# writer->reader scenario yet (`config.yaml`, `health.json`); with those wired, nothing is left
# unwired, and the honest shape of that line is a ratchet: a family the design names without a
# behavioural scenario here refuses the cut instead of being waved through. Removing a family from
# this table is a statement that the state no longer exists, so it is a review, not an edit.
S4_FAMILIES = {
    "the settings store": ("settings",),
    "the bridge state": ("bridge",),
    "the gateway policy files": ("config-yaml", "policy-providers"),
    "the contract files": ("guard", "usage-json", "health", "watch-report"),
}


def test_every_s4_family_has_a_real_scenario():
    named = {surface for surfaces in S4_FAMILIES.values() for surface in surfaces}
    assert named == set(MANDATORY_SCENARIOS), (
        "s4 BLOCKED - the design's state families and this gate's scenarios disagree: "
        "named but not run: %s; run but not named: %s"
        % (sorted(named - set(MANDATORY_SCENARIOS)), sorted(set(MANDATORY_SCENARIOS) - named)))
    unwired = sorted("%s (%s)" % (family, ", ".join(s for s in surfaces if s not in named))
                     for family, surfaces in S4_FAMILIES.items()
                     if any(s not in MANDATORY_SCENARIOS for s in surfaces))
    assert not unwired, (
        "s4 BLOCKED - a release state family has no behavioural scenario, so the gate refuses the cut "
        "until it carries a real writer->reader one: %s" % "; ".join(unwired))