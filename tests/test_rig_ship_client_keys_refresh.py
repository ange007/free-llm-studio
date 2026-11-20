"""rig-ship refreshes the gateway's client keys after a ship that changes core.pin (or the tool / lane roles that grant the models).

After the pin ship of 3468fed the keys `workstation`, `pc` and `devtools-opencode` kept their old 54 models until `workstation-key --refresh` was run by
hand, so OpenCode got 403 on `code-free`. Offline: a fake Git and a fake transport for the decision, and the script that runs on 104 executed here against a
fake gateway (a thread) with a stand-in `workstation-key` that, like the real `--refresh`, rewrites rpm 60 / 2 USD / 30d.
"""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from test_rig_ship import rs


class FakeGit:
    def __init__(self, old=b"commit a\n", new=b"commit b\n", changed=(), boom=False):
        self.pins, self.changed, self.boom = {"old": old, "new": new}, changed, boom

    def blob(self, rev, path):
        return self.pins["old" if rev == "old" else "new"] if path == "core.pin" else None

    def run(self, *args, check=True, input=None):
        if self.boom:
            raise SystemExit("git failed")
        return type("P", (), {"stdout": "\n".join(self.changed).encode()})()


class FakeTr:
    def __init__(self, rc=0, out="RESULT ok\n", exc=None):
        self.rc, self.out, self.exc, self.ran = rc, out, exc, []

    def run(self, host, script, stdin=None, timeout=0):
        self.ran.append((host, script))
        if self.exc:
            raise self.exc
        return self.rc, self.out


def test_only_a_changed_pin_or_granting_core_file_is_a_reason():
    assert rs.client_keys_reason(FakeGit(), "new", "old") == "core.pin changed"
    assert rs.client_keys_reason(FakeGit(old=b"x", new=b"x"), "new", "old") == ""
    assert rs.client_keys_reason(FakeGit(old=b"x", new=b"x", changed=["core/litellm/workstation-key"]), "new", "old") == "core/litellm/workstation-key changed"
    assert rs.client_keys_reason(FakeGit(old=b"x", new=b"x", changed=["core/litellm/lane_roles.py"]), "new", "old").startswith("core/litellm/lane_roles.py")
    assert rs.client_keys_reason(FakeGit(old=b"x", new=b"x", boom=True), "new", "old") == ""


def test_the_refresh_does_not_run_when_nothing_that_grants_models_changed(capsys):
    tr = FakeTr()
    got = rs.client_keys_step(tr, FakeGit(old=b"x", new=b"x"), "new", "old")
    assert got.startswith("skipped") and tr.ran == []
    assert "nothing to refresh" in capsys.readouterr().out


def test_a_pin_change_runs_the_refresh_on_104_and_prints_the_script_output(capsys):
    tr = FakeTr(out="KEY workstation models 54 -> 61 | limits kept\nVERIFY ok\nRESULT ok\n")
    got = rs.client_keys_step(tr, FakeGit(), "new", "old")
    assert got == "ok core.pin changed"
    (host, script), = tr.ran
    assert host == "104" and "/usr/local/bin/workstation-key" in script and "--refresh" in script
    assert "models 54 -> 61" in capsys.readouterr().out
    assert rs.record_failures({"client_keys": got}) == {}


def test_a_dry_run_changes_nothing():
    tr = FakeTr()
    assert rs.client_keys_step(tr, FakeGit(), "new", "old", apply=False) == "ok" and tr.ran == []


def test_a_failure_is_a_warning_and_never_a_failed_record():
    for tr in (FakeTr(out="KEY pc FAILED exit 1: x\nRESULT WARN 1 problem(s)\n"), FakeTr(rc=255, out="ssh: no route\n"),
               FakeTr(exc=OSError("down")), FakeTr(rc=1, out="RESULT WARN the key list could not be read: HTTP 500\n")):
        got = rs.client_keys_step(tr, FakeGit(), "new", "old")
        assert got.startswith("WARN"), got
        assert rs.record_failures({"client_keys": got}) == {}


def test_the_step_can_be_switched_off(monkeypatch):
    tr = FakeTr()
    monkeypatch.setenv("RIG_SHIP_KEY_REFRESH", "0")
    assert rs.client_keys_step(tr, FakeGit(), "new", "old").startswith("skipped") and tr.ran == []
    monkeypatch.delenv("RIG_SHIP_KEY_REFRESH")
    monkeypatch.setattr(rs, "SKIP_KEY_REFRESH", True)
    assert rs.client_keys_step(tr, FakeGit(), "new", "old").startswith("skipped") and tr.ran == []
    assert rs.parse_args(["--no-key-refresh"]).no_key_refresh is True and rs.parse_args([]).no_key_refresh is False


def test_the_record_runs_the_step_after_the_other_steps(monkeypatch):
    order = []
    monkeypatch.setattr(rs, "record", lambda *a, **k: {"ct109": "abc1234"})
    for name in ("stack_env_step", "opencode_step", "baseline_follow_step", "spend_window_step"):
        monkeypatch.setattr(rs, name, lambda *a, **k: order.append("other") or "ok")
    monkeypatch.setattr(rs, "client_keys_step", lambda tr, g, sha, base, apply=True: order.append("client_keys") or "WARN x")

    class Git:
        def blob(self, sha, rel):
            return b"x"
    steps = rs.record_with_stack_env(Git(), "f" * 40, "e" * 40, object())
    assert order[-1] == "client_keys" and steps["client_keys"] == "WARN x"
    assert rs.record_failures(steps) == {}


# -- the script of 104, against a fake gateway

