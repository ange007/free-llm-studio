"""The s4 gate's session-end ledger: what a run reported, and the refusal when a surface did not.

The suites of the s4 gate are release-only: `rig/pt.py` never discovers them, and `rig/releasecut.py` runs
each in its own slot with the immutable pair of commit SHAs. A ledger on disk - one file every worker
appended to and the last test read - had three ways of being wrong: it carried a previous run's rows (a new
run of the same slot UID read rows it had never earned), it depended on the order the tests happened to run
in, and under xdist a worker's own copy said "three surfaces never ran" while all three had passed in the
other worker.

So the ledger is the run's own reports, collected on the xdist controller, where every worker's report is
republished, and the judgement is this pure function over them: a surface that is not reported passed by
THIS run refuses the cut. No file is read, so no earlier run's rows can be earned or inherited; no order is
assumed, so a worker that finishes early cannot judge the run half-empty. `judge` is the shared end-of-session
call both suites make with their own list of required cases.
"""

# The one behavioural scenario each surface must contribute, and the test that carries it.
REQUIRED_NODE = "test_crosswise_reader_of_the_other_ref"


def surfaces_of(reports, required_node=REQUIRED_NODE):
    """`{surface: outcome}` of the parametrized mandatory cases this run reported, plus every other node
    of the suite that ran (keyed by its full node id). A surface that is absent from this map did not run."""
    out = {}
    for nodeid, outcome in sorted((reports or {}).items()):
        if required_node in nodeid and nodeid.endswith("]"):
            out.setdefault(nodeid.split("[", 1)[1].rstrip("]"), outcome)
        else:
            out.setdefault(nodeid, outcome)
    return out


def refuse_missing(required, reports, required_node=REQUIRED_NODE):
    """`(surfaces that did not run, sentence)` for the mandatory scenarios of this run. A surface whose
    case was skipped, failed, or never collected is missing: a partial gate proves nothing and refuses."""
    got = surfaces_of(reports, required_node)
    missing = sorted(surface for surface in required if got.get(surface) != "passed")
    if not missing:
        return [], ""
    sentence = ("the s4 gate ran without a successful scenario for %s: the run reported %s. "
                "A release that cannot prove a surface's writer against the other version's reader "
                "refuses the cut rather than wave through an incomplete gate."
                % (", ".join(missing), ", ".join("%s=%s" % (s, got.get(s, "not run")) for s in missing)))
    return missing, sentence


def refuse_skipped(reports, exempt=()):
    """`(nodes, sentence)` for anything in this suite the run skipped: a skip is not a pass, and the
    gate's whole point is that a surface it cannot prove stops the cut."""
    skipped = sorted(nodeid for nodeid, outcome in (reports or {}).items()
                     if outcome == "skipped" and nodeid not in exempt)
    if not skipped:
        return [], ""
    return skipped, ("the s4 gate skipped %s: a surface that is not exercised is not proven, so this run "
                     "is not a green one" % ", ".join(skipped))


def judge(session, reports, required, required_node=REQUIRED_NODE):
    """Refuse a run that did not report every required case passed, and say so where the run's log carries
    it (the exit status is what the release run reads). Shared by the two release-only suites: each hands
    its own `required` list, and the rule is the same for both - a partial gate proves nothing.

    Judged where the whole run is known: the xdist controller, which is republished every worker's report,
    or a solo run. An xdist worker is skipped - it knows only the slice it ran, so its own verdict would
    refuse a run whose other half passed in the other worker. Returns the sentence it printed, or "" for
    a green run."""
    if getattr(session.config, "workerinput", None) is not None:
        return ""
    missing, sentence = refuse_missing(required, reports, required_node)
    skipped, skip_sentence = refuse_skipped(reports)
    if not missing and not skipped:
        return ""
    terminal = session.config.pluginmanager.get_plugin("terminalreporter")
    for line in [s for s in (sentence, skip_sentence) if s]:
        if terminal is not None:
            terminal.write_line(line)          # where the run's log carries it
        else:
            print(line)
    session.exitstatus = 1
    return sentence or skip_sentence