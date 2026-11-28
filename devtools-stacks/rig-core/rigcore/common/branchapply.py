"""`rigcore.common.branchapply` - the guarded server-side confirm and apply of an existing project's base-branch
selection (design 2026-11-27, project base branch and sync health).

The owner's selection of a project's base branch is a two-step act. A preview
(`rigcore.common.branchpreview`, the app host's attested answer validated read-only against the pin store) is shown;
then one request applies it. This module is the second step's guard, and the check that a preview is still the
preview that was shown. It writes one thing - the project's pin, through the one compare-and-set of
`rigcore.common.basepinstore` - and reads, never writes: no ref is switched, nothing is fetched, no sync unit is
touched.

Two questions, in one order, under the ONE lock of the project's policy:

    confirm(project, ref, answer, digest)        # is the preview still the one that was shown? (reads only)
    apply_selection(project, ref, answer, ...)   # is it, and may the pin be set for it? (one CAS write)

`apply_selection` takes the project's base pin POLICY lock (`rigcore.common.policylock`) - the same lock the merge's
advance of a base holds around its re-read of the store and the ref it writes, and the same lock the pin's own CAS
holds - and keeps the order every other path keeps: the tree lease first (this service takes none: it writes no
tree), this lock second, the settings store's writer lock last (inside the CAS). No path takes them in another
order, so there is no cycle. Inside the lock, in one atomic read: the preview is rebuilt from a FRESH read of the
store (so a revision, a head or a source that moved reads as moved), the room census is read (a census that cannot
be read safely is a refusal, never an empty one), and only then is the compare-and-set written against the revision
the fresh read returned. A writer that lands outside the lock - the policy CAS is the one door for a pin - is caught
by the revision it no longer matches; a base advance that lands mid-flight holds the same lock and cannot be
between any two of these reads.

What is refused, and why (a refusal is `{"ok": False, "refused": code, "problems": [sentence]}`, nothing written):

    stale       - the carried digest is not the digest of a preview rebuilt from a fresh read: the store moved (a
                  pin, another branch, an unpin), the heads the host attested moved, or the source identity moved.
                  This is the whole reason the digest exists: a preview carried from before the move is never applied
                  after it (the ABA receipt of `rigcore.common.basepinstore`).
    no_census   - the room census is missing, cannot be read, is not a list of rows, or holds a row that does not
                  attest its room, its project and - explicitly - whether its old-policy work can still land. The
                  census is the ONE thing this service cannot do without: an unknown or unattested census is a
                  refusal, never an empty one. Its refusal carries a static sentence - never the reader's own
                  error text.
    rooms_open  - a room of this project attests that its old-policy work can still land: it runs, or it is
                  finished, stopped, reviewed or queued and its merge (or a conflict patch) has not landed and is
                  not dropped. Its work was made against the policy that stands now; moving the pin under it is
                  what this refusal prevents.
    cas_refused - the store refused the compare-and-set (the revision is no longer the one read, the store cannot be
                  read, the branch rule refuses the name): the pin did not move, the caller may try again.
    lock_busy   - the project's policy lock was not free within its wait. Nothing is written, nothing is decided.

The lease behind the lock is an ADVISORY one, and advisory is all it is: a waiter gives up (and refuses) before a
live holder's lease could ever be seen expired, so a live holder is never broken out from under it - and this module
never reads a lease's expiry, a hold's end, or a room's last-seen time to conclude that a writer has stopped. It asks
the lock, and takes the refusal. That is the same rule the census keeps: whether a room's work can still land is
the census's own explicit attestation per room - not a live flag, a status word or a time that this module read
and guessed at.

The dependencies are the module's own parameters, every one defaulted to the real thing, so a caller (or a test)
hands in the pin store, the census, the lock and the host. None of them is a tree, a network or a canvas: this module
imports nothing from the panel.
"""
import rigcore.common.basepinstore as _basepinstore
import rigcore.common.branchpreview as _branchpreview
import rigcore.common.policylock as _policylock

NO_PROJECT = "no_project"
UNREADABLE = "unreadable"
NO_DOOR = "no_door"
BAD_REF = "bad_ref"
NOT_A_HEAD = "not_a_head"
AMBIGUOUS = "ambiguous"
NO_CHOSEN = "no_chosen"
NO_CENSUS = "no_census"
ROOMS_OPEN = "rooms_open"
STALE = "stale"
CAS_REFUSED = "cas_refused"
LOCK_BUSY = "lock_busy"

