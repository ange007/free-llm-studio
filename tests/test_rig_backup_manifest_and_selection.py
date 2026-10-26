"""rig-backup: manifest parsing, file selection (include, exclude, depth, secret class) and live-conversation selection.

2026-10-05 design: docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md and the review next to it. Every state a rig component owns is
declared in /etc/rig-backup.d/<component>.toml; the tool names no host, guest id, project or table. Canvas rooms: only the LIVE conversations are kept
(the panel's own definition of live), without bash_events, and a live source that cannot be read fails the component instead of saving no rooms.
"""
import ast
import glob
import os

import pytest

import conftest

TOOL = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-backup"
MANIFESTS = conftest.REPO_ROOT + "/devtools-stacks/rig-backup.d"


@pytest.fixture
def rb(tmp_path):
    return conftest._load_module_from_path(TOOL, "rig_backup", {"RIG_BACKUP_CONFIG": str(tmp_path / "config.toml")})


def manifest(rb, body, name="x.toml"):
    return rb.parse_manifest('schema = 1\ncomponent = "demo"\n' + body, name)


# --------------------------------------------------------------------------- the manifest

def test_a_minimal_manifest_gets_its_defaults(rb):
    m = manifest(rb, '[[path]]\npath = "/etc/demo"\n')
    assert m["component"] == "demo"
    assert m["paths"][0] == {"path": "/etc/demo", "include": [], "exclude": [], "depth": None, "class": "state", "live": None}
    assert m["after"] == [] and m["dumps"] == [] and m["ignores"] == [] and m["versions"] == []
    assert m["restore"]["stop"] == [] and m["restore"]["note"] == []


@pytest.mark.parametrize("body, why", [
    ('schema = 2\ncomponent = "demo"\n', "schema"),
    ('schema = 1\ncomponent = "Bad Name"\n', "component"),
    ('schema = 1\ncomponent = "demo"\n[[path]]\npath = "relative/dir"\n', "absolute"),
    ('schema = 1\ncomponent = "demo"\n[[path]]\npath = "/x"\nclass = "history"\n', "class"),
    ('schema = 1\ncomponent = "demo"\n[[ignore]]\npath = "/x"\n', "reason"),
    ('schema = 1\ncomponent = "demo"\n[[dump]]\nname = "d"\nkind = "carrier-pigeon"\n', "kind"),
    ('schema = 1\ncomponent = "demo"\n[[dump]]\nname = "d"\nkind = "command"\nargv = "pg_dump x"\n', "argv"),
    ('schema = 1\ncomponent = "demo"\n[[dump]]\nname = "d"\nkind = "postgres"\n', "database"),
    ('schema = 1\ncomponent = "demo"\n[[dump]]\nname = "d"\nkind = "postgres"\ndatabase = "x"\nvia = "ssh:somewhere"\n', "via"),
    ('schema = 1\ncomponent = "demo"\n[[dump]]\nname = "d"\nkind = "sqlite"\npath = "rel.db"\n', "absolute"),
    ('schema = 1\ncomponent = "demo"\nversions = [[]]\n', "versions"),
    ('schema = 1\ncomponent = "demo"\n[[path]]\npath = "/x"\n[path.live]\nurl = "http://x"\n', "live"),
])
def test_a_bad_manifest_is_refused_with_the_reason(rb, body, why):
    with pytest.raises(rb.Refusal) as err:
        rb.parse_manifest(body, "bad.toml")
    assert why in str(err.value)


def test_the_new_fields_parse_ignore_after_globals_versions_restore(rb):
    m = manifest(rb, '''
after = ["gateway"]
versions = [["litellm-x", "--version"], ["uv", "tool", "list"]]
[[ignore]]
path = "/var/lib/docker"
reason = "images, re-pulled"
[[dump]]
name = "roles"
kind = "postgres"
globals = true
class = "secret"
restore = "manual"
restore_note = "psql -f it"
[restore]
stop = [["systemctl", "stop", "x"]]
before = [["/usr/local/bin/fixes"]]
verify_check = [["true"]]
note = ["install the recorded version first"]
''')
    assert m["after"] == ["gateway"]
    assert m["versions"] == [["litellm-x", "--version"], ["uv", "tool", "list"]]
    assert m["ignores"] == [{"path": "/var/lib/docker", "reason": "images, re-pulled"}]
    assert m["dumps"][0]["globals"] is True and m["dumps"][0]["restore"] == "manual" and m["dumps"][0]["class"] == "secret"
    assert m["restore"]["before"] == [["/usr/local/bin/fixes"]] and m["restore"]["note"] == ["install the recorded version first"]


