"""The panel dispatches rooms in a process where `bridge.py` never ran (review-server on the host).

`rigcore._legacy.bind()` is called by `bridge.py` only; review-server binds `_legacy_panel` and nothing else. Any `_legacy.X` read on a panel
path therefore raised `AttributeError: bind() has not run yet` - `canvas.body_unknown_keys` (read of `_SCHEMA_TOLD`) made every panel dispatch
a 502, and `records.recall_goal` (read of `_TAGS_TRIED`) failed quietly so no panel room ever got a goal record. In-process tests never saw it:
one pytest session loads the bridge somewhere and `_legacy` is bound for everybody. So this runs in a fresh interpreter, imports review-server
by itself, and drives the real `dispatch_task` -> `rigcore.dispatch.create_room` against a stub canvas (no network).
"""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT = r'''
import importlib.machinery, importlib.util, json, os, sys
repo, tmp = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(repo, "devtools-stacks", "rig-core"))
sys.path.insert(1, os.path.join(repo, "devtools-stacks", "host-scripts"))
import rigcore                       # this checkout's package first: review-server's own sys.path inserts must not put an installed release ahead
import rigcore._legacy as legacy
import rigcore.canvas as canvas_module
canvas_module.requests.get = lambda *a, **k: (_ for _ in ()).throw(OSError("no network in this test"))

path = os.path.join(repo, "devtools-stacks", "host-scripts", "review-server")
loader = importlib.machinery.SourceFileLoader("review_server_alone", path)
spec = importlib.util.spec_from_loader("review_server_alone", loader)
rs = importlib.util.module_from_spec(spec)
sys.modules["review_server_alone"] = rs
spec.loader.exec_module(rs)

CID = "11111111-2222-3333-4444-555555555555"
posted = []


def post_json(url, body=None, method="POST", timeout=60):
    posted.append({"method": method, "url": url, "body": body})
    return {"id": CID} if (method == "POST" and url.endswith("/api/conversations")) else {}


def canvas(path, timeout=60):
    switched = [p["body"]["llm"] for p in posted if p["url"].endswith("/switch_llm") and isinstance(p.get("body"), dict)]
    return {"agent": {"llm": {"model": "litellm_proxy/code", "base_url": "http://gateway.invalid",
                              "usage_id": switched[-1].get("usage_id") if switched else "default",
                              "extra_headers": {"x-litellm-spend-logs-metadata": "{}"}}},
            "workspace": {}, "tags": {}}


class Keys:
    def mint(self, cid, task="", project=""):
        return "sk-test-not-a-key", "room-test"

    def remember(self, *a, **k):
        return None

    def revoke(self, *a, **k):
        return None

    def by_room(self):
        return {}


rs.post_json, rs.canvas, rs.room_keys = post_json, canvas, Keys()
rs._onbase, rs.rig_origin = None, None
rs.dash_tasks = lambda: {"proj": {"open": [{"id": "t1", "boxes": 0, "todo": 0}]}}
rs.dispatch_project_guard = lambda *a, **k: None
rs.room_preflight = lambda project: ([], [])
rs.refresh_shapes = lambda why: (True, "")
rs.published_shape = lambda project: ()
rs.serverkit_serves = lambda project: ((), "")
rs.sweep_initializing_worktrees = lambda project: None
rs.room_guard_stored = lambda cid, sent: ""
rs.room_guard_wired = lambda cid, sent: ""
rs.worker_brief = lambda *a, **k: "the brief"
rs.brief_language = lambda: ""
rs.own_checkout = lambda workdir, project: False
rs._dispatch.canvas_hooks = lambda: {"pre_tool_use": [{"matcher": "*", "hooks": [{"command": "guard"}]}]}
rs._dispatch.profile_for = lambda *a, **k: ("default", "test")
rs._dispatch.resolve_agent_profile = lambda name, fresh=True: ("profile-1", "default", "")
rs._dispatch.starting_instruction = lambda: ""
import rigcore.common.basepinstore as _bps   # the base pin gate's store read: a store this test never creates reads
_bps.read_pin = lambda project: (_bps.UNPINNED, {"project": project, "revision": 0})    # UNREADABLE - a refusal, not an unpinned project

payload, status = rs.dispatch_task("t1", "proj")
snap = os.environ["RIG_GOAL_DIR"]
print("RESULT " + json.dumps({
    "status": status, "payload": payload, "posted": posted,
    "snap": sorted(os.listdir(snap)),
    "bridge_loaded": sorted(m for m in sys.modules if m.split(".")[0] in ("bridge", "bridge_test")),
    "legacy_bound": legacy._BOUND is not None,
}, default=str))
'''


