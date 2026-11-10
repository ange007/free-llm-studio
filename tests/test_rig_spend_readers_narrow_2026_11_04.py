"""The rig's spend readers read the log through the one spend library (core lib/spend_window.py), not by paging `/spend/logs/v2`.

docs/TASKS/done/rig-gateway-2026-11-04-rig-readers-page-the-wide-spend-log-over-http.md. No host, no gateway: a recorded window of wide log rows is
served by a fake of the management route (the OLD path: the code these readers had, kept below as the reference) and, mapped through
`spend_window`'s own column readers, as the narrow read (the NEW path); each reader gives the same answer both ways.

  1. room-failures: `fetch_spend` (one room) and `fetch_spend_by_alias` (every room, one read)
  2. model-outcomes: `usage_from_spend` over the whole pass is one read, not one query per room; its private spend cache is gone
  3. litellm-usage-push reads no spend log (it carries files); rigcore.review.independence stays on its path (the bridge container has no /etc/free-llm)
  4. rig-api: `POST /spend-window` answers serve()'s 200/400 shapes behind the token
  5. rig-ship: the route files on CT 109 (URL from 104's rig.conf, the token carried by a pipe)
"""
import datetime
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

import conftest
from test_rig_ship import rs

HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
SW_PATH = os.path.join(conftest.REPO_ROOT, "core", "lib", "spend_window.py")
UTC = datetime.timezone.utc
NOW = time.time()
ALIAS_A, ALIAS_B = "room-aaaaaaaa-task-one", "room-bbbbbbbb-task-two"
CID_A, CID_B, CID_C = "aaaaaaaa-0000-0000-0000-000000000000", "bbbbbbbb-0000-0000-0000-000000000000", "cccccccc-0000-0000-0000-000000000000"


def sw_module():
    """This checkout's spend_window (the host's installed copy may be older)."""
    return conftest._load_module_from_path(SW_PATH, "spend_window", {})


def iso(epoch, zone):
    stamp = datetime.datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")
    return stamp + ("Z" if zone else "")


def wide(i, alias, ago_h, status="success", **extra):
    """One wide row of `/spend/logs/v2` as the gateway answers it, started `ago_h` hours ago."""
    start = NOW - ago_h * 3600
    meta = {"user_api_key_alias": alias, "status": status, "usage_object": {"x": "the wide part"}}
    if status == "failure":
        meta["error_information"] = {"error_class": "RateLimitError", "error_message": "429 " + "x" * 300}
    row = {"request_id": "req-%03d" % i, "startTime": iso(start, i % 2), "endTime": iso(start + 3, i % 2), "model": "glm-5.1",
           "model_group": "code-1", "model_id": "d" * 64 if i % 3 else "", "api_base": "https://api.example.test/v1/chat?key=SECRET",
           "prompt_tokens": 1000 + i, "completion_tokens": 50 + i, "status": status, "metadata": meta,
           "messages": "the wide part", "response": "the wide part"}
    row.update(extra)
    return row


def window():
    """The recorded window: two rooms, calls and failures, a null token count, a row with no group, the status only in metadata, a stranger's key."""
    rows = [wide(1, ALIAS_A, 40), wide(2, ALIAS_A, 30, "failure"), wide(3, ALIAS_A, 29), wide(4, ALIAS_B, 20), wide(5, ALIAS_B, 10, "failure"),
            wide(6, ALIAS_B, 5, prompt_tokens=None, completion_tokens=None), wide(7, ALIAS_A, 3, model_group=None),
            wide(8, ALIAS_A, 2, status=None), wide(9, "room-dddddddd-other", 1), wide(10, ALIAS_B, 300)]      # the last is 12 days old
    rows[7]["metadata"]["status"] = "failure"                                                                   # a row whose status is in metadata only
    return rows


