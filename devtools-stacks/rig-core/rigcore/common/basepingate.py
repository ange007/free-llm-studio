"""`rigcore.common.basepingate` - the base pin's gate for the operations that read or move a project's base
(a review's start, a merge's landing and its conflict-patch door), design 2026-11-27, project base branch and
sync health. The panel dispatch's gate (`rigcore.panel.dispatching`) is the same policy asked at the dispatch's
own door; it runs in the panel process and keeps its own wording, so it is not refactored through here.

Three questions, all fail-closed for a PINNED project, all read-only:

`gate(project, root, run=None)` - the operation's first question, asked before anything is built or read:
may this project's base be used right now? Off (the default, `config.base_pin_enforce` false), the answer is
"yes" before anything is read - the legacy base resolution runs exactly as before, even with a missing or
corrupt settings store; the store is not read, the probe is not asked. On, `basepinstore.read_pin` reads the
store FRESH (a damaged store is not answered by the last good file), and a pinned project's canonical checkout
is probed by `basepin.gate_probe` in this process, at the host's spelling of the tree (`root`): the repository
must hold the pinned branch as a ref at its exact top level. The checkout's HEAD is not asked - the operation
reads the task's branch or builds on a scratch index, never on the checkout's state.

`target_check(project, target, pin)` - the operation's second question, once it has resolved the branch it
actually reads or lands against: that branch must be the branch the confirmed pin names. An empty target (a
base the resolution could not name) is a refusal for a pinned project - the gate never guesses a base.

`recheck(project, branch, pin)` - the advance's own question, asked by `merge.finish.advance_base`
immediately before it writes: the store, read FRESH again, still pins the project to the very branch at the
very revision the operation's gate confirmed. The revision is monotonic, so any move of the policy - a
re-pin, a pin to another branch, an unpin (the tombstone) - reads as a different revision, and a store that
no longer reads clean is a refusal, never the last good file. A refusal here is NOT the base moving (that is
the advance's own `BASE_MOVED`, answered by the atomic compare-and-swap on the ref): the operation was built
against a policy that no longer stands, and it is refused, not rebuilt. For the gate's UNPINNED receipt
(confirmed unpinned at a revision, the gate on) the same question one way: the store must still read
unpinned AT that very revision - a pin that landed in between is a policy the advance did not confirm, and
a revision that moved and came back is the ABA the monotonic revision exists to refuse. An explicit OFF is
not a receipt at all: the legacy advance, the store not read.

Nothing here writes. The opt-in is host-owned operator config, never the settings store: a store that is
missing or corrupt can switch the gate neither on nor off.
"""
import rigcore.common.basepin as _basepin
import rigcore.common.basepinstore as _basepinstore
import rigcore.common.config as _config


def gate(project, root, run=None):
    """`(ok, why, pin)` - the base pin's question of an operation that reads or moves `project`'s base
    (a review's start, a merge's landing), asked read-only (see the module's docstring).

    `pin` in the answer is the receipt the operation carries to `target_check` and to the advance's `recheck`:
    the confirmed pin's facts `{"branch", "base_commit", "revision"}` for a confirmed PINNED match, or, with
    the gate on, `{"branch": "", "revision"}` for a confirmed UNPINNED project - the same revision the store
    holds, which the advance's recheck asks fresh again before it writes (a pin that lands in between is a
    policy the operation did not confirm). `""` is the answer for OFF and for every refusal only - an empty
    receipt is never a state of the store, so off is never conflated with an unpinned project. `run` is the
    tuple runner of `basepin` (built for `root` when omitted), so a caller that also resolves the legacy base
    (`basebranch.working_base`) may hand ONE runner to both and read one execution context."""
    if not _config.base_pin_enforce():
        # Off (the default): the legacy base resolution runs unchanged, and the store is not even read - a
        # host without the opt-in is not held by a missing or corrupt store this gate never opens.
        return True, "", ""
    try:
        state, value = _basepinstore.read_pin(project)
    except ValueError:
        # The name fails the store's one keying rule, which its writer applies too: no pin can exist for it and
        # none can be written. The pin state still cannot be claimed, so the gate refuses - a key error is never
        # read as an unpinned project.
        return False, ("the project name %s cannot key a base pin record - the operation is held, not run on a guessed base"
                       % str(project)[:120]), ""
    if state == _basepinstore.UNPINNED:
        # Confirmed unpinned (the store reads clean, the project holds no branch - no record, or the unpinned
        # tombstone): the legacy base resolution is unchanged - but with the gate on the operation still
        # carries the RECEIPT (branch "", the revision the store holds): the advance rechecks it fresh before
        # it writes, so a pin that lands between this read and the write is a refusal, never a base moved under
        # a policy the operation did not confirm. Off (the early return above) carries no receipt at all.
        return True, "", {"branch": "", "revision": int(value["revision"])}
    if state == _basepinstore.UNREADABLE:
        return False, ("the base pin of %s cannot be read (the settings store is missing, corrupt or unreadable) - the operation is held, not run on a guessed base"
                       % str(project)[:120]), ""
    result = _basepin.gate_probe(root, value, run)
    if result["reason"] != _basepin.MATCH:
        return False, ("the pinned base of %s is not in place (%s: %s) - the operation is held until the checkout is back on %s"
                       % (str(project)[:120], result["reason"], str(result["words"])[:120], value["branch"])), ""
    return True, "", {"branch": str(value["branch"]), "base_commit": str(result["commit"] or ""), "revision": int(value["revision"])}


