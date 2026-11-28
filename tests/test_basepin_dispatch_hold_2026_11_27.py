"""`rigcore.dispatcher.eligibility`'s base pin hold (design 2026-11-27, project base branch and sync health): the fail-closed
eligibility of a PINNED project at the dispatch's own door. A room opened on a base the project's base pin policy does not
confirm would be cut, measured and merged against that base and then refused at the landing - a room spent on a refusal -
so the dispatcher asks the policy's own question (`rigcore.common.basepingate.gate`, the same gate the review's start and
the merge's landing ask at their own doors, not a copy of the dispatch's) read-only, on every pass, before the tree checks
that are more expensive than its store read: a pinned project whose base the fresh probe does not confirm - the pinned
branch not a ref of the project's canonical repository, or the pin state itself unreadable (a store that is missing,
corrupt or unreadable is never read as an unpinned project) - gets no new room, held like a broken base (category
`held`, code `base_pin`).

Asked only on a host that opted in (`BASE_PIN_ENFORCE`, read at call time through `rigcore.common.config.base_pin_enforce`,
off by default: the gate answers before the store is read, as it does for every other door). A confirmed UNPINNED project
dispatches exactly as before. The checkout's HEAD is not asked (the gate's own question - the room-time check of the
dispatch itself asks the room's own tree); the hold is asked afresh every pass, so it ends the moment the gate confirms
again - the checkout is back on the pinned base, or the pin is lifted (which bumps the revision and is detected at every
door). The panel's own preflight (`rigcore.panel.dispatching`) runs in a different process and keeps its own wording, as
every other door does.
"""
import json
import os
import shutil
import subprocess

import pytest

import conftest

PROJ = "proj"
BRANCH = "base"


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`pin`/`unpin` hold the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


def _git(root, *args):
    done = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, "git %s failed: %s" % (" ".join(args), done.stderr[:400])
    return done.stdout


def _repo(root, branch=BRANCH):
    """A project checkout with `branch` a ref holding one commit (HEAD elsewhere when told)."""
    os.makedirs(root, exist_ok=True)
    _git(root, "init", "-q", "-b", branch)
    with open(os.path.join(root, "file.txt"), "w", encoding="utf-8") as handle:
        handle.write("base\n")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "the base")
    return root


def _store_path():
    return conftest.registry_store()


def _good_store():
    conftest.registry().write({"theme": "dark"}, "bootstrap")


def _corrupt_store():
    path = _store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write('{"base_pins')


def _raw():
    with open(_store_path(), encoding="utf-8") as handle:
        return json.load(handle)


def _bp():
    import rigcore.common.basepinstore as module
    return module


def _pin():
    err, rev = _bp().pin(PROJ, BRANCH, 0)
    assert err == "", (err, rev)
    return rev


# ------------------------------------------------------------------------------------------------ the door itself, off by default

def test_off_the_gate_is_not_even_opened_and_no_store_is_read(autodispatch, tmp_path, monkeypatch):
    root = tmp_path / "trees"
    (root / PROJ).mkdir(parents=True)
    autodispatch.PROJECTS_ROOT = str(root)
    monkeypatch.delenv("BASE_PIN_ENFORCE", raising=False)
    assert autodispatch.base_pin_hold(PROJ) == "", "off: the legacy base resolution runs exactly as before"
    assert not os.path.exists(_store_path()), "off: the store is not read and not created"


def test_on_a_confirmed_unpinned_project_dispatches_exactly_as_before(autodispatch, tmp_path, monkeypatch):
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    (root / PROJ).mkdir(parents=True)
    autodispatch.PROJECTS_ROOT = str(root)
    _good_store()
    assert _bp().read_pin(PROJ) == (_bp().UNPINNED, {"project": PROJ, "revision": 0})
    before = _raw()
    assert autodispatch.base_pin_hold(PROJ) == "", "confirmed unpinned: no policy to hold"
    assert _raw() == before, "the hold asks read-only: the store is not written"


# ------------------------------------------------------------------------------------------------ on, fail-closed

def test_a_pinned_project_whose_base_is_in_place_is_not_held(autodispatch, tmp_path, monkeypatch):
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    _repo(str(root / PROJ))
    autodispatch.PROJECTS_ROOT = str(root)
    _good_store()
    _pin()
    assert autodispatch.base_pin_hold(PROJ) == "", "the pinned branch is a ref of the canonical repository: the base is confirmed"


