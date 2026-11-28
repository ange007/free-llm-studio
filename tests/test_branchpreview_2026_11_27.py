"""`rigcore.common.branchpreview`: the read-only preview of a project's base-branch selection (design 2026-11-27,
project base branch and sync health).

The preview binds the project's identity, the pin's current receipt (the project's revision, from
`rigcore.common.basepinstore`), the source identity the app host attested (no secret), the exact local head
set the app host read, and the chosen ref/SHA, into one object with a digest. Nothing is written; a choice is
only as good as the exact head set it was checked against, and a preview is only as fresh as the receipt it
carried. The ABA case: a preview taken at revision 1 must not be re-usable after an unpin (revision 2) or a
re-pin back onto revision 1 - the revision in the digest is the receipt's.
"""
import json
import os

import pytest

import conftest


@pytest.fixture
def reg():
    return conftest.registry()


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`read_pin` is read-only, but a test that pins writes: the store's CAS holds the project's policy lock, whose lease
    lives under the projects root (`rigcore.common.policylock`), and this test's root is its own, never the host's."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


@pytest.fixture
def bp(reg):
    import rigcore.common.basepinstore as module
    return module


@pytest.fixture
def bc(reg):
    import rigcore.common.branchpreview as module
    return module


MAIN_SHA = "a1" * 20
NEXT_SHA = "b2" * 20


def _heads():
    return {"main": MAIN_SHA, "next": NEXT_SHA}


def _answer(project="proj", heads=None, source=None, source_heads=None, top_level="/srv/projects/proj",
            common_dir="/srv/projects/proj/.git", ok=True, refused=None, problems=None):
    if ok:
        return {"ok": True, "project": project, "source": source or {"kind": "local"},
                "top_level": top_level, "common_dir": common_dir, "heads": heads if heads is not None else _heads(),
                "source_heads": source_heads}
    return {"ok": False, "refused": refused, "problems": problems or []}


def _mirror_answer(source_heads=None, project="proj", source=None):
    identity = source or {"kind": "git", "from": "mirror", "branch": "main", "id": "proj-mirror"}
    return _answer(project=project, source=identity, source_heads=source_heads if source_heads is not None else {"main": MAIN_SHA})


def test_the_pin_receipt_of_a_pinned_project_is_bound(bc, reg, bp):
    reg.write({"theme": "dark"}, "bootstrap")
    assert bp.pin("proj", "next", 0) == ("", 1)
    got = bc.preview("proj", "next", _mirror_answer())
    assert got["ok"], got
    pv = got["preview"]
    assert pv["project"] == "proj"
    assert pv["pin"] == {"state": "pinned", "branch": "next", "revision": 1}
    assert pv["heads"] == _heads()
    assert pv["source_heads"] == {"main": MAIN_SHA}
    assert pv["chosen"] == {"ref": "next", "name": "next", "sha": NEXT_SHA, "on_source": False}
    assert len(pv["digest"]) == 16
    got2 = bc.preview("proj", "next", _mirror_answer())
    assert got2["preview"]["digest"] == pv["digest"], "the same inputs are the same preview"


def test_an_unpinned_project_carries_its_receipt_and_no_pin(bc, reg, bp):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bc.preview("proj", "main", _mirror_answer())
    assert got["ok"], got
    assert got["preview"]["pin"] == {"state": "unpinned", "branch": "", "revision": 0}
    assert got["preview"]["chosen"] == {"ref": "main", "name": "main", "sha": MAIN_SHA, "on_source": True}
    got_none = bc.preview("proj", "", _mirror_answer())
    assert got_none["ok"] and got_none["preview"]["chosen"] is None


def test_a_preview_carried_past_an_unpin_reads_as_moved(bc, reg, bp):
    """The ABA receipt: the revision in the digest is the store's. An unpin bumps it, so a preview taken before
    cannot be re-confirmed after - and neither can a re-pin back onto the remembered revision."""
    reg.write({"theme": "dark"}, "bootstrap")
    assert bp.pin("proj", "next", 0) == ("", 1)
    before = bc.preview("proj", "next", _mirror_answer())["preview"]["digest"]
    assert bp.unpin("proj", 1) == ("", 2)
    after_unpin = bc.preview("proj", "next", _mirror_answer())
    assert after_unpin["ok"] and after_unpin["preview"]["pin"]["revision"] == 2
    assert after_unpin["preview"]["digest"] != before
    assert bp.pin("proj", "next", 2) == ("", 3)
    assert bc.preview("proj", "next", _mirror_answer())["preview"]["digest"] not in (before, after_unpin["preview"]["digest"])