def test_manifests_load_in_after_order_and_a_disabled_one_is_skipped(rb, tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "a.toml").write_text('schema = 1\ncomponent = "bridge"\nafter = ["canvas"]\n')
    (d / "b.toml").write_text('schema = 1\ncomponent = "canvas"\nafter = ["panel", "not-on-this-host"]\n')
    (d / "c.toml").write_text('schema = 1\ncomponent = "panel"\n')
    (d / "d.toml").write_text('schema = 1\ncomponent = "user-app"\nenabled = false\n')
    (d / "e.toml.example").write_text("not toml at all")
    assert [m["component"] for m in rb.load_manifests(str(d))] == ["panel", "canvas", "bridge"]


def test_a_cycle_and_a_duplicate_component_are_refused(rb, tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    (d / "a.toml").write_text('schema = 1\ncomponent = "a"\nafter = ["b"]\n')
    (d / "b.toml").write_text('schema = 1\ncomponent = "b"\nafter = ["a"]\n')
    with pytest.raises(rb.Refusal, match="cycle"):
        rb.load_manifests(str(d))
    (d / "b.toml").write_text('schema = 1\ncomponent = "a"\n')
    with pytest.raises(rb.Refusal, match="twice"):
        rb.load_manifests(str(d))


def test_every_shipped_manifest_parses_and_the_example_is_disabled(rb):
    shipped = sorted(glob.glob(MANIFESTS + "/*.toml"))
    assert {os.path.basename(p) for p in shipped} >= {"hypervisor.toml", "gateway.toml", "panel.toml", "canvas.toml", "canvas-rooms.toml", "bridge.toml",
                                                      "stacks.toml", "notify.toml", "app-host.toml"}
    for path in shipped:
        m = rb.parse_manifest(open(path, encoding="utf-8").read(), path)
        assert m["paths"] or m["dumps"], path
    example = open(MANIFESTS + "/user-kontrl.toml.example", encoding="utf-8").read()
    assert rb.parse_manifest(example, "example")["enabled"] is False
    assert not glob.glob(MANIFESTS + "/user-*.toml"), "user data is never shipped enabled"


def test_the_gateway_and_canvas_manifests_say_what_the_owner_decided(rb):
    gw = rb.parse_manifest(open(MANIFESTS + "/gateway.toml", encoding="utf-8").read(), "gateway")
    db = [d for d in gw["dumps"] if d["name"] == "litellm-db"][0]
    assert "LiteLLM_SpendLogs" in db["exclude_table_data"], "the spend log rows are not state worth a nightly"
    assert [d for d in gw["dumps"] if d.get("globals")] and gw["restore"]["before"], "roles first, then local patches, then the dump"
    assert gw["versions"], "the LiteLLM release is recorded in every snapshot"
    rooms = rb.parse_manifest(open(MANIFESTS + "/canvas-rooms.toml", encoding="utf-8").read(), "canvas-rooms")
    live = [p for p in rooms["paths"] if p["live"]]
    assert len(live) == 1 and live[0]["path"].endswith("agent-canvas/conversations")
    assert set(live[0]["live"]["statuses"]) >= {"running", "paused"}
    assert not [p for p in rooms["paths"] if "bash_events" in p["path"]], "bash_events is never a path"
    assert any("bash_events" in i["path"] for i in rooms["ignores"])


def test_the_gateway_manifest_keeps_every_registry_session_file_as_a_secret_not_only_opencodes(rb, tmp_path):
    """core/litellm/provider_map.fixed_session reads `<registry id>-session` beside the config: the manifest names the pattern, not a provider."""
    gw = rb.parse_manifest(open(MANIFESTS + "/gateway.toml", encoding="utf-8").read(), "gateway")
    for name in ("opencode-session", "another-session", "config.yaml", ".env"):
        (tmp_path / name).write_text("x")
    plain, secret = set(), set()
    for p in gw["paths"]:
        if p["path"] != "/etc/litellm":
            continue
        files, _missing = rb.select_files(dict(p, path=str(tmp_path)))
        (secret if p["class"] == "secret" else plain).update(os.path.basename(f) for f in files)
    assert {"opencode-session", "another-session", ".env"} <= secret and not {"opencode-session", "another-session", ".env"} & plain
    assert "config.yaml" in plain


def test_the_live_rooms_are_their_own_volatile_component_so_a_canvas_outage_keeps_the_secrets_in_the_nightly(rb):
    canvas = rb.parse_manifest(open(MANIFESTS + "/canvas.toml", encoding="utf-8").read(), "canvas")
    rooms = rb.parse_manifest(open(MANIFESTS + "/canvas-rooms.toml", encoding="utf-8").read(), "canvas-rooms")
    assert rooms["volatile"] is True and canvas["volatile"] is False, "only the rooms' size swings by design"
    assert rooms["after"] == ["canvas"] and not [p for p in canvas["paths"] if p["live"]]
    assert {p["path"] for p in canvas["paths"]} >= {"/root/.openhands-canvas/secrets.json", "/opt/stacks/agent-canvas/.env"}, "the pair stays together"
    assert not [p for p in canvas["paths"] if "conversations" in p["path"]]

    def down(url):
        raise OSError("canvas is down")
    plan = {e["component"]: e for e in rb.build_plan([canvas, rooms], live_fetch=down)}
    assert not plan["canvas"]["errors"], "an API outage must not stop secrets.json and its key from being saved"
    assert plan["canvas-rooms"]["errors"] and "unreadable" in plan["canvas-rooms"]["errors"][0]


def test_the_gateway_check_proves_liveliness_readiness_and_a_model_list_without_the_key_in_any_argument(rb, tmp_path):
    import http.server
    import threading
    gw = rb.parse_manifest(open(MANIFESTS + "/gateway.toml", encoding="utf-8").read(), "gateway")
    checks = gw["restore"]["check"]
    urls = [a for argv in checks for a in argv if a.startswith("http")]
    assert [u.rsplit("/", 1)[1] for u in urls if "/health/" in u] == ["liveliness", "readiness"]
    models = [argv for argv in checks if argv[0] == "python3"][0]
    code = models[2]
    assert "/v1/models" in code and "LITELLM_MASTER_KEY" in code and "/etc/litellm/.env" in code
    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen["auth"] = self.headers.get("Authorization")
            body = b'{"data": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}' if seen["auth"] == "Bearer sk-test" else b'{"data": []}'
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = tmp_path / ".env"
    env.write_text('OTHER=1\nLITELLM_MASTER_KEY="sk-test"\n')
    local = code.replace("http://127.0.0.1:4000", "http://127.0.0.1:%d" % server.server_port).replace("/etc/litellm/.env", str(env))
    import contextlib
    import io
    err = io.StringIO()
    with contextlib.redirect_stderr(err), pytest.raises(SystemExit) as done:
        exec(compile(local, "check", "exec"), {})
    server.shutdown()
    assert done.value.code == 0 and seen["auth"] == "Bearer sk-test" and "3 model groups" in err.getvalue()
    assert "sk-test" not in " ".join(models[:2])


def test_the_tool_names_no_host_guest_project_or_table(rb):
    """Strings and names in the CODE (not the docstrings, not the comments) carry no instance of this rig."""
    tree = ast.parse(open(TOOL, encoding="utf-8").read())
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(getattr(node.body[0], "value", None), ast.Constant):
            docstrings.add(id(node.body[0].value))
    words = ("litellm", "kontrl", "vicus", "serv1", "hypervisor", "gateway", "devtools", "apphost", "canvas", "openhands", "telegram",
             "review-server", "192.168", "mega-domains")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            for word in words:
                assert word not in node.value.lower(), "%r in the code: %r" % (word, node.value[:60])
        if isinstance(node, (ast.Name, ast.Attribute)):
            ident = node.id if isinstance(node, ast.Name) else node.attr
            assert not any(w in ident.lower() for w in words), ident


# --------------------------------------------------------------------------- selecting files

def tree(root, files):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


def sel(rb, root, **kw):
    entry = {"path": str(root), "include": [], "exclude": [], "depth": None, "class": "state", "live": None}
    entry.update(kw)
    files, missing = rb.select_files(entry, kw.get("_live"))
    return sorted(os.path.relpath(f, root).replace(os.sep, "/") for f in files), missing


def test_the_whole_directory_is_taken_minus_the_exclusions(rb, tmp_path):
    tree(tmp_path, {"a.json": "1", "b.json.bak-x": "1", "cache/c.txt": "1", "sub/d.txt": "1", "sub/__pycache__/e.pyc": "1",
                    "x.py": "1", ".git/HEAD": "1", "opencode-session": "tok"})
    got, missing = sel(rb, tmp_path, exclude=["*.bak*", "cache", "__pycache__", ".git", "*.py"])
    assert not missing
    assert got == ["a.json", "opencode-session", "sub/d.txt"], "a token without an extension must not be dropped by an include list"


def test_include_narrows_and_exclude_always_wins(rb, tmp_path):
    tree(tmp_path, {"a.json": "1", "b.txt": "1", "r/x.json": "1", "r/y.json.bak": "1"})
    assert sel(rb, tmp_path, include=["*.json"], exclude=["*.bak"])[0] == ["a.json", "r/x.json"]
    assert sel(rb, tmp_path, include=["r/**"])[0] == ["r/x.json", "r/y.json.bak"]
    assert sel(rb, tmp_path, include=["*.json"], exclude=["r"])[0] == ["a.json"]


def test_a_slash_pattern_is_anchored_and_a_bare_pattern_matches_any_component(rb, tmp_path):
    tree(tmp_path, {"keep/cache/x": "1", "cache/y": "1", "z/cache": "1"})
    assert sel(rb, tmp_path, exclude=["cache"])[0] == []
    assert sel(rb, tmp_path, exclude=["cache/**"])[0] == ["keep/cache/x", "z/cache"]


def test_depth_one_takes_only_the_files_directly_under_the_path(rb, tmp_path):
    tree(tmp_path, {"a": "1", "d/b": "1", "d/e/c": "1"})
    assert sel(rb, tmp_path, depth=1)[0] == ["a"]
    assert sel(rb, tmp_path, depth=2)[0] == ["a", "d/b"]


def test_a_single_file_path_and_a_missing_path(rb, tmp_path):
    f = tmp_path / "one.conf"
    f.write_text("x")
    entry = {"path": str(f), "include": [], "exclude": [], "depth": None, "class": "state", "live": None}
    assert rb.select_files(entry) == ([str(f)], False)
    entry["path"] = str(tmp_path / "gone")
    assert rb.select_files(entry) == ([], True)


def test_a_symlink_to_a_directory_is_kept_as_the_link_not_followed(rb, tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "f").write_text("1")
    os.symlink(str(tmp_path / "real"), str(tmp_path / "link"))
    got, _ = sel(rb, tmp_path)
    assert got == ["link", "real/f"]


def test_an_include_pattern_prunes_the_walk_below_directories_it_cannot_match(rb, tmp_path):
    tree(tmp_path, {"studio-bridge/.env": "1", "studio-bridge/x": "1", "big/data/f": "1", "big/.env": "1"})
    assert sel(rb, tmp_path, include=["studio-bridge/.env"])[0] == ["studio-bridge/.env"]


# --------------------------------------------------------------------------- live selection (running or paused rooms only)

ROOMS = {"items": [
    {"id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "execution_status": "running"},
    {"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "execution_status": "paused"},
    {"id": "cccccccc-cccc-cccc-cccc-cccccccccccc", "execution_status": "finished"},
    {"id": "dddddddd-dddd-dddd-dddd-dddddddddddd", "execution_status": "error"},
], "next_page_id": None}
SPEC = {"url": "http://canvas/api/conversations/search?limit=100", "items": "items", "id": "id", "status": "execution_status",
        "statuses": ["running", "idle", "paused", "stuck", "waiting_for_confirmation"], "id_format": "hex",
        "next_page": "next_page_id", "page_param": "page_id"}


def test_only_running_and_paused_conversations_are_live(rb):
    ids = rb.live_ids(SPEC, lambda url: ROOMS)
    assert ids == {"a" * 32, "b" * 32}


def test_live_ids_follow_the_pages(rb):
    pages = {"http://canvas/api/conversations/search?limit=100":
             {"items": [{"id": "11111111-1111-1111-1111-111111111111", "execution_status": "running"}], "next_page_id": "p2"},
             "http://canvas/api/conversations/search?limit=100&page_id=p2":
             {"items": [{"id": "22222222-2222-2222-2222-222222222222", "execution_status": "paused"}], "next_page_id": ""}}
    assert rb.live_ids(SPEC, pages.__getitem__) == {"1" * 32, "2" * 32}


def test_an_unreadable_live_source_is_a_refusal_not_an_empty_set(rb):
    def down(url):
        raise OSError("connection refused")
    with pytest.raises(rb.Refusal, match="unreadable"):
        rb.live_ids(SPEC, down)
    with pytest.raises(rb.Refusal, match="no list"):
        rb.live_ids(SPEC, lambda url: {"unexpected": 1})


def test_a_live_path_keeps_only_the_live_children_and_never_a_log_beside_them(rb, tmp_path):
    conv = tmp_path / "conversations"
    for hexid in ("a" * 32, "b" * 32, "c" * 32, "d" * 32):
        tree(conv, {hexid + "/meta.json": "{}", hexid + "/events/e1.json": "1", hexid + "/base_state.json": "{}"})
    (tmp_path / "bash_events" / ("a" * 32)).mkdir(parents=True)
    (tmp_path / "bash_events" / ("a" * 32) / "log").write_text("14 GB of this")
    (conv / "stray.lock").write_text("")
    live = rb.live_ids(SPEC, lambda url: ROOMS)
    got, _ = sel(rb, conv, live={"id_format": "hex"}, _live=live, exclude=["bash_events"])
    assert got == sorted(["%s/%s" % (h * 32, f) for h in "ab" for f in ("meta.json", "events/e1.json", "base_state.json")])


def test_the_plan_fails_a_component_whose_live_source_is_down_and_keeps_the_others(rb, tmp_path):
    (tmp_path / "conversations").mkdir()
    (tmp_path / "settings.json").write_text("{}")
    m = rb.parse_manifest('schema = 1\ncomponent = "canvas"\n[[path]]\npath = "%s"\n[[path]]\npath = "%s"\n[path.live]\n'
                          'url = "http://x/y"\nstatuses = ["running"]\n' % (tmp_path / "settings.json", tmp_path / "conversations"), "m")

    def down(url):
        raise OSError("down")
    plan = rb.build_plan([m], live_fetch=down)
    assert plan[0]["errors"] and "unreadable" in plan[0]["errors"][0]


def test_a_vanished_path_is_a_warning_the_first_time_and_a_critical_incomplete_after(rb, tmp_path):
    """After the first run a declared path that is gone is `vanished`: the component is still backed up and the run ends critical
    (not an error that stops the component: that left the git mirrors unbacked for four nights over one removed stack)."""
    m = rb.parse_manifest('schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\n' % (tmp_path / "gone"), "m")
    first = rb.build_plan([m], seen={})[0]
    assert first["warnings"] and not first["errors"] and not first["vanished"]
    later = rb.build_plan([m], seen={"c": [str(tmp_path / "gone")]})[0]
    assert later["vanished"] == [str(tmp_path / "gone")] and not later["errors"] and "earlier run" in later["warnings"][0]


def test_secret_class_files_are_flagged_per_entry(rb, tmp_path):
    tree(tmp_path, {"state.json": "{}", "token": "t"})
    m = rb.parse_manifest('schema = 1\ncomponent = "c"\n[[path]]\npath = "%s"\nexclude = ["token"]\n[[path]]\npath = "%s"\ninclude = ["token"]\n'
                          'class = "secret"\n' % (tmp_path, tmp_path), "m")
    plan = rb.build_plan([m])[0]
    assert plan["secret"] == {str(tmp_path / "token")}
    assert sorted(os.path.basename(f) for f in plan["files"]) == ["state.json", "token"]