# Modules a panel path runs through (review-server imports them, directly or by `rigcore.dispatch`). They own the state they use: a read
# through `_legacy` here is a read of `bridge.py`'s globals, which do not exist in the panel's process.
PANEL_MODULES = ("canvas", "records", "room", "git", "gateway", "lanes", "admission", "topics", "findings", "serverkit", "onbase",
                 "outcome", "split", "scout", "notify")
BRIDGE_ONLY_IN_DISPATCH = set()     # bridge slim 2: the chat-surface calls `start_conversation` makes go through `notify.transport()`, `arm_conversation` lives in dispatch


def _legacy_reads(name):
    import re
    with open(os.path.join(REPO, "devtools-stacks", "rig-core", "rigcore", name + ".py"), encoding="utf-8") as handle:
        code = "\n".join(l for l in handle.read().splitlines() if not l.lstrip().startswith("#"))
    return set(re.findall(r"\b_legacy\.([A-Za-z_]+)", code))


def test_no_module_a_panel_path_runs_through_reads_the_bridges_globals():
    for name in PANEL_MODULES:
        assert not _legacy_reads(name), "rigcore.%s reads the bridge's globals through _legacy: %s" % (name, sorted(_legacy_reads(name)))
    extra = _legacy_reads("dispatch") - BRIDGE_ONLY_IN_DISPATCH
    assert not extra, "rigcore.dispatch reads the bridge's globals for %s" % sorted(extra)


def test_a_panel_dispatch_creates_a_keyed_room_and_records_its_goal_with_no_bridge_loaded(tmp_path):
    snap = tmp_path / "run-snapshots"
    for name in ("run-snapshots", "reviews", "projects", "panel-state", "mirror", "autodispatch"):
        (tmp_path / name).mkdir()
    task_dir = tmp_path / "projects" / "proj" / "docs" / "TASKS"
    task_dir.mkdir(parents=True)
    (task_dir / "t1.md").write_text("# T1\n\nA small change.\n", encoding="utf-8")
    env = dict(os.environ, RIG_GOAL_DIR=str(snap), REVIEW_DIR=str(tmp_path / "reviews"),
               PROJECTS_ROOT=str(tmp_path / "projects"), PANEL_STATE=str(tmp_path / "panel-state"),
               PANEL_STATIC=str(tmp_path / "static"), CANVAS_URL="http://127.0.0.1:1", REVIEW_PORT="0",
               BRIDGE_STATE=str(tmp_path / "bridge-state.json"), AUTODISPATCH_STATE=str(tmp_path / "autodispatch"),
               LITELLM_MIRROR=str(tmp_path / "mirror"), APPHOST="198.51.100.10", LITELLM_URL="http://gateway.invalid",
               PYTHONDONTWRITEBYTECODE="1")
    done = subprocess.run([sys.executable, "-c", SCRIPT, REPO, str(tmp_path)], env=env, capture_output=True, text=True, timeout=180)
    assert done.returncode == 0, "the panel process failed:\n%s\n%s" % (done.stdout[-1500:], done.stderr[-3000:])
    line = [l for l in done.stdout.splitlines() if l.startswith("RESULT ")]
    assert line, done.stdout[-1500:] + done.stderr[-1500:]
    got = json.loads(line[-1][len("RESULT "):])
    assert not got["bridge_loaded"] and not got["legacy_bound"], "the test must run where the bridge never bound `_legacy`"
    assert got["status"] == 200, got["payload"]
    creates = [p for p in got["posted"] if p["method"] == "POST" and p["url"].endswith("/api/conversations")]
    assert len(creates) == 1 and creates[0]["body"].get("conversation_id"), got["posted"]
    assert creates[0]["body"].get("hook_config"), "the create body must carry the guard"
    switches = [p for p in got["posted"] if p["url"].endswith("/switch_llm")]
    assert switches and switches[0]["body"]["llm"]["api_key"] == "sk-test-not-a-key", "the room must be switched onto its own key"
    assert got["payload"].get("keyed") == "room-test"
    assert any("11111111" in name and "goal" in name for name in got["snap"]), "no goal record was written: %s" % got["snap"]
