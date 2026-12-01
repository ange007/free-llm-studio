"""The packs, demo, project, new-project and sync POST routes live in `rigcore.panel.routes_projects` (2026-11-21), moved out of `do_POST` unchanged:
each path is in `routes.ROUTES`, and each one's refusal answers the status and the error text the branch answered before the move (a fake request handler).
What a raised demo keeps in `demos_known` is walked the same way (2026-11-30): a published port first, the zone's
name second - this demo's own name, exactly as printed - both decided on the parsed host and port of the addresses
the application host printed."""
import sys

import conftest

PATHS = ("/api/packs", "/api/dash/demo", "/api/dash/project", "/api/dash/new-project", "/api/sync")


class Ctx:
    secure = False
    headers = {}

    def __init__(self):
        self.said = []

    def auth_needs_tls(self):
        return False

    def _json(self, body, status=200, **kwargs):
        self.said.append((body, status))


def _routes(tmp_path):
    """The route table of the review-server just loaded: loading it binds the panel's globals the handlers read (and replaces the rigcore modules)."""
    rs = conftest.load_review_server(tmp_path)
    return rs, sys.modules["rigcore.panel.routes"]


def _ask(tmp_path, path, data, **module_missing):
    rs, routes = _routes(tmp_path)
    for name, value in module_missing.items():
        setattr(rs, name, value)
    ctx = Ctx()
    routes.ROUTES[path](ctx, data, {})
    assert len(ctx.said) == 1
    return ctx.said[0]


def test_every_projects_path_is_in_the_route_table(tmp_path):
    assert set(PATHS) <= set(_routes(tmp_path)[1].ROUTES)


def test_packs_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/packs", {}, _rigcore_packforms=None, RIGCORE_PACKFORMS_WHY="gone") == (
        {"ok": False, "error": "rigcore.panel.packforms is not installed on this host: gone"}, 501)


def test_demo_refuses_a_bad_name_a_bad_kind_and_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/demo", {"action": "up", "name": "bad name!"}) == ({"ok": False, "error": "bad demo name"}, 400)
    assert _ask(tmp_path, "/api/dash/demo", {"action": "up", "name": "shop", "kind": "ruby"}) == (
        {"ok": False, "error": "kind must be static or php"}, 400)
    assert _ask(tmp_path, "/api/dash/demo", {"action": "sideways", "name": "shop"}) == ({"ok": False, "error": "action must be up or down"}, 400)


PORT = "http://198.51.100.10:8080"       # an RFC 5737 documentation address, never a real rig's
# A rig that named its own zones, with the documentation values the rig.conf drill used: which zone a
# demo lives in is a setting, so the route is walked with zones of its own rather than a host's.
DEV_ZONE, DEMO_ZONE = "testtld", "testdemo.example"
ZONES = {"DEV_DOMAIN": DEV_ZONE, "DEMO_DOMAIN": DEMO_ZONE}


def _new_app_output(zone, demo_zone, name="demo1", port=PORT):
    """The `URL:` lines `sk-run-newapp.sh` prints at the end of a successful `new-app` (its lines
    245-249): the wildcard name in `DEV_DOMAIN`, the published port, and the mDNS name in
    `DEMO_DOMAIN` - the last one only when the mDNS name was claimed."""
    return ("URL: http://%s.%s   (through Traefik, wherever *.%s resolves to this host)\n"
            "URL: %s   (the published port, no name needed)\n"
            "URL: http://%s.%s   (mDNS)\n"
            % (name, zone, zone, port, name[:-5] if name.endswith("-demo") else name, demo_zone))


def _demo_up(tmp_path, monkeypatch, output, name="demo1", **zones):
    """One `demo up` the application host answered with `output`: a fake `mcp_call` (no network, no
    app host), and the row the route kept is read back out of the panel's own demo store."""
    for zone, value in zones.items():
        monkeypatch.setenv(zone, value)
    rs, routes = _routes(tmp_path)
    rs.mcp_call = lambda tool, arguments, timeout=900: {"ok": True, "output": output}
    ctx = Ctx()
    routes.ROUTES["/api/dash/demo"](ctx, {"action": "up", "name": name, "subdir": "build", "kind": "static"}, {})
    assert len(ctx.said) == 1
    body, status = ctx.said[0]
    assert (body.get("ok"), status) == (True, 200)
    return rs.demos_known()[name]


def test_demo_up_keeps_the_published_port_first_and_the_zones_name_second(tmp_path, monkeypatch):
    """The published port is the address that works from any machine, so it stays `url`; the zone's
    name is the alternate - the two doors are settings, so a rig that named its own zones is read
    exactly the way the one that left them alone is."""
    row = _demo_up(tmp_path, monkeypatch, _new_app_output(DEV_ZONE, DEMO_ZONE), **ZONES)
    assert (row["url"], row["url_alt"]) == (PORT, "http://demo1.testtld")


