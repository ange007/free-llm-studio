"""The owner's base-branch selection, `POST /api/base-pin` (rigcore.panel.basepinsel, design 2026-11-27, project base
branch and sync health): the `preview` the projects page reads (the app host's attested heads, the pin's receipt, the
gate's state - nothing written) and the `apply` that is the one write (the pin, through `rigcore.common.branchapply`,
only while `base_pin_enforce` is on).

Each test names the failure it catches: a release without the panel module answers 501 on its route, an action that is
not preview or apply is a 400, an empty project is a 404 and the host is never asked, a door that does not answer holds
with no_door, a refusal the app host makes on its own passes through with its own code and its own sentence, a ref that
is not one of the heads the host read is a 400, an unreadable pin store holds (a preview cannot claim a revision), an
apply with the gate off is refused before the host is asked, an apply with no branch chosen is refused, a selection lands
as exactly one compare-and-set the store's own reader reads back, a stale digest is refused before the census is read,
an unreadable or unattested census holds, and a room whose old-policy work can still land holds the pin.

The route is walked with a fake request handler, the way `tests/test_panel_routes_projects_2026_11_21.py` walks the
routes the move out of `do_POST` left: loading the review-server binds the panel's globals the handler reads, and the
panel module's seams (the host door, the census, the gate) are the ones `rigcore.panel.basepinsel` resolves at call
time, so a test hands in its own. Every test points the settings registry at its own file (conftest's autouse fixture)
and the policy lock's lease root at its own tmp, never the host's store or projects root; no test touches the tree, a
mirror or the app host.
"""
import sys

import pytest

import conftest

PATH = "/api/base-pin"
PROJECT = "demo-proj"
MAIN_SHA = "c3" * 20
DEV_SHA = "d4" * 20
CID_A = "00000000-0000-0000-0000-00000000000a"


class Ctx:
    secure = False
    headers = {}

    def __init__(self):
        self.said = []

    def auth_needs_tls(self):
        return False

    def _json(self, body, status=200, **kwargs):
        self.said.append((body, status))


@pytest.fixture(autouse=True)
def _the_policy_lease_root(tmp_path, monkeypatch):
    """`apply_selection` holds the project's policy lock, whose lease lives under the projects root
    (`rigcore.common.policylock`): that root is this test's tmp, never the host's default."""
    monkeypatch.setenv("PROJECTS_ROOT", str(tmp_path / "projects"))


@pytest.fixture
def reg():
    return conftest.registry()


@pytest.fixture
def rig(tmp_path):
    """(rs, routes, basepinsel): the review-server just loaded, its route table, and the basepinsel it imported."""
    rs = conftest.load_review_server(tmp_path)
    return rs, sys.modules["rigcore.panel.routes"], sys.modules["rigcore.panel.basepinsel"]


def _answer(project=PROJECT, heads=None, source_heads=None, ok=True, refused=None, problems=None):
    if ok:
        return {"ok": True, "project": project, "source": {"kind": "local"},
                "top_level": "/srv/projects/" + project, "common_dir": "/srv/projects/" + project + "/.git",
                "heads": heads if heads is not None else {"main": MAIN_SHA, "dev": DEV_SHA},
                "source_heads": source_heads}
    return {"ok": False, "refused": refused, "problems": problems or []}


def _ask(monkeypatch, rig, data, host=None, census=None, enforce=False):
    """One `POST /api/base-pin` through the route table with the panel module's seams handed in. `host` is the app
    host's answer (None: the door does not answer at all); `census` its rows, or an exception to raise. Returns
    (the body, the status, what was asked)."""
    rs, routes, sel = rig
    asked = {"host": 0, "census": 0}

    def _host(project):
        asked["host"] += 1
        return host

    census_rows = [] if census is None else census

    def _census():
        asked["census"] += 1
        if isinstance(census_rows, Exception):
            raise census_rows
        return census_rows

    monkeypatch.setattr(sel, "host_answer", _host)
    monkeypatch.setattr(sel, "census", _census)
    monkeypatch.setattr(sys.modules["rigcore.common.config"], "base_pin_enforce", lambda: enforce)
    ctx = Ctx()
    routes.ROUTES[PATH](ctx, data, {})
    assert len(ctx.said) == 1
    body, status = ctx.said[0]
    return body, status, asked


def _refusal(body, status, code, asked=None, census_read=None, host_asked=None):
    """The shape of a refusal this door answers, and what a refusal may not have done."""
    assert body.get("ok") is False and body.get("code") == code and status == code_status(code), (body, status)
    # a sentence that is a bare catalogue id is a catalogue the release lost a key from
    assert body.get("error") and not str(body["error"]).startswith("panel."), body
    if asked is not None:
        if census_read is not None:
            assert (asked["census"] > 0) is census_read, asked
        if host_asked is not None:
            assert (asked["host"] > 0) is host_asked, asked
    return body, status


