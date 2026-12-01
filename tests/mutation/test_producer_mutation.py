"""tests/mutation: what the other version's reader reports when a producer stops doing its job - the
producer mutation of design step 4.

Each case runs the real producer of the CANDIDATE revision, mutated in its own extracted tree (the actor
rewrites the producer's own source line and restores it afterwards), and the real reader of the PREVIOUS
revision, and asserts the reader FAILED CLOSED: it reported that it could not read, and it did not present
a value, a notice or a row it had not read. A reader that answers anyway is the bug this suite exists to
catch, and no well-behaved run can show it.

The scenarios, one per (surface, what the writer stopped doing):

* `missing-run`  - no producer ran at all: the reader faces an empty directory;
* `field-gone`   - the producer's own line that puts a required contract field into the artifact is gone;
* `write-gone`   - the producer's own line that writes the artifact is gone: it ran, and wrote nothing;
* `late-write`   - the reader ran before the writer: it must refuse, and the writer really writes
                   afterwards, so the refusal is about timing and not about a broken reader.

`guard` has no `field-gone` case, and that is measured, not an omission: its reader publishes the lanes
whatever the document's `version` says, so removing that field changes nothing it reports, and a case
asserting a refusal that does not happen would be a test of nothing. `tests/two-version` covers the
well-behaved direction (a field the writer still writes is read by the other version); the mutations here
are the producer's own code, not a fixture the test writes by hand.
"""
import subprocess

import pytest
from conftest import MANDATORY, REPO_ROOT, case_id, run_case

# The producer's own source lines each mutation removes, at the candidate revision. Every string occurs
# exactly once in its file (the actor refuses otherwise, so a target that moved is a refusal, not a silent
# pass). `field` is the line that puts a required contract field into the artifact, `write` the line that
# writes the artifact at all. These are the lines this suite measured; a producer that changes them fails
# here, which is the point of naming them.
MUTATIONS = {
    "watch-report": {
        "path": "core/litellm/model-watch",
        "field": ('        "version": REPORT_VERSION,\n', ""),
        "write": ("    gateway_store.write_json(REPORT, report)",
                  "    pass  # the writer's own line is gone"),
    },
    "usage-json": {
        "path": "core/litellm/model-usage-json",
        "field": ('    "version": CONTRACT_VERSION,\n', ""),
        "write": ("gateway_store.write_json(OUT, snapshot)",
                  "pass  # the writer's own line is gone"),
    },
    "health": {
        "path": "core/litellm/model-health",
        "field": ('    out = {"version": VERSION, "written": now,', '    out = {"written": now,'),
        "write": ("    gateway_store.write_json(HEALTH, payload)",
                  "    pass  # the writer's own line is gone"),
    },
    "guard": {
        "path": "core/litellm/model-guard",
        "field": None,                       # measured: its reader does not gate on the document's version
        "write": ("    gateway_store.update_json(OUT, put, default=dict)",
                  "    pass  # the writer's own line is gone"),
    },
}

# Proof that the mutated writer really ran and did not simply fail to start: the writer's own printed
# line, its own return code, or the state it returned. A mutation that crashed the producer would leave the
# reader refusing for the wrong reason, and the case would prove nothing about a real release.
THE_WRITER_RAN = {
    "watch-report": lambda produced, payload: "report:" in (payload.get("stdout") or ""),
    "usage-json": lambda produced, payload: bool(str(produced.get("producer_tail") or "").strip()),
    "health": lambda produced, payload: produced.get("rc") == 0,
    "guard": lambda produced, payload: bool((produced.get("write_return") or {}).get("lanes")),
}

# What "the reader failed closed" means, measured per surface and scenario: the reader's own report that
# it did not read - a version it refuses, a file that is not there - and no value, no notice and no notice
# record presented as if it had been read. These are the shapes this suite measured; a reader that starts
# answering differently fails here, which is the point.
FAILED_CLOSED = {
    ("watch-report", "missing-run"): lambda o: not o["notice_written"] and not o["seen_written"]
                                           and "no report to read" in o["said"],
    ("watch-report", "field-gone"): lambda o: o["rc"] == 1 and not o["notice_written"] and not o["seen_written"],
    ("watch-report", "write-gone"): lambda o: not o["notice_written"] and not o["seen_written"]
                                           and "no report to read" in o["said"],
    ("usage-json", "missing-run"): lambda o: "the snapshot is not there yet" in o["error"]
                                        and not o["spend_rows"] and not o["forwarded"],
    ("usage-json", "field-gone"): lambda o: o["refusal_sentence"] and not o["spend_rows"] and not o["forwarded"],
    ("usage-json", "write-gone"): lambda o: "the snapshot is not there yet" in o["error"]
                                        and not o["spend_rows"] and not o["forwarded"],
    ("health", "missing-run"): lambda o: "no health.json on this host yet" in o["error"] and o["rows"] == [],
    ("health", "field-gone"): lambda o: "refuses to guess" in o["error"] and o["rows"] == [],
    ("health", "write-gone"): lambda o: "no health.json on this host yet" in o["error"] and o["rows"] == [],
    ("guard", "missing-run"): lambda o: not o["readable"] and o["published_lanes"] == [],
    ("guard", "write-gone"): lambda o: not o["readable"] and o["published_lanes"] == [],
}

# What the SAME reader reports on an unmutated write, so a refusal above is the property and not a reader
# that refuses everything. The well-behaved direction is proven in full by the two-version gate (its own
# mandatory case, both directions, the same pair); this is the cheap control that keeps that honest here.
SEEN_WHEN_WRITTEN = {
    "watch-report": lambda o: o["notice_written"] and o["noticed_the_problem"] and o["seen_written"],
    "usage-json": lambda o: o["version"] == 2 and "openrouter/code-x" in o["spend_rows"],
    "health": lambda o: o.get("version") == 2 and bool(o["rows"]),
    "guard": lambda o: o["readable"] and o["published_lanes"] == ["code"] and o["version"] == 1,
}