def test_demo_up_takes_the_mdns_name_from_the_configured_demo_zone(tmp_path, monkeypatch):
    """A host that printed no wildcard name (the port and the mDNS one only) still keeps a name: the
    mDNS address in the zone this rig configured. `sk-run` prints `<name-minus-demo>.DEMO_DOMAIN`, so
    a rig that named its own zone is not answered by a `.demo.local` literal."""
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://198.51.100.10:8080   (the published port, no name needed)\n"
                   "URL: http://demo1.testdemo.example   (mDNS)\n",
                   **ZONES)
    assert (row["url"], row["url_alt"]) == (PORT, "http://demo1.testdemo.example")


def test_demo_up_keeps_only_this_demos_name_in_its_zone(tmp_path, monkeypatch):
    """`new-app` prints this demo's two names and no other address in its zones: another demo's name
    that merely sits in the same zone - or this demo's own name without the mDNS suffix removed - is
    not its address, even when that line is printed first."""
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://other-demo.testtld   (another demo's name in the same zone)\n"
                   "URL: http://198.51.100.10:8080   (the published port, no name needed)\n"
                   "URL: http://shop-demo.testtld   (through Traefik, wherever *.testtld resolves to this host)\n",
                   name="shop-demo", **ZONES)
    assert (row["url"], row["url_alt"]) == (PORT, "http://shop-demo.testtld")
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://198.51.100.10:8080   (the published port, no name needed)\n"
                   "URL: http://shop-demo.testdemo.example   (the -demo suffix is not in the mDNS name)\n"
                   "URL: http://shop.testdemo.example   (mDNS)\n",
                   name="shop-demo", **ZONES)
    assert (row["url"], row["url_alt"]) == (PORT, "http://shop.testdemo.example")


def test_demo_up_reads_the_host_and_the_port_never_a_substring(tmp_path, monkeypatch):
    """A name that merely contains the zone is not the zone: the lookalike is not kept as the
    alternate, and the port that was really published stays the address."""
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://demo1.testtld.example   (a name that only looks like the zone)\n"
                   "URL: http://198.51.100.10:8401   (the published port, no name needed)\n",
                   **ZONES)
    assert (row["url"], row["url_alt"]) == ("http://198.51.100.10:8401", "")


def test_demo_up_reads_the_published_port_not_digits_out_of_a_path(tmp_path, monkeypatch):
    """Digits after a colon inside a path are not a published port: the port the host really
    published is the address that is kept, not the line the substring happened to match."""
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://198.51.100.10/dir:8080   (digits after a colon inside a path)\n"
                   "URL: http://198.51.100.10:8401   (the published port, no name needed)\n",
                   **ZONES)
    assert (row["url"], row["url_alt"]) == ("http://198.51.100.10:8401", "")


def test_demo_up_survives_a_url_the_host_printed_malformed(tmp_path, monkeypatch):
    """A line that does not parse - an unbalanced `[`, a port that is not a number - costs the row
    nothing rather than a 500, and an answer with nothing usable in it keeps the zone's own name."""
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://[oops   (a bracket that never closes)\n"
                   "URL: http://198.51.100.10:notaport   (a port that is not a number)\n"
                   "URL: http://198.51.100.10:8080   (the published port, no name needed)\n"
                   "URL: http://demo1.testtld   (through Traefik, wherever *.testtld resolves to this host)\n",
                   **ZONES)
    assert (row["url"], row["url_alt"]) == (PORT, "http://demo1.testtld")
    row = _demo_up(tmp_path, monkeypatch,
                   "URL: http://[oops   (and nothing else printed)\n",
                   name="demo2", **ZONES)
    assert (row["url"], row["url_alt"]) == ("http://demo2.testtld", "")


def test_project_refuses_an_unknown_action(tmp_path):
    assert _ask(tmp_path, "/api/dash/project", {"action": "bogus"}) == (
        {"ok": False, "error": "action must be hold, release, automerge_reset or to_base"}, 400)


def test_new_project_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/dash/new-project", {}, _rigcore_projectnew=None, RIGCORE_CONTROLS_WHY="gone") == (
        {"ok": False, "error": "this rigcore release cannot create a project: gone"}, 501)


def test_sync_without_its_module_says_so_with_a_501(tmp_path):
    assert _ask(tmp_path, "/api/sync", {}, _rigcore_projsync=None, RIGCORE_PROJSYNC_WHY="gone") == (
        {"ok": False, "error": "rigcore.panel.projsync is not installed on this host: gone"}, 501)