def code_status(code):
    # the door's own table, restated here so a test that expected a held answer does not pass on an "accepted" one
    return {"no_project": 404, "bad_ref": 400, "not_a_head": 400, "ambiguous": 400, "no_chosen": 400,
            "no_door": 503, "no_repo": 503, "unattested": 503, "unreadable": 503, "no_census": 503,
            "rooms_open": 409, "stale": 409, "cas_refused": 409, "lock_busy": 409,
            "gate_off": 409, "host_refused": 409}[code]


def _preview_digest(monkeypatch, rig, reg, ref="", enforce=False, host=None):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ref},
                                host=host if host is not None else _answer(), enforce=enforce)
    assert body.get("ok") is True and status == 200, body
    return body


def test_the_base_pin_path_is_in_the_route_table(rig):
    assert PATH in rig[1].ROUTES


def test_without_its_module_the_route_says_501(monkeypatch, rig):
    routes, _sel = rig[1], rig[2]
    # the route reads the owner module it imported, not review-server's own guarded global: set both halves of its
    # guard without the attribute-has-to-exist check
    routes_projects = sys.modules["rigcore.panel.routes_projects"]
    monkeypatch.setattr(routes_projects, "_basepinsel", None)
    monkeypatch.setattr(routes_projects, "RIGCORE_BASEPINESEL_WHY", "gone", raising=False)
    ctx = Ctx()
    routes.ROUTES[PATH](ctx, {"action": "preview", "project": PROJECT}, {})
    assert ctx.said == [({"ok": False,
                          "error": "rigcore.panel.basepinsel is not installed on this host: gone"}, 501)], ctx.said


def test_an_action_that_is_not_preview_or_apply_is_a_400(monkeypatch, rig):
    body, status, asked = _ask(monkeypatch, rig, {"action": "sideways", "project": PROJECT},
                               host=_answer())
    assert body == {"ok": False, "error": "action must be preview or apply"} and status == 400, (body, status)
    assert asked == {"host": 0, "census": 0}, "an unknown action asks nothing"


def test_an_empty_project_is_a_404_and_the_host_is_not_asked(monkeypatch, rig):
    body, status, asked = _ask(monkeypatch, rig, {"action": "preview", "project": "  "}, host=_answer())
    _refusal(body, status, "no_project", asked, host_asked=False)


def test_a_preview_reads_the_heads_and_the_pin_and_says_the_gate(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ""},
                               host=_answer(), enforce=False)
    assert status == 200 and body.get("ok") is True, (body, status)
    preview = body["preview"]
    assert preview["pin"] == {"state": "unpinned", "branch": "", "revision": 0}, "a clean store is confirmed unpinned"
    assert preview["heads"] == {"main": MAIN_SHA, "dev": DEV_SHA}, "the exact heads the host attested"
    assert preview["chosen"] is None, "an empty ref previews the project as it stands: no branch chosen"
    assert body["enforced"] is False, "the gate is off by default, and the preview says so"
    assert body["project"] == PROJECT
    assert asked["host"] == 1 and asked["census"] == 0, "a preview asks the host once and reads no census"


def test_a_preview_says_the_gate_the_other_way(monkeypatch, rig, reg):
    body = _preview_digest(monkeypatch, rig, reg, enforce=True)
    assert body["enforced"] is True


def test_a_preview_says_no_door_when_the_host_does_not_answer(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ""}, host=None)
    _refusal(body, status, "no_door", asked, host_asked=True)


@pytest.mark.parametrize("refused, status", [("no_project", 404), ("no_repo", 503), ("unattested", 503)])
def test_a_refusal_the_host_makes_passes_through_its_code_and_its_sentence(monkeypatch, rig, reg, refused, status):
    reg.write({"theme": "dark"}, "bootstrap")
    host = _answer(ok=False, refused=refused, problems=["the registry has no project demo-proj"])
    body, got, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ""}, host=host)
    assert got == status and body.get("ok") is False and body.get("code") == refused, (body, got)
    assert body["error"] == "the registry has no project demo-proj", \
        "the words the host wrote for this tree are passed through, not reworded"


def test_a_host_code_this_door_does_not_name_holds_as_refused(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    host = _answer(ok=False, refused="alien", problems=["something the host decided on its own"])
    body, status, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ""}, host=host)
    _refusal(body, status, "host_refused")
    assert status in (409, 503), "an unknown refusal holds, and never reads as accepted"


def test_a_preview_of_a_ref_that_is_not_a_head_is_a_400(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": "gone"},
                                host=_answer())
    _refusal(body, status, "not_a_head")


def test_a_preview_of_a_name_the_store_would_not_take_is_a_400(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": "bad ref!"},
                                host=_answer())
    _refusal(body, status, "bad_ref")


def test_a_preview_refuses_an_unreadable_store(monkeypatch, rig):
    # no store file at all: the reader fails closed, and a preview cannot claim a revision it cannot read
    body, status, _asked = _ask(monkeypatch, rig, {"action": "preview", "project": PROJECT, "ref": ""},
                                host=_answer())
    _refusal(body, status, "unreadable")


def test_an_apply_refuses_when_the_gate_is_off_and_never_asks_the_host(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev", "digest": "anything"},
                               host=_answer(), enforce=False)
    _refusal(body, status, "gate_off", asked, host_asked=False, census_read=False)


