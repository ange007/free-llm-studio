"""`rigcore.common.basepingate` (design 2026-11-27, project base branch and sync health) - the base pin's gate for
the two other doors that read or move a project's base, on top of the dispatch's preflight gate (its own test file):
the review's start (`rigcore.review.start.start_reviewer`) and the merge's landing (`rigcore.merge.finish`, both
doors - `git_finish_branch`'s landing project and `rigcore.merge.conflicts.apply_conflict_patch`'s patch).

The dispatch's gate asked the CANONICAL checkout in the server's process; these doors need two more answers, all
fail-closed for a PINNED project, all read-only, and all OFF by default (`BASE_PIN_ENFORCE` unset or empty - the
legacy base resolution runs exactly as before, the settings store not even read):

- the review's start: a review reads a branch AGAINST the project's base, so the base it would read against - the
  legacy rule, `rigcore.common.basebranch.working_base`, asked in the SERVER's process through the same runner as
  the probe - must be the branch the fresh store pin names. A base the resolution could not name is a refusal,
  never a guessed "master". The refusal is a gate with no override: the reviewer is not started, the record says
  so once (`base_pin_refused`), the card says so once, nothing else is read.
- the merge's landing: a merge lands ON its base, so a pinned project's merge may never land on a target other than
  the approved branch. The landing gate (`_land_project`) and the patch door ask the same composition
  (`basepingate.gate` + `target_check`), and the advance itself re-reads the store FRESH immediately before it
  writes (`basepingate.recheck`, `advance_base(..., pin=...)`): a policy that moved in between (a re-pin, another
  branch, an unpin, a store that no longer reads clean) is a refusal (`PIN_REFUSED`, nothing written, NOT the
  base's own movement - `BASE_MOVED` is still the compare-and-swap's answer, rebuilt on, at most MERGE_ATTEMPTS
  times).

The probe these gates ask is `rigcore.common.basepin.gate_probe`: the weaker question of a door that never reads
the checkout - does this exact top-level repository hold the pinned branch as a ref? - with the probe's own
fail-closed rules (a root that is not the repository's top level is a refusal, never a match; HEAD is not asked,
so no mismatch/detached/stale can occur here). The room's own tree, the canvas's context, is the dispatch's
question (its own test file), not these doors'.
"""
import os
import subprocess

import pytest

import conftest

PROJ = "proj"
BRANCH = "base"
PIN = "task/proj-x-1"