def fake_management_route(rows):
    """`room_keys.call(query, timeout=)` for `/spend/logs/v2`: newest first, paged, filtered on the window and the key alias."""
    calls = []

    def call(query, timeout=0):
        calls.append(query)
        args = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(query).query).items()}
        low = datetime.datetime.strptime(args["start_date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp()
        high = datetime.datetime.strptime(args["end_date"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp()
        keep = [r for r in rows if low <= datetime.datetime.fromisoformat(r["startTime"].replace("Z", "+00:00")).replace(tzinfo=UTC).timestamp() <= high
                and (not args.get("key_alias") or r["metadata"]["user_api_key_alias"] == args["key_alias"])]
        keep.sort(key=lambda r: r["startTime"], reverse=True)
        size, page = int(args["page_size"]), int(args["page"])
        return {"data": keep[(page - 1) * size:page * size], "total_pages": max(1, -(-len(keep) // size))}
    call.calls = calls
    return call


def narrow(module, sw, rows):
    """`module` reads through `sw` as the database read would answer: the same rows mapped through the library's own columns. -> the fake route."""
    call = fake_management_route(rows)
    reads = []

    def read_db(columns, since, until=None, key_alias=None, env=None, timeout=120):
        reads.append((list(columns), since, until, key_alias))
        return sw.read_http(columns, since, until, key_alias, call=call)
    sw.read_db = read_db
    sw.database_env = lambda path=None: {"PGHOST": "gateway.test"}
    module._sw = sw
    return reads


# the code the readers had before (room-failures.fetch_spend, paging the management route): the reference for "identical output"
def old_fetch_spend(module, call, alias, days):
    end = datetime.datetime.now(UTC) + datetime.timedelta(days=1)
    start = end - datetime.timedelta(days=days + 1)
    rows, page = [], 1
    while page <= 30:
        query = ("/spend/logs/v2?start_date=%s&end_date=%s&page=%d&page_size=1000&key_alias=%s"
                 % (urllib.parse.quote(start.strftime("%Y-%m-%d %H:%M:%S")), urllib.parse.quote(end.strftime("%Y-%m-%d %H:%M:%S")), page,
                    urllib.parse.quote(alias)))
        got = call(query, timeout=90)
        for row in got.get("data") or []:
            meta = row.get("metadata") or {}
            info = meta.get("error_information") or {}
            rows.append({
                "t": row.get("startTime"), "group": row.get("model_group") or row.get("model") or "",
                "served": row.get("model") or "", "in": int(row.get("prompt_tokens") or 0),
                "mid": str(row.get("model_id") or ""), "host": module.host_of(row.get("api_base")), "key": module.store_key_of(row.get("model"), row.get("api_base")),
                "out": int(row.get("completion_tokens") or 0),
                "ok": str(meta.get("status") or "").lower() != "failure",
                "err": str(info.get("error_class") or "")[:60],
                "msg": str(info.get("error_message") or "")[:200],
            })
        if page >= int(got.get("total_pages") or 1):
            break
        page += 1
    return rows


def same_rows(module, old, new):
    """The same rows in the same order; the stamp is the same instant (the gateway's string against an ISO one)."""
    assert [dict(r, t=module.parse_time(r["t"])) for r in old] == [dict(r, t=module.parse_time(r["t"])) for r in new]


def load_room_failures(tmp_path):
    module = conftest._load_module_from_path(os.path.join(HOST, "room-failures"), "room_failures", {})
    module.OUT, module.STATE, module.DOCS = str(tmp_path / "o.jsonl"), str(tmp_path / "s.json"), str(tmp_path / "research")
    module.room_keys = None
    module.DEPLOYMENTS = str(tmp_path / "no-model-info.json")
    module._DEPLOY_INDEX = None
    return module


# ------------------------------------------------------------------------------------------------------------------ 1. room-failures
def test_room_failures_gives_a_rooms_rows_as_the_old_paging_did(tmp_path):
    module, sw = load_room_failures(tmp_path), sw_module()
    reads = narrow(module, sw, window())
    call = fake_management_route(window())
    for alias in (ALIAS_A, ALIAS_B, "room-nobody"):
        old = old_fetch_spend(module, call, alias, module.DAYS + 2)
        new = module.fetch_spend(alias)
        assert new is not None
        same_rows(module, old, new)
    assert len(old_fetch_spend(module, call, ALIAS_A, 16)) == 5 and len(module.fetch_spend(ALIAS_A)) == 5
    assert all(columns == list(module.SPEND_COLUMNS) and alias in (ALIAS_A, ALIAS_B, "room-nobody") for columns, _s, _u, alias in reads)
    old = old_fetch_spend(module, call, ALIAS_A, module.DAYS + 2)
    assert [r["ok"] for r in old] == [r["ok"] for r in module.fetch_spend(ALIAS_A)] and False in [r["ok"] for r in old]
    assert "SECRET" not in json.dumps(module.fetch_spend(ALIAS_A))                       # a host name, never the base URL


def test_every_rooms_rows_come_from_one_read(tmp_path):
    module, sw = load_room_failures(tmp_path), sw_module()
    reads = narrow(module, sw, window())
    by_alias = module.fetch_spend_by_alias()
    assert len(reads) == 1 and reads[0][3] is None                                       # one read, no alias filter
    call = fake_management_route(window())
    for alias in (ALIAS_A, ALIAS_B):
        same_rows(module, old_fetch_spend(module, call, alias, module.DAYS + 2), by_alias[alias])
    assert "room-dddddddd-other" in by_alias and None not in by_alias


def test_the_log_is_read_for_thirty_days_at_most_and_an_unreadable_log_is_none(tmp_path):
    module, sw = load_room_failures(tmp_path), sw_module()
    reads = narrow(module, sw, window())
    module.fetch_spend(ALIAS_A, days=180)
    assert abs(reads[0][1] - (time.time() - 30 * 86400)) < 60 and reads[0][2] is None
    assert module.fetch_spend("") is None                                                # no alias, no read
    sw.read_db = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("psql failed"))
    assert module.fetch_spend(ALIAS_A) is None and module.fetch_spend_by_alias() is None
    module._sw = None
    assert module.fetch_spend(ALIAS_A) is None


# ------------------------------------------------------------------------------------------------------------------ 2. model-outcomes
def test_model_outcomes_attributes_every_room_from_one_read_as_the_old_per_room_paging_did(tmp_path):
    rf = load_room_failures(tmp_path)
    sw = sw_module()
    reads = narrow(rf, sw, window())
    module = conftest.load_model_outcomes(tmp_path)
    module._RF = rf
    rooms = {CID_A: {"task": "task-one", "keyed": ALIAS_A}, CID_B: {"task": "task-two", "keyed": ALIAS_B}, CID_C: {"task": "task-three"}}
    call = fake_management_route(window())
    old = module.usage_from_spend(rooms, 30, fetch=lambda cid, row: old_fetch_spend(rf, call, rf.alias_of(cid, row, row.get("task")), 14), now=NOW)
    new = module.usage_from_spend(rooms, 30, now=NOW)
    assert old["since"] and old["all_time"]
    assert new == old and set(new["all_time"]) == {"aaaaaaaa", "bbbbbbbb"}                # the room with no call stays unattributed
    assert len(reads) == 1                                                                # three rooms, one read


def test_model_outcomes_keeps_no_spend_cache_of_its_own(tmp_path):
    module = conftest.load_model_outcomes(tmp_path)
    for name in ("cached_spend_fetch", "fetch_room_spend", "SPEND_CACHE", "SPEND_QUIET_S", "SPEND_SAVE_EVERY"):
        assert not hasattr(module, name), name
    module._RF = False                                                                    # room-failures not found: every room unattributed, no crash
    assert module.usage_from_spend({CID_A: {"keyed": ALIAS_A}}, 30) == {"since": {}, "all_time": {}}


# ------------------------------------------------------------------------------------------------------------------ 3. the others
def test_no_rig_reader_pages_the_management_route_but_the_one_in_the_bridge_container():
    for name in ("room-failures", "model-outcomes"):
        with open(os.path.join(HOST, name), encoding="utf-8") as handle:
            text = handle.read()
        assert "spend/logs/v2?" not in text and "page_size" not in text, name
    with open(os.path.join(HOST, "litellm-usage-push"), encoding="utf-8") as handle:
        usage_push = handle.read()
    assert "spend/logs" in usage_push and "pct pull" in usage_push and "curl" not in usage_push     # only a comment names the log: it carries files
    with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "compose.yaml"), encoding="utf-8") as handle:
        compose = handle.read()
    assert "/usr/local/lib/free-llm:/usr/local/lib/free-llm:ro" in compose and "/etc/free-llm" not in compose   # no token file in the container


# ------------------------------------------------------------------------------------------------------------------ 4. rig-api
def rig_api(monkeypatch, read):
    module = conftest._load_module_from_path(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm", "rig-api"), "rig_api", {})
    sw = sw_module()
    monkeypatch.setitem(sys.modules, "spend_window", sw)                   # the module rig-api imports: this checkout's
    monkeypatch.setattr(sw, "read_db", read)
    module.TOKEN.value = b"t" * 24
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, module


def post(server, path, body, token="t" * 24):
    request = urllib.request.Request("http://127.0.0.1:%d%s" % (server.server_address[1], path), data=body if isinstance(body, bytes) else json.dumps(body).encode(),
                                     headers={"X-Rig-Api-Token": token, "Content-Type": "application/json"} if token else {}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_rig_api_serves_the_narrow_window_with_serves_own_answers(monkeypatch):
    seen = []

    def read(columns, since, until=None, key_alias=None, env=None, timeout=120):
        seen.append((columns, since, until, key_alias))
        return [{"model": "m1", "spend": 0.5}, {"model": "m2", "spend": None}]
    server, _module = rig_api(monkeypatch, read)
    try:
        asked = {"columns": ["model", "spend"], "since": NOW - 3600, "until": None, "key_alias": "room-x"}
        assert post(server, "/spend-window", asked) == (200, {"ok": True, "columns": ["model", "spend"], "rows": [["m1", 0.5], ["m2", None]]})
        assert seen == [(["model", "spend"], NOW - 3600, None, "room-x")]
        bad = {"ok": False, "error": "bad request"}
        assert post(server, "/spend-window", {"columns": ["messages"], "since": NOW - 60}) == (400, bad)          # a column the library does not name
        assert post(server, "/spend-window", {"columns": ["model"], "since": NOW - 90 * 86400}) == (400, bad)     # longer than the route serves
        assert post(server, "/spend-window", {"columns": ["model"]}) == (400, bad)
        assert post(server, "/spend-window", b"{not json") == (400, bad)
        assert post(server, "/spend-window", b"[1]") == (400, bad)
        assert len(seen) == 1                                                                                      # none of those reached the log
    finally:
        server.shutdown()


def test_rig_api_spend_route_is_behind_the_token_and_a_read_failure_says_nothing(monkeypatch):
    def read(*args, **kwargs):
        raise RuntimeError("psql failed on postgresql://u:SECRETPASS@gateway/db")
    server, _module = rig_api(monkeypatch, read)
    try:
        asked = {"columns": ["model"], "since": NOW - 60}
        assert post(server, "/spend-window", asked, token="wrong") == (401, {"ok": False, "error": "unauthorized"})
        assert post(server, "/spend-window", asked, token=None) == (401, {"ok": False, "error": "unauthorized"})
        status, answer = post(server, "/spend-window", asked)
        assert (status, answer) == (503, {"ok": False, "error": "the spend log could not be read"}) and "SECRETPASS" not in json.dumps(answer)
        assert post(server, "/spend", asked)[0] == 404 and post(server, "/signin", {"action": "x", "provider": "y"})[0] == 404     # the other routes as before
    finally:
        server.shutdown()


# ------------------------------------------------------------------------------------------------------------------ 5. the route files (rig-ship)
CONF = "LITELLM_URL=http://192.168.1.162:4000\nRIG_API_PORT=4010   # the port\n"


def test_the_route_url_follows_rig_apis_own_bind_rule():
    assert rs.spend_window_url(CONF) == "http://192.168.1.162:4010/spend-window"
    assert rs.spend_window_url(CONF + "RIG_API_ADDR=10.0.0.9\nRIG_API_PORT=4111\n") == "http://10.0.0.9:4111/spend-window"
    assert rs.spend_window_url("LITELLM_URL=http://gw.lan:4000/\n") == "http://gw.lan:4010/spend-window"                 # the default port
    assert rs.spend_window_url("RIG_API_ADDR=fd00::5\n") == "http://[fd00::5]:4010/spend-window"
    assert rs.spend_window_url("# nothing\n") is None


class FakeTr:
    env = {}

    def __init__(self, token="present", conf=CONF, pipe_rc=0):
        self.token, self.conf, self.pipe_rc, self.ran, self.piped = token, conf, pipe_rc, [], []

    def run(self, host, script, stdin=None, timeout=0):
        self.ran.append((host, script))
        if "rig.conf" in script:
            return 0, self.conf
        return 0, self.token + "\n"

    def argv(self, host, script):
        return ["true", host, script]

    def pipe(self, host, script, producer):
        self.piped.append((host, script))
        return self.pipe_rc, "spend-window: token 33 bytes, mode 600, url file mode 644\n"


def test_the_ship_places_the_url_and_carries_the_token_through_a_pipe(monkeypatch, capsys):
    started = []
    monkeypatch.setattr(rs.subprocess, "Popen", lambda argv, **kw: started.append(argv) or type("P", (), {"stdout": None})())
    tr = FakeTr()
    assert rs.spend_window_step(tr, True) == "ok http://192.168.1.162:4010/spend-window"
    (host, script), = tr.piped
    assert host == "109" and started and started[0][1] == "104" and started[0][2] == "cat /etc/litellm/rig-api-token"       # read on 104, written on 109
    assert "chmod 600" in script and "chown root:root" in script and "/etc/free-llm/spend-window.token" in script and "chmod 644" in script
    assert "http://192.168.1.162:4010/spend-window" in script and "-lt 16" in script                                       # a short token is not placed
    assert "cat /etc/litellm/rig-api-token" not in script                                                                  # the token is the pipe, not the script
    assert "mode 600" in capsys.readouterr().out


def test_a_dry_run_places_nothing_and_a_missing_token_is_a_skip_not_a_failure(monkeypatch):
    monkeypatch.setattr(rs.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a dry run read the token")))
    tr = FakeTr()
    assert rs.spend_window_step(tr, False) == "ok" and tr.piped == []
    assert rs.spend_window_step(FakeTr(token="missing"), True).startswith("skipped")
    assert rs.spend_window_step(FakeTr(conf="# empty\n"), True).startswith("FAILED")
    monkeypatch.setattr(rs.subprocess, "Popen", lambda *a, **k: type("P", (), {"stdout": None})())
    assert rs.spend_window_step(FakeTr(pipe_rc=4), True) == "FAILED the files were not placed (exit 4)"
    assert rs.record_failures({"spend_window": "skipped no rig-api token on 104"}) == {}


def test_every_record_runs_the_route_step_after_the_stack_env(monkeypatch):
    order = []
    monkeypatch.setattr(rs, "record", lambda *a, **k: {"ct109": "abc1234"})
    monkeypatch.setattr(rs, "stack_env_step", lambda *a, **k: order.append("stack_env") or "ok")
    monkeypatch.setattr(rs, "spend_window_step", lambda tr, apply: order.append("spend_window") or "ok")
    monkeypatch.setattr(rs, "opencode_step", lambda tr, apply: "ok")
    monkeypatch.setattr(rs, "baseline_follow_step", lambda tr: "ok")

    class Git:
        def blob(self, sha, rel):
            return b"x"
    steps = rs.record_with_stack_env(Git(), "f" * 40, "e" * 40, object())
    assert order == ["stack_env", "spend_window"] and steps["spend_window"] == "ok"