def _mutation(surface, kind):
    """`(relpath, the producer's own line, what it becomes)` for one mutation of this surface's writer."""
    old, new = MUTATIONS[surface][kind]
    return MUTATIONS[surface]["path"], old, new


def test_the_pair_this_suite_was_handed_is_the_frozen_one(pair):
    """The mutation evidence is only as good as the pair it ran against: the candidate is this
    repository's HEAD and the previous release is an ancestor of it (`tv2_pair`), and a same-SHA pair is a
    labelled bootstrap. The fixture resolves it strictly; this case states it, so a suite that lost its
    pair fails here instead of silently running nothing."""
    prev, cand, mode = pair
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT,
                          capture_output=True, text=True, timeout=60).stdout.strip()
    assert cand == head
    if prev == cand:
        # a first tag cut at `installed` is a same-SHA pair: the shared rule (tv2_pair.verify_pair)
        # admits it only as a labelled bootstrap, and this case states that
        assert mode == "bootstrap"
    assert mode in ("two-version", "bootstrap")


@pytest.mark.parametrize("surface,scenario", MANDATORY)
def test_the_other_versions_reader_refuses_a_producer_that_no_longer_writes(pair, tmp_path,
                                                                           surface, scenario):
    prev, cand, mode = pair
    case = case_id(surface, scenario)

    if scenario == "missing-run":
        # no producer ran at all: the reader faces an empty directory and must not answer from it
        read = run_case(surface, "consume", prev, tmp_path, case, no_writer=True)
        observables = read["observables"]
    elif scenario == "field-gone":
        path, old, new = _mutation(surface, "field")
        assert old, "%s has no field-gone mutation: see the note in MUTATIONS" % surface
        wrote = run_case(surface, "produce", cand, tmp_path, case, mutate=(path, old, new))
        produced = wrote["produced"]
        # the writer ran, laid the artifact down, and the field is gone from what it laid down
        assert produced["on_disk"] and produced["version"] is None, produced
        read = run_case(surface, "consume", prev, tmp_path, case)
        observables = read["observables"]
    elif scenario == "write-gone":
        path, old, new = _mutation(surface, "write")
        wrote = run_case(surface, "produce", cand, tmp_path, case, mutate=(path, old, new))
        produced = wrote["produced"]
        # the writer ran and wrote nothing: that is the scenario, not a failure of the harness
        assert THE_WRITER_RAN[surface](produced, wrote), wrote
        assert not produced["on_disk"], produced
        read = run_case(surface, "consume", prev, tmp_path, case)
        observables = read["observables"]
    else:                                                        # late-write
        # the reader read first, before the writer had anything to say: it must refuse
        first = run_case(surface, "consume", prev, tmp_path, case, no_writer=True)
        assert FAILED_CLOSED[(surface, "missing-run")](first["observables"]), first["observables"]
        wrote = run_case(surface, "produce", cand, tmp_path, case)
        assert wrote["produced"]["on_disk"], wrote["produced"]
        # and the same reader, now that the writer really has written, sees it: the refusal above was
        # about timing, not a reader that refuses everything
        read = run_case(surface, "consume", prev, tmp_path, case)
        assert SEEN_WHEN_WRITTEN[surface](read["observables"]), read["observables"]
        observables = first["observables"]

    # the other version's reader must have failed closed on what this writer left it: a version it
    # refuses, a file that is not there. A late writer is judged on the reader's FIRST read, before the
    # writer wrote.
    refusal = "missing-run" if scenario == "late-write" else scenario
    assert FAILED_CLOSED[(surface, refusal)](observables), (
        "the %s reader did not fail closed when its %s producer stopped writing it: %r"
        % (surface, refusal, observables))
    assert not SEEN_WHEN_WRITTEN[surface](observables), (
        "the %s reader presented the value as read when the writer had not written it: %r"
        % (surface, observables))


@pytest.mark.parametrize("surface", ["watch-report", "usage-json", "health", "guard"])
def test_the_same_reader_reads_an_unmutated_write(pair, tmp_path, surface):
    """The control for every case above: the same reader, the same pair, a writer whose own source is
    untouched. A reader that refused everything would pass the mutation cases and fail this one, so the
    refusals are the property and not a broken reader."""
    prev, cand, mode = pair
    case = case_id(surface, "writer-behaves")
    wrote = run_case(surface, "produce", cand, tmp_path, case)
    assert wrote["produced"]["on_disk"] and wrote["produced"]["fresh"], wrote["produced"]
    read = run_case(surface, "consume", prev, tmp_path, case)
    assert SEEN_WHEN_WRITTEN[surface](read["observables"]), read["observables"]


def test_the_writer_ran_marker_survives_a_report_line_longer_than_the_old_window(pair, tmp_path):
    """The 2026-12-01 slot run on the release host measured the report line at 203 characters: the actor's
    old 200-character window chopped the `report:` marker at the START of the line (the line embeds its
    own path), and the writer-ran case failed on a writer that had run - green on the shorter local path,
    red on the longer host one. The case directory here is long on purpose, so the line outgrows that
    window on any host, and the marker must still be in the receipt the writer-ran check reads."""
    prev, cand, mode = pair
    long_case = "watch-report-write-gone" + "x" * 120
    path, old, new = _mutation("watch-report", "write")
    wrote = run_case("watch-report", "produce", cand, tmp_path, long_case, mutate=(path, old, new))
    assert THE_WRITER_RAN["watch-report"](wrote["produced"], wrote), wrote
    assert not wrote["produced"]["on_disk"], wrote["produced"]