def test_a_digest_moves_with_the_heads_and_the_choice(bc, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bc.preview("proj", "main", _mirror_answer())["preview"]
    assert got["digest"] != bc.preview("proj", "next", _mirror_answer())["preview"]["digest"], "the chosen moves the digest"
    assert got["digest"] != bc.preview("proj", "main", _mirror_answer({"main": "c3" * 20}))["preview"]["digest"], "a head moving moves the digest"
    assert got["digest"] != bc.preview("proj", "main", _mirror_answer({"main": "d4" * 20, "next": NEXT_SHA}))["preview"]["digest"]
    assert got["digest"] != bc.preview("proj", "main", _mirror_answer(source={"kind": "git", "from": "mirror", "branch": "main", "id": "other"}))["preview"]["digest"]


def test_selected_binds_a_branch_to_its_exact_head(bc):
    chosen, code = bc.selected(_heads(), {"main": MAIN_SHA}, "main")
    assert code == "" and chosen == {"ref": "main", "name": "main", "sha": MAIN_SHA, "on_source": True}
    chosen, code = bc.selected(_heads(), None, "next")
    assert code == "" and chosen["name"] == "next" and chosen["on_source"] is None
    assert bc.selected(_heads(), None, "") == (None, "")
    assert bc.selected(_heads(), None, "  ") == (None, ""), "blank is no choice, not a refusal"


def test_selected_maps_an_exact_sha_to_exactly_one_head(bc):
    chosen, code = bc.selected(_heads(), None, NEXT_SHA.upper())
    assert code == "" and chosen["name"] == "next" and chosen["sha"] == NEXT_SHA, "a commit is a branch's tip only at one head"
    two = {"m1": NEXT_SHA, "m2": NEXT_SHA}
    assert bc.selected(two, None, NEXT_SHA) == (None, bc.AMBIGUOUS), "two heads at one commit: ambiguous"
    assert bc.selected(_heads(), None, "c3" * 20) == (None, bc.NOT_A_HEAD), "a commit that is no head's tip is not a selectable base"


def test_selected_refuses_a_name_that_is_not_a_head_or_a_branch(bc):
    assert bc.selected(_heads(), None, "future") == (None, bc.NOT_A_HEAD)
    for bad in ("foo bar", "-r", "x.lock", "next.lock", "a/b//c", ""):
        assert bc.selected(_heads(), None, bad) == (None, bc.BAD_REF if bad else ""), bad
    assert bc.selected(_heads(), None, "deadbeef") == (None, bc.NOT_A_HEAD), "an abbreviation is a name, and no head carries it"


def test_the_door_refusal_is_propagated_not_guessed(bc, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    for answer, code in (
            (_answer(ok=False, refused="unattested", problems=["the source did not answer"]), "unattested"),
            (_answer(ok=False, refused="no_repo"), "no_repo"),
            (_answer(ok=False), "no_door"),
            (None, "no_door"),
            ("not a dict", "no_door"),
            (42, "no_door"),
    ):
        got = bc.preview("proj", "next", answer)
        assert got["ok"] is False and got["refused"] == code, (answer, got)


def test_an_answer_for_another_project_never_binds(bc, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    got = bc.preview("proj", "next", _answer(project="other"))
    assert got == {"ok": False, "refused": "no_project", "problems": ["the answer is for another project"]}
    assert bc.preview("proj bad key", "next", _answer())["refused"] == "no_project"
    assert bc.preview("", "next", _answer())["refused"] == "no_project"


def test_an_unattested_or_malformed_attestation_never_reads_as_heads(bc, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    for answer in (
            _answer(heads="not a dict"),
            _answer(heads={"main": "short"}),
            _answer(heads={"": MAIN_SHA}),
            _answer(heads={"main": MAIN_SHA, "next": None}),
            _answer(source_heads="not a dict"),
            _answer(source_heads={"main": "nope"}),
            _answer(top_level=""),
            _answer(common_dir=None),
    ):
        got = bc.preview("proj", "next", answer)
        assert got["ok"] is False and got["refused"] == "no_door", (answer, got)


def test_a_source_the_host_still_names_by_its_material_is_not_bound(bc, reg):
    """The app host attests a fingerprint, not the naming: an answer that still carries a URL, a credential's name or a
    mirror name is refused, not digested - the digest is the only thing that may know what the source was."""
    reg.write({"theme": "dark"}, "bootstrap")
    for source in ({"kind": "git", "from": "url", "branch": "main", "url": "https://example.com/x.git"},
                   {"kind": "git", "from": "url", "branch": "main", "cred": "git-example.com-bob"},
                   {"kind": "git", "from": "mirror", "branch": "main", "mirror": "proj-mirror"},
                   {"kind": "local", "token": "not-one-this-should-ever-see"}):
        got = bc.preview("proj", "next", _mirror_answer(source=source))
        assert got["ok"] is False and got["refused"] == "no_door", (source, got)
    assert bc.preview("proj", "next", _mirror_answer(source={"kind": "git", "from": "url", "branch": "main", "id": "ab"}))["ok"] is True


def test_only_an_exact_object_id_is_a_commit_choice(bc):
    """An abbreviation, or any hex length that is not 40 or 64, is a name - and no head carries it."""
    assert bc.selected(_heads(), None, MAIN_SHA[:20]) == (None, bc.NOT_A_HEAD)
    for length in (39, 41, 63, 65):
        assert bc.selected(_heads(), None, "a" * length) == (None, bc.NOT_A_HEAD), length
    assert bc.selected(_heads(), None, "a" * 40) == (None, bc.NOT_A_HEAD)


def test_a_store_that_reads_damaged_never_reads_as_unpinned(bc, reg, bp):
    path = conftest.registry_store()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    reg.write({"theme": "dark"}, "bootstrap")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{ not json")
    assert bc.preview("proj", "next", _mirror_answer())["refused"] == "unreadable"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"base_pins": ["not", "a", "dict"]}, fh)
    assert bc.preview("proj", "next", _mirror_answer())["refused"] == "unreadable"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"base_pins": {"proj": {"branch": "next"}}}, fh)
    assert bc.preview("proj", "next", _mirror_answer())["refused"] == "unreadable", "a malformed record is not an unpinned project"