def test_a_pinned_project_is_held_while_the_pinned_branch_is_not_a_ref(autodispatch, tmp_path, monkeypatch):
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    _repo(str(root / PROJ))
    _git(str(root / PROJ), "-c", "user.name=t", "-c", "user.email=t@t", "checkout", "-q", "-b", "other")
    _git(str(root / PROJ), "branch", "-D", BRANCH)
    autodispatch.PROJECTS_ROOT = str(root)
    _good_store()
    _pin()
    why = autodispatch.base_pin_hold(PROJ)
    assert why.startswith("its base pin does not confirm its base"), why
    assert autodispatch.hold_code(why) == "base_pin"
    # asked afresh every pass: the hold ends the moment the ref is back
    _git(str(root / PROJ), "-c", "user.name=t", "-c", "user.email=t@t", "branch", BRANCH, "other")
    assert autodispatch.base_pin_hold(PROJ) == ""


def test_a_pinned_project_whose_checkout_is_moved_is_not_held_here(autodispatch, tmp_path, monkeypatch):
    """The gate's own question never asks the checkout where HEAD sits (the room-time check asks the room's own tree):
    the pinned branch a ref of the canonical repository is enough, wherever the checkout stands."""
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    _repo(str(root / PROJ))
    _git(str(root / PROJ), "-c", "user.name=t", "-c", "user.email=t@t", "checkout", "-q", "-b", "spike")
    autodispatch.PROJECTS_ROOT = str(root)
    _good_store()
    _pin()
    assert autodispatch.base_pin_hold(PROJ) == ""


def test_a_store_that_cannot_be_read_holds_the_project_not_unpins_it(autodispatch, tmp_path, monkeypatch):
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    (root / PROJ).mkdir(parents=True)
    autodispatch.PROJECTS_ROOT = str(root)
    _good_store()
    _pin()
    _corrupt_store()
    why = autodispatch.base_pin_hold(PROJ)
    assert why.startswith("its base pin does not confirm its base") and "cannot be read" in why, why
    assert autodispatch.hold_code(why) == "base_pin"
    os.remove(_store_path())
    why = autodispatch.base_pin_hold(PROJ)
    assert why.startswith("its base pin does not confirm its base") and "cannot be read" in why, why


def test_a_pinned_project_gets_no_room_and_is_held_like_a_broken_base(autodispatch, tmp_path, monkeypatch):
    """The wiring: `project_usable` asks the hold before the tree checks, answers with the hold's own sentence and
    category `held` (a room is not opened, the project is not broken), and the panel reads the code from the sentence."""
    monkeypatch.setenv("BASE_PIN_ENFORCE", "1")
    root = tmp_path / "trees"
    (root / PROJ).mkdir(parents=True)
    autodispatch.PROJECTS_ROOT = str(root)
    autodispatch.GOAL_DIR = str(tmp_path / "goal")
    _good_store()
    _pin()
    usable, said, category = autodispatch.project_usable(PROJ, {}, {}, {}, {PROJ: {"level": "auto-merge"}})
    assert usable is False and category == "held", (usable, said, category)
    assert said.startswith("its base pin does not confirm its base"), said
    assert autodispatch.hold_code(said) == "base_pin"
    # the hold is what it is on every pass: a clean tree is not the question - the pinned branch must be a ref
    shutil.rmtree(str(root / PROJ))
    _repo(str(root / PROJ), branch="other")
    usable, said, category = autodispatch.project_usable(PROJ, {}, {}, {}, {PROJ: {"level": "auto-merge"}})
    assert usable is False and category == "held" and said.startswith("its base pin does not confirm its base"), (usable, said, category)


# ------------------------------------------------------------------------------------------------ the panel's line

def test_the_panel_says_the_pin_is_not_confirmed_and_how_to_lift_it():
    import rigcore.panel.holds as holds
    why = "its base pin does not confirm its base (the pinned base of proj is not in place): no room is opened until it does"
    line = holds.line("base_pin", why)
    assert line, "a code in the table always has a line, in the language in effect"
    assert holds.UNBLOCK["base_pin"], "a held project is never a dead end: the page says what lifts it"