# The refusal a caller shows as it is, and the code it keys its own page words to.
CODES = (NO_PROJECT, UNREADABLE, NO_DOOR, BAD_REF, NOT_A_HEAD, AMBIGUOUS, NO_CHOSEN,
         NO_CENSUS, ROOMS_OPEN, STALE, CAS_REFUSED, LOCK_BUSY)


def _no(code, why):
    return {"ok": False, "refused": code, "problems": [why]}


def _ok_refusal(answer):
    """The preview's own refusal, passed through unchanged (its code is one of branchpreview's own); a non-dict
    answer is a door that did not answer at all."""
    if isinstance(answer, dict):
        return answer
    return _no(NO_DOOR, "the preview could not be read")


def _preview_ok(project, ref, answer, read_pin):
    """`(preview, "")` from a fresh rebuild of the preview, else `(None, refusal)`."""
    got = _branchpreview.preview(project, ref, answer, read_pin=read_pin)
    if not (isinstance(got, dict) and got.get("ok") is True and isinstance(got.get("preview"), dict)):
        return None, _ok_refusal(got)
    return got["preview"], ""


def _fresh_answer(project, answer, host_answer):
    """`(answer, why, code)` - the answer the confirmation reads, the app host's own fresh one when a `host_answer`
    callable was given. A host that does not answer, or answers something that is not an answer, is a refusal, never
    a guess."""
    if host_answer is None:
        return answer, "", ""
    try:
        fetched = host_answer(project)
    except Exception:                                           # noqa: BLE001 - any host failure is one refusal
        return None, "the app host did not answer", NO_DOOR
    if not isinstance(fetched, dict):
        return None, "the app host did not answer", NO_DOOR
    return fetched, "", ""


def _attests(row):
    """Whether `row` is an attestation the service can decide on: a room's name, a project's name, and an explicit
    verdict on whether the room's old-policy work can still land. A verdict the census did not make - a missing or
    non-boolean `can_land`, a missing or empty project, a missing room name - is not read as either answer: the
    row is malformed, the census is refused on it, and nothing is guessed around it."""
    return (isinstance(row, dict)
            and isinstance(row.get("cid"), str) and bool(row.get("cid"))
            and isinstance(row.get("project"), str) and bool(row.get("project"))
            and isinstance(row.get("can_land"), bool))


def _census_rows(census):
    """`(rows, "")` when the census is a list of room attestations, else `(None, refusal)` - a census that cannot
    be read, is not a list, or holds a row that does not attest its room, its project and whether its old-policy
    work can still land is unreadable, and an unreadable census is a refusal. The refusal carries a static
    sentence, never the reader's own error text."""
    try:
        rows = census()
    except Exception:                                           # noqa: BLE001 - any read failure is one refusal
        return None, _no(NO_CENSUS, "the room census cannot be read")
    if not isinstance(rows, list):
        return None, _no(NO_CENSUS, "the room census did not answer a list of rooms")
    for row in rows:
        if not _attests(row):
            return None, _no(NO_CENSUS, "the room census holds a row that does not attest its rooms")
    return rows, ""


def _open_rooms(rows, project):
    """The cids of this project's rooms that attest their old-policy work can still land: a room that runs, a room
    that is finished or stopped and not yet merged, a reviewed or queued one, a conflict patch that has not been
    applied. The verdict is the census's own explicit attestation per room - this module reads no live flag, no
    status word and no time to guess it; a census that does not carry it is a refusal (`_census_rows`), never a
    pass. A room that spans several projects is one row per project, the builder's to emit."""
    open_cids = []
    for row in rows:
        if row["project"] != project:
            continue
        if row["can_land"] is True:
            open_cids.append(row["cid"][:24])
    return open_cids


def _digest_of(preview, digest):
    """True when the carried `digest` is the digest of `preview` (the same preview, rebuilt)."""
    return str(digest or "") == str((preview or {}).get("digest") or "")