STUB_TOOL = r'''
import json, os, sys, urllib.request
PROXY = os.environ["STUB_PROXY"]
paid_variant_gate = None
def call(path, body=None, method="GET"):
    req = urllib.request.Request(PROXY + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer master"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r), ""
    except Exception as e:
        return None, str(e)[:100]
def find(alias):
    for row in (call("/key/list?return_full_object=true&size=100&page=1")[0] or {}).get("keys") or []:
        if row.get("key_alias") == alias:
            return row, ""
    return None, ""
def lane_names():
    return ["lane", "code-free", "plan-free", "code"]
if __name__ == "__main__":
    alias = sys.argv[sys.argv.index("--name") + 1]
    row, _ = find(alias)
    # what the real --refresh does: the new model list and the constants, whatever the key held
    _, err = call("/key/update", {"key": row["token"], "models": lane_names() + ["acct:model-1"], "rpm_limit": 60, "max_budget": 2.0, "budget_duration": "30d"}, "POST")
    print("  secret sk-SHOULD-NOT-BE-SHOWN-IF-IT-WERE-A-SECRET" if False else "  updated")
    sys.exit(1 if err else 0)
'''


class Gateway:
    def __init__(self, keys, fail_alias=None):
        self.keys, self.tmp, self.deleted, self.fail_alias = keys, {}, 0, fail_alias
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, obj, code=200):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def body(self):
                return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

            def do_GET(self):
                if self.path.startswith("/key/list"):
                    return self.send({"keys": outer.keys} if "page=1" in self.path else {"keys": []})
                if self.path == "/v1/models":
                    tok = self.headers["Authorization"].split()[-1]
                    return self.send({"data": [{"id": m} for m in outer.tmp.get(tok, [])]})
                self.send({}, 404)

            def do_POST(self):
                b = self.body()
                if self.path == "/key/update":
                    if outer.fail_alias and any(k["token"] == b["key"] and k["key_alias"] == outer.fail_alias for k in outer.keys):
                        return self.send({"error": "boom"}, 500)
                    for k in outer.keys:
                        if k["token"] == b["key"]:
                            k.update({x: y for x, y in b.items() if x != "key"})
                    return self.send({})
                if self.path == "/key/generate":
                    outer.tmp["sk-probe"] = b["models"]
                    return self.send({"key": "sk-probe"})
                if self.path == "/key/delete":
                    outer.deleted += len(b["keys"])
                    outer.tmp.pop(b["keys"][0], None)
                    return self.send({})
                self.send({}, 404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


WHY = "coding agents on a workstation: free lanes only, no paid routes"


def key(alias, models, rpm, budget, window, why=WHY):
    return {"key_alias": alias, "token": "tok-" + alias, "models": models, "rpm_limit": rpm, "max_budget": budget,
            "budget_duration": window, "metadata": {"why": why} if why else {}}


def run_script(tmp_path, gateway):
    tool = tmp_path / "workstation-key"
    tool.write_text(STUB_TOOL)
    script = rs.CLIENT_KEYS_SCRIPT % {"tool": str(tool), "why": rs.CLIENT_KEY_WHY}
    p = subprocess.run([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True,
                       env=dict(os.environ, STUB_PROXY=gateway.url), timeout=120)
    return p.returncode, p.stdout


def test_every_client_key_is_refreshed_and_keeps_its_own_limits(tmp_path):
    old = [f"m{i}" for i in range(54)]
    gw = Gateway([key("workstation", old, 60, 2.0, "30d"), key("pc", old, 30, 5.0, "7d"),
                  key("devtools-opencode", old, 120, 2.0, "30d"), key("someones-app", old, 10, 1.0, "1d", why=""), key("master-ish", old, 1, 1.0, "1d", why="other")])
    try:
        rc, out = run_script(tmp_path, gw)
        rows = {k["key_alias"]: k for k in gw.keys}
        assert rc == 0 and out.strip().splitlines()[-1] == "RESULT ok", out
        for alias, limits in (("workstation", (60, 2.0, "30d")), ("pc", (30, 5.0, "7d")), ("devtools-opencode", (120, 2.0, "30d"))):
            r = rows[alias]
            assert (r["rpm_limit"], r["max_budget"], r["budget_duration"]) == limits               # the constants of --refresh did not stay
            assert "code-free" in r["models"] and len(r["models"]) == 5
        assert "KEY pc models 54 -> 5 | rpm 30 budget 5.0/7d | limits restored" in out and "KEY workstation models 54 -> 5" in out and "limits kept" in out
        assert len(rows["someones-app"]["models"]) == 54 and len(rows["master-ish"]["models"]) == 54      # not client keys of the tool: untouched
        assert "VERIFY /v1/models for `workstation`: 5 models, 2 of 2 -free lanes visible" in out
        assert gw.deleted == 1 and gw.tmp == {} and "sk-probe" not in out                          # the probe key is gone and never printed
    finally:
        gw.close()


def test_a_key_that_fails_to_refresh_is_a_warning_line_and_the_rest_still_run(tmp_path):
    gw = Gateway([key("workstation", ["a"], 60, 2.0, "30d"), key("pc", ["a"], 30, 5.0, "7d")], fail_alias="workstation")
    try:
        rc, out = run_script(tmp_path, gw)
        assert "KEY workstation FAILED" in out and "KEY pc models 1 -> 5" in out
        assert out.strip().splitlines()[-1].startswith("RESULT WARN 1 problem")
    finally:
        gw.close()


def test_no_client_key_is_not_an_error(tmp_path):
    gw = Gateway([key("other", ["a"], 1, 1.0, "1d", why="")])
    try:
        rc, out = run_script(tmp_path, gw)
        assert rc == 0 and out.strip() == "RESULT ok no client key exists"
    finally:
        gw.close()