@pytest.fixture
def enforce(monkeypatch):
    """The opt-in ON, through the one reader (the environment; conftest points `RIG_CONF` at a file that does not
    exist, so the environment is the whole answer here). Off is the default on a test host."""
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    return monkeypatch


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin`/`unpin` hold the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


def _reg():
    """`rigcore.common.settings` pointed at this test's own store (conftest's autouse fixture sets the env var)."""
    return conftest.registry()


def _store_path():
    return conftest.registry_store()


def _bp():
    import rigcore.common.basepinstore as module
    return module


def _good_store():
    """A clean, ordinary settings store: an ordinary settings write, no pin records at all."""
    _reg().write({"theme": "dark"}, "bootstrap")


def _corrupt_store():
    path = _store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')


def _pin(branch=BRANCH, expected=0):
    err, rev = _bp().pin(PROJ, branch, expected)
    assert err == "", (err, rev)
    return rev


def _git(root, *args):
    done = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s failed: %s" % (" ".join(args), done.stderr[:400])
    return done.stdout


def _repo(root):
    """A project checkout whose `base` branch holds one commit."""
    os.makedirs(root, exist_ok=True)
    _git(root, "init", "-q", "-b", BRANCH)
    with open(os.path.join(root, "file.txt"), "w", encoding="utf-8") as handle:
        handle.write("base\n")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "add", "-A")
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "commit", "-q", "-m", "the base")
    return root


def _delete_base_branch(root):
    _git(root, "checkout", "-q", "-b", "other")
    _git(root, "branch", "-D", BRANCH)


# ------------------------------------------------------------------------------------------------ the gate probe: the ref alone, HEAD not asked

def test_gate_probe_matches_on_the_ref_alone_and_never_asks_head(tmp_path):
    import rigcore.common.basepin as bp
    root = _repo(str(tmp_path / PROJ))
    pin = {"project": PROJ, "branch": BRANCH, "revision": 1}
    got = bp.gate_probe(root, pin)
    assert got["reason"] == "match" and got["commit"] == _git(root, "rev-parse", BRANCH).strip(), got
    # the checkout moves off the pinned branch: a door that never reads the checkout does not care
    _git(root, "-c", "user.name=basepin-test", "-c", "user.email=basepin@invalid", "checkout", "-q", "-b", "other")
    got = bp.gate_probe(root, pin)
    assert got["reason"] == "match" and got["commit"] == _git(root, "rev-parse", BRANCH).strip(), got


def test_gate_probe_answers_missing_unavailable_and_unpinned_and_never_falls_back(tmp_path):
    import rigcore.common.basepin as bp
    root = _repo(str(tmp_path / PROJ))
    pin = {"project": PROJ, "branch": BRANCH, "revision": 1}
    _delete_base_branch(root)
    assert bp.gate_probe(root, pin)["reason"] == "missing"
    plain = tmp_path / "plain"
    plain.mkdir()
    assert bp.gate_probe(str(plain), pin)["reason"] == "unavailable"
    sub = os.path.join(root, "deep")
    os.makedirs(sub)
    assert bp.gate_probe(sub, pin)["reason"] == "unavailable"                       # parent capture is never a match
    assert bp.gate_probe(root, None)["reason"] == "unpinned"
    assert bp.gate_probe(root, {})["reason"] == "unpinned"
    assert bp.gate_probe(root, "not a mapping")["reason"] == "unavailable"
    assert bp.gate_probe(root, {"project": PROJ, "branch": "", "revision": 1})["reason"] == "unavailable"
    assert bp.gate_probe(root, {"project": PROJ, "branch": "bad name", "revision": 1})["reason"] == "unavailable"


# ------------------------------------------------------------------------------------------------ the gate's three questions

def test_gate_off_reads_nothing_and_keeps_the_legacy_answer(tmp_path):
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    root = _repo(str(tmp_path / PROJ))
    assert gate.gate(PROJ, root) == (True, "", "")
    assert not os.path.exists(_store_path()), "off: the gate reads nothing and creates nothing"


def test_gate_on_fails_closed_on_every_unreadable_state(tmp_path, enforce):
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    root = _repo(str(tmp_path / PROJ))
    ok, why, pin = gate.gate(PROJ, root)                                            # a missing store is not an unpinned project
    assert not ok and "cannot be read" in why and pin == "", (ok, why, pin)
    _good_store()
    _pin()
    _corrupt_store()
    ok, why, pin = gate.gate(PROJ, root)
    assert not ok and "cannot be read" in why and pin == "", (ok, why, pin)
    _good_store()
    ok, why, pin = gate.gate("bad name", root)                                      # a name the store cannot key is a refusal, not an unpinned project
    assert not ok and "cannot key" in why and pin == "", (ok, why, pin)


def test_gate_on_answers_the_confirmed_pin_and_carries_its_reasons(tmp_path, enforce):
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    root = _repo(str(tmp_path / PROJ))
    _good_store()
    rev = _pin()
    ok, why, pin = gate.gate(PROJ, root)
    assert ok and why == "" and pin == {"branch": BRANCH, "base_commit": _git(root, "rev-parse", BRANCH).strip(), "revision": rev}, (ok, why, pin)
    _delete_base_branch(root)
    ok, why, pin = gate.gate(PROJ, root)
    assert not ok and "missing" in why and pin == "", (ok, why, pin)
    sub = os.path.join(root, "deep")
    os.makedirs(sub)
    ok, why, pin = gate.gate(PROJ, sub)
    assert not ok and "unavailable" in why and pin == "", (ok, why, pin)     # not the repository's top level: never a match
    assert _bp().unpin(PROJ, rev) == ("", rev + 1)
    assert gate.gate(PROJ, root) == (True, "", {"branch": "", "revision": rev + 1}), \
        "a confirmed unpinned project carries its receipt - never the off answer, which carries no revision at all"


def test_target_check_never_lets_a_pinned_project_off_its_branch():
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    pin = {"branch": BRANCH, "base_commit": "", "revision": 1}
    assert gate.target_check(PROJ, BRANCH, "") == (True, "")                        # off: the legacy base is the one
    assert gate.target_check(PROJ, "", "") == (True, "")
    receipt = {"branch": "", "revision": 2}                                         # the confirmed UNPINNED receipt
    assert gate.target_check(PROJ, BRANCH, receipt) == (True, "")                   # no branch the policy holds: the legacy base is the one
    assert gate.target_check(PROJ, "", receipt) == (True, "")
    assert gate.target_check(PROJ, BRANCH, pin) == (True, "")
    ok, why = gate.target_check(PROJ, "other", pin)
    assert not ok and "not the pinned branch" in why, (ok, why)
    ok, why = gate.target_check(PROJ, "", pin)                                      # a base the resolution could not name is a refusal, never a guess
    assert not ok and "nothing" in why, (ok, why)


def test_recheck_reads_the_store_fresh_at_the_advance(tmp_path, enforce):
    """The advance's own question asks only the store (the ref it writes is the compare-and-swap's business) - no repository here."""
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    _good_store()
    rev = _pin()
    pin = {"branch": BRANCH, "base_commit": "", "revision": rev}
    assert gate.recheck(PROJ, BRANCH, pin) == (True, "")
    assert _bp().pin(PROJ, "other", rev) == ("", rev + 1)
    ok, why = gate.recheck(PROJ, BRANCH, pin)
    assert not ok and "moved to other" in why, (ok, why)
    assert _bp().unpin(PROJ, rev + 1) == ("", rev + 2)
    ok, why = gate.recheck(PROJ, BRANCH, pin)
    assert not ok and "lifted" in why, (ok, why)
    os.remove(_store_path())
    ok, why = gate.recheck(PROJ, BRANCH, pin)
    assert not ok and "cannot be re-read" in why, (ok, why)
    _good_store()
    ok, why = gate.recheck("bad name", BRANCH, pin)
    assert not ok and "cannot key" in why, (ok, why)


def test_recheck_of_a_confirmed_unpinned_receipt_refuses_a_pin_that_landed(tmp_path, enforce):
    """The receipt the gate hands a CONFIRMED UNPINNED project (never the off answer, which carries no
    revision): the advance rechecks it before it writes, so a pin that lands between the gate and the write -
    or a revision that moved and came back - is a refusal, not a base moved under a policy the operation did
    not confirm. Explicit off stays the legacy advance with no receipt at all."""
    conftest.fresh_rigcore()
    import rigcore.common.basepingate as gate
    import rigcore.common.config as C
    _good_store()
    assert C.base_pin_enforce() is True
    receipt = {"branch": "", "revision": 0}
    assert gate.recheck(PROJ, BRANCH, receipt) == (True, ""), "still unpinned at the receipt's revision: the advance stands"
    assert _bp().pin(PROJ, BRANCH, 0) == ("", 1)
    ok, why = gate.recheck(PROJ, BRANCH, receipt)
    assert not ok and "was set" in why and "base" in why, (ok, why)                  # the pin that landed between the gate and the write
    assert _bp().unpin(PROJ, 1) == ("", 2)
    ok, why = gate.recheck(PROJ, BRANCH, receipt)
    assert not ok and "moved" in why and "2" in why, (ok, why)                       # pin, then unpin: the revision moved and came back - the ABA
    os.remove(_store_path())
    ok, why = gate.recheck(PROJ, BRANCH, receipt)
    assert not ok and "cannot be re-read" in why, (ok, why)


# ------------------------------------------------------------------------------------------------ the review's start

def _wire_start(S, monkeypatch):
    """Everything around the base pin gate of `start_reviewer`: nothing refuses before it; when the flow reaches
    `second_reader_short` (i.e. the gate let it through) it stops there, named - the stub's stop stands, so nothing
    past the lane pick runs. The goal record is the test's own store: the only place a refusal may write. Returns
    the reach marker, the record store and the saves list."""
    monkeypatch.setattr(S, "drop_review_if_subject_over", lambda cid: False)
    monkeypatch.setattr(S, "rounds_capped", lambda cid: False)
    monkeypatch.setattr(S, "review_refused", lambda cid, projects, branch: "")
    monkeypatch.setattr(S._git, "branch_head", lambda *a, **k: "")
    monkeypatch.setattr(S._independence, "first_review_pick",
                        lambda cid, row, pool=None: {"lane": "strong", "reason": "test", "author_model": "m", "author_source": "test"})
    reached = []
    monkeypatch.setattr(S, "second_reader_short", lambda cid, row, pick: reached.append(1) or "the gate stood")
    rows, saves = {}, []

    def save(cid, row):
        saves.append(dict(row))
        rows[cid] = dict(row)
        return True
    monkeypatch.setattr(S._records, "recall_goal", lambda cid: dict(rows.get(cid) or {}))
    monkeypatch.setattr(S._records, "save_goal", save)
    return reached, rows, saves


def _wire_notes(S, monkeypatch):
    notes = []
    monkeypatch.setattr(S._notify, "card_note", lambda cid, text: notes.append(text) or True)
    monkeypatch.setattr(S._notify, "say_conv", lambda cid, text: notes.append("conv:" + text))
    return notes


def test_review_start_off_runs_the_legacy_base_and_reads_no_store(tmp_path, monkeypatch):
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    reached, rows, saves = _wire_start(S, monkeypatch)
    _wire_notes(S, monkeypatch)
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == [1], "off: the legacy start runs past where the gate would stand"
    assert rows.get("room-1", {}).get("base_pin_refused", "") == ""
    assert not os.path.exists(_store_path()), "off: the store is not read and not created"


def test_review_start_on_passes_a_confirmed_base(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    monkeypatch.setattr(S._basebranch, "working_base", lambda run=None: BRANCH)
    reached, rows, saves = _wire_start(S, monkeypatch)
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == [1], "the gate let the start through (it stopped only at the stubbed second-review rule)"
    assert rows.get("room-1", {}).get("base_pin_refused", "") == ""


def test_review_start_on_a_confirmed_unpinned_project_runs_the_legacy_base(tmp_path, monkeypatch, enforce):
    # The gate ON, the store confirmed UNPINNED: the start carries the RECEIPT (branch "", the revision), but the
    # receipt holds no branch, so the legacy base resolution is the one - the review runs exactly as before, and a
    # refusal names a base it cannot hold, never the state of an unpinned project.
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _good_store()
    monkeypatch.setattr(S._basebranch, "working_base", lambda run=None: BRANCH)
    reached, rows, saves = _wire_start(S, monkeypatch)
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == [1], "confirmed unpinned: the legacy start runs past where the gate would stand"
    assert rows.get("room-1", {}).get("base_pin_refused", "") == ""


def test_review_start_on_refuses_an_unreadable_store_and_says_so_once(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _corrupt_store()
    notes = _wire_notes(S, monkeypatch)
    reached, rows, saves = _wire_start(S, monkeypatch)
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == [], "nothing past the gate runs"
    assert "cannot be read" in rows["room-1"].get("base_pin_refused", ""), rows
    assert len(notes) == 1 and "Рев'ювер не стартував:" in notes[0] and PIN in notes[0], notes
    assert len(saves) == 1
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None                     # the record already says it: no second note
    assert len(notes) == 1 and len(saves) == 1


def test_review_start_on_refuses_a_pinned_base_the_probe_does_not_confirm(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    root = _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    monkeypatch.setattr(S._basebranch, "working_base", lambda run=None: BRANCH)
    _delete_base_branch(root)
    _wire_notes(S, monkeypatch)
    reached, rows, saves = _wire_start(S, monkeypatch)
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == []
    assert "missing" in rows["room-1"].get("base_pin_refused", ""), rows


def test_review_start_on_refuses_a_base_the_legacy_resolution_named_differently(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.review.start as S
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    _wire_notes(S, monkeypatch)
    reached, rows, saves = _wire_start(S, monkeypatch)
    monkeypatch.setattr(S._basebranch, "working_base", lambda run=None: "other")
    assert S.start_reviewer("room-1", [PROJ], PIN, "t") is None
    assert reached == []
    assert "not the pinned branch" in rows["room-1"].get("base_pin_refused", ""), rows
    monkeypatch.setattr(S._basebranch, "working_base", lambda run=None: "")         # a base it could not name is a refusal, never a guess
    assert S.start_reviewer("room-2", [PROJ], PIN, "t") is None
    assert reached == []
    assert "nothing" in rows["room-2"].get("base_pin_refused", ""), rows


# ------------------------------------------------------------------------------------------------ the advance's own recheck

def _wire_canvas(F, monkeypatch, calls, stdout="RC:0\n"):
    monkeypatch.setattr(F._canvas, "oh_post", lambda path, body: calls.append(body) or {"stdout": stdout})


def test_advance_base_with_an_empty_pin_is_the_legacy_advance(tmp_path, monkeypatch):
    """OFF is the landing gate's EMPTY pin - explicit off stays the legacy advance: it takes the empty pin as-is,
    rechecks nothing (there is no policy to recheck) and does not even read the store, and the legacy advance lands.
    (A confirmed unpinned project, by contrast, carries its receipt - the advance rechecks that revision before it
    writes: `test_policy_lock_2026_11_27`.)"""
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin="")
    assert code == F._code.MERGED and len(calls) == 1, (code, said)
    assert not os.path.exists(_store_path()), "an empty pin rechecks nothing and creates nothing"


def test_advance_base_rechecks_the_pin_immediately_before_it_writes(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    _repo(str(tmp_path / PROJ))
    _good_store()
    rev = _pin()
    pin = {"branch": BRANCH, "base_commit": "", "revision": rev}
    calls = []
    _wire_canvas(F, monkeypatch, calls)
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
    assert code == F._code.MERGED and len(calls) == 1, (code, said)
    # the policy moved between the gate and the advance: refused, nothing written, and NOT the base's own movement
    assert _bp().pin(PROJ, "other", rev) == ("", rev + 1)
    calls.clear()
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
    assert code == F._code.PIN_REFUSED and "moved to other" in said and calls == [], (code, said)
    assert _bp().unpin(PROJ, rev + 1) == ("", rev + 2)
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
    assert code == F._code.PIN_REFUSED and "lifted" in said and calls == [], (code, said)
    os.remove(_store_path())
    code, said = F.advance_base(PROJ, "root", "canon", BRANCH, "other", "f" * 40, "a" * 40, set(), "cid", PIN, pin=pin)
    assert code == F._code.PIN_REFUSED and "cannot be re-read" in said and calls == [], (code, said)


# ------------------------------------------------------------------------------------------------ the landing gate and the retry loop

def _land_squash_stubs(F, monkeypatch, tmp_path):
    monkeypatch.setattr(F, "base_head", lambda root, base: "a" * 40)
    monkeypatch.setattr(F, "generated_paths_for", lambda project: [])
    monkeypatch.setattr(F._squash, "scratch_dir", lambda tag, cid, project: str(tmp_path / "scratch"))
    monkeypatch.setattr(F._squash, "build_script", lambda *a, **k: "build")
    monkeypatch.setattr(F._squash, "commit_script", lambda *a, **k: "commit")
    monkeypatch.setattr(F._squash, "prune_script", lambda scratch: "prune")
    monkeypatch.setattr(F._squash, "read_build",
                        lambda text: {"added": "0", "conflicts": "", "done": True, "head": "h" * 40, "autogen": ""})
    monkeypatch.setattr(F._squash, "read_commit", lambda text: "f" * 40)
    canvas = []
    monkeypatch.setattr(F._canvas, "oh_post", lambda path, body: canvas.append(1) or {"stdout": ""})
    return canvas


def test_land_squash_carries_the_pin_to_the_advance_and_never_rebuilds_on_a_refusal(tmp_path, monkeypatch):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    _land_squash_stubs(F, monkeypatch, tmp_path)
    pin = {"branch": BRANCH, "base_commit": "", "revision": 1}
    advances = []
    monkeypatch.setattr(F, "advance_base", lambda *a, **k: advances.append(k.get("pin")) or (F._code.PIN_REFUSED, "the policy moved"))
    got = F._land_squash("cid", PROJ, "root", "canon", PIN, BRANCH, "other", "t", "why", {}, "", "", set(), pin=pin)
    assert got["code"] == F._code.PIN_REFUSED and got["detail"] == "the policy moved", got
    assert advances == [pin], "the pin is carried to the advance's own recheck"
    assert len(advances) == 1, "a policy move is not a moved base: no rebuild, no retry"


def test_land_squash_still_rebuilds_on_a_moved_base_without_a_pin(tmp_path, monkeypatch):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    _land_squash_stubs(F, monkeypatch, tmp_path)
    answers = [(F.BASE_MOVED, "b" * 40), (F._code.MERGED, "")]
    advances = []
    monkeypatch.setattr(F, "advance_base", lambda *a, **k: advances.append(1) or answers.pop(0))
    got = F._land_squash("cid", PROJ, "root", "canon", PIN, BRANCH, "other", "t", "why", {}, "", "", set())
    assert got["code"] == F._code.MERGED and answers == [] and len(advances) == 2, got


def _merge_state(results):
    import rigcore.merge.finish as F
    d = F._Merge("cid", PIN, "title", "test", "merge why", {}, "", results, set(), None)
    d.root, d.canon, d.base_name, d.here = "croot", "canon", BRANCH, ""
    d.dirty, d.crdiff_ok, d.crdiff_cached_ok, d.crlf_note = [], True, True, ""
    return d


def _land_stubs(F, monkeypatch):
    """The legacy flow just past the gate, answered so it stops at the legacy's own refusal (no base head)."""
    monkeypatch.setattr(F._policy, "owner_real_dirt", lambda *a: set())
    monkeypatch.setattr(F, "_task_file_slug_for", lambda cid, project: "")
    calls = []
    monkeypatch.setattr(F._canvas, "oh_post",
                        lambda path, body: calls.append(1) or {"stdout": "===БАЗА-SHA===\n\n===СТАТИСТИКА===\n"})
    return calls


def test_land_project_on_never_lands_on_a_branch_the_pin_does_not_confirm(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    calls = _land_stubs(F, monkeypatch)
    results = []
    d = _merge_state(results)
    d.base_name = "other"
    assert F._land_project(d, PROJ) is None
    assert [r[1] for r in results] == [F._code.PIN_REFUSED], results
    assert "not the pinned branch" in results[0][2], results
    assert calls == [], "nothing is read or built past a refusal"


def test_land_project_on_refuses_an_unreadable_store_before_anything_else(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _corrupt_store()
    calls = _land_stubs(F, monkeypatch)
    results = []
    d = _merge_state(results)
    assert F._land_project(d, PROJ) is None
    assert [r[1] for r in results] == [F._code.PIN_REFUSED], results
    assert "cannot be read" in results[0][2], results
    assert calls == [], "nothing is read or built past a refusal"


def test_land_project_off_keeps_the_legacy_landing_and_reads_no_store(tmp_path, monkeypatch):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _land_stubs(F, monkeypatch)
    results = []
    d = _merge_state(results)
    assert F._land_project(d, PROJ) is None
    assert [r[1] for r in results] == [F._code.NOT_MERGED], results
    assert not os.path.exists(_store_path()), "off: the store is not read and not created"


def test_land_project_on_passes_the_confirmed_base_to_the_legacy_landing(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.finish as F
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    _land_stubs(F, monkeypatch)
    results = []
    d = _merge_state(results)
    assert F._land_project(d, PROJ) is None
    assert [r[1] for r in results] == [F._code.NOT_MERGED], "the gate passed: the legacy flow's own answer stands"


# ------------------------------------------------------------------------------------------------ the patch door

_STATUS = ("БАЗА:%s\n"
           "ГІЛКА:abc1234\n"
           "MASTER:def5678\n"
           "MASTER-ГОЛОВА:%s\n"
           "ТУТ:other\n"
           "СТАТУС-СТАРТ\n"
           "СТАТУС-КІНЕЦЬ\n"
           "CRDIFF:0\n"
           "CRDIFFCACHED:0\n") % (BRANCH, "a" * 40)


def _conflict_wired(C, monkeypatch, tmp_path, status=_STATUS):
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path))
    monkeypatch.setattr(C._policy, "merge_allowed", lambda cid: (True, ""))
    monkeypatch.setattr(C._policy, "owner_real_dirt", lambda *a: set())
    monkeypatch.setattr(C._roomtask, "merge_refusal", lambda cid, row, branch: "")
    monkeypatch.setattr(C._records, "project_on_host", lambda project: "canon")
    monkeypatch.setattr(C._squash, "scratch_dir", lambda tag, cid, project: str(tmp_path / "scratch"))
    monkeypatch.setattr(C._squash, "resolver_patch_script", lambda *a, **k: "build")
    calls = []

    def oh_post(path, body):
        calls.append(1)
        return {"stdout": status}
    monkeypatch.setattr(C._canvas, "oh_post", oh_post)
    return calls


def test_conflict_patch_on_passes_the_confirmed_base_to_the_build(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    calls = _conflict_wired(C, monkeypatch, tmp_path)
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is False and "інтеграційне дерево не створилось" in detail, (ok, detail)
    assert len(calls) >= 2, "past the gate: the status read and the scratch build were both asked"


def test_conflict_patch_on_never_lands_on_a_branch_the_pin_does_not_confirm(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    status = _STATUS.replace("БАЗА:%s" % BRANCH, "БАЗА:other")
    calls = _conflict_wired(C, monkeypatch, tmp_path, status)
    _repo(str(tmp_path / PROJ))
    _good_store()
    _pin()
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is False and "not the pinned branch" in detail, (ok, detail)
    assert len(calls) == 1, "the gate refuses before the build"


def test_conflict_patch_on_refuses_an_unreadable_store_before_the_build(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    calls = _conflict_wired(C, monkeypatch, tmp_path)
    _repo(str(tmp_path / PROJ))
    _corrupt_store()
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is False and "cannot be read" in detail, (ok, detail)
    assert len(calls) == 1, "the gate refuses before the build"


def test_conflict_patch_off_keeps_the_legacy_patch_and_reads_no_store(tmp_path, monkeypatch):
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    calls = _conflict_wired(C, monkeypatch, tmp_path)
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is False and "інтеграційне дерево не створилось" in detail, (ok, detail)
    assert len(calls) >= 2, "off: the legacy patch runs to its build"
    assert not os.path.exists(_store_path()), "off: the store is not read and not created"


def test_conflict_patch_carries_the_pin_to_the_advance(tmp_path, monkeypatch, enforce):
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    calls = _conflict_wired(C, monkeypatch, tmp_path)
    root = _repo(str(tmp_path / PROJ))
    _good_store()
    rev = _pin()
    built = "RIG_ADDED:0\nRIG_APPLIED:yes\nRIG_BRANCH:hhh\nRIG_FILES\nfile1\nRIG_STAT\n1 file changed\n"

    def oh_post(path, body):
        calls.append(1)
        return {"stdout": _STATUS if len(calls) == 1 else built}
    monkeypatch.setattr(C._canvas, "oh_post", oh_post)
    monkeypatch.setattr(C._squash, "read_commit", lambda text: "f" * 40)
    monkeypatch.setattr(C._finish, "_task_file_slug_for", lambda cid, project: "")
    monkeypatch.setattr(C._checkpointref, "drop_checkpoints", lambda *a, **k: None)
    monkeypatch.setattr(C._finish, "after_merge_landed", lambda *a, **k: None)
    monkeypatch.setattr(C._finish, "record_merge", lambda *a, **k: True)
    monkeypatch.setattr(C._records, "recall_goal", lambda cid: {})
    advances = []
    monkeypatch.setattr(C._finish, "advance_base", lambda *a, **k: advances.append(k.get("pin")) or (C._code.MERGED, ""))
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is True and sha == "f" * 12, (ok, detail)
    assert advances == [{"branch": BRANCH, "base_commit": _git(root, "rev-parse", BRANCH).strip(), "revision": rev}], advances


def test_conflict_patch_carries_the_unpinned_receipt_to_the_advance(tmp_path, monkeypatch, enforce):
    """The gate ON, the store confirmed UNPINNED: the patch door carries the RECEIPT (branch "", the revision)
    to the advance - never the off answer (which carries no revision and skips the recheck), never a pin. The
    advance itself rechecks it before it writes (`test_policy_lock_2026_11_27` holds it to that)."""
    conftest.fresh_rigcore()
    import rigcore.merge.conflicts as C
    calls = _conflict_wired(C, monkeypatch, tmp_path)
    _repo(str(tmp_path / PROJ))
    _good_store()                                             # a clean store with no pin record: confirmed unpinned at revision 0
    built = "RIG_ADDED:0\nRIG_APPLIED:yes\nRIG_BRANCH:hhh\nRIG_FILES\nfile1\nRIG_STAT\n1 file changed\n"

    def oh_post(path, body):
        calls.append(1)
        return {"stdout": _STATUS if len(calls) == 1 else built}
    monkeypatch.setattr(C._canvas, "oh_post", oh_post)
    monkeypatch.setattr(C._squash, "read_commit", lambda text: "f" * 40)
    monkeypatch.setattr(C._finish, "_task_file_slug_for", lambda cid, project: "")
    monkeypatch.setattr(C._checkpointref, "drop_checkpoints", lambda *a, **k: None)
    monkeypatch.setattr(C._finish, "after_merge_landed", lambda *a, **k: None)
    monkeypatch.setattr(C._finish, "record_merge", lambda *a, **k: True)
    monkeypatch.setattr(C._records, "recall_goal", lambda cid: {})
    advances = []
    monkeypatch.setattr(C._finish, "advance_base", lambda *a, **k: advances.append(k.get("pin")) or (C._code.MERGED, ""))
    ok, detail, sha = C.apply_conflict_patch("cid", PROJ, PIN, {"key": "abc1234:def5678", "patch": "diff --git"}, "t")
    assert ok is True and sha == "f" * 12, (ok, detail)
    assert advances == [{"branch": "", "revision": 0}], advances


# ------------------------------------------------------------------------------------------------ the code and its words

def test_pin_refused_is_a_merge_code_with_a_catalogue_entry(tmp_path):
    conftest.fresh_rigcore()
    import rigcore.common.mergecode as code
    assert code.PIN_REFUSED == "pin_refused" and code.PIN_REFUSED in code.CODES
    assert code.landed(code.PIN_REFUSED) is False, "a refusal is not a landing"
    assert "підтвердж" in code.result_words(code.PIN_REFUSED), code.result_words(code.PIN_REFUSED)  # the test's language is this rig's