def test_an_apply_with_no_branch_chosen_is_refused(monkeypatch, rig, reg):
    # the digest is the empty-ref preview's own: with a made-up one the refusal would be stale, not no_chosen
    body = _preview_digest(monkeypatch, rig, reg, ref="", enforce=True)
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "",
                                "digest": body["preview"]["digest"]},
                               host=_answer(), enforce=True)
    _refusal(body, status, "no_chosen", asked, census_read=False)


def test_an_apply_with_the_host_door_down_is_a_no_door(monkeypatch, rig, reg):
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev", "digest": "anything"},
                               host=None, enforce=True)
    _refusal(body, status, "no_door", asked, host_asked=True, census_read=False)


def test_an_apply_pins_the_branch_and_says_the_receipt(monkeypatch, rig, reg):
    import rigcore.common.basepinstore as bs
    body = _preview_digest(monkeypatch, rig, reg, ref="dev", enforce=True)
    digest = body["preview"]["digest"]
    assert body["preview"]["chosen"] == {"ref": "dev", "name": "dev", "sha": DEV_SHA, "on_source": None}, body
    body, status, asked = _ask(monkeypatch, rig, {"action": "apply", "project": PROJECT, "ref": "dev", "digest": digest},
                               host=_answer(), enforce=True)
    assert status == 200 and body == {"ok": True, "project": PROJECT, "branch": "dev", "revision": 1, "digest": digest}, \
        (body, status)
    assert asked["host"] >= 1 and asked["census"] == 1, "the apply reads the census once, under the lock"
    assert bs.read_pin(PROJECT) == ("pinned", {"project": PROJECT, "branch": "dev", "revision": 1}), \
        "the one write is the pin, and the store's own reader reads it back"


def test_a_stale_digest_is_refused_before_the_census_is_read(monkeypatch, rig, reg):
    import rigcore.common.basepinstore as bs
    reg.write({"theme": "dark"}, "bootstrap")
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev", "digest": "not-the-digest"},
                               host=_answer(), enforce=True)
    _refusal(body, status, "stale", asked, census_read=False)
    assert bs.read_pin(PROJECT) == ("unpinned", {"project": PROJECT, "revision": 0}), "a refusal writes nothing"


def test_an_unreadable_census_holds_the_pin(monkeypatch, rig, reg):
    import rigcore.common.basepinstore as bs
    body = _preview_digest(monkeypatch, rig, reg, ref="dev", enforce=True)
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev",
                                "digest": body["preview"]["digest"]},
                               host=_answer(), census=RuntimeError("the census did not read"), enforce=True)
    _refusal(body, status, "no_census", asked, census_read=True)
    assert bs.read_pin(PROJECT) == ("unpinned", {"project": PROJECT, "revision": 0}), "a refusal writes nothing"


def test_a_census_row_that_does_not_attest_holds_the_pin(monkeypatch, rig, reg):
    # a row that names neither its room's verdict nor its project is not read as either answer: the census is refused
    import rigcore.common.basepinstore as bs
    body = _preview_digest(monkeypatch, rig, reg, ref="dev", enforce=True)
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev",
                                "digest": body["preview"]["digest"]},
                               host=_answer(), census=[{"cid": CID_A}], enforce=True)
    _refusal(body, status, "no_census", asked, census_read=True)
    assert bs.read_pin(PROJECT) == ("unpinned", {"project": PROJECT, "revision": 0}), "a refusal writes nothing"


def test_a_room_that_can_still_land_holds_the_pin(monkeypatch, rig, reg):
    import rigcore.common.basepinstore as bs
    body = _preview_digest(monkeypatch, rig, reg, ref="dev", enforce=True)
    rows = [{"cid": CID_A, "project": PROJECT, "can_land": True},
            {"cid": CID_A.replace("0a", "0b"), "project": "some-other", "can_land": True}]
    body, status, asked = _ask(monkeypatch, rig,
                               {"action": "apply", "project": PROJECT, "ref": "dev",
                                "digest": body["preview"]["digest"]},
                               host=_answer(), census=rows, enforce=True)
    _refusal(body, status, "rooms_open", asked, census_read=True)
    assert bs.read_pin(PROJECT) == ("unpinned", {"project": PROJECT, "revision": 0}), "a refusal writes nothing"


def test_rooms_of_another_project_do_not_hold_the_pin(monkeypatch, rig, reg):
    body = _preview_digest(monkeypatch, rig, reg, ref="dev", enforce=True)
    rows = [{"cid": CID_A, "project": "some-other", "can_land": True},
            {"cid": CID_A.replace("0a", "0b"), "project": PROJECT, "can_land": False}]
    body, status, _asked = _ask(monkeypatch, rig,
                                {"action": "apply", "project": PROJECT, "ref": "dev",
                                 "digest": body["preview"]["digest"]},
                                host=_answer(), census=rows, enforce=True)
    assert status == 200 and body.get("ok") is True and body["branch"] == "dev", (body, status)