def confirm(project, ref, answer, digest, host_answer=None, read_pin=None):
    """`{"ok": True, "preview": ...}` when a preview rebuilt from a FRESH read of the store is still the preview
    whose `digest` was carried, else the refusal (a preview's own refusal is passed through unchanged). Reads only:
    no lock, no census, no write.

    `host_answer` (a callable taking the project) is how a caller hands in the app host's fresh answer - with one,
    a tree that moved since the preview reads as moved. Without it the carried `answer` is read again, and what
    moves is the store: a revision, a head or a source that no longer matches changes the digest."""
    if read_pin is None:
        read_pin = _basepinstore.read_pin
    if not isinstance(project, str) or not project:
        return _no(NO_PROJECT, "no project")
    answer, why, code = _fresh_answer(project, answer, host_answer)
    if why:
        return _no(code, why)
    preview, refusal = _preview_ok(project, ref, answer, read_pin)
    if refusal:
        return refusal
    if not _digest_of(preview, digest):
        return _no(STALE, "the preview is stale - the store, the heads or the source moved")
    return {"ok": True, "preview": preview}


def apply_selection(project, ref, answer, digest, census=None, host_answer=None, read_pin=None, pin=None,
                    policy_held=None):
    """`{"ok": True, "project", "branch", "revision", "digest"}` when the selection lands, else the refusal (nothing
    written). The steps, in one atomic read under the project's policy lock: the preview rebuilt from a fresh read of
    the store, the digest compared to the one carried, the room census read, the pin written through the store's
    compare-and-set against the revision the fresh read returned. No ref is switched, nothing is fetched, no sync
    unit is touched.

    `census` (a callable returning the room rows) is required: without one the census is unknown, and an unknown
    census is a refusal. `read_pin`, `pin` and `policy_held` default to the real ones, so a test hands in its own."""
    if read_pin is None:
        read_pin = _basepinstore.read_pin
    if pin is None:
        pin = _basepinstore.pin
    if policy_held is None:
        policy_held = _policylock.policy_held
    if not isinstance(project, str) or not project:
        return _no(NO_PROJECT, "no project")
    if census is None:
        return _no(NO_CENSUS, "the room census is unavailable - the selection cannot be applied")
    # Outside the lock: the fresh answer, and the preview rebuilt from it - a stale preview is refused here, and the
    # same question is asked again inside the lock, so a store that moves in between reads as moved there too.
    answer, why, code = _fresh_answer(project, answer, host_answer)
    if why:
        return _no(code, why)
    preview, refusal = _preview_ok(project, ref, answer, read_pin)
    if refusal:
        return refusal
    if not _digest_of(preview, digest):
        return _no(STALE, "the preview is stale - the store, the heads or the source moved")
    # The branch is the one the store may hold: the chosen head's name, never the SHA a selection was made by.
    chosen = preview.get("chosen")
    if not isinstance(chosen, dict) or not chosen.get("name"):
        return _no(NO_CHOSEN, "no branch is selected")
    try:
        with policy_held(project):
            preview, refusal = _preview_ok(project, ref, answer, read_pin)
            if refusal:
                return refusal
            if not _digest_of(preview, digest):
                return _no(STALE, "the preview is stale - the store, the heads or the source moved")
            chosen = preview.get("chosen")
            if not isinstance(chosen, dict) or not chosen.get("name"):
                return _no(NO_CHOSEN, "no branch is selected")
            rows, refusal = _census_rows(census)
            if refusal:
                return refusal
            open_cids = _open_rooms(rows, project)
            if open_cids:
                return _no(ROOMS_OPEN, "a room of %s attests that its old-policy work can still land: %s"
                            % (str(project)[:60], ", ".join(open_cids)))
            why, new_revision = pin(project, str(chosen["name"]), preview["pin"].get("revision"))
            if new_revision is None:
                return _no(CAS_REFUSED, str(why or "the store refused the pin"))
    except ValueError as error:
        # The name fails the store's own keying rule: no pin can exist for it, so none can be applied for it.
        return _no(NO_PROJECT, str(error)[:120])
    except _policylock.PolicyBusy as error:
        # The lock was not free within its wait. Nothing was written, nothing was decided: the caller may try again.
        return _no(LOCK_BUSY, "the base pin policy of %s is locked (%s)"
                        % (str(project)[:60], str(error.holder)[:40]))
    return {"ok": True, "project": project, "branch": str(chosen["name"]),
            "revision": new_revision, "digest": digest}


__all__ = ["CODES", "NO_PROJECT", "UNREADABLE", "NO_DOOR", "BAD_REF", "NOT_A_HEAD", "AMBIGUOUS", "NO_CHOSEN",
           "NO_CENSUS", "ROOMS_OPEN", "STALE", "CAS_REFUSED", "LOCK_BUSY", "confirm", "apply_selection"]