def target_check(project, target, pin):
    """`(ok, why)` - the branch this operation reads or lands against (`target`, the base its own resolution
    named) must be the branch the confirmed pin names. `pin` is `gate`'s receipt: `""` (off) and the confirmed
    UNPINNED receipt (`branch` "") skip the comparison - there is no branch the policy holds, and the legacy
    base is the one. For a pinned project an empty target is a refusal as well: the base could not be named,
    and the gate never guesses one."""
    if not pin or not str(pin.get("branch") or ""):
        return True, ""
    if str(target or "") != str(pin["branch"]):
        return False, ("the base of %s resolves to %s, not the pinned branch %s - the operation is held, not run on a guessed base"
                       % (str(project)[:120], target or "nothing", pin["branch"]))
    return True, ""


def recheck(project, branch, pin):
    """`(ok, why)` - the question the base advance asks immediately before it writes (see the module's
    docstring): the store, read fresh, still pins `project` to `branch` at the very revision the operation's
    gate confirmed (`pin["revision"]`). `pin` is `gate`'s receipt - the confirmed pin's facts, or the
    confirmed UNPINNED receipt (`pin["branch"]` ""): for that one the question is the store's still reading
    unpinned AT THE REVISION - a pin that landed in between, or a revision that moved and came back, is a
    refusal. `branch` is the branch the advance writes (the operation's resolved base, already
    `target_check`'d against the pin)."""
    try:
        state, value = _basepinstore.read_pin(project)
    except ValueError:
        return False, ("the project name %s cannot key a base pin record - the advance is refused" % str(project)[:120])
    if state == _basepinstore.UNREADABLE:
        return False, ("the base pin of %s cannot be re-read at the base advance (the settings store is missing, corrupt or unreadable) - the advance is refused"
                       % str(project)[:120])
    if not str(pin.get("branch") or ""):
        # The gate confirmed UNPINNED at this revision (the receipt, never the off answer, which carries no
        # revision at all): the policy must still be unpinned AT THE REVISION. A pin that landed in between is
        # a policy the operation did not confirm; a revision that moved and came back (a pin, then an unpin)
        # is the ABA the monotonic revision exists to refuse.
        if state == _basepinstore.UNPINNED and int(value["revision"]) == int(pin.get("revision") or 0):
            return True, ""
        if state == _basepinstore.PINNED:
            return False, ("the base pin of %s was set to %s while the operation ran (it confirmed unpinned, revision %d -> %d) - the advance is refused"
                           % (str(project)[:120], str(value["branch"])[:60], int(pin.get("revision") or 0), int(value["revision"])))
        return False, ("the base pin of %s moved while the operation ran (it confirmed unpinned, revision %d -> %d) - the advance is refused"
                       % (str(project)[:120], int(pin.get("revision") or 0), int(value["revision"])))
    if state == _basepinstore.UNPINNED:
        return False, ("the base pin of %s was lifted while the operation ran (revision %d -> %d) - the advance is refused"
                       % (str(project)[:120], int(pin.get("revision") or 0), int(value["revision"])))
    if str(value["branch"]) != str(branch):
        return False, ("the base pin of %s moved to %s while the operation ran (it confirmed %s) - the advance is refused"
                       % (str(project)[:120], value["branch"], branch))
    if int(value["revision"]) != int(pin.get("revision") or 0):
        return False, ("the base pin of %s moved (revision %d -> %d) while the operation ran - the advance is refused"
                       % (str(project)[:120], int(pin.get("revision") or 0), int(value["revision"])))
    return True, ""


__all__ = ["gate", "target_check", "recheck"]
